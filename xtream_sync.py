"""Validate a staged Xtream catalog without changing playback or the active list."""
import contextlib
import hashlib
import hmac
import json
import logging
import math
import os
import random
import re
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlsplit
from provider_http_profiles import provider_query, sanitize_tried
from weakref import WeakValueDictionary

from parental_categories import adult_category, adult_metadata
from catalog_limits import CatalogLimitError, CatalogStoragePressure, budget, check_limit, log_limit
from catalog_store import catalog_storage_error, channel_group
from xtream_index import (BATCH, BATCH_BYTES, IndexedRows, InvalidArray, Stage, copy_index,
                          iter_objects, migrate_index, pack)
from xtream_direct import (KINDS, SAFE_EXT, SAFE_ID, index_fields,
                            category_identifier, vod_row_category)

_COUNT_KEYS=('stream_count','channel_count','streams_count','num_streams','total_streams')
_TEMPORARY=(408,425,500,502,503,504)
_BULK_UNSUPPORTED=(400,404,405,413,422,501)


class CatalogSyncError(ValueError):
    """Stable diagnostics; never include provider URLs or credentials."""
    TEXT={'rate_limited':'O provedor limitou a sincronização. Catálogo anterior preservado.',
          'temporary':'O provedor não concluiu a sincronização. Catálogo anterior preservado.',
          'incomplete':'O provedor retornou um catálogo incompleto. Catálogo anterior preservado.',
          'capacity':'O catálogo excede os limites de sincronização. Catálogo anterior preservado.',
          'unauthorized':'O acesso ao provedor não está autorizado. Catálogo anterior preservado.'}

    def __init__(self,code,retry_after=None,*,diagnostic=None,status=None,stage=None,counts=None,profiles_tried=None):
        super().__init__(self.TEXT[code])
        self.code=code
        self.retry_after=retry_after
        self.diagnostic=diagnostic
        if status is not None:self.status=status
        if stage is not None:self.stage=stage
        if counts is not None:self.counts=counts
        self.profiles_tried=sanitize_tried(profiles_tried)


class ProviderCatalogHTTP(ValueError):
    """Only emitted by the trusted source transport."""
    def __init__(self,status,retry_after=None,profiles_tried=None):
        super().__init__('Resposta HTTP do provedor indisponível.')
        self.status=status
        self.retry_after=retry_after
        self.profiles_tried=sanitize_tried(profiles_tried)


class _UnsupportedBulk(ValueError):
    pass


def _retry_after(value,wall_time=time.time):
    if type(value) is int and value>=0:return value
    if not isinstance(value,str) or len(value)>100:return None
    value=value.strip()
    if re.fullmatch(r'[0-9]{1,10}',value):return int(value)
    try:
        moment=parsedate_to_datetime(value)
        if moment.tzinfo is not None:return max(0,math.ceil(moment.timestamp()-wall_time()))
    except (ValueError,TypeError,OSError,OverflowError):
        pass
    return None


_SYNC_LOG = logging.getLogger('whovision.catalog')
_SYNC_SLOTS_LOCK = threading.Lock()
_SYNC_SLOTS = WeakValueDictionary()
_SYNC_NEXT = OrderedDict()
_SYNC_NEXT_LIMIT = 1024
_SYNC_ROUTES = {'m3u','m3u_fallback','xtream_auth','xtream_categories','xtream_bulk','xtream_category'}


class SyncRateLimit(CatalogSyncError):
    """A deferred result; requests may not start before the provider deadline."""
    status = 429

    def __init__(self, until, wall_time=time.time, *, allow_m3u=False):
        self.until = until
        self.allow_m3u = allow_m3u
        super().__init__('rate_limited', max(0, math.ceil(until-wall_time())))


class SyncHostBusy(CatalogSyncError):
    def __init__(self):
        super().__init__('temporary', 1, diagnostic='host_busy')


class _SyncHost:
    def __init__(self):
        self.waiters = deque()
        self.changed = threading.Condition()

    @contextlib.contextmanager
    def turn(self, cancelled, *, background):
        ticket = object()
        with self.changed:
            if self.waiters and not background:
                raise SyncHostBusy()
            self.waiters.append(ticket)
        try:
            with self.changed:
                while self.waiters[0] is not ticket:
                    if cancelled():
                        raise CatalogSyncError('temporary')
                    self.changed.wait(.25)
            yield
        finally:
            with self.changed:
                self.waiters.remove(ticket)
                self.changed.notify_all()


def sync_request_gap():
    try:
        return max(350, min(2000, int(os.environ.get('WV_CATALOG_SYNC_INTERVAL_MS','450'))))/1000
    except ValueError:
        return .45


_HOST_TABLE_SQL="""CREATE TABLE IF NOT EXISTS catalog_host_cooldown (
    host TEXT PRIMARY KEY, cooldown_until REAL NOT NULL)"""
_MEDIA_HOST_LOCK=threading.Lock()
_MEDIA_HOST_CACHE=OrderedDict()


def _known_media_deadline(connect, host, until, *, observed_at=None):
    key=(connect,host)
    with _MEDIA_HOST_LOCK:
        previous,expires=_MEDIA_HOST_CACHE.pop(key,(0,0))
        # A lookup can finish after another thread learned a 429, but an
        # expired cache must not overrule a newer successful SQLite read.
        if observed_at is not None and observed_at<expires-.5:
            until=max(until,previous)
        _MEDIA_HOST_CACHE[key]=(until,time.monotonic()+.5)
        if len(_MEDIA_HOST_CACHE)>256:_MEDIA_HOST_CACHE.popitem(last=False)
        return _MEDIA_HOST_CACHE[key][0]


def _read_host_deadline(db, host):
    row=db.execute('SELECT cooldown_until FROM catalog_host_cooldown WHERE host=?',(host,)).fetchone()
    return row[0] if row else 0


def _persist_host_deadline(connect, host, now, delay, *, media=False):
    until=now+delay
    observed_at=time.monotonic()
    if media:
        # Even with catalog write contention the current process respects the
        # provider's deadline; the database write has a small blocking limit.
        _known_media_deadline(connect,host,until,observed_at=0)
    with connect() as db:
        if media:
            db.execute('PRAGMA busy_timeout=150')
            db.execute(_HOST_TABLE_SQL)
        db.execute("""INSERT INTO catalog_host_cooldown VALUES (?,?)
            ON CONFLICT(host) DO UPDATE SET cooldown_until=MAX(cooldown_until,excluded.cooldown_until)""",(host,until))
        until=_read_host_deadline(db,host)
        db.execute('DELETE FROM catalog_host_cooldown WHERE cooldown_until<?',(now-86400,))
    _known_media_deadline(connect,host,until,observed_at=observed_at)
    return until


def media_host_retry_after(connect, url, *, scope=None):
    """Use the durable cooldown without a SQLite read per HLS segment.

    Scoped by the authorized account (scope) when the caller knows it, so
    one account's 429 never blocks another account on the same host.
    """
    host=scope or SyncTransport._scope(url)
    with _MEDIA_HOST_LOCK:
        recent=_MEDIA_HOST_CACHE.get((connect,host))
        if recent and recent[1]>time.monotonic():
            return max(0,recent[0]-time.time())
    observed_at=time.monotonic()
    with connect() as db:
        # The catalog worker may not have opened its first import yet.
        db.execute('PRAGMA busy_timeout=150')
        table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='catalog_host_cooldown'").fetchone()
        until=_read_host_deadline(db,host) if table else 0
    return max(0,_known_media_deadline(connect,host,until,observed_at=observed_at)-time.time())


def note_media_host_throttle(connect,url,delay,*,scope=None):
    return _persist_host_deadline(connect,scope or SyncTransport._scope(url),
                                  time.time(),delay,media=True)


class SyncTransport:
    """Serialize and cool down by credential scope, not hostname alone.

    Two accounts on the same provider host must not block each other: the
    scope is host:port plus a hash of the credential identity (never the
    raw credential). SQLite deadlines survive restarts.
    """

    def __init__(self, connect, opener, *, on_wait=None, cancelled=None,
                 clock=time.monotonic, wall_time=time.time, sleep=time.sleep,
                 jitter=random.uniform, interval=None, max_wait=120):
        self.connect, self.opener = connect, opener
        self.on_wait = on_wait or (lambda until: None)
        self.cancelled = cancelled or (lambda: False)
        self.clock, self.wall_time, self.sleep, self.jitter = clock, wall_time, sleep, jitter
        self.interval = sync_request_gap() if interval is None else interval
        self.max_wait = max_wait
        self.waited = 0
        self.paced = 0
        with self.connect() as db:
            db.execute(_HOST_TABLE_SQL)

    @staticmethod
    def _host(url):
        hostname = urlsplit(url).hostname
        if not hostname:
            raise ValueError('Host de catálogo inválido')
        return hostname.rstrip('.').lower().encode('idna').decode('ascii')

    @staticmethod
    def _scope(url):
        """host:port + hashed credential identity; never raw credentials."""
        parsed = urlsplit(url)
        host = SyncTransport._host(url)
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        identity = ''
        if query.get('username') or query.get('password'):
            identity = query.get('username','') + '\0' + query.get('password','')
        else:
            parts = [part for part in parsed.path.split('/') if part]
            if len(parts) >= 3 and parts[0] in ('live','movie','series'):
                identity = parts[1] + '\0' + parts[2]
        digest = hashlib.sha256(identity.encode()).hexdigest()[:32] if identity else 'public'
        return f'{host}:{port}#{digest}'

    @staticmethod
    def _credential_scope(url):
        scope = SyncTransport._scope(url)
        return None if scope.endswith('#public') else scope

    def _until(self, host):
        with self.connect() as db:
            return _read_host_deadline(db,host)

    def cooldown(self, url):
        return max(0, math.ceil(self._until(self._scope(url))-self.wall_time()))

    def _remember(self, host, delay):
        return _persist_host_deadline(self.connect,host,self.wall_time(),delay)

    def _foreground_backoff(self, host):
        # Foreground requests must yield immediately, so repeated headerless
        # 429s cannot carry their attempt count on the Python call stack.
        now = self.wall_time()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("""CREATE TABLE IF NOT EXISTS catalog_foreground_429 (
                          host TEXT PRIMARY KEY, strikes INTEGER NOT NULL, updated REAL NOT NULL)""")
            db.execute('DELETE FROM catalog_foreground_429 WHERE updated<?', (now-900,))
            row = db.execute('SELECT strikes FROM catalog_foreground_429 WHERE host=?',
                             (host,)).fetchone()
            strikes = min(4, (row[0] if row else 0)+1)
            db.execute('INSERT OR REPLACE INTO catalog_foreground_429 VALUES (?,?,?)',
                       (host,strikes,now))
        return (5,15,30,60)[strikes-1]

    def _delay(self, duration):
        end = self.clock() + duration
        while True:
            if self.cancelled():
                raise CatalogSyncError('temporary')
            remaining = end-self.clock()
            if remaining <= 0:
                return
            self.sleep(min(1,remaining))

    def _wait_for_host(self, host):
        announced = None
        try:
            while True:
                until = self._until(host)
                delay = max(0, until-self.wall_time())
                if not delay:
                    break
                if self.waited+delay > self.max_wait:
                    raise SyncRateLimit(until,self.wall_time)
                if announced != until:
                    self.on_wait(until)
                    announced = until
                self._delay(delay)
                self.waited += delay
        finally:
            if announced is not None:
                self.on_wait(None)
        with _SYNC_SLOTS_LOCK:
            next_at = _SYNC_NEXT.get(host, 0)
        gap = max(0,next_at-self.clock())
        self._delay(gap)
        self.paced += gap

    @contextlib.contextmanager
    def redirect_guard(self,url):
        host=self._scope(url)
        with _SYNC_SLOTS_LOCK:
            slot=_SYNC_SLOTS.get(host)
            if slot is None:
                slot=_SyncHost()
                _SYNC_SLOTS[host]=slot
        # Never wait while holding an unrelated host lock: a simultaneous
        # opposite redirect could deadlock. A pending target is retryable.
        with slot.turn(self.cancelled,background=False):
            until=self._until(host)
            if until>self.wall_time():raise SyncRateLimit(until,self.wall_time)
            self._wait_for_host(host)
            try:yield
            finally:
                with _SYNC_SLOTS_LOCK:
                    _SYNC_NEXT[host]=self.clock()+self.interval
                    _SYNC_NEXT.move_to_end(host)
                    while len(_SYNC_NEXT)>_SYNC_NEXT_LIMIT:_SYNC_NEXT.popitem(last=False)

    @contextlib.contextmanager
    def open(self, url, *, fallback=False, route='m3u', background=True, **kwargs):
        host = self._scope(url)
        route = route if route in _SYNC_ROUTES else 'm3u'
        with _SYNC_SLOTS_LOCK:
            slot = _SYNC_SLOTS.get(host)
            if slot is None:
                slot = _SyncHost()
                _SYNC_SLOTS[host] = slot
        if not background:
            until = self._until(host)
            if until > self.wall_time():
                raise SyncRateLimit(until,self.wall_time)
        with slot.turn(self.cancelled, background=background):
            for attempt, base_delay in enumerate((5,15,30,60)):
                self._wait_for_host(host)
                exposed = False
                try:
                    if getattr(self.opener,'supports_redirect_guard',False):kwargs.setdefault('redirect_guard',self.redirect_guard)
                    with self.opener(url, **kwargs) as stream:
                        exposed = True
                        yield stream
                        return
                except Exception as error:
                    if isinstance(error,SyncRateLimit) or exposed or getattr(error,'status',None) != 429:
                        raise
                    retry = _retry_after(getattr(error,'raw_retry_after',getattr(error,'retry_after',None)),self.wall_time)
                    if retry is None and not background:
                        base_delay = self._foreground_backoff(host)
                    delay = max(1,retry) if retry is not None else base_delay+self.jitter(0,base_delay/5)
                    until = self._remember(host,delay)
                    target=getattr(error,'catalog_host',host)
                    if target!=host:until=max(until,self._remember(target,delay))
                    # Headerless 429 never triggers an immediate cascade. If the
                    # *same scoped category* is throttled twice, hand off to
                    # the already-authorized M3U only after the persisted
                    # second backoff; its transport waits on the same host.
                    # Bulk/auth requests retain their existing retry rules.
                    can_fallback = fallback and (retry is not None or
                        background and route=='xtream_category' and attempt>=1)
                    strategy = 'm3u_after_cooldown' if can_fallback else 'retry_after_cooldown'
                    if not can_fallback and (not background or attempt==3 or self.waited+delay > self.max_wait):
                        strategy = 'deferred'
                    _SYNC_LOG.warning('catalog_sync host=%s route=%s status=429 retry_after_seconds=%s cooldown_seconds=%s strategy=%s',
                                      host,route,retry,math.ceil(delay),strategy)
                    if strategy != 'retry_after_cooldown':
                        raise SyncRateLimit(until,self.wall_time,allow_m3u=can_fallback) from None
                finally:
                    with _SYNC_SLOTS_LOCK:
                        _SYNC_NEXT[host] = self.clock()+self.interval
                        _SYNC_NEXT.move_to_end(host)
                        if len(_SYNC_NEXT)>_SYNC_NEXT_LIMIT:
                            now = self.clock()
                            for key,value in list(_SYNC_NEXT.items()):
                                if value <= now and len(_SYNC_NEXT)>_SYNC_NEXT_LIMIT:
                                    del _SYNC_NEXT[key]

def _expected(row):
    observed=set()
    for key in _COUNT_KEYS:
        value=row.get(key)
        if type(value) in (str,int) and re.fullmatch(r'[0-9]{1,8}',str(value)):
            observed.add(int(value))
    # Contagens declaradas conflitantes (stream_count vs channel_count) não
    # são prova de catálogo incompleto: viram "desconhecido" e a leitura
    # por categoria (autoritativa) confere as linhas reais.
    if len(observed)>1:return None
    return next(iter(observed),None)


_SURROGATE=re.compile('[\ud800-\udfff]')

def _clean_text(value):
    """Texto real do provedor sem surrogates solitários (quebram pack/preview)."""
    if not isinstance(value,str):return None
    if value.isascii() or not _SURROGATE.search(value):return value
    return _SURROGATE.sub('',value)


def _category_name(value):
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        value=str(int(value)) if isinstance(value,float) and value.is_integer() else str(value)
    if isinstance(value,list):
        value=next((v for v in value if isinstance(v,str) and v.strip()),None)
    name=_clean_text(value)
    return name.strip() if name and name.strip() else None


def _categories(kind,raw,previous,byte_limit):
    found={}
    size=0
    max_categories=budget('XTREAM_MAX_CATEGORIES')
    for entry in raw:
        # Uma categoria inválida isolada não derruba o catálogo inteiro;
        # itens dela são descartados na ingestão com o mesmo limiar.
        if not isinstance(entry,dict):continue
        try:ident=category_identifier(kind,entry.get('category_id'))
        except ValueError:continue
        # Sem nome utilizável, a categoria real (id válido) entra no balde
        # genérico já usado pelo M3U, em vez de descartar todos os itens.
        name=_category_name(entry.get('category_name')) or 'Sem categoria'
        expected=_expected(entry)
        item=dict(category_id=ident,category_name=name)
        if expected is not None:item['stream_count']=expected
        if ident in found:
            if found[ident]!=item:
                # Duplicada divergente: mantém a primeira e retira a
                # expectativa de contagem; o escopo confere as linhas.
                found[ident].pop('stream_count',None)
            continue
        found[ident]=item
        size+=len(pack(item))
        check_limit('xtream_categories',previous+len(found),max_categories,'categories',stage='xtream')
        check_limit('xtream_category_bytes',size,byte_limit,'bytes',stage='xtream')
    return found


def _explicit_categories(kind,row,names,adult_ids):
    if not isinstance(row,dict):return None
    primary=row.get('category_id')
    if kind!='live':
        category=vod_row_category(row,names,adult_ids)
        if category:return [category]
        return None
    aliases=row.get('category_ids',[])
    if not isinstance(aliases,list) or len(aliases)>32:return None
    claimed=[]
    for value in ([primary] if primary not in (None,'') else [])+aliases:
        try:ident=category_identifier(kind,value)
        except ValueError:return None
        if ident not in names:return None
        if ident not in claimed:claimed.append(ident)
    return claimed or None


_BACKDROP_FIELDS=('backdrop_path','backdrop','backdrops')
_COVER_FIELDS=('stream_icon','cover','cover_big','movie_image','poster','logo')


def _scalar(value):
    """Campo opcional só entra escalar finito; dict/list/bool/null são
    descartados (o item publica sem o campo, nunca com dado inventado)."""
    if isinstance(value,bool) or value is None:return None
    if isinstance(value,str):return _clean_text(value)
    if isinstance(value,int):return value
    if isinstance(value,float) and math.isfinite(value):return value
    return None


def _normalized(kind,row,names,adults,category):
    claimed=_explicit_categories(kind,row,names,adults)
    if claimed is None:
        # A scoped endpoint may ignore its filter. Discard unrelated rows only.
        if category is not None and isinstance(row,dict):
            values=[row.get('category_id')]+(row['category_ids'] if isinstance(row.get('category_ids'),list) else [])
            def id_text(v):
                if isinstance(v,float) and v.is_integer():v=int(v)
                return str(v).strip()
            if values[0] not in (None,'') and all(id_text(x)!=category for x in values):
                return
        raise InvalidArray()
    if category is not None and category not in claimed:return
    id_key=KINDS[kind][2]
    try:ident=category_identifier(kind,row.get(id_key))
    except ValueError:raise InvalidArray() from None
    name=row.get('name')
    if isinstance(name,(int,float)) and not isinstance(name,bool) and math.isfinite(name):
        name=str(int(name)) if isinstance(name,float) and name.is_integer() else str(name)
    name=_clean_text(name)
    if not name or not name.strip():
        raise InvalidArray()
    extension=row.get('container_extension')
    if isinstance(extension,list):
        extension=next((v for v in extension if isinstance(v,str) and v.strip()),None)
    if kind=='movie' and not SAFE_EXT.fullmatch(str(extension or 'mp4')):
        raise InvalidArray()
    # Metadados reais do provedor sem perda: além dos campos de vitrine,
    # preserva catchup/tv_archive (ao vivo), trailer, país/idioma,
    # classificação etária, ids externos e contagens de temporadas/
    # episódios que painéis Xtream emitem. Só escalar finito entra (ver
    # _scalar); nenhum campo é inventado nem credencial é copiada.
    fields=('name','title','original_title','original_name','stream_icon','cover','cover_big','movie_image','poster','logo','num','channel_number',
            'added','last_modified','year','releaseDate','releasedate','release_date','first_air_date','last_air_date',
            'rating','rating_5based','vote_average','vote_count','popularity','genre','genres',
            'duration','duration_secs','episode_run_time','plot','description','overview','tagline',
            'backdrop_path','backdrop','backdrops','seasons_count','season_count','seasons',
            'number_of_seasons','number_of_episodes','episodes_count','status','in_production',
            'container_extension','tmdb_id','imdb_id','kinopoisk_id','cast','actors','director','writer','producer',
            'country','countries','language','languages','production_company','production_companies','network','networks',
            'age_rating','content_rating','certification','parental_rating','is_adult','adult',
            'youtube_trailer','trailer','homepage','resolution','width','height','quality',
            'video_codec','audio_codec','audio_language','subtitle_language',
            'tv_archive','tv_archive_duration','catchup','catchup_days','timeshift','tvg_shift','radio')
    core={'name':name}
    for key in fields:
        if key=='name' or key not in row:continue
        value=row[key]
        if key in _BACKDROP_FIELDS:
            # Backdrop em lista de URLs é forma real do Xtream; mantém só
            # strings reais, no máximo 6, como o consumo de capas espera.
            if isinstance(value,str):value=[value]
            if isinstance(value,list):
                urls=[_clean_text(v) for v in value if isinstance(v,str) and v.strip()][:6]
                if urls:core[key]=urls
            continue
        if key in _COVER_FIELDS and isinstance(value,list):
            value=next((v for v in value if isinstance(v,str) and v.strip()),None)
        if key=='container_extension':value=extension
        value=_scalar(value)
        if value is not None and value!='':core[key]=value
    if kind=='live':
        # Snapshot preserva a identidade EPG da lista: sem
        # epg_channel_id/tvg_name o fallback XMLTV enfraquece e o
        # canal so casa por nome generico.
        for key in ('epg_channel_id','tvg_name','tvg_id','tvg-id','epg-channel-id','epg_id','xmltv_id','tvg-name'):
            value=row.get(key)
            if isinstance(value,list):
                value=next((v for v in value if isinstance(v,(str,int)) and str(v).strip()),None)
            if isinstance(value,(str,int)) and not isinstance(value,bool) and str(value).strip():
                core[key]=_clean_text(str(value).strip())[:512]
    if adult_metadata(row):core['is_adult']=True
    if kind!='live':
        # Preserve the same optional native playback hints, not arbitrary
        # nested provider fields or any playback authorization.
        def track_hints(value):
            if not isinstance(value,dict):return {}
            return {k:v for k in ('codec_name','width','height')
                    if (v:=_scalar(value.get(k))) is not None}
        for track in ('video','audio'):
            if row.get(track):core[track]=track_hints(row[track])
        info=row.get('info')
        if isinstance(info,dict):
            # Painéis embutem a ficha completa em info (plot/gênero/cast/
            # classificação/trailer): preserva os escalares conhecidos,
            # sem copiar URLs arbitrárias nem autorização de reprodução.
            core['info']={k:v for k in ('width','height','resolution','name','title',
                    'original_title','plot','description','overview','tagline','genre','genres',
                    'cast','actors','director','writer','country','language','release_date',
                    'releaseDate','releasedate','year','duration','duration_secs','episode_run_time',
                    'rating','rating_5based','vote_average','vote_count','age_rating','content_rating',
                    'certification','youtube_trailer','tmdb_id','imdb_id','status',
                    'number_of_seasons','number_of_episodes','seasons_count','quality',
                    'video_codec','audio_codec')
                          if (v:=_scalar(info.get(k))) is not None and v!=''}
            for key in _BACKDROP_FIELDS:
                value=info.get(key)
                if isinstance(value,str):value=[value]
                if isinstance(value,list):
                    urls=[_clean_text(v) for v in value if isinstance(v,str) and v.strip()][:6]
                    if urls:core['info'][key]=urls
            for track in ('video','audio'):
                if info.get(track):core['info'][track]=track_hints(info[track])
    core[id_key]=ident
    if kind=='live' and len(claimed)>1:core['category_ids']=claimed
    for key in claimed if category is None else (category,):
        yield key,ident,dict(core,category_id=key)


@dataclass
class PreparedXtream:
    counts: dict
    category_counts: dict
    pages: dict
    stage: Stage
    partial_errors: tuple = ()

    @property
    def total(self):return sum(self.counts.values())

    @property
    def empty_verified(self):return self.total==0

    @property
    def digest(self):return self.stage.digest.hexdigest()


class XtreamPreparer:
    """One bounded staged request at a time; share upstream cooldown by account."""
    def __init__(self,clock=time.monotonic,sleep=time.sleep,wall_time=time.time):
        self.clock,self.sleep,self.wall_time=clock,sleep,wall_time
        self.lock=threading.Lock()
        self.cooldowns=OrderedDict()
        self.slot=threading.BoundedSemaphore(1)

    def _endpoint(self,adapter,deadline):
        from catalog_jobs import open_catalog, catalog_timeout
        if adapter.opener is not open_catalog:return adapter.opener
        def report(status,value):
            raise ProviderCatalogHTTP(status,value)
        @contextlib.contextmanager
        def source(url):
            remaining=deadline-self.clock()
            if remaining<=0:raise CatalogSyncError('temporary',diagnostic='timeout')
            with open_catalog(url,timeout=min(catalog_timeout(),remaining),seconds=remaining,on_status=report,
                              accept_compression=True,follow_m3u_redirects=True) as stream:
                yield stream
        return source

    def prepare(self,adapter,source,*,progress=None,max_items=None,seconds=None,
                transport=None,fallback_on_rate_limit=False,detail_progress=None,auth_verified=False,
                preview_progress=None,db=None,owner='',revision='',guard=None,prioritize_home=False,batch_progress=None,allow_m3u_fast_path=False,partial_ok=False,stage_progress=None):
        account=(source.get('base'),source.get('auth'))
        scope=hashlib.sha256(json.dumps(account,sort_keys=True).encode()).digest()
        if not self.slot.acquire(blocking=False):raise CatalogSyncError('temporary',2)
        try:
            stage=Stage(db,owner,revision,guard,budget('MAX_ITEMS') if max_items is None else max_items)
            try:
                return self._prepare(adapter,source,scope,progress,stage,seconds,transport,
                                     fallback_on_rate_limit,detail_progress,auth_verified,preview_progress,prioritize_home,batch_progress,allow_m3u_fast_path,partial_ok,stage_progress)
            except BaseException:
                stage.close()
                raise
        except CatalogLimitError as error:
            raise CatalogSyncError('capacity',diagnostic=error.limit,
                                   stage=getattr(error,'stage',None)) from None
        except (InvalidArray,UnicodeError) as error:
            raise CatalogSyncError('incomplete',stage=getattr(error,'stage','parse')) from None
        finally:self.slot.release()

    def _prepare(self,adapter,source,scope,progress,stage,seconds,transport,fallback_on_rate_limit,detail_progress,auth_verified,preview_progress,prioritize_home,batch_progress,allow_m3u_fast_path,partial_ok=False,stage_progress=None):
        seconds=budget('SYNC_SECONDS') if seconds is None else max(1,min(seconds,budget('SYNC_SECONDS')))
        deadline=self.clock()+seconds
        opener=self._endpoint(adapter,deadline)
        spent=0;last=-100;pages={};counts={};category_counts={}
        scoped_requests=0
        try:scope_threshold=max(4,min(500,int(os.getenv('WV_CATALOG_XTREAM_SCOPED_THRESHOLD','24'))))
        except ValueError:scope_threshold=24
        def prefer_m3u(planned):
            # Only an explicitly authorized get.php is an alternative to the
            # provider API. An uncounted category anywhere forces a scoped
            # walk; charge the *whole* upcoming walk, not just unknown counts.
            # This also protects later kinds and refreshes, after earlier
            # categories or a failed bulk test were already processed.
            if allow_m3u_fast_path and scoped_requests+planned>=scope_threshold:
                # Record why the worker chose one stream instead of a long
                # request sequence, even at production's WARNING log level.
                with contextlib.suppress(Exception):
                    print(json.dumps(dict(event='catalog_sync_strategy',level='info',route='m3u',
                        reason='expensive_scoped_categories',completed_scoped=scoped_requests,
                        planned_scoped=planned,threshold=scope_threshold),separators=(',',':')),flush=True)
                raise CatalogSyncError('incomplete',diagnostic='m3u_stream_preferred',stage=current_stage[0])
        max_requests=budget('XTREAM_MAX_REQUESTS')
        max_response=budget('XTREAM_MAX_RESPONSE_BYTES')
        max_record=budget('XTREAM_MAX_RECORD_BYTES')
        category_limit=budget('XTREAM_MAX_CATEGORY_BYTES')
        initial_wait = transport.waited+transport.paced if transport else 0

        def cutoff():
            # Fair-use pauses do not consume the active provider-read budget.
            return deadline + (transport.waited+transport.paced-initial_wait if transport else 0)

        current_stage=['xtream_auth']
        def check_time(now):
            end=cutoff()
            if now>=end:
                log_limit('xtream_sync_seconds',now-end+seconds,seconds,'seconds',stage='xtream')
                raise CatalogSyncError('temporary',diagnostic='timeout',stage=current_stage[0])

        def consume_budget():
            nonlocal spent,last
            with self.lock:pause=self.cooldowns.get(scope)
            now=self.clock()
            if not transport and pause and pause[0]>now:
                raise CatalogSyncError(pause[1],math.ceil(pause[0]-now),stage=current_stage[0],
                                       status=429 if pause[1]=='rate_limited' else None)
            delay=0 if transport else max(0,last+.18-now)
            check_limit('xtream_requests',spent+1,max_requests,'requests',stage='xtream')
            check_time(now+delay)
            if delay:self.sleep(delay)
            spent+=1;last=self.clock()

        def remember(code,delay):
            with self.lock:
                self.cooldowns.pop(scope,None)
                self.cooldowns[scope]=(self.clock()+delay,code)
                while len(self.cooldowns)>128:self.cooldowns.popitem(last=False)

        _ACTION_STAGE={None:'xtream_auth','get_live_categories':'xtream_live_categories',
            'get_vod_categories':'xtream_movie_categories','get_series_categories':'xtream_series_categories',
            'get_live_streams':'xtream_live','get_vod_streams':'xtream_movie','get_series':'xtream_series'}
        def query(action=None,*,consume=None,optional_bulk=False,reset=None,**params):
            stage_name=_ACTION_STAGE.get(action,'xtream_items')
            current_stage[0]=stage_name
            last_status=None;last_diagnostic=None
            for attempt in range(2):
                consume_budget()
                try:
                    selected = opener
                    if transport:
                        route = ('xtream_auth' if action is None else 'xtream_categories' if action.endswith('_categories')
                                 else 'xtream_category' if params else 'xtream_bulk')
                        selected = lambda url: transport.open(url,fallback=fallback_on_rate_limit,route=route)
                    if consume is None:
                        # Only the small account status is a top-level JSON object.
                        _,value=adapter._request(source,action,opener=selected,retain_raw=False)
                    else:
                        url=adapter.request_url(source,action,params)
                        with selected(url) as stream:
                            def checked_rows():
                                for row in iter_objects(stream,max_response,max_record):
                                    if transport and transport.cancelled():raise CatalogSyncError('temporary',diagnostic='superseded',stage=stage_name)
                                    yield row
                            value=consume(checked_rows())
                    check_time(self.clock())
                    return value
                except ProviderCatalogHTTP as error:
                    last_status=error.status
                    retry=_retry_after(error.retry_after,self.wall_time)
                    if error.status==429:
                        delay=max(1,retry if retry is not None else 60)
                        remember('rate_limited',delay)
                        # Scoped fallback is permitted only after the provider's
                        # cooldown on this same account has elapsed. Never use a
                        # different account/origin to sidestep that limit.
                        if optional_bulk and not params and delay<=5 and self.clock()+delay<deadline:
                            self.sleep(delay)
                            raise _UnsupportedBulk() from None
                        raise CatalogSyncError('rate_limited',delay,status=429,stage=stage_name) from None
                    if error.status in (401,403):raise CatalogSyncError('unauthorized',status=error.status,stage=stage_name,profiles_tried=error.profiles_tried) from None
                    if optional_bulk and error.status in _BULK_UNSUPPORTED:raise _UnsupportedBulk() from None
                    if (action is None or str(action).endswith('_categories')) and error.status in (404,405,501):
                        raise CatalogSyncError('incomplete',diagnostic='api_unsupported',status=error.status,stage=stage_name,profiles_tried=error.profiles_tried) from None
                    if error.status not in _TEMPORARY:raise CatalogSyncError('incomplete',status=error.status,stage=stage_name,profiles_tried=error.profiles_tried) from None
                    if retry and retry>2:
                        remember('temporary',retry)
                        raise CatalogSyncError('temporary',retry,status=error.status,stage=stage_name) from None
                    delay=max(1,retry or 0)
                except (CatalogSyncError,CatalogStoragePressure) as error:
                    if isinstance(error,CatalogSyncError) and not getattr(error,'stage',None):
                        error.stage=stage_name
                    raise
                except CatalogLimitError as error:
                    if optional_bulk and error.limit in ('xtream_response_bytes','xtream_bytes','xtream_wire_bytes'):
                        raise _UnsupportedBulk() from None
                    error.stage=stage_name
                    raise
                except InvalidArray as error:
                    if optional_bulk:raise _UnsupportedBulk() from None
                    error.stage=stage_name
                    raise
                except OSError as error:
                    if catalog_storage_error(error):raise
                    last_diagnostic='timeout' if isinstance(error,TimeoutError) else 'connection'
                    delay=1
                except ValueError as error:
                    diagnostic=getattr(error,'code',None)
                    if diagnostic in ('dns','ssl','redirect_blocked','connection','invalid_source','unsupported_encoding'):
                        raise CatalogSyncError('temporary',diagnostic=diagnostic,status=getattr(error,'status',None),stage=stage_name,profiles_tried=getattr(error,'profiles_tried',None)) from None
                    if diagnostic=='timeout' or str(error)=='Tempo limite de importação atingido':
                        last_diagnostic='timeout';last_status=getattr(error,'status',408);delay=1
                    elif action is None and str(error)=='Resposta Xtream inválida':
                        raise CatalogSyncError('incomplete',diagnostic='api_unsupported',stage=stage_name) from None
                    elif str(error) in ('Transferência HTTP incompleta','Catálogo comprimido incompleto',
                                        'Catálogo comprimido inválido','Resposta Xtream inválida'):
                        raise CatalogSyncError('incomplete',diagnostic='incomplete',stage=stage_name) from None
                    elif str(error)!='Falha de conexão com a origem do catálogo':
                        raise CatalogSyncError('incomplete',stage=stage_name) from None
                    else:
                        last_diagnostic='connection'
                        if getattr(error,'status',None):last_status=error.status
                        delay=1
                if attempt:raise CatalogSyncError('temporary',delay,diagnostic=last_diagnostic,status=last_status,stage=stage_name) from None
                check_time(self.clock()+delay)
                # A broken socket may have delivered complete batches. Never
                # merge a partial first answer with its replacement.
                if reset:reset()
                self.sleep(delay)

        if stage_progress:stage_progress('xtream_auth')
        if not auth_verified:
            auth=query()
            user=auth.get('user_info') if isinstance(auth,dict) else None
            if not isinstance(user,dict):raise CatalogSyncError('incomplete',diagnostic='api_unsupported',stage='xtream_auth')
            auth=user.get('auth')
            authorized=auth is True or str(auth).strip().lower() in ('1','true')
            status=user.get('status')
            # Status ausente com auth válido é forma real de painel; status
            # presente precisa ser Active (expirado/banido não autoriza).
            if not authorized:
                raise CatalogSyncError('unauthorized',stage='xtream_auth')
            if status is not None and str(status).strip().lower()!='active':
                raise CatalogSyncError('unauthorized',diagnostic='account_inactive',stage='xtream_auth')
        partial_errors=[]
        for kind in (('movie','series','live') if prioritize_home else tuple(KINDS)):
            category_action,item_action,id_key=KINDS[kind]
            checkpoint=stage.checkpoint()
            try:
                previous=sum(map(len,category_counts.values()))
                checkpoint=stage.checkpoint()
                if stage_progress:stage_progress('xtream_'+kind+'_categories')
                categories=query(category_action,consume=lambda rows:_categories(kind,rows,previous,category_limit))
                if stage_progress:stage_progress('xtream_'+kind)
                expected={key:_expected(row) for key,row in categories.items()}
                # When any count is missing, the bulk response cannot be
                # verified. Avoid an expensive category waterfall even if only
                # one count is missing or this is the second/third catalogue kind.
                if any(total is None for total in expected.values()):
                    prefer_m3u(len(categories))
                adults=frozenset(key for key,row in categories.items() if adult_category(row['category_name']))
                visibility={key:(0 if kind!='live' and channel_group(row['category_name'])
                                 else 2 if key in adults else 1) for key,row in categories.items()}
                sizes=dict.fromkeys(categories,0)
                checkpoint=stage.checkpoint()
                seen_preview=set();preview_done=False
                skipped={'total':0,'by_cat':{}}

                def ingest(rows,category=None):
                    nonlocal preview_done
                    batch=[]
                    batch_bytes=0
                    for raw in rows:
                        try:
                            normalized=list(_normalized(kind,raw,categories,adults,category))
                        except InvalidArray:
                            # Um item inválido isolado é descartado (limiar
                            # conferido no fim do tipo); massa inválida falha.
                            skipped['total']+=1
                            if category is not None:
                                skipped['by_cat'][category]=skipped['by_cat'].get(category,0)+1
                            continue
                        for key,ident,row in normalized:
                            if preview_progress and not preview_done and visibility[key]==1 and not adult_metadata(row) and len(seen_preview)<40 and ident not in seen_preview:
                                # Preview é vitrine, nunca pode derrubar a importação.
                                try:
                                    accepted=preview_progress(kind,row['name'],categories[key]['category_name'],
                                                     row.get('stream_icon') or row.get('cover'))
                                except Exception:
                                    accepted=False;preview_done=True
                                if accepted is not False:seen_preview.add(ident)
                                if accepted=='full':preview_done=True
                            try:
                                payload=pack(row)
                                sort_fields=index_fields(row)
                            except (TypeError,ValueError,UnicodeError,OverflowError,RecursionError):
                                skipped['total']+=1
                                if category is not None:
                                    skipped['by_cat'][category]=skipped['by_cat'].get(category,0)+1
                                continue
                            batch.append((key,ident,sort_fields,2 if visibility[key] and (adult_metadata(row) or any(k in adults for k in row.get('category_ids',[]))) else visibility[key],payload))
                            batch_bytes+=len(payload)
                            if len(batch)>=BATCH or batch_bytes>=BATCH_BYTES:
                                skipped['total']+=stage.write(kind,sizes,batch) or 0
                                if batch_progress:batch_progress(stage.total)
                                check_time(self.clock())
                                batch=[];batch_bytes=0
                    if batch:
                        skipped['total']+=stage.write(kind,sizes,batch) or 0
                        if batch_progress:batch_progress(stage.total)

                if not categories:
                    def empty(rows):
                        # None é sentinela de registro descartado, não ausência:
                        # qualquer linha (válida ou descartada) nega o vazio.
                        for _row in rows:raise InvalidArray()
                    query(item_action,consume=empty)
                else:
                    verified=False
                    def reset_bulk():
                        stage.reset(kind,checkpoint)
                        sizes.update(dict.fromkeys(categories,0))
                        skipped['total']=0;skipped['by_cat']={}

                    if all(total is not None for total in expected.values()):
                        try:
                            query(item_action,consume=ingest,optional_bulk=True,reset=reset_bulk)
                            missing=sum(max(0,expected[key]-sizes[key]) for key in categories)
                            verified=(all(sizes[key]<=expected[key] for key in categories)
                                      and missing<=skipped['total']
                                      and skipped['total']<=max(2,(sum(expected.values()))//200))
                        except _UnsupportedBulk:
                            pass
                        if not verified:reset_bulk()
                    if not verified:
                        prefer_m3u(len(categories))
                        scoped_requests+=len(categories)
                        for key in (sorted(categories,key=lambda k: visibility[k]!=1) if prioritize_home else categories):
                            before_page=stage.checkpoint()
                            def reset_page():
                                stage.reset(kind,before_page,category=key)
                                sizes[key]=0
                                skipped['total']-=skipped['by_cat'].pop(key,0)
                            query(item_action,category_id=key,consume=lambda rows:ingest(rows,key),reset=reset_page)
                            if expected[key] is not None and not (
                                    expected[key]-skipped['by_cat'].get(key,0)<=sizes[key]<=expected[key]):
                                raise CatalogSyncError('incomplete',stage='xtream_'+kind)
                if skipped['total']>max(2,(sum(sizes.values())+skipped['total'])//200):
                    raise CatalogSyncError('incomplete',stage='xtream_'+kind)
                counts[kind]=stage.total-checkpoint[1]
                category_counts[kind]=sizes
                for key,row in categories.items():row['stream_count']=sizes[key]
                payload=pack(list(categories.values()))
                stage.charge(payload)
                pages[(category_action,())]=payload
                if detail_progress:
                    detail_progress(dict(
                        {('movies' if k=='movie' else k):value for k,value in counts.items()},
                        categories=sum(map(len,category_counts.values())),total=sum(counts.values())))
                if progress:progress(sum(counts.values()))
            except (CatalogSyncError,InvalidArray) as kind_error:
                # Auth + itens de outros tipos publicam parcial (o chamador
                # decide shrink/M3U); 429/cancelado/fast-path abortam na hora
                # para não martelar o provedor nem perder o cooldown.
                if (not partial_ok or isinstance(kind_error,CatalogSyncError) and
                        (kind_error.code=='rate_limited' or kind_error.diagnostic in
                         ('superseded','host_busy','m3u_stream_preferred'))):
                    raise
                if isinstance(kind_error,CatalogLimitError):
                    kind_error=CatalogSyncError('capacity',diagnostic=kind_error.limit,
                                                stage=getattr(kind_error,'stage',None) or 'xtream_'+kind)
                elif isinstance(kind_error,InvalidArray):
                    kind_error=CatalogSyncError('incomplete',stage=getattr(kind_error,'stage',None) or 'xtream_'+kind)
                stage.reset(kind,checkpoint)
                counts[kind]=0;category_counts[kind]={}
                pages[(category_action,())]=pack([])
                partial_errors.append(kind_error)
                if detail_progress:
                    detail_progress(dict(
                        {('movies' if k=='movie' else k):value for k,value in counts.items()},
                        categories=sum(map(len,category_counts.values())),total=sum(counts.values())))
                if progress:progress(sum(counts.values()))
        if partial_errors and not sum(counts.values()):
            first=partial_errors[0]
            first.counts=dict(counts)
            raise first
        from vod_grouped_index import xt_build_stage
        xt_build_stage(stage,pages)
        return PreparedXtream(counts,category_counts,pages,stage,tuple(partial_errors))


def migrate_snapshot(db):
    # Individual DDL statements preserve the caller's transaction.
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_sync_meta(
        owner TEXT PRIMARY KEY, revision TEXT NOT NULL, digest TEXT NOT NULL, summary TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_sync_pages(
        owner TEXT NOT NULL, revision TEXT NOT NULL, action TEXT NOT NULL,
        params TEXT NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(owner,revision,action,params)
    ) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_sync_live_categories(
        owner TEXT NOT NULL, revision TEXT NOT NULL, category TEXT NOT NULL, label TEXT NOT NULL, total INTEGER NOT NULL,
        PRIMARY KEY(owner,revision,category)
    ) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_sync_live_chunks(
        owner TEXT NOT NULL, revision TEXT NOT NULL, category TEXT NOT NULL, first INTEGER NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(owner,revision,category,first)
    ) WITHOUT ROWID""")

    migrate_index(db)

    # Removal or replacement through an older application path must not leave
    # unreachable staged data consuming the hosted catalogue volume.
    operations=(
        ("delete", "AFTER DELETE ON direct_playlists"),
        ("update", "AFTER UPDATE OF revision ON direct_playlists WHEN OLD.revision<>NEW.revision"),
    )
    for event,clause in operations:
        db.execute("CREATE TRIGGER IF NOT EXISTS xtream_sync_retire_"+event+" "+clause+" BEGIN "
                   +" ".join("DELETE FROM "+table+" WHERE owner=OLD.owner AND revision=OLD.revision;"
                             for table in ('xtream_sync_pages','xtream_sync_meta','xtream_sync_live_chunks','xtream_sync_live_categories'))
                   +" END")


def _params_key(params):
    return json.dumps(tuple(sorted(params.items() if isinstance(params,dict) else params)),separators=(',',':'))


def queued_refresh_source(source):
    """Rebuild the protected source reference only from settled server config."""
    from xtream_direct import source_from_m3u
    url=source['base']+'/get.php?'+provider_query(dict(source['auth'],type='m3u_plus',output=source['output']))
    if source_from_m3u(url)!=source:raise CatalogSyncError('unauthorized')
    return url


def canonical_cat_key(kind,category):
    return kind+':'+category_identifier(kind,category)


def save_snapshot(db,owner,revision,snapshot):
    """Publish in the caller's transaction alongside its active revision."""
    delete_snapshot(db,owner)
    summary=dict(counts=snapshot.counts,total=snapshot.total,empty_verified=snapshot.empty_verified,
                 categories={kind:{key:dict(cat_key=canonical_cat_key(kind,key),count=count)
                                   for key,count in rows.items()}
                             for kind,rows in snapshot.category_counts.items()})
    db.execute('INSERT INTO xtream_sync_meta VALUES (?,?,?,?)',
               (owner,revision,snapshot.digest,json.dumps(summary,separators=(',',':'))))
    db.executemany('INSERT INTO xtream_sync_pages VALUES (?,?,?,?,?)',
        [(owner,revision,action,_params_key(params),data) for (action,params),data in snapshot.pages.items()])
    stage=snapshot.stage
    if stage.private:
        copy_index(db,stage.db,stage.id,owner,revision)
    index=db.execute('SELECT id FROM xtream_collections WHERE owner=? AND revision=?',
                     (owner,revision)).fetchone()
    if not index or (not stage.private and index[0]!=stage.id):
        raise CatalogSyncError('incomplete')
    # Verify all committed batches in this transaction before exposing the revision.
    expected={(kind,key):n for kind,groups in snapshot.category_counts.items() for key,n in groups.items() if n}
    saved={(kind,key):n for kind,key,n in db.execute('''SELECT kind,category,count(*)
        FROM xtream_entries WHERE collection=? GROUP BY kind,category''',(index[0],))}
    if saved!=expected:raise CatalogSyncError('incomplete')
    for cat in json.loads(snapshot.pages[('get_live_categories',())]):
        db.execute('INSERT INTO xtream_sync_live_categories VALUES (?,?,?,?,?)',
                   (owner,revision,cat['category_id'],cat['category_name'],cat['stream_count']))


def delete_snapshot(db,owner):
    for table in ('xtream_sync_pages','xtream_sync_meta','xtream_sync_live_chunks','xtream_sync_live_categories'):
        db.execute('DELETE FROM '+table+' WHERE owner=?',(owner,))


def _managed(db,owner,revision,summary=False):
    columns="s.digest,s.summary" if summary else "1"
    return db.execute("""SELECT """+columns+""" FROM xtream_sync_meta s JOIN direct_playlists d
        ON d.owner=s.owner AND d.revision=s.revision WHERE s.owner=? AND s.revision=?""",
        (owner,revision)).fetchone()


def lookup_summary(connect,owner,revision):
    with connect() as db:row=_managed(db,owner,revision,summary=True)
    if row is None:return None
    summary=json.loads(row[1])
    return dict(summary,digest=row[0],revision=revision)


def lookup_snapshot(connect,owner,revision,action,params):
    if action not in _SNAPSHOT_ACTIONS:return None
    with connect() as db:
        db.execute('BEGIN')
        if _managed(db,owner,revision) is None:return None
        if action in _ITEM_KINDS:
            index=db.execute("""SELECT c.id,m.summary FROM xtream_collections c JOIN xtream_sync_meta m
                USING(owner,revision) WHERE owner=? AND revision=?""",(owner,revision)).fetchone()
            if index:
                kind=_ITEM_KINDS[action]
                category=params.get('category_id')
                groups=json.loads(index[1])['categories'][kind]
                if params and (set(params)!={'category_id'} or category not in groups):
                    raise CatalogSyncError('incomplete')
                return None,IndexedRows(connect,owner,revision,index[0],kind,category,
                                        {key:group['count'] for key,group in groups.items()})
        row=db.execute("""SELECT payload FROM xtream_sync_pages WHERE owner=? AND revision=? AND action=? AND params=?""",
            (owner,revision,action,_params_key(params))).fetchone()
    # Missing managed catalog operations do not silently change the selected source.
    if row is None:raise CatalogSyncError('incomplete')
    try:decoded=json.loads(row[0])
    except (TypeError,ValueError,UnicodeError):raise CatalogSyncError('incomplete') from None
    if not isinstance(decoded,list):raise CatalogSyncError('incomplete')
    return row[0],decoded


def lookup_live_window(connect,owner,revision,category,start,limit):
    with connect() as db:
        db.execute('BEGIN')
        if _managed(db,owner,revision) is None:return None
        cat=db.execute("""SELECT label,total FROM xtream_sync_live_categories
            WHERE owner=? AND revision=? AND category=?""",(owner,revision,category)).fetchone()
        if not cat:raise ValueError('Categoria não autorizada')
        index=db.execute('SELECT id FROM xtream_collections WHERE owner=? AND revision=?',(owner,revision)).fetchone()
        if index:
            items=[json.loads(r[0]) for r in db.execute("""SELECT payload FROM xtream_entries
                WHERE collection=? AND kind='live' AND category=? AND pos>=? ORDER BY pos LIMIT ?""",
                (index[0],category,start,limit))]
            if len(items)!=max(0,min(limit,cat[1]-start)):raise CatalogSyncError('incomplete')
            return cat[0],cat[1],items
        first=start//100*100
        chunks=db.execute("""SELECT payload FROM xtream_sync_live_chunks
            WHERE owner=? AND revision=? AND category=? AND first IN (?,?)
            ORDER BY first""",(owner,revision,category,first,first+100)).fetchall()
    rows=[row for chunk in chunks for row in json.loads(chunk[0])]
    items=rows[start-first:start-first+limit]
    if len(items)!=max(0,min(limit,cat[1]-start)):raise CatalogSyncError('incomplete')
    return cat[0],cat[1],items


def lookup_live_station_window(connect,owner,revision,category,start,limit,parental_filter=False):
    """Use the published live namespace only, without a provider call per category."""
    from live_station_index import station_window, xtream_adult
    from parental_categories import adult_category
    with connect() as db:
        db.execute('BEGIN')
        managed=_managed(db,owner,revision,summary=True)
        if managed is None:return None
        names={row[0]:row[1] for row in db.execute(
            'SELECT category,label FROM xtream_sync_live_categories WHERE owner=? AND revision=?',(owner,revision))}
        if category is not None and category not in names:raise ValueError('Categoria não autorizada')
        declared=json.loads(managed[1]).get('categories',{}).get('live',{})
        order={key:pos for pos,key in enumerate(declared)}
        # A stable fallback for historical snapshots with no category ordering.
        for key in names:
            if key not in order:order[key]=len(order)
        db.create_function('wv_live_category_order',1,lambda key:order.get(key,len(order)),deterministic=True)
        db.create_function('wv_live_category_adult',1,lambda key:int(adult_category(names.get(key,''))),deterministic=True)
        db.create_function('wv_live_item_adult',1,lambda payload:int(xtream_adult(json.loads(payload),names)),deterministic=True)
        index=db.execute('SELECT id FROM xtream_collections WHERE owner=? AND revision=?',(owner,revision)).fetchone()
        if index:
            raw="""SELECT wv_live_category_order(e.category)*1000000000+e.pos AS ord,
                e.pos AS locator,e.category,c.label,json_extract(e.payload,'$.name') AS name
                FROM xtream_entries e JOIN xtream_sync_live_categories c ON c.owner=? AND c.revision=? AND c.category=e.category
                WHERE e.collection=? AND e.kind='live'"""
            args=[owner,revision,index[0]];col='e.category';payload='e.payload'
        else:
            raw="""SELECT wv_live_category_order(ch.category)*1000000000+ch.first+CAST(j.key AS INTEGER) AS ord,
                ch.first+CAST(j.key AS INTEGER) AS locator,ch.category,c.label,json_extract(j.value,'$.name') AS name
                FROM xtream_sync_live_chunks ch JOIN xtream_sync_live_categories c
                ON c.owner=ch.owner AND c.revision=ch.revision AND c.category=ch.category,
                json_each(ch.payload) j WHERE ch.owner=? AND ch.revision=?"""
            args=[owner,revision];col='ch.category';payload='j.value'
        if category is not None:raw+=' AND '+col+'=?';args.append(category)
        if parental_filter:raw+=' AND NOT wv_live_category_adult('+col+') AND NOT wv_live_item_adult('+payload+')'
        records,count,sources,nxt=station_window(db,raw,args,start,limit)
        rows=[];chunks={}
        for record in records:
            pos,cat,label,key=record[2:6]
            if index:
                item=db.execute("SELECT payload FROM xtream_entries WHERE collection=? AND kind='live' AND category=? AND pos=?",(index[0],cat,pos)).fetchone()
                if not item:raise CatalogSyncError('incomplete')
                row=json.loads(item[0])
            else:
                first=db.execute('SELECT MAX(first) FROM xtream_sync_live_chunks WHERE owner=? AND revision=? AND category=? AND first<=?',(owner,revision,cat,pos)).fetchone()[0]
                if (cat,first) not in chunks:
                    chunk=db.execute('SELECT payload FROM xtream_sync_live_chunks WHERE owner=? AND revision=? AND category=? AND first=?',(owner,revision,cat,first)).fetchone()
                    if not chunk:raise CatalogSyncError('incomplete')
                    chunks[(cat,first)]=json.loads(chunk[0])
                row=chunks[(cat,first)][pos-first]
            rows.append((dict(row,_wv_adult=xtream_adult(row,names)),cat,label,key))
        return rows,count,sources,nxt


def lookup_legacy_live_identity(connect,owner,revision,ident):
    # Only old published chunk revisions lack the ID-addressable index. No
    # request to the provider: scan the bounded authorized immutable chunks.
    with connect() as db:
        db.execute('BEGIN')
        if _managed(db,owner,revision) is None:return None
        if db.execute('SELECT 1 FROM xtream_collections WHERE owner=? AND revision=?',(owner,revision)).fetchone():return None
        rows=[]
        for chunk in db.execute('SELECT payload FROM xtream_sync_live_chunks WHERE owner=? AND revision=?',(owner,revision)):
            rows.extend(row for row in json.loads(chunk[0]) if str(row.get('stream_id'))==ident)
        return rows


_ITEM_KINDS={items:kind for kind,(_,items,_) in KINDS.items()}
_SNAPSHOT_ACTIONS=frozenset(action for category,items,_ in KINDS.values() for action in (category,items))


def install_validated(adapter,owner,revision,source,snapshot):
    """Best-effort accelerate real pages after transaction; never modify SQLite."""
    fingerprint=hmac.digest(adapter.secret,json.dumps(source,sort_keys=True).encode(),'sha256')
    # Only standalone, cache-sized validations need the original in-memory API.
    stage=snapshot.stage
    if not stage.private or stage.size*2>adapter.cache_bytes:
        adapter.invalidate(owner)
        return False
    pages=dict(snapshot.pages)
    for kind,(_,action,_) in KINDS.items():
        bulk=bytearray(b'[')
        for key in snapshot.category_counts[kind]:
            rows=stage.db.execute("""SELECT payload FROM xtream_entries
                 WHERE collection=? AND kind=? AND category=? ORDER BY pos""",(stage.id,kind,key))
            page=b'['+b','.join(row[0] for row in rows)+b']'
            pages[(action,(('category_id',key),))]=page
            if len(page)>2:
                if len(bulk)>1:bulk.extend(b',')
                bulk.extend(page[1:-1])
        bulk.extend(b']')
        pages[(action,())]=bytes(bulk)
    size=sum(len(data) for data in pages.values())
    with adapter.lock:
        adapter._invalidate_locked(owner)
        if size>adapter.cache_bytes:return False
        while adapter.cache and adapter.used+size>adapter.cache_bytes:
            _,(_,evicted)=adapter.cache.popitem(last=False)
            adapter.used-=len(evicted);adapter.metrics['evictions']+=1
        stamp=time.monotonic()
        for (action,params),data in pages.items():
            adapter.cache[(owner,revision,fingerprint,action,params)]=(stamp,data)
        adapter.used+=size
    return True

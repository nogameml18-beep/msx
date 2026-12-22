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
from urllib.parse import urlencode, urlsplit
from weakref import WeakValueDictionary

from parental_categories import adult_category
from catalog_limits import CatalogLimitExceeded, configured, enforce, diagnostic
from xtream_direct import (KINDS, MAX_RESPONSE, SAFE_EXT, SAFE_ID,
                            category_identifier, vod_row_category)

MAX_ITEMS=250000
MAX_REQUESTS=1024
MAX_STAGED_BYTES=64*1024*1024
DEFAULT_SECONDS=180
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

    def __init__(self,code,retry_after=None):
        super().__init__(self.TEXT[code])
        self.code=code
        self.retry_after=retry_after


class XtreamCapacity(CatalogSyncError):
    """A measured, local staging ceiling, not an HTTP throttle."""
    def __init__(self, limit):
        super().__init__('capacity')
        self.limit=limit
        self.minimum_counts={}


def capacity(limit,current,ceiling):
    try:enforce(limit,current,ceiling)
    except CatalogLimitExceeded as error:raise XtreamCapacity(error.limit) from None


class ProviderCatalogHTTP(ValueError):
    """Only emitted by the trusted source transport."""
    def __init__(self,status,retry_after=None):
        super().__init__('Resposta HTTP do provedor indisponível.')
        self.status=status
        self.retry_after=retry_after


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
        super().__init__('temporary', 1)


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


def media_host_retry_after(connect, url):
    """Use the durable import cooldown without a SQLite read per HLS segment."""
    host=SyncTransport._host(url)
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


def note_media_host_throttle(connect,url,delay):
    return _persist_host_deadline(connect,SyncTransport._host(url),time.time(),delay,media=True)


class SyncTransport:
    """Serialize the entire body by hostname, not by device or credentials.

    SQLite deadlines survive restarts. The FIFO and pacing apply to all jobs
    in the existing single-process catalog worker. No playback changes.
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

    def _until(self, host):
        with self.connect() as db:
            return _read_host_deadline(db,host)

    def cooldown(self, url):
        return max(0, math.ceil(self._until(self._host(url))-self.wall_time()))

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
    def open(self, url, *, fallback=False, route='m3u', background=True, **kwargs):
        host = self._host(url)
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
                    with self.opener(url, **kwargs) as stream:
                        exposed = True
                        yield stream
                        return
                except Exception as error:
                    if exposed or getattr(error,'status',None) != 429:
                        raise
                    retry = _retry_after(getattr(error,'raw_retry_after',getattr(error,'retry_after',None)),self.wall_time)
                    if retry is None and not background:
                        base_delay = self._foreground_backoff(host)
                    delay = max(1,retry) if retry is not None else base_delay+self.jitter(0,base_delay/5)
                    until = self._remember(host,delay)
                    can_fallback = fallback and retry is not None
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
    if len(observed)>1:raise CatalogSyncError('incomplete')
    return next(iter(observed),None)


def _categories(kind,raw):
    if not isinstance(raw,list):raise CatalogSyncError('incomplete')
    found={}
    for entry in raw:
        if not isinstance(entry,dict):raise CatalogSyncError('incomplete')
        try:ident=category_identifier(kind,entry.get('category_id'))
        except ValueError:raise CatalogSyncError('incomplete') from None
        name=entry.get('category_name')
        if not isinstance(name,str) or not name.strip():raise CatalogSyncError('incomplete')
        expected=_expected(entry)
        item=dict(category_id=ident,category_name=name)
        if expected is not None:item['stream_count']=expected
        if ident in found and found[ident]!=item:raise CatalogSyncError('incomplete')
        found[ident]=item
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


def _rows(kind,raw,names,*,category=None,strict=True):
    if not isinstance(raw,list):return None
    capacity('xtream_response_items',len(raw),MAX_ITEMS)
    id_key=KINDS[kind][2]
    allowed=tuple(names)
    adults=frozenset(n for n,data in names.items() if adult_category(data['category_name']))
    by_category={n:{} for n in ([category] if category is not None else allowed)}
    for row in raw:
        claimed=_explicit_categories(kind,row,names,adults)
        if claimed is None:
            if not strict and isinstance(row,dict):
                # A scoped endpoint may ignore its filter. Discard clearly
                # unrelated categories, never a malformed member of this one.
                values=[row.get('category_id')]+(row['category_ids'] if isinstance(row.get('category_ids'),list) else [])
                if values and values[0] not in (None,'') and all(str(x).strip()!=category for x in values):continue
            return None
        ident=str(row.get(id_key,''))
        if category is not None and category not in claimed:continue
        if not SAFE_ID.fullmatch(ident) or not isinstance(row.get('name'),str) or not row['name'].strip():
            return None
        if kind=='movie' and not SAFE_EXT.fullmatch(str(row.get('container_extension') or 'mp4')):return None
        fields=('name','title','original_title','stream_icon','cover','cover_big','movie_image','poster','logo','num','channel_number',
                'added','last_modified','year','releaseDate','releasedate','rating','rating_5based','genre',
                'duration','plot','backdrop_path','backdrop','backdrops','seasons_count','season_count','seasons',
                'container_extension','tmdb_id','cast','actors','director','resolution','width','height',
                'video_codec','audio_codec')
        core={key:row[key] for key in fields if key in row}
        if kind!='live':
            # Preserve the same optional native playback hints, not arbitrary
            # nested provider fields or any playback authorization.
            def track_hints(value):
                return {k:value[k] for k in ('codec_name','width','height') if k in value} if isinstance(value,dict) else {}
            for track in ('video','audio'):
                if row.get(track):core[track]=track_hints(row[track])
            info=row.get('info')
            if isinstance(info,dict):
                core['info']={key:info[key] for key in ('width','height','resolution') if key in info}
                for track in ('video','audio'):
                    if info.get(track):core['info'][track]=track_hints(info[track])
        core[id_key]=ident
        if kind=='live' and len(claimed)>1:core['category_ids']=claimed
        for key in claimed:
            if key not in by_category:continue
            normalized=dict(core,category_id=key)
            existing=by_category[key].get(ident)
            if existing is not None and existing!=normalized:return None
            by_category[key][ident]=normalized
    return {key:list(rows.values()) for key,rows in by_category.items()}


@dataclass
class PreparedXtream:
    counts: dict
    category_counts: dict
    pages: dict

    @property
    def total(self):return sum(self.counts.values())

    @property
    def empty_verified(self):return self.total==0

    @property
    def digest(self):
        digest=hashlib.sha256()
        for (action,params),payload in sorted(self.pages.items()):
            key=json.dumps((action,params),separators=(',',':')).encode()
            digest.update(hashlib.sha256(key).digest())
            digest.update(hashlib.sha256(payload).digest())
        return digest.hexdigest()


class XtreamPreparer:
    """One bounded staged request at a time; share upstream cooldown by account."""
    def __init__(self,clock=time.monotonic,sleep=time.sleep,wall_time=time.time):
        self.clock,self.sleep,self.wall_time=clock,sleep,wall_time
        self.lock=threading.Lock()
        self.cooldowns=OrderedDict()
        self.slot=threading.BoundedSemaphore(1)

    def _endpoint(self,adapter,deadline):
        from catalog_jobs import open_catalog
        if adapter.opener is not open_catalog:return adapter.opener
        def report(status,value):
            raise ProviderCatalogHTTP(status,value)
        @contextlib.contextmanager
        def source(url):
            remaining=deadline-self.clock()
            if remaining<=0:raise CatalogSyncError('temporary')
            with open_catalog(url,timeout=min(7,remaining),seconds=remaining,on_status=report) as stream:
                yield stream
        return source

    def prepare(self,adapter,source,*,progress=None,max_items=None,seconds=None,
                transport=None,fallback_on_rate_limit=False,detail_progress=None,auth_verified=False,preview_progress=None):
        # Cap the in-memory direct snapshot; larger sources are sent to
        # the streaming M3U importer by the owning job. Never grow RAM by
        # silently accepting a multi-million-row in-memory direct index.
        max_items=configured('WV_CATALOG_XTREAM_MAX_ITEMS',MAX_ITEMS,MAX_ITEMS) if max_items is None else min(MAX_ITEMS,max_items)
        seconds=configured('WV_CATALOG_XTREAM_MAX_SECONDS',DEFAULT_SECONDS,1800) if seconds is None else seconds
        # Only use a previously allowlisted source supplied by the caller.
        account=(source.get('base'),source.get('auth'))
        scope=hashlib.sha256(json.dumps(account,sort_keys=True).encode()).digest()
        if not self.slot.acquire(blocking=False):raise CatalogSyncError('temporary',2)
        minimum_counts={}
        try:return self._prepare(adapter,source,scope,progress,max_items,seconds,transport,fallback_on_rate_limit,detail_progress,auth_verified,preview_progress,minimum_counts)
        except XtreamCapacity as error:
            error.minimum_counts=dict(minimum_counts)
            raise
        finally:self.slot.release()

    def _prepare(self,adapter,source,scope,progress,max_items,seconds,transport,fallback_on_rate_limit,detail_progress,auth_verified,preview_progress,minimum_counts):
        duration=max(1,min(seconds,1800))
        started=self.clock()
        deadline=started+duration
        max_response=configured('WV_CATALOG_XTREAM_MAX_RESPONSE_BYTES',MAX_RESPONSE,32*1024*1024)
        max_staged=configured('WV_CATALOG_XTREAM_MAX_STAGED_BYTES',MAX_STAGED_BYTES,128*1024*1024)
        max_requests=configured('WV_CATALOG_XTREAM_MAX_REQUESTS',MAX_REQUESTS,5000)
        max_categories=configured('WV_CATALOG_XTREAM_MAX_CATEGORIES',5000,10000)
        opener=self._endpoint(adapter,deadline)
        spent=0;last=-100;pages={};counts={};category_counts={};staged=0
        initial_wait = transport.waited+transport.paced if transport else 0

        def cutoff():
            # Fair-use pauses do not consume the active provider-read budget.
            return deadline + (transport.waited+transport.paced-initial_wait if transport else 0)
        def save(action,params,value):
            nonlocal staged
            payload=json.dumps(value,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()
            staged+=len(payload)
            capacity('xtream_staged_bytes',staged,max_staged)
            if params:capacity('xtream_scoped_page_bytes',len(payload),max_response)
            pages[(action,tuple(sorted(params.items())))]=payload

        def consume_budget():
            nonlocal spent,last
            with self.lock:pause=self.cooldowns.get(scope)
            now=self.clock()
            if not transport and pause and pause[0]>now:
                raise CatalogSyncError(pause[1],math.ceil(pause[0]-now))
            delay=0 if transport else max(0,last+.18-now)
            capacity('xtream_requests',spent+1,max_requests)
            if now+delay>=cutoff():
                diagnostic('xtream_sync_milliseconds',int((duration+now+delay-cutoff())*1000),int(duration*1000))
                raise CatalogSyncError('temporary')
            if delay:self.sleep(delay)
            spent+=1;last=self.clock()

        def remember(code,delay):
            with self.lock:
                self.cooldowns.pop(scope,None)
                self.cooldowns[scope]=(self.clock()+delay,code)
                while len(self.cooldowns)>128:self.cooldowns.popitem(last=False)

        def query(action=None,*,optional_bulk=False,**params):
            for attempt in range(2):
                consume_budget()
                try:
                    selected = opener
                    if transport:
                        route = ('xtream_auth' if action is None else 'xtream_categories' if action.endswith('_categories')
                                 else 'xtream_category' if params else 'xtream_bulk')
                        selected = lambda url: transport.open(url,fallback=fallback_on_rate_limit,route=route)
                    _,value=adapter._request(source,action,max_bytes=max_response,opener=selected,retain_raw=False,**params)
                    now=self.clock()
                    if now>=cutoff():
                        diagnostic('xtream_sync_milliseconds',int((duration+now-cutoff())*1000),int(duration*1000))
                        raise CatalogSyncError('temporary')
                    return value
                except ProviderCatalogHTTP as error:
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
                        raise CatalogSyncError('rate_limited',delay) from None
                    if error.status in (401,403):raise CatalogSyncError('unauthorized') from None
                    if optional_bulk and error.status in _BULK_UNSUPPORTED:raise _UnsupportedBulk() from None
                    if error.status not in _TEMPORARY:raise CatalogSyncError('incomplete') from None
                    if retry and retry>2:
                        remember('temporary',retry)
                        raise CatalogSyncError('temporary',retry) from None
                    delay=max(1,retry or 0)
                except CatalogSyncError:
                    raise
                except CatalogLimitExceeded as error:
                    # Oversized unfiltered response may still fit in category
                    # pages; use scoped transport without bypassing cooldown.
                    if optional_bulk:raise _UnsupportedBulk() from None
                    raise XtreamCapacity(error.limit) from None
                except (OSError,TimeoutError):
                    delay=1
                except ValueError as error:
                    if optional_bulk and str(error) in ('Resposta Xtream inválida',
                            'Resposta do provedor muito grande; use categoria menor ou modo M3U'):
                        raise _UnsupportedBulk() from None
                    if str(error)=='Resposta do provedor muito grande; use categoria menor ou modo M3U':
                        # Compatibility for a legacy/custom adapter. Its exact
                        # measurement was not provided; do not invent it.
                        raise CatalogSyncError('capacity') from None
                    if str(error) not in ('Falha de conexão com a origem do catálogo','Tempo limite de importação atingido'):
                        raise CatalogSyncError('incomplete') from None
                    delay=1
                if attempt or self.clock()+delay>=cutoff():
                    raise CatalogSyncError('temporary',delay) from None
                self.sleep(delay)

        if not auth_verified:
            auth=query()
            user=auth.get('user_info') if isinstance(auth,dict) else None
            if not isinstance(user,dict) or str(user.get('auth'))!='1' or str(user.get('status','')).lower()!='active':
                raise CatalogSyncError('unauthorized')
        for kind,(category_action,item_action,id_key) in KINDS.items():
            categories=_categories(kind,query(category_action))
            capacity('xtream_categories',sum(len(rows) for rows in category_counts.values())+len(categories),max_categories)
            expected={key:_expected(row) for key,row in categories.items()}
            # A provider may alias an item to several categories. A single
            # largest advertised category is a conservative lower bound.
            minimum_counts[kind]=max((v or 0 for v in expected.values()),default=0)
            names={key:dict(row) for key,row in categories.items()}
            scoped=None
            seen_preview=set()
            def preview_rows(groups):
                if not preview_progress:return
                for key,rows in groups.items():
                    for row in rows[:12]:
                        ident=row[id_key]
                        if len(seen_preview)>=40:break
                        if ident in seen_preview:continue
                        seen_preview.add(ident)
                        preview_progress(kind,row.get('name'),categories[key].get('category_name'),
                                         row.get('stream_icon') or row.get('cover'))
            if not categories:
                # With no group list, verify that this kind really has no rows;
                # there is no category available for an authoritative fallback.
                try:ungrouped=query(item_action,optional_bulk=True)
                except _UnsupportedBulk:raise CatalogSyncError('incomplete') from None
                if not isinstance(ungrouped,list) or ungrouped:raise CatalogSyncError('incomplete')
                scoped={}
            # Without known counts even a nonempty bulk may be truncated.
            if categories and all(total is not None for total in expected.values()):
                try:candidate=_rows(kind,query(item_action,optional_bulk=True),names)
                except (_UnsupportedBulk,XtreamCapacity):candidate=None
                if candidate is not None and all(len(candidate[key])==total for key,total in expected.items()):
                    scoped=candidate
                    preview_rows(scoped)
            # Track each scoped page against the staging byte/item ceiling
            # before requesting the next one, not after building a large
            # unbounded graph of category rows in memory.
            unique={}
            def stage_category(key,rows):
                for row in rows:unique.setdefault(row[id_key],row)
                minimum_counts[kind]=max(minimum_counts[kind],len(unique))
                capacity('xtream_items',sum(counts.values())+len(unique),max_items)
                save(item_action,{'category_id':key},rows)
                categories[key]['stream_count']=len(rows)
            if scoped is None:
                scoped={}
                for key in categories:
                    response=query(item_action,category_id=key)
                    candidate=_rows(kind,response,names,category=key,strict=False)
                    if candidate is None or expected[key] is not None and len(candidate[key])!=expected[key]:
                        raise CatalogSyncError('incomplete')
                    scoped[key]=candidate[key]
                    stage_category(key,scoped[key])
                    preview_rows({key:scoped[key]})
            else:
                for key,rows in scoped.items():stage_category(key,rows)
            counts[kind]=len(unique)
            category_counts[kind]={key:len(rows) for key,rows in scoped.items()}
            save(category_action,{},list(categories.values()))
            all_rows=(list(unique.values()) if kind=='live'
                      else [row for rows in scoped.values() for row in rows])
            save(item_action,{},all_rows)
            if detail_progress:
                detail_progress(dict(
                    {('movies' if k=='movie' else k):value for k,value in counts.items()},
                    categories=sum(map(len,category_counts.values())),total=sum(counts.values())))
            if progress:progress(sum(counts.values()))
        return PreparedXtream(counts,category_counts,pages)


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
    url=source['base']+'/get.php?'+urlencode(dict(source['auth'],type='m3u_plus',output=source['output']))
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
    cat_rows=json.loads(snapshot.pages[('get_live_categories',())])
    for cat in cat_rows:
        key=cat['category_id']
        rows=json.loads(snapshot.pages[('get_live_streams',(('category_id',key),))])
        db.execute('INSERT INTO xtream_sync_live_categories VALUES (?,?,?,?,?)',
                   (owner,revision,key,cat['category_name'],len(rows)))
        db.executemany('INSERT INTO xtream_sync_live_chunks VALUES (?,?,?,?,?)',
            [(owner,revision,key,start,json.dumps(rows[start:start+100],ensure_ascii=False,separators=(',',':')).encode())
             for start in range(0,len(rows),100)])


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
        first=start//100*100
        chunks=db.execute("""SELECT payload FROM xtream_sync_live_chunks
            WHERE owner=? AND revision=? AND category=? AND first IN (?,?)
            ORDER BY first""",(owner,revision,category,first,first+100)).fetchall()
    rows=[row for chunk in chunks for row in json.loads(chunk[0])]
    items=rows[start-first:start-first+limit]
    if len(items)!=max(0,min(limit,cat[1]-start)):raise CatalogSyncError('incomplete')
    return cat[0],cat[1],items


_SNAPSHOT_ACTIONS=frozenset(action for category,items,_ in KINDS.values() for action in (category,items))


def install_validated(adapter,owner,revision,source,snapshot):
    """Best-effort accelerate real pages after transaction; never modify SQLite."""
    fingerprint=hmac.digest(adapter.secret,json.dumps(source,sort_keys=True).encode(),'sha256')
    size=sum(len(data) for data in snapshot.pages.values())
    with adapter.lock:
        adapter._invalidate_locked(owner)
        if size>adapter.cache_bytes:return False
        while adapter.cache and adapter.used+size>adapter.cache_bytes:
            _,(_,evicted)=adapter.cache.popitem(last=False)
            adapter.used-=len(evicted);adapter.metrics['evictions']+=1
        stamp=time.monotonic()
        for (action,params),data in snapshot.pages.items():
            adapter.cache[(owner,revision,fingerprint,action,params)]=(stamp,data)
        adapter.used+=size
    return True

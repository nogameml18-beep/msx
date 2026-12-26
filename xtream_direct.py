from parental_categories import adult_category, adult_metadata
from catalog_store import MAX_SEQUENCE, channel_group
from catalog_limits import budget, check_limit, log_limit
from xtream_index import IndexedRows, _JsonTextDecoder
from itertools import islice
from movie_details import episode_metadata, episode_variant_priority, series_group_identity, text as safe_metadata_text
"""On-demand Xtream adapter. No full M3U download, no media proxy or persistent catalog.

Provider credentials remain server-side. The caller must authorize the selected
playlist before passing its identity and source. Every cached response is scoped
to that playlist revision, not merely to the provider hostname.
"""
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
import unicodedata
from collections import OrderedDict
from datetime import datetime, time as day_time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import parse_qs, quote, unquote, urlsplit
from provider_http_profiles import provider_query
from provider_registry import base_url, credentials
from xmltv_guide import XmltvGuide, labels, merge_blocks, network_hint

KINDS = {'live':('get_live_categories','get_live_streams','stream_id'),
         'movie':('get_vod_categories','get_vod_streams','stream_id'),
         'series':('get_series_categories','get_series','series_id')}
CACHE_BYTES = 24*1024*1024
CACHE_TTL = 120
MAX_CACHE_FLIGHTS = 6
MAX_REFRESH_FLIGHTS = 2
CACHE_WAIT_SECONDS = 20
MAX_CACHE_WAITERS = 24
MAX_WAITERS_PER_FLIGHT = 12
SAFE_ID = re.compile(r'^[0-9]{1,18}$')
SAFE_EXT = re.compile(r'^[a-zA-Z0-9]{1,8}$')

_ACTOR_SCAN_SLOTS = threading.BoundedSemaphore(2)
_LOG = logging.getLogger(__name__)

def source_from_m3u(url):
    """Recognize only standard Xtream URL; return None for ordinary M3U."""
    p=urlsplit(url)
    if p.path!='/get.php':return None
    q=parse_qs(p.query,keep_blank_values=True)
    if set(q)-{'username','password','type','output'}:return None
    if any(len(v)!=1 for v in q.values()):return None
    if not q.get('username') or not q.get('password'):return None
    if q.get('type',['m3u_plus'])[0] not in ('m3u','m3u_plus'):return None
    auth,output=credentials(q['username'][0],q['password'][0],q.get('output',['mpegts'])[0])
    return {'base':base_url(p.scheme+'://'+p.netloc),'auth':auth,'output':output}

def search_terms(value):
    folded=''.join(c for c in unicodedata.normalize('NFKD',str(value).casefold()) if not unicodedata.combining(c))
    return re.findall(r'[^\W_]+',folded,flags=re.UNICODE)

def matches_title(title,terms):
    normalized=' '.join(search_terms(title))
    return all(term in normalized for term in terms)

def category_identifier(kind, value):
    return identifier(value)


def live_row_matches(row, category):
    """Use explicit provider memberships even when the endpoint ignores its filter."""
    if not isinstance(row,dict):
        return False
    if str(row.get('category_id','')).strip()==category:
        return True
    aliases=row.get('category_ids')
    return isinstance(aliases,list) and any(str(value).strip()==category for value in aliases)


def vod_row_category(raw,names,adult_ids):
    if not isinstance(raw,dict):return None
    def id_text(value):
        if isinstance(value,bool):return ''
        if isinstance(value,float) and value.is_integer() and abs(value)<10**18:
            value=int(value)
        return str(value).strip() if isinstance(value,(str,int)) else ''
    primary=id_text(raw.get('category_id',''))
    # Some Xtream lists supply category_ids in lieu of category_id.
    # Missing or ambiguous labels must not bypass the family filter.
    extra=raw.get('category_ids')
    if isinstance(extra,list) and len(extra)>32:return None
    aliases={id_text(value) for value in extra} if isinstance(extra,list) else set()
    aliases.discard('')
    if primary in names:
        if primary not in adult_ids and aliases.intersection(adult_ids):return None
        return primary
    if len(aliases)==1:
        ident=next(iter(aliases))
        if ident in names:return ident
    return None


def added_timestamp(value,now):
    # Xtream's added field is a Unix timestamp, not the release date or last_modified.
    if isinstance(value,bool) or not re.fullmatch(r'[0-9]{1,10}',str(value)):return None
    n=int(value)
    return n if 946684800<=n<=now else None

def index_fields(raw,now=None):
    """Use identical sort keys for the on-demand and SQLite-backed browsers."""
    from home_curator import number
    name=str(raw.get('name') or 'Sem título')[:240]
    search=' '.join(search_terms(name))
    added=added_timestamp(raw.get('added') or raw.get('last_modified'),int(time.time()) if now is None else now)
    rating=number(raw.get('rating')) or number(raw.get('rating_5based'))*2
    year=re.match(r'^((?:18|19|20|21)[0-9]{2})',str(raw.get('year') or raw.get('releaseDate') or raw.get('releasedate') or ''))
    if not year:year=re.search(r'[(\[]((?:19|20)[0-9]{2})[)\]]',name)
    return search,added or 0,int(year[1]) if year else 0,rating if 0<rating<=10 else 0


def identifier(value):
    # Painéis reais emitem id como número JSON (1 ou 1.0); bool e float
    # fracionário não são identidade e continuam rejeitados.
    if isinstance(value,bool):raise ValueError('Identificador inválido na resposta do provedor')
    if isinstance(value,float) and value.is_integer() and abs(value)<10**18:
        value=int(value)
    s=str(value).strip() if isinstance(value,str) else str(value)
    if not SAFE_ID.fullmatch(s):raise ValueError('Identificador inválido na resposta do provedor')
    return s

_POSTER_FIELDS=('stream_icon','poster','cover','cover_big','movie_image','logo')
_SERIES_POSTER_FIELDS=('cover','poster','cover_big','stream_icon','logo')

def _poster_fields(kind):
    return _SERIES_POSTER_FIELDS if kind=='series' else _POSTER_FIELDS

def _poster_reference(row,kind):
    return next((str(row[key]) for key in _poster_fields(kind) if row.get(key)),'')

def _with_provider_artwork(item,raw,source):
    """Expose dynamic aliases only to an authenticated JPEG grant caller."""
    private=tuple(s for s in source.get('auth',{}).values() if isinstance(s,str) and s)
    logo=[raw.get(key) for key in _poster_fields(item.get('kind'))]
    backdrop=raw.get('backdrop_path') or raw.get('backdrop') or raw.get('backdrops') or []
    item['logo']=''
    for field,candidates in (('logo',logo),('backdrop',backdrop)):
        if isinstance(candidates,str):candidates=[candidates]
        if not isinstance(candidates,list):continue
        for val in candidates[:6]:
            if not isinstance(val,str) or len(val)>2048 or not re.match(r'^https?://',val,re.I):continue
            try:
                url=urlsplit(val)
                port=url.port
                if (not url.hostname or url.username or url.password or url.fragment or port==0
                    or any(ch.isspace() or ord(ch)<32 for ch in val) or '\\' in val):continue
                item.setdefault('_relay_'+field,val)
                path=unquote(url.path)
                # Safe existing HTTPS direct fallback only. Signed/custom-port
                # originals and URLs containing provider credentials stay opaque.
                if not item.get(field) and url.scheme=='https' and not url.query and not port and not any(
                        secret in path.split('/') or len(secret)>=6 and secret.lower() in path.lower()
                        for secret in private):
                    item[field]=val
            except ValueError:continue
    return item


class XtreamDirect:
    def __init__(self,opener,*,cache_bytes=CACHE_BYTES,ttl=CACHE_TTL,account_opener=None):
        self.opener=opener
        self.xmltv=XmltvGuide(opener)
        self.guide_opener=None
        self.xmltv_sources=None
        self.account_opener=account_opener or opener
        self.catalog_opener=None
        self.snapshot_lookup=None
        self.snapshot_summary=None
        self.vod_group_guard=None
        self.snapshot_live_page=None
        self.snapshot_live_index=None
        self.snapshot_legacy_identity=None
        self.cache_allowed=None
        self.secret=secrets.token_bytes(32)
        self.cache=OrderedDict()
        self.vod_indexes=OrderedDict()
        self.vod_flights={}
        self.vod_waiters=0
        self.vod_build_slots=threading.BoundedSemaphore(2)
        self.cache_bytes=cache_bytes
        self.ttl=ttl
        self.used=0
        self.lock=threading.Lock()
        self.flights={}
        self.refreshes={}
        self.waiters=0
        self.started=time.monotonic()
        self.metrics=dict.fromkeys(('hits','misses','joined','busy','timeouts','evictions','invalidations','fetch_ok','fetch_error','refresh_ok','refresh_error','refresh_busy','waiter_busy'),0)
        self.fetch_elapsed=0.0

    def diagnostics(self):
        """Aggregate process-local counters only: no keys, URLs or credentials."""
        with self.lock:
            m=dict(self.metrics)
            requests=m['hits']+m['misses']+m['joined']+m['busy']+m['waiter_busy']
            completed=m['fetch_ok']+m['fetch_error']
            return dict(m,uptime_seconds=int(time.monotonic()-self.started),
                        cache_bytes=self.used,cache_limit_bytes=self.cache_bytes,
                        cache_entries=len(self.cache),cache_ttl_seconds=self.ttl,
                        active_fetches=len(self.flights),fetch_limit=MAX_CACHE_FLIGHTS,
                        active_refreshes=len(self.refreshes),refresh_limit=MAX_REFRESH_FLIGHTS,
                        active_waiters=self.waiters,waiter_limit=MAX_CACHE_WAITERS,waiter_limit_per_query=MAX_WAITERS_PER_FLIGHT,
                        hit_percent=round(100*m['hits']/requests,1) if requests else None,
                        fetch_mean_ms=round(1000*self.fetch_elapsed/completed,1) if completed else None)

    @staticmethod
    def request_url(source,action,params):
        query=dict(source['auth'])
        if action:query['action']=action
        query.update(params)
        return source['base']+'/player_api.php?'+provider_query(query)

    def _request(self,source,action=None,*,max_bytes=None,opener=None,retain_raw=True,**params):
        if max_bytes is None:max_bytes=budget('XTREAM_MAX_BUFFERED_BYTES')
        url=self.request_url(source,action,params)
        raw=bytearray()
        with (opener or self.opener)(url) as stream:
            while True:
                data=stream.readline(65536)
                if not data:break
                raw.extend(data)
                check_limit('xtream_buffered_bytes',len(raw),max_bytes,'bytes',stage='xtream',
                            message='Resposta do provedor muito grande; use categoria menor ou modo M3U')
        try:decoded=json.loads(raw)
        except (ValueError,UnicodeError):
            # Auth de painel real vem em latin-1 (ex.: "Conexão liberada");
            # decodificação estrita derrubava a importação para o fallback
            # M3U. Mesmo decoder tolerante do streaming de categorias:
            # estrutura JSON é ASCII, fallback por byte não inventa dados.
            try:decoded=json.loads(_JsonTextDecoder().feed(bytes(raw),final=True))
            except (ValueError,UnicodeError,RecursionError):
                raise ValueError('Resposta Xtream inválida') from None
        # Ingestion validates the parsed page and need not duplicate the wire
        # payload. Request/cache callers still receive immutable bytes.
        return (bytes(raw) if retain_raw else None),decoded

    def probe(self,source):
        _,result=self._request(source)
        info=result.get('user_info',{}) if isinstance(result,dict) else {}
        if str(info.get('auth'))!='1' or str(info.get('status','')).lower()!='active':
            raise ValueError('Credenciais Xtream não autorizadas')
        return True

    def account_expiry(self,source):
        _,result=self._request(source,max_bytes=128*1024,opener=self.account_opener)
        info=result.get('user_info') if isinstance(result,dict) else None
        if not isinstance(info,dict) or str(info.get('auth')) not in ('1','0'):
            raise ValueError('Status Xtream inválido')
        # Providers can return a useful past date with status Expired.
        if str(info['auth'])!='1' and str(info.get('status','')).lower()!='expired':
            return None
        raw=str(info.get('exp_date','')).strip()
        return int(raw) if re.fullmatch(r'[1-9][0-9]{0,10}',raw) and int(raw)<=253402300799 else None

    def _invalidate_locked(self,owner):
        for key in list(self.vod_indexes):
            if key[0]==owner:self.vod_indexes.pop(key)
        for key,flight in list(self.vod_flights.items()):
            if key[0]==owner:
                self.vod_flights.pop(key)
                flight['invalidated']=True
                flight['event'].set()
        for key in list(self.cache):
            if key[0]==owner:
                _,raw=self.cache.pop(key);self.used-=len(raw);self.metrics['invalidations']+=1
        for key,flight in self.flights.items():
            if key[0]==owner:
                flight['invalidated']=True
                flight['event'].set()

    def invalidate(self,owner):
        with self.lock:
            self._invalidate_locked(owner)
            refresh=self.refreshes.get(owner)
            if refresh is not None:refresh['invalidated']=True

    def _check_cache_owner(self,owner,revision):
        if self.cache_allowed and not self.cache_allowed(owner,revision):
            raise ValueError('Lista excluída; tente novamente')

    def refresh(self,owner,revision,source):
        # Never allow an older or invalidated refresh to overwrite a newer cache.
        with self.lock:
            self._check_cache_owner(owner,revision)
            if owner in self.refreshes:
                self.metrics['refresh_busy']+=1
                raise ValueError('Atualização desta lista em andamento')
            if len(self.refreshes)>=MAX_REFRESH_FLIGHTS:
                self.metrics['refresh_busy']+=1
                raise ValueError('Atualizações ocupadas; tente novamente')
            ticket={'invalidated':False}
            self.refreshes[owner]=ticket
        success=False
        try:
            self.probe(source)
            fingerprint=hmac.digest(self.secret,json.dumps(source,sort_keys=True).encode(),'sha256')
            staged=[];total=0
            for kind in KINDS:
                with self.lock:
                    if ticket['invalidated']:raise ValueError('Lista alterada; tente novamente')
                action=KINDS[kind][0]
                raw,parsed=self._request(source,action)
                if not isinstance(parsed,list):raise ValueError('Categorias Xtream indisponíveis')
                for row in parsed:
                    if not isinstance(row,dict) or 'category_id' not in row:
                        raise ValueError('Categorias Xtream inválidas')
                    category_identifier(kind,row['category_id'])
                total+=len(raw)
                check_limit('xtream_category_cache_bytes',total,self.cache_bytes,'bytes',stage='cache',
                            message='Categorias excedem o limite de cache')
                staged.append(((owner,revision,fingerprint,action,()),raw))
                del parsed
            with self.lock:
                if ticket['invalidated']:raise ValueError('Lista alterada; tente novamente')
                self._invalidate_locked(owner)
                for key,raw in staged:
                    while self.cache and self.used+len(raw)>self.cache_bytes:
                        _,(_,evicted)=self.cache.popitem(last=False);self.used-=len(evicted);self.metrics['evictions']+=1
                    self.cache[key]=(time.monotonic(),raw);self.used+=len(raw)
            success=True
            return True
        finally:
            with self.lock:
                self.metrics['refresh_ok' if success else 'refresh_error']+=1
                if self.refreshes.get(owner) is ticket:del self.refreshes[owner]

    def _wait_flight(self,flight):
        if not flight['event'].wait(CACHE_WAIT_SECONDS):
            with self.lock:self.metrics['timeouts']+=1
            raise ValueError('Consulta em andamento; tente novamente')
        with self.lock:
            if flight['invalidated']:
                raise ValueError('Lista atualizada; tente novamente')
            if 'index' in flight:return flight['index']
            raw=flight.get('raw')
        if raw is None:
            raise ValueError('Não foi possível consultar o provedor; tente novamente')
        # Parse separately outside the lock: no mutable data shared by clients.
        return json.loads(raw)

    def _cached(self,owner,revision,source,action,**params):
        fingerprint=hmac.digest(self.secret,json.dumps(source,sort_keys=True).encode(),'sha256')
        key=(owner,revision,fingerprint,action,tuple(sorted(params.items())))
        raw=None
        with self.lock:
            self._check_cache_owner(owner,revision)
            item=self.cache.pop(key,None)
            if item:
                stamp,value=item;self.used-=len(value)
                if time.monotonic()-stamp<(720 if action in ('get_simple_data_table','get_short_epg') else self.ttl):
                    self.cache[key]=(stamp,value);self.used+=len(value)
                    raw=value;self.metrics['hits']+=1
            if raw is None:
                flight=self.flights.get(key)
                leader=flight is None
                if leader:
                    if len(self.flights)>=MAX_CACHE_FLIGHTS:
                        self.metrics['busy']+=1
                        raise ValueError('Provedor ocupado; tente novamente')
                    flight={'event':threading.Event(),'invalidated':False,'raw':None,'waiters':0}
                    self.flights[key]=flight;self.metrics['misses']+=1
                else:
                    if self.waiters>=MAX_CACHE_WAITERS or flight['waiters']>=MAX_WAITERS_PER_FLIGHT:
                        self.metrics['waiter_busy']+=1
                        raise ValueError('Muitas solicitações em espera; tente novamente')
                    self.waiters+=1;flight['waiters']+=1;self.metrics['joined']+=1
        if raw is not None:return json.loads(raw)
        if not leader:
            try:return self._wait_flight(flight)
            finally:
                with self.lock:
                    self.waiters-=1;flight['waiters']-=1
        started=time.monotonic();success=False
        try:
            staged=self.snapshot_lookup(owner,revision,action,params) if self.snapshot_lookup else None
            opener=None
            if staged is None and self.guide_opener and action in ('get_simple_data_table','get_short_epg'):
                opener=self.guide_opener
            elif staged is None and self.catalog_opener and any(action in values[:2] for values in KINDS.values()):
                route=('xtream_categories' if action.endswith('_categories')
                       else 'xtream_category' if params else 'xtream_bulk')
                opener=lambda url:self.catalog_opener(url,route)
            raw,parsed=staged if staged is not None else self._request(
                source,action,**(dict(params,opener=opener) if opener else params))
            with self.lock:
                self._check_cache_owner(owner,revision)
                if flight['invalidated']:
                    raise ValueError('Lista atualizada; tente novamente')
                old=self.cache.pop(key,None)
                if old:self.used-=len(old[1])
                if isinstance(parsed,IndexedRows):
                    # The handle contains no open connection or materialized catalog.
                    flight['index']=parsed
                elif len(raw)<=self.cache_bytes:
                    while self.cache and self.used+len(raw)>self.cache_bytes:
                        _,(_,evicted)=self.cache.popitem(last=False);self.used-=len(evicted);self.metrics['evictions']+=1
                    stamp=time.monotonic()
                    if action in ('get_simple_data_table','get_short_epg') \
                            and not self._guide_listings(parsed):
                        # EPG vazio transitorio nao fica 12 min no
                        # cache: expira em ~45s e revalida a fonte.
                        stamp-=720-45
                    self.cache[key]=(stamp,raw);self.used+=len(raw)
                flight['raw']=raw
            success=True
            return parsed
        finally:
            # Failure also releases waiters and frees the slot. No failure is cached.
            with self.lock:
                self.metrics['fetch_ok' if success else 'fetch_error']+=1
                self.fetch_elapsed+=time.monotonic()-started
                if self.flights.get(key) is flight:del self.flights[key]
                flight['event'].set()

    def categories(self,owner,revision,source,kind,*,parental_filter=False):
        if kind not in KINDS:raise ValueError('Tipo inválido')
        result=self._cached(owner,revision,source,KINDS[kind][0])
        if not isinstance(result,list):raise ValueError('Categorias Xtream indisponíveis')
        rows=[{'id':category_identifier(kind,r['category_id']),'name':str(r.get('category_name') or 'Sem categoria')} for r in result]
        # Endpoints remain authoritative; a linear category accidentally returned
        # by a VOD endpoint is excluded, never reclassified into another section.
        if kind!='live':
            rows=[row for row in rows if not channel_group(row['name'])]
        # Stable partition: retain the API's category declaration order, including
        # for managed snapshots, except restricted groups which stay at the end.
        rows.sort(key=lambda row:adult_category(row['name']))
        if parental_filter:
            for row in rows:row['adult']=adult_category(row['name'])
        return rows

    def _token(self,owner,revision,kind,ident,extension='',parent=None):
        data=json.dumps([owner,revision,kind,ident,extension,int(time.time())+600,parent],separators=(',',':')).encode()
        sig=hmac.digest(self.secret,data,'sha256')
        return base64.urlsafe_b64encode(data+sig).decode().rstrip('=')

    def _verify(self,owner,revision,token,with_parent=False):
        try:
            if not isinstance(token,str) or len(token)>2048:raise ValueError()
            raw=base64.urlsafe_b64decode(token+'='*(-len(token)%4));data,sig=raw[:-32],raw[-32:]
            if not hmac.compare_digest(sig,hmac.digest(self.secret,data,'sha256')):raise ValueError()
            who,rev,kind,ident,ext,expires,parent=json.loads(data)
            if who!=owner or rev!=revision or expires<int(time.time()):raise ValueError()
            return (kind,identifier(ident),ext,parent) if with_parent else (kind,identifier(ident),ext)
        except Exception:raise ValueError('Item inválido, expirado ou não autorizado') from None

    def _station_page(self,owner,revision,source,category,offset,limit,parental_filter,relay_art):
        from live_station_index import list_window
        category_counts={} if category is None and int(offset or 0)==0 else None
        snapshot=self.snapshot_live_index(owner,revision,category,offset,limit,parental_filter) if self.snapshot_live_index else None
        if snapshot is None:
            names={row['id']:row['name'] for row in self.categories(owner,revision,source,'live')}
            if category is not None and category not in names:raise ValueError('Categoria não autorizada')
            args={'category_id':category} if category is not None else {}
            result=self._cached(owner,revision,source,KINDS['live'][1],**args)
            if isinstance(result,IndexedRows):result=result.rows()
            snapshot=list_window(result,names,category,parental_filter,offset,limit,category_counts)
        selected,count,sources,nxt=snapshot
        items=[]
        for row,cat,label,key in selected:
            ident=identifier(row['stream_id'])
            item={'id':ident,'kind':'live','name':str(row.get('name') or 'Sem título'),'category':cat,
                  'category_name':label,'station_key':key,'adult':adult_category(label) or row.get('_wv_adult') is True,
                  'logo':_poster_reference(row,'live'),'added_at':added_timestamp(row.get('added'),int(time.time())),
                  'token':self._token(owner,revision,'live',ident),'media_format':'m3u8' if source.get('output')=='m3u8' else 'ts'}
            number=str(row.get('num') or row.get('channel_number') or '')
            if re.fullmatch(r'[0-9]{1,8}',number):item['number']=number
            if relay_art:_with_provider_artwork(item,row,source)
            items.append(item)
        result={'version':revision,'items':items,'count':count,'source_count':sources,'next':nxt,'live_index':True}
        if category_counts is not None and category_counts:result['category_counts']=category_counts
        return result

    def page(self,owner,revision,source,kind,category,*,offset=0,limit=60,query='',order='provider',parental_filter=False,relay_art=False,live_index=False):
        if kind=='live' and live_index and not query and order=='provider':
            return self._station_page(owner,revision,source,identifier(category) if category is not None else None,offset,limit,parental_filter,relay_art)
        if kind not in KINDS:raise ValueError('Tipo inválido')
        category=identifier(category)
        offset=max(0,min(MAX_SEQUENCE,int(offset)));limit=max(1,min(100,int(limit)))
        snapshot=None
        if kind=='live' and order=='provider' and not query and self.snapshot_live_page and not parental_filter:
            snapshot=self.snapshot_live_page(owner,revision,category,offset,limit)
        if snapshot is not None:
            allowed,result={category:snapshot[0]},snapshot[2]
        else:
            allowed={c['id']:c['name'] for c in self.categories(owner,revision,source,kind)}
            if category not in allowed:raise ValueError('Categoria não autorizada')
            try:result=self._cached(owner,revision,source,KINDS[kind][1],category_id=category)
            except ValueError:
                if kind!='live' or not self.snapshot_live_page or order!='provider' or query:raise
                snapshot=self.snapshot_live_page(owner,revision,category,offset,limit)
                if snapshot is None:raise
                allowed,result={category:snapshot[0]},snapshot[2]
        if not isinstance(result,(list,IndexedRows)):raise ValueError('Conteúdos Xtream indisponíveis')
        if order not in ('provider','az','za','recent'):raise ValueError('Ordenação inválida')
        if order=='recent' and kind=='live':raise ValueError('Recém-adicionados disponível para filmes e séries')
        selected=[];total=0;terms=search_terms(str(query)[:180]);now=int(time.time())
        family_only=parental_filter and not adult_category(allowed[category])
        if isinstance(result,IndexedRows):
            if not terms and order!='recent':
                snapshot=(allowed[category],result.family_count() if family_only else len(result))
                result=result.rows(order=order,start=offset,limit=limit,family_only=family_only)
            else:
                result=result.rows(order=order,family_only=family_only)
        elif order in ('az','za'):
            result=sorted(result,key=lambda r:(' '.join(search_terms(r.get('name') or '')),str(r.get(KINDS[kind][2],''))),reverse=order=='za')
        elif order=='recent':
            result=sorted((r for r in result if (added_timestamp(r.get('added'),now) or 0)>=now-30*86400),key=lambda r:(-int(r['added']),str(r.get(KINDS[kind][2],''))))
        for row in result:
            # Do not trust a provider that ignores the requested category filter.
            if kind=='live':
                if not live_row_matches(row,category):continue
                # A malformed separator must not make its entire category fail.
                if not SAFE_ID.fullmatch(str(row.get('stream_id',''))):continue
            elif str(row.get('category_id',''))!=category:continue
            if family_only and adult_metadata(row):continue
            ident=identifier(row[KINDS[kind][2]])
            name=str(row.get('name') or 'Sem título')
            if terms and not matches_title(' '.join((name,allowed[category],str(row.get('genre') or ''),str(row.get('cast') or ''),str(row.get('director') or ''),str(row.get('plot') or ''))),terms):continue
            if snapshot is not None or offset<=total<offset+limit:
                ext=str(row.get('container_extension') or 'mp4') if kind=='movie' else ''
                if kind=='movie' and not SAFE_EXT.fullmatch(ext):raise ValueError('Extensão inválida')
                item={'id':ident,'kind':kind,'name':name,'category':category,
                    'logo':_poster_reference(row,kind),
                    'added_at':added_timestamp(row.get('added'),now),
                    'token':self._token(owner,revision,kind,ident,ext)}
                if kind=='live':
                    item['media_format']='m3u8' if source.get('output')=='m3u8' else 'ts'
                    number=str(row.get('num') or row.get('channel_number') or '')
                    if re.fullmatch(r'[0-9]{1,8}',number):item['number']=number
                else:
                    year=re.match(r'^((?:18|19|20|21)\d{2})(?:$|-\d{2}-\d{2}(?:$|T))',
                                  str(row.get('year') or row.get('releaseDate') or row.get('releasedate') or ''))
                    if year:item['year']=year[1]
                adult=adult_category(allowed[category]) or adult_metadata(row)
                if adult or parental_filter:item['adult']=adult
                if relay_art:_with_provider_artwork(item,row,source)
                selected.append(item)
            total+=1
        if snapshot is not None:total=snapshot[1]
        return {'version':revision,'items':selected,'count':total,'next':offset+limit if offset+limit<total else None}

    def _compiled_vod(self,key,build):
        """Bounded single-flight index, still requiring live owner authorization."""
        owner,revision,_=key
        with self.lock:
            self._check_cache_owner(owner,revision)
            cached=self.vod_indexes.get(key)
            if cached and time.monotonic()-cached[0]<min(self.ttl,90):
                self.vod_indexes.move_to_end(key)
                return cached[1:]
            flight=self.vod_flights.get(key)
            leader=flight is None
            if leader:
                if len(self.vod_flights)>=6:raise ValueError('Catálogo ocupado; tente novamente')
                flight={'event':threading.Event(),'invalidated':False,'result':None}
                self.vod_flights[key]=flight
            else:
                if self.vod_waiters>=24:raise ValueError('Catálogo ocupado; tente novamente')
                self.vod_waiters+=1
        if not leader:
            try:
                if not flight['event'].wait(1):
                    raise ValueError('Catálogo em preparação; tente novamente')
                with self.lock:
                    self._check_cache_owner(owner,revision)
                    if flight['invalidated']:raise ValueError('Lista atualizada; tente novamente')
                    result=flight['result']
                if result is None:raise ValueError('Conteúdos Xtream indisponíveis')
                return result
            finally:
                with self.lock:self.vod_waiters-=1
        try:
            if not self.vod_build_slots.acquire(timeout=1):
                raise ValueError('Catálogo ocupado; tente novamente')
            try:
                with self.lock:
                    self._check_cache_owner(owner,revision)
                    if flight['invalidated']:raise ValueError('Lista atualizada; tente novamente')
                result=build()
            finally:self.vod_build_slots.release()
            with self.lock:
                self._check_cache_owner(owner,revision)
                if flight['invalidated']:raise ValueError('Lista atualizada; tente novamente')
                if result[3] is not None:
                    self.vod_indexes[key]=(time.monotonic(),*result)
                    self.vod_indexes.move_to_end(key)
                    while len(self.vod_indexes)>2:self.vod_indexes.popitem(last=False)
                flight['result']=result
            return result
        finally:
            with self.lock:
                if self.vod_flights.get(key) is flight:self.vod_flights.pop(key)
                flight['event'].set()

    def vod_browse(self,owner,revision,source,kind,category=None,*,order='az',query='',offset=0,
                   limit=60,recent_only=False,parental_filter=False,adult_category_open=False,release_year=None,relay_art=False,vod_groups=False):
        """Return one sorted window of permitted VOD; never sign the whole catalogue."""
        if kind not in ('movie','series') or order not in ('az','za','recent','year','rating'):
            raise ValueError('Tipo ou ordenação inválida')
        category=identifier(category) if category not in ('',None) else None
        limit=max(1,min(100,int(limit)));offset=max(0,min(MAX_SEQUENCE,int(offset)))
        action,id_field=KINDS[kind][1:]
        key=(owner,revision,kind)
        now=int(time.time())

        def read_index():
            names={c['id']:c['name'] for c in self.categories(owner,revision,source,kind)}
            try:bulk=self._cached(owner,revision,source,action)
            except (OSError,ValueError):bulk=None
            if isinstance(bulk,IndexedRows):
                return names,bulk,None,None
            if not isinstance(bulk,list):
                return names,None,{},None
            groups={x:[] for x in names}; seen=set()
            adult_ids=frozenset(k for k,v in names.items() if adult_category(v))
            # Legacy JSON snapshots and on-demand lists still have a RAM guard.
            # Indexed revisions returned above never materialize this array.
            if len(bulk)>80000:
                cap=250000 if self.snapshot_summary and self.snapshot_summary(owner,revision) is not None else 80000
                check_limit('xtream_legacy_view_items',len(bulk),cap,'items',stage='browse',
                            message='Catálogo excede o limite da visualização')
            for raw in bulk:
                group=vod_row_category(raw,names,adult_ids)
                if group is None:continue
                row=make_row(raw,names,group)
                if not row or (group,row['id']) in seen:continue
                # Episódios listados como séries: 1 card por série na
                # categoria (igual Android/MSX), contagem de séries.
                series_seen=('series',group,row.get('_series_group')) if row.get('_series_group') else None
                if series_seen and series_seen in seen:continue
                seen.add((group,row['id']))
                if series_seen:seen.add(series_seen)
                groups[group].append(row)
            # Some providers return [] to the unfiltered call but serve actual categories.
            # Em "Todos" a mesma série em várias categorias aparece uma vez.
            all_rows=[];global_series=set()
            for rows in groups.values():
                for r in rows:
                    key=r.get('_series_group')
                    if key and key in global_series:continue
                    if key:global_series.add(key)
                    all_rows.append(r)
            if not all_rows and names:return names,None,{},None
            compiled=dict(family=[r for r in all_rows if r['category'] not in adult_ids and not r.get('adult')],
                          adult=adult_ids,orders=OrderedDict())
            return names,all_rows,groups,compiled

        def make_row(raw,names,group):
            if group is None:return None
            try:ident=identifier(raw.get(id_field))
            except ValueError:return None
            if kind=='movie' and not SAFE_EXT.fullmatch(str(raw.get('container_extension') or 'mp4')):return None
            name=str(raw.get('name') or 'Sem título')[:240]
            search,added,year,rating=index_fields(raw,now)
            group_key=None
            if kind=='series':
                grouped=series_group_identity(name,raw)
                if grouped:
                    group_key,title,_season,_episode=grouped
                    name=title[:240]
                    search=' '.join(search_terms(name))
            row=dict(id=ident,kind=kind,category=group,category_name=names[group],name=name,
                     _search=search,added_at=added or None)
            if adult_metadata(raw):row['adult']=True
            if group_key:
                row['series_key']=hashlib.sha256((revision+'|'+group_key).encode()).hexdigest()
                row['_series_group']=group_key
            if rating:row['rating']=rating
            if year:row['year']=str(year)
            for field,aliases,cap in (('genre',('genre','genres'),100),
                    ('duration',('duration','runtime','duration_minutes'),32),
                    ('plot',('plot','description','overview','synopsis'),300)):
                for alias in aliases:
                    value=raw.get(alias)
                    if type(value) in (int,float):value=str(value)
                    if isinstance(value,str) and value.strip() and value.strip().lower() not in ('-','n/a','null','undefined'):
                        row[field]=value.strip()[:cap]
                        break
            seasons=str(raw.get('seasons_count') or raw.get('season_count') or raw.get('seasons') or '')
            if kind=='series' and seasons.isdecimal() and len(seasons)<=4:row['seasons']=int(seasons)
            for field,candidates in (('logo',[raw.get(key) for key in
                                    _poster_fields(kind)]),
                                     ('backdrop',raw.get('backdrop_path') or raw.get('backdrop') or raw.get('backdrops') or [])):
                if isinstance(candidates,str):candidates=[candidates]
                if not isinstance(candidates,list):continue
                for val in candidates[:6]:
                    if not isinstance(val,str) or len(val)>2048 or not re.match(r'^https?://',val,re.I):continue
                    try:
                        u=urlsplit(val)
                        if not u.hostname or u.username or u.password or u.fragment:continue
                        # Keep dynamic/signed URL choices internal. The authenticated
                        # HTTP response never copies these fields into a card.
                        row.setdefault('_relay_'+field,val)
                        if field in row or u.query or u.port is not None or (field=='backdrop' and u.scheme!='https'):continue
                        if any(secret and (secret in unquote(u.path).split('/') or
                               len(secret)>=6 and secret.lower() in unquote(u.path).lower())
                               for secret in source.get('auth',{}).values()):continue
                        row[field]=val
                    except ValueError:continue
            return row

        # A bad category request cannot poison compilation for valid peers.
        if category is not None:
            with self.lock:
                self._check_cache_owner(owner,revision)
                cached=self.vod_indexes.get(key)
                names=cached[1] if cached and time.monotonic()-cached[0]<min(self.ttl,90) else None
            if names is None:names={c['id'] for c in self.categories(owner,revision,source,kind)}
            if category not in names:raise ValueError('Categoria não autorizada')
        names,all_rows,groups,compiled=self._compiled_vod(key,read_index)
        if category is not None and category not in names:raise ValueError('Categoria não autorizada')
        adult_ids=compiled['adult'] if compiled else frozenset(ident for ident,name in names.items() if adult_category(name))
        adult=adult_ids if parental_filter else frozenset()
        if isinstance(all_rows,IndexedRows):
            if vod_groups:
                from vod_grouped_index import xtream_browse
                return xtream_browse(all_rows,names,make_row,category,order,search_terms(str(query)[:180]),offset,limit,recent_only,parental_filter,relay_art,now,release_year,guard=self.vod_group_guard)
            return all_rows.browse(names,make_row,category,order,search_terms(str(query)[:180]),
                                   offset,limit,recent_only,parental_filter,adult_category_open and not query,
                                   release_year,relay_art,now,adult_ids)
        if all_rows is None:
            # Category-only providers may return no bulk results and may also
            # leave their first category empty. Try a bounded set of safe groups;
            # do not pretend we've counted the whole provider.
            eligible=[ident for ident in names if ident not in adult]
            safe_explicit=category not in adult or adult_category_open and not (query or recent_only)
            candidates=([category] if safe_explicit else []) if category is not None else eligible[:4]
            category_counts={}
            source_rows=[]
            failures=0
            for requested in candidates:
                try:rows=self._cached(owner,revision,source,action,category_id=requested)
                except (OSError,ValueError):
                    failures+=1;continue
                if not isinstance(rows,list):
                    failures+=1;continue
                allowed_rows=[];seen_series=set()
                for raw in rows:
                    if vod_row_category(raw,names,adult_ids)!=requested:continue
                    r=make_row(raw,names,requested)
                    if not r:continue
                    key=r.get('_series_group')
                    if key and key in seen_series:continue
                    if key:seen_series.add(key)
                    allowed_rows.append(r)
                category_counts[requested]=len(allowed_rows)
                check_limit('xtream_legacy_view_items',len(source_rows)+len(allowed_rows),80000,'items',
                            stage='browse',message='Catálogo excede o limite da visualização')
                source_rows.extend(allowed_rows)
                if source_rows and category is None:break
            if candidates and not source_rows and failures==len(candidates):raise ValueError('Conteúdos Xtream indisponíveis')
            counts=[dict(id=k,name=v,count=category_counts.get(k)) for k,v in names.items()]
            catalog_total=None if eligible else 0
        else:
            visible=compiled['family'] if parental_filter else all_rows
            source_rows=groups.get(category,[]) if category is not None else visible
            counts=[dict(id=k,name=v,count=len(groups[k])) for k,v in names.items()]
            catalog_total=len(visible)
        if parental_filter:
            for count in counts:count['adult']=count['id'] in adult
        # Neither text search nor Recém adicionados can inherit an explicit
        # confirmation on the locked category, even when a category is sent.
        if parental_filter and (not adult_category_open or query or recent_only or category is None):
            source_rows=[r for r in source_rows if r['category'] not in adult and not r.get('adult')]
        threshold=now-30*86400
        terms=search_terms(str(query)[:180])
        order_cache=compiled['orders'] if compiled and not query and not release_year else None
        order_key=(parental_filter,category,order,adult_category_open if category is not None else False,
                   threshold//60 if recent_only else None)
        filtered=None
        if order_cache is not None:
            with self.lock:
                if order_key in order_cache:
                    order_cache.move_to_end(order_key)
                    filtered=order_cache[order_key]
        alpha=lambda row:(row['_search'],row['category'],row['id'])
        keys={'az':alpha,'za':alpha,'recent':lambda r:(-(r['added_at'] or 0),*alpha(r)),
              'year':lambda r:(-int(r.get('year') or 0),*alpha(r)),
              'rating':lambda r:(-float(r.get('rating',0)),*alpha(r))}
        if filtered is None:
            filtered=[r for r in source_rows if (not recent_only or (r['added_at'] or 0)>=threshold)
                      and (not release_year or r.get('year')==release_year) and all(term in r['_search'] for term in terms)]
            filtered.sort(key=keys[order],reverse=order=='za')
            if order_cache is not None:
                with self.lock:
                    order_cache[order_key]=filtered
                    order_cache.move_to_end(order_key)
                    while len(order_cache)>12:order_cache.popitem(last=False)
        recent_source=visible if compiled else [r for r in source_rows if r['category'] not in adult]
        recent_key=(parental_filter,threshold//60)
        cached_recent=compiled.get('recent') if compiled else None
        if cached_recent and cached_recent[0]==recent_key:recent_count=cached_recent[1]
        else:
            recent_count=sum((r['added_at'] or 0)>=threshold for r in recent_source)
            if compiled:compiled['recent']=(recent_key,recent_count)
        return {'version':revision,'categories':counts,'catalog_total':catalog_total,
                'partial_all':all_rows is None and category is None and not query and not recent_only,
                'recent_total':recent_count,
                'total':len(filtered),'next':offset+limit if offset+limit<len(filtered) else None,
                'items':[{**{k:v for k,v in row.items() if k not in ('_search','_series_group') and (relay_art or not k.startswith('_relay_'))},**({'adult':bool(row.get('adult') or row['category'] in adult)} if parental_filter else {})} for row in filtered[offset:offset+limit]]}

    def home_candidates(self,owner,revision,source,kind,*,tokenize=True,parental_filter=False,provider_artwork=False):
        """Bounded candidate scan of authorized VOD only; no details fan-out."""
        if kind not in ('movie','series'):raise ValueError('Tipo inválido')
        from home_curator import number, home_selection, home_title_key, article_art, noisy_category, release_category, valid_art
        from artwork_thumbs import static_url, provider_url
        from movie_details import public_tmdb_art
        credentials=tuple(source.get('auth',{}).values())
        def admitted_direct(url):
            if not valid_art(url):return False
            if not provider_artwork:return True
            # Validate TMDB's resized form without discarding legitimate
            # public source sizes such as w500 in the active listing.
            fixed=public_tmdb_art(url)
            return provider_url(fixed or url,credentials,tmdb=bool(fixed)) is not None
        def relay_art(value):
            if provider_artwork:return provider_url(value,credentials) is not None
            return isinstance(value,str) and value.startswith('http://') and static_url(value,credentials) is not None
        all_categories={c['id']:c['name'] for c in self.categories(owner,revision,source,kind)}
        adult_ids=frozenset(k for k,v in all_categories.items() if adult_category(v))
        categories={k:v for k,v in all_categories.items() if not parental_filter or k not in adult_ids}
        if not categories:return []
        action, id_field=KINDS[kind][1:]
        now=int(time.time())
        records={}
        def collect(rows, expected=None):
            if not isinstance(rows,(list,IndexedRows)):return
            for row in islice(rows,35000):
                if not isinstance(row,dict) or parental_filter and adult_metadata(row):continue
                category=vod_row_category(row,all_categories,adult_ids if parental_filter else frozenset())
                if category not in categories or (expected is not None and expected!=category):continue
                images=[row.get(field) for field in ('stream_icon','cover','cover_big','movie_image','poster','logo','tvg-logo')]
                # Source alias order, not URL scheme, decides the playlist
                # poster. HTTPS transport cannot override a valid HTTP alias.
                logo=next((url for url in images if admitted_direct(url) or relay_art(url)),None)
                if not logo and not provider_artwork:continue
                try:ident=identifier(row.get(id_field))
                except ValueError:continue
                ext=str(row.get('container_extension') or 'mp4') if kind=='movie' else ''
                if (kind=='movie' and not SAFE_EXT.fullmatch(ext)) or (category,ident) in records:continue
                name=str(row.get('name') or '').strip()[:240]
                if not name:continue
                date=str(row.get('year') or row.get('releaseDate') or row.get('releasedate') or '')
                item={'name':name,'id':ident,'category':category,
                      'category_name':categories[category],'kind':kind,'logo':logo or '',
                      'year':date[:10],'rating':number(row.get('rating')) or number(row.get('rating_5based'))*2,
                      'added_at':added_timestamp(row.get('added'),now)}
                # Lightweight metadata already present in the VOD listing.
                # Do not fetch details for every tile or return the provider's raw record.
                for field,cap in (('genre',120),('duration',32),('plot',350)):
                    value=row.get(field)
                    if isinstance(value,str) and value.strip():item[field]=value.strip()[:cap]
                if provider_artwork:
                    # Keep source-only URL in a field stripped by the Home endpoint.
                    # A JPEG grant is emitted only for the current authenticated revision.
                    art=_with_provider_artwork({},row,source)
                    if art.get('_relay_logo'):item['_relay_logo']=art['_relay_logo']
                    if art.get('_relay_backdrop'):item['_relay_backdrop']=art['_relay_backdrop']
                    from artwork_thumbs import playlist_candidates
                    item['_provider_posters']=[candidate for candidate in playlist_candidates(row)
                                               if candidate!=item.get('_relay_logo') and relay_art(candidate)][:3]
                records[(category,ident)]=(item,ext)
        try:collect(self._cached(owner,revision,source,action))
        except (ValueError,OSError):pass
        # The unfiltered response can be truncated or contain thousands of
        # encodes of one title. Count distinct real titles in each relevant
        # category, not raw records; visit missing/sparse categories only.
        unique={}
        for item,_ in records.values():
            unique.setdefault(item['category'],set()).add(home_title_key(item))
        ordered=sorted(categories,key=lambda k:(not release_category({'category_name':categories[k]}),
                            noisy_category({'category_name':categories[k]}),-len(unique.get(k,())),categories[k]))
        for category in ordered[:10]:
            if len(unique.get(category,()))>=15:continue
            try:collect(self._cached(owner,revision,source,action,category_id=category),category)
            except (ValueError,OSError):continue
        ranked=home_selection((item for item,_ in records.values()),kind,now=now,
                              relay_art=relay_art,include_without_art=provider_artwork)
        if not tokenize:
            # Signed or source-scoped artwork stays in memory only. Provider
            # host paths may contain credentials even with no query string.
            provider=urlsplit(source['base']).hostname
            sensitive={str(value) for value in source['auth'].values() if value}
            def public_logo(url):
                parsed=urlsplit(url)
                if provider and parsed.hostname and parsed.hostname.rstrip('.').lower()==provider.rstrip('.').lower():return False
                normalized=unquote(parsed.path)
                return not any(value in normalized.split('/') or (len(value)>=6 and value in normalized)
                               for value in sensitive)
            return [dict(item,_extension=records[(item['category'],item['id'])][1],
                         _public_logo=public_logo(item['logo']),
                         _private_fields=tuple(k for k,v in item.items() if isinstance(v,str) and
                             any(v==secret or len(secret)>=6 and secret in v for secret in sensitive)))
                    for item in ranked]
        return [dict(item,token=self._token(owner,revision,kind,item['id'],records[(item['category'],item['id'])][1]))
                for item in ranked]

    def resolve_item(self,owner,revision,source,kind,category,ident,*,artwork=False,media_meta=False,provider_metadata=False,relay_art=False):
        """Refresh a favorite from the current authorized category, never trust client URLs."""
        ident=identifier(ident);category=identifier(category)
        if kind not in KINDS:raise ValueError('Tipo inválido')
        names={c['id']:c.get('name','') for c in self.categories(owner,revision,source,kind)}
        if category not in names:
            raise ValueError('Categoria não autorizada')
        result=self._cached(owner,revision,source,KINDS[kind][1],category_id=category)
        if not isinstance(result,(list,IndexedRows)):raise ValueError('Conteúdos Xtream indisponíveis')
        adult_ids=frozenset(k for k,v in names.items() if adult_category(v)) if kind!='live' else frozenset()
        if isinstance(result,IndexedRows):result=result.rows(ident=ident)
        for row in result:
            if not isinstance(row,dict) or str(row.get(KINDS[kind][2],''))!=ident:continue
            if kind=='live':
                if not live_row_matches(row,category):continue
            elif vod_row_category(row,names,adult_ids)!=category:continue
            ext=str(row.get('container_extension') or 'mp4') if kind=='movie' else ''
            if kind=='movie' and not SAFE_EXT.fullmatch(ext):raise ValueError('Extensão inválida')
            logo=_poster_reference(row,kind)
            item={'id':ident,'kind':kind,'category':category,'category_name':names[category],
                  'name':str(row.get('name') or 'Sem título'),
                  'logo':logo,'token':self._token(owner,revision,kind,ident,ext)}
            if kind=='live':item['media_format']='m3u8' if source.get('output')=='m3u8' else 'ts'
            if media_meta and kind in ('movie','series'):
                item['_native_hints']=self.native_hints(row, names[category], ext)
            if provider_metadata:
                # Internal caller only; normalize/redact before JSON output.
                item['_provider_metadata']=row
            if artwork and kind in ('movie','series'):
                from home_snapshot import public_art
                if public_art(logo):
                    parsed=urlsplit(logo)
                    provider=urlsplit(source['base']).hostname or ''
                    path=unquote(parsed.path)
                    auth=tuple(filter(None,source.get('auth',{}).values()))
                    if (parsed.hostname.rstrip('.').lower()!=provider.rstrip('.').lower()
                        and not any(part in path.split('/') or len(part)>=6 and part in path for part in auth)):
                        item['snapshot_logo']=logo
            if relay_art:_with_provider_artwork(item,row,source)
            return item
        raise ValueError('Conteúdo não está mais disponível nesta lista')

    def search(self,owner,revision,source,query,cursor=None,limit=60,*,parental_filter=False,relay_art=False,kind=None):
        """Search every category progressively, at most one category per request.
        Cursor encodes position only; all categories are checked against current credentials.
        """
        query=str(query).strip()
        if not 1<=len(query)<=180 or not search_terms(query):raise ValueError('Busca: informe de 1 a 180 caracteres')
        limit=max(1,min(100,int(limit)))
        cursor=cursor or {}
        if not isinstance(cursor,dict):raise ValueError('Posição inválida')
        kinds=list(KINDS)
        if kind is not None and kind not in kinds:raise ValueError('Tipo inválido')
        target=kinds.index(kind) if kind is not None else None
        ki=int(cursor.get('kind',0 if target is None else target));ci=int(cursor.get('category',0));offset=int(cursor.get('offset',0))
        if not 0<=ki<len(kinds) or ci<0 or offset<0:raise ValueError('Posição inválida')
        if target is not None and ki!=target:raise ValueError('Posição inválida para este tipo')
        while ki<len(kinds):
            kind=kinds[ki];cats=self.categories(owner,revision,source,kind)
            if parental_filter:cats=[cat for cat in cats if not adult_category(cat['name'])]
            if ci>=len(cats):
                if target is not None:break
                ki+=1;ci=0;offset=0;continue
            cat=cats[ci]
            page=self.page(owner,revision,source,kind,cat['id'],offset=offset,limit=limit,query=query,parental_filter=parental_filter,relay_art=relay_art)
            for item in page['items']:item['category_name']=cat['name']
            nxt={'kind':ki,'category':ci,'offset':page['next']} if page['next'] is not None else (
                 None if target is not None and ci+1>=len(cats) else {'kind':ki,'category':ci+1,'offset':0})
            return {'version':revision,'items':page['items'],'next':nxt,'scanned':cat['name']}
        return {'version':revision,'items':[],'next':None,'scanned':''}

    def movie_metadata(self,owner,revision,source,category,ident,*,parental_filter=False):
        category=identifier(category)
        ident=identifier(ident)
        names={cat['id']:cat['name'] for cat in self.categories(owner,revision,source,'movie')}
        if category not in names:raise ValueError('Categoria não autorizada')
        if parental_filter and adult_category(names[category]):raise PermissionError('Categoria protegida')
        adults=frozenset(key for key,value in names.items() if adult_category(value))
        source_rows=self._cached(owner,revision,source,'get_vod_streams',category_id=category)
        index=source_rows if isinstance(source_rows,IndexedRows) else None
        if index is not None:source_rows=index.rows(limit=300)
        elif not isinstance(source_rows,list):raise ValueError('Catálogo indisponível')
        def complete(row,group):
            try:stream_id=identifier(row.get('stream_id'))
            except ValueError:return None
            ext=str(row.get('container_extension') or 'mp4')
            if not SAFE_EXT.fullmatch(ext):return None
            return dict(id=stream_id,kind='movie',direct=True,category=group,category_name=names[group],
                        name=str(row.get('name') or 'Sem título')[:240],
                        logo=row.get('stream_icon') or row.get('poster') or row.get('cover') or row.get('logo') or '',
                        _provider_posters=[row.get(key) for key in _POSTER_FIELDS],
                        year=row.get('year') or row.get('releaseDate') or row.get('releasedate') or '',
                        cast=row.get('cast') or row.get('actors') or '',original_title=row.get('original_title') or '',
                        token=self._token(owner,revision,'movie',stream_id,ext))
        item=None
        related=[]
        for raw in source_rows:
            if vod_row_category(raw,names,adults)!=category:continue
            if str(raw.get('stream_id'))==ident:
                item=complete(raw,category)
                if item:item['_provider_metadata']=raw
            if len(related)<300:
                candidate=complete(raw,category)
                if candidate:related.append(candidate)
        if not item and index is not None:
            raw=next(index.rows(ident=ident),None)
            if raw and vod_row_category(raw,names,adults)==category:
                item=complete(raw,category)
                if item:item['_provider_metadata']=raw
        if not item:return None,{},[]
        try:doc=self._cached(owner,revision,source,'get_vod_info',vod_id=ident)
        except (OSError,ValueError):doc=None
        info=doc.get('info') if isinstance(doc,dict) else None
        return item,info if isinstance(info,dict) else {},related

    def movie_actor_candidates(self,owner,revision,source,match,*,timeout=1.25,limit=72):
        """Read a bulk provider window without holding the TV on a cold upstream.
        The existing provider cache keeps successful cold lookups for the retry.
        """
        if not _ACTOR_SCAN_SLOTS.acquire(blocking=False):return [],False
        done=threading.Event()
        result=([],False)
        def work():
            nonlocal result
            try:
                names={c['id']:c['name'] for c in self.categories(owner,revision,source,'movie')}
                adults=frozenset(key for key,value in names.items() if adult_category(value))
                bulk=self._cached(owner,revision,source,'get_vod_streams')
                if not isinstance(bulk,(list,IndexedRows)) or (not bulk and names):return
                if isinstance(bulk,list) and len(bulk)>80000:
                    log_limit('xtream_legacy_actor_items',len(bulk),80000,'items',stage='browse')
                    return
                found=[]; until=time.monotonic()+.8
                for raw in bulk:
                    if time.monotonic()>=until:
                        result=(found,False)
                        return
                    group=vod_row_category(raw,names,adults)
                    if group is None or group in adults:continue
                    name=str(raw.get('name') or '')[:240]
                    row={'name':name,'original_title':raw.get('original_title'),'cast':raw.get('cast') or raw.get('actors'),
                         'year':raw.get('year') or raw.get('releaseDate') or raw.get('releasedate') or ''}
                    if not match(row):continue
                    try:ident=identifier(raw.get('stream_id'))
                    except ValueError:continue
                    ext=str(raw.get('container_extension') or 'mp4')
                    if not SAFE_EXT.fullmatch(ext):continue
                    row.update(id=ident,kind='movie',direct=True,category=group,category_name=names[group],
                               logo=raw.get('stream_icon') or raw.get('poster') or raw.get('cover') or raw.get('logo') or '',
                               _provider_posters=[raw.get(key) for key in _POSTER_FIELDS],
                               token=self._token(owner,revision,'movie',ident,ext))
                    found.append(row)
                    if len(found)>=limit:
                        result=(found,False)
                        return
                result=(found,True)
            except (OSError,ValueError,TypeError,KeyError,RuntimeError):
                pass
            finally:
                _ACTOR_SCAN_SLOTS.release()
                done.set()
        try:threading.Thread(target=work,daemon=True).start()
        except RuntimeError:
            _ACTOR_SCAN_SLOTS.release()
            return [],False
        return result if done.wait(timeout) else ([],False)

    def details(self,owner,revision,source,kind,category,ident,*,provider_metadata=False,relay_art=False):
        item=self.resolve_item(owner,revision,source,kind,category,ident)
        if kind not in ('movie','series'):return {}
        action='get_vod_info' if kind=='movie' else 'get_series_info'
        param='vod_id' if kind=='movie' else 'series_id'
        data=self._cached(owner,revision,source,action,**{param:item['id']})
        if not isinstance(data,dict):raise ValueError('Informações indisponíveis')
        info=data.get('info') or {}
        if not isinstance(info,dict):return {}
        result={}
        if kind=='series':
            episodes=data.get('episodes')
            if isinstance(episodes,dict):
                result['seasons']=sum(str(value).isdecimal() and isinstance(items,list) and bool(items)
                                      for value,items in episodes.items())
            elif isinstance(data.get('seasons'),list):
                result['seasons']=len(data['seasons'])
        if provider_metadata:return dict(info,**result)
        if relay_art:
            art=_with_provider_artwork({},info,source)
            if art.get('_relay_backdrop') and not urlsplit(art['_relay_backdrop']).path.lower().endswith('.svg'):
                result['_relay_backdrop']=art['_relay_backdrop']
        for key,aliases in {'plot':('plot','description'),'genre':('genre',),'cast':('cast','actors'),'director':('director',),'year':('releasedate','releaseDate','year'),'duration':('duration',),'rating':('rating',)}.items():
            for alias in aliases:
                value=info.get(alias)
                if isinstance(value,(str,int,float)) and str(value).strip():
                    result[key]=str(value)[:4000 if key=='plot' else 400];break
        # Only explicit cinematic artwork, never stream_icon or poster/cover.
        # Do not forward userinfo, signed query strings or non-HTTPS URLs.
        auth_parts=set(filter(None,source.get('auth',{}).values()))
        plot=result.get('plot','')
        if (plot and '://' not in plot and not re.search(r'\b(?:token|password|username|api[_-]?key)\s*=',plot,re.I)
                and not any(re.search(r'(?<!\w)'+re.escape(value)+r'(?!\w)',plot,re.I)
                            or len(value)>=6 and value.lower() in plot.lower() for value in auth_parts)):
            result['snapshot_plot']=plot[:350]
        for key in ('backdrop_path','backdrop','backdrops'):
            art=info.get(key)
            for candidate in (art[:6] if isinstance(art,list) else [art]):
                if not isinstance(candidate,str) or len(candidate)>2048 or not re.fullmatch(r'https://[^\s\\]+',candidate,re.I):
                    continue
                try:
                    url=urlsplit(candidate)
                    if (url.hostname and not url.username and not url.password and not url.query and not url.fragment
                            and not auth_parts.intersection(unquote(url.path).split('/'))):
                        result['backdrop']=candidate
                        from home_snapshot import public_art
                        provider=urlsplit(source['base']).hostname
                        normalized=unquote(url.path)
                        if (url.hostname.rstrip('.').lower()!=(provider or '').rstrip('.').lower()
                                and not any(len(value)>=6 and value in normalized for value in auth_parts)
                                and public_art(candidate)):
                            result['snapshot_backdrop']=candidate
                        return result
                except ValueError:
                    continue
        return result

    def _xmltv_programs(self,owner,revision,source,item,now=None,diagnostics=None,*,cached_only=False):
        raw=item.get('_provider_metadata',{})
        tvg_id=next((str(raw[k]).strip()[:512] for k in ('epg_channel_id','tvg_id','tvg-id','epg-channel-id','epg_id','xmltv_id') if isinstance(raw.get(k),(str,int)) and str(raw[k]).strip()),'')
        names=tuple(dict.fromkeys(v[:512] for v in (raw.get('tvg_name'),raw.get('tvg-name'),raw.get('name'),item['name']) if isinstance(v,str) and v.strip()))
        # Categoria por emissora da lista ('⚡ GLOBO SUL') declara a
        # rede da afiliada sem nome da rede no canal.
        # Hint fora dos nomes (ver catalog_jobs.m3u_epg): evidencia fraca.
        hint=network_hint(item.get('category_name'))
        # Derive XMLTV only from the registered Xtream account, never a client URL.
        url=source['base']+'/xmltv.php?'+provider_query(source['auth'])
        now=int(time.time() if now is None else now)
        start=(now//86400-1)*86400
        feeds=self.xmltv_sources(owner,revision,source) if self.xmltv_sources else [url]
        return self.xmltv.get(owner,revision,feeds,tvg_id,names,start,start+10*86400,
                              diagnostics=diagnostics,hint=hint,
                              **({'cached_only':True} if cached_only else {}))

    def epg(self,owner,revision,source,category,ident,*,now=None):
        item=self.resolve_item(owner,revision,source,'live',category,ident,provider_metadata=True)
        now=int(time.time() if now is None else now)
        def query(action,**params):
            try:return self._cached(owner,revision,source,action,**params)
            except (OSError,ValueError):return None
        # A warmed real XMLTV guide avoids one provider request per channel.
        if self.xmltv_sources:
            warm=self._xmltv_programs(owner,revision,source,item,now,cached_only=True)
            if any(row['start']<=now<row['end'] for row in warm):
                return [labels(row,timezone.utc) for row in warm if row['end']>now][:8]
        data=query('get_short_epg',stream_id=item['id'],limit=8)
        provider_zone=self._guide_provider_zone(data)
        checked=False
        def entry_stamp(entry,numeric,civil):
            nonlocal provider_zone,checked
            for key in numeric+civil:
                value=self._guide_epoch(entry.get(key))
                if value is not None:return value
            for key in civil:
                value=self._guide_civil(entry.get(key))
                if value is None:continue
                if value.tzinfo is None:
                    if provider_zone is None and not checked:
                        checked=True
                        provider_zone=self._guide_provider_zone(query(None))
                    if provider_zone is None:continue
                    first=value.replace(tzinfo=provider_zone,fold=0)
                    if first.utcoffset()!=value.replace(tzinfo=provider_zone,fold=1).utcoffset():continue
                    value=first
                return self._guide_epoch(int(value.timestamp()))
            return None
        results={}
        def add(payload):
            nonlocal provider_zone
            provider_zone=self._guide_provider_zone(payload) or provider_zone
            for entry in self._guide_listings(payload)[:8192]:
                start=entry_stamp(entry,('start_timestamp','start_ts','begin_timestamp'),('start','start_time','begin'))
                end=entry_stamp(entry,('stop_timestamp','end_timestamp','stop_ts','end_ts'),('end','stop','end_time','stop_time'))
                title=self._guide_text(entry.get('title') or entry.get('name'))
                if not title or start is None or end is None or end<=start or end<=now:continue
                results.setdefault((start,end),{'title':title,'description':self._guide_text(entry.get('description') or entry.get('desc')),
                    'start':start,'end':end,'start_label':str(entry.get('start') or '')[:40],
                    'end_label':str(entry.get('end') or entry.get('stop') or '')[:40]})
        add(data)
        # Expired short results or only future programmes cannot represent the
        # actual current channel. One shared XMLTV feed lookup can fill gaps.
        diagnostics={}
        if not any(row['start']<=now<row['end'] for row in results.values()):
            for row in self._xmltv_programs(owner,revision,source,item,now,
                                            diagnostics=diagnostics):
                if row['end']>now:results.setdefault((row['start'],row['end']),labels(row,timezone.utc))
        # A provider may expose the actual schedule only in its standard
        # full guide. Try it once when the short endpoint replied but no
        # current programme was found in either authorized source. A
        # transport failure (including 429) does not trigger extra probes.
        if data is not None and not any(row['start']<=now<row['end'] for row in results.values()):
            if diagnostics.get('cause') not in ('429','busy'):
                add(query('get_simple_data_table',stream_id=item['id']))
        rows=sorted(results.values(),key=lambda row:(row['start'],row['end']))[:8]
        if not rows:
            # Diagnostico seguro (sem URL/credencial): canal sem
            # guia nao fica invisivel no log do servidor.
            _LOG.warning('epg_match channel_ref=%r feeds=%s tvg_id=%r rank=%s '
                         'rows=0 reason=%s cause=%s status=%s source=xtream',
                         hashlib.sha256(f'{owner}:{revision}:{ident}'.encode()).hexdigest()[:12],
                         diagnostics.get('feeds',1),
                         bool(diagnostics.get('tvg_id')),
                         diagnostics.get('rank',0),
                         diagnostics.get('reason','no_match'),
                         diagnostics.get('cause','') or '-',
                         diagnostics.get('status',0))
        return rows

    @staticmethod
    def _guide_zone(value):
        if not isinstance(value,str):return None
        value=value.strip()
        if not re.fullmatch(r'[A-Za-z0-9_+:/-]{1,80}',value):return None
        if value in ('UTC','GMT','Z'):return timezone.utc
        fixed=re.fullmatch(r'(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?',value,re.I)
        if fixed:
            hour=int(fixed[2]);minute=int(fixed[3] or 0)
            total=60*hour+minute
            if minute<60 and total<=840:
                return timezone(timedelta(minutes=total if fixed[1]=='+' else -total))
            return None
        try:return ZoneInfo(value)
        except (ValueError,ZoneInfoNotFoundError):return None

    @staticmethod
    def _guide_epoch(value):
        if isinstance(value,bool) or not re.fullmatch(r'\d{1,13}',str(value)):return None
        n=int(value)
        if len(str(value))==13:n//=1000
        return n if 0<n<4102444800 else None

    @staticmethod
    def _guide_civil(value):
        if not isinstance(value,str):return None
        value=value.strip()
        if not re.fullmatch(r'\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:?\d\d)?',value):return None
        try:return datetime.fromisoformat(value.replace('Z','+00:00'))
        except ValueError:return None

    @classmethod
    def _guide_provider_zone(cls,data):
        if not isinstance(data,dict):return None
        for info in (data.get('server_info'),data):
            if not isinstance(info,dict):continue
            for key in ('timezone','time_zone','utc_offset'):
                zone=cls._guide_zone(info.get(key))
                if zone:return zone
            for key,unit in (('utc_offset_seconds',1),('timezone_offset_seconds',1),('utc_offset_minutes',60),('timezone_offset_minutes',60)):
                value=info.get(key)
                if re.fullmatch(r'[+-]?\d{1,6}',str(value)):
                    seconds=int(value)*unit
                    if abs(seconds)<=50400:return timezone(timedelta(seconds=seconds))
            stamp=cls._guide_epoch(info.get('timestamp_now'))
            wall=cls._guide_civil(info.get('time_now'))
            if stamp and wall and wall.tzinfo is None:
                delta=wall.replace(tzinfo=timezone.utc).timestamp()-stamp
                rounded=round(delta/900)*900
                if abs(rounded)<=50400 and abs(delta-rounded)<=2:
                    return timezone(timedelta(seconds=rounded))
        return None

    @staticmethod
    def _guide_text(value):
        raw=value[:16000] if isinstance(value,str) else ''
        compact=re.sub(r'[\t\r\n ]+','',raw)
        if len(compact)>=4 and re.fullmatch(r'[A-Za-z0-9+/_-]+={0,2}',compact):
            try:
                # Xtream implementations vary between standard/URL-safe,
                # padded/unpadded and wrapped UTF-8. Require a canonical
                # round trip and printable text before replacing a raw title.
                canonical=compact.replace('-','+').replace('_','/').rstrip('=')
                data=base64.b64decode(canonical+'='*(-len(canonical)%4),validate=True)
                decoded=data.decode('utf-8-sig')
                if (base64.b64encode(data).decode().rstrip('=')==canonical
                        and decoded.strip() and all(c.isprintable() or c in '\r\n\t' for c in decoded)):
                    return decoded.strip()[:4000]
            except (ValueError,UnicodeError):pass
        return ''.join(c for c in raw if c.isprintable() or c in '\r\n\t').strip()[:4000]

    @staticmethod
    def _guide_listings(data):
        rows=[]
        def scan(value,depth=0):
            if depth>3 or len(rows)>=8192:return
            if isinstance(value,list):
                for child in value[:8192-len(rows)]:scan(child,depth+1)
            elif isinstance(value,dict):
                if any(k in value for k in ('start_timestamp','start','start_time','start_ts','begin','begin_timestamp')):
                    rows.append(value)
                    return
                wrappers=('epg_listings','listings','programs','epg','data')
                for key in wrappers:
                    if key in value:
                        scan(value[key],depth+1)
                        return
                for key,child in list(value.items())[:8192-len(rows)]:
                    if re.fullmatch(r'(?:\d{1,13}|\d{4}-\d\d-\d\d)',str(key)):scan(child,depth+1)
        scan(data)
        return rows

    def day_epg(self,owner,revision,source,category,ident,*,timezone_name=None,offset_minutes=None,now=None,day_count=1):
        """Return viewer-local calendar days from one provider schedule lookup."""
        item=self.resolve_item(owner,revision,source,'live',category,ident,provider_metadata=True)
        now=int(time.time() if now is None else now)
        zone=self._guide_zone(timezone_name)
        if zone is None:
            offset=int(offset_minutes) if re.fullmatch(r'[+-]?\d{1,4}',str(offset_minutes)) else 0
            zone=timezone(timedelta(minutes=offset if abs(offset)<=840 else 0))
        date=datetime.fromtimestamp(now,zone).date()
        count=max(1,min(day_count,7)) if type(day_count) is int else 1
        midnight=[int(datetime.combine(date+timedelta(days=n),day_time.min,tzinfo=zone).timestamp())
            for n in range(count+1)]
        day_start,day_end=midnight[0],midnight[-1]
        provider_zone=None
        metadata_checked=False

        def query(action,**params):
            try:return self._cached(owner,revision,source,action,**params)
            except (OSError,ValueError):return None

        def entry_stamp(row,numeric_keys,civil_keys):
            nonlocal provider_zone,metadata_checked
            for key in numeric_keys+civil_keys:
                parsed=self._guide_epoch(row.get(key))
                if parsed is not None:return parsed
            for key in civil_keys:
                civil=self._guide_civil(row.get(key))
                if civil is None:continue
                if civil.tzinfo is None:
                    if provider_zone is None and not metadata_checked:
                        metadata_checked=True
                        provider_zone=self._guide_provider_zone(query(None))
                    if provider_zone is None:return None
                    first=civil.replace(tzinfo=provider_zone,fold=0)
                    # Skip ambiguous/nonexistent DST wall times unless the provider supplied an epoch/offset.
                    if first.utcoffset()!=civil.replace(tzinfo=provider_zone,fold=1).utcoffset():return None
                    civil=first
                return self._guide_epoch(int(civil.timestamp()))
            return None

        def parse(data):
            nonlocal provider_zone
            provider_zone=self._guide_provider_zone(data) or provider_zone
            listings=self._guide_listings(data)
            result=[]
            for row in listings[:8192]:
                if not isinstance(row,dict):continue
                start=entry_stamp(row,('start_timestamp','start_ts','begin_timestamp'),('start','start_time','begin'))
                end=entry_stamp(row,('stop_timestamp','end_timestamp','stop_ts','end_ts'),('end','stop','end_time','stop_time'))
                if start is None or end is None or end<=start or end<=day_start or start>=day_end:continue
                title=self._guide_text(row.get('title') or row.get('name'))
                if not title:continue
                result.append({'title':title,'description':self._guide_text(row.get('description') or row.get('desc')),
                    'start':start,'end':end,'start_label':datetime.fromtimestamp(start,zone).strftime('%H:%M'),
                    'end_label':datetime.fromtimestamp(end,zone).strftime('%H:%M')})
            return result

        def future(rows):return any(row['start']>now for row in rows)
        warmed=[];diagnostics={}
        if self.xmltv_sources:
            warmed=[labels(row,zone) for row in self._xmltv_programs(owner,revision,source,item,now,diagnostics=diagnostics,cached_only=True)
                    if row['start']<day_end and row['end']>day_start]
        ready=(any(row['start']<=now<row['end'] for row in warmed)
               and future([row for row in warmed if row['start']<midnight[1]])
               and (count<2 or any(row['end']>midnight[1] for row in warmed)))
        full=[] if ready else parse(query('get_simple_data_table',stream_id=item['id']))
        short=[]
        if not ready and (not future([row for row in full if row['start']<midnight[1]])
            or not any(row['start']<=now<row['end'] for row in full)
            or count>=2 and not any(row['end']>midnight[1] for row in full)):
            short=parse(query('get_short_epg',stream_id=item['id'],limit=8))
        xml=warmed
        if not ready and (not any(row['start']<=now<row['end'] for row in full+short+xml)
            or not future([row for row in full+short+xml if row['start']<midnight[1]])
            or count>=2 and not any(row['end']>midnight[1] for row in full+short+xml)):
            xml=[labels(row,zone) for row in self._xmltv_programs(owner,revision,source,item,now,diagnostics=diagnostics)
                 if row['start']<day_end and row['end']>day_start]
        unique={}
        for program in full+short+xml:
            unique.setdefault((program['start'],program['end']),program)
        programs=sorted(unique.values(),key=lambda row:(row['start'],row['end']))
        def view_day(n):
            start,end=midnight[n:n+2]
            def on_day(rows):
                return [row for row in rows if row['start']<end and row['end']>start]
            rows,on_full,on_short,on_xml=(merge_blocks(on_day(programs),zone),
                on_day(full),on_day(short),on_day(xml))
            # Tomorrow can legitimately begin with a show that started today.
            has_future=bool(rows) if n else future(rows)
            full_future=bool(on_full+on_xml) if n else future(on_full+on_xml)
            return {'status':'available' if full_future else 'partial' if has_future else 'unavailable',
                'source':'full' if on_full else 'xmltv' if on_xml else 'short' if on_short else 'none',
                'date':(date+timedelta(days=n)).isoformat(),'day_start':start,'day_end':end,'now':now,
                'future_available':has_future,'programs':rows}
        result=view_day(0)
        # Drawer Programacao Hoje/Amanha tambem loga o reason seguro
        # (sem URL/credencial), como preview/grade/fullscreen.
        _log=_LOG.info if programs else _LOG.warning
        _log('epg_match channel_ref=%r feeds=%s tvg_id=%r rank=%s rows=%s '
             'reason=%s cause=%s status=%s source=xtream_day',
             hashlib.sha256(f'{owner}:{revision}:{ident}'.encode()).hexdigest()[:12],
             diagnostics.get('feeds',1),bool(diagnostics.get('tvg_id')),
             diagnostics.get('rank',0),len(programs),
             'ok' if programs else diagnostics.get('reason','no_match'),
             diagnostics.get('cause','') or '-',
             diagnostics.get('status',0))
        if count>=2:
            result['days']=[]
            for offset in range(count):
                day=view_day(offset)
                if offset==0 or day['programs']:
                    result['days'].append(dict(day,offset=offset))
        result['timezone']=str(zone)
        return result

    def episodes(self,owner,revision,source,token,*,episode_id=None,relay_art=False,all_variants=False):
        kind,ident,_=self._verify(owner,revision,token)
        if kind!='series':raise ValueError('Item não é uma série')
        selected=identifier(episode_id) if episode_id is not None else None
        result=self._cached(owner,revision,source,'get_series_info',series_id=ident)
        episodes=result.get('episodes') if isinstance(result,dict) else None
        if not isinstance(episodes,dict):raise ValueError('Episódios indisponíveis')
        provider_info=result.get('info')
        series_title=(provider_info.get('name') or provider_info.get('title')) if isinstance(provider_info,dict) else ''
        private=tuple(source.get('auth',{}).values())
        picks={};seen=set();variants=[]
        for season,rows in episodes.items():
            if not isinstance(rows,list):raise ValueError('Temporada inválida')
            for row in rows:
                if not isinstance(row,dict):continue
                try: episode=identifier(row.get('id'))
                except ValueError:continue
                if selected is not None and selected!=episode:continue
                ext=str(row.get('container_extension') or 'mp4')
                if not SAFE_EXT.fullmatch(ext):continue
                if episode in seen:continue
                seen.add(episode)
                raw_name=str(row.get('title') or 'Episódio')
                _,season_no,num,name=episode_metadata(raw_name,{'season_number':season,'episode_number':row.get('episode_num'),'series_title':series_title})
                item={'id':episode,'series_id':ident,'season':str(season_no if season_no is not None else season),
                    'episode':str(num) if num is not None else '', 'name':safe_metadata_text(name,private=private),'kind':'episode',
                    'token':self._token(owner,revision,'episode',episode,ext,parent=ident)}
                if adult_metadata(row) or adult_metadata(provider_info):item['adult']=True
                if relay_art:
                    from artwork_thumbs import playlist_candidates
                    # Xtream exposes episode-specific artwork in its row/info.
                    # Pass the original only to the authorized image grant
                    # boundary, never serialize arbitrary provider metadata.
                    details=row.get('info')
                    episode_fields=dict(row)
                    if isinstance(details,dict):
                        for key,value in details.items():
                            if key not in episode_fields or not episode_fields[key]:episode_fields[key]=value
                    posters=playlist_candidates(episode_fields)
                    backdrops=playlist_candidates(episode_fields,backdrop=True)
                    if posters:
                        item['_relay_logo']=posters[0]
                        item['_provider_posters']=posters[1:]
                    if backdrops:item['_relay_backdrop']=backdrops[0]
                if selected is not None:return [item]
                if all_variants:
                    from vod_grouped_index import split_title
                    _,_,quality,audio,subtitles=split_title(raw_name)
                    for field,value in (('variant_quality',quality),('variant_audio',audio),('variant_subtitles',subtitles)):
                        if value:item[field]=value
                    variants.append(item);continue
                # Keep unnumbered specials; their position is not episode identity.
                slot=(season_no,num) if season_no is not None and num is not None else ('id',episode)
                info=row.get('info')
                quality=episode_variant_priority(raw_name,height=info.get('height') if isinstance(info,dict) else row.get('height'),extension=ext)
                score=(*quality,int(episode),episode)
                if slot not in picks or score<picks[slot][0]:
                    picks[slot]=(score,item)
        if all_variants:return variants
        return [item for _,item in sorted(picks.values(),key=lambda pair:(
            int(pair[1]['season']) if pair[1]['season'].isdigit() else 1000,
            int(pair[1]['episode']) if pair[1]['episode'] else 1000000, pair[0]))]

    @staticmethod
    def native_hints(row, group='', ext=''):
        info=row.get('info')
        if not isinstance(info,dict):info={}
        video=info.get('video') or row.get('video')
        if not isinstance(video,dict):video={}
        audio=info.get('audio') or row.get('audio')
        if not isinstance(audio,dict):audio={}
        labels=(row.get('title') or row.get('name'),group,info.get('resolution') or row.get('resolution'),
                video.get('codec_name') or row.get('video_codec'),audio.get('codec_name') or row.get('audio_codec'))
        return dict(labels=labels,width=video.get('width') or info.get('width') or row.get('width'),
                    height=video.get('height') or info.get('height') or row.get('height'),extension=ext)

    def native_hints_for_play(self,owner,revision,source,token,category):
        kind,ident,ext,parent=self._verify(owner,revision,token,with_parent=True)
        if kind not in ('movie','episode'):return None
        hints={'labels':(), 'extension':ext}
        # The signed token is sufficient for opening the item. Provider hints
        # are optional and failures fetching them must not block the media.
        try:
            if category is not None and (kind=='movie' or parent):
                item=self.resolve_item(owner,revision,source,'movie' if kind=='movie' else 'series',
                                       category,ident if kind=='movie' else parent,media_meta=True)
                hints.update(item.get('_native_hints',{}));hints['extension']=ext
                if kind=='movie':hints['vod_item']={'kind':'movie','id':ident,'category':str(category),'name':item['name'],'group':item.get('group','')}
            if kind=='episode' and parent:
                data=self._cached(owner,revision,source,'get_series_info',series_id=parent)
                episodes=data.get('episodes',{}) if isinstance(data,dict) else {}
                if isinstance(episodes,dict):
                    for rows in episodes.values():
                        if not isinstance(rows,list):continue
                        for row in rows:
                            if isinstance(row,dict) and str(row.get('id',''))==ident:
                                episode=self.native_hints(row,ext=ext)
                                episode['labels']=episode['labels']+hints['labels']
                                return episode
        except (ValueError,OSError):
            pass
        return hints

    def view_ticket_for_play(self,owner,revision,source,token,category):
        kind,ident,_,parent=self._verify(owner,revision,token,with_parent=True)
        if kind=='movie':target=ident
        elif kind=='episode' and parent:kind='series';target=identifier(parent)
        else:return None
        item=self.resolve_item(owner,revision,source,kind,category,target)
        return self.playback_ticket(owner,revision,kind,item['category'],target)

    def playback_ticket(self,owner,revision,kind,category,ident):
        # Signed separately from playback tokens; only issued for authorized catalog items.
        data=json.dumps([owner,revision,kind,category,ident,int(time.time())+900,secrets.token_hex(12)],separators=(',',':')).encode()
        return base64.urlsafe_b64encode(data+hmac.digest(self.secret,b'view:'+data,'sha256')).decode().rstrip('=')

    def verify_view(self,owner,revision,ticket):
        try:
            if not isinstance(ticket,str) or len(ticket)>2048:raise ValueError()
            raw=base64.urlsafe_b64decode(ticket+'='*(-len(ticket)%4));data,sig=raw[:-32],raw[-32:]
            if not hmac.compare_digest(sig,hmac.digest(self.secret,b'view:'+data,'sha256')):raise ValueError()
            who,ver,kind,cat,ident,expiry,nonce=json.loads(data)
            if who!=owner or ver!=revision or expiry<int(time.time()) or kind not in ('movie','series'):raise ValueError()
            return kind,identifier(cat),identifier(ident),nonce
        except Exception:raise ValueError('Comprovante de reprodução inválido') from None

    def parental_item(self,owner,revision,source,kind,ident,*,series_id=None):
        if kind=='episode':
            if not series_id:raise ValueError('Episódio sem série')
            if self.parental_item(owner,revision,source,'series',series_id):return True
            info=self._cached(owner,revision,source,'get_series_info',series_id=identifier(series_id))
            if adult_metadata(info.get('info',{})):return True
            for rows in info.get('episodes',{}).values():
                for row in rows:
                    if str(row.get('id'))==str(ident):return adult_metadata(row)
            raise ValueError('Episódio não encontrado')
        if kind not in KINDS:raise ValueError('Tipo inválido')
        ident=identifier(ident)
        names={str(c['id']):c['name'] for c in self.categories(owner,revision,source,kind)}
        rows=self.snapshot_legacy_identity(owner,revision,ident) if kind=='live' and self.snapshot_legacy_identity else None
        if rows is None:rows=self._cached(owner,revision,source,KINDS[kind][1])
        if isinstance(rows,IndexedRows):rows=rows.rows(ident=ident)
        seen=False
        for row in rows:
            if str(row.get(KINDS[kind][2]))!=ident:continue
            seen=True
            aliases=row.get('category_ids')
            ids={str(row.get('category_id','')).strip()}
            if isinstance(aliases,list):ids.update(str(v).strip() for v in aliases[:32])
            if adult_metadata(row) or any(adult_category(names.get(v,'')) for v in ids):return True
            if not ids.intersection(names):return True
        if not seen:raise ValueError('Conteúdo não encontrado')
        return False

    def playback(self,owner,revision,source,token,*,live_output=None):
        kind,ident,ext=self._verify(owner,revision,token)
        if kind=='series':raise ValueError('Selecione um episódio')
        if kind=='live':ext=live_output if live_output in ('ts','m3u8') else 'm3u8' if source['output']=='m3u8' else 'ts'
        if kind not in ('live','movie','episode') or not SAFE_EXT.fullmatch(ext):
            raise ValueError('Formato inválido')
        path='series' if kind=='episode' else kind
        a=source['auth']
        return source['base']+'/'+path+'/'+quote(a['username'],safe='')+'/'+quote(a['password'],safe='')+'/'+ident+'.'+ext

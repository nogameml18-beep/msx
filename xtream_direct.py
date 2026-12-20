from parental_categories import adult_category
from catalog_store import channel_group
"""On-demand Xtream adapter. No full M3U download, no media proxy or persistent catalog.

Provider credentials remain server-side. The caller must authorize the selected
playlist before passing its identity and source. Every cached response is scoped
to that playlist revision, not merely to the provider hostname.
"""
import base64
import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time
import unicodedata
from collections import OrderedDict
from datetime import datetime, time as day_time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from provider_registry import base_url, credentials

KINDS = {'live':('get_live_categories','get_live_streams','stream_id'),
         'movie':('get_vod_categories','get_vod_streams','stream_id'),
         'series':('get_series_categories','get_series','series_id')}
MAX_RESPONSE = 16*1024*1024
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

class OriginCatalogError(ValueError):
    """Safe diagnostic for an upstream response, preserving old error text."""
    def __init__(self,status,retry_after=None,message=None):
        super().__init__(message or 'Origem não retornou catálogo HTTP 200; redirecionamentos não aceitos')
        self.status=status
        self.retry_after=retry_after


class LiveCatalogError(ValueError):
    """Temporary restriction on an opt-in live catalog request only."""
    def __init__(self,status,retry_after):
        text='O provedor limitou a consulta dos canais.' if status==429 else 'Catálogo de canais temporariamente indisponível.'
        super().__init__(text)
        self.status=status
        self.retry_after=retry_after


def _put_bounded(cache,key,value,maximum):
    cache.pop(key,None)
    cache[key]=value
    while len(cache)>maximum:cache.popitem(last=False)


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

def vod_row_category(raw,names,adult_ids):
    if not isinstance(raw,dict):return None
    primary=str(raw.get('category_id',''))
    # Some Xtream lists supply category_ids in lieu of category_id.
    # Missing or ambiguous labels must not bypass the family filter.
    extra=raw.get('category_ids')
    if isinstance(extra,list) and len(extra)>32:return None
    aliases={str(value) for value in extra} if isinstance(extra,list) else set()
    if primary in names:
        if primary not in adult_ids and aliases.intersection(adult_ids):return None
        return primary
    if len(aliases)==1:
        ident=next(iter(aliases))
        if ident in names:return ident
    return None


def live_row_category(row):
    if not isinstance(row,dict):return ''
    primary=row.get('category_id')
    if primary not in (None,''):return str(primary)
    aliases=row.get('category_ids')
    if isinstance(aliases,list) and 0<len(aliases)<=32:
        ids={str(value) for value in aliases if SAFE_ID.fullmatch(str(value))}
        if len(ids)==1 and all(SAFE_ID.fullmatch(str(value)) for value in aliases):return next(iter(ids))
    return ''


def added_timestamp(value,now):
    # Xtream's added field is a Unix timestamp, not the release date or last_modified.
    if isinstance(value,bool) or not re.fullmatch(r'[0-9]{1,10}',str(value)):return None
    n=int(value)
    return n if 946684800<=n<=now else None

def identifier(value):
    s=str(value)
    if not SAFE_ID.fullmatch(s):raise ValueError('Identificador inválido na resposta do provedor')
    return s

class XtreamDirect:
    def __init__(self,opener,*,cache_bytes=CACHE_BYTES,ttl=CACHE_TTL,account_opener=None):
        self.opener=opener
        self.account_opener=account_opener or opener
        self.secret=secrets.token_bytes(32)
        self.cache=OrderedDict()
        self.vod_indexes=OrderedDict()
        self.live_indexes=OrderedDict()
        self.live_bulk_unsupported=OrderedDict()
        self.live_cooldown=OrderedDict()
        self.live_build_slot=threading.BoundedSemaphore(1)
        self.vod_epoch=0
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

    def _request(self,source,action=None,*,max_bytes=MAX_RESPONSE,opener=None,**params):
        query=dict(source['auth'])
        if action:query['action']=action
        query.update(params)
        url=source['base']+'/player_api.php?'+urlencode(query)
        raw=bytearray()
        with (opener or self.opener)(url) as stream:
            while True:
                data=stream.readline(65536)
                if not data:break
                raw.extend(data)
                if len(raw)>max_bytes:raise ValueError('Resposta do provedor muito grande; use categoria menor ou modo M3U')
        try:return bytes(raw),json.loads(raw)
        except (ValueError,UnicodeError):raise ValueError('Resposta Xtream inválida') from None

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
        self.vod_epoch+=1
        for cache in (self.live_indexes,self.live_bulk_unsupported):
            for key in list(cache):
                if key[0]==owner:cache.pop(key)
        for key in list(self.vod_indexes):
            if key[0]==owner:self.vod_indexes.pop(key)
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

    def refresh(self,owner,revision,source):
        # Never allow an older or invalidated refresh to overwrite a newer cache.
        with self.lock:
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
                    identifier(row['category_id'])
                total+=len(raw)
                if total>self.cache_bytes:raise ValueError('Categorias excedem o limite de cache')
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
            raw=flight.get('raw')
            origin_error=flight.get('origin_error')
        if origin_error is not None:raise OriginCatalogError(*origin_error)
        if raw is None:
            raise ValueError('Não foi possível consultar o provedor; tente novamente')
        # Parse separately outside the lock: no mutable data shared by clients.
        return json.loads(raw)

    def _cached(self,owner,revision,source,action,**params):
        fingerprint=hmac.digest(self.secret,json.dumps(source,sort_keys=True).encode(),'sha256')
        key=(owner,revision,fingerprint,action,tuple(sorted(params.items())))
        raw=None
        with self.lock:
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
            raw,parsed=self._request(source,action,**params)
            with self.lock:
                if flight['invalidated']:
                    raise ValueError('Lista atualizada; tente novamente')
                old=self.cache.pop(key,None)
                if old:self.used-=len(old[1])
                if len(raw)<=self.cache_bytes:
                    while self.cache and self.used+len(raw)>self.cache_bytes:
                        _,(_,evicted)=self.cache.popitem(last=False);self.used-=len(evicted);self.metrics['evictions']+=1
                    self.cache[key]=(time.monotonic(),raw);self.used+=len(raw)
                flight['raw']=raw
            success=True
            return parsed
        except OriginCatalogError as error:
            with self.lock:flight['origin_error']=(error.status,error.retry_after,str(error))
            raise
        finally:
            # Failure also releases waiters and frees the slot. No failure is cached.
            with self.lock:
                self.metrics['fetch_ok' if success else 'fetch_error']+=1
                self.fetch_elapsed+=time.monotonic()-started
                if self.flights.get(key) is flight:del self.flights[key]
                flight['event'].set()

    def categories(self,owner,revision,source,kind,*,parental_filter=False,live_counts=False):
        if kind not in KINDS:raise ValueError('Tipo inválido')
        result=self._cached(owner,revision,source,KINDS[kind][0])
        if not isinstance(result,list):raise ValueError('Categorias Xtream indisponíveis')
        rows=[]
        for entry in result:
            row={'id':identifier(entry['category_id']),'name':str(entry.get('category_name') or 'Sem categoria')}
            if live_counts and kind=='live':
                for key in ('stream_count','channel_count','streams_count','num_streams'):
                    value=entry.get(key)
                    if type(value) in (int,str) and re.fullmatch(r'[0-9]{1,5}',str(value)):
                        row['_live_total']=int(value)
                        break
            rows.append(row)
        # Endpoints remain authoritative; a linear category accidentally returned
        # by a VOD endpoint is excluded, never reclassified into another section.
        if kind!='live':
            rows=[row for row in rows if not channel_group(row['name'])]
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

    def _live_open_allowed(self,fingerprint):
        with self.lock:
            until=self.live_cooldown.get(fingerprint,0)
        delay=math.ceil(until-time.monotonic())
        if delay>0:raise LiveCatalogError(429,delay)

    def _live_provider_failed(self,error,fingerprint):
        status=error.status
        if status==429:
            retry=max(1,error.retry_after if error.retry_after is not None else 60)
            with self.lock:
                expires=max(time.monotonic()+retry,self.live_cooldown.get(fingerprint,0))
                _put_bounded(self.live_cooldown,fingerprint,expires,128)
            raise LiveCatalogError(429,retry) from None
        if status>=500 and status!=501:
            raise LiveCatalogError(503,max(1,error.retry_after or 2)) from None
        raise error

    @staticmethod
    def _live_local_pressure(error):
        if str(error) in ('Provedor ocupado; tente novamente','Muitas solicitações em espera; tente novamente',
                          'Consulta em andamento; tente novamente','Não foi possível consultar o provedor; tente novamente'):
            raise LiveCatalogError(503,2) from None

    def _live_bulk(self,owner,revision,source,allowed,fingerprint):
        key=(owner,revision,fingerprint)
        now=time.monotonic()
        def lookup():
            with self.lock:
                cached=self.live_indexes.get(key)
                if cached and cached[0]>now:
                    self.live_indexes.move_to_end(key)
                    return True,cached[1]
                if self.live_bulk_unsupported.get(key,0)>now:return True,None
                return False,None
        found,value=lookup()
        if found:return value
        if not self.live_build_slot.acquire(blocking=False):
            raise LiveCatalogError(503,1)
        try:
            found,value=lookup()
            if found:return value
            with self.lock:epoch=self.vod_epoch
            self._live_open_allowed(fingerprint)
            try:raw=self._cached(owner,revision,source,'get_live_streams')
            except OriginCatalogError as error:
                # Older/category-only servers often reject a bulk request. The
                # unchanged scoped path handles those, never a known throttle.
                if error.status not in (400,404,405,501):
                    self._live_provider_failed(error,fingerprint)
                raw=None
            except ValueError as error:
                self._live_local_pressure(error)
                if str(error) not in ('Resposta Xtream inválida',
                        'Resposta do provedor muito grande; use categoria menor ou modo M3U'):
                    raise
                raw=None
            index={}
            if isinstance(raw,list) and 0<len(raw)<=30000:
                # Keep only fields used by page/search and a hard text budget;
                # the provider response cache already bounds the original payload.
                used=0
                for row in raw:
                    if not isinstance(row,dict):continue
                    category=live_row_category(row)
                    stream_id=str(row.get('stream_id',''))
                    if category not in allowed or not SAFE_ID.fullmatch(stream_id):continue
                    compact={'category_id':category,'stream_id':stream_id}
                    limits={'name':240,'stream_icon':2048,'cover':2048,'added':20,
                            'num':12,'channel_number':12,'genre':100,'cast':200,'director':120,'plot':400}
                    for field,limit in limits.items():
                        value=row.get(field)
                        if type(value) in (int,str):
                            value=str(value)[:limit]
                            compact[field]=value
                            used+=len(value.encode('utf-8',errors='replace'))
                    if used>5*1024*1024:
                        index={}
                        break
                    index.setdefault(category,[]).append(compact)
            with self.lock:
                if epoch!=self.vod_epoch:
                    raise ValueError('Lista atualizada; tente novamente')
                if index:_put_bounded(self.live_indexes,key,(time.monotonic()+min(self.ttl,120),index),2)
                else:_put_bounded(self.live_bulk_unsupported,key,time.monotonic()+min(self.ttl,120),32)
            return index or None
        finally:
            self.live_build_slot.release()

    def _live_cached_scope(self,owner,revision,fingerprint,category):
        # During a provider pause, if both reads are already cached for this
        # exact authorized source and revision, no upstream retry is needed.
        cat_key=(owner,revision,fingerprint,'get_live_categories',())
        item_key=(owner,revision,fingerprint,'get_live_streams',(('category_id',category),))
        now=time.monotonic()
        with self.lock:
            cats=self.cache.get(cat_key)
            rows=self.cache.get(item_key)
            if not cats or not rows or now-min(cats[0],rows[0])>min(self.ttl,300):return None
        try:
            names={identifier(row['category_id']):str(row.get('category_name') or 'Sem categoria')
                for row in json.loads(cats[1]) if isinstance(row,dict)}
            items=json.loads(rows[1])
        except (ValueError,TypeError,KeyError):return None
        if category not in names or not isinstance(items,list):return None
        return names,items

    def page(self,owner,revision,source,kind,category,*,offset=0,limit=60,query='',order='provider',parental_filter=False,live_index=False):
        if kind not in KINDS:raise ValueError('Tipo inválido')
        category=identifier(category)
        fingerprint=None
        cached_scope=None
        if kind=='live' and live_index:
            fingerprint=hmac.digest(self.secret,json.dumps(source,sort_keys=True).encode(),'sha256')
            try:self._live_open_allowed(fingerprint)
            except LiveCatalogError:
                cached_scope=self._live_cached_scope(owner,revision,fingerprint,category)
                if cached_scope is None:raise
        try:
            if cached_scope is not None:
                allowed=cached_scope[0]
                categories=[]
            else:
                categories=self.categories(owner,revision,source,kind,live_counts=True) if fingerprint else self.categories(owner,revision,source,kind)
                allowed={c['id']:c['name'] for c in categories}
        except OriginCatalogError as error:
            if fingerprint:self._live_provider_failed(error,fingerprint)
            raise
        except ValueError as error:
            if fingerprint:self._live_local_pressure(error)
            raise
        if category not in allowed:raise ValueError('Categoria não autorizada')
        # An unfiltered response can be truncated, including inside its final
        # category. Reuse it only if the provider advertised a matching count
        # for that category; zero/unknown counts require the scoped request.
        expected=next((row.get('_live_total') for row in categories if row['id']==category),None) if fingerprint else None
        index=self._live_bulk(owner,revision,source,allowed,fingerprint) if expected else None
        result=cached_scope[1] if cached_scope is not None else index.get(category) if index else None
        if index and result is not None and (len(result)!=expected or len({row['stream_id'] for row in result})!=expected):
            result=None
        # Missing bulk rows do not establish that a category is empty.
        if result is None:
            if fingerprint:self._live_open_allowed(fingerprint)
            try:result=self._cached(owner,revision,source,KINDS[kind][1],category_id=category)
            except OriginCatalogError as error:
                if fingerprint:self._live_provider_failed(error,fingerprint)
                raise
            except ValueError as error:
                if fingerprint:self._live_local_pressure(error)
                raise
        if not isinstance(result,list):raise ValueError('Conteúdos Xtream indisponíveis')
        offset=max(0,int(offset));limit=max(1,min(100,int(limit)))
        if order not in ('provider','az','za','recent'):raise ValueError('Ordenação inválida')
        if order=='recent' and kind=='live':raise ValueError('Recém-adicionados disponível para filmes e séries')
        selected=[];total=0;terms=search_terms(str(query)[:180]);now=int(time.time())
        # Sort only this authorized category, before slicing; the response/cache size is already bounded.
        if order in ('az','za'):
            result=sorted(result,key=lambda r:(' '.join(search_terms(r.get('name') or '')),str(r.get(KINDS[kind][2],''))),reverse=order=='za')
        elif order=='recent':
            result=sorted((r for r in result if (added_timestamp(r.get('added'),now) or 0)>=now-30*86400),key=lambda r:(-int(r['added']),str(r.get(KINDS[kind][2],''))))
        for row in result:
            # Do not trust a provider that ignores the requested category filter.
            if fingerprint:
                if live_row_category(row)!=category or not SAFE_ID.fullmatch(str(row.get('stream_id',''))):continue
            elif str(row.get('category_id',''))!=category:continue
            ident=identifier(row[KINDS[kind][2]])
            name=str(row.get('name') or 'Sem título')
            if terms and not matches_title(' '.join((name,allowed[category],str(row.get('genre') or ''),str(row.get('cast') or ''),str(row.get('director') or ''),str(row.get('plot') or ''))),terms):continue
            if offset<=total<offset+limit:
                ext=str(row.get('container_extension') or 'mp4') if kind=='movie' else ''
                if kind=='movie' and not SAFE_EXT.fullmatch(ext):raise ValueError('Extensão inválida')
                item={'id':ident,'kind':kind,'name':name,'category':category,
                    'logo':str(row.get('stream_icon') or row.get('cover') or ''),
                    'added_at':added_timestamp(row.get('added'),now),
                    'token':self._token(owner,revision,kind,ident,ext)}
                if kind=='live':
                    number=str(row.get('num') or row.get('channel_number') or '')
                    if re.fullmatch(r'[0-9]{1,8}',number):item['number']=number
                else:
                    year=re.match(r'^((?:18|19|20|21)\d{2})(?:$|-\d{2}-\d{2}(?:$|T))',
                                  str(row.get('year') or row.get('releaseDate') or row.get('releasedate') or ''))
                    if year:item['year']=year[1]
                if parental_filter:item['adult']=adult_category(allowed[category])
                selected.append(item)
            total+=1
        return {'version':revision,'items':selected,'count':total,'next':offset+limit if offset+limit<total else None}

    def vod_browse(self,owner,revision,source,kind,category=None,*,order='az',query='',offset=0,
                   limit=60,recent_only=False,parental_filter=False,adult_category_open=False,release_year=None):
        """Return one sorted window of permitted VOD; never sign the whole catalogue."""
        from home_curator import number
        if kind not in ('movie','series') or order not in ('az','za','recent','year','rating'):
            raise ValueError('Tipo ou ordenação inválida')
        category=identifier(category) if category not in ('',None) else None
        limit=max(1,min(96,int(limit)));offset=max(0,min(1000000,int(offset)))
        action,id_field=KINDS[kind][1:]
        key=(owner,revision,kind)
        now=int(time.time())

        def read_index():
            with self.lock:
                cached=self.vod_indexes.get(key)
                epoch=self.vod_epoch
                if cached and time.monotonic()-cached[0]<min(self.ttl,90):
                    self.vod_indexes.move_to_end(key)
                    return cached[1:]
            names={c['id']:c['name'] for c in self.categories(owner,revision,source,kind)}
            if category is not None and category not in names:raise ValueError('Categoria não autorizada')
            try:bulk=self._cached(owner,revision,source,action)
            except (OSError,ValueError):bulk=None
            if not isinstance(bulk,list):
                return names,None,{},None
            groups={x:[] for x in names}; seen=set()
            adult_ids=frozenset(k for k,v in names.items() if adult_category(v))
            if len(bulk)>80000:raise ValueError('Catálogo excede o limite da visualização')
            for raw in bulk:
                group=vod_row_category(raw,names,adult_ids)
                if group is None:continue
                row=make_row(raw,names,group)
                if not row or (group,row['id']) in seen:continue
                seen.add((group,row['id']));groups[group].append(row)
            # Some providers return [] to the unfiltered call but serve actual categories.
            all_rows=[r for rows in groups.values() for r in rows]
            if not all_rows and names:return names,None,{},None
            with self.lock:
                if epoch!=self.vod_epoch:raise ValueError('Lista atualizada; tente novamente')
                compiled=dict(family=[r for r in all_rows if r['category'] not in adult_ids],
                              adult=adult_ids,orders=OrderedDict())
                self.vod_indexes[key]=(time.monotonic(),names,all_rows,groups,compiled)
                self.vod_indexes.move_to_end(key)
                while len(self.vod_indexes)>2:self.vod_indexes.popitem(last=False)
            return names,all_rows,groups,compiled

        def make_row(raw,names,group):
            if group is None:return None
            try:ident=identifier(raw.get(id_field))
            except ValueError:return None
            if kind=='movie' and not SAFE_EXT.fullmatch(str(raw.get('container_extension') or 'mp4')):return None
            name=str(raw.get('name') or 'Sem título')[:240]
            row=dict(id=ident,kind=kind,category=group,category_name=names[group],name=name,
                     _search=' '.join(search_terms(name)),added_at=added_timestamp(raw.get('added') or raw.get('last_modified'),now),
                     rating=min(10,number(raw.get('rating')) or number(raw.get('rating_5based'))*2))
            year=re.match(r'^((?:18|19|20|21)[0-9]{2})',str(raw.get('year') or raw.get('releaseDate') or raw.get('releasedate') or ''))
            if year:row['year']=year[1]
            if not year:
                selected=re.search(r'[(\[]((?:19|20)[0-9]{2})[)\]]',name)
                if selected:row['year']=selected[1]
            for field,cap in (('genre',100),('duration',32),('plot',300)):
                value=raw.get(field)
                if isinstance(value,str) and value.strip():row[field]=value.strip()[:cap]
            seasons=str(raw.get('seasons_count') or raw.get('season_count') or raw.get('seasons') or '')
            if kind=='series' and seasons.isdecimal() and len(seasons)<=4:row['seasons']=int(seasons)
            for field,candidates in (('logo',[raw.get('stream_icon') or raw.get('cover')]),
                                     ('backdrop',raw.get('backdrop_path') or raw.get('backdrop') or [])):
                if isinstance(candidates,str):candidates=[candidates]
                if not isinstance(candidates,list):continue
                for val in candidates[:4]:
                    if not isinstance(val,str) or len(val)>1024 or not re.match(r'^https?://',val,re.I):continue
                    try:u=urlsplit(val)
                    except ValueError:continue
                    try:
                        if not u.hostname or u.username or u.password or u.query or u.fragment or (field=='backdrop' and u.scheme!='https'):continue
                        if any(str(secret) in unquote(u.path).split('/') for secret in source.get('auth',{}).values() if secret):continue
                    except ValueError:continue
                    row[field]=val;break
            return row

        # Bound simultaneous normalization of large upstream JSON responses.
        if not self.vod_build_slots.acquire(timeout=1.0):
            raise ValueError('Catálogo ocupado; tente novamente')
        try:names,all_rows,groups,compiled=read_index()
        finally:self.vod_build_slots.release()
        if category is not None and category not in names:raise ValueError('Categoria não autorizada')
        adult_ids=compiled['adult'] if compiled else frozenset(ident for ident,name in names.items() if adult_category(name))
        adult=adult_ids if parental_filter else frozenset()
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
                allowed_rows=[r for raw in rows if vod_row_category(raw,names,adult_ids)==requested
                              and (r:=make_row(raw,names,requested))]
                category_counts[requested]=len(allowed_rows)
                if len(source_rows)+len(allowed_rows)>80000:raise ValueError('Catálogo excede o limite da visualização')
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
        if category in adult and (not adult_category_open or query or recent_only):
            source_rows=[]
        threshold=now-30*86400
        terms=search_terms(str(query)[:180])
        order_cache=compiled['orders'] if compiled and not query and not release_year else None
        order_key=(parental_filter,category,order,adult_category_open if category in adult else False,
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
              'rating':lambda r:(-float(r['rating']),*alpha(r))}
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
                'items':[{**{k:v for k,v in row.items() if k!='_search'},**({'adult':row['category'] in adult} if parental_filter else {})} for row in filtered[offset:offset+limit]]}

    def home_candidates(self,owner,revision,source,kind,*,tokenize=True,parental_filter=False):
        """Bounded candidate scan of authorized VOD only; no details fan-out."""
        if kind not in ('movie','series'):raise ValueError('Tipo inválido')
        from home_curator import number, popularity, rank, valid_art
        from artwork_thumbs import static_url
        credentials=tuple(source.get('auth',{}).values())
        def relay_art(value):
            return isinstance(value,str) and value.startswith('http://') and static_url(value,credentials) is not None
        categories={c['id']:c['name'] for c in self.categories(owner,revision,source,kind) if not parental_filter or not adult_category(c['name'])}
        if not categories:return []
        action, id_field=KINDS[kind][1:]
        now=int(time.time())
        records={}
        def collect(rows, expected=None):
            if not isinstance(rows,list):return
            for row in rows[:35000]:
                if not isinstance(row,dict):continue
                category=str(row.get('category_id',''))
                if category not in categories or (expected is not None and expected!=category):continue
                images=[row.get(field) for field in ('stream_icon','cover','cover_big','movie_image')]
                logo=next((url for url in images if valid_art(url)),None)
                if logo is None:logo=next((url for url in images if relay_art(url)),None)
                if logo is None:continue
                try:ident=identifier(row.get(id_field))
                except ValueError:continue
                ext=str(row.get('container_extension') or 'mp4') if kind=='movie' else ''
                if (kind=='movie' and not SAFE_EXT.fullmatch(ext)) or (category,ident) in records:continue
                name=str(row.get('name') or 'Sem título')[:240]
                date=str(row.get('year') or row.get('releaseDate') or row.get('releasedate') or '')
                item={'name':name,'id':ident,'category':category,
                      'category_name':categories[category],'kind':kind,'logo':logo,
                      'year':date[:10],'rating':number(row.get('rating')) or number(row.get('rating_5based'))*2,
                      'added_at':added_timestamp(row.get('added'),now)}
                # Lightweight metadata already present in the VOD listing.
                # Do not fetch details for every tile or return the provider's raw record.
                for field,cap in (('genre',120),('duration',32),('plot',350)):
                    value=row.get(field)
                    if isinstance(value,str) and value.strip():item[field]=value.strip()[:cap]
                records[(category,ident)]=(item,ext)
        try:collect(self._cached(owner,revision,source,action))
        except (ValueError,OSError):pass
        # Some upstreams only serve filtered categories. Visit a bounded
        # number and stop fetching once there is an adequate replacement pool.
        if len(records)<24:
            ordered=sorted(categories,key=lambda k:not bool(re.search(r'lan[cç]amento|popular|em alta|top\b',categories[k],re.I)))
            for category in ordered[:10]:
                try:collect(self._cached(owner,revision,source,action,category_id=category),category)
                except (ValueError,OSError):continue
                if len(records)>=100:break
        ranked=rank((item for item,_ in records.values()),kind,popularity(kind),now,relay_art=relay_art)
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

    def resolve_item(self,owner,revision,source,kind,category,ident,*,artwork=False,media_meta=False):
        """Refresh a favorite from the current authorized category, never trust client URLs."""
        ident=identifier(ident);category=identifier(category)
        if kind not in KINDS:raise ValueError('Tipo inválido')
        names={c['id']:c.get('name','') for c in self.categories(owner,revision,source,kind)}
        if category not in names:
            raise ValueError('Categoria não autorizada')
        result=self._cached(owner,revision,source,KINDS[kind][1],category_id=category)
        if not isinstance(result,list):raise ValueError('Conteúdos Xtream indisponíveis')
        adult_ids=frozenset(k for k,v in names.items() if adult_category(v)) if kind!='live' else frozenset()
        for row in result:
            if not isinstance(row,dict) or str(row.get(KINDS[kind][2],''))!=ident:continue
            if (str(row.get('category_id','')) if kind=='live' else vod_row_category(row,names,adult_ids))!=category:continue
            ext=str(row.get('container_extension') or 'mp4') if kind=='movie' else ''
            if kind=='movie' and not SAFE_EXT.fullmatch(ext):raise ValueError('Extensão inválida')
            logo=str(row.get('stream_icon') or row.get('cover') or '')
            item={'id':ident,'kind':kind,'category':category,'name':str(row.get('name') or 'Sem título'),
                  'logo':logo,'token':self._token(owner,revision,kind,ident,ext)}
            if media_meta and kind in ('movie','series'):
                item['_native_hints']=self.native_hints(row, names[category], ext)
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
            return item
        raise ValueError('Conteúdo não está mais disponível nesta lista')

    def search(self,owner,revision,source,query,cursor=None,limit=60,*,parental_filter=False):
        """Search every category progressively, at most one category per request.
        Cursor encodes position only; all categories are checked against current credentials.
        """
        query=str(query).strip()
        if not 1<=len(query)<=180 or not search_terms(query):raise ValueError('Busca: informe de 1 a 180 caracteres')
        limit=max(1,min(100,int(limit)))
        cursor=cursor or {}
        if not isinstance(cursor,dict):raise ValueError('Posição inválida')
        kinds=list(KINDS);ki=int(cursor.get('kind',0));ci=int(cursor.get('category',0));offset=int(cursor.get('offset',0))
        if not 0<=ki<len(kinds) or ci<0 or offset<0:raise ValueError('Posição inválida')
        while ki<len(kinds):
            kind=kinds[ki];cats=self.categories(owner,revision,source,kind)
            if parental_filter:cats=[cat for cat in cats if not adult_category(cat['name'])]
            if ci>=len(cats):ki+=1;ci=0;offset=0;continue
            cat=cats[ci]
            page=self.page(owner,revision,source,kind,cat['id'],offset=offset,limit=limit,query=query,parental_filter=parental_filter)
            for item in page['items']:item['category_name']=cat['name']
            nxt={'kind':ki,'category':ci,'offset':page['next']} if page['next'] is not None else {'kind':ki,'category':ci+1,'offset':0}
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
        if not isinstance(source_rows,list):raise ValueError('Catálogo indisponível')
        def complete(row,group):
            try:stream_id=identifier(row.get('stream_id'))
            except ValueError:return None
            ext=str(row.get('container_extension') or 'mp4')
            if not SAFE_EXT.fullmatch(ext):return None
            return dict(id=stream_id,kind='movie',direct=True,category=group,category_name=names[group],
                        name=str(row.get('name') or 'Sem título')[:240],
                        logo=row.get('stream_icon') or row.get('poster') or row.get('cover') or row.get('logo') or '',
                        year=row.get('year') or row.get('releaseDate') or row.get('releasedate') or '',
                        cast=row.get('cast') or row.get('actors') or '',original_title=row.get('original_title') or '',
                        token=self._token(owner,revision,'movie',stream_id,ext))
        item=None
        related=[]
        for raw in source_rows:
            if vod_row_category(raw,names,adults)!=category:continue
            if str(raw.get('stream_id'))==ident:item=complete(raw,category)
            if len(related)<300:
                candidate=complete(raw,category)
                if candidate:related.append(candidate)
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
                if not isinstance(bulk,list) or len(bulk)>80000 or (not bulk and names):return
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

    def details(self,owner,revision,source,kind,category,ident):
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

    def epg(self,owner,revision,source,category,ident):
        item=self.resolve_item(owner,revision,source,'live',category,ident)
        data=self._cached(owner,revision,source,'get_short_epg',stream_id=item['id'],limit=8)
        listings=data.get('epg_listings') if isinstance(data,dict) else None
        if not isinstance(listings,list):raise ValueError('Guia de programação indisponível')
        def stamp(value):
            try:
                n=int(value)
                return n if 0<n<4102444800 else None
            except (TypeError,ValueError):return None
        result=[]
        for entry in listings[:8]:
            if not isinstance(entry,dict):continue
            start=stamp(entry.get('start_timestamp'));end=stamp(entry.get('stop_timestamp'))
            result.append({'title':self._guide_text(entry.get('title')),'description':self._guide_text(entry.get('description')),
                'start':start,'end':end,'start_label':str(entry.get('start') or '')[:40],
                'end_label':str(entry.get('end') or '')[:40]})
        return result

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
        item=self.resolve_item(owner,revision,source,'live',category,ident)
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
                result.append({'title':self._guide_text(row.get('title') or row.get('name')),'description':self._guide_text(row.get('description') or row.get('desc')),
                    'start':start,'end':end,'start_label':datetime.fromtimestamp(start,zone).strftime('%H:%M'),
                    'end_label':datetime.fromtimestamp(end,zone).strftime('%H:%M')})
            return result

        def future(rows):return any(row['start']>now for row in rows)
        full=parse(query('get_simple_data_table',stream_id=item['id']))
        short=[]
        if (not future([row for row in full if row['start']<midnight[1]])
            or not any(row['start']<=now<row['end'] for row in full)
            or count>=2 and not any(row['end']>midnight[1] for row in full)):
            short=parse(query('get_short_epg',stream_id=item['id'],limit=8))
        unique={}
        for program in full+short:
            unique.setdefault((program['start'],program['end']),program)
        programs=sorted(unique.values(),key=lambda row:(row['start'],row['end']))
        def view_day(n):
            start,end=midnight[n:n+2]
            def on_day(rows):
                return [row for row in rows if row['start']<end and row['end']>start]
            rows,on_full,on_short=on_day(programs),on_day(full),on_day(short)
            # Tomorrow can legitimately begin with a show that started today.
            has_future=bool(rows) if n else future(rows)
            full_future=bool(on_full) if n else future(on_full)
            return {'status':'available' if full_future else 'partial' if has_future else 'unavailable',
                'source':'full' if on_full else 'short' if on_short else 'none',
                'date':(date+timedelta(days=n)).isoformat(),'day_start':start,'day_end':end,'now':now,
                'future_available':has_future,'programs':rows}
        result=view_day(0)
        if count>=2:
            result['days']=[]
            for offset in range(count):
                day=view_day(offset)
                if offset==0 or day['programs']:
                    result['days'].append(dict(day,offset=offset))
        result['timezone']=str(zone)
        return result

    def episodes(self,owner,revision,source,token):
        kind,ident,_=self._verify(owner,revision,token)
        if kind!='series':raise ValueError('Item não é uma série')
        result=self._cached(owner,revision,source,'get_series_info',series_id=ident)
        episodes=result.get('episodes') if isinstance(result,dict) else None
        if not isinstance(episodes,dict):raise ValueError('Episódios indisponíveis')
        items=[]
        for season,rows in episodes.items():
            if not isinstance(rows,list):raise ValueError('Temporada inválida')
            for row in rows:
                episode=identifier(row['id']);ext=str(row.get('container_extension') or 'mp4')
                if not SAFE_EXT.fullmatch(ext):raise ValueError('Extensão inválida')
                items.append({'id':episode,'series_id':ident,'season':str(season),'episode':str(row.get('episode_num','')),
                    'name':str(row.get('title') or 'Episódio'),'kind':'episode',
                    'token':self._token(owner,revision,'episode',episode,ext,parent=ident)})
        return items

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

    def playback(self,owner,revision,source,token,*,live_output=None):
        kind,ident,ext=self._verify(owner,revision,token)
        if kind=='series':raise ValueError('Selecione um episódio')
        if kind=='live':ext=live_output if live_output in ('ts','m3u8') else 'm3u8' if source['output']=='m3u8' else 'ts'
        if kind not in ('live','movie','episode') or not SAFE_EXT.fullmatch(ext):
            raise ValueError('Formato inválido')
        path='series' if kind=='episode' else kind
        a=source['auth']
        return source['base']+'/'+path+'/'+quote(a['username'],safe='')+'/'+quote(a['password'],safe='')+'/'+ident+'.'+ext

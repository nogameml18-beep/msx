"""On-demand Xtream adapter. No full M3U download, no media proxy or persistent catalog.

Provider credentials remain server-side. The caller must authorize the selected
playlist before passing its identity and source. Every cached response is scoped
to that playlist revision, not merely to the provider hostname.
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import unicodedata
from collections import OrderedDict
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from provider_registry import base_url, credentials

KINDS = {'live':('get_live_categories','get_live_streams','stream_id'),
         'movie':('get_vod_categories','get_vod_streams','stream_id'),
         'series':('get_series_categories','get_series','series_id')}
MAX_RESPONSE = 16*1024*1024
CACHE_BYTES = 24*1024*1024
CACHE_TTL = 120
MAX_CACHE_FLIGHTS = 6
MAX_OWNER_CACHE_FLIGHTS = 4
MAX_CACHE_ENTRIES = 2048
MAX_REFRESH_FLIGHTS = 2
CACHE_WAIT_SECONDS = 20
MAX_CACHE_WAITERS = 24
MAX_WAITERS_PER_FLIGHT = 12
SAFE_ID = re.compile(r'^[0-9]{1,18}$')
SAFE_EXT = re.compile(r'^[a-zA-Z0-9]{1,8}$')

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

def added_timestamp(value,now):
    # Xtream's added field is a Unix timestamp, not the release date or last_modified.
    if isinstance(value,bool) or not re.fullmatch(r'[0-9]{1,10}',str(value)):return None
    n=int(value)
    return n if 946684800<=n<=now else None

def identifier(value):
    s=str(value)
    if not SAFE_ID.fullmatch(s):raise ValueError('Identificador inválido na resposta do provedor')
    return s

class ProviderBusy(ValueError):
    """Temporary local admission or wait limit, not invalid client input."""


class XtreamDirect:
    def __init__(self,opener,*,cache_bytes=CACHE_BYTES,ttl=CACHE_TTL):
        self.opener=opener
        self.secret=secrets.token_bytes(32)
        self.cache=OrderedDict()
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
                        cache_entries=len(self.cache),cache_entry_limit=MAX_CACHE_ENTRIES,cache_ttl_seconds=self.ttl,
                        active_fetches=len(self.flights),fetch_limit=MAX_CACHE_FLIGHTS,owner_fetch_limit=MAX_OWNER_CACHE_FLIGHTS,
                        active_refreshes=len(self.refreshes),refresh_limit=MAX_REFRESH_FLIGHTS,
                        active_waiters=self.waiters,waiter_limit=MAX_CACHE_WAITERS,waiter_limit_per_query=MAX_WAITERS_PER_FLIGHT,
                        hit_percent=round(100*m['hits']/requests,1) if requests else None,
                        fetch_mean_ms=round(1000*self.fetch_elapsed/completed,1) if completed else None)

    def _request(self,source,action=None,**params):
        query=dict(source['auth'])
        if action:query['action']=action
        query.update(params)
        url=source['base']+'/player_api.php?'+urlencode(query)
        raw=bytearray()
        with self.opener(url) as stream:
            while True:
                data=stream.readline(65536)
                if not data:break
                raw.extend(data)
                if len(raw)>MAX_RESPONSE:raise ValueError('Resposta do provedor muito grande; use categoria menor ou modo M3U')
        try:return bytes(raw),json.loads(raw)
        except (ValueError,UnicodeError):raise ValueError('Resposta Xtream inválida') from None

    def probe(self,source):
        _,result=self._request(source)
        info=result.get('user_info',{}) if isinstance(result,dict) else {}
        if str(info.get('auth'))!='1' or str(info.get('status','')).lower()!='active':
            raise ValueError('Credenciais Xtream não autorizadas')
        # Only the provider's explicit Unix-seconds date is accepted.
        raw=info.get('exp_date')
        expires=None
        if isinstance(raw,(str,int)) and not isinstance(raw,bool) and re.fullmatch(r'[0-9]{1,12}',str(raw)):
            value=int(raw)
            if 0<value<=253402300799:expires=value
        return {'expires':expires,'checked_at':int(time.time())}

    def _insert_cache_locked(self,key,raw):
        # Bound both payload bytes and metadata overhead.
        old=self.cache.pop(key,None)
        if old:self.used-=len(old[1])
        if len(raw)>self.cache_bytes:return
        while self.cache and (self.used+len(raw)>self.cache_bytes or len(self.cache)>=MAX_CACHE_ENTRIES):
            _,(_,evicted)=self.cache.popitem(last=False)
            self.used-=len(evicted);self.metrics['evictions']+=1
        self.cache[key]=(time.monotonic(),raw);self.used+=len(raw)

    def _invalidate_locked(self,owner):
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
                raise ProviderBusy('Atualização desta lista em andamento')
            if len(self.refreshes)>=MAX_REFRESH_FLIGHTS:
                self.metrics['refresh_busy']+=1
                raise ProviderBusy('Atualizações ocupadas; tente novamente')
            ticket={'invalidated':False}
            self.refreshes[owner]=ticket
        success=False
        try:
            validity=self.probe(source)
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
                    self._insert_cache_locked(key,raw)
            success=True
            return validity
        finally:
            with self.lock:
                self.metrics['refresh_ok' if success else 'refresh_error']+=1
                if self.refreshes.get(owner) is ticket:del self.refreshes[owner]

    def _wait_flight(self,flight):
        if not flight['event'].wait(CACHE_WAIT_SECONDS):
            with self.lock:self.metrics['timeouts']+=1
            raise ProviderBusy('Consulta em andamento; tente novamente')
        with self.lock:
            if flight['invalidated']:
                raise ValueError('Lista atualizada; tente novamente')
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
            item=self.cache.pop(key,None)
            if item:
                stamp,value=item;self.used-=len(value)
                if time.monotonic()-stamp<self.ttl:
                    self.cache[key]=(stamp,value);self.used+=len(value)
                    raw=value;self.metrics['hits']+=1
            if raw is None:
                flight=self.flights.get(key)
                leader=flight is None
                if leader:
                    if len(self.flights)>=MAX_CACHE_FLIGHTS or sum(k[0]==owner for k in self.flights)>=MAX_OWNER_CACHE_FLIGHTS:
                        self.metrics['busy']+=1
                        raise ProviderBusy('Provedor ocupado; tente novamente')
                    flight={'event':threading.Event(),'invalidated':False,'raw':None,'waiters':0}
                    self.flights[key]=flight;self.metrics['misses']+=1
                else:
                    if self.waiters>=MAX_CACHE_WAITERS or flight['waiters']>=MAX_WAITERS_PER_FLIGHT:
                        self.metrics['waiter_busy']+=1
                        raise ProviderBusy('Muitas solicitações em espera; tente novamente')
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
                self._insert_cache_locked(key,raw)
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

    def categories(self,owner,revision,source,kind):
        if kind not in KINDS:raise ValueError('Tipo inválido')
        result=self._cached(owner,revision,source,KINDS[kind][0])
        if not isinstance(result,list):raise ValueError('Categorias Xtream indisponíveis')
        return [{'id':identifier(r['category_id']),'name':str(r.get('category_name') or 'Sem categoria')} for r in result]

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

    def page(self,owner,revision,source,kind,category,*,offset=0,limit=60,query='',order='provider'):
        if kind not in KINDS:raise ValueError('Tipo inválido')
        category=identifier(category)
        allowed={c['id']:c['name'] for c in self.categories(owner,revision,source,kind)}
        if category not in allowed:raise ValueError('Categoria não autorizada')
        result=self._cached(owner,revision,source,KINDS[kind][1],category_id=category)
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
            if str(row.get('category_id',''))!=category:continue
            ident=identifier(row[KINDS[kind][2]])
            name=str(row.get('name') or 'Sem título')
            if terms and not matches_title(' '.join((name,allowed[category],str(row.get('genre') or ''),str(row.get('cast') or ''),str(row.get('director') or ''),str(row.get('plot') or ''))),terms):continue
            if offset<=total<offset+limit:
                ext=str(row.get('container_extension') or 'mp4') if kind=='movie' else ''
                if kind=='movie' and not SAFE_EXT.fullmatch(ext):raise ValueError('Extensão inválida')
                selected.append({'id':ident,'kind':kind,'name':name,'category':category,
                    'logo':str(row.get('stream_icon') or row.get('cover') or ''),
                    'added_at':added_timestamp(row.get('added'),now),
                    'media_format':('m3u8' if source['output']=='m3u8' else 'ts') if kind=='live' else ext,
                    'token':self._token(owner,revision,kind,ident,ext)})
            total+=1
        return {'version':revision,'items':selected,'count':total,'next':offset+limit if offset+limit<total else None}

    def resolve_item(self,owner,revision,source,kind,category,ident):
        """Refresh a favorite from the current authorized category, never trust client URLs."""
        ident=identifier(ident);category=identifier(category)
        if kind not in KINDS:raise ValueError('Tipo inválido')
        if category not in {c['id'] for c in self.categories(owner,revision,source,kind)}:
            raise ValueError('Categoria não autorizada')
        result=self._cached(owner,revision,source,KINDS[kind][1],category_id=category)
        if not isinstance(result,list):raise ValueError('Conteúdos Xtream indisponíveis')
        for row in result:
            if str(row.get('category_id',''))!=category or str(row.get(KINDS[kind][2],''))!=ident:continue
            ext=str(row.get('container_extension') or 'mp4') if kind=='movie' else ''
            if kind=='movie' and not SAFE_EXT.fullmatch(ext):raise ValueError('Extensão inválida')
            return {'id':ident,'kind':kind,'category':category,'name':str(row.get('name') or 'Sem título'),
                    'logo':str(row.get('stream_icon') or row.get('cover') or ''),
                    'media_format':('m3u8' if source['output']=='m3u8' else 'ts') if kind=='live' else ext,
                    'token':self._token(owner,revision,kind,ident,ext)}
        raise ValueError('Conteúdo não está mais disponível nesta lista')

    def search(self,owner,revision,source,query,cursor=None,limit=60,kind=None):
        """Search every category progressively, at most one category per request.
        Cursor encodes position only; all categories are checked against current credentials.
        """
        query=str(query).strip()
        if not 1<=len(query)<=180 or not search_terms(query):raise ValueError('Busca: informe de 1 a 180 caracteres')
        limit=max(1,min(100,int(limit)))
        cursor=cursor or {}
        if not isinstance(cursor,dict):raise ValueError('Posição inválida')
        kinds=list(KINDS)
        if kind is not None and kind not in KINDS:raise ValueError('Tipo de busca inválido')
        start=kinds.index(kind) if kind else 0;end=start+1 if kind else len(kinds)
        ki=int(cursor.get('kind',start));ci=int(cursor.get('category',0));offset=int(cursor.get('offset',0))
        if not start<=ki<end or ci<0 or offset<0:raise ValueError('Posição inválida')
        while ki<end:
            kind=kinds[ki];cats=self.categories(owner,revision,source,kind)
            if ci>=len(cats):ki+=1;ci=0;offset=0;continue
            cat=cats[ci]
            page=self.page(owner,revision,source,kind,cat['id'],offset=offset,limit=limit,query=query)
            for item in page['items']:item['category_name']=cat['name']
            nxt={'kind':ki,'category':ci,'offset':page['next']} if page['next'] is not None else {'kind':ki,'category':ci+1,'offset':0}
            return {'version':revision,'items':page['items'],'next':nxt,'scanned':cat['name']}
        return {'version':revision,'items':[],'next':None,'scanned':''}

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
        for key,aliases in {'plot':('plot','description'),'genre':('genre',),'cast':('cast','actors'),'director':('director',),'year':('releasedate','releaseDate','year'),'duration':('duration',),'rating':('rating',)}.items():
            for alias in aliases:
                value=info.get(alias)
                if isinstance(value,(str,int,float)) and str(value).strip():
                    result[key]=str(value)[:4000 if key=='plot' else 400];break
        # Artwork is optional, provider-supplied and never fetched by this server.
        for field in ('backdrop_path','backdrop','cover_big'):
            candidates=info.get(field)
            if isinstance(candidates,str):candidates=[candidates]
            if not isinstance(candidates,list):continue
            for image in candidates[:10]:
                if not isinstance(image,str) or len(image)>2048 or re.search(r'[\s{}\\]',image):continue
                try:parsed=urlsplit(image)
                except ValueError:continue
                if parsed.scheme=='https' and parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment and parsed.path:
                    result['backdrop']=image;break
            if 'backdrop' in result:break
        return result

    def epg(self,owner,revision,source,category,ident):
        item=self.resolve_item(owner,revision,source,'live',category,ident)
        data=self._cached(owner,revision,source,'get_short_epg',stream_id=item['id'],limit=8)
        listings=data.get('epg_listings') if isinstance(data,dict) else None
        if not isinstance(listings,list):raise ValueError('Guia de programação indisponível')
        def decode(value):
            raw=str(value or '')[:16000]
            try:
                decoded=base64.b64decode(raw,validate=True).decode('utf-8')
                if decoded and all(c.isprintable() or c in '\\r\\n\\t' for c in decoded):return decoded[:4000]
            except (ValueError,UnicodeError):pass
            return raw[:4000]
        def stamp(value):
            if isinstance(value,bool) or not isinstance(value,(str,int)):return None
            if isinstance(value,str) and (not value.isascii() or not value.isdecimal() or len(value)>10):return None
            n=int(value)
            return n if 0<n<4102444800 else None
        result=[];seen=set()
        # Providers sometimes send repeated, reversed or malformed entries.
        # Scan a bounded prefix, then return at most eight distinct programmes.
        for entry in listings[:64]:
            if not isinstance(entry,dict):continue
            start=stamp(entry.get('start_timestamp'));end=stamp(entry.get('stop_timestamp'))
            if start is not None and end is not None and end<=start:continue
            title=decode(entry.get('title'));description=decode(entry.get('description'))
            start_label=str(entry.get('start') or '')[:40];end_label=str(entry.get('end') or '')[:40]
            if not title and not description:continue
            key=(title,start,end,start_label if start is None else '',end_label if end is None else '')
            if key in seen:continue
            seen.add(key)
            result.append({'title':title,'description':description,'start':start,'end':end,
                'start_label':start_label,'end_label':end_label})
        result.sort(key=lambda row:(row['start'] is None,row['start'] or 0))
        return result[:8]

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
                    'name':str(row.get('title') or 'Episódio'),'kind':'episode','media_format':ext,
                    'token':self._token(owner,revision,'episode',episode,ext,parent=ident)})
        return items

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

    def vod_alternatives(self,owner,revision,source,token,category):
        """Only formats actually listed for the same signed VOD identity.
        Never guess an extension, follow a supplied URL, or match by title alone."""
        kind,ident,ext,parent=self._verify(owner,revision,token,with_parent=True)
        if kind not in ('movie','episode'):
            return []
        category=identifier(category)
        if kind=='movie':
            original=self.resolve_item(owner,revision,source,kind,category,ident)
            rows=self._cached(owner,revision,source,'get_vod_streams',category_id=category)
            matches=[r for r in rows if isinstance(r,dict) and str(r.get('stream_id'))==ident and str(r.get('category_id'))==category]
            if any(str(r.get('name') or 'Sem título')!=original['name'] for r in matches):
                return []
        else:
            series=self.resolve_item(owner,revision,source,'series',category,identifier(parent))
            rows=self.episodes(owner,revision,source,series['token'])
            same=[r for r in rows if r['id']==ident]
            if not same or len({(r['season'],r['episode'],r['name']) for r in same})!=1:
                return []
            matches=[{'container_extension':self._verify(owner,revision,r['token'])[2]} for r in same]
        formats={str(r.get('container_extension') or '') for r in matches}
        if ext not in formats:
            return []
        result=[]
        for extension in ('m3u8','mp4'):
            if extension in formats and extension!=ext:
                fresh=self._token(owner,revision,kind,ident,extension,parent=parent)
                result.append({'format':'hls' if extension=='m3u8' else 'mp4','url':self.playback(owner,revision,source,fresh)})
        return result

    def playback(self,owner,revision,source,token):
        kind,ident,ext=self._verify(owner,revision,token)
        if kind=='series':raise ValueError('Selecione um episódio')
        if kind=='live':ext='m3u8' if source['output']=='m3u8' else 'ts'
        if kind not in ('live','movie','episode') or not SAFE_EXT.fullmatch(ext):
            raise ValueError('Formato inválido')
        path='series' if kind=='episode' else kind
        a=source['auth']
        return source['base']+'/'+path+'/'+quote(a['username'],safe='')+'/'+quote(a['password'],safe='')+'/'+ident+'.'+ext

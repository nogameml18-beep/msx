"""Short-lived authorized thumbnail references; never accepts a client URL."""
from collections import OrderedDict
from dataclasses import dataclass,field
from io import BytesIO
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import http.client
import ipaddress
import re
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit, urlunsplit

from home_snapshot import public_art
from tv_media_relay import public_addresses, public_addresses_list
import provider_http_profiles as http_profiles
from media_delivery import EGRESS, thumbnail_enabled, direct_artwork
from provider_registry import PROVIDER_PORTS

PREFIX='/api/device/artwork-thumb/'
TOKEN=re.compile(r'[A-Za-z0-9_-]{32}')
MAX_INPUT=8*1024*1024
MAX_PIXELS=16_000_000
MAX_RESULT=700*1024
# Qualidade real de capa: 320x480 borrava em TV 1080p/4K e em celular
# com DPR 2-3 (tile de ~120-250px CSS). 480x720 cobre a grade sem
# baixar o original inteiro; thumbnail() nunca faz upscale.
POSTER_SIZE=(480,720)
# A distinct cache key prevents legacy accepted stills from being reused as series posters.
SERIES_POSTER_SIZE=(500,750)
# A distinct role key invalidates old landscape JPEGs previously accepted for films.
MOVIE_POSTER_SIZE=(488,732)
BACKDROP_SIZE=(1280,720)

def artwork_disk_limit():
    # Catálogo real tem dezenas de milhares de títulos (ex.: 21.602
    # filmes + 7.672 séries): 64MB/4.096 itens expulsava a capa antes
    # da próxima abertura. O teto continua limitado e configurável.
    raw=os.environ.get('WV_ARTWORK_CACHE_MB','256')
    try:mb=int(raw)
    except ValueError:mb=256
    return min(1024,max(8,mb))*1024*1024
TICKET_AGE=900
CACHE_AGE=86400
# Falha nunca é definitiva: 429/503 nem entram no cache (o cliente
# tenta de novo com backoff e o host pode liberar); 404/502 expiram
# rápido para a próxima tentativa buscar a capa real de novo.
FAILURE_AGE={404:12,502:5}
FORMATS={'image/jpeg':'JPEG','image/png':'PNG','image/webp':'WEBP','image/avif':'AVIF',
         'image/gif':'GIF','image/bmp':'BMP','image/x-ms-bmp':'BMP','image/tiff':'TIFF'}


def static_url(value,credentials=(),*,tmdb=False):
    if not isinstance(value,str) or len(value)>1000:return None
    try:
        u=urlsplit(value)
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password:return None
        if not public_art(u._replace(scheme='https').geturl()):return None
        if u.hostname=='image.tmdb.org' and not (tmdb and u.scheme=='https' and
                re.fullmatch(r'/t/p/w(?:185|342|500|780|1280)/[A-Za-z0-9_-]{1,100}\.(?:jpe?g|png|webp|avif)',u.path,re.I)):
            return None  # Ordinary callers still use client-side CDN resizing.
        # Prevent forwarding known provider credentials even without query strings.
        parts=u.path.split('/')
        for secret in credentials:
            if secret and (secret in parts or len(secret)>=6 and secret in u.path):return None
        return u
    except (TypeError,ValueError):return None


class ArtworkFailure(ValueError):
    def __init__(self, status, retry_after=None, profiles_tried=None):
        super().__init__('Imagem de origem indisponível')
        self.status=status
        self.retry_after=retry_after
        self.profiles_tried=http_profiles.sanitize_tried(profiles_tried)


def provider_url(value,credentials=(),*,tmdb=False):
    """Validate an artwork URL carried by an authorized catalog, not by the client.

    This is separate from static_url/public_art, which authorizes the much
    narrower URLs that may be returned directly to browsers or saved on disk.
    Every network hop still requires fresh public DNS validation and IP pinning.
    """
    if (not isinstance(value,str) or not value or len(value)>2048 or
            re.search(r'[\x00-\x1f\x7f-\x9f\\]',value)):
        return None
    # Listas reais trazem capa com espaço e acento latin1/UTF-8 sem
    # percent-encoding (ex.: ".../Ação e Aventura.jpg"). O outro app
    # abre porque o carregador de imagem codifica; rejeitar aqui
    # apagava a capa. Codifica caminho/query preservando os
    # separadores e o % já válido, sem afrouxar host/credencial.
    try:
        raw=urlsplit(value)
        if raw.hostname and not raw.hostname.isascii():
            host=raw.hostname.encode('idna').decode('ascii')
            netloc=host+(':'+str(raw.port) if raw.port else '')
            value=urlunsplit((raw.scheme,netloc,raw.path,raw.query,raw.fragment))
    except (TypeError,ValueError,UnicodeError):
        return None
    value=quote(value,safe=":/?#[]@!$&'()*+,;=%-._~")
    try:
        u=urlsplit(value)
        # Covers come from provider lists; only the same ports accepted for
        # catalog/DNS origins may be dialed. An arbitrary port in a cover URL
        # would turn the thumbnail fetcher into an internal port scanner.
        if (u.scheme not in ('http','https') or not u.hostname or '@' in u.netloc
                or u.fragment or u.port not in (None,)+PROVIDER_PORTS
                or not u.path.startswith('/')):
            return None
        if u.hostname=='image.tmdb.org':return static_url(value,credentials,tmdb=tmdb)
        if u.hostname.endswith(('.internal','.local','.localhost')):return None
        try:ip=ipaddress.ip_address(u.hostname)
        except ValueError:
            if not re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]*',u.hostname,re.I):return None
        else:
            if not routable(ip):return None
        path=unquote(u.path)
        query=unquote(u.query)
        if re.search(r'[\x00-\x1f\x7f-\x9f\\]',path+query):return None
        parts=path.split('/')+[value for pair in parse_qsl(u.query,keep_blank_values=True) for value in pair]
        if any(isinstance(x,str) and x and (x in parts or len(x)>=6 and x in path+'?'+query)
               for x in credentials):
            return None
        return u
    except (TypeError,ValueError):return None


def routable(ip):
    return (ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or
            ip.is_link_local or ip.is_unspecified) and not (ip.version==6 and (
            ip.ipv4_mapped or ip.sixtofour or ip.teredo or
            ip in ipaddress.ip_network('64:ff9b::/96') or
            ip in ipaddress.ip_network('64:ff9b:1::/48'))))


_REDIRECTS={301,302,303,307,308}
_ORIGINAL_PUBLIC_ADDRESSES=public_addresses


def _resolve_ips(host,port):
    if public_addresses is not _ORIGINAL_PUBLIC_ADDRESSES:
        return [public_addresses(host,port)]
    return public_addresses_list(host,port)


def inflate_artwork(raw,encoding):
    """Hosts de capa atrás de CDN às vezes gzipam mesmo com
    Accept-Encoding: identity; rejeitar apagava a capa. Descomprime
    com teto rígido de saída (anti zip-bomb)."""
    import zlib
    try:
        inflater=zlib.decompressobj(31 if encoding=='gzip' else -15)
        out=inflater.decompress(raw,MAX_INPUT+1)
        if len(out)>MAX_INPUT or inflater.unconsumed_tail:raise ArtworkFailure(502)
        return out
    except zlib.error:
        raise ArtworkFailure(502)


def download(u,credentials=()):
    deadline=time.monotonic()+7
    try:
        return _download_once(u,credentials,deadline)
    except ArtworkFailure as exc:
        delay=exc.retry_after
        if delay is None or exc.status==429:raise
    except (TimeoutError,ConnectionResetError):
        delay=.25
    # A second attempt gets only the original request's remaining budget.
    # Don't rotate origin or retry rate-limited, unsafe, missing or invalid images.
    if time.monotonic()+delay+.5>=deadline:raise ArtworkFailure(503)
    time.sleep(delay)
    return _download_once(u,credentials,deadline)


def _download_once(u,credentials,deadline):
    # Mesmo perfil/cache do catálogo neste host: capa no mesmo servidor
    # do painel não volta a bater no 406 que a importação já resolveu.
    # 406/403-WAF cascata; 429 nunca.
    original=u
    profile_order=http_profiles.cascade_order(u.geturl())
    request_cookies=http_profiles.new_request_cookie_jar()
    profiles_tried=[]
    for profile_index,profile_name in enumerate(profile_order):
        u=original
        visited=set()
        for _ in range(5):
            remaining=deadline-time.monotonic()
            if remaining<=0:raise ArtworkFailure(503)
            if u.geturl() in visited:raise ArtworkFailure(502)
            visited.add(u.geturl())
            port=u.port or (443 if u.scheme=='https' else 80)
            ips=_resolve_ips(u.hostname,port)
            if not all(routable(ipaddress.ip_address(ip)) for ip in ips):
                raise ArtworkFailure(502)
            cls=http.client.HTTPSConnection if u.scheme=='https' else http.client.HTTPConnection
            options={'context':ssl.create_default_context()} if u.scheme=='https' else {}
            limit=min(3,remaining)
            headers=http_profiles.headers_for(
                profile_name,
                current_user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                current_accept='image/*',current_encoding='identity',
                current_connection='close',accept_kind='image',
                allow_encoding=('gzip','deflate'),
                cookie=request_cookies.cookie_header(http_profiles.origin_key(u.geturl())))
            # Fallback IPv4/IPv6 pinado: AAAA morto não apaga a capa se
            # o A responde (e vice-versa), sem tocar IP não-público.
            connection=None;response=None;last_error=None
            for pinned in ips[:4]:
                connection=cls(u.hostname,port,timeout=limit,**options)
                def connect(_address,timeout=None,source_address=None,pinned=pinned):
                    return socket.create_connection((pinned,port),timeout=limit,source_address=source_address)
                connection._create_connection=connect
                try:
                    request_path=u.path+('?' + u.query if u.query else '')
                    connection.request('GET',request_path,headers=headers)
                    response=connection.getresponse()
                    break
                except (OSError,http.client.HTTPException) as error:
                    last_error=error
                    connection.close();connection=None
                    if isinstance(error,ssl.SSLError):raise
                    continue
            if response is None:
                if last_error is not None:raise last_error
                raise ArtworkFailure(503)
            try:
                try:_set_cookies=response.msg.get_all('Set-Cookie')
                except Exception:_set_cookies=None
                if isinstance(_set_cookies,(list,tuple)):
                    request_cookies.store_cookies(http_profiles.origin_key(u.geturl()),_set_cookies)
                if response.status in _REDIRECTS:
                    location=response.getheader('Location')
                    if not isinstance(location,str) or not location or re.search(r'[\x00-\x20\x7f-\x9f\\]',location):return None
                    u=provider_url(urljoin(u.geturl(),location),credentials,tmdb=True)
                    if u is None:raise ArtworkFailure(502)
                    continue
                if (http_profiles.should_cascade(response.status,response.getheader)
                        and profile_index+1<len(profile_order)):
                    profiles_tried.append(profile_name)
                    http_profiles.MEMORY.invalidate(http_profiles.origin_key(u.geturl()),profile_name)
                    http_profiles.MEMORY.invalidate(http_profiles.origin_key(original.geturl()),profile_name)
                    break
                if response.status in (404,410):raise ArtworkFailure(404)
                if response.status==429:
                    hint=response.getheader('Retry-After')
                    wait=max(1,int(hint)) if hint and re.fullmatch(r'[0-9]{1,3}',hint) else 15
                    raise ArtworkFailure(429,wait,profiles_tried+[profile_name])
                if response.status in (408,425):raise ArtworkFailure(503)
                if response.status in (502,503,504):
                    hint=response.getheader('Retry-After')
                    wait=.25 if hint is None else max(.25,int(hint)) if re.fullmatch(r'[0-9]{1,2}',hint) else None
                    raise ArtworkFailure(502,wait)
                if response.status!=200:
                    raise ArtworkFailure(502,profiles_tried=profiles_tried+[profile_name])
                kind=response.headers.get_content_type()
                if kind not in FORMATS and kind!='application/octet-stream' and not kind.startswith('image/'):
                    raise ArtworkFailure(502)
                encoding=response.getheader('Content-Encoding','identity').lower()
                if encoding not in ('identity','gzip','deflate'):raise ArtworkFailure(502)
                length=response.getheader('Content-Length')
                if length is not None and (not re.fullmatch(r'[0-9]{1,9}',length) or int(length)>MAX_INPUT):
                    raise ArtworkFailure(502)
                data=bytearray()
                while len(data)<=MAX_INPUT and time.monotonic()<deadline:
                    chunk=response.read1(min(65536,MAX_INPUT+1-len(data)))
                    if not chunk:
                        raw=bytes(data)
                        if encoding!='identity':raw=inflate_artwork(raw,encoding)
                        http_profiles.MEMORY.remember(http_profiles.origin_key(u.geturl()),profile_name)
                        http_profiles.MEMORY.remember(http_profiles.origin_key(original.geturl()),profile_name)
                        return raw,kind
                    data.extend(chunk)
                raise ArtworkFailure(502)
            finally:connection.close()
        else:
            raise ArtworkFailure(502)
        # perfil recusado (406/403-WAF): próximo, pausa curta
        if deadline-time.monotonic()>.5:time.sleep(.15)
    raise ArtworkFailure(502,profiles_tried=profiles_tried)

def resize(data,mime,size):
    from PIL import Image,ImageOps
    formats=(FORMATS[mime],) if mime in FORMATS else tuple(dict.fromkeys(FORMATS.values()))
    with Image.open(BytesIO(data),formats=formats) as opened:
        orig_w,orig_h=opened.width,opened.height
        if orig_w<1 or orig_h<1 or orig_w*orig_h>MAX_PIXELS or getattr(opened,'is_animated',False):return None
        orientation=opened.getexif().get(274) if hasattr(opened,'getexif') else None
        # Proporção real (com rotação EXIF 5-8 largura/altura trocam).
        real_w,real_h=(orig_h,orig_w) if orientation in (5,6,7,8) else (orig_w,orig_h)
        if size in (SERIES_POSTER_SIZE,MOVIE_POSTER_SIZE):
            # Validate the original bytes, never crop a landscape/still into
            # a fake portrait. Nearly square legitimate film covers remain
            # acceptable; logos and tiny episode thumbnails are not VOD art.
            ratio=1.0 if size==SERIES_POSTER_SIZE else 1.08
            if real_w>real_h*ratio or real_w<64 or real_h<96:return None
        # Capa JPEG já no tamanho da grade: entrega os bytes originais
        # (qualidade máxima, sem recompressão nem custo de CPU que
        # enfileirava as outras capas). Só sem rotação EXIF pendente.
        if (mime=='image/jpeg' and orientation in (None,1)
                and real_w<=int(size[0]*1.2) and real_h<=int(size[1]*1.2)
                and len(data)<=MAX_RESULT):
            return data
        # Decode JPEG já reduzido: capa 2000x3000 não precisa virar
        # bitmap inteiro para gerar 480x720 (CPU da fila de capas).
        try:opened.draft('RGB',(size[0]*2,size[1]*2))
        except Exception:pass
        image=ImageOps.exif_transpose(opened)
        image.thumbnail(size,Image.Resampling.LANCZOS,reducing_gap=2)
        output=BytesIO()
        # JPEG travels more reliably across older TVs and strips source metadata.
        # Transparência compõe sobre o fundo escuro do card, não preto puro.
        if image.mode in ('RGBA','LA','PA') or (image.mode=='P' and 'transparency' in image.info):
            rgba=image.convert('RGBA')
            rgb=Image.new('RGB',rgba.size,(21,21,34))
            rgb.paste(rgba,mask=rgba.split()[3])
        else:
            rgb=image.convert('RGB')
        # Higher definition for normal photos; pathological noisy images still
        # fit the hard wire cap without converting them into a missing cover.
        for factor in (1,.8,.6):
            if factor!=1:
                rgb.thumbnail((max(1,int(size[0]*factor)),max(1,int(size[1]*factor))),Image.Resampling.LANCZOS,reducing_gap=2)
            for quality in (90,86,80,72):
                output.seek(0);output.truncate()
                rgb.save(output,'JPEG',quality=quality,optimize=False,progressive=False)
                if 0<output.tell()<=MAX_RESULT:return output.getvalue()
        return None


@dataclass
class ArtworkFlight:
    done: threading.Event=field(default_factory=threading.Event)
    result: tuple=(503,None)


class ArtworkDisk:
    """Private, bounded cache. The capability mapping is encrypted at rest."""
    def __init__(self,path,stamp,max_bytes):
        from source_vault import SourceVault
        self.path=Path(path);self.stamp=stamp;self.max_bytes=max_bytes
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.vault=SourceVault(self.path)
        self.lock=threading.RLock()
        with self.connect() as db:
            db.execute('PRAGMA auto_vacuum=INCREMENTAL')
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA secure_delete=FAST')
            db.execute("""CREATE TABLE IF NOT EXISTS artwork(
                ticket TEXT PRIMARY KEY, lookup TEXT NOT NULL UNIQUE,
                owner TEXT NOT NULL, revision TEXT NOT NULL,
                protected TEXT NOT NULL, jpeg BLOB, touched INTEGER NOT NULL)""")
            db.execute('CREATE INDEX IF NOT EXISTS artwork_owner ON artwork(owner,revision)')
            db.execute('CREATE INDEX IF NOT EXISTS artwork_age ON artwork(touched,ticket)')
        os.chmod(self.path,0o600)

    @contextlib.contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=.3)
        try:
            db.execute('PRAGMA wal_autocheckpoint=128')
            db.execute('PRAGMA secure_delete=FAST')
            db.execute('PRAGMA max_page_count='+str(max(128,(self.max_bytes+max(4*1024*1024,self.max_bytes//8))//4096)))
            with db:yield db
        finally:db.close()

    @staticmethod
    def key(url,size,scope,stamp):
        # Session stamp has cryptographic entropy (token hash), preventing
        # offline dictionary lookup of URL-bearing inputs from this cache.
        return hashlib.sha256(json.dumps((url,size,scope,stamp),separators=(',',':')).encode()).hexdigest()

    def trim(self,db,keep=None):
        count,total=db.execute('SELECT COUNT(*),COALESCE(SUM(COALESCE(length(jpeg),0)+length(protected)),0) FROM artwork').fetchone()
        if count<=32768 and total<=self.max_bytes:return
        victims=[]
        for ticket,weight in db.execute('SELECT ticket,COALESCE(length(jpeg),0)+length(protected) FROM artwork WHERE ticket<>? ORDER BY touched,ticket',(keep or '',)):
            victims.append((ticket,));count-=1;total-=weight
            if count<=30000 and total<=self.max_bytes*9//10:break
        db.executemany('DELETE FROM artwork WHERE ticket=?',victims)

    def issue(self,url,size,scope,credentials):
        # Partial/legacy grants remain short-lived and are never persisted.
        if scope[2].startswith(('preview:','legacy:')):return ''
        stamp=self.stamp(scope)
        if not stamp:return ''
        key=self.key(url,size,scope,stamp)
        with self.lock,self.connect() as db:
            row=db.execute('SELECT ticket,touched FROM artwork WHERE lookup=?',(key,)).fetchone()
            now=int(time.time())
            if row:
                if row[1]<now-60:db.execute('UPDATE artwork SET touched=? WHERE ticket=?',(now,row[0]))
                return PREFIX+row[0]
            if shutil.disk_usage(self.path.parent).free<128*1024*1024:return ''
            ticket=secrets.token_urlsafe(24)
            sealed=self.vault.seal(json.dumps((url,size,scope,tuple(credentials),stamp),separators=(',',':')),'artwork:'+ticket)
            db.execute('INSERT INTO artwork VALUES (?,?,?,?,?,NULL,?)',(ticket,key,scope[1],scope[2],sealed,now))
            self.trim(db,ticket)
            return PREFIX+ticket

    def grant(self,ticket):
        with self.lock,self.connect() as db:
            row=db.execute('SELECT protected,touched FROM artwork WHERE ticket=?',(ticket,)).fetchone()
            if not row:return None
            try:url,size,scope,credentials,stamp=json.loads(self.vault.open(row[0],'artwork:'+ticket))
            except (ValueError,TypeError):return None
            # The endpoint additionally verifies the selected published
            # revision, license and tombstones before/after image rendering.
            if stamp!=self.stamp(tuple(scope)):return None
            if row[1]<int(time.time())-60:db.execute('UPDATE artwork SET touched=? WHERE ticket=?',(int(time.time()),ticket))
            return url,tuple(size),tuple(scope),tuple(credentials)

    def status(self,url,size,scope,*,payload=False):
        stamp=self.stamp(scope)
        if not stamp:return None
        key=self.key(url,size,scope,stamp)
        with self.lock,self.connect() as db:
            row=db.execute('SELECT '+('jpeg' if payload else 'jpeg IS NOT NULL')+' FROM artwork WHERE lookup=?',(key,)).fetchone()
            return row[0] if row and row[0] else None

    def store(self,url,size,scope,result):
        if shutil.disk_usage(self.path.parent).free<128*1024*1024:return
        stamp=self.stamp(scope)
        if not stamp:return
        key=self.key(url,size,scope,stamp)
        with self.lock,self.connect() as db:
            # A deletion/replacement during a fetch cannot recreate a grant.
            row=db.execute('UPDATE artwork SET jpeg=?,touched=? WHERE lookup=? RETURNING ticket',(result,int(time.time()),key)).fetchone()
            if row:self.trim(db,row[0])

    def invalidate(self,owner,keep_revision=None):
        with self.lock,self.connect() as db:
            if keep_revision is None:db.execute('DELETE FROM artwork WHERE owner=?',(owner,))
            else:db.execute('DELETE FROM artwork WHERE owner=? AND revision<>?',(owner,keep_revision))
            db.execute('PRAGMA incremental_vacuum(128)')


class ArtworkThumbs:
    def __init__(self, *, capacity=4096, bytes_limit=16*1024*1024, fetch=None, clock=time.monotonic, persistent_path=None, stamp=None, disk_bytes=None):
        self.lock=threading.Lock()
        # Antes: 5 slots + 12 admitidos; uma rajada de 120 capas
        # (grade + aquecimento + detalhes) recebia 108x 503 imediato
        # e o cliente marcava a capa como perdida. Fila maior com
        # espera limitada absorve a rajada sem derrubar o host.
        self.slots=threading.BoundedSemaphore(8)
        self.admitted=threading.BoundedSemaphore(48)
        self.host_cooldown={}
        self.tickets=OrderedDict()
        self.by_content={}
        self.cache=OrderedDict()
        self.used=0
        self.pending={}
        self.capacity,self.bytes_limit,self.fetch,self.clock=capacity,bytes_limit,fetch,clock
        self.session_stamp=stamp
        self.disk=None
        if persistent_path and stamp:
            try:self.disk=ArtworkDisk(persistent_path,stamp,disk_bytes if disk_bytes is not None else artwork_disk_limit())
            except (OSError,sqlite3.Error,ValueError,RuntimeError):pass

    def disk_call(self,method,*args,**kwargs):
        if self.disk:
            try:return getattr(self.disk,method)(*args,**kwargs)
            except (OSError,sqlite3.Error,ValueError,RuntimeError):pass
        return None

    def invalidate(self,owner,keep_revision=None):
        def stale(key):return key[2][1]==owner and (keep_revision is None or key[2][2]!=keep_revision)
        with self.lock:
            for ticket,(_,key,_,_) in list(self.tickets.items()):
                if stale(key):
                    self.tickets.pop(ticket,None);self.by_content.pop(key,None)
            for key,(_,_,payload) in list(self.cache.items()):
                if stale(key):
                    self.used-=len(payload or b'');self.cache.pop(key,None)
        self.disk_call('invalidate',owner,keep_revision)

    def issue(self,url,scope,*,credentials=(),backdrop=False,tmdb=False,series_poster=False,movie_poster=False):
        if not thumbnail_enabled() or not EGRESS.allows(1):return ''
        target=provider_url(url,credentials,tmdb=tmdb)
        if target is None:return ''
        key=(target.geturl(),BACKDROP_SIZE if backdrop else SERIES_POSTER_SIZE if series_poster else MOVIE_POSTER_SIZE if movie_poster else POSTER_SIZE,scope)
        stable=self.disk_call('issue',*key,credentials)
        if stable:return stable
        try:stamp=self.session_stamp(scope) if self.session_stamp else None
        except (OSError,sqlite3.Error,ValueError,RuntimeError):return ''
        if self.session_stamp and not stamp:return ''
        with self.lock:
            now=self.clock()
            known=self.by_content.get(key)
            if known and self.tickets[known][0]>now and self.tickets[known][3]==stamp:return PREFIX+known
            if known:self.tickets.pop(known,None)
            ticket=secrets.token_urlsafe(24)
            self.tickets[ticket]=(now+TICKET_AGE,key,tuple(credentials),stamp)
            self.by_content[key]=ticket
            while len(self.tickets)>self.capacity:
                outdated,(_,old,_,_)=self.tickets.popitem(last=False)
                if self.by_content.get(old)==outdated:self.by_content.pop(old)
            return PREFIX+ticket

    def grant(self,ticket):
        if not TOKEN.fullmatch(ticket):return None
        stable=self.disk_call('grant',ticket)
        if stable:return stable
        with self.lock:row=self.tickets.get(ticket)
        if not row or row[0]<=self.clock():return None
        if self.session_stamp:
            try:stamp=self.session_stamp(row[1][2])
            except (OSError,sqlite3.Error,ValueError,RuntimeError):return None
            if not stamp or stamp!=row[3]:return None
        return (*row[1],row[2])

    def render(self,grant):
        return self.render_status(grant)[1]

    def render_status(self,grant):
        url,size,scope,credentials=grant
        key=url,size,scope
        with self.lock:
            item=self.cache.get(key)
            if item:
                if item[0]>self.clock():
                    self.cache.move_to_end(key)
                    return item[1],item[2]
                self.used-=len(self.cache.pop(key)[2] or b'')
        disk_result=self.disk_call('status',url,size,scope,payload=True)
        if disk_result:
            # Retain a tiny hot set in memory; no repeated disk read on
            # subsequent Home renders. Disk remains authoritative on restart.
            with self.lock:
                previous=self.cache.pop(key,None)
                if previous:self.used-=len(previous[2] or b'')
                self.cache[key]=(self.clock()+CACHE_AGE,200,disk_result)
                self.used+=len(disk_result)
                while self.used>self.bytes_limit or len(self.cache)>256:
                    self.used-=len(self.cache.popitem(last=False)[1][2] or b'')
            return 200,disk_result
        with self.lock:
            if not self.admitted.acquire(blocking=False):return 503,None
            flight=self.pending.get(key)
            leader=flight is None
            if leader:
                flight=self.pending[key]=ArtworkFlight()
        if not leader:
            try:
                return flight.result if flight.done.wait(8) else (503,None)
            finally:self.admitted.release()

        response=(503,None)
        acquired=False
        try:
            acquired=self.slots.acquire(timeout=6)
            if acquired:
                try:response=self._convert(url,size,credentials)
                except ImportError:
                    # Missing codec dependency is not a property of the origin.
                    response=(502,None)
                    return response
                status,result=response
                if status==200 and result:self.disk_call('store',url,size,scope,result)
                ttl=CACHE_AGE if result and len(result)<=self.bytes_limit else FAILURE_AGE.get(status)
                if ttl:
                    with self.lock:
                        self.cache[key]=(self.clock()+ttl,status,result)
                        self.used+=len(result or b'')
                        while self.used>self.bytes_limit or len(self.cache)>256:
                            self.used-=len(self.cache.popitem(last=False)[1][2] or b'')
            return response
        finally:
            with self.lock:
                self.pending.pop(key,None)
                flight.result=response
                flight.done.set()
            if acquired:self.slots.release()
            self.admitted.release()

    def cached_status(self,reference):
        """A revision-scoped proof; do not probe providers for a catalog page."""
        grant=self.grant(reference.removeprefix(PREFIX)) if isinstance(reference,str) and reference.startswith(PREFIX) else None
        if not grant:return None
        url,size,scope,_=grant
        with self.lock:
            row=self.cache.get((url,size,scope))
            if row and row[0]>self.clock():return row[1]
        return 200 if self.disk_call('status',url,size,scope) else None

    def source_status(self,target,scope,*,backdrop=False,series_poster=False,movie_poster=False):
        if not target:return None
        key=(target.geturl(),BACKDROP_SIZE if backdrop else SERIES_POSTER_SIZE if series_poster else MOVIE_POSTER_SIZE if movie_poster else POSTER_SIZE,scope)
        with self.lock:
            row=self.cache.get(key)
            if row and row[0]>self.clock():return row[1]
        return 200 if self.disk_call('status',*key) else None

    def _convert(self,url,size,credentials):
        target=provider_url(url,credentials,tmdb=True)
        if not target:return 502,None
        # Host que responde 429 repetido entra em cooldown: insistir
        # em todas as capas do mesmo host só prolonga o bloqueio.
        # Um 429 isolado não bloqueia a capa alternativa do mesmo
        # host. 429 não é cacheado como falha da capa; o cliente
        # tenta de novo com backoff depois do Retry-After.
        # Scope by credential identity: one account's 429 on a shared
        # provider host must not block every other account's covers.
        # Public sources (no credentials, e.g. TMDB) keep one shared scope.
        cooldown_key=(target.hostname,
                      hashlib.sha256(repr(tuple(credentials)).encode()).hexdigest())
        with self.lock:
            row=self.host_cooldown.get(cooldown_key)
            if row and row[0]>self.clock():return 429,None
            if row and row[0] and row[0]<=self.clock():
                self.host_cooldown.pop(cooldown_key,None)
        try:
            raw=self.fetch(target) if self.fetch is not None else download(target,credentials)
        except ArtworkFailure as error:
            if error.status==429:
                wait=error.retry_after if isinstance(error.retry_after,(int,float)) and error.retry_after>0 else 15
                with self.lock:
                    if len(self.host_cooldown)>=256:self.host_cooldown.clear()
                    until,strikes,last=self.host_cooldown.get(cooldown_key,(0,0,0))
                    strikes=strikes+1 if self.clock()-last<60 else 1
                    until=self.clock()+min(wait,300) if strikes>=3 else 0
                    self.host_cooldown[cooldown_key]=(until,strikes,self.clock())
            return error.status,None
        except (OSError,TimeoutError,http.client.HTTPException):
            # Temporary transport loss cannot authorize a different poster.
            return 503,None
        except Exception:
            # Invalid DNS/authority or malformed response. Never log secrets.
            return 502,None
        try:
            if not raw or len(raw[0])>MAX_INPUT or (raw[1] not in FORMATS and raw[1]!='application/octet-stream' and not str(raw[1]).startswith('image/')):
                return 502,None
            result=resize(*raw,size)
            return (200,result) if result else (502,None)
        except ImportError:raise
        except Exception:
            return 502,None


_PLACEHOLDER=re.compile(r'(?i)^(?:no[-_ ]?(?:cover|poster|image|photo|artwork)|(?:poster|cover|image)[-_ ]?(?:not[-_ ]?found|unavailable)|placeholder|default(?:[-_ ]?(?:cover|poster|image))?|blank|transparent|missing(?:[-_ ]?(?:cover|poster|image))?|sem[-_ ]?(?:capa|imagem)|no[-_ ]?picture)(?:[-_ ]?[0-9]+)?(?:\.[a-z0-9]+)?$')
_POSTER_FIELDS=('_relay_logo','tvg-logo','stream_icon','cover','poster','logo','cover_big','movie_image')
_BACKDROP_FIELDS=('_relay_backdrop','backdrop_path','backdrop','backdrops','fanart')


def playlist_candidates(item,info=None,*,backdrop=False):
    """Preserve the original provider aliases, including stored alternatives."""
    out=[]
    fields=_BACKDROP_FIELDS if backdrop else _POSTER_FIELDS
    if not backdrop and item.get('kind')=='series':
        fields=('_relay_logo','cover','poster','cover_big','tvg-logo','stream_icon','logo')
    props=item.get('_provider_metadata') or {}
    parent_series=item.get('kind')=='series'
    ordered=[]
    if parent_series:
        # Explicit show-level art must win over ambiguous aliases.
        dedicated='series_backdrop' if backdrop else 'series_poster'
        ordered.extend((row,(dedicated,)) for row in (item,props,info or {}))
    ordered.extend((row,(*fields,*(() if backdrop else ('_provider_posters',)))) for row in (item,props,info or {}))
    for row,aliases in ordered:
        if not isinstance(row,dict):continue
        for field in aliases:
            values=row.get(field)
            for value in values[:4] if isinstance(values,list) else [values]:
                if not isinstance(value,str) or not value.strip() or value in out:continue
                try:filename=unquote(urlsplit(value).path).rsplit('/',1)[-1]
                except ValueError:continue
                if _PLACEHOLDER.fullmatch(filename):continue
                out.append(value)
                if len(out)>=4:return out
    return out


def playlist_art_available(cache,candidates,scope,*,credentials=(),backdrop=False,series_poster=False,movie_poster=False):
    for raw in candidates[:4]:
        direct=direct_artwork(raw,credentials,backdrop=backdrop)
        target=provider_url(raw,credentials,tmdb=True) or (provider_url(direct,credentials,tmdb=True) if direct else None)
        if cache.source_status(target,scope,backdrop=backdrop,series_poster=series_poster,movie_poster=movie_poster)==200:return True
    return False


def select_playlist_art(cache,candidates,scope,*,credentials=(),backdrop=False,verify=False,series_poster=False,movie_poster=False):
    """Prefer list images; distinguish definitive absence from pending transport.

    A regular catalog page only creates an opaque grant. On an explicit artwork
    request, validate the authorized provider image once using the same bounded,
    single-flight JPEG cache. Never infer failure from request queue saturation,
    a 429, a timeout, or the operator's zero-proxy setting.
    """
    pending=''
    incomplete=False
    start=time.monotonic()
    choices=[]
    for raw in candidates[:4]:
        direct=direct_artwork(raw,credentials,backdrop=backdrop)
        target=provider_url(raw,credentials,tmdb=True)
        if not target and direct:target=provider_url(direct,credentials,tmdb=True)
        if not target and not direct:continue
        cached=cache.source_status(target,scope,backdrop=backdrop,series_poster=series_poster,movie_poster=movie_poster)
        if cached in (404,502):continue
        choices.append((raw,direct,target,cached))
    # A confirmed real alternate must beat a currently unverified/temporarily
    # unavailable list alias. All otherwise unknown candidates preserve order.
    choices.sort(key=lambda entry:entry[3]!=200)
    for raw,direct,target,cached in choices:
        # Preserve PR166 direct-only opt-in. For old devices, every WebP/AVIF
        # origin takes the JPEG-capable ticket when this is enabled.
        extension=urlsplit(raw).path.lower()
        modern=extension.endswith(('.webp','.avif'))
        # SVG is an explicitly approved direct namespace feature from #166,
        # not an allowed raster decoder input. Don't declare it broken merely
        # because the optional proxy intentionally does not process SVG.
        raster=not (direct and extension.endswith('.svg'))
        # On a persistent server, prefer the same-origin opaque capability
        # for real provider JPEG/PNG too. Explicit direct-only operation and
        # public TMDB remain direct; SVG cannot be safely decoded here.
        durable=bool(getattr(cache,'disk',None) and target and target.hostname!='image.tmdb.org' and thumbnail_enabled())
        ticket=cache.issue(target.geturl(),scope,credentials=credentials,backdrop=backdrop,tmdb=True,series_poster=series_poster,movie_poster=movie_poster) if target and raster and (verify or not direct or modern or durable) else ''
        ref=ticket or direct
        if not ref:
            incomplete=True
            continue
        if not verify:
            return ref,'playlist'
        if not ticket or time.monotonic()-start>=7:
            incomplete=True
            pending=pending or ref
            continue
        grant=cache.grant(ticket.removeprefix(PREFIX))
        status=cache.render_status(grant)[0] if grant else 503
        if status==200:
            return ((direct if direct and not modern and not durable else ticket) or ticket),'playlist'
        if status not in (404,502):
            incomplete=True
            pending=pending or ref
    return (pending,'pending') if incomplete else ('','none')

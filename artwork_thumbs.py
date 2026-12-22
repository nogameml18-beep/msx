"""Short-lived authorized thumbnail references; never accepts a client URL."""
from collections import OrderedDict
from dataclasses import dataclass,field
from io import BytesIO
import http.client
import ipaddress
import re
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

from home_snapshot import public_art
from tv_media_relay import public_addresses
from media_delivery import EGRESS, thumbnail_enabled

PREFIX='/api/device/artwork-thumb/'
TOKEN=re.compile(r'[A-Za-z0-9_-]{32}')
MAX_INPUT=3*1024*1024
MAX_PIXELS=6_000_000
MAX_RESULT=360*1024
TICKET_AGE=900
CACHE_AGE=86400
FAILURE_AGE={404:12,502:4}
FORMATS={'image/jpeg':'JPEG','image/png':'PNG','image/webp':'WEBP','image/avif':'AVIF'}


def static_url(value,credentials=(),*,tmdb=False):
    if not isinstance(value,str) or len(value)>1000:return None
    try:
        u=urlsplit(value)
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password:return None
        if not public_art(u._replace(scheme='https').geturl()):return None
        if u.hostname=='image.tmdb.org' and not (tmdb and u.scheme=='https' and
                re.fullmatch(r'/t/p/w(?:185|780)/[A-Za-z0-9_-]{1,100}\.(?:jpe?g|png|webp|avif)',u.path,re.I)):
            return None  # Ordinary callers still use client-side CDN resizing.
        # Prevent forwarding known provider credentials even without query strings.
        parts=u.path.split('/')
        for secret in credentials:
            if secret and (secret in parts or len(secret)>=6 and secret in u.path):return None
        return u
    except (TypeError,ValueError):return None


class ArtworkFailure(ValueError):
    def __init__(self, status, retry_after=None):
        super().__init__('Imagem de origem indisponível')
        self.status=status
        self.retry_after=retry_after


def provider_url(value,credentials=(),*,tmdb=False):
    """Validate an artwork URL carried by an authorized catalog, not by the client.

    This is separate from static_url/public_art, which authorizes the much
    narrower URLs that may be returned directly to browsers or saved on disk.
    Every network hop still requires fresh public DNS validation and IP pinning.
    """
    if (not isinstance(value,str) or not value or len(value)>2048 or
            re.search(r'[\x00-\x20\x7f-\x9f\\]',value)):
        return None
    try:
        u=urlsplit(value)
        if (u.scheme not in ('http','https') or not u.hostname or '@' in u.netloc
                or u.fragment or u.port==0 or not u.path.startswith('/')):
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


def download(u,credentials=()):
    deadline=time.monotonic()+7
    try:
        return _download_once(u,credentials,deadline)
    except ArtworkFailure as exc:
        delay=exc.retry_after
        if delay is None:raise
    except (TimeoutError,ConnectionResetError):
        delay=.25
    # A second attempt gets only the original request's remaining budget.
    # Don't rotate origin or retry rate-limited, unsafe, missing or invalid images.
    if time.monotonic()+delay+.5>=deadline:raise ArtworkFailure(502)
    time.sleep(delay)
    return _download_once(u,credentials,deadline)


def _download_once(u,credentials,deadline):
    visited=set()
    for _ in range(5):
        remaining=deadline-time.monotonic()
        if remaining<=0 or u.geturl() in visited:raise ArtworkFailure(502)
        visited.add(u.geturl())
        port=u.port or (443 if u.scheme=='https' else 80)
        pinned=public_addresses(u.hostname,port)
        if not routable(ipaddress.ip_address(pinned)):raise ArtworkFailure(502)
        cls=http.client.HTTPSConnection if u.scheme=='https' else http.client.HTTPConnection
        options={'context':ssl.create_default_context()} if u.scheme=='https' else {}
        limit=min(3,remaining)
        connection=cls(u.hostname,port,timeout=limit,**options)
        def connect(_address,timeout=None,source_address=None):
            return socket.create_connection((pinned,port),timeout=limit,source_address=source_address)
        connection._create_connection=connect
        try:
            request_path=u.path+('?' + u.query if u.query else '')
            connection.request('GET',request_path,headers={'Accept':'image/*',
                'Accept-Encoding':'identity','Connection':'close','User-Agent':'Mozilla/5.0 (compatible; WhoVision-Artwork/1.1)'})
            with connection.getresponse() as response:
                if response.status in _REDIRECTS:
                    location=response.getheader('Location')
                    if not isinstance(location,str) or not location or re.search(r'[\x00-\x20\x7f-\x9f\\]',location):return None
                    u=provider_url(urljoin(u.geturl(),location),credentials,tmdb=True)
                    if u is None:raise ArtworkFailure(502)
                    continue
                if response.status in (404,410):raise ArtworkFailure(404)
                if response.status in (502,503,504):
                    hint=response.getheader('Retry-After')
                    wait=.25 if hint is None else max(.25,int(hint)) if re.fullmatch(r'[0-9]{1,2}',hint) else None
                    raise ArtworkFailure(502,wait)
                if response.status!=200:raise ArtworkFailure(502)
                kind=response.headers.get_content_type()
                if kind not in FORMATS and kind!='application/octet-stream':raise ArtworkFailure(502)
                if response.getheader('Content-Encoding','identity').lower()!='identity':raise ArtworkFailure(502)
                length=response.getheader('Content-Length')
                if length is not None and (not re.fullmatch(r'[0-9]{1,9}',length) or int(length)>MAX_INPUT):
                    raise ArtworkFailure(502)
                data=bytearray()
                while len(data)<=MAX_INPUT and time.monotonic()<deadline:
                    chunk=response.read1(min(65536,MAX_INPUT+1-len(data)))
                    if not chunk:return bytes(data),kind
                    data.extend(chunk)
                raise ArtworkFailure(502)
        finally:connection.close()
    raise ArtworkFailure(502)


def resize(data,mime,size):
    from PIL import Image
    formats=(FORMATS[mime],) if mime in FORMATS else tuple(FORMATS.values())
    with Image.open(BytesIO(data),formats=formats) as image:
        if image.width<1 or image.height<1 or image.width*image.height>MAX_PIXELS or getattr(image,'is_animated',False):return None
        image.thumbnail(size,Image.Resampling.LANCZOS,reducing_gap=2)
        output=BytesIO()
        # JPEG travels more reliably across older TVs and strips source metadata.
        image.convert('RGB').save(output,'JPEG',quality=78,optimize=False)
        return output.getvalue() if 0<output.tell()<=MAX_RESULT else None


@dataclass
class ArtworkFlight:
    done: threading.Event=field(default_factory=threading.Event)
    result: tuple=(503,None)


class ArtworkThumbs:
    def __init__(self, *, capacity=1024, bytes_limit=8*1024*1024, fetch=None, clock=time.monotonic):
        self.lock=threading.Lock()
        self.slots=threading.BoundedSemaphore(3)
        self.admitted=threading.BoundedSemaphore(12)
        self.tickets=OrderedDict()
        self.by_content={}
        self.cache=OrderedDict()
        self.used=0
        self.pending={}
        self.capacity,self.bytes_limit,self.fetch,self.clock=capacity,bytes_limit,fetch,clock

    def issue(self,url,scope,*,credentials=(),backdrop=False,tmdb=False):
        if not thumbnail_enabled() or not EGRESS.allows(1):return ''
        target=provider_url(url,credentials,tmdb=tmdb)
        if target is None:return ''
        key=(target.geturl(),(960,540) if backdrop else (185,278),scope)
        with self.lock:
            now=self.clock()
            known=self.by_content.get(key)
            if known and self.tickets[known][0]>now:return PREFIX+known
            if known:self.tickets.pop(known,None)
            ticket=secrets.token_urlsafe(24)
            self.tickets[ticket]=(now+TICKET_AGE,key,tuple(credentials))
            self.by_content[key]=ticket
            while len(self.tickets)>self.capacity:
                outdated,(_,old,_)=self.tickets.popitem(last=False)
                if self.by_content.get(old)==outdated:self.by_content.pop(old)
            return PREFIX+ticket

    def grant(self,ticket):
        if not TOKEN.fullmatch(ticket):return None
        with self.lock:
            row=self.tickets.get(ticket)
            return (*row[1],row[2]) if row and row[0]>self.clock() else None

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
            acquired=self.slots.acquire(timeout=0.8)
            if acquired:
                try:response=self._convert(url,size,credentials)
                except ImportError:
                    # Missing codec dependency is not a property of the origin.
                    response=(502,None)
                    return response
                status,result=response
                ttl=CACHE_AGE if result and len(result)<=self.bytes_limit else FAILURE_AGE.get(status)
                if ttl:
                    with self.lock:
                        self.cache[key]=(self.clock()+ttl,status,result)
                        self.used+=len(result or b'')
                        while self.used>self.bytes_limit or len(self.cache)>96:
                            self.used-=len(self.cache.popitem(last=False)[1][2] or b'')
            return response
        finally:
            with self.lock:
                self.pending.pop(key,None)
                flight.result=response
                flight.done.set()
            if acquired:self.slots.release()
            self.admitted.release()

    def _convert(self,url,size,credentials):
        try:
            target=provider_url(url,credentials,tmdb=True)
            raw=(self.fetch(target) if self.fetch is not None else download(target,credentials)) if target else None
            if not raw or len(raw[0])>MAX_INPUT or (raw[1] not in FORMATS and raw[1]!='application/octet-stream'):
                return 502,None
            result=resize(*raw,size)
            return (200,result) if result else (502,None)
        except ArtworkFailure as error:
            return error.status,None
        except ImportError:raise
        except Exception:
            # URLs and network details never leave this boundary.
            return 502,None

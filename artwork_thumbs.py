"""Short-lived authorized thumbnail references; never accepts a client URL."""
from collections import OrderedDict
from io import BytesIO
import http.client
import ipaddress
import re
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from home_snapshot import public_art
from tv_media_relay import public_addresses

PREFIX='/api/device/artwork-thumb/'
TOKEN=re.compile(r'[A-Za-z0-9_-]{32}')
MAX_INPUT=3*1024*1024
MAX_PIXELS=6_000_000
MAX_RESULT=360*1024
TICKET_AGE=900
CACHE_AGE=86400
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


def download(u):
    port=443 if u.scheme=='https' else 80
    pinned=public_addresses(u.hostname,port)
    ip=ipaddress.ip_address(pinned)
    # Reject addresses intended to embed/translate IPv4 endpoints. Artwork
    # from these networks can still use the browser's existing fallback.
    if ip.version==6 and (ip.sixtofour or ip.teredo or
            ip in ipaddress.ip_network('64:ff9b::/96') or
            ip in ipaddress.ip_network('64:ff9b:1::/48')):
        return None
    cls=http.client.HTTPSConnection if u.scheme=='https' else http.client.HTTPConnection
    options={'context':ssl.create_default_context()} if u.scheme=='https' else {}
    connection=cls(u.hostname,port,timeout=3,**options)
    started=time.monotonic()
    def connect(_address,timeout=None,source_address=None):
        return socket.create_connection((pinned,port),timeout=3,source_address=source_address)
    connection._create_connection=connect
    try:
        connection.request('GET',u.path,headers={'Accept':'image/jpeg,image/png,image/webp,image/avif',
            'Accept-Encoding':'identity','Connection':'close','User-Agent':'WhoVision-Artwork/1.0'})
        with connection.getresponse() as response:
            kind=response.headers.get_content_type()
            if response.status!=200 or kind not in FORMATS:return None
            if response.getheader('Content-Encoding','identity').lower()!='identity':return None
            length=response.getheader('Content-Length')
            if length is not None and (not re.fullmatch(r'[0-9]{1,9}',length) or int(length)>MAX_INPUT):return None
            data=bytearray()
            while len(data)<=MAX_INPUT and time.monotonic()-started<7:
                chunk=response.read1(min(65536,MAX_INPUT+1-len(data)))
                if not chunk:return bytes(data),kind
                data.extend(chunk)
            return None
    finally:connection.close()


def resize(data,mime,size):
    from PIL import Image
    with Image.open(BytesIO(data),formats=(FORMATS[mime],)) as image:
        if image.width<1 or image.height<1 or image.width*image.height>MAX_PIXELS or getattr(image,'is_animated',False):return None
        image.thumbnail(size,Image.Resampling.LANCZOS,reducing_gap=2)
        output=BytesIO()
        # JPEG travels more reliably across older TVs and strips source metadata.
        image.convert('RGB').save(output,'JPEG',quality=78,optimize=False)
        return output.getvalue() if 0<output.tell()<=MAX_RESULT else None


class ArtworkThumbs:
    def __init__(self, *, capacity=1024, bytes_limit=8*1024*1024, fetch=download, clock=time.monotonic):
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
        target=static_url(url,credentials,tmdb=tmdb)
        if target is None:return ''
        key=(target.geturl(),(960,540) if backdrop else (185,278),scope)
        with self.lock:
            now=self.clock()
            known=self.by_content.get(key)
            if known and self.tickets[known][0]>now:return PREFIX+known
            if known:self.tickets.pop(known,None)
            ticket=secrets.token_urlsafe(24)
            self.tickets[ticket]=(now+TICKET_AGE,key)
            self.by_content[key]=ticket
            while len(self.tickets)>self.capacity:
                outdated,(_,old)=self.tickets.popitem(last=False)
                if self.by_content.get(old)==outdated:self.by_content.pop(old)
            return PREFIX+ticket

    def grant(self,ticket):
        if not TOKEN.fullmatch(ticket):return None
        with self.lock:
            row=self.tickets.get(ticket)
            return row[1] if row and row[0]>self.clock() else None

    def render(self,grant):
        url,size,_scope=grant
        key=url,size
        with self.lock:
            item=self.cache.get(key)
            if item:
                if item[0]>self.clock():
                    self.cache.move_to_end(key)
                    return item[1]
                self.used-=len(self.cache.pop(key)[1])
            if not self.admitted.acquire(blocking=False):return None
            ready=self.pending.get(key)
            leader=ready is None
            if leader:
                ready=self.pending[key]=threading.Event()
        if not leader:
            # The library and actor results can request the same poster at
            # once. Share the authorized render instead of treating a cold,
            # already-running download as a missing poster. Followers hold
            # bounded admission, never worker slots or the thumbnail lock.
            try:
                if not ready.wait(3.0):return None
                with self.lock:
                    item=self.cache.get(key)
                    if item and item[0]>self.clock():
                        self.cache.move_to_end(key)
                        return item[1]
                return None
            finally:self.admitted.release()
        acquired=False
        try:
            acquired=self.slots.acquire(timeout=0.8)
            if not acquired:return None
            target=static_url(url,tmdb=True)
            raw=self.fetch(target) if target else None
            if not raw or len(raw[0])>MAX_INPUT or raw[1] not in FORMATS:return None
            result=resize(*raw,size)
            if result and len(result)<=self.bytes_limit:
                with self.lock:
                    self.cache[key]=(self.clock()+CACHE_AGE,result)
                    self.used+=len(result)
                    while self.used>self.bytes_limit or len(self.cache)>96:
                        self.used-=len(self.cache.popitem(last=False)[1][1])
            return result
        except Exception:
            # URLs and network details never leave this boundary.
            return None
        finally:
            with self.lock:
                self.pending.pop(key,None)
                ready.set()
                if acquired:self.slots.release()
                self.admitted.release()

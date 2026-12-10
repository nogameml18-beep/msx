"""Opt-in HLS gateway for authorized device playback. No browser-supplied upstream URL."""
import contextlib
import hashlib
import http.client
import re
import secrets
import socket
import ssl
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit, parse_qs
from catalog_jobs import validate_url
from cinema_http_transport import public_addresses, range_bounds, response_range

PREFIX='/api/device/hls/'
MANIFEST_MAX=2*1024*1024
MEDIA_MAX=16*1024*1024
CHUNK=64*1024
SESSION_SECONDS=7200
SESSION_BYTES=1024*1024*1024
HOURLY_BYTES=2*1024*1024*1024
MAX_SESSIONS=32
MAX_REFS=4096
URI=re.compile(r'(?:^|,)URI="([^"\r\n]+)"')
URI_TAGS={'#EXT-X-KEY','#EXT-X-MAP','#EXT-X-MEDIA','#EXT-X-I-FRAME-STREAM-INF',
          '#EXT-X-SESSION-KEY','#EXT-X-SESSION-DATA'}
UNSUPPORTED={'#EXT-X-DEFINE','#EXT-X-CONTENT-STEERING','#EXT-X-PART','#EXT-X-PRELOAD-HINT',
             '#EXT-X-RENDITION-REPORT','#EXT-X-SKIP'}
TOKEN=re.compile(r'[A-Za-z0-9_-]{43}')
RESOURCE=re.compile(r'[a-f0-9]{32}\.(?:m3u8|bin|ts|mp4|mkv)')

def source_format(url):
    u,_=validate_url(url)
    path=u.path.lower()
    # get.php is a catalogue, not a video endpoint.
    if path.endswith('/get.php'):return None
    for ext,fmt in (('.m3u8','hls'),('.ts','ts'),('.mp4','mp4'),('.mkv','mkv')):
        if path.endswith(ext):return fmt
    values=parse_qs(u.query).get('output',[])
    if len(values)==1:
        return {'mpegts':'ts','ts':'ts','hls':'hls','m3u8':'hls'}.get(values[0].lower())
    return None

def eligible_url(url):
    return source_format(url)=='hls'

@dataclass(repr=False)
class Session:
    device:str
    tokenhash:str
    owner:str
    revision:str
    mode:str
    deadline:float
    refs:dict=field(default_factory=dict)
    reverse:dict=field(default_factory=dict)
    used:int=0
    key:str=''

class MediaLimit(RuntimeError):
    def __init__(self,code):
        self.code=code
        super().__init__('Limite do transporte atingido')

class HlsSessions:
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.sessions={}
        self.inflight=0
        self.hour=clock()
        self.used=0

    def _sweep(self):
        now=self.clock()
        for k,row in list(self.sessions.items()):
            if row.deadline<=now:
                del self.sessions[k]
        if now-self.hour>=3600:
            self.hour=now
            self.used=0

    @staticmethod
    def key(ticket):
        if not isinstance(ticket,str) or not TOKEN.fullmatch(ticket):
            raise PermissionError('Sessão inválida')
        return hashlib.sha256(ticket.encode()).hexdigest()

    def issue(self,device,tokenhash,owner,revision,mode,url,*,kind='hls'):
        u,_=validate_url(url)
        if mode not in ('xtream','m3u') or kind not in ('hls','live_ts','mp4','mkv') or source_format(url)!={'hls':'hls','live_ts':'ts','mp4':'mp4','mkv':'mkv'}[kind]:
            raise ValueError('Fonte HLS inválida')
        ticket=secrets.token_urlsafe(32)
        row=Session(device,tokenhash,owner,revision,mode,self.clock()+SESSION_SECONDS,key=self.key(ticket))
        with self.lock:
            self._sweep()
            for key,old in list(self.sessions.items()):
                if old.device==device:
                    del self.sessions[key]
            if len(self.sessions)>=MAX_SESSIONS:
                raise RuntimeError('Limite de sessões')
            self.sessions[self.key(ticket)]=row
            return self._resource(row,ticket,url,kind=='hls',suffix={'hls':'.m3u8','live_ts':'.ts','mp4':'.mp4','mkv':'.mkv'}[kind])

    def _resource(self,row,ticket,url,manifest,*,suffix=None):
        validate_url(url)
        key=(url,bool(manifest))
        ident=row.reverse.get(key)
        if ident is None:
            if len(row.refs)>=MAX_REFS:
                raise RuntimeError('Limite de recursos')
            ident=secrets.token_hex(16)+(suffix or ('.m3u8' if manifest else '.bin'))
            row.reverse[key]=ident
            row.refs[ident]=key
        return PREFIX+ticket+'/'+ident

    def reference(self,row,ticket,url,manifest):
        with self.lock:
            if self.sessions.get(self.key(ticket)) is not row or row.deadline<=self.clock():
                raise PermissionError('Sessão inválida')
            return self._resource(row,ticket,url,manifest)

    def charge(self,row,n):
        with self.lock:
            self._sweep()
            if self.sessions.get(row.key) is not row:raise PermissionError('Sessão inválida')
            if row.deadline<=self.clock():raise MediaLimit('SESSION_TIME_LIMIT')
            if row.used+n>SESSION_BYTES:raise MediaLimit('SESSION_BYTE_LIMIT')
            if self.used+n>HOURLY_BYTES:raise MediaLimit('HOURLY_BYTE_LIMIT')
            row.used+=n
            self.used+=n

    @contextlib.contextmanager
    def lease(self,ticket,ident,authorize):
        key=self.key(ticket)
        if not RESOURCE.fullmatch(ident):
            raise PermissionError('Recurso inválido')
        with self.lock:
            self._sweep()
            row=self.sessions.get(key)
            if not row or ident not in row.refs:
                raise PermissionError('Sessão inválida')
            if self.inflight>=4:
                raise RuntimeError('Transporte ocupado')
            self.inflight+=1
            url,manifest=row.refs[ident]
        try:
            if not authorize(row):
                raise PermissionError('Sessão inválida')
            yield row,url,manifest
        finally:
            with self.lock:
                self.inflight-=1

def rewrite_manifest(data,base,register):
    if len(data)>MANIFEST_MAX:
        raise ValueError('Manifesto excede limite')
    try:
        lines=data.decode('utf-8-sig').splitlines()
    except UnicodeError:
        raise ValueError('Manifesto inválido') from None
    if not lines or lines[0].strip()!='#EXTM3U':
        raise ValueError('Manifesto inválido')
    out=[]
    next_playlist=False
    def register_uri(value,playlist=False):
        if not value or '{$' in value or any(c.isspace() or ord(c)<32 for c in value):
            raise ValueError('Referência HLS inválida')
        target=urljoin(base,value)
        validate_url(target)
        return register(target,playlist or urlsplit(target).path.lower().endswith('.m3u8'))
    for raw in lines:
        line=raw.strip()
        if not line:
            out.append('')
            continue
        if not line.startswith('#'):
            out.append(register_uri(line,next_playlist))
            next_playlist=False
            continue
        tag,sep,attrs=line.partition(':')
        if tag in UNSUPPORTED:
            raise ValueError('Variante HLS não suportada no piloto')
        if tag=='#EXT-X-STREAM-INF':
            next_playlist=True
        if sep and re.search(r'(?:^|,)[A-Z0-9-]*URI\s*=',attrs):
            if tag not in URI_TAGS or not URI.search(attrs):
                raise ValueError('Atributo HLS não suportado')
            if tag in ('#EXT-X-KEY','#EXT-X-SESSION-KEY'):
                if re.search(r'(?:^|,)KEYFORMAT="(?!identity")',attrs):
                    raise ValueError('DRM não suportado neste transporte')
            attrs=URI.sub(lambda m:m.group(0).replace('"'+m.group(1)+'"','"'+register_uri(m.group(1),tag in ('#EXT-X-MEDIA','#EXT-X-I-FRAME-STREAM-INF'))+'"'),attrs)
            line=tag+':'+attrs
        out.append(line)
    result=('\n'.join(out)+'\n').encode('utf-8')
    if len(result)>MANIFEST_MAX:
        raise ValueError('Manifesto excede limite')
    return result

class OriginFailure(ValueError):
    def __init__(self,code,status=None):
        self.code=code
        self.status=status
        super().__init__(code)

@contextlib.contextmanager
def upstream(url,range_header=None,*,progressive=False):
    """Follow only explicit bounded redirects, revalidating and pinning public DNS at every hop.
    Never forward cookies, authorization, referrer or the original URL to a different host.
    TLS downgrade is forbidden.
    """
    conn=None
    current=url
    try:
        for hop in range(4):
            try:u,port=validate_url(current)
            except ValueError:raise OriginFailure('INVALID_TARGET') from None
            try:ip=public_addresses(u.hostname,port)
            except ValueError:raise OriginFailure('DNS_OR_NONPUBLIC') from None
            conn=(http.client.HTTPSConnection(u.hostname,port,timeout=12,context=ssl.create_default_context())
                  if u.scheme=='https' else http.client.HTTPConnection(u.hostname,port,timeout=12))
            conn._create_connection=lambda address,timeout=None,source_address=None:socket.create_connection((ip,port),timeout,source_address)
            headers={'Accept':'*/*','Accept-Encoding':'identity','User-Agent':'WhoVision-Media/1.0','Connection':'close'}
            if range_header:
                headers['Range']=range_header
            conn.request('GET',(u.path or '/')+('?' + u.query if u.query else ''),headers=headers)
            response=conn.getresponse()
            if response.status in (301,302,303,307,308):
                locations=[v for k,v in response.getheaders() if k.lower()=='location']
                if hop==3 or len(locations)!=1 or not locations[0] or len(locations[0])>4000 or any(c.isspace() or ord(c)<32 for c in locations[0]):
                    raise OriginFailure('REDIRECT_INVALID',response.status)
                target=urljoin(current,locations[0])
                try:nxt,_=validate_url(target)
                except ValueError:raise OriginFailure('REDIRECT_TARGET_INVALID',response.status) from None
                if u.scheme=='https' and nxt.scheme!='https':
                    raise OriginFailure('TLS_DOWNGRADE',response.status)
                conn.close();conn=None;current=target
                continue
            raw=response.getheaders()
            for name in ('content-length','content-range','content-encoding','transfer-encoding'):
                if sum(k.lower()==name for k,v in raw)>1:
                    raise ValueError('Cabeçalhos ambíguos')
            if response.getheader('Content-Encoding','identity').lower() not in ('','identity'):
                raise ValueError('Codificação inválida')
            if response.status not in (200,206):
                raise OriginFailure('UPSTREAM_STATUS',response.status)
            if range_header and progressive:
                try:progressive_range(response,range_header)
                except ValueError:raise OriginFailure('PROGRESSIVE_RANGE',response.status) from None
            elif range_header:
                try:
                    start,end=range_bounds(range_header)
                    response_range(response.status,{k:response.getheader(k,'') for k in ('Content-Range','Content-Length','Content-Encoding','Transfer-Encoding')},start,end)
                except ValueError:raise OriginFailure('MEDIA_RANGE',response.status) from None
            elif response.status!=200:
                raise OriginFailure('UNEXPECTED_PARTIAL',response.status)
            yield response,current
            return
    except ssl.SSLError:
        raise OriginFailure('TLS_FAILURE') from None
    except TimeoutError:
        raise OriginFailure('ORIGIN_TIMEOUT') from None
    except (OSError,http.client.HTTPException):
        raise OriginFailure('ORIGIN_IO') from None
    finally:
        if conn:conn.close()

def stream_failure_reason(error):
    # Fixed vocabulary only: never copy raw exception text or media URLs.
    if isinstance(error,MediaLimit) and error.code in ('SESSION_TIME_LIMIT','SESSION_BYTE_LIMIT','HOURLY_BYTE_LIMIT','STREAM_TIME_LIMIT'):
        return error.code
    if isinstance(error,PermissionError):return 'AUTHORIZATION_ENDED'
    if isinstance(error,OriginFailure) and error.code in ('INCOMPLETE_MEDIA','INVALID_MEDIA_RESPONSE','ORIGIN_TIMEOUT','TLS_FAILURE','ORIGIN_IO'):
        return error.code
    if isinstance(error,(BrokenPipeError,ConnectionResetError)):return None
    if isinstance(error,OSError):return 'STREAM_IO'
    if isinstance(error,RuntimeError):return 'STREAM_LIMIT'
    return 'INVALID_MEDIA_RESPONSE'

def bounded_read(response,limit,charge):
    length=response.getheader('Content-Length')
    if length is not None:
        if not length.isdecimal() or len(length)>12 or int(length)>limit:
            raise ValueError('Recurso excede limite')
        expected=int(length)
    else:
        expected=None
    remaining=limit
    while True:
        chunk=response.read(min(CHUNK,remaining+1))
        if not chunk:break
        if len(chunk)>remaining:
            raise ValueError('Recurso excede limite')
        charge(len(chunk))
        remaining-=len(chunk)
        yield chunk
    if expected is not None and limit-remaining!=expected:
        raise ValueError('Recurso incompleto')

# MP4 browsers often request an open-ended interval. Validate the actual 206
# rather than manufacturing a partial response or downloading the whole file.
_BROWSER_RANGE=re.compile(r'bytes=(0|[1-9][0-9]{0,15})-([0-9]{0,16})')
_BROWSER_CONTENT_RANGE=re.compile(r'bytes ([0-9]{1,16})-([0-9]{1,16})/([0-9]{1,16})')

def browser_range(value):
    m=_BROWSER_RANGE.fullmatch(value) if isinstance(value,str) else None
    if not m:raise ValueError('Intervalo inválido')
    start=int(m[1]);end=int(m[2]) if m[2] else None
    if end is not None and end<start:raise ValueError('Intervalo inválido')
    return start,end

def progressive_range(response,header):
    start,end=browser_range(header)
    m=_BROWSER_CONTENT_RANGE.fullmatch(response.getheader('Content-Range',''))
    length=response.getheader('Content-Length','')
    if response.status!=206 or not m or not re.fullmatch(r'[0-9]{1,16}',length) or response.getheader('Transfer-Encoding',''):
        raise ValueError('Origem MP4 sem suporte a intervalos')
    a,b,total=map(int,m.groups())
    if not 0<=a<=b<total or a!=start or b!=(total-1 if end is None else min(end,total-1)) or int(length)!=b-a+1:
        raise ValueError('Intervalo MP4 inconsistente')
    return a,b,total

def stream_media(response,charge,authorize,*,live=False):
    """Bounded memory, time, and bytes, with periodic license checks."""
    length=response.getheader('Content-Length')
    if length is not None and not re.fullmatch(r'[0-9]{1,16}',length):
        raise ValueError('Tamanho inválido')
    remaining=int(length) if length is not None else None
    next_check=time.monotonic()+5
    deadline=time.monotonic()+(1800 if live else SESSION_SECONDS)
    read=getattr(response,'read1',response.read)
    while remaining is None or remaining>0:
        now=time.monotonic()
        if now>=deadline:raise MediaLimit('STREAM_TIME_LIMIT')
        if now>=next_check:
            if not authorize():raise PermissionError('Sessão inválida')
            next_check=now+5
        chunk=read(CHUNK if remaining is None else min(CHUNK,remaining))
        if not chunk:
            if remaining:raise OriginFailure('INCOMPLETE_MEDIA')
            return
        if remaining is not None:
            if len(chunk)>remaining:raise OriginFailure('INVALID_MEDIA_RESPONSE')
            remaining-=len(chunk)
        charge(len(chunk))
        yield chunk

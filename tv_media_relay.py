"""Bounded HTTPS gateway for device-authorized TV playback."""
import base64
import contextlib
import hashlib
import hmac
import http.client
import ipaddress
import os
import re
import select
import secrets
import socket
import ssl
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit, parse_qs
from catalog_jobs import validate_url
import provider_http_profiles as http_profiles


PREFIX='/api/device/tv-media/'
NATIVE_PREFIX=PREFIX+'native/'
NATIVE_TYPES={'mp4':'video/mp4','mkv':'video/x-matroska','m4v':'video/mp4','webm':'video/webm',
              'avi':'video/x-msvideo','mov':'video/quicktime','mpg':'video/mpeg','mpeg':'video/mpeg',
              'ts':'video/mp2t','m3u8':'application/vnd.apple.mpegurl'}
_NATIVE_4K=re.compile(r'(?<![a-z0-9])(?:4k|uhd|2160p?)(?![a-z0-9])',re.I)
_NATIVE_CODEC=re.compile(r'(?<![a-z0-9])(?:hevc|h[ ._-]?265|hdr(?:10\+?)?|dolby[ ._-]?vision|dv|dts(?:[ ._-]?hd)?|e[ ._-]?ac[ ._-]?3|ac[ ._-]?3)(?![a-z0-9])',re.I)

def native_vod_metadata(url, *labels, width=0, height=0, extension=''):
    # Information only, from an authorized catalog item. It never grants
    # rights to an arbitrary client-provided URL or changes the source codec.
    ext=urlsplit(url).path.rsplit('.',1)[-1].lower() if url else extension.lower()
    if ext not in NATIVE_TYPES:ext=''
    label=' '.join(str(v)[:400] for v in labels if v)
    def dimension(v):
        v=str(v or '')
        return int(v) if re.fullmatch(r'[0-9]{1,5}',v) else 0
    ultra=(dimension(width)>=3840 or dimension(height)>=2160 or bool(_NATIVE_4K.search(label)))
    return {'container_extension':ext,'is_4k':ultra,
            'prefer_native_player':bool(ultra or ext not in ('','mp4','m4v','webm','m3u8') or _NATIVE_CODEC.search(label))}

MANIFEST_MAX=2*1024*1024
MEDIA_MAX=16*1024*1024
CHUNK=64*1024
INITIAL_CHUNK=8*1024
CONNECT_TIMEOUT=5
ORIGIN_TIMEOUT=12
LIVE_START_TIMEOUT=8
def low_latency_socket(sock):
    # Provedor entrega TS em rajadas (0<->16,9 Mbps no diagnostico):
    # buffers de socket maiores capturam a rajada sem descartar janela
    # TCP, e NODELAY evita segurar chunk pequeno no relay.
    try:sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
    except (AttributeError,OSError):pass
    for option in (socket.SO_RCVBUF,socket.SO_SNDBUF):
        try:sock.setsockopt(socket.SOL_SOCKET,option,512*1024)
        except (AttributeError,OSError):pass
SESSION_SECONDS=4*3600
START_SECONDS=90
SESSION_BYTES=24*1024*1024*1024
NATIVE_SESSION_BYTES=128*1024*1024*1024
HOURLY_BYTES=128*1024*1024*1024
def _env_cap(name,default,low,high):
    try:return max(low,min(high,int(os.environ.get(name,''))))
    except ValueError:return default

# Relay capacity is fair, not a single global cliff: a global ceiling sized
# for >1k concurrent viewers, per-device/owner/host inflight caps so one
# client cannot starve the rest, and a bounded FIFO queue (backpressure)
# instead of instant rejection. All caps are operator-tunable by env.
MAX_SESSIONS=_env_cap('WV_RELAY_MAX_SESSIONS',384,16,8192)
MAX_INFLIGHT=_env_cap('WV_RELAY_MAX_INFLIGHT',192,8,4096)
PER_DEVICE_INFLIGHT=_env_cap('WV_RELAY_PER_DEVICE_INFLIGHT',8,1,64)
PER_OWNER_INFLIGHT=_env_cap('WV_RELAY_PER_OWNER_INFLIGHT',24,1,512)
PER_HOST_INFLIGHT=_env_cap('WV_RELAY_PER_HOST_INFLIGHT',96,1,2048)
MAX_OWNER_SESSIONS=_env_cap('WV_RELAY_MAX_OWNER_SESSIONS',32,2,1024)
RELAY_QUEUE_WAIT=2.5
RELAY_QUEUE_MAX=512
MAX_REFS=4096
ATTRIBUTE = re.compile(r'([A-Z0-9-]+)=("[^"\r\n]*"|[^,"\r\n]+)(,|$)')
PLAYLIST_URI_TAGS={'#EXT-X-MEDIA','#EXT-X-I-FRAME-STREAM-INF','#EXT-X-IMAGE-STREAM-INF',
                   '#EXT-X-RENDITION-REPORT'}
HLS_TYPES={'application/vnd.apple.mpegurl','application/x-mpegurl','audio/mpegurl','audio/x-mpegurl'}
TS_TYPES={'video/mp2t','video/mpegts','application/mp2t'}
MEDIA_HEADERS=3*204+3
# LL-HLS tags carry URIs that must be rewritten like any other reference:
# partial segments, preload hints and rendition reports. EXT-X-SKIP is a
# delta-update marker with no URI and passes through. Variable definition
# and content steering stay rejected (they can smuggle unvalidated URIs).
URI_TAGS={'#EXT-X-KEY','#EXT-X-MAP','#EXT-X-MEDIA','#EXT-X-I-FRAME-STREAM-INF',
          '#EXT-X-SESSION-KEY','#EXT-X-SESSION-DATA',
          '#EXT-X-PART','#EXT-X-PRELOAD-HINT'} | PLAYLIST_URI_TAGS
UNSUPPORTED={'#EXT-X-DEFINE','#EXT-X-CONTENT-STEERING'}
TOKEN=re.compile(r'[A-Za-z0-9_-]{43}')
RESOURCE=re.compile(r'[a-f0-9]{32}\.(?:bin|'+('|'.join(NATIVE_TYPES))+r')')

MAX_RANGE=8*1024*1024
_RANGE=re.compile(r'bytes=(0|[1-9][0-9]{0,15})-(0|[1-9][0-9]{0,15})')
_CONTENT_RANGE=re.compile(r'bytes (0|[1-9][0-9]{0,15})-(0|[1-9][0-9]{0,15})/(0|[1-9][0-9]{0,15})')

def range_bounds(value):
    """Only a single explicit bounded byte range, never suffix or multi-range."""
    match=_RANGE.fullmatch(value) if isinstance(value,str) else None
    if not match:raise ValueError('Intervalo de mídia inválido')
    start,end=map(int,match.groups())
    if end<start or end-start+1>MAX_RANGE:raise ValueError('Intervalo de mídia excede o limite')
    return start,end

def public_addresses_list(host,port,resolve=None):
    """Todos os IPs públicos validados (fallback IPv4/IPv6 pinado)."""
    resolve=resolve or socket.getaddrinfo
    try:
        addresses=resolve(host,port,type=socket.SOCK_STREAM)
        ips=[ipaddress.ip_address(row[4][0]) for row in addresses]
    except (OSError,ValueError,TypeError,IndexError):
        raise ValueError('Origem de mídia indisponível') from None
    if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_unspecified for ip in ips):
        raise ValueError('Origem de mídia não pública')
    # Reject translation/tunnelling forms explicitly: NAT64 (64:ff9b::/96 and
    # local-use 64:ff9b:1::/48), 6to4, Teredo and IPv4-mapped addresses can
    # embed a private IPv4 target while looking global to is_global.
    if any(ip.version==6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or
            ip in ipaddress.ip_network('64:ff9b::/96') or
            ip in ipaddress.ip_network('64:ff9b:1::/48')) for ip in ips):
        raise ValueError('Origem de mídia não pública')
    seen=[]
    for ip in ips:
        if str(ip) not in seen:seen.append(str(ip))
    return seen


def public_addresses(host,port,resolve=None):
    return public_addresses_list(host,port,resolve)[0]


_ORIGINAL_PUBLIC_ADDRESSES=public_addresses


def _resolve_ips(host,port):
    # Seam histórico de testes injeta public_addresses; em produção a
    # lista completa dá fallback IPv4/IPv6 pinado.
    if public_addresses is not _ORIGINAL_PUBLIC_ADDRESSES:
        return [public_addresses(host,port)]
    return public_addresses_list(host,port)

def response_range(status,headers,start,end):
    """Prove the exact response range; reject full-body or compressed replies."""
    if status!=206:raise ValueError('Origem não suporta avanço por bytes')
    encoding=headers.get('Content-Encoding','identity')
    if encoding.lower() not in ('','identity'):raise ValueError('Codificação de mídia não suportada')
    match=_CONTENT_RANGE.fullmatch(headers.get('Content-Range',''))
    length=headers.get('Content-Length','')
    if not match or not re.fullmatch(r'[0-9]{1,16}',length):
        raise ValueError('Resposta de mídia inválida')
    actual_start,actual_end,total=map(int,match.groups())
    if total<=start or actual_start!=start or actual_end!=min(end,total-1) or int(length)!=actual_end-actual_start+1:
        raise ValueError('Intervalo de mídia inconsistente')
    if headers.get('Transfer-Encoding',''):raise ValueError('Transferência de mídia ambígua')
    return actual_start,actual_end,total


def source_format(url):
    u,_=validate_url(url)
    path=u.path.lower()
    # get.php is a catalogue, not a video endpoint.
    if path.endswith('/get.php'):return None
    for ext,fmt in (('.m3u8','hls'),('.ts','ts'),('.mpegts','ts'),('.mp4','mp4'),('.mkv','mkv')):
        if path.endswith(ext):return fmt
    values=parse_qs(u.query).get('output',[])
    if len(values)==1:
        return {'mpegts':'ts','ts':'ts','hls':'hls','m3u8':'hls'}.get(values[0].lower())
    return None

def sniff_format(response):
    """Inspect authorized content only when the URL contains no format hint."""
    kind=response.getheader('Content-Type','').split(';',1)[0].strip().lower()
    if kind in HLS_TYPES:return 'hls'
    if kind in TS_TYPES:return 'ts'
    if kind and kind not in ('text/plain','application/octet-stream','binary/octet-stream'):
        return None
    data=bytearray()
    read=getattr(response,'read1',response.read)
    while len(data)<MEDIA_HEADERS:
        chunk=read(MEDIA_HEADERS-len(data))
        if not chunk:break
        data.extend(chunk)
        if data.startswith((b'#EXTM3U\n',b'#EXTM3U\r\n',b'\xef\xbb\xbf#EXTM3U\n',b'\xef\xbb\xbf#EXTM3U\r\n')):
            return 'hls'
        # Three successive sync bytes distinguish TS from a random binary payload.
        for offset,stride in ((0,188),(4,192),(0,204)):
            last=offset+2*stride
            if len(data)>last and all(data[offset+i*stride]==0x47 for i in range(3)):
                return 'ts'
        if len(data)>=16 and data[0]!=0x47 and data[4]!=0x47:return None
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
    sockets:set=field(default_factory=set)
    root:str=''
    native:bool=False
    force_logout_at:int|None=None
    vod_item:dict|None=field(default=None,repr=False)
    vod_playback_attempted:bool=False
    vod_uhd_probed:bool=False
    start_by:float|None=None
    parental_generation:int=0
    parental_adult:bool=False
    parental_expires:int=0

class MediaLimit(RuntimeError):
    def __init__(self,code):
        self.code=code
        super().__init__('Limite do transporte atingido')

class HlsSessions:
    def __init__(self,clock=time.monotonic,*,max_sessions=None,max_inflight=None,
                 per_device_inflight=None,per_owner_inflight=None,
                 per_host_inflight=None,max_owner_sessions=None,queue_wait=None):
        self.clock=clock
        # These capabilities live only as long as their in-memory sessions.
        self._ticket_key=secrets.token_bytes(32)
        self.lock=threading.Lock()
        self.condition=threading.Condition(self.lock)
        self.sessions={}
        self.inflight=0
        self.inflight_device=Counter()
        self.inflight_owner=Counter()
        self.inflight_host=Counter()
        self.waiters=deque()
        self.max_sessions=MAX_SESSIONS if max_sessions is None else max_sessions
        self.max_inflight=MAX_INFLIGHT if max_inflight is None else max_inflight
        self.per_device_inflight=(PER_DEVICE_INFLIGHT if per_device_inflight is None
                                  else per_device_inflight)
        self.per_owner_inflight=(PER_OWNER_INFLIGHT if per_owner_inflight is None
                                 else per_owner_inflight)
        self.per_host_inflight=(PER_HOST_INFLIGHT if per_host_inflight is None
                                else per_host_inflight)
        self.max_owner_sessions=(MAX_OWNER_SESSIONS if max_owner_sessions is None
                                 else max_owner_sessions)
        self.queue_wait=RELAY_QUEUE_WAIT if queue_wait is None else queue_wait
        self.hour=clock()
        self.used=0

    def _sweep(self):
        now=self.clock()
        for k,row in list(self.sessions.items()):
            if row.deadline<=now or row.start_by is not None and row.start_by<=now:
                self._drop(k)
        if now-self.hour>=3600:
            self.hour=now
            self.used=0

    def _drop(self,key):
        row=self.sessions.pop(key,None)
        if row:
            for sock in row.sockets:
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass

    def release(self,ticket,tokenhash):
        key=self.key(ticket)
        with self.lock:
            row=self.sessions.get(key)
            if row and not row.native and secrets.compare_digest(row.tokenhash,tokenhash):
                self._drop(key)

    def release_device(self, device):
        with self.lock:
            for key, row in list(self.sessions.items()):
                if row.device==device:
                    self._drop(key)

    def track_socket(self,row,sock):
        with self.lock:
            if self.sessions.get(row.key) is not row:
                sock.close()
                raise PermissionError('Sessão inválida')
            row.sockets.add(sock)

    def untrack_socket(self,row,sock):
        with self.lock:
            row.sockets.discard(sock)

    def _ticket_tag(self,nonce):
        return hmac.digest(self._ticket_key,b'whovision/tv-media/v1\0'+nonce,'sha256')[:16]

    def _new_ticket(self):
        nonce=secrets.token_bytes(16)
        return base64.urlsafe_b64encode(nonce+self._ticket_tag(nonce)).rstrip(b'=').decode('ascii')

    def key(self,ticket):
        if not isinstance(ticket,str) or not TOKEN.fullmatch(ticket):
            raise PermissionError('Sessão inválida')
        encoded=ticket.encode('ascii')
        raw=base64.urlsafe_b64decode(encoded+b'=')
        if (base64.urlsafe_b64encode(raw).rstrip(b'=')!=encoded
                or not hmac.compare_digest(raw[16:],self._ticket_tag(raw[:16]))):
            raise PermissionError('Sessão inválida')
        return hashlib.sha256(raw).hexdigest()

    def issue(self,device,tokenhash,owner,revision,mode,url,*,kind='hls',native_ext=None,force_logout_at=None,vod_item=None,detected=False,parental_generation=0,parental_adult=False,parental_expires=0):
        u,_=validate_url(url)
        if mode not in ('xtream','m3u','legacy'):
            raise ValueError('Fonte de mídia inválida')
        if native_ext is not None:
            if native_ext not in NATIVE_TYPES or native_vod_metadata(url)['container_extension']!=native_ext:
                raise ValueError('Formato VOD inválido')
            manifest=native_ext=='m3u8'
            suffix='.'+native_ext
        else:
            formats={'hls':('hls','.m3u8'),'live_ts':('ts','.ts'),'mp4':('mp4','.mp4'),'mkv':('mkv','.mkv')}
            if kind not in formats or (source_format(url)!=formats[kind][0] and not (
                    detected and kind in ('hls','live_ts') and source_format(url) is None)):
                raise ValueError('Fonte HLS inválida')
            manifest=kind=='hls';suffix=formats[kind][1]
        ticket=self._new_ticket()
        native=native_ext is not None
        now=self.clock()
        row=Session(device,tokenhash,owner,revision,mode,now+SESSION_SECONDS,key=self.key(ticket),
                    native=native,force_logout_at=force_logout_at,vod_item=vod_item,
                    parental_generation=parental_generation,parental_adult=parental_adult,parental_expires=parental_expires,
                    start_by=now+START_SECONDS if not native and kind in ('hls','live_ts') else None)
        with self.lock:
            self._sweep()
            # A stale preview preparation can finish after fullscreen starts.
            # Keep separate grants so their order cannot invalidate fullscreen.
            mine=[key for key,old in self.sessions.items() if old.device==device and old.native==native]
            if len(mine)>=(2 if native else 6):self._drop(mine[0])
            # Per-owner ceiling: evict that owner's oldest never-started
            # grant before rejecting, so one account cannot fill the relay.
            owned=[key for key,old in self.sessions.items() if old.owner==owner]
            if len(owned)>=self.max_owner_sessions:
                stale=next((k for k in owned if self.sessions[k].start_by is not None),None)
                if stale is None:raise RuntimeError('Limite de sessões')
                self._drop(stale)
            if len(self.sessions)>=self.max_sessions:
                stale=next((k for k,old in self.sessions.items()
                            if old.start_by is not None),None)
                if stale is None:raise RuntimeError('Limite de sessões')
                self._drop(stale)
            path=self._resource(row,ticket,url,manifest,suffix=suffix)
            row.root=path.rsplit('/',1)[-1]
            self.sessions[row.key]=row
            return path

    def renew_live(self,ticket,ident,tokenhash,authorize):
        """Rotate the exact authorized TS or HLS reference, without resolving its catalog again."""
        key=self.key(ticket)
        if not isinstance(ident,str) or not RESOURCE.fullmatch(ident):
            raise PermissionError('Sessão inválida')
        with self.lock:
            self._sweep()
            row=self.sessions.get(key)
            if not row or row.native or not secrets.compare_digest(row.tokenhash,tokenhash) or ident not in row.refs:
                raise PermissionError('Sessão inválida')
            root=row.root
            if not (root.endswith('.m3u8') and row.refs[ident][1] or root.endswith('.ts') and root==ident):
                raise PermissionError('Sessão inválida')
        # Authorization may touch the DB. Never hold the relay mutex across it.
        if not authorize(row):raise PermissionError('Sessão inválida')
        new_ticket=self._new_ticket()
        with self.lock:
            self._sweep()
            if self.sessions.get(key) is not row:raise PermissionError('Sessão inválida')
            # Preserve the accounting and lifetime; reload must not bypass limits.
            fresh=Session(row.device,row.tokenhash,row.owner,row.revision,row.mode,row.deadline,
                          used=row.used,key=self.key(new_ticket),root=root,start_by=row.start_by,
                          force_logout_at=row.force_logout_at,parental_generation=row.parental_generation,parental_adult=row.parental_adult,parental_expires=row.parental_expires)
            for ref in (root,ident):
                fresh.refs[ref]=row.refs[ref]
                fresh.reverse[row.refs[ref]]=ref
            # Shutdown all previous upstream sockets before publishing the new grant.
            self._drop(key)
            self.sessions[fresh.key]=fresh
            prefix=PREFIX+new_ticket+'/'
            return {'url':prefix+ident,'master':prefix+root}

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
        return (NATIVE_PREFIX if row.native else PREFIX)+ticket+'/'+ident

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
            if row.used+n>(NATIVE_SESSION_BYTES if row.native else SESSION_BYTES):raise MediaLimit('SESSION_BYTE_LIMIT')
            if self.used+n>HOURLY_BYTES:raise MediaLimit('HOURLY_BYTE_LIMIT')
            row.used+=n
            self.used+=n

    @staticmethod
    def _host_key(url):
        try:
            u=urlsplit(url)
            return (u.hostname or '').rstrip('.').lower(),u.port or (443 if u.scheme=='https' else 80)
        except ValueError:
            return '',0

    def _slot_available(self,row,host):
        return (self.inflight<self.max_inflight
                and self.inflight_device[row.device]<self.per_device_inflight
                and self.inflight_owner[row.owner]<self.per_owner_inflight
                and self.inflight_host[host]<self.per_host_inflight)

    def _acquire_slot(self,row,host):
        """Bounded fair queue: wait briefly for a slot instead of failing.

        A waiter proceeds when its caps allow and no earlier waiter could
        also proceed, so a client blocked by its own per-device/owner/host
        cap never blocks unrelated clients behind it.
        """
        ticket=object()
        deadline=time.monotonic()+self.queue_wait
        with self.condition:
            if len(self.waiters)>=RELAY_QUEUE_MAX:
                raise RuntimeError('Transporte ocupado')
            self.waiters.append((ticket,row,host))
            try:
                while True:
                    earlier=[]
                    for other,other_row,other_host in self.waiters:
                        if other is ticket:break
                        earlier.append((other_row,other_host))
                    eligible=self._slot_available(row,host) and all(
                        not self._slot_available(other_row,other_host)
                        for other_row,other_host in earlier)
                    if eligible:
                        for entry in list(self.waiters):
                            if entry[0] is ticket:self.waiters.remove(entry);break
                        self.inflight+=1
                        self.inflight_device[row.device]+=1
                        self.inflight_owner[row.owner]+=1
                        self.inflight_host[host]+=1
                        return
                    remaining=deadline-time.monotonic()
                    if remaining<=0:
                        raise RuntimeError('Transporte ocupado')
                    self.condition.wait(min(remaining,.25))
            finally:
                for entry in list(self.waiters):
                    if entry[0] is ticket:
                        self.waiters.remove(entry)
                        self.condition.notify_all()
                        break

    def _release_slot(self,row,host):
        with self.condition:
            self.inflight-=1
            for counter,key in ((self.inflight_device,row.device),
                                (self.inflight_owner,row.owner),
                                (self.inflight_host,host)):
                counter[key]-=1
                if counter[key]<=0:del counter[key]
            self.condition.notify_all()

    @contextlib.contextmanager
    def lease(self,ticket,ident,authorize,*,native=False):
        key=self.key(ticket)
        if not RESOURCE.fullmatch(ident):
            raise PermissionError('Recurso inválido')
        with self.lock:
            self._sweep()
            row=self.sessions.get(key)
            if not row or row.native!=native or ident not in row.refs:
                raise PermissionError('Sessão inválida')
            url,manifest=row.refs[ident]
        host=self._host_key(url)
        self._acquire_slot(row,host)
        try:
            if not authorize(row):
                raise PermissionError('Sessão inválida')
            with self.lock:
                now=self.clock()
                if (self.sessions.get(key) is not row or row.deadline<=now
                        or row.start_by is not None and row.start_by<=now):
                    raise PermissionError('Sessão inválida')
                # Only successful first use turns the starter into the
                # existing, longer ongoing viewing lease.
                row.start_by=None
            yield row,url,manifest
        finally:
            self._release_slot(row,host)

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
        return register(target,playlist or source_format(target)=='hls')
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
        if tag=='#EXTINF' and sep:
            # The segment title is optional and can contain private text.
            line=tag+':'+attrs.split(',',1)[0]+','
        elif tag in URI_TAGS and sep:
            fields=[]
            cursor=0
            seen=set()
            for match in ATTRIBUTE.finditer(attrs):
                name,value,separator=match.groups()
                if match.start()!=cursor or name in seen or separator and match.end()==len(attrs):
                    raise ValueError('Atributos HLS inválidos')
                cursor=match.end()
                seen.add(name)
                if name=='KEYFORMAT' and value!='"identity"' and tag in ('#EXT-X-KEY','#EXT-X-SESSION-KEY'):
                    raise ValueError('DRM não suportado neste transporte')
                if name.endswith('URI'):
                    if name!='URI' or not value.startswith('"'):
                        raise ValueError('Atributo HLS não suportado')
                    value='"'+register_uri(value[1:-1],tag in PLAYLIST_URI_TAGS)+'"'
                elif '://' in value or '{$' in value:
                    raise ValueError('Atributo HLS não suportado')
                fields.append(name+'='+value)
            if cursor!=len(attrs):
                raise ValueError('Atributos HLS inválidos')
            line=tag+':'+','.join(fields)
        elif not line.startswith(('#EXTM3U','#EXT')):
            # Ordinary origin comments need not travel to the client.
            continue
        elif sep and (re.search(r'(?:^|,)[A-Z0-9-]*URI\s*=',attrs) or '://' in attrs or '{$' in attrs):
            raise ValueError('Atributo HLS não suportado')
        out.append(line)
    result=('\n'.join(out)+'\n').encode('utf-8')
    if len(result)>MANIFEST_MAX:
        raise ValueError('Manifesto excede limite')
    return result

class OriginFailure(ValueError):
    def __init__(self,code,status=None,retry_after=0,profiles_tried=None):
        self.code=code
        self.status=status
        self.retry_after=retry_after
        self.profiles_tried=http_profiles.sanitize_tried(profiles_tried)
        super().__init__(code)

def retry_after_seconds(headers, now=None):
    values=[v.strip() for k,v in headers if k.lower()=='retry-after']
    delays=[]
    now=time.time() if now is None else now
    for value in values:
        if re.fullmatch(r'[0-9]+',value,re.ASCII):
            digits=value.lstrip('0') or '0'
            delays.append(int(digits) if len(digits)<=18 else 10**18)
        elif len(value)<=80:
            try:
                date=parsedate_to_datetime(value)
                if date.tzinfo is not None:delays.append(max(0,date.timestamp()-now))
            except (TypeError,ValueError,OverflowError,OSError):pass
    return max(delays,default=0)


_LL_HLS_PARAMS={'_HLS_msn':re.compile(r'[0-9]{1,15}'),
                '_HLS_part':re.compile(r'[0-9]{1,9}'),
                '_HLS_skip':re.compile(r'YES|v2')}

def ll_hls_query(query):
    """Validate an LL-HLS blocking-reload/delta query for upstream forwarding.

    Only _HLS_msn/_HLS_part/_HLS_skip with bounded values may reach the
    provider; anything else is rejected instead of forwarded blindly.
    """
    if not query:return ''
    if len(query)>200:raise ValueError('Consulta LL-HLS inválida')
    seen={}
    for pair in query.split('&'):
        name,sep,value=pair.partition('=')
        pattern=_LL_HLS_PARAMS.get(name)
        if not sep or pattern is None or name in seen or not pattern.fullmatch(value):
            raise ValueError('Consulta LL-HLS inválida')
        seen[name]=value
    return '&'.join(f'{name}={seen[name]}' for name in
                    ('_HLS_msn','_HLS_part','_HLS_skip') if name in seen)


class DownstreamDisconnect:
    """Cancel an idle live origin read when the downstream socket hangs up."""

    def __init__(self, client):
        self.client=client
        self.lock=threading.Lock()
        self.finished=threading.Event()
        self.origin=None
        self.closed=False

    def __enter__(self):
        if hasattr(select,'poll'):
            threading.Thread(target=self._watch,daemon=True).start()
        return self

    def __exit__(self,*exc):
        self.finished.set()

    def _watch(self):
        flags=select.POLLHUP|select.POLLERR|getattr(select,'POLLRDHUP',0)
        poller=select.poll()
        try:poller.register(self.client,flags)
        except (OSError,ValueError):return
        while not self.finished.is_set():
            try:events=poller.poll(100)
            except (OSError,ValueError):return
            if events and not self.finished.is_set():
                with self.lock:
                    if self.finished.is_set():return
                    self.closed=True
                    if self.origin is not None:
                        try:self.origin.shutdown(socket.SHUT_RDWR)
                        except OSError:pass
                return

    def track(self, sock):
        with self.lock:
            if self.closed:
                sock.close()
                raise ConnectionAbortedError('Cliente desconectado')
            self.origin=sock

    def untrack(self, sock):
        with self.lock:
            if self.origin is sock:self.origin=None


class SegmentConnections:
    """Global idle budget; revalidate and pin DNS before taking a socket."""

    def __init__(self, *, clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.idle=[]
        self.reaper=None

    def _expire(self, now):
        current=[]
        for key,deadline,conn in self.idle:
            if now<deadline:current.append((key,deadline,conn))
            else:conn.close()
        self.idle=current

    def take(self, key):
        with self.lock:
            self._expire(self.clock())
            while any(entry[0]==key for entry in self.idle):
                i=next(i for i in range(len(self.idle)-1,-1,-1) if self.idle[i][0]==key)
                conn=self.idle.pop(i)[2]
                try:
                    # An idle readable socket has EOF or unexpected data, so
                    # discard it rather than attempting to reuse it.
                    if conn.sock is not None and not select.select([conn.sock],[],[],0)[0]:
                        return conn
                except (OSError,ValueError):pass
                conn.close()
        return None

    def _reap(self):
        with self.lock:
            self.reaper=None
            self._expire(self.clock())
            self._schedule_reap()

    def _schedule_reap(self):
        if self.reaper is None and self.idle:
            delay=max(.01,self.idle[0][1]-self.clock())
            self.reaper=threading.Timer(delay,self._reap)
            self.reaper.daemon=True
            self.reaper.start()

    def put(self, key, conn):
        with self.lock:
            now=self.clock()
            self._expire(now)
            same=[entry for entry in self.idle if entry[0]==key]
            if len(same)>=8:
                self.idle.remove(same[0]);same[0][2].close()
            if len(self.idle)>=64:self.idle.pop(0)[2].close()
            self.idle.append((key,now+4,conn))
            self._schedule_reap()


SEGMENT_CONNECTIONS=SegmentConnections()


@contextlib.contextmanager
def upstream(url,range_header=None,*,progressive=False,live=False,is_segment=False,on_socket=None,off_socket=None,native=False,method='GET'):
    """Follow only explicit bounded redirects, revalidating and pinning public DNS at every hop.
    Never forward authorization, referrer or the original URL to a different host;
    provider cookies only return to the exact origin that set them.
    TLS downgrade is forbidden.
    """
    conn=None
    opened=None
    response=None
    current=url
    pool_key=None
    complete=False
    # Mesmo perfil/cache do catálogo neste host; 406/403-WAF cascata,
    # 429 nunca. Cookie só volta para a origem que o setou.
    profile_order=http_profiles.cascade_order(url)
    request_cookies=http_profiles.new_request_cookie_jar()
    profile_index=0;profiles_tried=[];hop=0
    try:
        for _round in range(32):
            try:u,port=validate_url(current)
            except ValueError:raise OriginFailure('INVALID_TARGET') from None
            try:ips=_resolve_ips(u.hostname,port)
            except ValueError:raise OriginFailure('DNS_OR_NONPUBLIC') from None
            profile_name=profile_order[profile_index]
            headers=http_profiles.headers_for(
                profile_name,current_user_agent='WhoVision-Media/1.0',
                current_encoding='identity',allow_encoding=(),
                current_connection='keep-alive' if live or is_segment else 'close',
                cookie=request_cookies.cookie_header(http_profiles.origin_key(current)))
            if range_header:
                headers['Range']=range_header
            response=None;last_error=None
            # Fallback IPv4/IPv6: cada IP já validado público e pinado;
            # falha de conexão no primeiro (AAAA morto) tenta o próximo
            # com o mesmo perfil, sem trocar host/porta.
            for ip in ips[:4]:
                pool_key=(u.scheme,u.hostname,port,ip,profile_name) if is_segment and method=='GET' else None
                conn=SEGMENT_CONNECTIONS.take(pool_key) if pool_key else None
                pooled=conn is not None
                if conn is None:
                    conn=(http.client.HTTPSConnection(u.hostname,port,timeout=ORIGIN_TIMEOUT,context=ssl.create_default_context())
                          if u.scheme=='https' else http.client.HTTPConnection(u.hostname,port,timeout=ORIGIN_TIMEOUT))
                else:
                    opened=conn.sock
                    if on_socket:on_socket(opened)
                def connect_pinned(address,timeout=None,source_address=None,ip=ip):
                    nonlocal opened
                    opened=socket.create_connection((ip,port),CONNECT_TIMEOUT,source_address)
                    opened.settimeout(LIVE_START_TIMEOUT if live or is_segment else ORIGIN_TIMEOUT)
                    low_latency_socket(opened)
                    if on_socket:on_socket(opened)
                    return opened
                conn._create_connection=connect_pinned
                if on_socket and u.scheme=='https' and conn.sock is None:
                    connect_tls=conn.connect
                    def track_tls(connect_tls=connect_tls):
                        nonlocal opened
                        raw=opened
                        connect_tls()
                        if opened is not None and off_socket:off_socket(opened)
                        opened=conn.sock
                        on_socket(opened)
                    conn.connect=track_tls
                try:
                    conn.request(method,(u.path or '/')+('?' + u.query if u.query else ''),headers=headers)
                    response=conn.getresponse()
                    break
                except (OSError,http.client.HTTPException) as error:
                    last_error=error
                    conn.close();conn=None
                    if opened is not None and off_socket:off_socket(opened)
                    opened=None
                    if pooled or isinstance(error,ssl.SSLError):raise
                    continue
            if response is None:
                if last_error is not None:raise last_error
                raise OriginFailure('ORIGIN_IO')
            try:_set_cookies=response.msg.get_all('Set-Cookie')
            except Exception:_set_cookies=None
            if isinstance(_set_cookies,(list,tuple)):
                request_cookies.store_cookies(http_profiles.origin_key(current),_set_cookies)
            if response.status in (301,302,303,307,308):
                locations=[v for k,v in response.getheaders() if k.lower()=='location']
                if hop==3 or len(locations)!=1 or not locations[0] or len(locations[0])>4000 or any(c.isspace() or ord(c)<32 for c in locations[0]):
                    raise OriginFailure('REDIRECT_INVALID',response.status)
                target=urljoin(current,locations[0])
                try:nxt,_=validate_url(target)
                except ValueError:raise OriginFailure('REDIRECT_TARGET_INVALID',response.status) from None
                if u.scheme=='https' and nxt.scheme!='https':
                    raise OriginFailure('TLS_DOWNGRADE',response.status)
                response.close();conn.close();conn=None
                if opened is not None and off_socket:off_socket(opened)
                opened=None;current=target;hop+=1
                continue
            if (http_profiles.should_cascade(response.status,response.getheader)
                    and profile_index+1<len(profile_order)):
                profiles_tried.append(profile_name)
                http_profiles.MEMORY.invalidate(http_profiles.origin_key(current),profile_name)
                http_profiles.MEMORY.invalidate(http_profiles.origin_key(url),profile_name)
                response.close();conn.close();conn=None;response=None
                if opened is not None and off_socket:off_socket(opened)
                opened=None;current=url;hop=0;profile_index+=1
                time.sleep(.15)
                continue
            raw=response.getheaders()
            if response.status==429:
                raise OriginFailure('UPSTREAM_STATUS',429,retry_after_seconds(raw))
            for name in ('content-length','content-range','content-encoding','transfer-encoding'):
                if sum(k.lower()==name for k,v in raw)>1:
                    raise ValueError('Cabeçalhos ambíguos')
            if (response.getheader('Content-Length') is not None and
                    response.getheader('Transfer-Encoding') is not None):
                raise ValueError('Transferência de mídia ambígua')
            if response.getheader('Content-Encoding','identity').lower() not in ('','identity'):
                raise ValueError('Codificação inválida')
            if native and range_header and response.status==416:
                if not re.fullmatch(r'bytes \*/[0-9]{1,16}',response.getheader('Content-Range','')):
                    raise OriginFailure('PROGRESSIVE_RANGE',response.status)
                yield response,current
                return
            if response.status not in (200,206):
                raise OriginFailure('UPSTREAM_STATUS',response.status,
                                    profiles_tried=profiles_tried+[profile_name])
            if range_header and progressive:
                try:progressive_range(response,range_header,native=native)
                except ValueError:raise OriginFailure('PROGRESSIVE_RANGE',response.status) from None
            elif range_header:
                try:
                    start,end=range_bounds(range_header)
                    response_range(response.status,{k:response.getheader(k,'') for k in ('Content-Range','Content-Length','Content-Encoding','Transfer-Encoding')},start,end)
                except ValueError:raise OriginFailure('MEDIA_RANGE',response.status) from None
            elif response.status!=200:
                raise OriginFailure('UNEXPECTED_PARTIAL',response.status)
            http_profiles.MEMORY.remember(http_profiles.origin_key(current),profile_name)
            http_profiles.MEMORY.remember(http_profiles.origin_key(url),profile_name)
            if live and opened is not None:response._wv_live_socket=opened
            yield response,current
            complete=True
            return
        raise OriginFailure('ORIGIN_IO')
    except PermissionError:raise
    except ssl.SSLError:
        raise OriginFailure('TLS_FAILURE') from None
    except TimeoutError:
        raise OriginFailure('ORIGIN_TIMEOUT') from None
    except (OSError,http.client.HTTPException):
        raise OriginFailure('ORIGIN_IO') from None
    finally:
        if opened is not None and off_socket:off_socket(opened)
        reusable=(complete and pool_key and response is not None and response.isclosed()
                  and (response.length is None or response.length==0) and not response.will_close
                  and conn is not None and conn.sock is opened and opened is not None)
        if response:response.close()
        if reusable:
            # The connection object must not retain a session callback from
            # an idle socket. A subsequent checkout installs fresh pinning.
            del conn._create_connection
            if 'connect' in conn.__dict__:del conn.connect
            SEGMENT_CONNECTIONS.put(pool_key,conn)
        else:
            if conn:conn.close()
            if opened is not None:opened.close()

@contextlib.contextmanager
def native_file_response(url,range_header=None,*,method='GET',**kwargs):
    """Provide metadata even when an upstream video server does not implement HEAD."""
    want_head=method=='HEAD'
    # Catch only errors opening the upstream request, not caller I/O after yield.
    with contextlib.ExitStack() as stack:
        try:
            result=stack.enter_context(upstream(url,range_header,progressive=bool(range_header),
                native=True,method=method,**kwargs))
        except OriginFailure as e:
            if not want_head or e.code!='UPSTREAM_STATUS' or e.status not in (405,501):raise
            result=stack.enter_context(upstream(url,range_header or 'bytes=0-0',progressive=True,native=True,method='GET',**kwargs))
            if range_header:
                yield (*result,None)
                return
            response,_=result
            total=response.getheader('Content-Range','').rsplit('/',1)[-1]
            if response.status not in (206,416) or not total.isdecimal():
                raise OriginFailure('HEAD_METADATA_UNAVAILABLE',response.status)
            # For a client Range, preserve upstream's exact validation. For
            # an ordinary HEAD, the one-byte probe supplies the total length.
            yield (*result,int(total))
            return
        yield (*result,None)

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

def bounded_read(response,limit,charge,*,incremental=False):
    length=response.getheader('Content-Length')
    if length is not None:
        if not length.isdecimal() or len(length)>12 or int(length)>limit:
            raise ValueError('Recurso excede limite')
        expected=int(length)
    else:
        expected=None
    remaining=limit
    read=getattr(response,'read1',response.read) if incremental else response.read
    warmup=INITIAL_CHUNK*4 if incremental else 0
    while True:
        chunk=read(min(INITIAL_CHUNK if warmup>0 else CHUNK,remaining+1))
        warmup-=len(chunk)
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

_NATIVE_RANGE=re.compile(r'bytes=(?:([0-9]{1,16})-([0-9]{0,16})|-([0-9]{1,16}))')
def native_range(value):
    match=_NATIVE_RANGE.fullmatch(value) if isinstance(value,str) else None
    if not match:raise ValueError('Intervalo inválido')
    start,end,suffix=(int(part) if part else None for part in match.groups())
    if suffix==0 or start is not None and end is not None and end<start:
        raise ValueError('Intervalo inválido')
    return start,end,suffix

def progressive_range(response,header,*,native=False):
    start,end,suffix=native_range(header) if native else (*browser_range(header),None)
    m=_BROWSER_CONTENT_RANGE.fullmatch(response.getheader('Content-Range',''))
    length=response.getheader('Content-Length','')
    if response.status!=206 or not m or not re.fullmatch(r'[0-9]{1,16}',length) or response.getheader('Transfer-Encoding',''):
        raise ValueError('Origem MP4 sem suporte a intervalos')
    a,b,total=map(int,m.groups())
    expected_start=max(0,total-suffix) if suffix is not None else start
    if not 0<=a<=b<total or a!=expected_start or b!=(total-1 if end is None else min(end,total-1)) or int(length)!=b-a+1:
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
    first=getattr(response,'_wv_live_socket',None)
    warmup=INITIAL_CHUNK*4 if live else 0
    while remaining is None or remaining>0:
        now=time.monotonic()
        if now>=deadline:raise MediaLimit('STREAM_TIME_LIMIT')
        if now>=next_check:
            if not authorize():raise PermissionError('Sessão inválida')
            next_check=now+5
        size=INITIAL_CHUNK if warmup>0 else CHUNK
        chunk=read(size if remaining is None else min(size,remaining))
        if first is not None:
            # http.client may close its original socket as soon as a
            # finite TS resource is drained, even during the first read.
            if not getattr(response,'isclosed',lambda:False)():first.settimeout(ORIGIN_TIMEOUT)
            first=None
        warmup-=len(chunk)
        if not chunk:
            if remaining:raise OriginFailure('INCOMPLETE_MEDIA')
            return
        if remaining is not None:
            if len(chunk)>remaining:raise OriginFailure('INVALID_MEDIA_RESPONSE')
            remaining-=len(chunk)
        charge(len(chunk))
        yield chunk

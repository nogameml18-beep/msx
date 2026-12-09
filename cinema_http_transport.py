"""Bounded HTTP media transport primitives for authorized Cinema sources.

Not a public endpoint. Callers must authorize the device, selected playlist,
revision and media item before passing an upstream URL. Never accept a URL
directly from a browser. No cross-host redirects, private-network access or TLS downgrade.
"""
import contextlib
import http.client
import ipaddress
import re
import socket
import ssl
from catalog_jobs import validate_url

MAX_RANGE=8*1024*1024
CHUNK=64*1024
_RANGE=re.compile(r'bytes=(0|[1-9][0-9]{0,15})-(0|[1-9][0-9]{0,15})')
_CONTENT_RANGE=re.compile(r'bytes (0|[1-9][0-9]{0,15})-(0|[1-9][0-9]{0,15})/(0|[1-9][0-9]{0,15})')

def range_bounds(value):
    """Only a single explicit bounded byte range, never suffix or multi-range."""
    match=_RANGE.fullmatch(value) if isinstance(value,str) else None
    if not match:raise ValueError('Intervalo de mídia inválido')
    start,end=map(int,match.groups())
    if end<start or end-start+1>MAX_RANGE:raise ValueError('Intervalo de mídia excede o limite')
    return start,end

def public_addresses(host,port,resolve=None):
    resolve=resolve or socket.getaddrinfo
    try:
        addresses=resolve(host,port,type=socket.SOCK_STREAM)
        ips=[ipaddress.ip_address(row[4][0]) for row in addresses]
    except (OSError,ValueError,TypeError,IndexError):
        raise ValueError('Origem de mídia indisponível') from None
    if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_unspecified for ip in ips):
        raise ValueError('Origem de mídia não pública')
    # Reject IPv4-mapped IPv6 addresses explicitly.
    if any(getattr(ip,'ipv4_mapped',None) is not None for ip in ips):
        raise ValueError('Origem de mídia não pública')
    return str(ips[0])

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

@contextlib.contextmanager
def open_range(authorized_url,range_header):
    """Open one authorized bounded range; allow only same-host redirects, no TLS downgrade."""
    from urllib.parse import urljoin
    start,end=range_bounds(range_header)
    current=authorized_url
    u,_=validate_url(current)
    if not re.search(r'\.(ts|mp4)$',u.path,re.I):raise ValueError('Formato de mídia não suportado neste transporte')
    conn=None
    try:
        for hop in range(4):
            u,port=validate_url(current)
            ip=public_addresses(u.hostname,port)
            if u.scheme=='https':
                conn=http.client.HTTPSConnection(u.hostname,port,timeout=12,context=ssl.create_default_context())
            else:
                conn=http.client.HTTPConnection(u.hostname,port,timeout=12)
            conn._create_connection=lambda address,timeout=None,source_address=None:socket.create_connection((ip,port),timeout,source_address)
            conn.request('GET',(u.path or '/')+('?' + u.query if u.query else ''),headers={
                'Accept':'*/*','Accept-Encoding':'identity','Range':range_header,
                'User-Agent':'WhoVision-Media/1.0','Connection':'close'})
            response=conn.getresponse()
            raw=response.getheaders()
            if response.status in (301,302,303,307,308):
                locations=[v for k,v in raw if k.lower()=='location']
                if hop==3 or len(locations)!=1 or not locations[0] or len(locations[0])>4000 or any(c.isspace() or ord(c)<32 for c in locations[0]):
                    raise ValueError('Redirecionamento de mídia inválido')
                target=urljoin(current,locations[0])
                nxt,_=validate_url(target)
                if nxt.hostname.lower()!=u.hostname.lower() or (u.scheme=='https' and nxt.scheme!='https'):
                    raise ValueError('Redirecionamento de mídia não autorizado')
                conn.close();conn=None;current=target
                continue
            critical=('content-range','content-length','content-encoding','transfer-encoding')
            if any(sum(k.lower()==name for k,v in raw)>1 for name in critical):
                raise ValueError('Cabeçalhos de mídia ambíguos')
            headers={name:response.getheader(name,'') for name in ('Content-Range','Content-Length','Content-Encoding','Transfer-Encoding')}
            actual=response_range(response.status,headers,start,end)
            yield response,actual
            return
    except (OSError,http.client.HTTPException):
        raise ValueError('Falha de conexão com a origem de mídia') from None
    finally:
        if conn:conn.close()

def read_chunks(response,length):
    """Bound memory and reject truncation; never buffer an entire movie."""
    if not isinstance(length,int) or isinstance(length,bool) or not 0<length<=MAX_RANGE:
        raise ValueError('Tamanho de mídia inválido')
    remaining=length
    while remaining:
        chunk=response.read(min(CHUNK,remaining))
        if not chunk or len(chunk)>remaining:raise ValueError('Transferência de mídia incompleta')
        remaining-=len(chunk)
        yield chunk


# Pilot only: an opaque grant is passed in an HTTP header, never in a URL.
# The issuing handler must first authorize the device and exact catalog item.
# A new grant replaces the previous grant for the same device.
import hashlib
import secrets
import threading
import time
from dataclasses import dataclass

PILOT_BYTES=256*1024*1024
PILOT_GRANTS=128
PILOT_HOURLY_BYTES=512*1024*1024
PILOT_SECONDS=7200

@dataclass(frozen=True,repr=False)
class Grant:
    code:str
    tokenhash:str
    owner:str
    revision:str
    url:str
    deadline:float
    mode:str='xtream'

def media_budget(environ,prefix,defaults):
    """Explicit opt-in tuning. Unset values preserve the tested pilot budgets."""
    limits=((64,16384),(64,65536),(15,360))
    values=[]
    for name,default,(low,high) in zip(('SESSION_MIB','HOURLY_MIB','MINUTES'),defaults,limits):
        raw=environ.get(prefix+'_'+name)
        if raw is None:
            values.append(default)
            continue
        if not isinstance(raw,str) or not re.fullmatch(r'[0-9]{1,5}',raw) or not low<=int(raw)<=high:
            raise ValueError('Limite de transporte inválido: '+prefix+'_'+name)
        values.append(int(raw)*(60 if name=='MINUTES' else 1024*1024))
    if values[0]>values[1]:
        raise ValueError('Limite de sessão excede o limite horário')
    return tuple(values)

class PilotGrants:
    def __init__(self,clock=time.monotonic,*,budget=None):
        self.budget=budget
        self.clock=clock;self.lock=threading.Lock();self.rows={};self.used={};self.identity={};self.inflight=0;self.devices=set();self.window=clock();self.window_bytes=0

    @staticmethod
    def key(ticket):
        if not isinstance(ticket,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',ticket):raise PermissionError('Sessão de mídia inválida')
        return hashlib.sha256(ticket.encode()).hexdigest()

    def sweep(self):
        now=self.clock()
        for key,row in list(self.rows.items()):
            if row.deadline<=now:
                self.rows.pop(key,None);self.used.pop(key,None);self.identity.pop(key,None)

    def issue(self,code,tokenhash,owner,revision,url,*,mode='xtream',allow_https=False):
        u,_=validate_url(url)
        # Callers must verify M3U catalog kind; Xtream URLs must prove VOD by path.
        valid_path=(bool(re.fullmatch(r'/(?:[^/]+/)*(?:movie|series)/[^/]+/[^/]+/[^/]+\.ts',u.path,re.I)) if mode=='xtream' else mode=='m3u' and u.path.lower().endswith('.ts'))
        if (u.scheme!='http' and not allow_https) or not valid_path:
            raise ValueError('Formato não elegível ao piloto')
        ticket=secrets.token_urlsafe(32);key=self.key(ticket)
        with self.lock:
            self.sweep()
            for old,row in list(self.rows.items()):
                if row.code==code:
                    self.rows.pop(old,None);self.used.pop(old,None);self.identity.pop(old,None)
            if len(self.rows)>=PILOT_GRANTS:raise RuntimeError('Limite de sessões de mídia')
            self.rows[key]=Grant(code,tokenhash,owner,revision,url,self.clock()+(self.budget[2] if self.budget else PILOT_SECONDS),mode)
            self.used[key]=0
        return ticket

    def check_response(self,ticket,row,total,etag=None):
        """Pin length and any strong validator across reads; never expose origin ETags."""
        key=self.key(ticket)
        if not isinstance(total,int) or total<=0:raise ValueError('Tamanho de mídia inválido')
        strong=hashlib.sha256(etag.encode('latin-1')).hexdigest() if isinstance(etag,str) and len(etag)<=512 and re.fullmatch(r'"[\x21\x23-\x7e\x80-\xff]*"',etag) else None
        with self.lock:
            if self.rows.get(key) is not row or row.deadline<=self.clock():raise PermissionError('Sessão de mídia inválida')
            previous=self.identity.get(key)
            if previous is not None and (previous[0]!=total or previous[1] is not None and previous[1]!=strong):
                raise ValueError('Origem de mídia alterada durante a reprodução')
            self.identity[key]=(total,strong)
        return '"'+strong+'"' if strong is not None else None

    @contextlib.contextmanager
    def lease(self,ticket,range_header,authorize):
        start,end=range_bounds(range_header);size=end-start+1;key=self.key(ticket)
        with self.lock:
            self.sweep();row=self.rows.get(key)
            if not row:raise PermissionError('Sessão de mídia inválida')
            if self.inflight>=4 or row.code in self.devices:raise RuntimeError('Transporte ocupado')
            if self.clock()-self.window>=3600:self.window=self.clock();self.window_bytes=0
            session_bytes,hourly_bytes,_=self.budget or (PILOT_BYTES,PILOT_HOURLY_BYTES,PILOT_SECONDS)
            if self.used[key]+size>session_bytes or self.window_bytes+size>hourly_bytes:raise RuntimeError('Limite de banda do piloto atingido')
            self.inflight+=1;self.devices.add(row.code);self.used[key]+=size;self.window_bytes+=size
        try:
            # Check current license and selected revision on every request.
            if not authorize(row):raise PermissionError('Sessão de mídia não autorizada')
            with self.lock:
                if self.rows.get(key) is not row or row.deadline<=self.clock():raise PermissionError('Sessão de mídia inválida')
            yield row
        finally:
            with self.lock:self.inflight-=1;self.devices.discard(row.code)

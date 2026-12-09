"""Bounded HTTP media transport primitives for authorized Cinema sources.

Not a public endpoint. Callers must authorize the device, selected playlist,
revision and media item before passing an upstream URL. Never accept a URL
directly from a browser. No redirects, private-network access or TLS downgrade.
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
    """Open one authorized bounded range. No URL or credentials in errors."""
    start,end=range_bounds(range_header)
    u,port=validate_url(authorized_url)
    if not re.search(r'\.(ts|mp4)$',u.path,re.I):raise ValueError('Formato de mídia não suportado neste transporte')
    ip=public_addresses(u.hostname,port)
    conn=None
    try:
        if u.scheme=='https':
            conn=http.client.HTTPSConnection(u.hostname,port,timeout=12,context=ssl.create_default_context())
        else:
            conn=http.client.HTTPConnection(u.hostname,port,timeout=12)
        # Pin the validated address while retaining the hostname for TLS/SNI.
        conn._create_connection=lambda address,timeout=None,source_address=None:socket.create_connection((ip,port),timeout,source_address)
        conn.request('GET',(u.path or '/')+('?' + u.query if u.query else ''),headers={
            'Accept':'*/*','Accept-Encoding':'identity','Range':range_header,
            'User-Agent':'WhoVision-Media/1.0','Connection':'close'})
        response=conn.getresponse()
        raw=response.getheaders()
        critical=('content-range','content-length','content-encoding','transfer-encoding')
        if any(sum(k.lower()==name for k,v in raw)>1 for name in critical):
            raise ValueError('Cabeçalhos de mídia ambíguos')
        headers={name:response.getheader(name,'') for name in ('Content-Range','Content-Length','Content-Encoding','Transfer-Encoding')}
        actual=response_range(response.status,headers,start,end)
        yield response,actual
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

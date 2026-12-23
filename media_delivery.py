"""Explicit public-CDN routing and optional process-local media egress cap."""
from functools import lru_cache
import os
import re
from threading import Lock
import time
from urllib.parse import urlsplit

_HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}',re.ASCII)
_PART = re.compile(r'[A-Za-z0-9_-]{1,100}',re.ASCII)
_MEDIA = re.compile(r'[A-Za-z0-9_-]{1,160}\.(?:mp4|m4v|m3u8|ts|webm)',re.ASCII|re.I)
_IMAGE = re.compile(r'[A-Za-z0-9_-]{1,160}\.(?:jpe?g|png|webp|avif|svg)',re.ASCII|re.I)
_TMDB = re.compile(r'/t/p/(?:original|[wh][0-9]{2,4})/([A-Za-z0-9_-]{1,100}\.(?:jpe?g|png|webp|avif))',re.ASCII|re.I)


def relay_enabled():
    return os.environ.get('WV_MEDIA_RELAY_FALLBACK','true').strip().lower() not in ('0','false','off','no')


def thumbnail_enabled():
    return os.environ.get('WV_ARTWORK_PROXY_FALLBACK','true').strip().lower() not in ('0','false','off','no')


def direct_only_error():
    return {'error':'Este conteúdo não tem uma origem direta segura disponível',
            'diagnostic':'direct_media_unavailable'}


def parse_https(value):
    if not isinstance(value,str) or not 1<=len(value)<=1500 or any(ord(ch)<33 or ord(ch)>126 for ch in value):
        return None
    if any(ch in value for ch in ('?','#','%','\\')):return None
    try:
        parsed=urlsplit(value)
        host=parsed.hostname
        if (parsed.scheme!='https' or not host or parsed.netloc!=host or
                not _HOST.fullmatch(host) or len(host)>253 or
                host.endswith(('.local','.localhost','.internal','.lan','.corp','.home.arpa','.test','.invalid'))):
            return None
    except ValueError:return None
    return parsed


@lru_cache(maxsize=8)
def namespaces(raw):
    """Exact HTTPS origin + non-root path; no wildcard, ports or credentials."""
    if len(raw)>12000:return ()
    allowed=[]
    for value in raw.split(',')[:32]:
        parsed=parse_https(value.strip())
        if not parsed:continue
        parts=parsed.path.strip('/').split('/')
        if not 1<=len(parts)<=5 or not all(_PART.fullmatch(part) for part in parts):continue
        path='/'+'/'.join(parts)+'/'
        if parsed.path in (path,path[:-1]):allowed.append((parsed.hostname,path))
    return tuple(allowed)


def _approved(parsed,filename_pattern,configuration):
    entries=namespaces(os.environ.get(configuration,''))
    return any(parsed.hostname==host and parsed.path.startswith(prefix) and
               filename_pattern.fullmatch(parsed.path[len(prefix):]) for host,prefix in entries)


def direct_media(value):
    parsed=parse_https(value)
    return value if parsed and _approved(parsed,_MEDIA,'WV_DIRECT_MEDIA_ORIGINS') else ''


def direct_artwork(value,credentials=(),*,backdrop=False):
    parsed=parse_https(value)
    if not parsed:return ''
    if any(secret and isinstance(secret,str) and
           (secret in parsed.path.split('/') or len(secret)>=6 and secret in parsed.path)
           for secret in credentials):
        return ''
    if parsed.hostname=='image.tmdb.org':
        tmdb=_TMDB.fullmatch(parsed.path)
        # w185 borrava na grade (tile ~120-250px CSS, DPR 2-3); w500
        # é o pôster bonito sem baixar o original.
        return ('https://image.tmdb.org/t/p/'+('w780' if backdrop else 'w500')+'/'+tmdb[1]) if tmdb else ''
    return value if _approved(parsed,_IMAGE,'WV_DIRECT_ARTWORK_ORIGINS') else ''


class EgressLimit(RuntimeError):
    def __init__(self):
        super().__init__('Orçamento de mídia atingido')


def hourly_cap():
    raw=os.environ.get('WV_MEDIA_EGRESS_MB_PER_HOUR','').strip()
    if not raw:return None
    # An invalid explicitly configured cap must never silently become unlimited.
    return min(int(raw),1048576)*1024*1024 if re.fullmatch(r'[0-9]{1,7}',raw) else 0


class EgressBudget:
    def __init__(self, limit=None, clock=time.monotonic):
        self.limit,self.clock=limit,clock
        self.lock=Lock()
        self.window=clock()
        self.used=0

    def allows(self, byte_count, *, charge=False):
        if self.limit is None:return True
        with self.lock:
            now=self.clock()
            if now-self.window>=3600:
                self.window=now
                self.used=0
            if byte_count<=0 or self.used+byte_count>self.limit:return False
            if charge:self.used+=byte_count
            return True

    def reserve(self, byte_count):
        if not self.allows(byte_count,charge=True):raise EgressLimit()


EGRESS=EgressBudget(hourly_cap())

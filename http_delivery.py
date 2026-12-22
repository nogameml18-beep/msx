"""Cache only public immutable bytes; selectively compress catalog JSON."""
import gzip
import hashlib
from urllib.parse import parse_qs

_CATALOG=frozenset('/api/device/'+p for p in (
    'catalog/summary','catalog/page','catalog/vod-browse','catalog/legacy-page',
    'catalog/home','catalog/episodes','xtream/categories','xtream/page','xtream/episodes','xtream/epg','xtream/top'))


def accepts_gzip(value):
    weights={}
    for part in (value or '').split(','):
        sections=part.strip().lower().split(';'); name=sections[0].strip(); q=1.0
        for field in sections[1:]:
            k,eq,v=field.strip().partition('=')
            if k=='q' and eq:
                try:q=float(v)
                except ValueError:q=0
        weights[name]=q if 0<=q<=1 else 0
    return weights.get('gzip',weights.get('*',0))>0


def compress_catalog(path,status,kind,body,accept):
    if (status==200 and path in _CATALOG and kind.startswith('application/json')
            and len(body)>=1024 and accepts_gzip(accept)):
        compressed=gzip.compress(body,compresslevel=3,mtime=0)
        if len(compressed)<len(body):return compressed,True
    return body,False


def vary_catalog(path,status,kind):
    return status==200 and path in _CATALOG and kind.startswith('application/json')


def asset_headers(path,query,body):
    digest=hashlib.sha256(body).hexdigest()
    params=parse_qs(query,keep_blank_values=True)
    if path.endswith('.js') and params=={'v':[digest[:12]]}:
        return {'Cache-Control':'public, max-age=31536000, immutable','ETag':'"'+digest+'"'}
    return {'Cache-Control':'no-store'}


def matches_etag(value,etag):
    return bool(etag and any(tag.strip().removeprefix('W/') in (etag,'*') for tag in (value or '').split(',')))

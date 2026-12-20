"""Read-only Home curation. Catalog identities and playback remain unmodified."""
import ipaddress
import json
import math
import os
import re
import threading
import tempfile
from pathlib import Path
import time
import unicodedata
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, Request, build_opener

_TAG = r'(?:lancamento|l|4k|uhd|2160p|fhd|full[ -]?hd|1080p|hd|720p|sd|480p|dub(?:lado)?|leg(?:endado)?|h[.]?26[45]|hevc|60fps)'
_EDGE = r'(?:4k|uhd|2160p|fhd|full[ -]?hd|1080p|hd|720p|sd|480p|h[.]?26[45]|hevc|60fps)'
_YEAR = re.compile(r'\b((?:18|19|20|21)\d{2})\b')
_TRAILING_YEAR = re.compile(r'\s*\(((?:18|19|20|21)\d{2})\)\s*$')
_CURATED = {
    'movie': ('O Poderoso Chefão|The Godfather','Interestelar|Interstellar','Um Sonho de Liberdade|The Shawshank Redemption','Batman O Cavaleiro das Trevas|The Dark Knight','A Origem|Inception','Duna Parte Dois|Dune Part Two','O Senhor dos Anéis A Sociedade do Anel|The Lord of the Rings The Fellowship of the Ring','Pulp Fiction','Forrest Gump','Matrix|The Matrix','Parasita|Parasite','O Rei Leão|The Lion King','Gladiador|Gladiator','Titanic','Avatar','Oppenheimer','Barbie','Vingadores Ultimato|Avengers Endgame','Cidade de Deus|City of God','Ainda Estou Aqui|I’m Still Here','Homem-Aranha No Aranhaverso|Spider-Man Into the Spider-Verse','Harry Potter e a Pedra Filosofal|Harry Potter and the Philosopher’s Stone'),
    'series': ('Breaking Bad','Game of Thrones','The Last of Us','Stranger Things','Better Call Saul','The Office','Friends','Sherlock','Succession','Dark','House of the Dragon|A Casa do Dragão','The Crown','Chernobyl','The Sopranos|Família Soprano','The Wire|A Escuta','The Boys','Peaky Blinders','Round 6|Squid Game','One Piece','Severance|Ruptura','Black Mirror','La Casa de Papel|Money Heist','The Mandalorian','Arcane','Todo Mundo Odeia o Chris|Everybody Hates Chris'),
}
_cache={}
_cache_lock=threading.Lock()


def title_key(value):
    s=''.join(c for c in unicodedata.normalize('NFKD',str(value or '')[:300].lower()) if not unicodedata.combining(c))
    s=re.sub(r'\[\s*'+_TAG+r'(?:\s*[/|,]\s*'+_TAG+r')*\s*\]', ' ',s)
    previous=None
    while s!=previous:
        previous=s
        s=re.sub(r'^'+_EDGE+r'(?:\s+|[|:·-]\s*)|(?:\s+|\s*[|:·-]\s*)'+_EDGE+r'$', '',s.strip()).strip(' |:·-')
    return ' '.join(re.findall(r'[^\W_]+',_TRAILING_YEAR.sub('',s)))


def valid_art(value):
    if not isinstance(value,str) or len(value)>2048 or not re.fullmatch(r'https://[^\s\\]+',value,re.I):return False
    try:
        url=urlsplit(value)
        if not url.hostname or url.username or url.password:return False
        name=url.hostname.rstrip('.').lower()
        if name in ('localhost','localhost.localdomain') or name.endswith(('.local','.localhost','.internal')) or '.' not in name:return False
        try:return ipaddress.ip_address(name).is_global
        except ValueError:return True
    except ValueError:return False


def number(value):
    try:
        x=float(value)
        return x if math.isfinite(x) else 0
    except (ValueError,TypeError,OverflowError):
        return 0


def rank(rows, kind, tmdb, now=None, limit=72, *, relay_art=None, include_without_art=False):
    if kind not in _CURATED:return []
    if now is None:now=time.time()
    local={title_key(alias):max(38,57-i)
           for i,entry in enumerate(_CURATED[kind]) for alias in entry.split('|')}
    best={}
    for position,item in enumerate(rows):
        if not isinstance(item,dict) or item.get('kind')!=kind:continue
        https=valid_art(item.get('logo'))
        proxied=bool(relay_art and relay_art(item.get('logo'))) if not https else False
        if not (https or proxied or include_without_art):continue
        name=title_key(item.get('name'))
        if not name:continue
        match=_YEAR.search(str(item.get('year') or '')) or _TRAILING_YEAR.search(str(item.get('name') or ''))
        year=match[1] if match else ''
        tmdb_rank=max((score for score,yr in tmdb.get(name,()) if not year or not yr or yr==year),default=0)
        rating=max(0,min(10,number(item.get('rating'))))
        added=number(item.get('added_at'))
        recency=(1-(now-added)/(60*86400))*14 if 0<=now-added<=60*86400 else 0
        category=str(item.get('category_name') or item.get('category') or '').lower()
        curated_category=5 if re.search(r'lan[cç]amento|populares|em alta|top\b',category) else 0
        score=tmdb_rank+local.get(name,0)+rating*2.5+recency+curated_category
        # Keep existing HTTPS titles in exactly the same order. Authorized
        # HTTP artwork is eligible only after that preferred set.
        order=(2 if https else 1 if proxied else 0,score,-position)
        # The same base title within a rail is one result, not a list of encodes.
        if name not in best or order>best[name][0]:
            best[name]=(order,item)
    return [item for _,item in sorted(best.values(),key=lambda pair:pair[0],reverse=True)[:limit]]


class _FixedHostRedirects(HTTPRedirectHandler):
    # An external redirect must not carry the optional application credential.
    def redirect_request(self, *args, **kwargs):
        return None


def _tmdb_cache_file(kind):
    volume=os.environ.get('RAILWAY_VOLUME_MOUNT_PATH')
    return Path(volume)/'home-tmdb-v1'/(kind+'.json') if volume else None


def _refresh(kind, token, key):
    path=_tmdb_cache_file(kind)
    previous_disk={}
    if path:
        try:
            with path.open('rb') as handle:
                payload=json.loads(handle.read(128*1024))
            age=time.time()-path.stat().st_mtime
            if 0<=age<24*3600:
                previous_disk={title:[(int(score),str(year)) for score,year in ranks]
                               for title,ranks in payload.items()}
                if age<6*3600 and previous_disk:
                    with _cache_lock:
                        _cache[kind]={'data':previous_disk,'until':time.monotonic()+6*3600-age,'loading':False}
                    return
        except (ValueError,TypeError,AttributeError,OSError):pass
    media='tv' if kind=='series' else 'movie'
    results={}
    opener=build_opener(HTTPSHandler(),_FixedHostRedirects())
    for endpoint,base_score in ((f'trending/{media}/week',120),(f'{media}/popular',96)):
        query={'language':'pt-BR'}
        if not token:query['api_key']=key
        headers={'Accept':'application/json'}
        if token:headers['Authorization']='Bearer '+token
        try:
            request=Request('https://api.themoviedb.org/3/'+endpoint+'?'+urlencode(query),headers=headers)
            with opener.open(request,timeout=2.5) as reply:
                data=json.loads(reply.read(256*1024))
            for n,item in enumerate(data.get('results',[])[:40]):
                if not isinstance(item,dict) or item.get('adult'):continue
                date=_YEAR.search(str(item.get('release_date') or item.get('first_air_date') or ''))
                for field in ('title','name','original_title','original_name'):
                    name=title_key(item.get(field))
                    if name:results.setdefault(name,[]).append((base_score-n,date[1] if date else ''))
        except (OSError,ValueError,TypeError,AttributeError):
            continue
    with _cache_lock:
        previous=_cache.get(kind,{}).get('data',{}) or previous_disk
        _cache[kind]={'data':results or previous,'until':time.monotonic()+(6*3600 if results else 300),'loading':False}
    if path and results:
        temp=None
        try:
            path.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as handle:
                temp=handle.name
                handle.write(json.dumps(results,separators=(',',':')).encode())
            os.replace(temp,path);temp=None
        except OSError:pass
        finally:
            if temp:
                try:os.unlink(temp)
                except OSError:pass


def popularity_pending(kind):
    with _cache_lock:
        entry=_cache.get(kind,{})
        return bool(entry.get('loading') and not entry.get('data'))



def popularity(kind):
    token=os.environ.get('TMDB_READ_ACCESS_TOKEN') or os.environ.get('TMDB_ACCESS_TOKEN')
    key=os.environ.get('TMDB_API_KEY')
    if kind not in _CURATED or not (token or key):return {}
    with _cache_lock:
        row=_cache.setdefault(kind,{'data':{},'until':0,'loading':False})
        if not row['loading'] and row['until']<=time.monotonic():
            row['loading']=True
            threading.Thread(target=_refresh,args=(kind,token,key),daemon=True).start()
        return row['data']

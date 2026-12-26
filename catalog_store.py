"""Disk-backed catalog prototype. No media downloads; only M3U metadata.
Integration with authentication, network fetching and clients is intentionally separate.
"""
import re
import errno
import hashlib
import json
import sqlite3
import time
import uuid
import unicodedata
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from functools import lru_cache
from urllib.parse import parse_qsl, urljoin, urlsplit
from provider_http_profiles import provider_query
from parental_categories import (adult_category, adult_metadata, generic_adult_art,
    artwork_fingerprint, artwork_values, scrub_artwork)
from catalog_limits import MAX_SEQUENCE, budget, check_limit, log_limit
from movie_details import actor_name, episode_metadata, episode_variant_priority, known_year, series_group_identity, lookup_title, text as safe_metadata_text

MAX_ITEMS = budget('MAX_ITEMS')
MAX_BYTES = budget('M3U_MAX_BYTES')
MAX_LINE = budget('M3U_MAX_LINE_BYTES')
BATCH = 5000
BATCH_TEXT_LIMIT = 8 * 1024 * 1024
PAGE_MAX = 100
KIND_EPOCH = 5
# A legacy catalogue may already hold millions of rows. Repair derived art
# with a single bounded worker if an indexed first attempt misses its deadline.
_ARTWORK_REPAIR_EXECUTOR = ThreadPoolExecutor(max_workers=1,thread_name_prefix='catalog-artwork-repair')
_ARTWORK_REPAIR_LOCK = threading.Lock()
_ARTWORK_REPAIR_PENDING = set()
_ARTWORK_REPAIR_FAILED = {}
_ARTWORK_REPAIR_LIMIT = 8
_ARTWORK_REQUEST_BUDGET = .25
_LOG = logging.getLogger(__name__)

SEARCH_DEADLINE = 4.0  # segundos; busca full-scan nunca segura a abertura
ATTR = re.compile(r"""\s*([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s,]+))""")
_DURATION = re.compile(r'#EXTINF:[+-]?\d+(?:\.\d+)?', re.I)
_BAD_URL_CHAR = re.compile(r"[\s\x00-\x1f\\]")
# Common absolute HTTP URLs have this ASCII authority grammar. Fall back to
# urllib for IPv6, IDN, unusual host labels, noncanonical ports and relative
# addresses. The fast path never guesses or rewrites an upstream locator.
_HTTP_AUTHORITY = re.compile(r'https?://([A-Za-z0-9.-]+)(?::([0-9]{1,5}))?(?=[/?#]|$)')
_DURATION_SECONDS = re.compile(r"[1-9][0-9]{0,5}")
_COMPACT_JSON = json.JSONEncoder(ensure_ascii=False,separators=(',',':')).encode
_INVISIBLE = re.compile(r'[\ufeff\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069]')
_PROVIDER_FIELDS = {
    'plot': ('plot', 'description', 'overview', 'tvg-description', 'synopsis'),
    'year': ('year', 'tvg-year', 'release-year'),
    'duration': ('duration-minutes', 'runtime', 'duration', 'tvg-duration'),
    'duration_secs': ('duration-secs', 'duration_secs'),
    'rating': ('rating', 'vote-average', 'imdb-rating'),
    'tvg-rating': ('tvg-rating',),
    'is_adult': ('is-adult','is_adult','adult','tvg-adult','adult-content'),
    'age_rating': ('age-rating','age_rating','minimum-age','minimum_age'),
    'content_rating': ('content-rating','content_rating','classificacao'),
    'genre': ('genre', 'genres', 'tvg-genre'),
    'cast': ('cast', 'actors', 'tvg-cast'),
    'director': ('director',), 'writer': ('writer', 'screenplay'),
    'original_title': ('original-title', 'original_title'),
    'release_date': ('release-date', 'release_date', 'releasedate'),
    'certification': ('certification', 'mpaa', 'parental-rating'),
    'country': ('country', 'countries'), 'production_company': ('production-company', 'studios'),
    'tagline': ('tagline',), 'seasons': ('seasons', 'number-of-seasons'),
    'series_title': ('series-title', 'series_title'),
    'series_id': ('series-id', 'series_id', 'show-id', 'show_id'),
    'season_number': ('season-number', 'season_number', 'season'),
    'episode_number': ('episode-number', 'episode_number', 'episode'),
    'episode_title': ('episode-title', 'episode_title'),
    # Sem perda dos metadados reais que listas M3U/Xtream emitem: catchup
    # do ao vivo, trailer, ids externos, idioma e qualidade. Só valores
    # textuais limitados entram; URL de catchup-source (pode carregar
    # credencial) deliberadamente não é copiada.
    'catchup': ('catchup', 'catchup-type', 'catchup_type'),
    'catchup_days': ('catchup-days', 'catchup_days', 'timeshift', 'tvg-timeshift'),
    'tvg_shift': ('tvg-shift', 'tvg_shift', 'epg-shift'),
    'youtube_trailer': ('youtube-trailer', 'youtube_trailer', 'trailer'),
    'tmdb_id': ('tmdb-id', 'tmdb_id', 'tmdb'),
    'series_tmdb_id': ('series-tmdb-id','series_tmdb_id','show-tmdb-id','show_tmdb_id'),
    'series_imdb_id': ('series-imdb-id','series_imdb_id','show-imdb-id','show_imdb_id'),
    'imdb_id': ('imdb-id', 'imdb_id', 'imdb'),
    'language': ('language', 'lang', 'tvg-language', 'audio-language'),
    'status': ('status', 'show-status'),
    'vote_count': ('vote-count', 'vote_count', 'votes'),
    'popularity': ('popularity',),
    'quality': ('quality', 'resolution', 'tvg-quality'),
    'radio': ('radio', 'tvg-radio'),
}
# One lookup per actual attribute, preserving each metadata field's alias order.
_FIELD_BY_ALIAS = {alias:(name,rank) for name,aliases in _PROVIDER_FIELDS.items()
                   for rank,alias in enumerate(aliases)}

def clean_provider_text(value):
    return value.strip() if value.isascii() else _INVISIBLE.sub('', value).strip()

def _provider_url_parts(value, source_url, limit):
    if not value or len(value)>limit or _BAD_URL_CHAR.search(value):
        return '',None
    try:
        # Absolute common-case URLs need no relative resolution or second
        # parse. Keep the exact upstream path/query in the private index.
        if source_url and not value.startswith(('http://','https://')):
            value=urljoin(source_url,value)
        if len(value)>limit:return '',None
        authority=_HTTP_AUTHORITY.match(value)
        if authority and (authority[2] is None or 0<int(authority[2])<=65535):
            # URL path is exactly the substring before the first query or
            # fragment. In the common case, avoid five urllib properties,
            # their multiple hostinfo splits, and a SplitResult allocation.
            start=authority.end();end=len(value)
            query=value.find('?',start);fragment=value.find('#',start)
            if query>=0:end=query
            if fragment>=0 and fragment<end:end=fragment
            return value,value[start:end]
        u=urlsplit(value)
        port=u.port
        if u.scheme in ('http','https') and u.hostname and not u.username and not u.password and port!=0:
            return value,u.path
    except ValueError:
        pass
    return '',None


def provider_url(value, source_url=None, *, limit=4000):
    return _provider_url_parts(clean_provider_text(value),source_url,limit)[0]


def parse_extinf(line, source_url=None, *, default_group='Sem categoria'):
    """Read metadata before the first structural (outside an attribute) comma."""
    start=_DURATION.match(line)
    pos=start.end() if start else len('#EXTINF:')
    attrs={}
    while True:
        match=ATTR.match(line,pos)
        if not match:
            break
        key,double,single,bare=match.groups()
        value=double if double is not None else single if single is not None else bare
        attrs.setdefault(key.lower(),clean_provider_text(value))
        pos=match.end()
    # Standard but unrecognized header atoms must not consume the display name.
    delim=line.find(',',pos)
    name=clean_provider_text(line[delim+1:]) if delim>=0 else ''
    name=name or attrs.get('tvg-name') or 'Sem título'
    group=attrs.get('group-title') or default_group
    posters=[]
    for key in ('tvg-logo','logo','poster','cover','stream_icon','stream-icon','cover-big','cover_big','movie-image','movie_image','tvg-poster'):
        if attrs.get(key):
            url=provider_url(attrs[key],source_url,limit=2048)
            if url and url not in posters:posters.append(url)
            if len(posters)==8:break
    logo=posters[0] if posters else ''
    fields={}
    if attrs.get('tvg-name'):fields['tvg_name']=attrs['tvg-name'][:512]
    for _key in ('tvg-type','type','content-type','catalog-type'):
        if attrs.get(_key):
            fields['catalog_type']=attrs[_key].strip().lower()[:32];break
    if len(posters)>1:fields['_provider_posters']=posters[1:]
    priorities={}
    for alias,value in attrs.items():
        target=_FIELD_BY_ALIAS.get(alias)
        if value and target:
            key,rank=target
            if rank<priorities.get(key,100):
                priorities[key]=rank
                fields[key]=value[:4000 if key=='plot' else 400]
    # Keep legacy numeric score display while treating explicit TV ratings separately.
    if 'rating' not in fields and re.fullmatch(r'(?:[0-9]|10)(?:\.\d+)?',fields.get('tvg-rating','')):
        fields['rating']=fields['tvg-rating']
    if start and 'duration' not in fields and 'duration_secs' not in fields:
        seconds=start.group(0)[len('#EXTINF:'):]
        if _DURATION_SECONDS.fullmatch(seconds):
            fields['duration_secs']=seconds
    for alias in ('backdrop','backdrop_path','backdrop-path','fanart','tvg-backdrop','tvg-fanart','background'):
        if attrs.get(alias):
            backdrop=provider_url(attrs[alias],source_url,limit=2048)
            if backdrop:
                fields['backdrop']=backdrop
                break
    for field,aliases in (
        ('series_poster',('series-poster','series_poster','series-cover','series_cover','series-logo','series_logo','show-poster','show_poster')),
        ('series_backdrop',('series-backdrop','series_backdrop','series-backdrop-path','series_backdrop_path','show-backdrop','show_backdrop'))):
        for alias in aliases:
            if alias not in attrs:continue
            art=provider_url(attrs[alias],source_url,limit=2048)
            if art:
                fields[field]=art
                break
    return name,group,logo,next((attrs[k] for k in ('tvg-id','epg-id','epg-channel-id','xmltv-id','tvg_id','epg_channel_id') if attrs.get(k)),''),fields

HLS = re.compile(r'^#EXT-X-(?:TARGETDURATION|MEDIA-SEQUENCE|STREAM-INF|PLAYLIST-TYPE|ENDLIST)')
def playlist_revision_hash(owner,revision):
    if not revision:return None
    kinds=('whovision/catalog/v1',owner,revision)
    return hashlib.sha256(json.dumps(kinds,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def catalog_category_key(owner,revision,kind,raw):
    identity=('whovision/category/v1',owner,revision,kind,raw)
    return 'cat:'+hashlib.sha256(json.dumps(identity,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def normalize(s):
    if s.isascii():return s.lower()
    return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c))

# Use ASCII boundaries after normalizing; Unicode punctuation separates provider labels.
_CHANNEL_GROUP = re.compile(
    r'(?<![a-z0-9])(?:canal|canais|24[ ._-]*h(?:oras?)?|ao[ ._-]+vivo|abert[oa]s?|'
    r'esportes?|sports?|noticias?|news|variedades)(?![a-z0-9])')
_TV_GROUP = re.compile(r'(?:^|[|:/;•·])\s*(?:(?:br|pt)[ ._\-]+)?tv(?![a-z0-9])')
_EPISODE = re.compile(r'(?<![a-z0-9])(?:[st][0-9]{1,3}[ ._-]*[ex][0-9]{1,6}|[0-9]{1,3}x[0-9]{1,6})(?![a-z0-9])', re.I)
_SERIES_GROUP = re.compile(r'(?<![a-z0-9])(?:series?|seriados?|episodios?|temporadas?)(?![a-z0-9])')
_VIDEO_FILE = re.compile(r'\.(?:mp4|mkv|avi|mov|webm|m4v|mpg|mpeg|wmv|flv)$', re.I)
_VOD_PATH = re.compile(r'/(?:vod|movies?|filmes?|series?|seriados?)/')
_CHANNEL_NAME_PUNCT = re.compile(r'[\[\]()|]+')
_CHANNEL_NAME = re.compile(
    r'(?:(?:br|pt)[ ._:\-]+)?(?:amc|film[ +&]+arts|megapix|telecine(?:[ ._\-]+(?:action|cult|fun|pipoca|premium|touch))?|'
    r'hbo(?:[ ._\-]+(?:[2-9]|family|plus|pop|signature|xtreme|mundi))?)'
    r'(?:[ ._\-]+(?:sd|hd|fhd|uhd|4k|1080p|720p|60fps|ao[ ._\-]+vivo))*')


@lru_cache(maxsize=2048)
def channel_group(group):
    label=normalize(group)
    return bool(_CHANNEL_GROUP.search(label) or _TV_GROUP.search(label))


def classify(group, name, url):
    """Only structural playback evidence may promote an M3U entry to VOD."""
    try:
        parsed=urlsplit(url)
        if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
            return 'live'
        _=parsed.port
        path=parsed.path.lower()
    except ValueError:
        # A previously persisted malformed row must never reindex as movie
        # or abort the rest of the catalog's classification.
        return 'live'
    return _classify_path(group,name,normalize(name),path)


def _classify_path(group,name,search,path):
    if channel_group(group) or '/live/' in path:
        return 'live'
    # Even an apparently VOD URL is not evidence for a branded linear channel.
    if _CHANNEL_NAME.fullmatch(_CHANNEL_NAME_PUNCT.sub(' ',search).strip()):
        return 'live'
    if '/series/' in path or '/serie/' in path or '/seriados/' in path:
        return 'series'
    if '/movie/' in path or '/movies/' in path or '/vod/' in path or '/filme/' in path or '/filmes/' in path:
        return 'movie'
    # Bare TS is commonly linear even when the provider embeds the current
    # programme's episode in the channel title. Require an episode locator
    # or an explicit series group before promoting such a title to VOD.
    if _EPISODE.search(path) or (_EPISODE.search(name) and
            (not path.endswith('.ts') or _SERIES_GROUP.search(normalize(group)))):
        return 'series'
    if _VIDEO_FILE.search(path):
        return 'movie'
    return 'live'


def _episode_identity(name,fields):
    title,season,number,label=episode_metadata(name,fields)
    title,year=_episode_title_year(title or name,fields)
    return title,year,season,number,label


def _episode_title_year(title,fields):
    year=known_year(dict(fields,name=title))
    if year:
        title=re.sub(r'(?:\s*[\[(]'+year+r'[\])]|\s+[-|]\s*'+year+r')$','',title)
    return title,year


class CatalogReuseUnavailable(ValueError):
    """A donor revision stopped being published before cloning finished."""


class CatalogIntegrityError(ValueError):
    def __init__(self,received,accepted,rejected):
        self.received=received;self.accepted=accepted;self.rejected=rejected
        super().__init__(f'Catálogo incompleto: {received} entradas, {accepted} válidas, {rejected} rejeitadas. A versão anterior foi preservada.')

_SEPARATOR = re.compile(r'[\W_]*(?:(?:separador|aviso|divider)[\W_]*)?',re.I)

def _empty_catalog_marker(info):
    # Deliberately conservative: a legitimate title with any valid stream is
    # always retained. Only obvious visual separators / bare notice labels
    # without a valid locator may be skipped without rejecting the update.
    return not info[3] and not info[2] and (
        info[0]=='Sem título' or _SEPARATOR.fullmatch(info[0]) is not None)


def xtream_xmltv_source(source_url):
    """EPG of the registered list itself: an Xtream get.php M3U without a
    header guide still publishes xmltv.php on the same account. Only the
    user's own registered credentials are reused; nothing is invented."""
    if not isinstance(source_url,str) or len(source_url)>4096:return ''
    try:
        u=urlsplit(source_url)
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password:
            return ''
        if not u.path.lower().endswith('/get.php'):return ''
        params=dict(parse_qsl(u.query,keep_blank_values=True))
        auth={k:params.get(k,'') for k in ('username','password')}
        if not all(auth.values()) or any(len(v)>512 for v in auth.values()):return ''
        return u._replace(path=u.path[:-len('get.php')]+'xmltv.php',
                          query=provider_query(auth),fragment='').geturl()
    except ValueError:
        return ''


def m3u_epg_sources(header, source_url=None):
    urls=[]
    # Nonstandard standalone header flags do not hide a later valid guide
    # attribute. The tokenizer skips complete quoted values intact.
    for match in ATTR.finditer(header,len('#EXTM3U')):
        key,double,single,bare=match.groups()
        if key.lower() not in ('url-tvg','x-tvg-url','tvg-url','epg-url','xmltv-url','url-epg','x-epg-url'):continue
        value=next(x for x in (double,single,bare) if x is not None)
        for raw in re.split(r',|;(?=\s*(?:https?://|/|\.))',value,flags=re.I):
            url=provider_url(raw,source_url)
            if url and url not in urls:urls.append(url)
            if len(urls)>=8:break
        if len(urls)>=8:break
    derived=xtream_xmltv_source(source_url)
    if derived and derived not in urls and len(urls)<9:urls.append(derived)
    return urls


def iter_m3u(stream, max_bytes=None, max_items=None, *, source_url=None, provider_metadata=False, epg_sources=None):
    """Read each entry exactly once; never silently drop a playable stream."""
    total=0; count=0; received=0; rejected=0; skipped=0; info=None; extgrp=''
    max_bytes=budget('M3U_MAX_BYTES') if max_bytes is None else max_bytes
    max_items=budget('MAX_ITEMS') if max_items is None else max_items
    max_line=budget('M3U_MAX_LINE_BYTES')
    readline=stream.readline
    overlong_logged=False
    def check_line(size):
        # Linha gigante isolada vira descarte da entrada (sentinela abaixo),
        # não derruba a lista; o limite total de bytes continua fatal.
        if total>max_bytes:check_limit('m3u_bytes',total,max_bytes,'bytes',stage='m3u')
    def note_overlong(size):
        nonlocal overlong_logged
        if not overlong_logged:
            overlong_logged=True
            log_limit('m3u_line_bytes',size,max_line,'bytes',stage='m3u')

    @lru_cache(maxsize=2048)
    def series_identity(title,year):
        # A playlist may contain thousands of episodes of one show. Preserve
        # exact year/title rules and cache just their repeated normalization
        # within this import, never URLs or a reference to the full catalog.
        title,year=_episode_title_year(title,{'year':year})
        return title,year,actor_name(title)
    # Provedores reais entregam UTF-8, latin-1/cp1252 e UTF-16 (com ou sem
    # BOM). Nenhuma dessas codificações pode derrubar a importação inteira;
    # a completude continua provada pelo enquadramento HTTP/gzip e pelos
    # limites de bytes/linha, não pela decodificação estrita.
    def decode_line(raw):
        try:
            return raw.decode('utf-8')
        except UnicodeDecodeError:
            try:
                return raw.decode('cp1252')
            except UnicodeDecodeError:
                return raw.decode('latin-1')
    def physical_lines():
        nonlocal total
        first=readline(max_line+1)
        if not first:
            return
        total+=len(first);check_line(len(first))
        utf16=None
        if first[:2] in (b'\xff\xfe',b'\xfe\xff'):
            utf16='utf-16'
        elif first[:4] in (b'#\x00E\x00',b'\x00#\x00E'):
            utf16='utf-16-le' if first[:1]==b'#' else 'utf-16-be'
        if utf16 is None:
            chunk=first
            while chunk:
                if len(chunk)>max_line and not chunk.endswith(b'\n'):
                    # Drena o resto da linha física sem guardá-la; a entrada
                    # é rejeitada/contada, o restante da lista publica.
                    note_overlong(len(chunk))
                    while chunk and not chunk.endswith(b'\n'):
                        chunk=readline(max_line+1)
                        total+=len(chunk);check_line(len(chunk))
                    yield '\x00OVERLONG\n'
                else:
                    yield decode_line(chunk)
                chunk=readline(max_line+1)
                total+=len(chunk);check_line(len(chunk))
            return
        import codecs
        decoder=codecs.getincrementaldecoder(utf16)()
        buffer=decoder.decode(first)
        eof=False
        while True:
            while '\n' not in buffer and not eof:
                raw=readline(max_line+1)
                if not raw:
                    eof=True
                    buffer+=decoder.decode(b'',final=True)
                else:
                    total+=len(raw);check_line(len(raw))
                    buffer+=decoder.decode(raw)
                if len(buffer)>max_line+1 and '\n' not in buffer:
                    note_overlong(len(buffer))
                    buffer=''
                    while not eof and '\n' not in buffer:
                        raw=readline(max_line+1)
                        if not raw:
                            eof=True;buffer+=decoder.decode(b'',final=True)
                        else:
                            total+=len(raw);check_line(len(raw))
                            buffer=decoder.decode(raw)
                    buffer=buffer.split('\n',1)[1] if '\n' in buffer else ''
                    yield '\x00OVERLONG\n'
            if '\n' in buffer:
                line,buffer=buffer.split('\n',1)
                yield line+'\n'
            elif buffer:
                yield buffer
                return
            else:
                return
    lines=physical_lines()
    header=''
    for _ in range(17):
        header=clean_provider_text(next(lines,''))
        if header:break
    if not header:
        raise ValueError('Catálogo vazio ou inválido')
    if not re.match(r'^#EXTM3U(?:\s|$)',header,re.I):
        raise ValueError('Catálogo M3U inválido')
    header='#EXTM3U'+header[len('#EXTM3U'):]
    if epg_sources is not None:epg_sources(m3u_epg_sources(header,source_url))
    for raw_line in lines:
        if raw_line=='\x00OVERLONG\n' or len(raw_line)>max_line+1:
            if info is not None:
                if _empty_catalog_marker(info):skipped+=1
                else:rejected+=1
                info=None
            else:
                received+=1;rejected+=1
                if received>max_items:
                    check_limit('m3u_items',received,max_items,'entries',stage='m3u',
                                message='Catálogo excede o limite integral de entradas')
            continue
        line=clean_provider_text(raw_line)
        if line.startswith('#'):
            if line[:8].upper()=='#EXTINF:':
                if info is not None:
                    if _empty_catalog_marker(info):skipped+=1
                    else:rejected+=1
                received+=1
                if received>max_items:
                    check_limit('m3u_items',received,max_items,'entries',stage='m3u',
                                message='Catálogo excede o limite integral de entradas')
                info=parse_extinf(line,source_url,default_group=None)
                extgrp=''
            elif info is not None and line[:8].upper()=='#EXTGRP:':
                extgrp=extgrp or line[len('#EXTGRP:'):].strip()
            elif line[:7].upper()=='#EXT-X-' and HLS.match(line.upper()):
                raise ValueError('Envie o catálogo, não um manifesto HLS individual')
        elif line:
            if info is None:
                received+=1;rejected+=1
                if received>max_items:
                    check_limit('m3u_items',received,max_items,'entries',stage='m3u',
                                message='Catálogo excede o limite integral de entradas')
                continue
            url,path=_provider_url_parts(line,source_url,max_line)
            if url:
                count+=1
                name,group,logo,tvg,fields=info
                group=group or extgrp or 'Sem categoria'
                search=normalize(name)
                kind=_classify_path(group,name,search,path.lower())
                if kind=='live' and not channel_group(group) and '/live/' not in path.lower() \
                        and not _CHANNEL_NAME.fullmatch(_CHANNEL_NAME_PUNCT.sub(' ',search).strip()):
                    # Evidência estrutural do próprio item: tipo declarado ou
                    # duração positiva (ao vivo usa -1). Sem isso, VOD em .ts
                    # caía em live e esvaziava o Top 10 real.
                    declared=fields.get('catalog_type','')
                    if declared in ('movie','vod','film','filme','filmes'):
                        kind='movie'
                    elif declared in ('series','serie','série','show','tvshow','tv-show'):
                        kind='series'
                    elif fields.get('duration_secs'):
                        kind='series' if _EPISODE.search(name) else 'movie'
                if kind!='series' and (fields.get('series_title') or (_SERIES_GROUP.search(normalize(group)) and _EPISODE.search(fields.get('tvg_name','')))):
                    if not channel_group(group) and '/live/' not in path.lower() and '/movie/' not in path.lower() and all(v is not None for v in episode_metadata(name,fields)[1:3]):
                        kind='series'
                if provider_metadata and kind=='series':
                    series,season,episode,label=episode_metadata(name,fields)
                    if episode is not None:
                        title=series or name
                        if len(title)<=512:
                            series,year,key=series_identity(title,fields.get('year',''))
                        else:
                            series,year=_episode_title_year(title,fields);key=actor_name(series)
                        fields=dict(fields,series_title=series,episode_number=episode,
                                    episode_title=label,series_key=key)
                        if season is not None:fields['season_number']=season
                        if year:fields['year']=year
                item=(count,kind,group,name,search,logo,tvg,url)
                yield (*item,fields) if provider_metadata else item
            elif _empty_catalog_marker(info):skipped+=1
            else:rejected+=1
            info=None
    if info is not None:
        if _empty_catalog_marker(info):skipped+=1
        else:rejected+=1
    # Um item inválido isolado é descartado; rejeição em massa continua
    # sendo catálogo incompleto e preserva a versão anterior.
    tolerated=bool(rejected and count and rejected<=max(2,received//200))
    if (rejected and not tolerated) or received!=count+skipped+rejected:
        raise CatalogIntegrityError(received-skipped,count,rejected)
    if not count:raise ValueError('Catálogo vazio ou inválido')


def catalog_storage_error(error):
    """Distinguish real disk exhaustion from invalid or incomplete providers."""
    if isinstance(error, sqlite3.Error):
        code = getattr(error, 'sqlite_errorcode', None)
        if isinstance(code, int):
            return (code & 0xff) == sqlite3.SQLITE_FULL
        return str(error).strip().lower() == 'database or disk is full'
    return isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT)


# Sparse provider-declared classification index: only rows carrying a known
# certificate or explicit adult field are considered. Generic star ratings
# never qualify. The SQL predicate is shared verbatim with the partial index.
_ADULT_META_COLUMNS=('is_adult','age_rating','content_rating','tvg-rating','certification')
_ADULT_META_CANDIDATE=' OR '.join("json_type(info,'$."+('"' + field + '"' if '-' in field else field)+"') IS NOT NULL" for field in _ADULT_META_COLUMNS)

def _adult_meta_json(info):
    try:return int(adult_metadata(json.loads(info)))
    except (TypeError,ValueError):return 0

def _family_metadata(alias):
    return ("NOT EXISTS (SELECT 1 FROM catalog_provider_metadata INDEXED BY cat_provider_age "
            "WHERE version="+alias+".version AND seq="+alias+".seq AND ("+_ADULT_META_CANDIDATE+") AND wv_adult_metadata(info))")

class CatalogStore:
    def __init__(self, path):
        self.path=str(path)
        self.series_budget_guard=None
        with self.connect() as db:
            # V3 has not been deployed; reject an incompatible experimental DB rather than overwrite it.
            cols={r['name'] for r in db.execute('PRAGMA table_info(catalog_versions)')}
            if cols and ('storage_id' not in cols or 'scope_id' not in cols):
                raise RuntimeError('Banco V3 experimental antigo: migração offline necessária')
            itemcols={r['name'] for r in db.execute('PRAGMA table_info(catalog_items)')}
            if itemcols and not {'meta_id','url_prefix_id'}.issubset(itemcols):
                raise RuntimeError('Banco V3 experimental anterior: migração offline necessária')
            db.execute('PRAGMA auto_vacuum=INCREMENTAL')
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript("""
                CREATE TABLE IF NOT EXISTS catalog_versions (
                    storage_id INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, owner TEXT NOT NULL, created INTEGER NOT NULL,
                    scope_id INTEGER NOT NULL REFERENCES metadata_scopes(id),
                    count INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL, kind_epoch INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS catalog_active (
                    owner TEXT PRIMARY KEY, version INTEGER NOT NULL REFERENCES catalog_versions(storage_id)
                );
                CREATE TABLE IF NOT EXISTS metadata_scopes (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS shared_metadata (
                    id INTEGER PRIMARY KEY, scope INTEGER NOT NULL REFERENCES metadata_scopes(id),
                    fingerprint BLOB NOT NULL,
                    kind TEXT NOT NULL, category TEXT NOT NULL, name TEXT NOT NULL,
                    search_name TEXT NOT NULL, logo TEXT NOT NULL, tvg_id TEXT NOT NULL,
                    UNIQUE(scope,fingerprint)
                );
                CREATE INDEX IF NOT EXISTS shared_search ON shared_metadata(scope,search_name,id);
                CREATE TABLE IF NOT EXISTS private_url_prefixes (
                    id INTEGER PRIMARY KEY, version INTEGER NOT NULL REFERENCES catalog_versions(storage_id) ON DELETE CASCADE,
                    prefix TEXT NOT NULL, UNIQUE(version,prefix)
                );
                CREATE TABLE IF NOT EXISTS catalog_items (
                    version INTEGER NOT NULL REFERENCES catalog_versions(storage_id) ON DELETE CASCADE,
                    seq INTEGER NOT NULL, meta_id INTEGER NOT NULL REFERENCES shared_metadata(id),
                    kind TEXT NOT NULL, category TEXT NOT NULL, private_logo TEXT NOT NULL,
                    url TEXT NOT NULL, url_prefix_id INTEGER REFERENCES private_url_prefixes(id),
                    PRIMARY KEY(version,seq)
                ) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS catalog_provider_metadata (
                    version INTEGER NOT NULL, seq INTEGER NOT NULL, info TEXT NOT NULL,
                    PRIMARY KEY(version,seq),
                    FOREIGN KEY(version,seq) REFERENCES catalog_items(version,seq) ON DELETE CASCADE
                ) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS cat_episode_series
                    ON catalog_provider_metadata(version,json_extract(info,'$.series_key'))
                    WHERE json_valid(info) AND json_extract(info,'$.series_key') IS NOT NULL;
                CREATE INDEX IF NOT EXISTS cat_episode_provider_series
                    ON catalog_provider_metadata(version,json_extract(info,'$.series_id'))
                    WHERE json_valid(info) AND json_extract(info,'$.series_id') IS NOT NULL;
                CREATE TABLE IF NOT EXISTS catalog_series_cards (
                    version INTEGER NOT NULL REFERENCES catalog_versions(storage_id) ON DELETE CASCADE,
                    seq INTEGER NOT NULL, category TEXT NOT NULL, identity TEXT NOT NULL,
                    title TEXT NOT NULL, year TEXT NOT NULL, poster TEXT NOT NULL, backdrop TEXT NOT NULL,
                    PRIMARY KEY(version,seq),
                    FOREIGN KEY(version,seq) REFERENCES catalog_items(version,seq) ON DELETE CASCADE
                ) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS cat_series_card_category ON catalog_series_cards(version,category,seq);
                CREATE INDEX IF NOT EXISTS cat_series_card_identity ON catalog_series_cards(version,identity,seq);
                CREATE TABLE IF NOT EXISTS catalog_series_ready (
                    version INTEGER PRIMARY KEY REFERENCES catalog_versions(storage_id) ON DELETE CASCADE
                ) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS catalog_adult_artwork (
                    version INTEGER NOT NULL REFERENCES catalog_versions(storage_id) ON DELETE CASCADE,
                    fingerprint BLOB NOT NULL,
                    PRIMARY KEY(version,fingerprint)
                ) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS catalog_artwork_ready (
                    version INTEGER PRIMARY KEY REFERENCES catalog_versions(storage_id) ON DELETE CASCADE
                ) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS cat_kind ON catalog_items(version,kind,seq);
                CREATE INDEX IF NOT EXISTS cat_group ON catalog_items(version,kind,category,seq);
                CREATE INDEX IF NOT EXISTS cat_meta ON catalog_items(meta_id,version,seq);
                CREATE TABLE IF NOT EXISTS catalog_groups (
                    version INTEGER NOT NULL REFERENCES catalog_versions(storage_id) ON DELETE CASCADE,
                    kind TEXT NOT NULL, category TEXT NOT NULL, count INTEGER NOT NULL,
                    PRIMARY KEY(version,kind,category)
                ) WITHOUT ROWID;
            """)
        with self.connect() as db:
            from vod_grouped_index import schema
            schema(db)
        with self.connect() as db:
            db.execute('CREATE INDEX IF NOT EXISTS cat_provider_age ON catalog_provider_metadata(version,seq) WHERE '+_ADULT_META_CANDIDATE)
        if 'kind_epoch' not in cols:
            # The bootstrap schema handles new databases. Serialize upgrades of
            # an existing database in case two container starts overlap.
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if 'kind_epoch' not in {r['name'] for r in db.execute('PRAGMA table_info(catalog_versions)')}:
                    db.execute('ALTER TABLE catalog_versions ADD COLUMN kind_epoch INTEGER NOT NULL DEFAULT 0')

    def _reindex_if_needed(self, db, owner):
        """Repair existing M3U classifications before serving any indexed result.

        Scope to the requesting owner's active version. One atomic update keeps
        group totals and membership indexes in sync without reimporting URLs,
        changing the revision or invalidating playback/history identifiers.
        """
        sql="""SELECT v.storage_id,v.kind_epoch FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version
            WHERE a.owner=? AND v.kind_epoch<?"""
        params=(owner,KIND_EPOCH)
        if db.execute(sql,params).fetchone() is None:
            return
        db.create_function('wv_m3u_kind',3,classify,deterministic=True)
        db.create_function('wv_long_coordinate',1,lambda name: int((episode_metadata(name)[2] or 0)>=1000),deterministic=True)
        with db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute(sql,params).fetchone()
            if row is None:
                return
            key=row['storage_id']
            # A fresh temporary table only holds differences, not a copy of
            # the catalog. Reindexing does not load a full catalog into Python or log playback URLs.
            db.execute('CREATE TEMP TABLE wv_kind_changes(seq INTEGER PRIMARY KEY,kind TEXT NOT NULL)')
            db.execute("""INSERT INTO wv_kind_changes
                SELECT seq,new_kind FROM (SELECT i.seq,i.kind,
                    wv_m3u_kind(i.category,m.name,COALESCE(p.prefix,'')||i.url) AS new_kind
                  FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id
                  LEFT JOIN private_url_prefixes p ON p.id=i.url_prefix_id AND p.version=i.version
                  WHERE i.version=? AND (?<4 OR (i.kind<>'series' AND wv_long_coordinate(m.name)))) WHERE new_kind<>kind""",(key,row['kind_epoch']))
            changed=db.execute('SELECT changes()').fetchone()[0]
            # Epoch 2: agrupamento de séries reconhece episódio explícito
            # sem temporada declarada; cards antigos (episódios soltos no
            # MSX) são reconstruídos uma vez, sem mudar revisão/IDs.
            db.execute('DELETE FROM catalog_series_cards WHERE version=?',(key,))
            db.execute('DELETE FROM catalog_series_ready WHERE version=?',(key,))
            db.execute('DELETE FROM catalog_vod_group_ready WHERE version=?',(key,))
            db.execute('DELETE FROM catalog_vod_group_members WHERE version=?',(key,))
            if changed:
                db.execute("""UPDATE catalog_items SET kind=(SELECT kind FROM wv_kind_changes WHERE seq=catalog_items.seq)
                    WHERE version=? AND seq IN (SELECT seq FROM wv_kind_changes)""",(key,))
                db.execute('DELETE FROM catalog_series_cards WHERE version=?',(key,))
                db.execute('DELETE FROM catalog_series_ready WHERE version=?',(key,))
                db.execute('DELETE FROM catalog_vod_group_ready WHERE version=?',(key,))
                db.execute('DELETE FROM catalog_vod_group_members WHERE version=?',(key,))
                db.execute('DELETE FROM catalog_groups WHERE version=?',(key,))
                db.execute("""INSERT INTO catalog_groups(version,kind,category,count)
                    SELECT version,kind,category,COUNT(*) FROM catalog_items WHERE version=? GROUP BY kind,category""",(key,))
            # Repair only missing long-episode memberships for existing rows,
            # preserving source fields, exact sequence, and the published revision.
            def repair_episode(name,raw):
                fields=json.loads(raw) if raw else {}
                title,season,episode,label=episode_metadata(name,fields)
                if episode is None or episode<1000 or fields.get('series_key'):return None
                title,year=_episode_title_year(title or name,fields);key=actor_name(title)
                updated=dict(fields,series_title=title,episode_number=episode,episode_title=label,series_key=key)
                if season is not None:updated['season_number']=season
                if year:updated['year']=year
                return _COMPACT_JSON(updated)
            db.create_function('wv_long_episode',2,repair_episode,deterministic=True)
            db.execute("""INSERT INTO catalog_provider_metadata(version,seq,info)
                SELECT version,seq,meta FROM (SELECT i.version,i.seq,wv_long_episode(m.name,p.info) AS meta
                    FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id
                    LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq
                    WHERE i.version=? AND i.kind='series'
                      AND (p.info IS NULL OR json_extract(p.info,'$.series_key') IS NULL))
                WHERE meta IS NOT NULL ON CONFLICT(version,seq) DO UPDATE SET info=excluded.info""",(key,))
            db.execute('DROP TABLE wv_kind_changes')
            db.execute('UPDATE catalog_versions SET kind_epoch=? WHERE storage_id=?',(KIND_EPOCH,key))

    @staticmethod
    def _series_fields(name, raw, seq):
        fields=json.loads(raw) if raw else {}
        title,year,season,episode,_=_episode_identity(name,fields)
        declared=fields.get('series_id')
        if declared:
            identity='id:'+str(declared)
        elif episode is not None and title:
            grouped=series_group_identity(name,fields)
            identity='title:'+(grouped[0] if grouped else actor_name(title)+'|'+(year or ''))
        else:
            # A series URL with no explicit episode is not evidence that
            # two similar-looking records are the same programme.
            identity='seq:'+str(seq)
        return _COMPACT_JSON([identity,title or name,year or '',season,episode])

    @staticmethod
    def _adult_art_rows(db,version):
        # Category membership is already indexed. Seek only labelled groups,
        # not every family episode's JSON. The age index uses the exact same
        # canonical provider fields used by the M3U parser/parental filter.
        if db.execute('SELECT 1 FROM catalog_groups WHERE version=? LIMIT 1',(version,)).fetchone():
            groups=db.execute('SELECT kind,category FROM catalog_groups WHERE version=?',(version,))
        else:
            # Donor copy before group totals are copied (staging only).
            groups=db.execute('SELECT DISTINCT kind,category FROM catalog_items INDEXED BY cat_group WHERE version=?',(version,))
        for group in groups:
            if not adult_category(group['category']):continue
            yield from db.execute("""SELECT m.logo,i.private_logo,p.info
                FROM catalog_items i INDEXED BY cat_group CROSS JOIN shared_metadata m ON m.id=i.meta_id
                LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq
                WHERE i.version=? AND i.kind=? AND i.category=?""",(version,group['kind'],group['category']))
        yield from db.execute("""SELECT m.logo,i.private_logo,p.info
            FROM catalog_provider_metadata p INDEXED BY cat_provider_age
            CROSS JOIN catalog_items i ON i.version=p.version AND i.seq=p.seq
            CROSS JOIN shared_metadata m ON m.id=i.meta_id
            WHERE p.version=? AND ("""+_ADULT_META_CANDIDATE+""")
                AND wv_adult_metadata(p.info) AND NOT wv_adult_category(i.category)""",(version,))

    @classmethod
    def _build_artwork_guard(cls,db,version):
        """Index artwork from explicitly adult entries in this exact revision."""
        if db.execute('SELECT 1 FROM catalog_artwork_ready WHERE version=?',(version,)).fetchone():return
        db.execute('DELETE FROM catalog_adult_artwork WHERE version=?',(version,))
        batch=[]
        for raw in cls._adult_art_rows(db,version):
            source={'logo':raw['logo'],'_relay_logo':raw['private_logo'],
                    '_provider_metadata':json.loads(raw['info']) if raw['info'] else {}}
            for url in artwork_values(source):
                fingerprint=artwork_fingerprint(url)
                if fingerprint is not None:batch.append((version,fingerprint))
                if len(batch)>=1000:
                    db.executemany('INSERT OR IGNORE INTO catalog_adult_artwork VALUES (?,?)',batch)
                    batch=[]
        if batch:db.executemany('INSERT OR IGNORE INTO catalog_adult_artwork VALUES (?,?)',batch)
        # An already grouped catalogue has exact membership/sequence IDs.
        # Repair only its derived art columns; a 330k-episode GROUP BY just
        # to quarantine one cover is unnecessary. New imports rank clean
        # candidates directly in _build_series_cards below.
        if db.execute('SELECT 1 FROM catalog_series_ready WHERE version=?',(version,)).fetchone():
            for field in ('poster','backdrop'):
                db.execute(f"""UPDATE catalog_series_cards AS c SET {field}=''
                  WHERE c.version=?1 AND c.{field}<>'' AND (
                    wv_generic_adult_art(c.{field}) OR (
                    NOT wv_adult_category(c.category) AND """+_family_metadata('c')+f""" AND EXISTS(
                    SELECT 1 FROM catalog_adult_artwork bad
                    WHERE bad.version=?1 AND bad.fingerprint=wv_artwork_fingerprint(c.{field}))))""",(version,))
            cls._recover_series_art(db,version)
        db.execute('INSERT INTO catalog_artwork_ready VALUES (?)',(version,))

    def _queue_artwork_repair(self,owner,revision):
        key=(self.path,owner,revision)
        with _ARTWORK_REPAIR_LOCK:
            if (key in _ARTWORK_REPAIR_PENDING or len(_ARTWORK_REPAIR_PENDING)>=_ARTWORK_REPAIR_LIMIT
                    or _ARTWORK_REPAIR_FAILED.get(key,0)>time.monotonic()):return
            _ARTWORK_REPAIR_PENDING.add(key)
        def repair():
            try:
                with self.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    active=self._active(db,owner)
                    if not active or active['id']!=revision:return
                    guard=self.series_budget_guard
                    if guard:guard(db=db)
                    self._build_artwork_guard(db,active['storage_id'])
                    if guard:guard(db=db)
            except Exception as error:
                _LOG.warning('Catalogue artwork repair failed: %s',type(error).__name__)
                with _ARTWORK_REPAIR_LOCK:
                    if len(_ARTWORK_REPAIR_FAILED)>=64:_ARTWORK_REPAIR_FAILED.pop(next(iter(_ARTWORK_REPAIR_FAILED)))
                    _ARTWORK_REPAIR_FAILED[key]=time.monotonic()+10
            finally:
                with _ARTWORK_REPAIR_LOCK:_ARTWORK_REPAIR_PENDING.discard(key)
        _ARTWORK_REPAIR_EXECUTOR.submit(repair)

    def _ensure_artwork_guard(self,db,owner):
        active=self._active(db,owner)
        if not active or db.execute('SELECT 1 FROM catalog_artwork_ready WHERE version=?',(active['storage_id'],)).fetchone():return
        revision=active['id']
        # Optimistic first attempt for ordinary sparse adult metadata, but
        # never let a huge or contended catalogue block the HTTP reader.
        key=(self.path,owner,revision)
        with _ARTWORK_REPAIR_LOCK:
            if key in _ARTWORK_REPAIR_PENDING or _ARTWORK_REPAIR_FAILED.get(key,0)>time.monotonic():return
        previous_timeout=db.execute('PRAGMA busy_timeout').fetchone()[0]
        deadline=time.monotonic()+_ARTWORK_REQUEST_BUDGET
        db.execute('PRAGMA busy_timeout=50')
        db.set_progress_handler(lambda:int(time.monotonic()>=deadline),500)
        try:
            with db:
                db.execute('BEGIN IMMEDIATE')
                current=self._active(db,owner)
                if current and current['id']==revision:self._build_artwork_guard(db,current['storage_id'])
        except sqlite3.OperationalError as error:
            if not catalog_storage_error(error) and not any(word in str(error).lower() for word in ('interrupt','busy','locked')):raise
            self._queue_artwork_repair(owner,revision)
        finally:
            db.set_progress_handler(None,0)
            db.execute('PRAGMA busy_timeout='+str(previous_timeout))

    @staticmethod
    def _scrub_artwork_rows(db,storage,rows):
        """Never expose art shared with adult entries on unrelated VOD rows."""
        family=[r for r in rows if r.get('kind') in ('movie','series','episode') and not
                (r.get('adult') or adult_category(r.get('category_name') or r.get('category','')) or
                 adult_metadata(r) or adult_metadata(r.get('_provider_metadata')))]
        if family and not db.execute('SELECT 1 FROM catalog_artwork_ready WHERE version=?',(storage,)).fetchone():
            for row in family:
                scrub_artwork(row,lambda url:True)
                row['_artwork_guard_pending']=True
            return
        keys=list(dict.fromkeys(f for row in family for url in artwork_values(row)
                                if (f:=artwork_fingerprint(url)) is not None))
        quarantined=set()
        for start in range(0,len(keys),400):
            group=keys[start:start+400]
            marks=','.join('?' for _ in group)
            quarantined.update(r[0] for r in db.execute(
                'SELECT fingerprint FROM catalog_adult_artwork WHERE version=? AND fingerprint IN ('+marks+')',
                (storage,*group)))
        for row in family:
            scrub_artwork(row,lambda url:generic_adult_art(url) or artwork_fingerprint(url) in quarantined)

    @classmethod
    def _build_series_cards(cls,db,version):
        # Derived browsing index, never a replacement for playback membership.
        # Build in SQLite once, not in Python RAM or on every request.
        cls._build_artwork_guard(db,version)
        if db.execute('SELECT 1 FROM catalog_series_ready WHERE version=?',(version,)).fetchone():return
        db.create_function('wv_series_fields',3,cls._series_fields,deterministic=True)
        db.execute('''WITH
            source AS MATERIALIZED (
                SELECT i.seq,i.category,p.info AS info,m.name,
                       COALESCE(NULLIF(i.private_logo,''),m.logo,'') AS logo,
                       CASE WHEN json_extract(p.info,'$.series_key') IS NOT NULL THEN
                           json_array(CASE WHEN json_extract(p.info,'$.series_id') IS NOT NULL
                             THEN 'id:'||json_extract(p.info,'$.series_id')
                             ELSE 'title:'||json_extract(p.info,'$.series_key')||'|'||COALESCE(json_extract(p.info,'$.year'),'') END,
                             json_extract(p.info,'$.series_title'),COALESCE(json_extract(p.info,'$.year'),''),
                             json_extract(p.info,'$.season_number'),json_extract(p.info,'$.episode_number'))
                         ELSE wv_series_fields(m.name,p.info,i.seq) END AS grouping
                FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id
                LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq
                WHERE i.version=? AND i.kind='series'
            ),
            members AS MATERIALIZED (
                SELECT seq,category,json_extract(grouping,'$[0]') AS identity,
                  COALESCE(NULLIF(json_extract(grouping,'$[1]'),''),name) AS title,
                  json_extract(grouping,'$[2]') AS year,
                  json_extract(grouping,'$[3]') AS season,json_extract(grouping,'$[4]') AS episode,
                  logo,COALESCE(json_extract(info,'$.series_poster'),'') AS explicit_logo,
                  COALESCE(json_extract(info,'$.series_backdrop'),'') AS explicit_backdrop,
                  COALESCE(json_extract(info,'$.backdrop'),'') AS backdrop,
                  (wv_adult_category(category) OR wv_adult_metadata(info)) AS adult
                FROM source
            ),
            cleaned AS MATERIALIZED (
                SELECT seq,category,identity,title,year,season,episode,adult,
                    CASE WHEN wv_generic_adult_art(logo) OR (NOT adult AND EXISTS(
                        SELECT 1 FROM catalog_adult_artwork bad WHERE bad.version=?1
                        AND bad.fingerprint=wv_artwork_fingerprint(logo))) THEN '' ELSE logo END AS logo,
                    CASE WHEN wv_generic_adult_art(explicit_logo) OR (NOT adult AND EXISTS(
                        SELECT 1 FROM catalog_adult_artwork bad WHERE bad.version=?1
                        AND bad.fingerprint=wv_artwork_fingerprint(explicit_logo))) THEN '' ELSE explicit_logo END AS explicit_logo,
                    CASE WHEN wv_generic_adult_art(explicit_backdrop) OR (NOT adult AND EXISTS(
                        SELECT 1 FROM catalog_adult_artwork bad WHERE bad.version=?1
                        AND bad.fingerprint=wv_artwork_fingerprint(explicit_backdrop))) THEN '' ELSE explicit_backdrop END AS explicit_backdrop,
                    CASE WHEN wv_generic_adult_art(backdrop) OR (NOT adult AND EXISTS(
                        SELECT 1 FROM catalog_adult_artwork bad WHERE bad.version=?1
                        AND bad.fingerprint=wv_artwork_fingerprint(backdrop))) THEN '' ELSE backdrop END AS backdrop
                FROM members
            ),
            groups AS (
                SELECT category,identity,MIN(seq) AS seq,
                  MIN(NULLIF(explicit_backdrop,'')) AS explicit_backdrop
                FROM cleaned GROUP BY category,identity
            ),
            -- The group poster is the artwork the list itself repeats for
            -- the series: explicit series cover first, then the logo shared
            -- by the most distinct episodes. A per-episode still (each
            -- episode with its own frame) is never promoted to poster;
            -- TMDB complement / clean placeholder handles that case.
            explicit AS (
                SELECT category,identity,explicit_logo AS logo FROM (
                    SELECT category,identity,explicit_logo,
                      ROW_NUMBER() OVER (PARTITION BY category,identity
                        ORDER BY COUNT(*) DESC,MIN(seq)) AS rn
                    FROM cleaned WHERE explicit_logo<>''
                    GROUP BY category,identity,explicit_logo
                ) WHERE rn=1
            ),
            repeated AS (
                SELECT category,identity,logo FROM (
                    SELECT category,identity,logo,
                      ROW_NUMBER() OVER (PARTITION BY category,identity
                        ORDER BY COUNT(DISTINCT season||':'||episode) DESC,MIN(seq)) AS rn
                    FROM cleaned WHERE logo<>''
                      AND season IS NOT NULL AND episode IS NOT NULL
                    GROUP BY category,identity,logo
                    HAVING COUNT(DISTINCT season||':'||episode)>1
                ) WHERE rn=1
            )
            INSERT INTO catalog_series_cards(version,seq,category,identity,title,year,poster,backdrop)
            SELECT ?,g.seq,g.category,g.identity,m.title,m.year,
                COALESCE(e.logo,r.logo,CASE WHEN m.season IS NULL AND m.episode IS NULL THEN m.logo END,''),
                COALESCE(g.explicit_backdrop,CASE WHEN m.season IS NULL AND m.episode IS NULL THEN m.backdrop END,'')
            FROM groups g JOIN cleaned m ON m.seq=g.seq
            LEFT JOIN explicit e ON e.category=g.category AND e.identity=g.identity
            LEFT JOIN repeated r ON r.category=g.category AND r.identity=g.identity
        ''',(version,version))
        cls._recover_series_art(db,version)
        db.execute('INSERT INTO catalog_series_ready(version) VALUES (?)',(version,))

    @staticmethod
    def _recover_series_art(db,version):
        # A missing/bad poster may reuse a single, independently indexed
        # language/quality variant of the same exact known-year title. Never
        # guess across unknown years, anime/live action, bonus content or
        # conflicting candidate images; no change to series/episode grouping.
        db.execute("""WITH unique_art AS MATERIALIZED (
            SELECT wv_art_title(title,year) AS name,year,MIN(poster) AS poster
            FROM catalog_series_cards c
            WHERE version=?1 AND year<>'' AND poster<>''
              AND NOT wv_adult_category(category) AND """+_family_metadata('c')+"""
            GROUP BY wv_art_title(title,year),year HAVING COUNT(DISTINCT poster)=1 AND name<>''
        )
        UPDATE catalog_series_cards AS c SET poster=COALESCE((
            SELECT a.poster FROM unique_art a WHERE a.name=wv_art_title(c.title,c.year) AND a.year=c.year
        ),'')
        WHERE c.version=?1 AND c.poster='' AND c.year<>'' AND NOT wv_adult_category(c.category)
            AND """+_family_metadata('c'),(version,))


    def _ensure_series_cards(self,db,owner):
        active=self._active(db,owner)
        if not active:return
        version=active['storage_id']
        if db.execute('SELECT 1 FROM catalog_series_ready WHERE version=?',(version,)).fetchone():
            self._ensure_artwork_guard(db,owner)
            return
        # Existing snapshots are repaired once without changing the public
        # revision or playback IDs. Serialize concurrent first readers.
        with db:
            db.execute('BEGIN IMMEDIATE')
            active=self._active(db,owner)
            if active:
                guard=self.series_budget_guard
                if guard:guard(db=db)
                self._build_series_cards(db,active['storage_id'])
                if guard:guard(db=db)

    @staticmethod
    def _live_media_format(value):
        # A stored URL suffix is enough to choose which local decoder to warm.
        # Never return any URL, userinfo, query, token or arbitrary extension.
        try:
            path=urlsplit(value or '').path.lower()
        except (TypeError,ValueError):
            return None
        return 'm3u8' if path.endswith('.m3u8') else 'ts' if path.endswith('.ts') else None

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=30)
        try:
            db.row_factory=sqlite3.Row
            db.create_function('wv_normalize',1,normalize,deterministic=True)
            db.create_function('wv_live_media_format',1,self._live_media_format,deterministic=True)
            db.create_function('wv_adult_category',1,adult_category,deterministic=True)
            db.create_function('wv_adult_metadata',1,_adult_meta_json,deterministic=True)
            db.create_function('wv_artwork_fingerprint',1,artwork_fingerprint,deterministic=True)
            db.create_function('wv_generic_adult_art',1,generic_adult_art,deterministic=True)
            db.create_function('wv_art_title',2,lookup_title,deterministic=True)
            db.create_function('wv_series_public_key',2,lambda version,identity: hashlib.sha256((str(version)+'|'+identity).encode()).hexdigest() if identity else None,deterministic=True)
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA cache_size=-8192')
            with db:
                yield db
        finally:
            db.close()
    @staticmethod
    def _search_deadline(db,seconds=None):
        # Busca é full-scan (instr) em catálogo gigante: deadline total via
        # progress handler do SQLite, nunca espera ilimitada na abertura.
        limit=SEARCH_DEADLINE if seconds is None else seconds
        deadline=time.monotonic()+limit
        db.set_progress_handler(lambda: 1 if time.monotonic()>=deadline else 0,1000)
    def import_stream(self, owner, stream, progress=None, *, scope=None, publish_hook=None, stage_only=False, source_url=None, before_validate=None, detail_progress=None, revision=None, stage_guard=None, before_publish=None, preview=None, epg_sources=None, timings=None):
        """Write batches to staging. Switch active version only after success."""
        ver=revision or uuid.uuid4().hex
        if not isinstance(ver,str) or not re.fullmatch(r'[0-9a-f]{32}',ver):raise ValueError('Revisão inválida')
        scope_name=scope or 'private:'+owner
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if stage_guard:stage_guard(db)
            db.execute('INSERT OR IGNORE INTO metadata_scopes(name) VALUES (?)',(scope_name,))
            scope_id=db.execute('SELECT id FROM metadata_scopes WHERE name=?',(scope_name,)).fetchone()[0]
            key=db.execute("INSERT INTO catalog_versions(id,owner,created,scope_id,count,state,kind_epoch) VALUES (?,?,?,?,0,'loading',?)",(ver,owner,int(time.time()),scope_id,KIND_EPOCH)).lastrowid
        count=0; batch=[]; batch_text=0
        write_seconds=0.0
        collected={'live':0,'movies':0,'series':0,'categories':0,'total':0}
        def require_stage(db):
            db.execute('BEGIN IMMEDIATE')
            # storage_id can be reused after purge; bind every batch to the
            # exact immutable revision and prevent writes into a retired stage.
            if not db.execute("SELECT 1 FROM catalog_versions WHERE storage_id=? AND id=? "
                              "AND owner=? AND state='loading'",(key,ver,owner)).fetchone():
                raise ValueError('Lista alterada; importação cancelada')
            if stage_guard:stage_guard(db)
        def persist(db):
            nonlocal write_seconds
            began=time.monotonic() if timings is not None else 0
            require_stage(db)
            if detail_progress:
                delta=self._batch(db,batch,scope_id,scope_name,True)
                for name,amount in delta.items():collected[name]+=amount
                detail_progress(count,dict(collected))
            else:self._batch(db,batch,scope_id,scope_name)
            if progress:progress(count)
            if timings is not None:write_seconds+=time.monotonic()-began
        def report_timing(ingest_seconds,finalizing):
            if timings is not None:
                timings.update(read_parse_ms=round(max(0,ingest_seconds-write_seconds)*1000),
                    staging_ms=round(write_seconds*1000),
                    verify_publish_ms=round((time.monotonic()-finalizing)*1000))
        try:
            with self.connect() as db:
                # Only the single import writer gets a larger cache. Avoid
                # random-page churn in the fingerprint/search indexes on big
                # lists without multiplying RAM across HTTP reader sessions.
                db.execute('PRAGMA cache_size=-32768')
                began_ingest=time.monotonic() if timings is not None else 0
                for item in iter_m3u(stream,source_url=source_url,provider_metadata=True,epg_sources=epg_sources):
                    if preview:preview(item)
                    batch.append((key,*item)); count+=1
                    # Full-size batches on normal playlists, but cap text
                    # accumulation for providers with pathological line sizes.
                    batch_text+=4*(len(item[2])+len(item[3])+len(item[4])+len(item[5])+len(item[6])+len(item[7]))
                    if item[8]:batch_text+=4*sum(len(str(value)) for value in item[8].values())
                    if len(batch)>=BATCH or batch_text>=BATCH_TEXT_LIMIT:
                        persist(db);batch=[];batch_text=0
                if batch:persist(db)
                finalizing=time.monotonic() if timings is not None else 0
                ingest_seconds=finalizing-began_ingest
                if before_validate:before_validate()
                with db:
                    require_stage(db)
                    self._build_series_cards(db,key)
                from vod_grouped_index import build_stage
                build_stage(self,db,key,owner,require_stage,self.series_budget_guard)
                if before_publish:before_publish(db)
                with db:
                    require_stage(db)
                    saved=db.execute('SELECT count(*) FROM catalog_items WHERE version=?',(key,)).fetchone()[0]
                    grouped=db.execute('SELECT COALESCE(sum(count),0) FROM catalog_groups WHERE version=?',(key,)).fetchone()[0]
                    if saved!=count or grouped!=count:raise CatalogIntegrityError(count,min(saved,grouped),abs(count-min(saved,grouped)))
                    if stage_only:
                        db.execute("UPDATE catalog_versions SET count=? WHERE storage_id=?",(count,key))
                    else:
                        # Only a successful explicit replacement retires the previous active version.
                        db.execute("UPDATE catalog_versions SET state='retired' WHERE storage_id=(SELECT version FROM catalog_active WHERE owner=?)",(owner,))
                        db.execute("UPDATE catalog_versions SET count=?,state='ready' WHERE id=?",(count,ver))
                        db.execute("INSERT INTO catalog_active(owner,version) VALUES (?,?) ON CONFLICT(owner) DO UPDATE SET version=excluded.version",(owner,key))
                        if publish_hook:publish_hook(db)
            report_timing(ingest_seconds,finalizing)
            return {'version':ver,'count':count}
        except BaseException:
            # A second write can also fail on a full volume. Preserve the
            # original error; the worker can later reclaim this exact stage.
            with suppress(sqlite3.Error,OSError):
                with self.connect() as db:
                    db.execute("UPDATE catalog_versions SET state='failed' WHERE id=? AND state='loading'",(ver,))
            raise
    def clone_published(self,donor,donor_revision,owner,revision,*,stage_guard,progress,before_publish,publish_hook):
        """Reuse one exact authorized origin using new private membership rows."""
        if donor==owner:raise CatalogReuseUnavailable()
        def donor_row(db):
            active=self._active(db,donor)
            if not active or active['id']!=donor_revision:raise CatalogReuseUnavailable()
            return active
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            stage_guard(db)
            active=donor_row(db)
            donor_key,expected=active['storage_id'],active['count']
            new_key=db.execute("""INSERT INTO catalog_versions(id,owner,created,scope_id,count,state,kind_epoch)
                SELECT ?,?,?,scope_id,0,'loading',kind_epoch FROM catalog_versions WHERE storage_id=?""",
                (revision,owner,int(time.time()),donor_key)).lastrowid
        count=0
        try:
            with self.connect() as db:
                last_seq=0
                while count<expected:
                    with db:
                        db.execute('BEGIN IMMEDIATE')
                        stage_guard(db)
                        donor_row(db)
                        bound=db.execute("""SELECT MAX(seq),COUNT(*) FROM (
                            SELECT seq FROM catalog_items WHERE version=? AND seq>? ORDER BY seq LIMIT ?)""",
                            (donor_key,last_seq,BATCH)).fetchone()
                        end,n=bound
                        if not n:raise CatalogReuseUnavailable()
                        # URL prefixes remain private to each version; shared
                        # metadata IDs are copied without rereading the provider.
                        db.execute("""INSERT OR IGNORE INTO private_url_prefixes(version,prefix)
                            SELECT DISTINCT ?,p.prefix FROM catalog_items i JOIN private_url_prefixes p ON p.id=i.url_prefix_id
                            WHERE i.version=? AND i.seq>? AND i.seq<=?""",(new_key,donor_key,last_seq,end))
                        db.execute("""INSERT INTO catalog_items
                            SELECT ?,i.seq,i.meta_id,i.kind,i.category,i.private_logo,i.url,q.id
                            FROM catalog_items i LEFT JOIN private_url_prefixes p ON p.id=i.url_prefix_id
                            LEFT JOIN private_url_prefixes q ON q.version=? AND q.prefix=p.prefix
                            WHERE i.version=? AND i.seq>? AND i.seq<=?""",
                            (new_key,new_key,donor_key,last_seq,end))
                        db.execute("""INSERT INTO catalog_provider_metadata SELECT ?,seq,info
                            FROM catalog_provider_metadata WHERE version=? AND seq>? AND seq<=?""",
                            (new_key,donor_key,last_seq,end))
                        count+=n;last_seq=end
                    progress(count)
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    stage_guard(db)
                    donor_row(db)
                    self._build_series_cards(db,new_key)
                before_publish(db)
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    stage_guard(db)
                    donor_row(db)
                    db.execute("INSERT INTO catalog_groups SELECT ?,kind,category,count FROM catalog_groups WHERE version=?",
                               (new_key,donor_key))
                    db.execute("UPDATE catalog_versions SET state='retired' WHERE storage_id=(SELECT version FROM catalog_active WHERE owner=?)",(owner,))
                    db.execute("UPDATE catalog_versions SET count=?,state='ready' WHERE id=?",(count,revision))
                    db.execute("""INSERT INTO catalog_active(owner,version) VALUES (?,?)
                                ON CONFLICT(owner) DO UPDATE SET version=excluded.version""",(owner,new_key))
                    publish_hook(db,count)
            return count
        except BaseException:
            with suppress(sqlite3.Error,OSError):
                with self.connect() as db:
                    db.execute("UPDATE catalog_versions SET state='failed' WHERE id=? AND state='loading'",(revision,))
            raise

    @staticmethod
    def _batch(db,batch,scope_id,scope_name,measure=False):
        groups={}; values={}; pending=[]; prefixes={}; extras=[]
        origin_host=urlsplit(scope_name).hostname
        for v,seq,kind,cat,name,search,logo,tvg,url,fields in batch:
            if fields:extras.append((v,seq,_COMPACT_JSON(fields)))
            # Exact public-looking cover references can be interned; query/userinfo and
            # same-origin or non-HTTPS covers remain in the private membership.
            public=False
            if logo and origin_host:
                authority=_HTTP_AUTHORITY.match(logo) if logo.startswith('https://') else None
                if authority and '?' not in logo and '#' not in logo and (authority[2] is None or 0<int(authority[2])<=65535):
                    public=authority[1].lower()!=origin_host
                else:
                    try:
                        p=urlsplit(logo)
                        host=p.hostname
                        public=bool(p.scheme=='https' and host and not p.query and not p.fragment and not p.username and not p.password and host!=origin_host)
                    except ValueError:pass
            shared_logo=logo if public else ''
            private_logo='' if public else logo
            meta=(kind,cat,name,search,shared_logo,tvg)
            fingerprint=hashlib.blake2b(_COMPACT_JSON(meta).encode(),digest_size=16).digest()
            if fingerprint in values and values[fingerprint]!=meta:raise ValueError('Colisão de metadados')
            values[fingerprint]=meta
            # Only factor exact strings; never infer or rewrite credentials or media paths.
            # A prefix is private to this version, including when two clients use the same host.
            head,sep,tail=url.rpartition('/')
            prefix=head+sep if sep and head.startswith(('http://','https://')) and len(head)>20 and tail else ''
            if prefix:prefixes[prefix]=prefixes.get(prefix,0)+1
            pending.append((v,seq,fingerprint,kind,cat,private_logo,url,prefix,tail))
            groups[(v,kind,cat)]=groups.get((v,kind,cat),0)+1
        with db:
            # Bounded indexed lookups avoid full provider-scope scans.
            db.executemany('INSERT OR IGNORE INTO shared_metadata(scope,fingerprint,kind,category,name,search_name,logo,tvg_id) VALUES (?,?,?,?,?,?,?,?)',[(scope_id,k,*m) for k,m in values.items()])
            ids={}
            keys=list(values)
            for offset in range(0,len(keys),500):
                part=keys[offset:offset+500]
                q=','.join('?' for _ in part)
                for row in db.execute('SELECT id,fingerprint,kind,category,name,search_name,logo,tvg_id FROM shared_metadata WHERE scope=? AND fingerprint IN ('+q+')',(scope_id,*part)):
                    if tuple(row)[2:]!=values[row['fingerprint']]:raise ValueError('Colisão de metadados')
                    ids[row['fingerprint']]=row['id']
            version=pending[0][0]
            common=[p for p,n in prefixes.items() if n>=2]
            db.executemany('INSERT OR IGNORE INTO private_url_prefixes(version,prefix) VALUES (?,?)',[(version,p) for p in common])
            prefix_ids={}
            for offset in range(0,len(common),500):
                part=common[offset:offset+500];q=','.join('?' for _ in part)
                prefix_ids.update((row['prefix'],row['id']) for row in db.execute('SELECT id,prefix FROM private_url_prefixes WHERE version=? AND prefix IN ('+q+')',(version,*part)))
            db.executemany('INSERT INTO catalog_items VALUES (?,?,?,?,?,?,?,?)',[(v,seq,ids[f],kind,cat,logo,tail if prefix in prefix_ids else url,prefix_ids.get(prefix)) for v,seq,f,kind,cat,logo,url,prefix,tail in pending])
            if extras:db.executemany('INSERT INTO catalog_provider_metadata VALUES (?,?,?)',extras)
            if measure:
                # Count newly inserted distinct groups once per batch. This
                # requires no per-import in-memory set or full table rescans.
                inserted=db.executemany("INSERT OR IGNORE INTO catalog_groups VALUES (?,?,?,0)",groups).rowcount
                db.executemany("UPDATE catalog_groups SET count=count+? WHERE version=? AND kind=? AND category=?",
                               [(n,*k) for k,n in groups.items()])
            else:
                db.executemany("INSERT INTO catalog_groups VALUES (?,?,?,?) ON CONFLICT(version,kind,category) DO UPDATE SET count=count+excluded.count",[(*k,n) for k,n in groups.items()])
        if measure:
            detail={'live':0,'movies':0,'series':0,'categories':inserted,'total':len(batch)}
            for (_,kind,_),amount in groups.items():detail['movies' if kind=='movie' else kind]+=amount
            return detail
    @staticmethod
    def _active(db,owner):
        return db.execute("SELECT v.id,v.storage_id,v.scope_id,v.count FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version AND v.owner=a.owner AND v.state='ready' WHERE a.owner=?",(owner,)).fetchone()
    @staticmethod
    def _metadata_adult_counts(db,storage,*,group_series=False):
        result={}
        card_filter=" AND (i.kind<>'series' OR EXISTS (SELECT 1 FROM catalog_series_cards c WHERE c.version=i.version AND c.seq=i.seq))" if group_series else ""
        for row in db.execute("SELECT i.kind,i.category,COUNT(*) AS n FROM catalog_provider_metadata p INDEXED BY cat_provider_age "
                "CROSS JOIN catalog_items i ON i.version=p.version AND i.seq=p.seq WHERE p.version=? AND ("+_ADULT_META_CANDIDATE+") "
                "AND wv_adult_metadata(p.info)"+card_filter+" GROUP BY i.kind,i.category",(storage,)):
            result[(row['kind'],row['category'])]=row['n']
        return result

    def summary(self,owner,*,parental_filter=False,category_keys=False,group_series=False):
        with self.connect() as db:
            self._reindex_if_needed(db,owner)
            if group_series:self._ensure_series_cards(db,owner)
            db.execute('BEGIN')
            a=self._active(db,owner)
            if not a:return {'version':None,'count':0,'groups':[]}
            groups=[dict(r) for r in db.execute("""SELECT g.kind,g.category,g.count FROM catalog_groups g WHERE g.version=?
                ORDER BY g.kind,wv_adult_category(g.category),
                    (SELECT i.seq FROM catalog_items i WHERE i.version=g.version AND i.kind=g.kind
                     AND i.category=g.category ORDER BY i.seq LIMIT 1)""",(a['storage_id'],))]
            if parental_filter:
                adults=self._metadata_adult_counts(db,a['storage_id'])
                for group in groups:group['adult']=adult_category(group['category'])
                count=sum(row['count']-adults.get((row['kind'],row['category']),0) for row in groups if not row['adult'])
            else:count=a['count']
            if group_series:
                counts=dict(db.execute('SELECT category,COUNT(*) FROM catalog_series_cards WHERE version=? GROUP BY category',(a['storage_id'],)))
                for row in groups:
                    if row['kind']=='series':row['count']=counts.get(row['category'],0)
            if parental_filter:
                adults=self._metadata_adult_counts(db,a['storage_id'],group_series=group_series) if group_series else adults
                for row in groups:
                    if not row['adult']:row['count']=max(0,row['count']-adults.get((row['kind'],row['category']),0))
            live_counts=dict(db.execute("""SELECT CASE WHEN lower(i.url) LIKE '%.m3u8%' THEN 'hls' WHEN lower(i.url) LIKE '%.ts%' THEN 'ts' ELSE 'other' END,COUNT(*) FROM catalog_items i WHERE i.version=? AND i.kind='live' GROUP BY 1""",(a['storage_id'],)))
            ts_count=int(live_counts.get('ts',0));hls_count=int(live_counts.get('hls',0))
            dominant='hls' if hls_count>ts_count else 'ts' if ts_count else 'unknown'
            result={'version':a['id'],'count':count,'groups':groups,
                    'live_format':{'dominant':dominant,'ts':ts_count,'hls':hls_count,
                                   'mixed':bool(ts_count and hls_count)}}
            if group_series:
                result['raw_count']=count
                result['count']=sum(g['count'] for g in groups if not g.get('adult'))
            if category_keys:
                for row in groups:row['cat_key']=catalog_category_key(owner,a['id'],row['kind'],row['category'])
                result['playlist_revision_hash']=playlist_revision_hash(owner,a['id'])
            return result
    @staticmethod
    def _category_key(db,owner,revision,storage_id,kind,raw,key):
        if key is None:return raw
        if kind not in ('live','movie','series') or not isinstance(key,str) or not re.fullmatch(r'cat:[0-9a-f]{64}',key):
            raise ValueError('Categoria inválida')
        if raw is not None:
            if not isinstance(raw,str) or catalog_category_key(owner,revision,kind,raw)!=key:
                raise ValueError('Categoria não autorizada')
            exists=db.execute('SELECT 1 FROM catalog_groups WHERE version=? AND kind=? AND category=?',
                              (storage_id,kind,raw)).fetchone()
            if exists:return raw
        else:
            for row in db.execute('SELECT category FROM catalog_groups WHERE version=? AND kind=?',(storage_id,kind)):
                if catalog_category_key(owner,revision,kind,row['category'])==key:return row['category']
        raise ValueError('Categoria não autorizada')

    def page(self,owner,*,kind=None,category=None,query=None,after=0,limit=60,version=None,home_metadata=False,parental_filter=False,has_art=False,relay_art=False,include_relay_art=False,cat_key=None,group_series=False):
        """Page by cursor, not OFFSET. Search matches normalized title fragments in any order.
        The API must derive owner from an authenticated, active device, never client input.
        """
        limit=max(1,min(PAGE_MAX,int(limit))); after=max(0,int(after))
        try:
            return self._page(owner,kind=kind,category=category,query=query,after=after,limit=limit,
                version=version,home_metadata=home_metadata,parental_filter=parental_filter,
                has_art=has_art,relay_art=relay_art,include_relay_art=include_relay_art,
                cat_key=cat_key,group_series=group_series)
        except sqlite3.OperationalError as error:
            if 'interrupted' in str(error).lower():
                raise ValueError('Busca demorou demais; refine o termo') from None
            raise
    def _page(self,owner,*,kind=None,category=None,query=None,after=0,limit=60,version=None,home_metadata=False,parental_filter=False,has_art=False,relay_art=False,include_relay_art=False,cat_key=None,group_series=False):
        with self.connect() as db:
            self._reindex_if_needed(db,owner)
            if group_series and kind in (None,'series'):self._ensure_series_cards(db,owner)
            elif kind!='live':self._ensure_artwork_guard(db,owner)
            if query:self._search_deadline(db)
            db.execute('BEGIN')
            a=self._active(db,owner)
            if not a:return {'version':None,'items':[],'next':None}
            v=a['id']
            if version is not None and version!=v:raise ValueError('Catálogo atualizado; reinicie a navegação')
            where=['i.version=?','i.seq>?']; args=[a['storage_id'],after]
            if kind:
                if kind not in ('live','movie','series'):raise ValueError('Tipo inválido')
                where.append('i.kind=?');args.append(kind)
            grouped=group_series and kind in (None,'series')
            card_join=" LEFT JOIN catalog_series_cards sc ON sc.version=i.version AND sc.seq=i.seq" if grouped else ""
            if grouped:where.append("(i.kind<>'series' OR sc.seq IS NOT NULL)")
            from_items=" FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id"
            if grouped and kind=='series':
                from_items=" FROM catalog_series_cards sc CROSS JOIN catalog_items i ON i.version=sc.version AND i.seq=sc.seq JOIN shared_metadata m ON m.id=i.meta_id"
                where.extend(("sc.version=?","sc.seq>?"));args.extend((a['storage_id'],after))
                card_join=""
            art_expr="(CASE WHEN i.private_logo<>'' THEN i.private_logo ELSE m.logo END)"
            if grouped:art_expr="(CASE WHEN sc.seq IS NOT NULL THEN sc.poster ELSE "+art_expr+" END)"
            name_expr="COALESCE(sc.title,m.name)" if grouped else "m.name"
            private_expr="CASE WHEN sc.seq IS NOT NULL THEN sc.poster ELSE i.private_logo END" if grouped else "i.private_logo"
            metadata_expr="CASE WHEN sc.seq IS NOT NULL THEN json_object('year',sc.year,'series_title',sc.title,'backdrop',sc.backdrop) ELSE p.info END" if grouped else "p.info"
            if has_art:where.append(art_expr+" LIKE 'https://%'")
            elif relay_art:where.append(art_expr+" LIKE 'http://%'")
            category=self._category_key(db,owner,v,a['storage_id'],kind,category,cat_key)
            if category is not None:where.append('i.category=?');args.append(category)
            if parental_filter and not category:where.append('NOT wv_adult_category(i.category)')
            if parental_filter and not adult_category(category or ''):where.append(_family_metadata('i'))
            if query:
                terms=re.findall(r'[^\W_]+',normalize(str(query)[:180]),flags=re.UNICODE)
                for term in terms:
                    where.append('(instr('+('wv_normalize('+name_expr+')' if grouped else 'm.search_name')+',?)>0 OR instr(wv_normalize(i.category),?)>0)');args.extend([term,term])
            if grouped and category is None:
                eligible=['c.version=sc.version','c.identity=sc.identity']
                if parental_filter:eligible.extend(('NOT wv_adult_category(c.category)',_family_metadata('c')))
                if has_art:eligible.append("c.poster LIKE 'https://%'")
                elif relay_art:eligible.append("c.poster LIKE 'http://%'")
                if query:
                    for term in terms:
                        eligible.append('(instr(wv_normalize(c.title),?)>0 OR instr(wv_normalize(c.category),?)>0)')
                        args.extend((term,term))
                where.append("(sc.seq IS NULL OR sc.seq=(SELECT c.seq FROM catalog_series_cards c WHERE "+' AND '.join(eligible)+" ORDER BY c.seq LIMIT 1))")
            # Signed proxy inputs remain internal unless explicitly requested.
            enriched=include_relay_art or home_metadata
            extra=(","+private_expr+" AS _relay_logo" if include_relay_art else "")+(","+metadata_expr+" AS _art_metadata" if enriched else "")
            membership=" LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq" if enriched else ""
            logo_expr="CASE WHEN i.private_logo='' THEN m.logo ELSE '' END" if include_relay_art else art_expr
            if grouped:logo_expr=("CASE WHEN sc.seq IS NOT NULL THEN CASE WHEN sc.poster=m.logo OR EXISTS(SELECT 1 FROM shared_metadata pm WHERE pm.logo=sc.poster) THEN sc.poster ELSE '' END ELSE "+logo_expr+" END")
            series_field=",wv_series_public_key(sc.version,sc.identity) AS series_key" if grouped else ""
            sql="SELECT i.seq,i.kind,i.category,"+name_expr+" AS name,"+logo_expr+" AS logo,m.tvg_id,CASE WHEN i.kind='live' THEN wv_live_media_format(i.url) ELSE NULL END AS media_format"+series_field+(",i.private_logo='' AS _public_logo" if home_metadata else "")+extra+from_items+membership+card_join+" WHERE "+' AND '.join(where)+(' ORDER BY sc.seq LIMIT ?' if grouped and kind=='series' else ' ORDER BY i.seq LIMIT ?')
            rows=[dict(r) for r in db.execute(sql,(*args,limit+1))]
            for row in rows:
                if row['media_format'] is None:row.pop('media_format')
            if enriched:self._relay_backdrops(rows,include_art=include_relay_art)
            for row in rows:
                adult=adult_category(row['category']) or adult_metadata(self._provider_metadata(db,a['storage_id'],row['seq']))
                if adult or parental_filter:row['adult']=adult
            self._scrub_artwork_rows(db,a['storage_id'],rows)
            return {'version':v,'items':rows[:limit],'next':rows[limit-1]['seq'] if len(rows)>limit else None}
    def live_station_page(self,owner,version,*,category=None,cat_key=None,after=0,limit=36,
                          parental_filter=False,include_relay_art=False):
        from live_station_index import station_window
        with self.connect() as db:
            self._reindex_if_needed(db,owner)
            db.execute('BEGIN')
            active=self._active(db,owner)
            if not active or active['id']!=version:raise ValueError('Lista alterada; atualize o catálogo')
            storage=active['storage_id']
            category=self._category_key(db,owner,version,storage,'live',category,cat_key)
            filters=["i.version=?","i.kind='live'"];args=[storage]
            if category is not None:filters.append('i.category=?');args.append(category)
            db.create_function('wv_station_adult',1,lambda info:int(adult_metadata(json.loads(info))) if info else 0,deterministic=True)
            membership=" LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq"
            if parental_filter:filters.append('NOT wv_adult_category(i.category) AND NOT wv_station_adult(p.info)')
            raw="SELECT i.seq AS ord,i.seq AS locator,i.category,i.category AS label,m.name FROM catalog_items i JOIN shared_metadata m ON i.meta_id=m.id"+membership+" WHERE "+' AND '.join(filters)
            records,count,sources,nxt=station_window(db,raw,args,after,limit)
            if not records:return {'version':version,'items':[],'next':None,'count':count,'source_count':sources,'live_index':True}
            meta=dict()
            ids=tuple(row[2] for row in records)
            extra=",i.private_logo AS _relay_logo,p.info AS _art_metadata" if include_relay_art else ''
            sql="SELECT i.seq,i.kind,i.category,m.name,m.tvg_id,CASE WHEN i.private_logo='' THEN m.logo ELSE '' END AS logo,wv_live_media_format(i.url) AS media_format,wv_station_adult(p.info) AS adult"+extra+" FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id"+membership+" WHERE i.version=? AND i.kind='live' AND i.seq IN ("+','.join('?' for _ in ids)+')'
            for item in db.execute(sql,(storage,*ids)):meta[item['seq']]=dict(item)
            rows=[]
            for record in records:
                item=meta[record[2]]
                item['station_key']=record[5];item['category_name']=record[4]
                item['adult']=bool(item['adult']) or adult_category(item['category'])
                if item['media_format'] is None:item.pop('media_format')
                rows.append(item)
            if include_relay_art:self._relay_backdrops(rows)
            return {'version':version,'items':rows,'next':nxt,'count':count,'source_count':sources,'live_index':True}
    def vod_browse(self,owner,version,kind,category=None,*,order='az',query='',offset=0,
                   limit=60,recent_only=False,parental_filter=False,adult_category_open=False,relay_art=False,cat_key=None,category_keys=False):
        """Read one VOD window without changing the stored playlist schema."""
        sorts={'az':'m.search_name ASC,i.seq','za':'m.search_name DESC,i.seq',
               'recent':'i.seq DESC','year':'year DESC,m.search_name,i.seq',
               'rating':'m.search_name,i.seq'}
        if kind not in ('movie','series') or order not in sorts:raise ValueError('Tipo ou ordenação inválida')
        offset=max(0,min(MAX_SEQUENCE,int(offset)));limit=max(1,min(100,int(limit)))
        year_pattern=re.compile(r'[({\[]((?:19|20)[0-9]{2})[)}\]]')
        def year(name):
            matched=year_pattern.search(name or '')
            return matched[1] if matched else None
        try:
            return self._vod_browse(owner,version,kind,category,order=order,query=query,offset=offset,
                limit=limit,recent_only=recent_only,parental_filter=parental_filter,
                adult_category_open=adult_category_open,relay_art=relay_art,cat_key=cat_key,
                category_keys=category_keys)
        except sqlite3.OperationalError as error:
            if 'interrupted' in str(error).lower():
                raise ValueError('Busca demorou demais; refine o termo') from None
            raise
    def _vod_browse(self,owner,version,kind,category=None,*,order='az',query='',offset=0,
                   limit=60,recent_only=False,parental_filter=False,adult_category_open=False,relay_art=False,cat_key=None,category_keys=False):
        sorts={'az':'m.search_name ASC,i.seq','za':'m.search_name DESC,i.seq',
               'recent':'i.seq DESC','year':'year DESC,m.search_name,i.seq',
               'rating':'m.search_name,i.seq'}
        offset=max(0,min(MAX_SEQUENCE,int(offset)));limit=max(1,min(100,int(limit)))
        year_pattern=re.compile(r'[({\[]((?:19|20)[0-9]{2})[)}\]]')
        def year(name):
            matched=year_pattern.search(name or '')
            return matched[1] if matched else None
        with self.connect() as db:
            db.create_function('wv_vod_year',1,year,deterministic=True)
            self._reindex_if_needed(db,owner)
            if kind=='series':self._ensure_series_cards(db,owner)
            else:self._ensure_artwork_guard(db,owner)
            if query:self._search_deadline(db)
            db.execute('BEGIN')
            current=self._active(db,owner)
            if not current or current['id']!=version:raise ValueError('Lista alterada; atualize o catálogo')
            storage=current['storage_id']
            category=self._category_key(db,owner,version,storage,kind,category,cat_key)
            groups=[dict(r) for r in db.execute(
                """SELECT g.category AS id,g.category AS name,g.count FROM catalog_groups g WHERE g.version=? AND g.kind=?
                    ORDER BY wv_adult_category(g.category),
                        (SELECT i.seq FROM catalog_items i WHERE i.version=g.version AND i.kind=g.kind
                         AND i.category=g.category ORDER BY i.seq LIMIT 1)""",
                (storage,kind))]
            if kind=='series':
                cardinalities=dict(db.execute('SELECT category,COUNT(*) FROM catalog_series_cards WHERE version=? GROUP BY category',(storage,)))
                for group in groups:group['count']=cardinalities.get(group['id'],0)
            if parental_filter:
                adult_counts=self._metadata_adult_counts(db,storage,group_series=kind=='series')
                for group in groups:group['adult']=adult_category(group['name'])
            args=[storage,kind]
            clauses=['i.version=?','i.kind=?']
            grouped=kind=='series'
            card_join=" JOIN catalog_series_cards sc ON sc.version=i.version AND sc.seq=i.seq" if grouped else ""
            name_expr="sc.title" if grouped else "m.name"
            search_expr="wv_normalize(sc.title)" if grouped else "m.search_name"
            if grouped:
                sorts['az']='wv_normalize(sc.title) ASC,i.seq'
                sorts['za']='wv_normalize(sc.title) DESC,i.seq'
                sorts['year']='year DESC,wv_normalize(sc.title),i.seq'
                sorts['rating']='wv_normalize(sc.title),i.seq'
            catalog_total=sum(g['count']-(adult_counts.get((kind,g['id']),0) if parental_filter else 0) for g in groups if not g.get('adult'))
            if grouped:
                allowed=" AND NOT wv_adult_category(category) AND "+_family_metadata('sc') if parental_filter else ""
                catalog_total=db.execute('SELECT COUNT(DISTINCT identity) FROM catalog_series_cards sc WHERE version=?'+allowed,(storage,)).fetchone()[0]
            selected=None
            restricted=parental_filter and (category in (None,'') or not adult_category_open or bool(query) or recent_only)
            if restricted:clauses.extend(('NOT wv_adult_category(i.category)',_family_metadata('i')))
            if category not in (None,''):
                selected=next((g for g in groups if g['id']==category),None)
                if selected is None:raise ValueError('Categoria não autorizada')
                clauses.append('i.category=?');args.append(category)
            terms=re.findall(r'[^\W_]+',normalize(str(query)[:180]),flags=re.UNICODE)
            if recent_only:
                recent_category=' AND category=?' if parental_filter and category not in (None,'') else ''
                safe_recent=' AND NOT wv_adult_category(category) AND '+_family_metadata('recent') if restricted else ''
                if grouped:
                    # The limit applies to *series*, not to late duplicate
                    # memberships whose canonical representative is earlier.
                    if category in (None,''):
                        term_filter=''.join(' AND instr(wv_normalize(title),?)>0' for _ in terms)
                        clauses.append('i.seq IN (SELECT MIN(seq) FROM catalog_series_cards recent WHERE version=?'+safe_recent+term_filter+' GROUP BY identity ORDER BY MAX(seq) DESC LIMIT 96)')
                        args.extend((storage,*terms))
                    else:
                        clauses.append('i.seq IN (SELECT seq FROM catalog_series_cards recent WHERE version=? AND category=?'+safe_recent+' ORDER BY seq DESC LIMIT 96)')
                        args.extend((storage,category))
                else:
                    clauses.append('i.seq IN (SELECT seq FROM catalog_items recent WHERE version=? AND kind=?'+recent_category+safe_recent+' ORDER BY seq DESC LIMIT 96)')
                    args.extend((storage,kind))
                if recent_category and not grouped:args.append(category)
            for term in terms:
                clauses.append('instr('+search_expr+',?)>0');args.append(term)
            if grouped:
                if category in (None,''):
                    eligible=['c.version=sc.version','c.identity=sc.identity']
                    if restricted:eligible.extend(('NOT wv_adult_category(c.category)',_family_metadata('c')))
                    for term in terms:
                        eligible.append('instr(wv_normalize(c.title),?)>0');args.append(term)
                    clauses.append("sc.seq=(SELECT c.seq FROM catalog_series_cards c WHERE "+' AND '.join(eligible)+" ORDER BY c.seq LIMIT 1)")
                clauses.append('sc.version=?');args.append(storage)
                card_join=''
                source=' FROM catalog_series_cards sc CROSS JOIN catalog_items i ON i.version=sc.version AND i.seq=sc.seq JOIN shared_metadata m ON m.id=i.meta_id WHERE '+' AND '.join(clauses)
            else:
                source=' FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id'+card_join+' WHERE '+' AND '.join(clauses)
            if terms or recent_only:
                total=db.execute('SELECT COUNT(*)'+source,args).fetchone()[0]
            elif selected is not None:
                total=0 if restricted and selected.get('adult') else selected['count']-(adult_counts.get((kind,selected['id']),0) if restricted else 0)
            else:
                # Aggregates and memberships are published atomically.
                total=catalog_total
            # Ordinary playlists do not declare date added or rating. Keep the newest listed
            # entries first for Recém adicionados and report the missing metadata honestly.
            window=max(0,min(limit,total-offset))
            logo_expr=("CASE WHEN sc.poster=m.logo OR EXISTS(SELECT 1 FROM shared_metadata pm WHERE pm.logo=sc.poster) THEN sc.poster ELSE '' END" if grouped else "CASE WHEN i.private_logo='' THEN m.logo ELSE '' END")
            private_expr="sc.poster" if grouped else "i.private_logo"
            metadata_expr="json_object('year',sc.year,'series_title',sc.title,'backdrop',sc.backdrop)" if grouped else "(SELECT info FROM catalog_provider_metadata p WHERE p.version=i.version AND p.seq=i.seq)"
            year_expr="NULLIF(sc.year,'')" if grouped else "wv_vod_year(m.name)"
            sql=("SELECT i.seq,i.seq AS id,i.kind,i.category,i.category AS category_name,"+name_expr+" AS name,"
                 +logo_expr+" AS logo,"+year_expr+" AS year"+(",wv_series_public_key(sc.version,sc.identity) AS series_key" if grouped else "")
                 +(","+private_expr+" AS _relay_logo,"+metadata_expr+" AS _art_metadata" if relay_art else ""))
            rows=[dict(r) for r in db.execute(sql+source+' ORDER BY '+sorts[order]+' LIMIT ? OFFSET ?',(*args,window,offset))] if window else []
            if relay_art:self._relay_backdrops(rows)
            for row in rows:
                adult=adult_category(row['category']) or adult_metadata(self._provider_metadata(db,storage,row['seq']))
                if adult or parental_filter:row['adult']=adult
            self._scrub_artwork_rows(db,storage,rows)
            if parental_filter:
                for group in groups:
                    if not group.get('adult') and (restricted or group['id']!=category):group['count']=max(0,group['count']-adult_counts.get((kind,group['id']),0))
            category_props={}
            if category_keys:
                for row in groups:row['cat_key']=catalog_category_key(owner,version,kind,row['id'])
                category_props['playlist_revision_hash']=playlist_revision_hash(owner,version)
            return {**category_props,'version':version,'categories':groups,'catalog_total':catalog_total,'recent_total':min(catalog_total,96),
                    'total':total,'items':rows,'next':offset+window if window and offset+window<total else None}

    @staticmethod
    def _relay_backdrops(rows,*,include_art=True):
        # Compact browser fields only. Never project a raw metadata dictionary
        # (it can include a signed artwork URL or other provider internals).
        from movie_details import duration, genuine_date, known_year, number, text
        for row in rows:
            raw=row.pop('_art_metadata',None)
            if not raw:continue
            data=json.loads(raw)
            backdrop=data.get('backdrop')
            if include_art and backdrop:row['_relay_backdrop']=backdrop
            for key,size in (('plot',350),('genre',120)):
                value=text(data.get(key),size)
                if value:row[key]=value
            year=known_year({'year':data.get('year') or genuine_date(data.get('release_date')),'name':row['name']})
            if year:row['year']=year
            minutes=duration(data.get('duration'))
            if minutes is None:
                seconds=number(data.get('duration_secs'),60,36000,True)
                if seconds:minutes=round(seconds/60)
            if minutes:row['duration']=str(minutes)
            rating=number(data.get('rating'),.1,10)
            if rating is not None:row['rating']=rating
            if row['kind']=='series' and (seasons:=number(data.get('seasons'),1,999,True)):
                row['seasons']=seasons

    @staticmethod
    def _provider_metadata(db, storage, seq):
        record=db.execute('SELECT info FROM catalog_provider_metadata WHERE version=? AND seq=?',(storage,seq)).fetchone()
        return json.loads(record['info']) if record else {}

    def epg_channel(self,db,owner,revision,seq):
        active=self._active(db,owner)
        if not active or active['id']!=revision:return None
        row=db.execute('''SELECT m.tvg_id,m.name,i.category,p.info FROM catalog_items i
            JOIN shared_metadata m ON i.meta_id=m.id LEFT JOIN catalog_provider_metadata p
            ON p.version=i.version AND p.seq=i.seq WHERE i.version=? AND i.seq=? AND i.kind='live' ''',
            (active['storage_id'],seq)).fetchone()
        if not row:return None
        fields=json.loads(row['info']) if row['info'] else {}
        # Categoria vai SEPARADA dos nomes: afiliada sem nome da rede
        # (RBS Santa Maria em '⚡ GLOBO SUL') casa pela rede declarada
        # (network_hint). Dedup com a categoria descartava o nome
        # regional quando tvg_name==category ('BAND'/'Band RJ HD').
        names=tuple(dict.fromkeys(n for n in (fields.get('tvg_name'),row['name']) if isinstance(n,str) and n.strip()))
        return active['storage_id'],row['tvg_id'],names,row['category']

    def item_metadata(self,owner,revision,seq,*,kind=None):
        """Read the current catalog membership and its private provider fields."""
        with self.connect() as db:
            if kind=='series':self._ensure_series_cards(db,owner)
            elif kind!='live':self._ensure_artwork_guard(db,owner)
            db.execute('BEGIN')
            active=self._active(db,owner)
            if not active or active['id']!=revision:return None
            storage=active['storage_id']
            row=db.execute("""SELECT i.seq,i.seq AS id,i.kind,i.category,i.category AS category_name,m.name,
                  CASE WHEN i.private_logo='' THEN m.logo ELSE '' END AS logo,i.private_logo AS _relay_logo
                  FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id WHERE i.version=? AND i.seq=?""",
                  (storage,seq)).fetchone()
            if not row or (kind and row['kind']!=kind):return None
            item=dict(row,_provider_metadata=self._provider_metadata(db,storage,seq))
            if kind=='series':
                fields=item['_provider_metadata']
                identity,title,year,_,_=json.loads(self._series_fields(item['name'],_COMPACT_JSON(fields),seq))
                card=db.execute('SELECT * FROM catalog_series_cards WHERE version=? AND identity=? AND category=?',
                    (storage,identity,item['category'])).fetchone()
                # Details for a previously saved episode ID use the same card
                # artwork, never the episode still or episode-level metadata.
                item['name']=card['title'] if card else title
                item['logo']=''
                item['_relay_logo']=card['poster'] if card else ''
                item['_provider_metadata']={'series_title':item['name'],'year':year}
                # Only an explicitly ingested provider series ID may be used
                # for metadata. The episode's stream ID is never a series ID.
                if fields.get('series_id') is not None:item['_provider_metadata']['series_id']=fields['series_id']
                if card and card['backdrop']:item['_provider_metadata']['backdrop']=card['backdrop']
                if card and card['poster']:item['_provider_metadata']['series_poster']=card['poster']
                if adult_metadata(fields):item['adult']=True
            self._scrub_artwork_rows(db,storage,[item])
            return item

    def series_episodes(self,owner,revision,seq,*,parental_filter=True,relay_art=False):
        """One principal per series/season/episode while retaining original playback seqs."""
        if type(seq) is not int or not 1 <= seq <= MAX_SEQUENCE:
            return None
        with self.connect() as db:
            if relay_art:self._ensure_artwork_guard(db,owner)
            self._reindex_if_needed(db,owner)
            db.execute('BEGIN')
            active=self._active(db,owner)
            if not active or active['id']!=revision:return None
            base="""SELECT i.seq,i.category,m.name,p.info, i.url,m.logo,i.private_logo
                    FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id
                    LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq
                    WHERE i.version=? AND i.kind='series'"""
            storage=active['storage_id']
            anchor=db.execute(base+' AND i.seq=?',(storage,seq)).fetchone()
            if not anchor or (parental_filter and adult_category(anchor['category'])):
                return None
            def fields_for(row):
                return json.loads(row['info']) if row['info'] else {}
            anchor_fields=fields_for(anchor)
            title,year,_,_,_=_episode_identity(anchor['name'],anchor_fields)
            series=actor_name(title)
            if not series:return []
            anchor_id=anchor_fields.get('series_id')
            picks={}
            if anchor_id:
                candidates=db.execute("""SELECT i.seq,i.category,m.name,p.info,i.url,m.logo,i.private_logo
                  FROM catalog_provider_metadata p INDEXED BY cat_episode_provider_series
                  JOIN catalog_items i ON (i.version,i.seq)=(p.version,p.seq)
                  JOIN shared_metadata m ON m.id=i.meta_id
                  WHERE p.version=? AND json_valid(p.info)
                    AND json_extract(p.info,'$.series_id') IS NOT NULL
                    AND json_extract(p.info,'$.series_id')=? AND i.kind='series' """,(storage,anchor_id))
            elif anchor_fields.get('series_key')==series:
                # A fresh indexed revision seeks only this series' membership
                # rather than scanning every episode for every user request.
                candidates=db.execute('''SELECT i.seq,i.category,m.name,p.info,i.url,m.logo,i.private_logo
                  FROM catalog_provider_metadata p INDEXED BY cat_episode_series
                  JOIN catalog_items i ON (i.version,i.seq)=(p.version,p.seq)
                  JOIN shared_metadata m ON m.id=i.meta_id
                  WHERE p.version=? AND json_valid(p.info)
                    AND json_extract(p.info,'$.series_key') IS NOT NULL
                    AND json_extract(p.info,'$.series_key')=? AND i.kind='series' ''',(storage,series))
            else:
                # Old snapshots retain their exact playback identifiers and
                # remain readable until the next ordinary atomic sync.
                candidates=db.execute(base+' AND (p.info IS NOT NULL OR m.search_name LIKE ?) ORDER BY i.seq',
                                      (storage,'%'+series.split()[0]+'%'))
            for row in candidates:
                other_fields=fields_for(row)
                if parental_filter and (adult_category(row['category']) or adult_metadata(other_fields)):continue
                key,other_year,season,number,label=_episode_identity(row['name'],other_fields)
                if number is None:continue
                if season is None:season=1
                if anchor_id or other_fields.get('series_id'):
                    if not anchor_id or anchor_id!=other_fields.get('series_id'):continue
                elif actor_name(key)!=series or (year or '')!=(other_year or ''):continue
                ext=urlsplit(row['url']).path.rsplit('.',1)[-1]
                label=safe_metadata_text(label)
                score=(*episode_variant_priority(row['name'],extension=ext),row['seq'])
                slot=(season,number)
                if slot not in picks or score<picks[slot][0]:
                    episode={'id':row['seq'],'seq':row['seq'],'kind':'series','version':revision,
                        'category':row['category'],'name':label,'season':str(season),'episode':str(number),
                        'series_title':title,'episode_title':label}
                    if adult_category(row['category']) or adult_metadata(other_fields):episode['adult']=True
                    if relay_art:
                        episode['_relay_logo']=row['private_logo'] or row['logo']
                        episode['_provider_metadata']=fields_for(row)
                    picks[slot]=(score,episode)
            result=[picks[slot][1] for slot in sorted(picks)]
            if relay_art:self._scrub_artwork_rows(db,storage,result)
            return result

    def movie_metadata(self,owner,revision,seq,*,parental_filter=False,actor_artwork=False):
        """A bounded local candidate window, without playback URLs or credentials."""
        with self.connect() as db:
            self._ensure_artwork_guard(db,owner)
            db.execute('BEGIN')
            active=self._active(db,owner)
            if not active or active['id']!=revision:return None,[]
            sql=("SELECT i.seq,i.seq AS id,i.kind,i.category,i.category AS category_name,m.name,"
                 "CASE WHEN i.private_logo='' THEN m.logo ELSE '' END AS logo,i.private_logo AS _relay_logo "
                 "FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id WHERE i.version=? AND i.kind='movie'")
            storage=active['storage_id']
            item=db.execute(sql+' AND i.seq=?',(storage,seq)).fetchone()
            if not item:return None,[]
            item=dict(item,_provider_metadata=self._provider_metadata(db,storage,seq))
            if parental_filter and adult_category(item['category']):return item,[]
            known={}
            scope=' AND NOT wv_adult_category(i.category)' if parental_filter else ''
            for filter,args,limit in ((' AND i.category=?',(item['category'],),180),('',(),660)):
                for row in db.execute(sql+scope+filter+' ORDER BY i.seq LIMIT ?', (storage,*args,limit)):
                    known.setdefault(row['seq'],dict(row))
            if actor_artwork and known:
                # Attach private artwork once, without walking private media URLs
                # or loading all provider metadata into the short related window.
                for start in range(0,len(known),400):
                    sequences=list(known)[start:start+400]
                    marks=','.join('?' for _ in sequences)
                    for value in db.execute("SELECT seq,json_extract(info,'$._provider_posters') AS posters "
                            "FROM catalog_provider_metadata WHERE version=? AND seq IN ("+marks+")",
                            (storage,*sequences)):
                        if value['posters']:
                            known[value['seq']]['_provider_posters']=json.loads(value['posters'])
            self._scrub_artwork_rows(db,storage,[item,*known.values()])
            return item,list(known.values())

    def movie_actor_candidates(self,owner,revision,match,*,timeout=.75,limit=72):
        """Check the active catalogue, not the short related-title window."""
        found=[]
        with self.connect() as db:
            self._ensure_artwork_guard(db,owner)
            db.execute('BEGIN')
            active=self._active(db,owner)
            if not active or active['id']!=revision:return found,False
            until=time.monotonic()+timeout
            db.set_progress_handler(lambda: int(time.monotonic()>=until),2000)
            sql="""SELECT i.seq,i.seq AS id,i.kind,i.category,i.category AS category_name,m.name,
                    CASE WHEN i.private_logo='' THEN m.logo ELSE '' END AS logo,i.private_logo AS _relay_logo
                   FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id
                   WHERE i.version=? AND i.kind='movie' AND NOT wv_adult_category(i.category)
                   ORDER BY i.seq"""
            try:
                for raw in db.execute(sql,(active['storage_id'],)):
                    row=dict(raw)
                    if match(row):
                        posters=self._provider_metadata(db,active['storage_id'],row['seq']).get('_provider_posters')
                        if posters:row['_provider_posters']=posters
                        found.append(row)
                        if len(found)>=limit:return found,False
                return found,True
            except sqlite3.OperationalError as exc:
                if 'interrupt' not in str(exc).lower():raise
                return found,False
            finally:
                db.set_progress_handler(None,0)
                self._scrub_artwork_rows(db,active['storage_id'],found)

    def parental_item(self,owner,version,seq):
        item=self.item_metadata(owner,version,seq)
        if not item:raise ValueError('Conteúdo não encontrado')
        return bool(item.get('adult')) or adult_category(item['category']) or adult_metadata(item.get('_provider_metadata',{}))

    def playback_item(self,owner,version,seq):
        with self.connect() as db:
            row=db.execute("SELECT COALESCE(p.prefix,'')||i.url AS url,i.kind,i.category,m.name FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version JOIN catalog_items i ON i.version=a.version JOIN shared_metadata m ON m.id=i.meta_id LEFT JOIN private_url_prefixes p ON p.id=i.url_prefix_id AND p.version=i.version WHERE a.owner=? AND v.id=? AND i.seq=? AND (i.url_prefix_id IS NULL OR p.id IS NOT NULL)",(owner,version,int(seq))).fetchone()
            return dict(row) if row else None

    def playback_url(self,owner,version,seq):
        with self.connect() as db:
            row=db.execute("SELECT COALESCE(p.prefix,'')||i.url AS url FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version JOIN catalog_items i ON i.version=a.version LEFT JOIN private_url_prefixes p ON p.id=i.url_prefix_id AND p.version=i.version WHERE a.owner=? AND v.id=? AND i.seq=? AND (i.url_prefix_id IS NULL OR p.id IS NOT NULL)",(owner,version,int(seq))).fetchone()
            return row['url'] if row else None

    def collect_inactive(self, *, max_batches=12, batch_size=1500):
        """Remove explicitly retired versions and failed staging rows in bounded transactions.
        The active pointer is rechecked in each transaction. Never remove loading versions.
        This is a single-worker maintenance operation; free pages can be reused by later imports.
        """
        with self.connect() as db:
            query=("SELECT storage_id,id FROM catalog_versions WHERE state IN ('retired','failed') "
                   "AND storage_id NOT IN (SELECT version FROM catalog_active) ORDER BY created,storage_id")
            keys=list(db.execute(query+' LIMIT ?',(-1 if max_batches is None else max_batches,)))
        removed=0
        remaining=max_batches
        for key,revision in keys:
            while remaining is None or remaining>0:
                if remaining is not None:remaining-=1
                with self.connect() as db:
                    if max_batches is not None:db.execute('PRAGMA busy_timeout=300')
                    db.execute('PRAGMA main.secure_delete=FAST')
                    db.execute('BEGIN IMMEDIATE')
                    version=db.execute("SELECT scope_id FROM catalog_versions WHERE storage_id=? AND id=? "
                                       "AND state IN ('retired','failed') AND storage_id NOT IN "
                                       "(SELECT version FROM catalog_active)",(key,revision)).fetchone()
                    if not version:break
                    rows=db.execute('SELECT seq,meta_id FROM catalog_items WHERE version=? ORDER BY seq LIMIT ?',(key,batch_size)).fetchall()
                    if not rows:
                        db.execute("DELETE FROM catalog_versions WHERE storage_id=? AND id=?",(key,revision))
                        scope=version['scope_id']
                        db.execute("DELETE FROM metadata_scopes WHERE id=? "
                                   "AND NOT EXISTS (SELECT 1 FROM catalog_versions WHERE scope_id=?) "
                                   "AND NOT EXISTS (SELECT 1 FROM shared_metadata WHERE scope=?)",(scope,scope,scope))
                        break
                    db.executemany('DELETE FROM catalog_items WHERE version=? AND seq=?',[(key,r['seq']) for r in rows])
                    removed+=len(rows)
                    # Remove only the metadata touched by this retired/failed batch,
                    # in the same transaction. Shared references remain protected.
                    db.executemany('DELETE FROM shared_metadata WHERE id=? AND NOT EXISTS (SELECT 1 FROM catalog_items i WHERE i.meta_id=shared_metadata.id)',[(mid,) for mid in {r['meta_id'] for r in rows}])
        if keys:self.compact_unused_catalog_pages(2048,wait_ms=300 if max_batches is not None else 1000)
        return removed

    def compact_unused_catalog_pages(self,max_pages=2048,*,wait_ms=300):
        """Reclaim reusable pages without copying the SQLite database."""
        with self.connect() as db:
            db.execute('PRAGMA busy_timeout='+str(int(wait_ms)))
            pagelimit=max(1,min(8192,int(max_pages)))
            before=db.execute('PRAGMA freelist_count').fetchone()[0]
            if before and db.execute('PRAGMA auto_vacuum').fetchone()[0]==2:
                # SQLite yields one row per released page; not draining this
                # cursor frees just one page regardless of the specified limit.
                db.execute('PRAGMA incremental_vacuum('+str(pagelimit)+')').fetchall()
            after=db.execute('PRAGMA freelist_count').fetchone()[0]
            # Includes WAL frames for the deleting transaction even if the
            # database is from an older release without incremental vacuum.
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
            return before>after and after>0

    def reclaim_catalog_space(self, *, failed_stage=None, under_pressure=False):
        """Bounded, best-effort pruning confined to this catalog database.

        A checkpoint may release a large WAL; active readers win rather than
        waiting indefinitely. Do not rewrite the DB with a full VACUUM.
        An interrupted storage failure may leave one known stage as loading.
        Never sweep system temp files: SQLite manages its own temp files,
        and other processes may still be using media work directories.
        """
        def checkpoint():
            with self.connect() as db:
                db.execute('PRAGMA busy_timeout=300')
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
        with suppress(sqlite3.Error,OSError):
            checkpoint()
        if failed_stage is not None:
            owner, revision = failed_stage
            with suppress(sqlite3.Error,OSError):
                with self.connect() as db:
                    db.execute('PRAGMA busy_timeout=300')
                    db.execute("UPDATE catalog_versions SET state='failed' WHERE owner=? AND id=? AND state='loading' "
                               "AND storage_id NOT IN (SELECT version FROM catalog_active)",(owner,revision))
        with suppress(sqlite3.Error,OSError):
            self.collect_inactive(max_batches=24 if under_pressure else 8,batch_size=2000 if under_pressure else 500)
        with suppress(sqlite3.Error,OSError):
            checkpoint()

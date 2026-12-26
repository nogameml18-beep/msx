"""Normalized, bounded metadata for an already authorized movie."""
import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import time
import unicodedata
from collections import OrderedDict
from contextlib import closing, suppress
from datetime import date
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, Request, build_opener

from home_curator import _FixedHostRedirects, title_key
from public_metadata_cache import PUBLIC_METADATA

_YEAR=re.compile(r'(?:18|19|20|21)\d{2}')
_TITLE_YEAR=re.compile(r'[\[(]((?:18|19|20|21)\d{2})[\])]')
_IMAGE=re.compile(r'/[a-zA-Z0-9_-]{1,100}\.jpg')
# This is a cache of public URLs, not the JPEG bodies (bounded in memory).
_POSTER_DISK_BYTES = 8 * 1024 * 1024
_POSTER_DISK_ENTRIES = 8192
_EMPTY=frozenset(('-', '--', '—', 'n/a', 'null', 'none', 'undefined', 'sem título', 'sem sinopse', 'sem sinopse para este título.', 'sinopse não disponível.','[]','{}','sinopse não disponibilizada nesta lista.','sinopse não disponibilizada nesta lista'))
_SENSITIVE=re.compile(r'://|\b(?:token|password|username|api[_-]?key)\s*=',re.I)


def text(value,limit=240,private=()):
    if not isinstance(value,str):return ''
    value=' '.join(value.split())
    if (value.casefold() in _EMPTY or _SENSITIVE.search(value) or
        any(isinstance(secret,str) and secret and
            (re.search(r'(?<!\w)'+re.escape(secret)+r'(?!\w)',value,re.I)
             or len(secret)>=6 and secret.lower() in value.lower()) for secret in private)):
        return ''
    return value[:limit]


def structured_list(value):
    """Accept real JSON arrays, including encoded arrays, or legacy flat names.
    A malformed array/object is not a person name and must not become one.
    """
    if isinstance(value,str):
        candidate=value.strip()
        if not candidate:return []
        if candidate.startswith(('[','{')):
            if len(candidate)>65536:return []
            try:value=json.loads(candidate)
            except (ValueError,TypeError):return []
        else:value=re.split(r'\s*[,;|]\s*',candidate)
    return value if isinstance(value,list) else []


def person_name(value,private=()):
    label=text(value,100,private)
    return label if any(c.isalpha() for c in label) else ''


def string_list(value,private=(),limit=16):
    value=structured_list(value)
    return list(dict.fromkeys(filter(None,(person_name(row.get('name') if isinstance(row,dict) else row,private)
                                           for row in value[:limit]))))


def number(value,minimum,maximum,integer=False):
    if type(value) not in (str,int,float):return None
    try:value=float(value)
    except (ValueError,OverflowError):return None
    if not math.isfinite(value) or not minimum<=value<=maximum:return None
    if integer:return int(value) if value.is_integer() else None
    return round(value,1)


def duration(raw):
    if isinstance(raw,str):
        clock=re.fullmatch(r'(\d{1,2}):([0-5]\d):([0-5]\d)',raw.strip())
        if clock:
            return number(int(clock[1])*60+int(clock[2]),1,600,True)
        minutes=re.fullmatch(r'(\d{1,3})\s*(?:min(?:utos?)?\.?|m)?',raw.strip(),re.I)
        if not minutes:return None
        raw=minutes[1]
    return number(raw,1,600,True)


def genuine_date(raw):
    if not isinstance(raw,str) or not re.fullmatch(r'\d{4}-\d\d-\d\d',raw):return ''
    try:return date.fromisoformat(raw).isoformat()
    except ValueError:return ''


def known_year(item):
    value=str(item.get('year') or '')
    name=item.get('name')
    match=_YEAR.match(value) or _TITLE_YEAR.search(name if isinstance(name,str) else '')
    if match:return match[1] if match.re is _TITLE_YEAR else match[0]
    value=_lookup_tags(name)
    previous=None
    while previous!=value:
        previous=value
        value=_TRAILING_DECORATION.sub('',value).strip()
    end=_YEAR_DECORATION.search(value)
    return (end[1] or end[2]) if end else ''


_QUALITY=r'(?:4k|uhd|2160p|fhd|full[ -]?hd|1080p|hd|720p|sd|480p|dub(?:lado)?|leg(?:endado)?|h[.]?26[45]|hevc|hdr(?:10\+?)?|dolby vision|lancamento)'
_TAG_GROUP=re.compile(r'[\[(]\s*'+_QUALITY+r'(?:\s*[\/|,+]\s*'+_QUALITY+r')*\s*[\])]')
_TRAILING_DECORATION=re.compile(r'(?:\s*[-|:·]\s*|\s+)'+_QUALITY+r'$')
_YEAR_DECORATION=re.compile(r'(?:\s*[\[(]((?:18|19|20|21)\d{2})[\])]|'
                            r'(?:\s+-\s+|\s*\|\s*)((?:18|19|20|21)\d{2}))$')


def folded(value):
    if not isinstance(value,str):return ''
    return ''.join(ch for ch in unicodedata.normalize('NFKD',value[:300].casefold())
                   if not unicodedata.combining(ch))


def actor_name(value):
    return ' '.join(re.findall(r'[^\W_]+',folded(value)))


_LOOKUP_TAGS=re.compile(r'\[\s*(?:l\.?|dub\.|leg\.|dv|cine[^\]\r\n]{0,40}|'
                        r'(?:id|vod|tmdb)\s*[:#-]\s*\d{1,12})\s*\]|\(\s*b\s*\)')
_LOOKUP_PREFIX=re.compile(r'^'+_QUALITY+r'(?:\s+|[|:·-]\s*)')
_LOOKUP_CODE=re.compile(r'^#\d{1,12}\s*(?:[|:·-]\s*)')


def _lookup_tags(value):
    value=folded(value)
    value=''.join(' ' if unicodedata.category(ch) in ('So','Sk','Cf') or ch=='\ufe0f' else ch for ch in value)
    return _TAG_GROUP.sub(' ',_LOOKUP_TAGS.sub(' ',value)).strip()


def lookup_title(value,year=''):
    # Remove explicitly marked provider codes and suffixes. A plain numeric
    # token remains part of the actual title unless actual metadata confirms it
    # is the release year; never strip the entire title "1917" or "2001".
    value=_lookup_tags(value)
    previous=None
    while previous!=value:
        previous=value
        value=_LOOKUP_CODE.sub('',_LOOKUP_PREFIX.sub('',value))
        value=_YEAR_DECORATION.sub('',_TRAILING_DECORATION.sub('',value)).strip(' -|:·')
    if isinstance(year,str) and _YEAR.fullmatch(year) and value.endswith(' '+year):
        value=value[:-len(year)].rstrip()
    return ' '.join(re.findall(r'[^\W_]+',value))


def artwork_detail_matches(item,detail):
    """The caller queried this exact authorized provider ID, never a title scan.
    Refuse contradictory identity/year metadata before accepting its poster.
    """
    if not isinstance(detail,dict) or not detail:return False
    kind=item.get('kind')
    ident=detail.get('series_id' if kind=='series' else 'stream_id')
    if ident not in (None,'') and str(ident)!=str(item.get('id')):return False
    props=item.get('_provider_metadata')
    props=props if isinstance(props,dict) else {}
    def year(row):
        return known_year({'name':row.get('name') or row.get('title'),
            'year':row.get('year') or row.get('releaseDate') or row.get('releasedate')
                    or row.get('release_date') or row.get('first_air_date')})
    left_year=year(item) or year(props);right_year=year(detail)
    if left_year and right_year and left_year!=right_year:return False
    def aliases(row,known):
        return {key for field in ('name','title','original_name','original_title','series_title')
                if (key:=lookup_title(row.get(field),known))}
    left=aliases(item,left_year)|aliases(props,left_year)
    right=aliases(detail,right_year or left_year)
    return not left or not right or bool(left&right)


def actor_title(value):
    value=_TAG_GROUP.sub(' ',folded(value)).strip()
    # When tags follow the release year, remove them before peeling
    # the year; never remove a bare year which may belong to the title.
    previous=None
    while previous!=value:
        previous=value
        value=_YEAR_DECORATION.sub('',_TRAILING_DECORATION.sub('',value)).strip(' -|:·')
    return ' '.join(re.findall(r'[^\W_]+',value))


def actor_matcher(person,films):
    target=actor_name(person)
    aliases={}
    posters=films if isinstance(films,dict) else {}
    for key,year in films or ():
        aliases.setdefault(key,{})[year]=posters.get((key,year),'')
    def credit_matches(row):
        year=known_year(row)
        for name in (row.get('name'),row.get('original_title')):
            possible=aliases.get(actor_title(name),{})
            if year and year in possible:
                yield possible[year]
            elif len(possible)==1 and (not year or '' in possible):
                yield next(iter(possible.values()))
    def match(row):
        fields=row.get('cast') or row.get('actors')
        if isinstance(fields,(list,str)) and target and any(
            target==actor_name(name) for name in string_list(fields,limit=80)
        ):return True
        return any(True for _ in credit_matches(row))
    def poster(row):
        # Only use a poster when the same title/year match supports it.
        # Conflicting localized/original aliases must not choose a random image.
        matches={url for url in credit_matches(row) if url}
        return next(iter(matches)) if len(matches)==1 else ''
    match.poster=poster
    return match


def image(value,size):
    if isinstance(value,str) and _IMAGE.fullmatch(value):
        return 'https://image.tmdb.org/t/p/'+size+value
    return ''


def public_tmdb_art(raw,backdrop=False):
    if not isinstance(raw,str):return ''
    candidate=re.fullmatch(r'https?://image\.tmdb\.org/t/p/(?:[wh]\d+|original)(/[A-Za-z0-9_-]{1,100}\.(?:jpe?g|png|webp|avif))',raw,re.I)
    return 'https://image.tmdb.org/t/p/'+('w780' if backdrop else 'w185')+candidate[1] if candidate else ''


def rows(value,limit):
    return [r for r in value[:limit] if isinstance(r,dict)] if isinstance(value,list) else []


def series_title(value):
    """Remove an episode suffix without merging different series/sequels."""
    return re.split(r'(?i)[\s.\-_]+(?:[st]\d{1,3}\s*[ex]\d{1,6}|\d{1,3}x\d{1,6})(?:\b|[._\-])',
                    str(value or ''),maxsplit=1)[0].strip()


# Coordenadas explícitas de episódio nas grafias reais das listas:
# S01E03 / T01E03 / S01 EP03 / [S01E03] / (S01E03) / 1x03 /
# Temporada 1 Episódio 3. O grupo 7 é episódio sem temporada declarada
# ("Série - Episódio 3", "Série Ep 03", "Série E03"): temporada fica
# None (nunca inventada), mas episódio explícito + título identifica a
# série para agrupar 1 card por série igual no Android e no MSX.
_EPISODE_CODE = re.compile(r'(?:^|[\s._·:|\-\[(])(?:[ST]([0-9]{1,3})[ ._-]*(?:[EX]|EP\.?|EPIS[OÓ]DIO|EPISODE)\s*([0-9]{1,6})|([0-9]{1,3})x([0-9]{1,6})|(?:temporada|season)\s*([0-9]{1,3})[ ._:\-]+(?:epis[oó]dio|episode|ep\.?)\s*([0-9]{1,6})|(?:epis[oó]dio|episode|ep\.?|e)\s*([0-9]{1,6}))(?=$|[\s._·:|\-\])])', re.I)
_EPISODE_LEAD = re.compile(r'^(?:(?:[ST][0-9]{1,3}[ ._-]*[EX][0-9]{1,6}|[0-9]{1,3}x[0-9]{1,6}|(?:epis[oó]dio\s*|E)[0-9]{1,6})(?=$|[\s._·:|\-])[\s._·:|\-]*)+', re.I)
_EPISODE_QUALITY = re.compile(r'(?:\s*[\[(]\s*(?:4k|uhd|2160p|fhd|1080p|720p|hd|hdr10|hdr|dv)\s*[)\]]|\s+(?:2160p|1080p|720p))$', re.I)


def episode_number(value, minimum=0, *, digits=3):
    raw = str(value)
    return int(raw) if re.fullmatch(r'[0-9]{1,'+str(digits)+'}', raw) and int(raw) >= minimum else None


def episode_metadata(name, fields=None):
    """Return provider episode coordinates, never guess from list position."""
    fields = fields or {}
    raw = str(name or '').strip()
    original = _EPISODE_LEAD.sub('', raw).strip()
    # Match the original for titles starting with an explicit SxxExx, then
    # handle imported labels like "E01 · Series - S01E01 - Subtitle".
    source = original
    hit = _EPISODE_CODE.search(source)
    if not hit:
        source = raw
        hit = _EPISODE_CODE.search(source)
    tvg_name=str(fields.get('tvg_name') or '').strip()
    if not hit and tvg_name:
        locator=_EPISODE_CODE.search(tvg_name)
        # A bare EPG/display name may be unrelated. Use it only when it
        # identifies a show AND an explicit episode.
        if locator and tvg_name[:locator.start()].strip(' ._·:|-'):
            hit,source=locator,tvg_name
    title = str(fields.get('series_title') or fields.get('original_title') or '').strip()
    season = episode_number(fields.get('season_number'))
    episode = episode_number(fields.get('episode_number'), 1, digits=6)
    subtitle = str(fields.get('episode_title') or '').strip()
    if hit:
        title = title or source[:hit.start()].strip(' ._·:|-').rstrip('([ ').strip(' ._·:|-')
        if season is None: season = episode_number(hit[1] or hit[3] or hit[5])
        if episode is None: episode = episode_number(hit[2] or hit[4] or hit[6] or hit[7], 1, digits=6)
        subtitle = subtitle or source[hit.end():].strip(' ._·:|-')
        if subtitle in (']',')'):subtitle='' or (raw if source==tvg_name else '')
    subtitle = _EPISODE_LEAD.sub('', subtitle).strip()
    subtitle = _EPISODE_QUALITY.sub('', subtitle).strip()
    return title, season, episode, subtitle or raw


def series_group_identity(name, fields=None):
    """(key, title, season, episode) for explicit episode rows, else None.

    Shared by M3U/Xtream browsing so Android and MSX group identically:
    one card per series when the provider lists episodes as series rows.
    No explicit episode coordinate -> no grouping guess.
    """
    title, season, episode, _label = episode_metadata(name, fields)
    if episode is None or not title:
        return None
    year = known_year(dict(fields or {}, name=title)) or ''
    if year:
        title = re.sub(r'(?:\s*[\[(]' + year + r'[\])]|\s+[-|]\s*' + year + r')$', '', title).strip()
    # Tags de áudio/idioma ((AB), (LEG), [L], DUBLADO...) são variante do
    # mesmo episódio, não outra série: fora da identidade, título fica.
    key_title = re.sub(r'^\s*[\[(]\s*(?:ab|leg|dub|dublado|legendado|l|dual|multi)\s*[\])]\s*', '', title, flags=re.I)
    key_title = re.sub(r'\s*[\[(]\s*(?:ab|leg|dub|dublado|legendado|l|dual|multi)\s*[\])]\s*$', '', key_title, flags=re.I)
    key = actor_name(key_title)
    if not key:
        return None
    return key + '|' + year, title, season, episode


def episode_variant_priority(name, *, height=None, extension=''):
    """Prefer a known broadly playable FHD stream, then HD/unknown, then 4K."""
    height = number(height, 1, 10000, True)
    label = str(name or '')
    if (height and height > 1080) or re.search(r'\b(?:4k|uhd|2160p)\b', label, re.I):
        quality = 3
    elif height == 1080 or re.search(r'\b(?:fhd|1080p)\b', label, re.I):
        quality = 0
    elif (height and height >= 720) or re.search(r'\b(?:hd|720p)\b', label, re.I):
        quality = 1
    else:
        quality = 2
    return quality, str(extension).lower() != 'mp4'


def normalize(item,info=None,tmdb=None,*,private=()):
    provider=info if isinstance(info,dict) else {}
    ingested=item.get('_provider_metadata')
    ingested=ingested if isinstance(ingested,dict) else {}
    movie=tmdb if isinstance(tmdb,dict) else {}
    clean=lambda value,limit=240:text(value,limit,private)

    def source(*names,validate=lambda v:v):
        # An invalid value in an earlier alias must not mask a valid later one.
        for record in (provider,ingested,item):
            for key in names:
                value=validate(record.get(key))
                if value or value==0:return value
        return None

    def names(*keys):
        return source(*keys,validate=lambda v:string_list(v,private))

    def fields(*keys,limit=240):
        return source(*keys,validate=lambda v:clean(v,limit))

    def allowed_art(value):
        if not isinstance(value,str) or len(value)>2048:return ''
        return value if value.startswith(('http://','https://')) else ''

    def arts(value):
        return [url for entry in (value[:4] if isinstance(value,list) else [value])
                if (url:=allowed_art(entry))]

    def year_of(value):
        return known_year({'year':value})

    credits=movie.get('credits') if isinstance(movie.get('credits'),dict) else {}
    crew=rows(credits.get('crew'),120)
    public_cast=[dict(name=name,character=clean(person.get('character'),120),photo=image(person.get('profile_path'),'w185'),
                      **({'id': ident,'tmdb_person_id': ident}
                         if (ident:=number(person.get('id'),1,10**12,True)) else {}))
                 for person in rows(credits.get('cast'),24) if (name:=person_name(person.get('name'),private))]

    def cast_of(raw):
        raw=structured_list(raw)
        cast=[]
        for person in raw[:24]:
            if not isinstance(person,dict):person={'name':person}
            name=person_name(person.get('name'),private)
            if name:
                cast.append(dict(name=name,character=clean(person.get('character'),120),
                                 photo=allowed_art(person.get('photo') or person.get('profile_url'))))
        return cast

    cast=source('cast','actors',validate=cast_of)
    if cast:
        for local in cast:
            matching=[person for person in public_cast if actor_name(person['name'])==actor_name(local['name'])]
            if len(matching)!=1:continue
            match=matching[0]
            for key in ('character','photo','id','tmdb_person_id'):
                if not local.get(key) and match.get(key):local[key]=match[key]
    else:cast=public_cast
    cert=''
    releases=movie.get('release_dates') if isinstance(movie.get('release_dates'),dict) else {}
    for region in rows(releases.get('results'),200):
        if region.get('iso_3166_1')=='BR':
            cert=next((value for row in rows(region.get('release_dates'),32)
                      if (value:=clean(row.get('certification'),20))),'')
            break

    title=fields('name','title') or clean(movie.get('title'))
    provider_release=source('release_date','releasedate','releaseDate',validate=genuine_date)
    provider_year=source('year','release_date','releasedate','releaseDate',validate=year_of) or known_year({'name':title})
    public_release=genuine_date(movie.get('release_date'))
    released=provider_release or (public_release if not provider_year or public_release[:4]==provider_year else '')
    yr=provider_year or released[:4]
    rt=source('duration_minutes','runtime','duration',validate=duration)
    if not rt:
        secs=source('duration_secs',validate=lambda v:number(v,60,36000,True))
        rt=round(secs/60) if secs else duration(movie.get('runtime'))
    rating=source('rating','vote_average',validate=lambda v:number(v,0.1,10))
    if rating is None:
        five=source('rating_5based',validate=lambda v:number(v,0.1,5))
        if five is not None:rating=round(five*2,1)
    votes=source('vote_count',validate=lambda v:number(v,0,10**9,True))
    return dict(title=title,original_title=fields('original_title','o_name') or clean(movie.get('original_title')),
        release_date=released,year=yr,genres=names('genre','genres') or string_list(movie.get('genres'),private),
        runtime_minutes=rt,certification=fields('certification','mpaa','rated',limit=20) or cert or clean(movie.get('certification'),20),
        rating=rating if rating is not None else number(movie.get('vote_average'),0.1,10),
        vote_count=votes if votes is not None else number(movie.get('vote_count'),0,10**9,True),
        countries=names('country','countries','production_countries') or string_list(movie.get('production_countries'),private),
        studios=names('production_company','studios','production_companies') or string_list(movie.get('production_companies'),private),
        tagline=fields('tagline',limit=500) or clean(movie.get('tagline'),500),
        overview=fields('plot','description','overview','synopsis',limit=4000) or clean(movie.get('overview'),4000),
        directors=names('director','directors') or string_list([r for r in crew if r.get('job')=='Director'],private),
        writers=names('writer','writers') or string_list([r for r in crew if r.get('job') in ('Writer','Screenplay','Story')],private),
        cast=cast,backdrop=image(movie.get('backdrop_path'),'w780'),category=clean(item.get('category')),
        backdrop_source=source('backdrop_path','backdrop','backdrops',validate=lambda v:arts(v) if isinstance(v,list) else allowed_art(v)))



class Metadata:
    """Public metadata only: bounded parallelism and positive/negative cache."""
    def __init__(self,capacity=512,clock=time.monotonic):
        self.capacity=capacity
        self.clock=clock
        self.cache=OrderedDict()
        self.lock=threading.Lock()
        self.slots=threading.BoundedSemaphore(4)
        self.pending=set()
        self.pending_events={}
        self.poster_batch=threading.BoundedSemaphore(1)

    def _request(self,endpoint,query,deadline):
        token=os.environ.get('TMDB_READ_ACCESS_TOKEN') or os.environ.get('TMDB_ACCESS_TOKEN')
        key=os.environ.get('TMDB_API_KEY')
        if not (token or key):return None
        time_left=deadline-self.clock()
        if time_left<=0:return None
        headers={'Accept':'application/json'}
        params=dict(query,language='pt-BR')
        if token:headers['Authorization']='Bearer '+token
        else:params['api_key']=key
        request=Request('https://api.themoviedb.org/3/'+endpoint+'?'+urlencode(params),headers=headers)
        with build_opener(HTTPSHandler(),_FixedHostRedirects()).open(request,timeout=min(1.4,time_left)) as reply:
            payload=bytearray()
            while self.clock()<deadline and len(payload)<=512*1024:
                chunk=reply.read1(min(32768,512*1024+1-len(payload)))
                if not chunk:
                    doc=json.loads(payload)
                    return doc if isinstance(doc,dict) else None
                payload.extend(chunk)
        return None

    def _query(self,key,work,*,join_pending=False,positive_ttl=None):
        now=self.clock()
        event=None
        with self.lock:
            old=self.cache.pop(key,None)
            if old and old[0]>now:
                self.cache[key]=old
                return old[1]
            if key in self.pending:
                if not join_pending:return None
                event=self.pending_events.get(key)
                if event is None:return None
            elif not self.slots.acquire(blocking=False):return None
            else:
                self.pending.add(key)
                self.pending_events[key]=threading.Event()
        if event is not None:
            # A visible details request may share the already bounded lookup
            # for the same exact identity rather than return a false absence.
            event.wait(2.6)
            with self.lock:
                result=self.cache.get(key)
                return result[1] if result and result[0]>self.clock() else None
        result=None
        try:
            result=work(now+2.6)
        except (OSError,ValueError,TypeError,AttributeError):
            pass
        finally:
            with self.lock:
                self.pending.discard(key)
                self.slots.release()
                ttl=120 if result is None else positive_ttl(result) if positive_ttl else 21600
                self.cache[key]=(self.clock()+ttl,result)
                finished=self.pending_events.pop(key,None)
                if finished:finished.set()
                while len(self.cache)>self.capacity:self.cache.popitem(last=False)
        return result

    @staticmethod
    def _details_ttl(result):
        credits=result.get('credits')
        # Search-only partial metadata or missing facts should retry sooner.
        return 21600 if result.get('overview') and isinstance(credits,dict) and credits.get('cast') else 120

    def _exact_movie(self,query,year,deadline):
        doc=self._request('search/movie',{'query':query,'include_adult':'false',**({'year':year} if year else {})},deadline)
        exact={}
        for row in rows(doc.get('results'),40) if doc else ():
            ident=number(row.get('id'),1,10**12,True)
            if (ident and row.get('adult') is not True
                and query in (lookup_title(row.get('title')),lookup_title(row.get('original_title')))
                and (not year or genuine_date(row.get('release_date'))[:4]==year)):
                exact[ident]=row
        return next(iter(exact.items())) if len(exact)==1 else (None,None)

    def movie(self,title,year):
        year=known_year({'name':title,'year':year})
        query=lookup_title(title,year)
        if not query:return None
        def fetch(deadline):
            ident,candidate=self._exact_movie(query,year,deadline)
            if not candidate:return None
            detail=self._request('movie/'+str(ident),{'append_to_response':'credits,release_dates'},deadline)
            if detail and detail.get('id')==ident and detail.get('adult') is not True:return detail
            return candidate
        return self._query(('movie',query,year),fetch,join_pending=True,positive_ttl=self._details_ttl)

    def series(self,title,year):
        year=known_year({'name':title,'year':year})
        query=lookup_title(title,year)
        if not query:return None
        def fetch(deadline):
            doc=self._request('search/tv',{'query':query,'include_adult':'false',
                              **({'first_air_date_year':year} if year else {})},deadline)
            exact={}
            for row in rows(doc.get('results'),40) if doc else ():
                ident=number(row.get('id'),1,10**12,True)
                if (ident and row.get('adult') is not True and
                    query in (lookup_title(row.get('name')),lookup_title(row.get('original_name')))
                    and (not year or genuine_date(row.get('first_air_date'))[:4]==year)):
                    exact[ident]=row
            if len(exact)!=1:return None
            ident,candidate=next(iter(exact.items()))
            detail=self._request('tv/'+str(ident),{'append_to_response':'credits,content_ratings'},deadline)
            if detail and detail.get('id')==ident and detail.get('adult') is not True:return detail
            return candidate
        return self._query(('series',query,year),fetch,join_pending=True,positive_ttl=self._details_ttl)

    def hero_art(self,title,year,*,series=False):
        """Search-only, unambiguous public artwork, using the shared lookup budget."""
        year=known_year({'name':title,'year':year})
        query=lookup_title(title,year)
        if not query:return None
        def fetch(deadline):
            if series:
                doc=self._request('search/tv',{'query':query,'include_adult':'false',
                                  **({'first_air_date_year':year} if year else {})},deadline)
                exact={r['id']:r for r in rows(doc.get('results'),40) if number(r.get('id'),1,10**12,True)
                       and r.get('adult') is not True
                       and query in (lookup_title(r.get('name')),lookup_title(r.get('original_name')))
                       and (not year or genuine_date(r.get('first_air_date'))[:4]==year)} if doc else {}
                candidate=next(iter(exact.values())) if len(exact)==1 else None
            else:
                _,candidate=self._exact_movie(query,year,deadline)
            if not candidate:return None
            found={field:url for field,key,size in (('backdrop','backdrop_path','w780'),('poster','poster_path','w185'))
                   if (url:=image(candidate.get(key),size))}
            return found or None
        return self._query(('series-hero' if series else 'movie-hero',query,year),fetch)

    def poster(self,title,year,*,series=False,cache_path=None):
        """Lookup only a public poster, with bounded DNS/API work and disk cache.

        The caller resolves the current authorized catalogue item; this cache
        stores no raw titles, URLs from any provider, or device identifiers.
        """
        year=known_year({'name':title,'year':year})
        query=lookup_title(title,year)
        if not query:return None
        kind='series-poster' if series else 'poster'
        cache_key=hashlib.sha256(json.dumps((kind,query,year),ensure_ascii=False).encode()).hexdigest()
        def disk(poster=None):
            if cache_path is None:return None
            try:
                with closing(sqlite3.connect(cache_path,timeout=.12)) as db, db:
                    db.execute('CREATE TABLE IF NOT EXISTS tmdb_posters (key TEXT PRIMARY KEY, poster TEXT, expires INTEGER)')
                    max_pages=_POSTER_DISK_BYTES // db.execute('PRAGMA page_size').fetchone()[0]
                    writable=db.execute(f'PRAGMA max_page_count={max_pages}').fetchone()[0] <= max_pages
                    now=int(time.time())
                    if poster:
                        if writable:
                            # Keep expired entries out and free the LRU slot
                            # before insertion so a saturated DB can reuse it.
                            db.execute('DELETE FROM tmdb_posters WHERE key=? OR expires<=? OR rowid IN ('
                                       'SELECT rowid FROM tmdb_posters ORDER BY rowid DESC LIMIT -1 OFFSET ?)',
                                       (cache_key,now,_POSTER_DISK_ENTRIES-1))
                            db.execute('INSERT INTO tmdb_posters VALUES(?,?,?)',(cache_key,poster,now+86400))
                        return poster
                    entry=db.execute('SELECT poster,expires FROM tmdb_posters WHERE key=? AND expires>?',(cache_key,now)).fetchone()
                    art=public_tmdb_art(entry[0]) if entry else None
                    if art and writable:
                        # Rowids track recent use without a schema migration,
                        # and the touch does not extend the original expiry.
                        with suppress(sqlite3.Error):
                            db.execute('INSERT OR REPLACE INTO tmdb_posters VALUES(?,?,?)',(cache_key,art,entry[1]))
                    return art or None
            except (OSError,sqlite3.Error):return None
        def fetch(deadline):
            cached=disk()
            if cached:return cached
            shared=public_tmdb_art(PUBLIC_METADATA.get(cache_key))
            if shared:return shared
            if series:
                doc=self._request('search/tv',{'query':query,'include_adult':'false',
                                  **({'first_air_date_year':year} if year else {})},deadline)
                unique={r['id']:r for r in rows(doc.get('results'),40) if number(r.get('id'),1,10**12,True)
                        and r.get('adult') is not True
                        and query in (lookup_title(r.get('name')),lookup_title(r.get('original_name')))
                        and (not year or genuine_date(r.get('first_air_date'))[:4]==year)} if doc else {}
                candidate=next(iter(unique.values())) if len(unique)==1 else None
            else:
                _,candidate=self._exact_movie(query,year,deadline)
            poster=image(candidate.get('poster_path'),'w185') if candidate else ''
            if poster:
                disk(poster)
                PUBLIC_METADATA.put(cache_key,poster)
            return poster or None
        return self._query(('fallback-'+kind,query,year),fetch)

    def related_posters(self,related,*,series=False):
        """At most one public artwork batch, two workers, no N+1 detail calls."""
        if not related or not any(os.environ.get(key) for key in ('TMDB_API_KEY','TMDB_READ_ACCESS_TOKEN','TMDB_ACCESS_TOKEN')):
            return {}
        work=list(dict.fromkeys((lookup_title(row['name'],row['year']),row['year']) for row in related[:8]))
        if not self.poster_batch.acquire(blocking=False):
            return {}
        expires=self.clock()+.85
        result={}
        lock=threading.Lock()
        remaining=[2]
        ready=threading.Event()

        def worker():
            try:
                while self.clock()<expires:
                    with lock:
                        if not work:return
                        query,year=work.pop(0)
                    if not query:continue
                    def fetch(_deadline):
                        if series:
                            doc=self._request('search/tv',{'query':query,'include_adult':'false',
                                              **({'first_air_date_year':year} if year else {})},expires)
                            matches=[row for row in rows(doc.get('results'),40) if row.get('adult') is not True
                                     and query in (lookup_title(row.get('name')),lookup_title(row.get('original_name')))
                                     and (not year or genuine_date(row.get('first_air_date'))[:4]==year)] if doc else []
                            candidate=matches[0] if len(matches)==1 else None
                        else:
                            _,candidate=self._exact_movie(query,year,expires)
                        return image(candidate.get('poster_path'),'w185') if candidate else None
                    poster=self._query(('series-poster' if series else 'poster',query,year),fetch)
                    if poster:
                        with lock:result[(query,year)]=poster
            finally:
                with lock:
                    remaining[0]-=1
                    if not remaining[0]:
                        self.poster_batch.release()
                        ready.set()

        for _ in range(2):
            try:threading.Thread(target=worker,daemon=True).start()
            except RuntimeError:
                with lock:
                    remaining[0]-=1
                    if not remaining[0]:
                        self.poster_batch.release()
                        ready.set()
        ready.wait(.9)
        with lock:return dict(result)

    def actor(self,ident):
        """Return title/year aliases mapped to public posters, an empty map for verified empty credits,
        or None when public metadata is not available."""
        if type(ident) is not int or not 1<=ident<=10**12:return None
        def fetch(deadline):
            data=self._request('person/'+str(ident)+'/movie_credits',{},deadline)
            if (not data or type(data.get('id')) is not int or data['id']!=ident
                or not isinstance(data.get('cast'),list) or len(data['cast'])>1000):return None
            matches={}
            ambiguous=set()
            for row in rows(data['cast'],1000):
                yr=genuine_date(row.get('release_date'))[:4]
                if row.get('adult') is True:continue
                for name in (row.get('title'),row.get('original_title')):
                    key=actor_title(name)
                    if not key:continue
                    alias=(key,yr)
                    poster=image(row.get('poster_path'),'w185')
                    previous=matches.get(alias,'')
                    if previous and poster and poster!=previous:ambiguous.add(alias)
                    matches[alias]=poster or previous
            for alias in ambiguous:matches[alias]=''
            return matches
        return self._query(('actor',ident),fetch)

    def actor_by_name(self,name):
        key=actor_name(name)
        if not key:return None
        def find(deadline):
            data=self._request('search/person',{'query':name,'include_adult':'false'},deadline)
            if not data or not isinstance(data.get('results'),list) or data.get('total_pages',1)!=1:return None
            ids={ident for row in rows(data['results'],40)
                 if row.get('adult') is not True and actor_name(row.get('name'))==key
                 and (ident:=number(row.get('id'),1,10**12,True))}
            return next(iter(ids)) if len(ids)==1 else None
        ident=self._query(('actor-name',key),find)
        return self.actor(ident) if ident else None

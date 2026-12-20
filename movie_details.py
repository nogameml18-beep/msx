"""Normalized, bounded metadata for an already authorized movie."""
import json
import math
import os
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from datetime import date
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, Request, build_opener

from home_curator import _FixedHostRedirects, title_key

_YEAR=re.compile(r'(?:18|19|20|21)\d{2}')
_TITLE_YEAR=re.compile(r'[\[(]((?:18|19|20|21)\d{2})[\])]')
_IMAGE=re.compile(r'/[a-zA-Z0-9_-]{1,100}\.jpg')
_SENSITIVE=re.compile(r'://|\b(?:token|password|username|api[_-]?key)\s*=',re.I)


def text(value,limit=240,private=()):
    if not isinstance(value,str):return ''
    value=' '.join(value.split())
    if (_SENSITIVE.search(value) or
        any(isinstance(secret,str) and secret and
            (re.search(r'(?<!\w)'+re.escape(secret)+r'(?!\w)',value,re.I)
             or len(secret)>=6 and secret.lower() in value.lower()) for secret in private)):
        return ''
    return value[:limit]


def string_list(value,private=(),limit=16):
    if isinstance(value,str):value=re.split(r'\s*[,;|]\s*',value)
    if not isinstance(value,list):return []
    return list(dict.fromkeys(filter(None,(text(row.get('name') if isinstance(row,dict) else row,100,private)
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
    return (match[1] if match.re is _TITLE_YEAR else match[0]) if match else ''


_QUALITY=r'(?:4k|uhd|2160p|fhd|full[ -]?hd|1080p|hd|720p|sd|480p|dub(?:lado)?|leg(?:endado)?|h[.]?26[45]|hevc|hdr(?:10\+?)?|dolby vision|lancamento)'
_TAG_GROUP=re.compile(r'[\[(]\s*'+_QUALITY+r'(?:\s*[\/|,+]\s*'+_QUALITY+r')*\s*[\])]')
_TRAILING_DECORATION=re.compile(r'(?:\s*[-|:·]\s*|\s+)'+_QUALITY+r'$')
_YEAR_DECORATION=re.compile(r'\s*[\[(](?:18|19|20|21)\d{2}[\])]$')


def folded(value):
    if not isinstance(value,str):return ''
    return ''.join(ch for ch in unicodedata.normalize('NFKD',value[:300].casefold())
                   if not unicodedata.combining(ch))


def actor_name(value):
    return ' '.join(re.findall(r'[^\W_]+',folded(value)))


_LOOKUP_TAGS=re.compile(r'\[\s*(?:l|(?:id|vod|tmdb)\s*[:#-]\s*\d{1,12})\s*\]')
_LOOKUP_PREFIX=re.compile(r'^'+_QUALITY+r'(?:\s+|[|:·-]\s*)')
_LOOKUP_CODE=re.compile(r'^#\d{1,12}\s*(?:[|:·-]\s*)')


def lookup_title(value):
    # Keep real numerals (1917, 2001, Blade Runner 2049) and only strip
    # explicitly marked provider codes, presentation symbols and quality tags.
    value=folded(value)
    value=''.join(' ' if unicodedata.category(ch) in ('So','Sk','Cf') or ch=='\ufe0f' else ch for ch in value)
    value=_TAG_GROUP.sub(' ',_LOOKUP_TAGS.sub(' ',value)).strip()
    previous=None
    while previous!=value:
        previous=value
        value=_LOOKUP_CODE.sub('',_LOOKUP_PREFIX.sub('',value))
        value=_YEAR_DECORATION.sub('',_TRAILING_DECORATION.sub('',value)).strip(' -|:·')
    return ' '.join(re.findall(r'[^\W_]+',value))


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
    return re.split(r'(?i)[\s.\-_]+(?:[st]\d{1,3}\s*[ex]\d{1,3}|\d{1,3}x\d{1,3})(?:\b|[._\-])',
                    str(value or ''),maxsplit=1)[0].strip()


def normalize(item,info=None,tmdb=None,*,private=()):
    provider=info if isinstance(info,dict) else {}
    movie=tmdb if isinstance(tmdb,dict) else {}
    p=lambda *names:next((provider[n] for n in names if provider.get(n) not in (None,'',[])),None)
    clean=lambda value,limit=240:text(value,limit,private)
    trusted_title=clean(item.get('name')) or 'Sem título'
    credits=movie.get('credits') if isinstance(movie.get('credits'),dict) else {}
    crew=rows(credits.get('crew'),120)
    cast=[dict(name=name,character=clean(person.get('character'),120),photo=image(person.get('profile_path'),'w185'),
               **({'id': ident,'tmdb_person_id': ident} if (ident:=number(person.get('id'),1,10**12,True)) else {}))
          for person in rows(credits.get('cast'),24) if (name:=clean(person.get('name'),100))]
    if not cast:
        local_cast=p('cast','actors') or item.get('cast') or item.get('actors')
        for person in rows(local_cast,24):
            name=clean(person.get('name'),100)
            if name:cast.append(dict(name=name,character=clean(person.get('character'),120),photo=''))
        if not cast:cast=[dict(name=name,character='',photo='') for name in string_list(local_cast,private,24)]
    cert=''
    releases=movie.get('release_dates') if isinstance(movie.get('release_dates'),dict) else {}
    for region in rows(releases.get('results'),200):
        if region.get('iso_3166_1')=='BR':
            cert=next((value for row in rows(region.get('release_dates'),32)
                      if (value:=clean(row.get('certification'),20))),'')
            break
    released=genuine_date(movie.get('release_date')) or genuine_date(p('release_date','releasedate','releaseDate'))
    yr=released[:4] or known_year({'year':p('year','releasedate','releaseDate') or item.get('year'),'name':trusted_title})
    rt=duration(movie.get('runtime')) or duration(p('duration_minutes','runtime','duration'))
    if not rt:
        secs=number(p('duration_secs'),60,36000,True)
        rt=round(secs/60) if secs else None
    rating=number(movie.get('vote_average'),0.1,10)
    if rating is None:rating=number(p('rating','vote_average'),0.1,10)
    return dict(title=clean(movie.get('title')) or clean(p('name','title')) or trusted_title,
        original_title=clean(movie.get('original_title')) or clean(p('original_title','o_name')),
        release_date=released,year=yr,genres=string_list(movie.get('genres') or p('genre','genres'),private),
        runtime_minutes=rt,certification=cert or clean(p('certification','mpaa'),20),
        rating=rating,vote_count=number(movie.get('vote_count') or p('vote_count'),0,10**9,True),
        countries=string_list(movie.get('production_countries') or p('country','countries'),private),
        studios=string_list(movie.get('production_companies') or p('production_company','studios'),private),
        tagline=clean(movie.get('tagline') or p('tagline'),500),
        overview=clean(movie.get('overview'),4000) or clean(p('plot','description','overview'),4000),
        directors=string_list([r for r in crew if r.get('job')=='Director'],private) or string_list(p('director'),private),
        writers=string_list([r for r in crew if r.get('job') in ('Writer','Screenplay','Story')],private) or string_list(p('writer','writers'),private),
        cast=cast,backdrop=image(movie.get('backdrop_path'),'w780'),category=clean(item.get('category')),
        backdrop_source=provider.get('backdrop_path') or provider.get('backdrop') or provider.get('backdrops'))


class Metadata:
    """Public metadata only: bounded parallelism and positive/negative cache."""
    def __init__(self,capacity=512,clock=time.monotonic):
        self.capacity=capacity
        self.clock=clock
        self.cache=OrderedDict()
        self.lock=threading.Lock()
        self.slots=threading.BoundedSemaphore(4)
        self.pending=set()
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

    def _query(self,key,work):
        now=self.clock()
        with self.lock:
            old=self.cache.pop(key,None)
            if old and old[0]>now:
                self.cache[key]=old
                return old[1]
            if key in self.pending or not self.slots.acquire(blocking=False):return None
            self.pending.add(key)
        result=None
        try:
            result=work(now+2.6)
        except (OSError,ValueError,TypeError,AttributeError):
            pass
        finally:
            with self.lock:
                self.pending.discard(key)
                self.slots.release()
                self.cache[key]=(self.clock()+(21600 if result is not None else 120),result)
                while len(self.cache)>self.capacity:self.cache.popitem(last=False)
        return result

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
        query=lookup_title(title)
        if not query:return None
        def fetch(deadline):
            ident,candidate=self._exact_movie(query,year,deadline)
            if not candidate:return None
            detail=self._request('movie/'+str(ident),{'append_to_response':'credits,release_dates'},deadline)
            if detail and detail.get('id')==ident and detail.get('adult') is not True:return detail
            return candidate
        return self._query(('movie',query,year),fetch)

    def series(self,title,year):
        query=lookup_title(title)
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
        return self._query(('series',query,year),fetch)

    def related_posters(self,related,*,series=False):
        """At most one public artwork batch, two workers, no N+1 detail calls."""
        if not related or not any(os.environ.get(key) for key in ('TMDB_API_KEY','TMDB_READ_ACCESS_TOKEN','TMDB_ACCESS_TOKEN')):
            return {}
        work=list(dict.fromkeys((lookup_title(row['name']),row['year']) for row in related[:8]))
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

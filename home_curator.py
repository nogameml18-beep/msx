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
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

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
        try:
            address=ipaddress.ip_address(name)
            return bool(address.is_global and not address.is_reserved and
                not (address.version==6 and (address.ipv4_mapped or address.sixtofour or
                     address.teredo or address in ipaddress.ip_network('64:ff9b::/96') or
                     address in ipaddress.ip_network('64:ff9b:1::/48'))))
        except ValueError:return True
    except ValueError:return False


def number(value):
    try:
        x=float(value)
        return x if math.isfinite(x) else 0
    except (ValueError,TypeError,OverflowError):
        return 0


_SHORT_CATEGORY = re.compile(r'\b(?:mini[ -]?dramas?|micro[ -]?dramas?|short[ -]?dramas?|shorts?|curtas?(?:[ -]+metragens?)?|trailers?|teasers?|clipes?)\b')
_RELEASE_CATEGORY = re.compile(r'\b(?:lancamentos?|estreias?|ineditos?|novidades?|new releases?|premieres?)\b')
_HOME_VARIANT_TAG = re.compile(r'\[\s*(?:[^\]]{0,30}\b)?(?:hdr10\+?|hdr|dv|dublado|legendado|dual audio|multi audio|4k|1080p|720p)\s*\]',re.I)
_HOME_SERIES_EP = re.compile(r'(?i)[\s.\-_]+(?:[st]\d{1,3}\s*[ex]\d{1,3}|\d{1,3}x\d{1,3})(?:\b|[._\-])')
HOME_MAX_ROWS = 144


def category_label(item):
    return str(item.get('category_name') or item.get('category') or '')


def noisy_category(item):
    return bool(_SHORT_CATEGORY.search(title_key(category_label(item))))


def release_category(item):
    return bool(_RELEASE_CATEGORY.search(title_key(category_label(item))))


def home_title_key(item):
    """One display identity per title, not one for every encode or episode."""
    raw=str(item.get('name') or '')
    if item.get('kind')=='series':
        raw=str(item.get('series_title') or _HOME_SERIES_EP.split(raw,maxsplit=1)[0])
    raw=_HOME_VARIANT_TAG.sub(' ',raw)
    return title_key(raw)


def home_dedup_key(row):
    name=home_title_key(row)
    if row.get('kind')=='series':
        return row.get('series_key') or (name,str(row.get('year') or ''))
    return name


def item_identity(row):
    value=row.get('id') if row.get('id') is not None else row.get('seq')
    return str(value) if isinstance(value,(int,str)) and not isinstance(value,bool) else ''


def article_art(item, relay_art=None):
    """Input only: actual playlist URL or opaque relay original, never a TMDB probe."""
    from artwork_thumbs import playlist_candidates, PREFIX, TOKEN, provider_url
    # The same title is ranked twice: once with authorized provider originals
    # (server prewarm) and again after they become private JPEG grants. An
    # opaque ticket is not an artless title. Otherwise the two passes warm
    # different Top 10s, and a real list can open with nine blank cards.
    for label,field in (('poster','thumb'),('backdrop','backdrop_thumb')):
        if item.get(label+'_source') in ('playlist','tmdb_fallback'):
            for ref in (item.get(field),item.get(label+'_url')):
                if isinstance(ref,str) and ref.startswith(PREFIX) and TOKEN.fullmatch(ref[len(PREFIX):]):return 2
    candidates=playlist_candidates(item)+playlist_candidates(item,backdrop=True)
    for art in candidates:
        if valid_art(art) or provider_url(art,tmdb=True):return 2
        if relay_art and relay_art(art):return 1
    return 0


def rank(rows, kind, tmdb, now=None, limit=72, *, relay_art=None, include_without_art=False,premium=False):
    if kind not in _CURATED:return []
    if now is None:now=time.time()
    local={title_key(alias):max(38,57-i)
           for i,entry in enumerate(_CURATED[kind]) for alias in entry.split('|')}
    best={}
    for position,item in enumerate(rows):
        if not isinstance(item,dict) or item.get('kind')!=kind:continue
        art=article_art(item,relay_art) if premium else (
            2 if valid_art(item.get('logo')) else 1 if relay_art and relay_art(item.get('logo')) else 0)
        if not (art or include_without_art):continue
        name=home_title_key(item) if premium else title_key(item.get('name'))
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
        order=((art>0, not noisy_category(item), art,score,-position) if premium else (art,score,-position))
        # The same base title within a rail is one result, not a list of encodes.
        dedup=home_dedup_key(item) if premium else name
        if dedup not in best or order>best[dedup][0]:
            best[dedup]=(order,item)
    return [item for _,item in sorted(best.values(),key=lambda pair:pair[0],reverse=True)[:limit]]


def home_selection(rows,kind,*,relay_art=None,include_without_art=False,now=None):
    """Keep the old flat top buffer first, then real release/category buffers.

    A large rating-biased global scan must not starve subsequent shelves. The
    result stays bounded and contains original playback identities only.
    """
    records=[row for row in rows if isinstance(row,dict) and row.get('kind')==kind and item_identity(row)]
    options=dict(relay_art=relay_art,include_without_art=include_without_art,premium=True,now=now)
    ranked=rank(records,kind,{},limit=HOME_MAX_ROWS,**options)
    selected=OrderedDict()
    titles=set()
    def add(values):
        for row in values:
            identity=item_identity(row)
            title=home_dedup_key(row)
            if len(selected)>=HOME_MAX_ROWS:return
            if identity not in selected and title not in titles:
                selected[identity]=row
                titles.add(title)
    # Release candidates are genuinely marked by the list, not given a
    # fabricated date. Global top remains compatible with current clients.
    add(ranked[:16])
    # Preserve actual category memberships even when a title also occurs in
    # another category; release variants with real art win the release rail.
    releases=rank((row for row in records if release_category(row)),kind,{},limit=15,**options)
    add(releases)
    groups=OrderedDict()
    for row in records:
        label=category_label(row)
        if label:groups.setdefault(label,[]).append(row)
    ordered=sorted(groups,key=lambda label:(not release_category({'category':label}),noisy_category({'category':label}),-len(groups[label]),label))
    for label in ordered[:8]:
        add(rank(groups[label],kind,{},limit=15,**options))
    add(ranked)
    return list(selected.values())


def hero_pool(rows):
    """Order potential Hero sources, never elevate noise over real titles."""
    clean=[row for row in rows if not noisy_category(row)]
    short=[row for row in rows if noisy_category(row)]
    return sorted(clean,key=lambda row:not bool(row.get('_relay_backdrop') or row.get('backdrop')))+short


def top10(rows,kind,now=None):
    """Top 10 Filmes/Séries reais do catálogo ativo.

    Critério (somente dados reais, nenhum número inventado): o ranking
    premium já existente — curadoria editorial de títulos que estejam de
    fato na lista, nota real do provedor quando houver, recência real de
    ``added_at`` e categoria de lançamento/populares da própria lista.
    Arte da lista é desempate (título com capa primeiro), nunca critério
    principal; sem nota/recência, vale a ordem real do catálogo.
    Popularidade TMDB continua desligada (ver ``home_background``).
    Canais ao vivo nunca entram: ``rank`` só aceita o ``kind`` pedido.
    """
    return rank(rows,kind,{},now=now,limit=10,premium=True,
                include_without_art=True)


def home_layout(rows,kind,now=None):
    """Compact stage-2 shelf references to the same authorized response rows."""
    rows=[r for r in rows if r.get('kind')==kind and item_identity(r)]
    now=time.time() if now is None else now
    def references(values,limit):
        result=[]
        for row in values:
            key=item_identity(row)
            if key not in result:result.append(key)
            if len(result)>=limit:break
        return result
    # Art verification is independent of title rank. Keep shelves populated
    # with real titles even if one origin is temporarily unavailable.
    ordered=sorted(rows,key=lambda r: (r.get('poster_available') is True,
        r.get('poster_source')=='playlist', not noisy_category(r)),reverse=True)
    verified=[r for r in hero_pool(rows) if
              (r.get('poster_available') is True and (r.get('poster_url') or r.get('thumb') or r.get('logo'))) or
              (r.get('backdrop_available') is True and (r.get('backdrop_url') or r.get('backdrop_thumb') or r.get('backdrop')))]
    clean=[r for r in verified if not noisy_category(r)]
    groups=OrderedDict()
    for row in ordered:
        category=category_label(row)
        if category:groups.setdefault(category,[]).append(row)
    recent=sorted((r for r in ordered if 0<=now-number(r.get('added_at'))<=30*86400),
                  key=lambda r:number(r.get('added_at')),reverse=True)
    # Home só Top 10 (pedido explícito): sem Lançamentos, sem categorias
    # e sem prateleiras pessoais. As chaves vazias mantêm o contrato do
    # cliente; as abas Filmes/Séries/Ao vivo/Futebol não usam este layout.
    return {'hero_candidates':references(clean or verified,6),
            'top':references(top10(rows,kind,now=now),10),
            'releases':[],
            'recently_added':[],
            'categories':[]}


class HomeHeroWarmup:
    """Bounded asynchronous verification, not a per-title details fan-out."""
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.active=set()
        self.recent=OrderedDict()
        self.fallback=OrderedDict()
        self.workers=ThreadPoolExecutor(max_workers=2,thread_name_prefix='home-hero-verify')
        self.poster_workers=ThreadPoolExecutor(max_workers=2,thread_name_prefix='home-poster-warm')
        self.poster_active=set()
        self.poster_recent=OrderedDict()
        self.attempted=OrderedDict()

    def request_posters(self,cache,scope,kind,rows,*,credentials=(),valid=lambda:True):
        from artwork_thumbs import playlist_candidates, select_playlist_art, playlist_art_available
        from media_delivery import thumbnail_enabled, EGRESS
        from parental_categories import adult_category, adult_metadata
        if not thumbnail_enabled() or not EGRESS.allows(1):return False
        key=(*scope,kind)
        # Admission happens before any image/cache scan. Repeated status polls
        # do not add a second job or touch the origin.
        with self.lock:
            if key in self.poster_active or len(self.poster_active)>=4 or self.clock()<self.poster_recent.get(key,-1):return False
            self.poster_active.add(key)
            self.poster_recent[key]=self.clock()+30
            self.poster_recent.move_to_end(key)
            while len(self.poster_recent)>128:self.poster_recent.popitem(last=False)
        def work():
            try:
                if not valid():return
                # Only the two ten-title opening rails are eagerly prepared.
                # Other catalogue covers resolve on demand with the same cache.
                family=[row for row in rows if row.get('kind')==kind and not (
                    row.get('adult') or adult_category(row.get('category_name') or row.get('category','')) or adult_metadata(row))]
                for row in top10(family,kind):
                    if not valid() or not EGRESS.allows(1):break
                    sources=playlist_candidates(row)
                    if sources and not playlist_art_available(cache,sources,scope,credentials=credentials,series_poster=kind=='series',movie_poster=kind=='movie'):
                        select_playlist_art(cache,sources,scope,credentials=credentials,verify=True,series_poster=kind=='series',movie_poster=kind=='movie',priority='warm')
            finally:
                with self.lock:
                    self.poster_active.discard(key)
        try:self.poster_workers.submit(work)
        except RuntimeError:
            with self.lock:self.poster_active.discard(key)
            return False
        return True

    @staticmethod
    def fallback_key(scope,kind,row):
        return (*scope,kind,str(row.get('category') or row.get('category_name') or ''),item_identity(row),home_title_key(row),str(row.get('year') or ''))

    def remembered(self,scope,kind,row):
        key=self.fallback_key(scope,kind,row)
        with self.lock:
            entry=self.fallback.get(key)
            if entry and entry[0]>self.clock():
                self.fallback.move_to_end(key)
                return entry[1]
            if entry:self.fallback.pop(key,None)
        return None

    def remember(self,scope,kind,row,verified):
        with self.lock:
            key=self.fallback_key(scope,kind,row)
            self.fallback[key]=(self.clock()+(600 if verified else 30),verified)
            self.fallback.move_to_end(key)
            while len(self.fallback)>96:self.fallback.popitem(last=False)

    def apply_fallback(self,cache,scope,kind,row,*,credentials=()):
        from artwork_thumbs import select_playlist_art, playlist_art_available
        # Fill only the missing field. A confirmed provider backdrop is not a
        # substitute for a portrait poster on Top 10. Pending provider art
        # never authorizes replacement. Legacy global pending fails closed.
        if row.get('artwork_pending') and not (row.get('poster_pending') or row.get('backdrop_pending')):return
        remembered=self.remembered(scope,kind,row)
        if not remembered:return
        for label,wide,field in (('poster',False,'logo'),('backdrop',True,'backdrop')):
            if row.get(label+'_source')!='none' or row.get(label+'_pending'):continue
            source=remembered.get(label)
            if not source or not playlist_art_available(cache,[source],scope,credentials=credentials,backdrop=wide,series_poster=kind=='series' and not wide,movie_poster=kind=='movie' and not wide):continue
            ref,status=select_playlist_art(cache,[source],scope,credentials=credentials,backdrop=wide,series_poster=kind=='series' and not wide,movie_poster=kind=='movie' and not wide)
            if status!='playlist' or not ref:continue
            row[field if not ref.startswith('/api/device/artwork-thumb/') else ('backdrop_thumb' if wide else 'thumb')]=ref
            row[label+'_source']='tmdb_fallback'
            row[label+'_available']=True

    def _recent_attempt(self,scope,kind,row,label):
        with self.lock:return self.attempted.get((*self.fallback_key(scope,kind,row),label),-1)>self.clock()

    def _remember_attempt(self,scope,kind,row,label):
        with self.lock:
            key=(*self.fallback_key(scope,kind,row),label)
            self.attempted[key]=self.clock()+30
            self.attempted.move_to_end(key)
            while len(self.attempted)>256:self.attempted.popitem(last=False)

    def request(self,cache,scope,kind,rows,*,credentials=(),metadata=None,valid=lambda:True):
        from artwork_thumbs import playlist_candidates, select_playlist_art, playlist_art_available
        from media_delivery import thumbnail_enabled, EGRESS
        from movie_details import public_tmdb_art
        from parental_categories import adult_category,adult_metadata
        if not thumbnail_enabled() or not EGRESS.allows(1) or not valid():return False
        key=(*scope,kind)
        with self.lock:
            if key in self.active:return True
        def permitted(r):
            return r.get('kind')==kind and not (r.get('adult') or adult_category(r.get('category_name') or r.get('category','')) or adult_metadata(r) or adult_metadata(r.get('_provider_metadata')))
        family=[r for r in rows if permitted(r)]
        ordered=[];seen=set()
        # First actual Top 10 posters, then bounded Hero candidates. A good
        # Hero no longer stops missing covers farther down the visible rail.
        hero_rows=hero_pool(family)[:6]
        hero_keys={self.fallback_key(scope,kind,r) for r in hero_rows}
        for row in top10(family,kind)+hero_pool(family)[:12]:
            if not permitted(row):continue
            ident=self.fallback_key(scope,kind,row)
            if ident not in seen:seen.add(ident);ordered.append(row)
        def options(wide=False):
            return dict(credentials=credentials,backdrop=wide,series_poster=kind=='series' and not wide,movie_poster=kind=='movie' and not wide)
        candidates=[]
        for row in ordered:
            poster=playlist_candidates(row)
            wide=playlist_candidates(row,backdrop=True)
            poster_good=playlist_art_available(cache,poster,scope,**options())
            # Existing provider poster wins. Only warm a real backdrop; no
            # optional TMDB request just to decorate an already-covered card.
            if poster_good:
                if wide and not playlist_art_available(cache,wide,scope,**options(True)) and not self._recent_attempt(scope,kind,row,'backdrop'):
                    _,state=select_playlist_art(cache,wide,scope,**options(True))
                    if state!='none':candidates.append((row,wide,True))
            else:
                _,state=select_playlist_art(cache,poster,scope,**options())
                if state!='none':
                    # Keep the existing Hero-wide-first priority when the
                    # list supplies both real choices. The same worker then
                    # checks its portrait; no competing background flight.
                    if (wide and self.fallback_key(scope,kind,row) in hero_keys
                            and not playlist_art_available(cache,wide,scope,**options(True))
                            and not self._recent_attempt(scope,kind,row,'backdrop')):
                        _,wide_state=select_playlist_art(cache,wide,scope,**options(True))
                        if wide_state!='none':candidates.append((row,wide,True))
                        elif not self._recent_attempt(scope,kind,row,'poster'):candidates.append((row,poster,False))
                    elif not self._recent_attempt(scope,kind,row,'poster'):candidates.append((row,poster,False))
                elif metadata and self.remembered(scope,kind,row) is None:
                    candidates.append((row,[],False))
            if len(candidates)>=3:break
        if not candidates:return False
        with self.lock:
            if key in self.active:return True
            # A native poll during this short cooldown must keep polling while
            # another visible card is still eligible. Negative/cache pending
            # candidates have their own bounded cooldown and cannot starve it.
            if len(self.active)>=4 or self.clock()<self.recent.get(key,-1):return True
            self.active.add(key)
            self.recent[key]=self.clock()+30
            while len(self.recent)>128:self.recent.popitem(last=False)
        def work():
            try:
                for row,sources,is_wide in candidates:
                    if not valid() or not EGRESS.allows(1):break
                    if sources:
                        _,status=select_playlist_art(cache,sources,scope,verify=True,priority='warm',**options(is_wide))
                        if is_wide:
                            self._remember_attempt(scope,kind,row,'backdrop')
                            if not valid():break
                            poster=playlist_candidates(row)
                            if playlist_art_available(cache,poster,scope,**options()):continue
                            if self._recent_attempt(scope,kind,row,'poster'):continue
                            _,state=select_playlist_art(cache,poster,scope,**options())
                            if state!='none':
                                _,status=select_playlist_art(cache,poster,scope,verify=True,priority='warm',**options())
                            else:status='none'
                        if status!='none':
                            self._remember_attempt(scope,kind,row,'poster')
                            continue
                        # Definitive failure of all authorized poster choices
                        # is sufficient; pending/429/timeouts never reach this.
                    if not metadata or not valid():continue
                    found=metadata.hero_art(str(row.get('series_title') or row.get('name') or ''),
                                            str(row.get('year') or ''),series=kind=='series')
                    verified={}
                    if isinstance(found,dict):
                        for label,wide in (('poster',False),('backdrop',True)):
                            if not valid():break
                            # A good or pending original backdrop is preserved
                            # independently of the missing poster.
                            original=playlist_candidates(row,backdrop=wide)
                            _,state=select_playlist_art(cache,original,scope,**options(wide))
                            if state!='none':continue
                            source=public_tmdb_art(found.get(label),backdrop=wide)
                            if not source:continue
                            _,status=select_playlist_art(cache,[source],scope,verify=True,priority='warm',**options(wide))
                            if status=='playlist' and playlist_art_available(cache,[source],scope,**options(wide)):
                                verified[label]=source
                    if valid():self.remember(scope,kind,row,verified)
            finally:
                with self.lock:
                    self.active.discard(key)
                    self.recent[key]=self.clock()+3
        try:self.workers.submit(work)
        except RuntimeError:
            with self.lock:self.active.discard(key)
            return False
        return True


HOME_HERO_WARMUP=HomeHeroWarmup()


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

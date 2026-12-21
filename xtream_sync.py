"""Validate a staged Xtream catalog without changing playback or the active list."""
import contextlib
import hashlib
import hmac
import json
import math
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

from parental_categories import adult_category
from xtream_direct import (KINDS, MAX_RESPONSE, SAFE_EXT, SAFE_ID,
                            category_identifier, vod_row_category)

MAX_ITEMS=250000
MAX_REQUESTS=1024
MAX_STAGED_BYTES=64*1024*1024
DEFAULT_SECONDS=180
_COUNT_KEYS=('stream_count','channel_count','streams_count','num_streams','total_streams')
_TEMPORARY=(408,425,500,502,503,504)
_BULK_UNSUPPORTED=(400,404,405,413,422,501)


class CatalogSyncError(ValueError):
    """Stable diagnostics; never include provider URLs or credentials."""
    TEXT={'rate_limited':'O provedor limitou a sincronização. Catálogo anterior preservado.',
          'temporary':'O provedor não concluiu a sincronização. Catálogo anterior preservado.',
          'incomplete':'O provedor retornou um catálogo incompleto. Catálogo anterior preservado.',
          'capacity':'O catálogo excede os limites de sincronização. Catálogo anterior preservado.',
          'unauthorized':'O acesso ao provedor não está autorizado. Catálogo anterior preservado.'}

    def __init__(self,code,retry_after=None):
        super().__init__(self.TEXT[code])
        self.code=code
        self.retry_after=retry_after


class ProviderCatalogHTTP(ValueError):
    """Only emitted by the trusted source transport."""
    def __init__(self,status,retry_after=None):
        super().__init__('Resposta HTTP do provedor indisponível.')
        self.status=status
        self.retry_after=retry_after


class _UnsupportedBulk(ValueError):
    pass


def _retry_after(value,wall_time=time.time):
    if type(value) is int and value>=0:return value
    if not isinstance(value,str) or len(value)>100:return None
    value=value.strip()
    if re.fullmatch(r'[0-9]{1,10}',value):return int(value)
    try:
        moment=parsedate_to_datetime(value)
        if moment.tzinfo is not None:return max(0,math.ceil(moment.timestamp()-wall_time()))
    except (ValueError,TypeError,OSError,OverflowError):
        pass
    return None


def _expected(row):
    observed=set()
    for key in _COUNT_KEYS:
        value=row.get(key)
        if type(value) in (str,int) and re.fullmatch(r'[0-9]{1,8}',str(value)):
            observed.add(int(value))
    if len(observed)>1:raise CatalogSyncError('incomplete')
    return next(iter(observed),None)


def _categories(kind,raw):
    if not isinstance(raw,list):raise CatalogSyncError('incomplete')
    found={}
    for entry in raw:
        if not isinstance(entry,dict):raise CatalogSyncError('incomplete')
        try:ident=category_identifier(kind,entry.get('category_id'))
        except ValueError:raise CatalogSyncError('incomplete') from None
        name=entry.get('category_name')
        if not isinstance(name,str) or not name.strip():raise CatalogSyncError('incomplete')
        expected=_expected(entry)
        item=dict(category_id=ident,category_name=name)
        if expected is not None:item['stream_count']=expected
        if ident in found and found[ident]!=item:raise CatalogSyncError('incomplete')
        found[ident]=item
    return found


def _explicit_categories(kind,row,names,adult_ids):
    if not isinstance(row,dict):return None
    primary=row.get('category_id')
    if kind!='live':
        category=vod_row_category(row,names,adult_ids)
        if category:return [category]
        return None
    aliases=row.get('category_ids',[])
    if not isinstance(aliases,list) or len(aliases)>32:return None
    claimed=[]
    for value in ([primary] if primary not in (None,'') else [])+aliases:
        try:ident=category_identifier(kind,value)
        except ValueError:return None
        if ident not in names:return None
        if ident not in claimed:claimed.append(ident)
    return claimed or None


def _rows(kind,raw,names,*,category=None,strict=True):
    if not isinstance(raw,list) or len(raw)>MAX_ITEMS:return None
    id_key=KINDS[kind][2]
    allowed=tuple(names)
    adults=frozenset(n for n,data in names.items() if adult_category(data['category_name']))
    by_category={n:{} for n in ([category] if category is not None else allowed)}
    for row in raw:
        claimed=_explicit_categories(kind,row,names,adults)
        if claimed is None:
            if not strict and isinstance(row,dict):
                # A scoped endpoint may ignore its filter. Discard clearly
                # unrelated categories, never a malformed member of this one.
                values=[row.get('category_id')]+(row['category_ids'] if isinstance(row.get('category_ids'),list) else [])
                if values and values[0] not in (None,'') and all(str(x).strip()!=category for x in values):continue
            return None
        ident=str(row.get(id_key,''))
        if category is not None and category not in claimed:continue
        if not SAFE_ID.fullmatch(ident) or not isinstance(row.get('name'),str) or not row['name'].strip():
            return None
        if kind=='movie' and not SAFE_EXT.fullmatch(str(row.get('container_extension') or 'mp4')):return None
        fields=('name','title','original_title','stream_icon','cover','poster','logo','num','channel_number',
                'added','last_modified','year','releaseDate','releasedate','rating','rating_5based','genre',
                'duration','plot','backdrop_path','backdrop','backdrops','seasons_count','season_count','seasons',
                'container_extension','tmdb_id','cast','actors','director','resolution','width','height',
                'video_codec','audio_codec')
        core={key:row[key] for key in fields if key in row}
        if kind!='live':
            # Preserve the same optional native playback hints, not arbitrary
            # nested provider fields or any playback authorization.
            def track_hints(value):
                return {k:value[k] for k in ('codec_name','width','height') if k in value} if isinstance(value,dict) else {}
            for track in ('video','audio'):
                if row.get(track):core[track]=track_hints(row[track])
            info=row.get('info')
            if isinstance(info,dict):
                core['info']={key:info[key] for key in ('width','height','resolution') if key in info}
                for track in ('video','audio'):
                    if info.get(track):core['info'][track]=track_hints(info[track])
        core[id_key]=ident
        if kind=='live' and len(claimed)>1:core['category_ids']=claimed
        for key in claimed:
            if key not in by_category:continue
            normalized=dict(core,category_id=key)
            existing=by_category[key].get(ident)
            if existing is not None and existing!=normalized:return None
            by_category[key][ident]=normalized
    return {key:list(rows.values()) for key,rows in by_category.items()}


@dataclass
class PreparedXtream:
    counts: dict
    category_counts: dict
    pages: dict

    @property
    def total(self):return sum(self.counts.values())

    @property
    def empty_verified(self):return self.total==0

    @property
    def digest(self):
        digest=hashlib.sha256()
        for (action,params),payload in sorted(self.pages.items()):
            key=json.dumps((action,params),separators=(',',':')).encode()
            digest.update(hashlib.sha256(key).digest())
            digest.update(hashlib.sha256(payload).digest())
        return digest.hexdigest()


class XtreamPreparer:
    """One bounded staged request at a time; share upstream cooldown by account."""
    def __init__(self,clock=time.monotonic,sleep=time.sleep,wall_time=time.time):
        self.clock,self.sleep,self.wall_time=clock,sleep,wall_time
        self.lock=threading.Lock()
        self.cooldowns=OrderedDict()
        self.slot=threading.BoundedSemaphore(1)

    def _endpoint(self,adapter,deadline):
        from catalog_jobs import open_catalog
        if adapter.opener is not open_catalog:return adapter.opener
        def report(status,value):
            raise ProviderCatalogHTTP(status,value)
        @contextlib.contextmanager
        def source(url):
            remaining=deadline-self.clock()
            if remaining<=0:raise CatalogSyncError('temporary')
            with open_catalog(url,timeout=min(7,remaining),seconds=remaining,on_status=report) as stream:
                yield stream
        return source

    def prepare(self,adapter,source,*,progress=None,max_items=MAX_ITEMS,seconds=DEFAULT_SECONDS):
        # Only use a previously allowlisted source supplied by the caller.
        account=(source.get('base'),source.get('auth'))
        scope=hashlib.sha256(json.dumps(account,sort_keys=True).encode()).digest()
        if not self.slot.acquire(blocking=False):raise CatalogSyncError('temporary',2)
        try:return self._prepare(adapter,source,scope,progress,max_items,seconds)
        finally:self.slot.release()

    def _prepare(self,adapter,source,scope,progress,max_items,seconds):
        deadline=self.clock()+max(1,min(seconds,DEFAULT_SECONDS))
        opener=self._endpoint(adapter,deadline)
        spent=0;last=-100;pages={};counts={};category_counts={};staged=0
        def save(action,params,value):
            nonlocal staged
            payload=json.dumps(value,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()
            staged+=len(payload)
            if staged>MAX_STAGED_BYTES or params and len(payload)>MAX_RESPONSE:raise CatalogSyncError('capacity')
            pages[(action,tuple(sorted(params.items())))]=payload

        def consume_budget():
            nonlocal spent,last
            with self.lock:pause=self.cooldowns.get(scope)
            now=self.clock()
            if pause and pause[0]>now:
                raise CatalogSyncError(pause[1],math.ceil(pause[0]-now))
            delay=max(0,last+.18-now)
            if spent>=MAX_REQUESTS:raise CatalogSyncError('capacity')
            if now+delay>=deadline:raise CatalogSyncError('temporary')
            if delay:self.sleep(delay)
            spent+=1;last=self.clock()

        def remember(code,delay):
            with self.lock:
                self.cooldowns.pop(scope,None)
                self.cooldowns[scope]=(self.clock()+delay,code)
                while len(self.cooldowns)>128:self.cooldowns.popitem(last=False)

        def query(action=None,*,optional_bulk=False,**params):
            for attempt in range(2):
                consume_budget()
                try:
                    _raw,value=adapter._request(source,action,max_bytes=MAX_RESPONSE,opener=opener,**params)
                    if self.clock()>=deadline:raise CatalogSyncError('temporary')
                    return value
                except ProviderCatalogHTTP as error:
                    retry=_retry_after(error.retry_after,self.wall_time)
                    if error.status==429:
                        delay=max(1,retry if retry is not None else 60)
                        remember('rate_limited',delay)
                        # Scoped fallback is permitted only after the provider's
                        # cooldown on this same account has elapsed. Never use a
                        # different account/origin to sidestep that limit.
                        if optional_bulk and not params and delay<=5 and self.clock()+delay<deadline:
                            self.sleep(delay)
                            raise _UnsupportedBulk() from None
                        raise CatalogSyncError('rate_limited',delay) from None
                    if error.status in (401,403):raise CatalogSyncError('unauthorized') from None
                    if optional_bulk and error.status in _BULK_UNSUPPORTED:raise _UnsupportedBulk() from None
                    if error.status not in _TEMPORARY:raise CatalogSyncError('incomplete') from None
                    if retry and retry>2:
                        remember('temporary',retry)
                        raise CatalogSyncError('temporary',retry) from None
                    delay=max(1,retry or 0)
                except CatalogSyncError:
                    raise
                except (OSError,TimeoutError):
                    delay=1
                except ValueError as error:
                    if optional_bulk and str(error) in ('Resposta Xtream inválida',
                            'Resposta do provedor muito grande; use categoria menor ou modo M3U'):
                        raise _UnsupportedBulk() from None
                    if str(error)=='Resposta do provedor muito grande; use categoria menor ou modo M3U':
                        raise CatalogSyncError('capacity') from None
                    if str(error) not in ('Falha de conexão com a origem do catálogo','Tempo limite de importação atingido'):
                        raise CatalogSyncError('incomplete') from None
                    delay=1
                if attempt or self.clock()+delay>=deadline:
                    raise CatalogSyncError('temporary',delay) from None
                self.sleep(delay)

        auth=query()
        user=auth.get('user_info') if isinstance(auth,dict) else None
        if not isinstance(user,dict) or str(user.get('auth'))!='1' or str(user.get('status','')).lower()!='active':
            raise CatalogSyncError('unauthorized')
        for kind,(category_action,item_action,id_key) in KINDS.items():
            categories=_categories(kind,query(category_action))
            expected={key:_expected(row) for key,row in categories.items()}
            names={key:dict(row) for key,row in categories.items()}
            scoped=None
            if not categories:
                # With no group list, verify that this kind really has no rows;
                # there is no category available for an authoritative fallback.
                try:ungrouped=query(item_action,optional_bulk=True)
                except _UnsupportedBulk:raise CatalogSyncError('incomplete') from None
                if not isinstance(ungrouped,list) or ungrouped:raise CatalogSyncError('incomplete')
                scoped={}
            # Without known counts even a nonempty bulk may be truncated.
            if categories and all(total is not None for total in expected.values()):
                try:candidate=_rows(kind,query(item_action,optional_bulk=True),names)
                except _UnsupportedBulk:candidate=None
                if candidate is not None and all(len(candidate[key])==total for key,total in expected.items()):
                    scoped=candidate
            if scoped is None:
                scoped={}
                for key in categories:
                    response=query(item_action,category_id=key)
                    candidate=_rows(kind,response,names,category=key,strict=False)
                    if candidate is None or expected[key] is not None and len(candidate[key])!=expected[key]:
                        raise CatalogSyncError('incomplete')
                    scoped[key]=candidate[key]
            unique={}
            for key,rows in scoped.items():
                for row in rows:unique.setdefault(row[id_key],row)
                save(item_action,{'category_id':key},rows)
                categories[key]['stream_count']=len(rows)
            counts[kind]=len(unique)
            if sum(counts.values())>max_items:raise CatalogSyncError('capacity')
            category_counts[kind]={key:len(rows) for key,rows in scoped.items()}
            save(category_action,{},list(categories.values()))
            all_rows=(list(unique.values()) if kind=='live'
                      else [row for rows in scoped.values() for row in rows])
            save(item_action,{},all_rows)
            if progress:progress(sum(counts.values()))
        return PreparedXtream(counts,category_counts,pages)


def migrate_snapshot(db):
    # Individual DDL statements preserve the caller's transaction.
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_sync_meta(
        owner TEXT PRIMARY KEY, revision TEXT NOT NULL, digest TEXT NOT NULL, summary TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_sync_pages(
        owner TEXT NOT NULL, revision TEXT NOT NULL, action TEXT NOT NULL,
        params TEXT NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(owner,revision,action,params)
    ) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_sync_live_categories(
        owner TEXT NOT NULL, revision TEXT NOT NULL, category TEXT NOT NULL, label TEXT NOT NULL, total INTEGER NOT NULL,
        PRIMARY KEY(owner,revision,category)
    ) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_sync_live_chunks(
        owner TEXT NOT NULL, revision TEXT NOT NULL, category TEXT NOT NULL, first INTEGER NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(owner,revision,category,first)
    ) WITHOUT ROWID""")

    # Removal or replacement through an older application path must not leave
    # unreachable staged data consuming the hosted catalogue volume.
    operations=(
        ("delete", "AFTER DELETE ON direct_playlists"),
        ("update", "AFTER UPDATE OF revision ON direct_playlists WHEN OLD.revision<>NEW.revision"),
    )
    for event,clause in operations:
        db.execute("CREATE TRIGGER IF NOT EXISTS xtream_sync_retire_"+event+" "+clause+" BEGIN "
                   +" ".join("DELETE FROM "+table+" WHERE owner=OLD.owner AND revision=OLD.revision;"
                             for table in ('xtream_sync_pages','xtream_sync_meta','xtream_sync_live_chunks','xtream_sync_live_categories'))
                   +" END")


def _params_key(params):
    return json.dumps(tuple(sorted(params.items() if isinstance(params,dict) else params)),separators=(',',':'))


def queued_refresh_source(source):
    """Rebuild the protected source reference only from settled server config."""
    from xtream_direct import source_from_m3u
    url=source['base']+'/get.php?'+urlencode(dict(source['auth'],type='m3u_plus',output=source['output']))
    if source_from_m3u(url)!=source:raise CatalogSyncError('unauthorized')
    return url


def canonical_cat_key(kind,category):
    return kind+':'+category_identifier(kind,category)


def save_snapshot(db,owner,revision,snapshot):
    """Publish in the caller's transaction alongside its active revision."""
    delete_snapshot(db,owner)
    summary=dict(counts=snapshot.counts,total=snapshot.total,empty_verified=snapshot.empty_verified,
                 categories={kind:{key:dict(cat_key=canonical_cat_key(kind,key),count=count)
                                   for key,count in rows.items()}
                             for kind,rows in snapshot.category_counts.items()})
    db.execute('INSERT INTO xtream_sync_meta VALUES (?,?,?,?)',
               (owner,revision,snapshot.digest,json.dumps(summary,separators=(',',':'))))
    db.executemany('INSERT INTO xtream_sync_pages VALUES (?,?,?,?,?)',
        [(owner,revision,action,_params_key(params),data) for (action,params),data in snapshot.pages.items()])
    cat_rows=json.loads(snapshot.pages[('get_live_categories',())])
    for cat in cat_rows:
        key=cat['category_id']
        rows=json.loads(snapshot.pages[('get_live_streams',(('category_id',key),))])
        db.execute('INSERT INTO xtream_sync_live_categories VALUES (?,?,?,?,?)',
                   (owner,revision,key,cat['category_name'],len(rows)))
        db.executemany('INSERT INTO xtream_sync_live_chunks VALUES (?,?,?,?,?)',
            [(owner,revision,key,start,json.dumps(rows[start:start+100],ensure_ascii=False,separators=(',',':')).encode())
             for start in range(0,len(rows),100)])


def delete_snapshot(db,owner):
    for table in ('xtream_sync_pages','xtream_sync_meta','xtream_sync_live_chunks','xtream_sync_live_categories'):
        db.execute('DELETE FROM '+table+' WHERE owner=?',(owner,))


def _managed(db,owner,revision,summary=False):
    columns="s.digest,s.summary" if summary else "1"
    return db.execute("""SELECT """+columns+""" FROM xtream_sync_meta s JOIN direct_playlists d
        ON d.owner=s.owner AND d.revision=s.revision WHERE s.owner=? AND s.revision=?""",
        (owner,revision)).fetchone()


def lookup_summary(connect,owner,revision):
    with connect() as db:row=_managed(db,owner,revision,summary=True)
    if row is None:return None
    summary=json.loads(row[1])
    return dict(summary,digest=row[0],revision=revision)


def lookup_snapshot(connect,owner,revision,action,params):
    if action not in _SNAPSHOT_ACTIONS:return None
    with connect() as db:
        db.execute('BEGIN')
        if _managed(db,owner,revision) is None:return None
        row=db.execute("""SELECT payload FROM xtream_sync_pages WHERE owner=? AND revision=? AND action=? AND params=?""",
            (owner,revision,action,_params_key(params))).fetchone()
    # Missing managed catalog operations do not silently change the selected source.
    if row is None:raise CatalogSyncError('incomplete')
    try:decoded=json.loads(row[0])
    except (TypeError,ValueError,UnicodeError):raise CatalogSyncError('incomplete') from None
    if not isinstance(decoded,list):raise CatalogSyncError('incomplete')
    return row[0],decoded


def lookup_live_window(connect,owner,revision,category,start,limit):
    with connect() as db:
        db.execute('BEGIN')
        if _managed(db,owner,revision) is None:return None
        cat=db.execute("""SELECT label,total FROM xtream_sync_live_categories
            WHERE owner=? AND revision=? AND category=?""",(owner,revision,category)).fetchone()
        if not cat:raise ValueError('Categoria não autorizada')
        first=start//100*100
        chunks=db.execute("""SELECT payload FROM xtream_sync_live_chunks
            WHERE owner=? AND revision=? AND category=? AND first IN (?,?)
            ORDER BY first""",(owner,revision,category,first,first+100)).fetchall()
    rows=[row for chunk in chunks for row in json.loads(chunk[0])]
    items=rows[start-first:start-first+limit]
    if len(items)!=max(0,min(limit,cat[1]-start)):raise CatalogSyncError('incomplete')
    return cat[0],cat[1],items


_SNAPSHOT_ACTIONS=frozenset(action for category,items,_ in KINDS.values() for action in (category,items))


def install_validated(adapter,owner,revision,source,snapshot):
    """Best-effort accelerate real pages after transaction; never modify SQLite."""
    fingerprint=hmac.digest(adapter.secret,json.dumps(source,sort_keys=True).encode(),'sha256')
    size=sum(len(data) for data in snapshot.pages.values())
    with adapter.lock:
        adapter._invalidate_locked(owner)
        if size>adapter.cache_bytes:return False
        while adapter.cache and adapter.used+size>adapter.cache_bytes:
            _,(_,evicted)=adapter.cache.popitem(last=False)
            adapter.used-=len(evicted);adapter.metrics['evictions']+=1
        stamp=time.monotonic()
        for (action,params),data in snapshot.pages.items():
            adapter.cache[(owner,revision,fingerprint,action,params)]=(stamp,data)
        adapter.used+=size
    return True

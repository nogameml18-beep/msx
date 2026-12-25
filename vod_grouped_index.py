"""Derived VOD browsing work index; never changes physical playback references."""
import hashlib, json, re, unicodedata, threading, time
from functools import lru_cache
from movie_details import episode_metadata, known_year, text as safe_text
from parental_categories import adult_category, adult_metadata

Q={'4K':'4K','UHD':'4K','2160P':'4K','FHD':'Full HD','FULLHD':'Full HD','1080P':'Full HD','HD':'HD','720P':'HD','SD':'SD','480P':'SD'}
A={'DUB':'dublado','DUBLADO':'dublado','DUBLADA':'dublado','DUAL':'dual','DUALAUDIO':'dual','ORIGINAL':'original'}
S={'L':'legendado','LEG':'legendado','LEGENDADO':'legendado','LEGENDADA':'legendado'}
YEAR=re.compile(r'\s*[\[(]((?:19|20)\d\d)[\])]\s*$')
WRAPPED=re.compile(r'\s*[\[(]([^\[\]()]+)[\])]\s*$')
LEADING=re.compile(r'^\s*[\[(]([^\[\]()]+)[\])]\s*')
TAIL=re.compile(r'(?:\s+|\s*[|:·–—]\s*)(4K|UHD|2160P|FHD|FULL\s*HD|1080P|HD|720P|SD|480P|DUBLAD[OA]|LEGENDAD[OA]|DUAL(?:\s+AUDIO)?)\s*$',re.I)
def h(*parts):return hashlib.sha256(json.dumps(parts,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def norm(value):return ' '.join(unicodedata.normalize('NFC',str(value or '')).casefold().split())
def tags(value):
    key=re.sub(r'[\s.-]+','',str(value).upper())
    return Q.get(key,''),A.get(key,''),S.get(key,'')
@lru_cache(maxsize=8192)
def split_title(name):
    title=str(name or '').strip();year=q=a=s=''
    while title:
        y=YEAR.search(title)
        if y and not year:year=y[1];title=title[:y.start()].strip();continue
        m=WRAPPED.search(title) or TAIL.search(title);leading=False
        if not m:m=LEADING.search(title);leading=True
        if not m:break
        quality,audio,sub=tags(m[1])
        if not any((quality,audio,sub)):break
        q=q or quality;a=a or audio;s=s or sub
        title=(title[m.end():] if leading else title[:m.start()]).strip(' |:·–—')
    return title or name,year,q,a,s

def describe(kind,name,category,metadata,locator):
    fields=metadata if isinstance(metadata,dict) else {}
    title,season,episode,label=episode_metadata(name,fields) if kind=='series' else (name,None,None,name)
    title=title or name
    clean,year,q,a,s=split_title(title);clean=safe_text(clean) or 'Sem título'
    year=str(known_year(dict(fields,name=title)) or year)
    _,_,q2,a2,s2=split_title(name)
    q=q or q2 or tags(fields.get('quality',''))[0];a=a or a2 or tags(fields.get('language',''))[1];s=s or s2 or tags(fields.get('language',''))[2]
    for token in re.split(r'[|/,:·]',str(category or '')):
        tq,ta,ts=tags(token.strip());q=q or tq;a=a or ta;s=s or ts
    adult=int(adult_category(category) or adult_metadata(fields))
    tmdb=str(fields.get('tmdb_id') or '');imdb=str(fields.get('imdb_id') or '')
    if kind=='series' and episode is not None:
        tmdb=str(fields.get('series_tmdb_id') or '');imdb=str(fields.get('series_imdb_id') or '')
    tmdb=tmdb if re.fullmatch(r'[1-9]\d{0,14}',tmdb) else ''
    imdb=imdb.lower() if re.fullmatch(r'tt\d{5,15}',imdb,re.I) else ''
    pid=str(fields.get('series_id') or '') if kind=='series' else ''
    pid=pid if re.fullmatch(r'[1-9]\d{0,17}',pid) else ''
    hint=norm(str(category)+' '+str(fields.get('genre') or ''));media=''
    if re.search(r'\b(?:anime|anim[eé]s|animes|animação|animation)\b',hint):media='animation'
    if re.search(r'\blive[ -]?action\b',hint):media='live-action'
    base=h(kind,norm(clean),year,media,adult)
    strong='tmdb:'+tmdb if tmdb else 'imdb:'+imdb if imdb else 'provider:'+pid if pid else ''
    if not year and not strong:
        base=h(kind,norm(title),media,adult,'legacy-series') if kind=='series' and episode is not None else h(kind,locator,'unknown')
    try:seconds=int(fields.get('duration_secs') or 0)
    except (TypeError,ValueError):seconds=0
    seconds=seconds if 1<=seconds<=36000 else 0
    return base,strong,tmdb,imdb,pid,int(bool(year)),int(bool(q or a or s)),clean,year,adult,q,a,s,season,episode,safe_text(label),seconds*1000

def schema(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS catalog_vod_group_members(
        version INTEGER NOT NULL,seq INTEGER NOT NULL,kind TEXT NOT NULL,category TEXT NOT NULL,
        base TEXT NOT NULL,strong TEXT NOT NULL,tmdb TEXT NOT NULL,imdb TEXT NOT NULL,provider TEXT NOT NULL,
        known_year INTEGER NOT NULL,tagged INTEGER NOT NULL,title TEXT NOT NULL,year TEXT NOT NULL,
        adult INTEGER NOT NULL,quality TEXT NOT NULL,audio TEXT NOT NULL,subtitles TEXT NOT NULL,
        season INTEGER,episode INTEGER,label TEXT NOT NULL,duration_ms INTEGER NOT NULL,work TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(version,seq),FOREIGN KEY(version,seq) REFERENCES catalog_items(version,seq) ON DELETE CASCADE
      ) WITHOUT ROWID;
      CREATE INDEX IF NOT EXISTS cat_vod_work ON catalog_vod_group_members(version,kind,work,adult,category,seq);
      CREATE INDEX IF NOT EXISTS cat_vod_category ON catalog_vod_group_members(version,kind,category,adult,work);
      CREATE INDEX IF NOT EXISTS cat_vod_base ON catalog_vod_group_members(version,base);
      CREATE TABLE IF NOT EXISTS catalog_vod_group_ready(version INTEGER PRIMARY KEY REFERENCES catalog_versions(storage_id) ON DELETE CASCADE) WITHOUT ROWID;
      CREATE TABLE IF NOT EXISTS catalog_vod_group_optin(owner TEXT PRIMARY KEY) WITHOUT ROWID;
    """)

def ready(db,key):
    return db.execute('SELECT 1 FROM catalog_vod_group_ready WHERE version=?',(key,)).fetchone() is not None

def insert_batch(db,key,rows):
    db.executemany('INSERT INTO catalog_vod_group_members VALUES ('+','.join('?'*21)+",'')",
        [(key,row['seq'],row['kind'],row['category'],*describe(row['kind'],row['name'],row['category'],json.loads(row['info']) if row['info'] else {},row['seq'])) for row in rows])

def finish(db,key):
    # A temporary primary-key table prevents a correlated scan per entry.
    db.execute('CREATE TEMP TABLE wv_vod_clusters(base TEXT PRIMARY KEY,tmdbs INTEGER,imdbs INTEGER,providers INTEGER,strengths INTEGER,only_id TEXT,undifferentiated INTEGER,labelled INTEGER) WITHOUT ROWID')
    db.execute("""INSERT INTO wv_vod_clusters SELECT base,COUNT(DISTINCT NULLIF(tmdb,'')),COUNT(DISTINCT NULLIF(imdb,'')),COUNT(DISTINCT NULLIF(provider,'')),COUNT(DISTINCT NULLIF(strong,'')),MIN(NULLIF(strong,'')),SUM(CASE WHEN kind='movie' AND tagged=0 AND strong='' THEN 1 ELSE 0 END),MAX(tagged)
      FROM catalog_vod_group_members WHERE version=? GROUP BY base""",(key,))
    db.execute("""UPDATE catalog_vod_group_members AS m SET work=(SELECT CASE
       WHEN c.tmdbs>1 OR c.imdbs>1 OR c.providers>1 OR c.strengths>1 THEN CASE WHEN m.strong<>'' THEN m.base||'|'||m.strong||'|'||m.tmdb||'|'||m.imdb||'|'||m.provider ELSE m.base||'|seq:'||m.seq END
       WHEN m.strong<>'' THEN m.base||'|'||m.strong
       WHEN c.only_id IS NOT NULL AND m.known_year=1 AND c.labelled=1 AND c.undifferentiated<=1 THEN m.base||'|'||c.only_id
       WHEN m.kind='series' AND m.episode IS NOT NULL THEN m.base||CASE WHEN m.known_year=0 THEN '|legacy:' ELSE '' END
       WHEN m.known_year=1 AND c.labelled=1 AND c.undifferentiated<=1 THEN m.base
       ELSE m.base||'|seq:'||m.seq END FROM wv_vod_clusters c WHERE c.base=m.base) WHERE version=?""",(key,))
    db.execute('DROP TABLE wv_vod_clusters')
    db.execute('INSERT INTO catalog_vod_group_ready VALUES (?)',(key,))

def raw_rows(db,key,after):
    return db.execute("""SELECT i.seq,i.kind,i.category,m.name,p.info FROM catalog_items i
       JOIN shared_metadata m ON m.id=i.meta_id LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq
       WHERE i.version=? AND i.seq>? AND i.kind IN ('movie','series') ORDER BY i.seq LIMIT 1000""",(key,after)).fetchall()

def build_stage(store,db,key,owner,check,guard=None):
    """Prebuild only owners that requested native grouping; raw web-only
    imports pay no index cost. The stage is not visible until publication."""
    if not db.execute('SELECT 1 FROM catalog_vod_group_optin WHERE owner=?',(owner,)).fetchone() or ready(db,key):return
    after=0
    while True:
        with db:
            check(db)
            rows=raw_rows(db,key,after)
            if guard:guard(db=db)
            if not rows:
                finish(db,key)
                if guard:guard(db=db)
                return
            insert_batch(db,key,rows);after=rows[-1]['seq']
            if guard:guard(db=db)

class Pending(ValueError):pass
_LOCK=threading.Lock()
_ACTIVE=set()
_RETRY={}
def request_retrofit(store,owner,revision):
    """Only one retrofit per process. Short batches, check current revision
    before every write. No ready marker until complete; old API never reads it."""
    identity=(store.path,owner,revision)
    with _LOCK:
        if _ACTIVE or _RETRY.get(identity,0)>time.monotonic():return
        _ACTIVE.add(identity)
    def worker():
        try:
            with store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                current=store._active(db,owner)
                if not current or current['id']!=revision:return
                key=current['storage_id']
                if ready(db,key):return
                db.execute('INSERT OR IGNORE INTO catalog_vod_group_optin VALUES (?)',(owner,))
                db.execute('DELETE FROM catalog_vod_group_members WHERE version=?',(key,))
            after=0
            while True:
                with store.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    current=store._active(db,owner)
                    if not current or current['id']!=revision or current['storage_id']!=key:return
                    if ready(db,key):return
                    rows=raw_rows(db,key,after)
                    guard=store.series_budget_guard
                    if guard:guard(db=db)
                    if not rows:
                        finish(db,key)
                        if guard:guard(db=db)
                        return
                    insert_batch(db,key,rows);after=rows[-1]['seq']
                    if guard:guard(db=db)
        except Exception:
            with _LOCK:
                _RETRY.clear();_RETRY[identity]=time.monotonic()+30
        finally:
            with _LOCK:_ACTIVE.discard(identity)
    threading.Thread(target=worker,daemon=True,name='vod-group-retrofit').start()

def scope(store,db,owner,revision):
    current=store._active(db,owner)
    if not current or current['id']!=revision:raise ValueError('Lista alterada; atualize o catálogo')
    key=current['storage_id']
    if not ready(db,key):
        request_retrofit(store,owner,revision)
        raise Pending('Preparando versões do catálogo')
    db.execute('BEGIN')
    current=store._active(db,owner)
    if not current or current['id']!=revision or current['storage_id']!=key:raise ValueError('Lista alterada; atualize o catálogo')
    return key

def public_work(owner,row):
    work=row['work']
    return h('wv-vod-work-v1',owner,work,row['version'] if '|seq:' in work or '|legacy:' in work else None)

def reference(owner,row,episode=False):
    out={'seq':row['seq'],'id':row['seq'],'kind':'episode' if episode else row['kind'],'category':row['category'],
        'name':row['label'] if episode else row['title'],'work_key':public_work(owner,row),'adult':bool(row['adult']),'alignment':'unknown'}
    for field,value in [('year',row['year']),('variant_quality',row['quality']),('variant_audio',row['audio']),('variant_subtitles',row['subtitles']),('duration_ms',row['duration_ms'])]:
        if value:out[field]=value
    if episode:
        season=row['season'] if row['season'] is not None else 1
        out.update(season=str(season),episode=str(row['episode']),series_title=row['title'],episode_key=h(out['work_key'],season,row['episode']))
    return out

def browse(store,owner,revision,kind,category,*,order='az',query='',offset=0,limit=60,recent_only=False,parental_filter=False,adult_category_open=False,relay_art=False,cat_key=None,category_keys=False):
    if kind not in ('movie','series') or order not in ('az','za','recent','year','rating'):raise ValueError('Tipo ou ordenação inválida')
    limit=max(1,min(100,int(limit)));offset=max(0,min(2**31-1,int(offset)))
    from catalog_store import catalog_category_key,playlist_revision_hash,normalize
    with store.connect() as db:
        key=scope(store,db,owner,revision)
        category=store._category_key(db,owner,revision,key,kind,category,cat_key)
        base=[key,kind];family=' AND adult=0' if parental_filter else ''
        groups=[dict(id=r[0],name=r[0],count=r[1]) for r in db.execute('SELECT category,COUNT(DISTINCT work) FROM catalog_vod_group_members WHERE version=? AND kind=?'+family+' GROUP BY category ORDER BY MIN(seq)',base)]
        if category not in (None,'') and category not in {g['id'] for g in groups}:raise ValueError('Categoria não autorizada')
        catalog_total=db.execute('SELECT COUNT(DISTINCT work) FROM catalog_vod_group_members WHERE version=? AND kind=?'+family,base).fetchone()[0]
        where='version=? AND kind=?'+family;args=base[:]
        if category not in (None,''):where+=' AND category=?';args.append(category)
        for term in re.findall(r'[^\W_]+',normalize(str(query)[:180])):
            where+=" AND (instr(wv_normalize(title),?)>0 OR instr(wv_normalize(quality||CASE quality WHEN 'Full HD' THEN ' FHD 1080p' WHEN '4K' THEN ' UHD 2160p' WHEN 'HD' THEN ' 720p' ELSE '' END||' '||audio||' '||subtitles||' '||year),?)>0)";args.extend((term,term))
        grouped='SELECT work,MIN(seq) AS seq,MAX(seq) AS newest,COUNT(*) AS variants FROM catalog_vod_group_members WHERE '+where+' GROUP BY work'
        if recent_only:grouped+=' ORDER BY newest DESC LIMIT 96'
        total=db.execute('SELECT COUNT(*) FROM ('+grouped+')',args).fetchone()[0] if query or recent_only or category else catalog_total
        order_by={'az':'wv_normalize(m.title),m.seq','za':'wv_normalize(m.title) DESC,m.seq','recent':'g.newest DESC,m.seq','year':'m.year DESC,wv_normalize(m.title),m.seq','rating':'wv_normalize(m.title),m.seq'}[order]
        rows=db.execute('WITH g AS MATERIALIZED ('+grouped+''') SELECT m.*,g.variants,sm.logo,i.private_logo,p.info
            FROM g CROSS JOIN catalog_vod_group_members m ON m.version=? AND m.seq=g.seq
            CROSS JOIN catalog_items i ON i.version=m.version AND i.seq=m.seq
            CROSS JOIN shared_metadata sm ON sm.id=i.meta_id
            LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq
            ORDER BY '''+order_by+' LIMIT ? OFFSET ?',(*args,key,limit,offset)).fetchall()
        items=[]
        for row in rows:
            item=reference(owner,row);item['category_name']=row['category']
            if kind=='movie':
                item['variants_count']=db.execute('SELECT COUNT(*) FROM catalog_vod_group_members WHERE version=? AND kind=? AND work=?'+family,(key,kind,row['work'])).fetchone()[0]
                item['logo']=row['logo'] if not row['private_logo'] else ''
                if relay_art:item['_relay_logo']=row['private_logo'] or row['logo'];item['_art_metadata']=row['info']
            else:
                art=db.execute('SELECT poster,backdrop FROM catalog_series_cards WHERE version=? AND seq=?',(key,row['seq'])).fetchone()
                item['logo']=''
                if art and relay_art:item.update(_relay_logo=art['poster'],_relay_backdrop=art['backdrop'])
            items.append(item)
        if relay_art:store._relay_backdrops(items)
        store._scrub_artwork_rows(db,key,items)
        result={'version':revision,'vod_groups':True,'categories':groups,'catalog_total':catalog_total,'recent_total':min(96,catalog_total),'total':total,'items':items,'next':offset+len(items) if items and offset+len(items)<total else None}
        if category_keys:
            result['playlist_revision_hash']=playlist_revision_hash(owner,revision)
            for group in groups:group['cat_key']=catalog_category_key(owner,revision,kind,group['id'])
        return result

def variants(store,owner,revision,kind,seq,*,parental_filter=True,offset=0,limit=36):
    if kind not in ('movie','episode') or type(seq) is not int or seq<=0:raise ValueError('Referência inválida')
    limit=max(1,min(100,int(limit)));offset=max(0,min(2**31-1,int(offset)))
    with store.connect() as db:
        key=scope(store,db,owner,revision)
        anchor=db.execute('SELECT * FROM catalog_vod_group_members WHERE version=? AND seq=?',(key,seq)).fetchone()
        if not anchor or anchor['kind']!=('series' if kind=='episode' else kind) or parental_filter and anchor['adult']:return None
        where='version=? AND kind=? AND work=?';args=[key,anchor['kind'],anchor['work']]
        if parental_filter:where+=' AND adult=0'
        if kind=='episode':
            if anchor['episode'] is None:return None
            where+=' AND COALESCE(season,1)=? AND episode=?';args.extend((anchor['season'] if anchor['season'] is not None else 1,anchor['episode']))
        rows=db.execute('SELECT * FROM catalog_vod_group_members WHERE '+where+' ORDER BY seq LIMIT ? OFFSET ?',(*args,limit+1,offset)).fetchall()
        anchor_ref=reference(owner,anchor,kind=='episode')
        result={'version':revision,'vod_groups':True,'work_key':anchor_ref['work_key'],'anchor':anchor_ref,'items':[reference(owner,row,kind=='episode') for row in rows[:limit]],'next':offset+limit if len(rows)>limit else None}
        if kind=='episode':result['episode_key']=anchor_ref['episode_key']
        return result

def episodes(store,owner,revision,seq,*,parental_filter=True):
    with store.connect() as db:
        key=scope(store,db,owner,revision)
        anchor=db.execute("SELECT * FROM catalog_vod_group_members WHERE version=? AND seq=? AND kind='series'",(key,seq)).fetchone()
        if not anchor or parental_filter and anchor['adult']:return None
        family=' AND adult=0' if parental_filter else ''
        rows=db.execute("""WITH slots AS (SELECT MIN(seq) AS seq,COUNT(*) AS variants FROM catalog_vod_group_members
           WHERE version=? AND kind='series' AND work=? AND episode IS NOT NULL"""+family+"""
           GROUP BY COALESCE(season,1),episode)
           SELECT m.*,s.variants FROM slots s CROSS JOIN catalog_vod_group_members m ON m.version=? AND m.seq=s.seq
           ORDER BY COALESCE(m.season,1),m.episode""",(key,anchor['work'],key))
        return [dict(reference(owner,row,True),variants_count=row['variants']) for row in rows]

def annotate_home(store,owner,revision,items):
    with store.connect() as db:
        key=scope(store,db,owner,revision);seen=set();out=[]
        for source in items:
            try:seq=int(source.get('seq',source.get('id')))
            except (TypeError,ValueError):continue
            row=db.execute('SELECT * FROM catalog_vod_group_members WHERE version=? AND seq=? AND adult=0',(key,seq)).fetchone()
            if row is None or row['kind']!=source.get('kind'):continue
            ref=reference(owner,row)
            if ref['work_key'] in seen:continue
            seen.add(ref['work_key']);item=dict(source,work_key=ref['work_key'],name=ref['name'])
            if row['kind']=='movie':item['variants_count']=db.execute("SELECT COUNT(*) FROM catalog_vod_group_members WHERE version=? AND kind='movie' AND work=? AND adult=0",(key,row['work'])).fetchone()[0]
            out.append(item)
        return out

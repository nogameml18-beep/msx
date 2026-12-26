"""Derived VOD browsing work index; never changes physical playback references."""
import hashlib, json, re, unicodedata, threading, time
from functools import lru_cache
from movie_details import episode_metadata, known_year, text as safe_text
from parental_categories import adult_category, adult_metadata

Q={'4K':'4K','UHD':'4K','2160P':'4K','FHD':'Full HD','FULLHD':'Full HD','1080P':'Full HD','HD':'HD','720P':'HD','SD':'SD','480P':'SD'}
A={'DUB':'dublado','DUBLADO':'dublado','DUBLADA':'dublado','DUBLADOS':'dublado','DUBLADAS':'dublado','DUAL':'dual','DUALAUDIO':'dual','ORIGINAL':'original'}
S={'L':'legendado','LEG':'legendado','LEGENDADO':'legendado','LEGENDADA':'legendado','LEGENDADOS':'legendado','LEGENDADAS':'legendado'}
YEAR=re.compile(r'(?:\s*[\[(]((?:19|20)\d\d)[\])]|(?:\s+-\s+|\s*\|\s*)((?:19|20)\d\d))\s*$')
WRAPPED=re.compile(r'\s*[\[(]([^\[\]()]+)[\])]\s*$')
LEADING=re.compile(r'^\s*[\[(]([^\[\]()]+)[\])]\s*')
TAIL=re.compile(r'(?:\s+|\s*[|:·–—]\s*)(4K|UHD|2160P|FHD|FULL\s*HD|1080P|HD|720P|SD|480P|DUBLAD[OA]|LEGENDAD[OA]|DUAL(?:\s+AUDIO)?)\s*$',re.I)
def h(*parts):return hashlib.sha256(json.dumps(parts,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def norm(value):return ' '.join(unicodedata.normalize('NFC',str(value or '')).casefold().split())
def tags(value):
    key=re.sub(r'[\s.-]+','',str(value).upper().replace('ÁUDIO','AUDIO'))
    return Q.get(key,''),A.get(key,''),S.get(key,'')
# A category is edition evidence only when the whole segment is a known
# quality/language label (optionally preceded by an explicit media noun).
# Do not substring-match genre descriptions such as "Ação HD" or "Não Legendados".
_CATEGORY_PREFIX=re.compile(r'^(?:filmes?|movies?|s[eé]ries?|seriados?|animes?|cinema|vod)(?:\s*[-–—]\s*|\s+)(.+)$',re.I)
_CATEGORY_LABEL=r'(?:4K|UHD|2160P|FHD|FULL[\s.-]*HD|1080P|HD|720P|SD|480P|DUB(?:LAD[OA]S?)?|DUAL(?:[\s.-]*[AÁ]UDIO)?|ORIGINAL|L|LEG(?:ENDAD[OA]S?)?)'
_CATEGORY_LABELS=re.compile(_CATEGORY_LABEL+r'(?:\s+'+_CATEGORY_LABEL+r')*',re.I)
_CATEGORY_WORD=re.compile(_CATEGORY_LABEL+r'(?=\s|$)',re.I)

@lru_cache(maxsize=4096)
def category_tags(category):
    quality=audio=subtitles=''
    for token in re.split(r'[|/,:·]',category):
        token=token.strip()
        prefix=_CATEGORY_PREFIX.fullmatch(token)
        if prefix:token=prefix[1].strip()
        tq,ta,ts=tags(token)
        if not any((tq,ta,ts)) and _CATEGORY_LABELS.fullmatch(token):
            for match in _CATEGORY_WORD.finditer(token):
                q,a,s=tags(match[0]);tq=tq or q;ta=ta or a;ts=ts or s
        quality=quality or tq;audio=audio or ta;subtitles=subtitles or ts
    return quality,audio,subtitles

@lru_cache(maxsize=8192)
def split_title(name):
    title=str(name or '').strip();year=q=a=s=''
    while title:
        y=YEAR.search(title)
        if y and not year:year=y[1] or y[2];title=title[:y.start()].strip();continue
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
    # Dates are source evidence (including Xtream releaseDate). Contradictory
    # title/metadata years must not resolve into either candidate work.
    named_year=year
    supplied_years={known_year({'year':fields.get(key)}) for key in
        ('year','releaseDate','releasedate','release_date','first_air_date') if fields.get(key)}
    supplied_years.discard('')
    year_conflict=len(supplied_years)>1 or bool(named_year and supplied_years and named_year not in supplied_years)
    year=sorted(supplied_years)[0] if supplied_years else str(known_year({'name':title}) or named_year)

    _,_,q2,a2,s2=split_title(name)
    q=q or q2 or tags(fields.get('quality',''))[0];a=a or a2 or tags(fields.get('language',''))[1];s=s or s2 or tags(fields.get('language',''))[2]
    tq,ta,ts=category_tags(str(category or ''));q=q or tq;a=a or ta;s=s or ts
    adult=int(adult_category(category) or adult_metadata(fields))
    tmdb=str(fields.get('tmdb_id') or '');imdb=str(fields.get('imdb_id') or '')
    if kind=='series' and episode is not None:
        tmdb=str(fields.get('series_tmdb_id') or '');imdb=str(fields.get('series_imdb_id') or '')
    tmdb=tmdb if re.fullmatch(r'[1-9]\d{0,14}',tmdb) else ''
    imdb=imdb.lower() if re.fullmatch(r'tt\d{5,15}',imdb,re.I) else ''
    pid=str(fields.get('series_id') or '') if kind=='series' else ''
    pid=pid if re.fullmatch(r'[1-9]\d{0,17}',pid) else ''
    media=media_hint(category,fields.get('genre'))
    base=h(kind,norm(clean),year,media,adult)
    strong='tmdb:'+tmdb if tmdb else 'imdb:'+imdb if imdb else 'provider:'+pid if pid else ''
    if year_conflict:base=h(base,locator,'year-conflict');strong=''
    elif not year and not strong:
        base=h(kind,norm(title),media,adult,'legacy-series') if kind=='series' and episode is not None else h(kind,locator,'unknown')
    try:seconds=int(fields.get('duration_secs') or 0)
    except (TypeError,ValueError):seconds=0
    seconds=seconds if 1<=seconds<=36000 else 0
    return base,strong,tmdb,imdb,pid,int(bool(year) and not year_conflict),0 if year_conflict else (1 if q or a or s else 0)|(2 if named_year else 0),clean,year,adult,q,a,s,season,episode,safe_text(label),seconds*1000

def media_hint(category,genre):
    hint=norm(str(category)+' '+str(genre or ''))
    if re.search(r'\blive[ -]?action\b',hint):return 'live-action'
    if re.search(r'\b(?:anime|anim[eé]s|animes|animação|animation)\b',hint):return 'animation'
    return ''

GROUP_ALGORITHM=3

def _ready_algorithm_column(db,table):
    # Old ready markers are not proof of the new grouping contract. Existing
    # immutable source rows are reused by the normal bounded retrofit.
    if 'algorithm' not in {row[1] for row in db.execute('PRAGMA table_info('+table+')')}:
        db.execute('ALTER TABLE '+table+' ADD COLUMN algorithm INTEGER NOT NULL DEFAULT 1')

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
    _ready_algorithm_column(db,'catalog_vod_group_ready')

def ready(db,key):
    return db.execute('SELECT 1 FROM catalog_vod_group_ready WHERE version=? AND algorithm=?',(key,GROUP_ALGORITHM)).fetchone() is not None

def insert_batch(db,key,rows):
    db.executemany('INSERT INTO catalog_vod_group_members VALUES ('+','.join('?'*21)+",'')",
        [(key,row['seq'],row['kind'],row['category'],*describe(row['kind'],row['name'],row['category'],json.loads(row['info']) if row['info'] else {},row['seq'])) for row in rows])

def bridge_verified_years(db,table,scope,args,*,xt_names=None):
    # Only an exact identity or physical locator in the same immutable
    # snapshot may link a missing-year row to an unambiguous existing work.
    # No poster URL, title-only matching, new lookup or provider request.
    is_xt=xt_names is not None
    if not db.execute('SELECT 1 FROM '+table+' m WHERE '+scope+" AND m.year='' LIMIT 1",args).fetchone():return
    db.create_function('wv_proof_identity',5,lambda kind,title,cat,genre,adult:
        h(kind,norm(title),media_hint(xt_names.get(str(cat),'') if is_xt else cat,genre),adult),deterministic=True)
    db.create_function('wv_proof_locator',2,lambda prefix,locator:h(prefix,locator) if locator else '',deterministic=True)
    rowkey="json_array(m.category,m.ident)" if is_xt else "CAST(m.seq AS TEXT)"
    if is_xt:
        join=' JOIN xtream_entries p ON (p.collection,p.kind,p.category,p.ident)=(m.collection,m.kind,m.category,m.ident)'
        genre="json_extract(p.payload,'$.genre')"
        locator="wv_proof_locator(m.collection,m.ident)"
    else:
        join=' JOIN catalog_items i ON i.version=m.version AND i.seq=m.seq LEFT JOIN catalog_provider_metadata p ON p.version=m.version AND p.seq=m.seq'
        genre="json_extract(p.info,'$.genre')"
        locator="wv_proof_locator(i.url_prefix_id,i.url)"
    db.execute('CREATE TEMP TABLE wv_proof_rows(rowkey TEXT PRIMARY KEY,identity TEXT,locator TEXT,strong TEXT,tmdb TEXT,imdb TEXT,provider TEXT,year TEXT,known INTEGER,work TEXT) WITHOUT ROWID')
    db.execute('INSERT INTO wv_proof_rows SELECT '+rowkey+',wv_proof_identity(m.kind,m.title,m.category,'+genre+',m.adult),'+locator+',m.strong,m.tmdb,m.imdb,m.provider,m.year,m.known_year,m.work FROM '+table+' m'+join+' WHERE '+scope,args)
    db.execute('CREATE TEMP TABLE wv_proof_evidence(identity TEXT,proof TEXT,work TEXT,year TEXT,blocked INTEGER,PRIMARY KEY(identity,proof)) WITHOUT ROWID')
    for field,tag in (('strong','id:'),('locator','source:')):
        # Aggregate once per proof dimension. A conflicting proof is a veto
        # even if the other dimension happens to supply a plausible candidate.
        db.execute(f"""INSERT INTO wv_proof_evidence SELECT identity,?||{field},
            MIN(CASE WHEN known=1 THEN work END),MIN(NULLIF(year,'')),
            CASE WHEN COUNT(DISTINCT NULLIF(year,''))>1
               OR SUM(CASE WHEN known=0 AND year<>'' THEN 1 ELSE 0 END)>0
               OR COUNT(DISTINCT CASE WHEN known=1 THEN work END)>1
               OR COUNT(DISTINCT NULLIF(strong,''))>1 OR COUNT(DISTINCT NULLIF(tmdb,''))>1
               OR COUNT(DISTINCT NULLIF(imdb,''))>1 OR COUNT(DISTINCT NULLIF(provider,''))>1
            THEN 1 ELSE 0 END FROM wv_proof_rows
            WHERE {field}<>'' GROUP BY identity,{field}
            HAVING SUM(CASE WHEN year='' THEN 1 ELSE 0 END)>0 AND (
                COUNT(DISTINCT NULLIF(year,''))>0 OR COUNT(DISTINCT NULLIF(strong,''))>1
                OR COUNT(DISTINCT NULLIF(tmdb,''))>1 OR COUNT(DISTINCT NULLIF(imdb,''))>1
                OR COUNT(DISTINCT NULLIF(provider,''))>1)""",(tag,))
    db.execute("CREATE TEMP TABLE wv_proof_assign(rowkey TEXT PRIMARY KEY,work TEXT,year TEXT) WITHOUT ROWID")
    db.execute("""INSERT INTO wv_proof_assign SELECT p.rowkey,MIN(e.work),MIN(e.year)
      FROM wv_proof_rows p JOIN wv_proof_evidence e ON e.identity=p.identity AND e.proof IN ('id:'||p.strong,'source:'||p.locator)
      WHERE p.year='' AND e.blocked=0 AND e.work IS NOT NULL AND e.year IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM wv_proof_evidence c
          WHERE c.identity=p.identity AND c.blocked=1 AND c.proof IN ('id:'||p.strong,'source:'||p.locator))
      GROUP BY p.rowkey HAVING COUNT(DISTINCT e.work)=1 AND COUNT(DISTINCT e.year)=1""")
    db.execute('UPDATE '+table+' AS m SET (work,year,known_year)=(SELECT work,year,1 FROM wv_proof_assign a WHERE a.rowkey='+rowkey+') WHERE '+scope+' AND EXISTS (SELECT 1 FROM wv_proof_assign a WHERE a.rowkey='+rowkey+')',args)
    for name in ('wv_proof_assign','wv_proof_evidence','wv_proof_rows'):
        db.execute('DROP TABLE '+name)

def finish(db,key):
    # A temporary primary-key table prevents a correlated scan per entry.
    # tagged bits: 1 = actual quality/audio/subtitle label, 2 = explicit title
    # year decoration. A plain + decorated title with the same known year is
    # evidence of a naming variant. Repeated indistinguishable weak candidates
    # on either side remain separate; conflicting authoritative IDs never join.
    db.execute('CREATE TEMP TABLE wv_vod_clusters(base TEXT PRIMARY KEY,tmdbs INTEGER,imdbs INTEGER,providers INTEGER,strengths INTEGER,only_id TEXT,undifferentiated INTEGER,year_only INTEGER,labelled INTEGER) WITHOUT ROWID')
    db.execute("""INSERT INTO wv_vod_clusters SELECT base,COUNT(DISTINCT NULLIF(tmdb,'')),COUNT(DISTINCT NULLIF(imdb,'')),COUNT(DISTINCT NULLIF(provider,'')),COUNT(DISTINCT NULLIF(strong,'')),MIN(NULLIF(strong,'')),SUM(CASE WHEN kind='movie' AND tagged=0 AND strong='' THEN 1 ELSE 0 END),SUM(CASE WHEN kind='movie' AND tagged=2 AND strong='' THEN 1 ELSE 0 END),CASE WHEN MAX(tagged&1)>0 OR (MIN(tagged&2)=0 AND MAX(tagged&2)>0) THEN 1 ELSE 0 END
      FROM catalog_vod_group_members WHERE version=? GROUP BY base""",(key,))
    db.execute("""UPDATE catalog_vod_group_members AS m SET work=(SELECT CASE
       WHEN c.tmdbs>1 OR c.imdbs>1 OR c.providers>1 OR c.strengths>1 THEN CASE WHEN m.strong<>'' THEN m.base||'|'||m.strong||'|'||m.tmdb||'|'||m.imdb||'|'||m.provider ELSE m.base||'|seq:'||m.seq END
       WHEN m.strong<>'' THEN m.base||'|'||m.strong
       WHEN c.only_id IS NOT NULL AND m.known_year=1 AND c.labelled=1 AND c.undifferentiated<=1 AND c.year_only<=1 THEN m.base||'|'||c.only_id
       WHEN m.kind='series' AND m.episode IS NOT NULL THEN m.base||CASE WHEN m.known_year=0 THEN '|legacy:' ELSE '' END
       WHEN m.known_year=1 AND c.labelled=1 AND c.undifferentiated<=1 AND c.year_only<=1 THEN m.base
       ELSE m.base||'|seq:'||m.seq END FROM wv_vod_clusters c WHERE c.base=m.base) WHERE version=?""",(key,))
    db.execute('DROP TABLE wv_vod_clusters')
    bridge_verified_years(db,'catalog_vod_group_members','m.version=?',(key,))
    db.execute('INSERT OR REPLACE INTO catalog_vod_group_ready(version,algorithm) VALUES (?,?)',(key,GROUP_ALGORITHM))

def raw_rows(db,key,after):
    return db.execute("""SELECT i.seq,i.kind,i.category,m.name,p.info FROM catalog_items i
       JOIN shared_metadata m ON m.id=i.meta_id LEFT JOIN catalog_provider_metadata p ON p.version=i.version AND p.seq=i.seq
       WHERE i.version=? AND i.seq>? AND i.kind IN ('movie','series') ORDER BY i.seq LIMIT 1000""",(key,after)).fetchall()

def build_stage(store,db,key,owner,check,guard=None):
    """Prebuild only owners that requested native grouping; raw web-only
    imports pay no index cost. The stage is not visible until publication."""
    if not db.execute('SELECT 1 FROM catalog_vod_group_optin WHERE owner=?',(owner,)).fetchone() or ready(db,key):return
    with db:
        check(db)
        db.execute('DELETE FROM catalog_vod_group_ready WHERE version=?',(key,))
        db.execute('DELETE FROM catalog_vod_group_members WHERE version=?',(key,))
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
                db.execute('DELETE FROM catalog_vod_group_ready WHERE version=?',(key,))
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
    store._reindex_if_needed(db,owner)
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

def series_work_art(db,key,row):
    # A grouped query may select a later edition/episode seq, while the
    # legacy show-level card is stored at the first member seq. Reuse only
    # an actual show card of this same derived work and adult class. Cross
    # category art requires the identical explicit provider/TMDB identity;
    # never promote the selected episode's still or guess by title.
    own=db.execute('SELECT poster,backdrop FROM catalog_series_cards WHERE version=? AND seq=?',(key,row['seq'])).fetchone()
    values=dict(own) if own else {'poster':'','backdrop':''}
    for field in ('poster','backdrop'):
        if values[field]:continue
        statement="SELECT c."+field+""" FROM catalog_vod_group_members g
           JOIN catalog_series_cards c ON c.version=g.version AND c.seq=g.seq
           WHERE g.version=? AND g.kind='series' AND g.work=? AND g.adult=?
             AND c."""+field+"<>''"
        args=(key,row['work'],row['adult'])
        found=db.execute(statement+" AND g.category=? ORDER BY g.seq LIMIT 1",(*args,row['category'])).fetchone()
        if found is None and row['strong']:
            found=db.execute(statement+" AND g.strong=? ORDER BY g.category,g.seq LIMIT 1",(*args,row['strong'])).fetchone()
        if found:values[field]=found[0]
    return values

def browse(store,owner,revision,kind,category,*,order='az',query='',offset=0,limit=60,recent_only=False,parental_filter=False,adult_category_open=False,relay_art=False,cat_key=None,category_keys=False):
    if kind not in ('movie','series') or order not in ('az','za','recent','year','rating'):raise ValueError('Tipo ou ordenação inválida')
    limit=max(1,min(100,int(limit)));offset=max(0,min(2**31-1,int(offset)))
    from catalog_store import catalog_category_key,playlist_revision_hash,normalize
    with store.connect() as db:
        if kind=='series':store._ensure_series_cards(db,owner)
        else:store._ensure_artwork_guard(db,owner)
        db.commit()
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
                item['logo']=''
                if relay_art:
                    art=series_work_art(db,key,row);item.update(_relay_logo=art['poster'],_relay_backdrop=art['backdrop'])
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
        count=db.execute('SELECT COUNT(*) FROM catalog_vod_group_members WHERE '+where,args).fetchone()[0]
        rows=db.execute('SELECT * FROM catalog_vod_group_members WHERE '+where+' ORDER BY seq LIMIT ? OFFSET ?',(*args,limit+1,offset)).fetchall()
        anchor_ref=dict(reference(owner,anchor,kind=='episode'),variants_count=count)
        result={'version':revision,'vod_groups':True,'work_key':anchor_ref['work_key'],'variants_count':count,'anchor':anchor_ref,'items':[dict(reference(owner,row,kind=='episode'),variants_count=count) for row in rows[:limit]],'next':offset+limit if len(rows)>limit else None}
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

def annotate_home(store,owner,revision,items,*,relay_art=False):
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
            for field in ('year','variant_quality','variant_audio','variant_subtitles'):
                if ref.get(field):item[field]=ref[field]
            if row['kind']=='movie':item['variants_count']=db.execute("SELECT COUNT(*) FROM catalog_vod_group_members WHERE version=? AND kind='movie' AND work=? AND adult=0",(key,row['work'])).fetchone()[0]
            elif relay_art and (not (item.get('logo') or item.get('_relay_logo')) or not (item.get('backdrop') or item.get('_relay_backdrop'))):
                art=series_work_art(db,key,row)
                if not (item.get('logo') or item.get('_relay_logo')) and art['poster']:item['_relay_logo']=art['poster']
                if not (item.get('backdrop') or item.get('_relay_backdrop')) and art['backdrop']:item['_relay_backdrop']=art['backdrop']
            out.append(item)
        if relay_art:store._scrub_artwork_rows(db,key,out)
        return out


def xtream_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS xtream_vod_group_members(
      collection INTEGER NOT NULL,kind TEXT NOT NULL,category TEXT NOT NULL,ident TEXT NOT NULL,pos INTEGER NOT NULL,
      base TEXT NOT NULL,strong TEXT NOT NULL,tmdb TEXT NOT NULL,imdb TEXT NOT NULL,provider TEXT NOT NULL,
      known_year INTEGER NOT NULL,tagged INTEGER NOT NULL,title TEXT NOT NULL,year TEXT NOT NULL,adult INTEGER NOT NULL,
      quality TEXT NOT NULL,audio TEXT NOT NULL,subtitles TEXT NOT NULL,added INTEGER NOT NULL,rating REAL NOT NULL,duration_ms INTEGER NOT NULL,
      work TEXT NOT NULL DEFAULT '',PRIMARY KEY(collection,kind,category,ident)) WITHOUT ROWID""")
    db.execute("CREATE INDEX IF NOT EXISTS xtream_vod_work ON xtream_vod_group_members(collection,kind,work,adult,category,ident)")
    db.execute("CREATE INDEX IF NOT EXISTS xtream_vod_base ON xtream_vod_group_members(collection,kind,base)")
    db.execute("CREATE INDEX IF NOT EXISTS xtream_vod_category ON xtream_vod_group_members(collection,kind,category,adult,work)")
    db.execute("CREATE TABLE IF NOT EXISTS xtream_vod_group_ready(collection INTEGER NOT NULL,kind TEXT NOT NULL,PRIMARY KEY(collection,kind)) WITHOUT ROWID")
    _ready_algorithm_column(db,'xtream_vod_group_ready')
    db.execute("""CREATE TRIGGER IF NOT EXISTS xtream_clear_vod_groups AFTER DELETE ON xtream_collections BEGIN
       DELETE FROM xtream_vod_group_members WHERE collection=OLD.id;DELETE FROM xtream_vod_group_ready WHERE collection=OLD.id;END""")

def xtream_indexed(direct,owner,revision,kind):
    from xtream_index import IndexedRows
    from xtream_direct import KINDS
    if not direct.snapshot_lookup or not direct.snapshot_summary or not direct.snapshot_summary(owner,revision):return None
    data=direct.snapshot_lookup(owner,revision,KINDS[kind][1],{})
    return data[1] if data and isinstance(data[1],IndexedRows) else None

def xt_ready(db,collection,kind):
    return db.execute('SELECT 1 FROM xtream_vod_group_ready WHERE collection=? AND kind=? AND algorithm=?',(collection,kind,GROUP_ALGORITHM)).fetchone() is not None

def xt_build(db,collection,kind,names,check,guard=None):
    from xtream_direct import SAFE_EXT
    with db:
        db.execute('BEGIN IMMEDIATE');check(db)
        if xt_ready(db,collection,kind):return
        db.execute('DELETE FROM xtream_vod_group_ready WHERE collection=? AND kind=?',(collection,kind))
        db.execute('DELETE FROM xtream_vod_group_members WHERE collection=? AND kind=?',(collection,kind))
    cat='';pos=-1
    while True:
        with db:
            db.execute('BEGIN IMMEDIATE');check(db)
            if xt_ready(db,collection,kind):return
            if guard:guard(db=db)
            rows=db.execute("""SELECT category,ident,pos,payload,added,rating,visibility FROM xtream_entries
              WHERE collection=? AND kind=? AND (category,pos)>(?,?) ORDER BY category,pos LIMIT 1000""",(collection,kind,cat,pos)).fetchall()
            if not rows:
                db.execute('CREATE TEMP TABLE wv_xt_clusters(base TEXT PRIMARY KEY,tmdbs INTEGER,imdbs INTEGER,strengths INTEGER,only_id TEXT,undifferentiated INTEGER,year_only INTEGER,labelled INTEGER) WITHOUT ROWID')
                db.execute("""INSERT INTO wv_xt_clusters SELECT base,COUNT(DISTINCT NULLIF(tmdb,'')),COUNT(DISTINCT NULLIF(imdb,'')),
                  COUNT(DISTINCT NULLIF(strong,'')),MIN(NULLIF(strong,'')),COUNT(DISTINCT CASE WHEN tagged=0 AND strong='' THEN ident END),COUNT(DISTINCT CASE WHEN tagged=2 AND strong='' THEN ident END),CASE WHEN MAX(tagged&1)>0 OR (MIN(tagged&2)=0 AND MAX(tagged&2)>0) THEN 1 ELSE 0 END
                  FROM xtream_vod_group_members WHERE collection=? AND kind=? GROUP BY base""",(collection,kind))
                db.execute("""UPDATE xtream_vod_group_members AS m SET work=(SELECT CASE
                  WHEN c.tmdbs>1 OR c.imdbs>1 OR c.strengths>1 THEN CASE WHEN m.strong<>'' THEN m.base||'|'||m.strong||'|'||m.tmdb||'|'||m.imdb ELSE m.base||'|seq:'||m.ident END
                  WHEN m.strong<>'' THEN m.base||'|'||m.strong
                  WHEN c.only_id IS NOT NULL AND m.known_year=1 AND c.labelled=1 AND c.undifferentiated<=1 AND c.year_only<=1 THEN m.base||'|'||c.only_id
                  WHEN m.known_year=1 AND c.labelled=1 AND c.undifferentiated<=1 AND c.year_only<=1 THEN m.base
                  ELSE m.base||'|seq:'||m.ident END FROM wv_xt_clusters c WHERE c.base=m.base)
                  WHERE collection=? AND kind=?""",(collection,kind))
                db.execute('DROP TABLE wv_xt_clusters')
                bridge_verified_years(db,'xtream_vod_group_members','m.collection=? AND m.kind=?',(collection,kind),xt_names=names)
                if guard:guard(db=db)
                db.execute('INSERT OR REPLACE INTO xtream_vod_group_ready(collection,kind,algorithm) VALUES (?,?,?)',(collection,kind,GROUP_ALGORITHM))
                return
            entries=[]
            for category,ident,rowpos,payload,added,rating,visibility in rows:
                if not visibility or category not in names:continue
                raw=json.loads(payload)
                if kind=='movie' and not SAFE_EXT.fullmatch(str(raw.get('container_extension') or 'mp4')):continue
                fields=dict(raw);fields.pop('series_id',None) # physical Xtream source id is not canonical work id
                if visibility==2:fields['is_adult']=True
                values=describe(kind,raw.get('name') or 'Sem título',names.get(str(raw.get('category_id')),names[category]),fields,ident)
                entries.append((collection,kind,category,ident,rowpos,*values[:13],added,rating,values[-1]))
            db.executemany('INSERT INTO xtream_vod_group_members VALUES ('+','.join('?'*21)+",'')",entries)
            cat,_,pos,*_=rows[-1]
            if guard:guard(db=db)

def xt_build_stage(stage,pages):
    if stage.private:return
    db=stage.db
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='catalog_vod_group_optin'").fetchone():return
    if not db.execute('SELECT 1 FROM catalog_vod_group_optin WHERE owner=?',(stage.owner,)).fetchone():return
    from xtream_direct import KINDS
    def check(db):
        if not db.execute('SELECT 1 FROM xtream_collections WHERE id=? AND owner=? AND revision=?',(stage.id,stage.owner,stage.revision)).fetchone():raise ValueError('Lista alterada')
    for kind in ('movie','series'):
        names={str(row['category_id']):str(row['category_name']) for row in json.loads(pages.get((KINDS[kind][0],()),b'[]'))}
        xt_build(db,stage.id,kind,names,check,stage.guard)

def xt_scope(index,names,guard=None):
    with index.reader() as db:
        if xt_ready(db,index.collection,index.kind):return index.reader()
    identity=(index.owner,index.revision,index.kind,'xtream')
    with _LOCK:
        if not _ACTIVE and _RETRY.get(identity,0)<=time.monotonic():
            _ACTIVE.add(identity)
            def worker():
                try:
                    with index.connect() as db:
                        def check(db):
                            if not db.execute("""SELECT 1 FROM xtream_collections c JOIN direct_playlists d USING(owner,revision)
                                 JOIN xtream_sync_meta m USING(owner,revision) WHERE c.owner=? AND c.revision=? AND c.id=?""",(index.owner,index.revision,index.collection)).fetchone():raise ValueError('Lista alterada')
                        with db:
                            check(db)
                            if db.execute("SELECT 1 FROM sqlite_master WHERE name='catalog_vod_group_optin'").fetchone():
                                db.execute('INSERT OR IGNORE INTO catalog_vod_group_optin VALUES (?)',(index.owner,))
                        xt_build(db,index.collection,index.kind,names,check,guard)
                except Exception:
                    with _LOCK:_RETRY.clear();_RETRY[identity]=time.monotonic()+30
                finally:
                    with _LOCK:_ACTIVE.discard(identity)
            threading.Thread(target=worker,daemon=True,name='xtream-vod-retrofit').start()
    raise Pending('Preparando versões do catálogo')

def xt_ref(index,row):
    out={'kind':index.kind,'id':row['ident'],'category':row['category'],'name':row['title'],
         'work_key':h('wv-vod-work-v1',index.owner,row['work'],index.collection if '|seq:' in row['work'] else None),'adult':bool(row['adult']),'alignment':'unknown'}
    for field,value in [('year',row['year']),('variant_quality',row['quality']),('variant_audio',row['audio']),('variant_subtitles',row['subtitles']),('duration_ms',row['duration_ms'])]:
        if value:out[field]=value
    return out

def xtream_browse(index,names,make_row,category,order,terms,offset,limit,recent_only,parental_filter,relay_art,now,release_year=None,guard=None):
    if category is not None and category not in names:raise ValueError('Categoria não autorizada')
    with xt_scope(index,names,guard) as db:
        family=' AND adult=0' if parental_filter else ''
        base=[index.collection,index.kind];where='collection=? AND kind=?'+family
        counts=dict(db.execute('SELECT category,COUNT(DISTINCT work) FROM xtream_vod_group_members WHERE '+where+' GROUP BY category',base))
        groups=[dict(id=k,name=v,count=counts.get(k,0)) for k,v in names.items() if not parental_filter or not adult_category(v)]
        catalog_total=db.execute('SELECT COUNT(DISTINCT work) FROM xtream_vod_group_members WHERE '+where,base).fetchone()[0]
        recent=db.execute('SELECT COUNT(DISTINCT work) FROM xtream_vod_group_members WHERE '+where+' AND added>=?',(*base,now-30*86400)).fetchone()[0]
        args=base[:]
        if category is not None:where+=' AND category=?';args.append(category)
        if recent_only:where+=' AND added>=?';args.append(now-30*86400)
        if release_year:where+=' AND year=?';args.append(release_year)
        from xtream_direct import search_terms
        db.create_function('wv_vod_search',1,lambda value:' '.join(search_terms(value)),deterministic=True)
        for term in terms:
            where+=" AND instr(wv_vod_search(title||' '||quality||CASE quality WHEN 'Full HD' THEN ' FHD 1080p' WHEN '4K' THEN ' UHD 2160p' ELSE '' END||' '||audio||' '||subtitles||' '||year),?)>0";args.append(term)
        source=' FROM xtream_vod_group_members WHERE '+where
        total=db.execute('SELECT COUNT(DISTINCT work)'+source,args).fetchone()[0]
        sort={'az':'search,category,ident','za':'search DESC,category,ident','recent':'newest DESC,search,category,ident','year':'year DESC,search,category,ident','rating':'best_rating DESC,search,category,ident'}[order]
        query="""WITH ranked AS (SELECT *,ROW_NUMBER() OVER(PARTITION BY work ORDER BY pos,category,ident) AS rn,
          MAX(added) OVER(PARTITION BY work) AS newest,MAX(rating) OVER(PARTITION BY work) AS best_rating,wv_vod_search(title) AS search"""+source+"""),
          wanted AS (SELECT * FROM ranked WHERE rn=1 ORDER BY """+sort+""" LIMIT ? OFFSET ?)
          SELECT w.*,e.payload FROM wanted w CROSS JOIN xtream_entries e ON
          (e.collection,e.kind,e.category,e.ident)=(w.collection,w.kind,w.category,w.ident)
          ORDER BY """+','.join('w.'+v.strip() for v in sort.split(','))
        import sqlite3
        db.row_factory=sqlite3.Row
        items=[]
        for row in db.execute(query,(*args,limit,offset)):
            item=make_row(json.loads(row['payload']),names,row['category'])
            if not item:continue
            item={k:v for k,v in item.items() if k not in ('_search','_series_group') and (relay_art or not k.startswith('_relay_'))};item.update(xt_ref(index,row))
            if index.kind=='movie':item['variants_count']=db.execute('SELECT COUNT(DISTINCT ident) FROM xtream_vod_group_members WHERE collection=? AND kind=? AND work=?'+family,(*base,row['work'])).fetchone()[0]
            items.append(item)
        return {'version':index.revision,'vod_groups':True,'categories':groups,'catalog_total':catalog_total,'partial_all':False,'recent_total':recent,'total':total,'items':items,'next':offset+limit if offset+limit<total else None}

def xtream_work_sources(index,names,category,ident,parental_filter=True,offset=0,limit=36,guard=None):
    import sqlite3
    with xt_scope(index,names,guard) as db:
        db.row_factory=sqlite3.Row
        anchor=db.execute('SELECT * FROM xtream_vod_group_members WHERE collection=? AND kind=? AND category=? AND ident=?',(index.collection,index.kind,category,str(ident))).fetchone()
        if anchor is None or parental_filter and anchor['adult']:return None
        where='collection=? AND kind=? AND work=?'+(' AND adult=0' if parental_filter else '')
        rows=db.execute("""WITH ranked AS (SELECT *,ROW_NUMBER() OVER(PARTITION BY ident ORDER BY pos,category) AS rn
          FROM xtream_vod_group_members WHERE """+where+""") SELECT * FROM ranked WHERE rn=1 ORDER BY pos,category,ident LIMIT ? OFFSET ?""",(index.collection,index.kind,anchor['work'],limit+1,offset)).fetchall()
        count=db.execute('SELECT COUNT(DISTINCT ident) FROM xtream_vod_group_members WHERE '+where,(index.collection,index.kind,anchor['work'])).fetchone()[0]
        ref=dict(xt_ref(index,anchor),variants_count=count)
        return {'version':index.revision,'vod_groups':True,'work_key':ref['work_key'],'variants_count':count,'anchor':ref,'items':[dict(xt_ref(index,row),variants_count=count) for row in rows[:limit]],'next':offset+limit if len(rows)>limit else None}

MAX_SERIES_SOURCES=8
def xtream_episode_set(direct,owner,revision,source,category,series_id,parental_filter=True):
    index=xtream_indexed(direct,owner,revision,'series')
    if index is None:return None
    names={str(c['id']):c['name'] for c in direct.categories(owner,revision,source,'series')}
    group=xtream_work_sources(index,names,str(category),str(series_id),parental_filter,limit=MAX_SERIES_SOURCES,guard=direct.vod_group_guard)
    if not group or group['next'] is not None:return None
    rows=[];seen=set()
    for series in sorted(group['items'],key=lambda item:str(item['id'])!=str(series_id)):
        if parental_filter and series['adult']:continue
        grant=direct.resolve_item(owner,revision,source,'series',series['category'],series['id'])
        for item in direct.episodes(owner,revision,source,grant['token'],all_variants=True):
            if parental_filter and item.get('adult'):continue
            identity=(str(item['series_id']),str(item['id']))
            if identity in seen:continue
            seen.add(identity);item.pop('token',None)
            item.update(category=series['category'],work_key=group['work_key'],series_title=series['name'],adult=bool(series['adult'] or item.get('adult')),alignment='unknown')
            if str(item.get('season','')).isdigit() and str(item.get('episode','')).isdigit():item['episode_key']=h(group['work_key'],int(item['season']),int(item['episode']))
            for field in ('variant_quality','variant_audio','variant_subtitles'):
                if not item.get(field) and series.get(field):item[field]=series[field]
            rows.append(item)
    return group['work_key'],rows

def xtream_grouped_episodes(direct,owner,revision,source,category,series_id,parental_filter=True):
    result=xtream_episode_set(direct,owner,revision,source,category,series_id,parental_filter)
    if result is None:return None
    slots={}
    for item in result[1]:slots.setdefault(item.get('episode_key') or (item['series_id'],item['id']),[]).append(item)
    picks=[dict(entries[0],variants_count=len(entries)) for entries in slots.values()]
    return sorted(picks,key=lambda r:(int(r['season']) if str(r.get('season','')).isdigit() else 100000,int(r['episode']) if str(r.get('episode','')).isdigit() else 100000,str(r['series_id']),str(r['id'])))

def xtream_episode_variants(direct,owner,revision,source,category,series_id,ident,parental_filter=True,offset=0,limit=36):
    result=xtream_episode_set(direct,owner,revision,source,category,series_id,parental_filter)
    if result is None:return None
    work,rows=result
    anchor=next((r for r in rows if str(r['series_id'])==str(series_id) and str(r['id'])==str(ident)),None)
    if not anchor or not anchor.get('episode_key'):return None
    matching=[r for r in rows if r.get('episode_key')==anchor['episode_key']]
    count=len(matching)
    return {'version':revision,'vod_groups':True,'work_key':work,'episode_key':anchor['episode_key'],'variants_count':count,'anchor':dict(anchor,variants_count=count),'items':[dict(row,variants_count=count) for row in matching[offset:offset+limit]],'next':offset+limit if offset+limit<count else None}

def annotate_xtream_home(direct,owner,revision,source,kind,items):
    index=xtream_indexed(direct,owner,revision,kind)
    if index is None:return None
    names={str(c['id']):c['name'] for c in direct.categories(owner,revision,source,kind)}
    with xt_scope(index,names,direct.vod_group_guard) as db:
        import sqlite3
        db.row_factory=sqlite3.Row
        seen=set();out=[]
        for item in items:
            row=db.execute("SELECT * FROM xtream_vod_group_members WHERE collection=? AND kind=? AND category=? AND ident=? AND adult=0",(index.collection,kind,str(item.get('category','')),str(item.get('id','')))).fetchone()
            if row is None:continue
            ref=xt_ref(index,row)
            if ref['work_key'] in seen:continue
            seen.add(ref['work_key']);decorated=dict(item,work_key=ref['work_key'],name=ref['name'])
            for field in ('year','variant_quality','variant_audio','variant_subtitles'):
                if ref.get(field):decorated[field]=ref[field]
            if kind=='movie':decorated['variants_count']=db.execute("SELECT COUNT(DISTINCT ident) FROM xtream_vod_group_members WHERE collection=? AND kind=? AND work=? AND adult=0",(index.collection,kind,row['work'])).fetchone()[0]
            out.append(decorated)
        return out

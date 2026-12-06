"""Disk-backed catalog prototype. No media downloads; only M3U metadata.
Integration with authentication, network fetching and clients is intentionally separate.
"""
import re
import sqlite3
import time
import uuid
import unicodedata
from contextlib import contextmanager
from urllib.parse import urlsplit

MAX_ITEMS = 2_000_000
MAX_BYTES = 1_000_000_000
MAX_LINE = 65_536
BATCH = 2000
PAGE_MAX = 100
ATTR = re.compile(r'([\w-]+)="([^"]*)"')
HLS = re.compile(r'^#EXT-X-(?:TARGETDURATION|MEDIA-SEQUENCE|STREAM-INF|PLAYLIST-TYPE|ENDLIST)')
def normalize(s):
    return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c))

def classify(group, name, url):
    g=normalize(group); p=urlsplit(url).path.lower()
    if '/series/' in p or re.search(r'\b(?:series|seriados|temporadas)\b',g) or re.search(r'\bs\d{1,2}e\d{1,3}\b',name,re.I):
        return 'series'
    if '/movie/' in p or re.search(r'\b(?:filmes|movies|cinema|vod)\b',g):
        return 'movie'
    return 'live'

def iter_m3u(stream, max_bytes=MAX_BYTES, max_items=MAX_ITEMS):
    """Read a binary file-like stream with bounded line sizes and total bytes."""
    total=0; count=0; first=True; info=None
    while True:
        raw=stream.readline(MAX_LINE+1)
        if not raw: break
        total+=len(raw)
        if len(raw)>MAX_LINE or total>max_bytes: raise ValueError('Limite do catálogo excedido')
        line=raw.decode('utf-8-sig' if first else 'utf-8',errors='replace').strip()
        if first:
            first=False
            if not line.startswith('#EXTM3U'): raise ValueError('Catálogo M3U inválido')
            continue
        if HLS.match(line): raise ValueError('Envie o catálogo, não um manifesto HLS individual')
        if line.startswith('#EXTINF:'):
            parts=re.split(r',(?=(?:[^"]*"[^"]*")*[^"]*$)',line,maxsplit=1)
            attrs=dict(ATTR.findall(parts[0]))
            name=(parts[1].strip() if len(parts)>1 else '') or attrs.get('tvg-name') or 'Sem título'
            group=attrs.get('group-title') or 'Sem categoria'
            info=(name[:180],group[:120],attrs.get('tvg-logo','')[:2000],attrs.get('tvg-id','')[:200])
        elif line and not line.startswith('#'):
            if info:
                try:
                    u=urlsplit(line)
                    valid=u.scheme in ('http','https') and bool(u.hostname) and not u.username and not u.password and len(line)<=4000
                except ValueError: valid=False
                if valid:
                    count+=1
                    if count>max_items: raise ValueError('Catálogo excede 2 milhões de itens')
                    name,group,logo,tvg=info
                    yield (count,classify(group,name,line),group,name,normalize(name),logo,tvg,line)
            info=None
    if first or not count: raise ValueError('Catálogo vazio ou inválido')

class CatalogStore:
    def __init__(self, path):
        self.path=str(path)
        with self.connect() as db:
            # V3 has not been deployed; reject an incompatible experimental DB rather than overwrite it.
            cols={r['name'] for r in db.execute('PRAGMA table_info(catalog_versions)')}
            if cols and 'storage_id' not in cols:
                raise RuntimeError('Banco V3 experimental antigo: migração offline necessária')
            db.execute('PRAGMA auto_vacuum=INCREMENTAL')
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript("""
                CREATE TABLE IF NOT EXISTS catalog_versions (
                    storage_id INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, owner TEXT NOT NULL, created INTEGER NOT NULL,
                    count INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_active (
                    owner TEXT PRIMARY KEY, version INTEGER NOT NULL REFERENCES catalog_versions(storage_id)
                );
                CREATE TABLE IF NOT EXISTS catalog_items (
                    version INTEGER NOT NULL REFERENCES catalog_versions(storage_id) ON DELETE CASCADE,
                    seq INTEGER NOT NULL, kind TEXT NOT NULL, category TEXT NOT NULL,
                    name TEXT NOT NULL, search_name TEXT NOT NULL, logo TEXT NOT NULL,
                    tvg_id TEXT NOT NULL, url TEXT NOT NULL,
                    PRIMARY KEY(version,seq)
                ) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS cat_kind ON catalog_items(version,kind,seq);
                CREATE INDEX IF NOT EXISTS cat_group ON catalog_items(version,kind,category,seq);
                CREATE INDEX IF NOT EXISTS cat_search ON catalog_items(version,search_name,seq);
                CREATE TABLE IF NOT EXISTS catalog_groups (
                    version INTEGER NOT NULL REFERENCES catalog_versions(storage_id) ON DELETE CASCADE,
                    kind TEXT NOT NULL, category TEXT NOT NULL, count INTEGER NOT NULL,
                    PRIMARY KEY(version,kind,category)
                ) WITHOUT ROWID;
            """)
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=30)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()
    def import_stream(self, owner, stream, progress=None):
        """Write batches to staging. Switch active version only after success."""
        ver=uuid.uuid4().hex
        with self.connect() as db:
            key=db.execute("INSERT INTO catalog_versions(id,owner,created,count,state) VALUES (?,?,?,0,'loading')",(ver,owner,int(time.time()))).lastrowid
        count=0; batch=[]
        try:
            with self.connect() as db:
                for item in iter_m3u(stream):
                    batch.append((key,*item)); count+=1
                    if len(batch)>=BATCH:
                        self._batch(db,batch); batch=[]
                        if progress: progress(count)
                if batch: self._batch(db,batch)
                with db:
                    db.execute("UPDATE catalog_versions SET count=?,state='ready' WHERE id=?",(count,ver))
                    db.execute("INSERT INTO catalog_active(owner,version) VALUES (?,?) ON CONFLICT(owner) DO UPDATE SET version=excluded.version",(owner,key))
            return {'version':ver,'count':count}
        except BaseException:
            # Previous active version is not affected; failed staging can be garbage-collected.
            with self.connect() as db:
                db.execute("UPDATE catalog_versions SET state='failed' WHERE id=?",(ver,))
            raise
    @staticmethod
    def _batch(db,batch):
        groups={}
        for v,_,kind,cat,*_ in batch: groups[(v,kind,cat)]=groups.get((v,kind,cat),0)+1
        with db:
            db.executemany("INSERT INTO catalog_items VALUES (?,?,?,?,?,?,?,?,?)",batch)
            db.executemany("INSERT INTO catalog_groups VALUES (?,?,?,?) ON CONFLICT(version,kind,category) DO UPDATE SET count=count+excluded.count",[(*k,n) for k,n in groups.items()])
    @staticmethod
    def _active(db,owner):
        return db.execute("SELECT v.id,v.storage_id,v.count FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version WHERE a.owner=?",(owner,)).fetchone()
    def summary(self,owner):
        with self.connect() as db:
            db.execute('BEGIN')
            a=self._active(db,owner)
            if not a:return {'version':None,'count':0,'groups':[]}
            return {'version':a['id'],'count':a['count'],'groups':[dict(r) for r in db.execute('SELECT kind,category,count FROM catalog_groups WHERE version=? ORDER BY kind,category',(a['storage_id'],))]}
    def page(self,owner,*,kind=None,category=None,query=None,after=0,limit=60,version=None):
        """Page by cursor, not OFFSET. Search is normalized title prefix.
        The API must derive owner from an authenticated, active device, never client input.
        """
        limit=max(1,min(PAGE_MAX,int(limit))); after=max(0,int(after))
        with self.connect() as db:
            db.execute('BEGIN')
            a=self._active(db,owner)
            if not a:return {'version':None,'items':[],'next':None}
            v=a['id']
            if version is not None and version!=v:raise ValueError('Catálogo atualizado; reinicie a navegação')
            where=['version=?','seq>?']; args=[a['storage_id'],after]
            if kind:
                if kind not in ('live','movie','series'):raise ValueError('Tipo inválido')
                where.append('kind=?');args.append(kind)
            if category is not None:where.append('category=?');args.append(category)
            if query:
                q=normalize(query[:180]);where.extend(['search_name>=?','search_name<?']);args.extend([q,q+'\U0010ffff'])
            sql='SELECT seq,kind,category,name,logo,tvg_id FROM catalog_items WHERE '+' AND '.join(where)+' ORDER BY seq LIMIT ?'
            rows=[dict(r) for r in db.execute(sql,(*args,limit+1))]
            return {'version':v,'items':rows[:limit],'next':rows[limit-1]['seq'] if len(rows)>limit else None}
    def playback_url(self,owner,version,seq):
        with self.connect() as db:
            row=db.execute('SELECT i.url FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version JOIN catalog_items i ON i.version=a.version WHERE a.owner=? AND v.id=? AND i.seq=?',(owner,version,int(seq))).fetchone()
            return row['url'] if row else None

    def collect_inactive(self):
        """Remove failed/superseded catalog rows in bounded transactions.
        The active pointer is rechecked in each transaction. Never remove loading versions.
        This is a single-worker maintenance operation; free pages can be reused by later imports.
        """
        with self.connect() as db:
            keys=[r[0] for r in db.execute("SELECT storage_id FROM catalog_versions WHERE state IN ('ready','failed') AND storage_id NOT IN (SELECT version FROM catalog_active)")]
        removed=0
        for key in keys:
            while True:
                with self.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    if db.execute('SELECT 1 FROM catalog_active WHERE version=?',(key,)).fetchone():break
                    n=db.execute('DELETE FROM catalog_items WHERE version=? AND seq IN (SELECT seq FROM catalog_items WHERE version=? ORDER BY seq LIMIT 2000)',(key,key)).rowcount
                    removed+=n
                    if not n:
                        db.execute("DELETE FROM catalog_versions WHERE storage_id=? AND state IN ('ready','failed')",(key,))
                        break
        with self.connect() as db:
            db.execute('PRAGMA incremental_vacuum(2048)')
        return removed

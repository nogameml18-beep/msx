"""Disk-backed catalog prototype. No media downloads; only M3U metadata.
Integration with authentication, network fetching and clients is intentionally separate.
"""
import re
import hashlib
import json
import sqlite3
import time
import uuid
import unicodedata
from contextlib import contextmanager
from urllib.parse import urlsplit

MAX_ITEMS = 2_000_000
MAX_BYTES = 1_000_000_000
MAX_LINE = 65_536
BATCH = 4000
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

class CatalogIntegrityError(ValueError):
    def __init__(self,received,accepted,rejected):
        self.received=received;self.accepted=accepted;self.rejected=rejected
        super().__init__(f'Catálogo incompleto: {received} entradas, {accepted} válidas, {rejected} rejeitadas. A versão anterior foi preservada.')

def iter_m3u(stream, max_bytes=MAX_BYTES, max_items=MAX_ITEMS):
    """Count every EXTINF record; never silently discard an invalid record."""
    total=0; count=0; received=0; rejected=0; first=True; info=None
    while True:
        raw=stream.readline(MAX_LINE+1)
        if not raw: break
        total+=len(raw)
        if len(raw)>MAX_LINE or total>max_bytes: raise ValueError('Limite do catálogo excedido')
        line=raw.decode('utf-8-sig' if first else 'utf-8',errors='strict').strip()
        if first:
            first=False
            if not line.startswith('#EXTM3U'): raise ValueError('Catálogo M3U inválido')
            continue
        if HLS.match(line): raise ValueError('Envie o catálogo, não um manifesto HLS individual')
        if line.startswith('#EXTINF:'):
            if info is not None:rejected+=1
            received+=1
            if received>max_items:raise ValueError('Catálogo excede o limite integral de entradas')
            parts=re.split(r',(?=(?:[^"]*"[^"]*")*[^"]*$)',line,maxsplit=1)
            attrs=dict(ATTR.findall(parts[0]))
            name=(parts[1].strip() if len(parts)>1 else '') or attrs.get('tvg-name') or 'Sem título'
            group=attrs.get('group-title') or 'Sem categoria'
            info=(name,group,attrs.get('tvg-logo',''),attrs.get('tvg-id',''))
        elif line and not line.startswith('#'):
            if info is None:
                received+=1;rejected+=1
                if received>max_items:raise ValueError('Catálogo excede o limite integral de entradas')
                continue
            try:
                u=urlsplit(line)
                valid=u.scheme in ('http','https') and bool(u.hostname) and not u.username and not u.password and not any(c.isspace() or ord(c)<32 for c in line)
                _=u.port
            except ValueError: valid=False
            if valid:
                count+=1
                name,group,logo,tvg=info
                yield (count,classify(group,name,line),group,name,normalize(name),logo,tvg,line)
            else:rejected+=1
            info=None
    if info is not None:rejected+=1
    if rejected or received!=count:raise CatalogIntegrityError(received,count,rejected)
    if first or not count:raise ValueError('Catálogo vazio ou inválido')

class CatalogStore:
    def __init__(self, path):
        self.path=str(path)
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
                    count INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL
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
                CREATE INDEX IF NOT EXISTS cat_kind ON catalog_items(version,kind,seq);
                CREATE INDEX IF NOT EXISTS cat_group ON catalog_items(version,kind,category,seq);
                CREATE INDEX IF NOT EXISTS cat_meta ON catalog_items(meta_id,version,seq);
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
        db.execute('PRAGMA cache_size=-8192')
        try:
            with db:
                yield db
        finally:
            db.close()
    def import_stream(self, owner, stream, progress=None, *, scope=None):
        """Write batches to staging. Switch active version only after success."""
        ver=uuid.uuid4().hex
        scope_name=scope or 'private:'+owner
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO metadata_scopes(name) VALUES (?)',(scope_name,))
            scope_id=db.execute('SELECT id FROM metadata_scopes WHERE name=?',(scope_name,)).fetchone()[0]
            key=db.execute("INSERT INTO catalog_versions(id,owner,created,scope_id,count,state) VALUES (?,?,?,?,0,'loading')",(ver,owner,int(time.time()),scope_id)).lastrowid
        count=0; batch=[]
        try:
            with self.connect() as db:
                db.execute('CREATE TEMP TABLE IF NOT EXISTS incoming_metadata(fingerprint BLOB PRIMARY KEY,kind TEXT,category TEXT,name TEXT,search_name TEXT,logo TEXT,tvg_id TEXT) WITHOUT ROWID')
                for item in iter_m3u(stream):
                    batch.append((key,*item)); count+=1
                    if len(batch)>=BATCH:
                        self._batch(db,batch,scope_id,scope_name); batch=[]
                        if progress: progress(count)
                if batch:
                    self._batch(db,batch,scope_id,scope_name)
                    if progress:progress(count)
                with db:
                    saved=db.execute('SELECT count(*) FROM catalog_items WHERE version=?',(key,)).fetchone()[0]
                    grouped=db.execute('SELECT COALESCE(sum(count),0) FROM catalog_groups WHERE version=?',(key,)).fetchone()[0]
                    if saved!=count or grouped!=count:raise CatalogIntegrityError(count,min(saved,grouped),abs(count-min(saved,grouped)))
                    # Only a successful explicit replacement retires the previous active version.
                    db.execute("UPDATE catalog_versions SET state='retired' WHERE storage_id=(SELECT version FROM catalog_active WHERE owner=?)",(owner,))
                    db.execute("UPDATE catalog_versions SET count=?,state='ready' WHERE id=?",(count,ver))
                    db.execute("INSERT INTO catalog_active(owner,version) VALUES (?,?) ON CONFLICT(owner) DO UPDATE SET version=excluded.version",(owner,key))
            return {'version':ver,'count':count}
        except BaseException:
            # Previous active version is not affected; failed staging can be garbage-collected.
            with self.connect() as db:
                db.execute("UPDATE catalog_versions SET state='failed' WHERE id=?",(ver,))
            raise
    @staticmethod
    def _batch(db,batch,scope_id,scope_name):
        groups={}; values={}; pending=[]; prefixes={}
        origin=urlsplit(scope_name)
        for v,seq,kind,cat,name,search,logo,tvg,url in batch:
            # Exact public-looking cover references can be interned; query/userinfo and
            # same-origin or non-HTTPS covers remain in the private membership.
            try:
                p=urlsplit(logo) if logo else None
                public=bool(p and p.scheme=='https' and p.hostname and not p.query and not p.fragment and not p.username and not p.password and origin.hostname and p.hostname!=origin.hostname)
            except ValueError:public=False
            shared_logo=logo if public else ''
            private_logo='' if public else logo
            meta=(kind,cat,name,search,shared_logo,tvg)
            fingerprint=hashlib.blake2b(json.dumps(meta,ensure_ascii=False,separators=(',',':')).encode(),digest_size=16).digest()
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
            # Join the batch against the indexed fingerprint table inside SQLite,
            # instead of serializing every existing metadata row back to Python.
            db.execute('DELETE FROM incoming_metadata')
            db.executemany('INSERT INTO incoming_metadata VALUES (?,?,?,?,?,?,?)',[(k,*m) for k,m in values.items()])
            db.execute("""INSERT OR IGNORE INTO shared_metadata(scope,fingerprint,kind,category,name,search_name,logo,tvg_id)
                SELECT ?,fingerprint,kind,category,name,search_name,logo,tvg_id FROM incoming_metadata""",(scope_id,))
            collision=db.execute("""SELECT 1 FROM incoming_metadata n JOIN shared_metadata m ON m.scope=? AND m.fingerprint=n.fingerprint
                WHERE (m.kind,m.category,m.name,m.search_name,m.logo,m.tvg_id)<>(n.kind,n.category,n.name,n.search_name,n.logo,n.tvg_id) LIMIT 1""",(scope_id,)).fetchone()
            if collision:raise ValueError('Colisão de metadados')
            ids=dict(db.execute('SELECT n.fingerprint,m.id FROM incoming_metadata n JOIN shared_metadata m ON m.scope=? AND m.fingerprint=n.fingerprint',(scope_id,)))
            version=pending[0][0]
            common=[p for p,n in prefixes.items() if n>=2]
            db.executemany('INSERT OR IGNORE INTO private_url_prefixes(version,prefix) VALUES (?,?)',[(version,p) for p in common])
            prefix_ids={}
            for offset in range(0,len(common),500):
                part=common[offset:offset+500];q=','.join('?' for _ in part)
                prefix_ids.update((row['prefix'],row['id']) for row in db.execute('SELECT id,prefix FROM private_url_prefixes WHERE version=? AND prefix IN ('+q+')',(version,*part)))
            db.executemany('INSERT INTO catalog_items VALUES (?,?,?,?,?,?,?,?)',[(v,seq,ids[f],kind,cat,logo,tail if prefix in prefix_ids else url,prefix_ids.get(prefix)) for v,seq,f,kind,cat,logo,url,prefix,tail in pending])
            db.executemany("INSERT INTO catalog_groups VALUES (?,?,?,?) ON CONFLICT(version,kind,category) DO UPDATE SET count=count+excluded.count",[(*k,n) for k,n in groups.items()])
    @staticmethod
    def _active(db,owner):
        return db.execute("SELECT v.id,v.storage_id,v.scope_id,v.count FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version WHERE a.owner=?",(owner,)).fetchone()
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
            where=['i.version=?','i.seq>?']; args=[a['storage_id'],after]
            if kind:
                if kind not in ('live','movie','series'):raise ValueError('Tipo inválido')
                where.append('i.kind=?');args.append(kind)
            if category is not None:where.append('i.category=?');args.append(category)
            if query:
                q=normalize(query[:180]);where.extend(['m.scope=?','m.search_name>=?','m.search_name<?']);args.extend([a['scope_id'],q,q+'\U0010ffff'])
            sql="SELECT i.seq,i.kind,i.category,m.name,CASE WHEN i.private_logo<>'' THEN i.private_logo ELSE m.logo END AS logo,m.tvg_id FROM catalog_items i JOIN shared_metadata m ON m.id=i.meta_id WHERE "+' AND '.join(where)+' ORDER BY i.seq LIMIT ?'
            rows=[dict(r) for r in db.execute(sql,(*args,limit+1))]
            return {'version':v,'items':rows[:limit],'next':rows[limit-1]['seq'] if len(rows)>limit else None}
    def playback_url(self,owner,version,seq):
        with self.connect() as db:
            row=db.execute("SELECT COALESCE(p.prefix,'')||i.url AS url FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version JOIN catalog_items i ON i.version=a.version LEFT JOIN private_url_prefixes p ON p.id=i.url_prefix_id AND p.version=i.version WHERE a.owner=? AND v.id=? AND i.seq=? AND (i.url_prefix_id IS NULL OR p.id IS NOT NULL)",(owner,version,int(seq))).fetchone()
            return row['url'] if row else None

    def collect_inactive(self):
        """Remove explicitly retired versions and failed staging rows in bounded transactions.
        The active pointer is rechecked in each transaction. Never remove loading versions.
        This is a single-worker maintenance operation; free pages can be reused by later imports.
        """
        with self.connect() as db:
            keys=[r[0] for r in db.execute("SELECT storage_id FROM catalog_versions WHERE state IN ('retired','failed') AND storage_id NOT IN (SELECT version FROM catalog_active)")]
        removed=0
        for key in keys:
            while True:
                with self.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    if db.execute('SELECT 1 FROM catalog_active WHERE version=?',(key,)).fetchone():break
                    n=db.execute('DELETE FROM catalog_items WHERE version=? AND seq IN (SELECT seq FROM catalog_items WHERE version=? ORDER BY seq LIMIT 2000)',(key,key)).rowcount
                    removed+=n
                    if not n:
                        db.execute("DELETE FROM catalog_versions WHERE storage_id=? AND state IN ('retired','failed')",(key,))
                        break
        # Do not scan metadata or vacuum on a normal import with nothing retired.
        if not keys:return removed
        # No metadata is removed while a membership (including staging) references it.
        last=0
        while True:
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                ids=[r[0] for r in db.execute('SELECT m.id FROM shared_metadata m WHERE m.id>? AND NOT EXISTS (SELECT 1 FROM catalog_items i WHERE i.meta_id=m.id) ORDER BY m.id LIMIT 2000',(last,))]
                if not ids:break
                db.executemany('DELETE FROM shared_metadata WHERE id=? AND NOT EXISTS (SELECT 1 FROM catalog_items i WHERE i.meta_id=shared_metadata.id)',[(x,) for x in ids])
                last=ids[-1]
        with self.connect() as db:
            db.execute('PRAGMA incremental_vacuum(2048)')
        return removed

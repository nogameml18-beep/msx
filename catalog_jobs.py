"""Experimental persistent import queue for authorized M3U catalogs."""
import contextlib
import json
import os
from provider_registry import ProviderRegistry, resolve, base_url
import http.client
import ipaddress
import shutil
import socket
import ssl
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, urlencode

import android_device_cloud as android_cloud
from catalog_store import CatalogStore, CatalogIntegrityError
from xtream_direct import XtreamDirect, source_from_m3u
from source_vault import SourceVault, PREFIX

ALLOWED_PORTS = (80,443,8080,8443,8000,25461)
MAX_QUEUED = 10
MIN_FREE_BYTES = 64 * 1024 * 1024
DEFAULT_RAILWAY_BUDGET_MB = 400

def validate_url(url):
    if not isinstance(url,str) or len(url)>4000 or any(c.isspace() or ord(c)<32 for c in url):
        raise ValueError('URL de catálogo inválida')
    try:
        u=urlsplit(url)
        port=u.port or (443 if u.scheme=='https' else 80)
    except ValueError:
        raise ValueError('URL de catálogo inválida') from None
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.fragment or port not in ALLOWED_PORTS:
        raise ValueError('URL de catálogo inválida ou porta não permitida')
    return u,port

class TemporaryCatalogError(ValueError):
    """Keep transport status without exposing the source URL or response body."""
    def __init__(self, message, status=503, retry_after=None):
        super().__init__(message)
        self.status = status
        delay = str(retry_after or '').strip()
        self.retry_after = int(delay) if delay.isascii() and delay.isdigit() and len(delay)<=8 else 0


class TimedReader:
    def __init__(self,response,seconds=600):
        self.response=response
        self.deadline=time.monotonic()+seconds
        self.received=0
        self.expected=response.length
    def readline(self,limit):
        if time.monotonic()>self.deadline:
            raise ValueError('Tempo limite de importação atingido')
        data=self.response.readline(limit)
        self.received+=len(data)
        if not data and self.expected is not None and self.received!=self.expected:raise ValueError('Transferência HTTP incompleta')
        return data

@contextlib.contextmanager
def open_catalog(url, *, timeout=15, seconds=600):
    u,port=validate_url(url)
    conn=None
    try:
        addresses=socket.getaddrinfo(u.hostname,port,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('Endereço de origem não público')
        ip=addresses[0][4][0]
        conn=(http.client.HTTPSConnection(u.hostname,port,timeout=timeout,context=ssl.create_default_context()) if u.scheme=='https' else http.client.HTTPConnection(u.hostname,port,timeout=timeout))
        conn._create_connection=lambda address,timeout=None,source_address=None: socket.create_connection((ip,port),timeout,source_address)
        conn.request('GET',(u.path or '/')+('?' + u.query if u.query else ''),headers={'Accept':'*/*','User-Agent':'WhoVision-Catalog/3.0','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status!=200:
            message='Origem não retornou catálogo HTTP 200; redirecionamentos não aceitos'
            if response.status in (408,429) or 500<=response.status<600:
                raise TemporaryCatalogError(message,response.status,response.getheader('Retry-After'))
            raise ValueError(message)
        if response.getheader('Content-Encoding','identity').lower() not in ('','identity'):
            raise ValueError('Codificação de catálogo não suportada')
        yield TimedReader(response,seconds=seconds)
    except (OSError,http.client.HTTPException):
        raise TemporaryCatalogError('Falha de conexão com a origem do catálogo') from None
    finally:
        if conn:conn.close()

class CatalogJobs:
    def __init__(self,path,opener=open_catalog):
        self.store=CatalogStore(path)
        self.vault=SourceVault(path)
        self.provider=ProviderRegistry(self.store)
        self.scoped_provider_urls=None
        self.migration_allowed=None
        self.opener=opener
        self.direct=XtreamDirect(opener,account_opener=(lambda url:open_catalog(url,timeout=4,seconds=6))
                                 if opener is open_catalog else opener)
        self.wake=threading.Event()
        self.stop=threading.Event()
        self.worker=None
        self.guard=threading.Lock()
        with self.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS import_jobs (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, source TEXT NOT NULL,
                    state TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
                    message TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL,
                    updated INTEGER NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_per_owner ON import_jobs(owner)
                  WHERE state IN ('queued','running');
                CREATE INDEX IF NOT EXISTS import_job_queue ON import_jobs(state,created);
                CREATE TABLE IF NOT EXISTS device_playlists (
                    id TEXT PRIMARY KEY, device TEXT NOT NULL, name TEXT NOT NULL,
                    created INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS device_playlist_owner ON device_playlists(device);
                CREATE TABLE IF NOT EXISTS direct_playlists(owner TEXT PRIMARY KEY, revision TEXT NOT NULL, source TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS m3u_refresh_sources(owner TEXT PRIMARY KEY, revision TEXT NOT NULL, source TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS direct_views(owner TEXT NOT NULL,revision TEXT NOT NULL,kind TEXT NOT NULL,category TEXT NOT NULL,item TEXT NOT NULL,day INTEGER NOT NULL,views INTEGER NOT NULL DEFAULT 1,PRIMARY KEY(owner,revision,kind,category,item,day)) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS view_receipts(nonce TEXT PRIMARY KEY,created INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS view_receipts_created ON view_receipts(created);
                CREATE TABLE IF NOT EXISTS removed_primary (device TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS android_pending_playlist_apply (
                    job TEXT PRIMARY KEY, device TEXT NOT NULL, previous_choice TEXT
                );
                CREATE TABLE IF NOT EXISTS device_playlist_choice (
                    device TEXT PRIMARY KEY, playlist TEXT NOT NULL
                );
            """)
            db.execute('BEGIN IMMEDIATE')
            android_cloud.migrate_catalog(db)
        self._protect_existing_sources()
    def _protect_existing_sources(self):
        # Validate the key for existing encrypted rows and upgrade older plaintext
        # source records atomically. No active catalog is removed or reimported.
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for row in db.execute("SELECT id,owner,source FROM import_jobs WHERE source<>''").fetchall():
                context='job:'+row['owner']+':'+row['id']
                if row['source'].startswith(PREFIX):self.vault.open(row['source'],context)
                else:db.execute('UPDATE import_jobs SET source=? WHERE id=?',(self.vault.seal(row['source'],context),row['id']))
            for row in db.execute('SELECT owner,revision,source FROM direct_playlists').fetchall():
                context='direct:'+row['owner']+':'+row['revision']
                if row['source'].startswith(PREFIX):self.vault.open(row['source'],context)
                else:db.execute('UPDATE direct_playlists SET source=? WHERE owner=?',(self.vault.seal(row['source'],context),row['owner']))
            for row in db.execute('SELECT owner,revision,source FROM m3u_refresh_sources').fetchall():
                self.vault.open(row['source'],'m3u:'+row['owner']+':'+row['revision'])
    def direct_source(self,owner):
        with self.store.connect() as db:
            row=db.execute('SELECT revision,source FROM direct_playlists WHERE owner=?',(owner,)).fetchone()
            return (row['revision'],json.loads(self.vault.open(row['source'],'direct:'+owner+':'+row['revision']))) if row else None
    def _active(self,db,owner):
        direct=db.execute('SELECT revision AS id FROM direct_playlists WHERE owner=?',(owner,)).fetchone()
        if direct:return {'id':direct['id'],'count':None,'mode':'xtream','ready':True}
        local=self.store._active(db,owner)
        return dict(local,mode='m3u',ready=True) if local else None
    def record_view(self,owner,revision,ticket):
        kind,cat,ident,nonce=self.direct.verify_view(owner,revision,ticket)
        now=int(time.time());day=now//86400
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM direct_playlists WHERE owner=? AND revision=?',(owner,revision)).fetchone():raise ValueError('Lista alterada')
            db.execute('DELETE FROM view_receipts WHERE created<?',(now-3600,))
            added=db.execute('INSERT OR IGNORE INTO view_receipts VALUES (?,?)',(nonce,now)).rowcount
            if added:db.execute('INSERT INTO direct_views VALUES (?,?,?,?,?,?,1) ON CONFLICT(owner,revision,kind,category,item,day) DO UPDATE SET views=views+1',(owner,revision,kind,cat,ident,day))
            db.execute('DELETE FROM direct_views WHERE owner=? AND day<?',(owner,day-29))
        return {'recorded':bool(added)}
    def top_views(self,owner,revision,config,kind,*,days=30):
        if kind not in ('movie','series') or type(days) is not int or days not in (7,30):
            raise ValueError('Tipo ou período inválido')
        with self.store.connect() as db:
            rows=db.execute('SELECT category,item,SUM(views) AS views FROM direct_views WHERE owner=? AND revision=? AND kind=? AND day>=? GROUP BY category,item ORDER BY views DESC,item,category LIMIT 10',(owner,revision,kind,int(time.time())//86400-(days-1))).fetchall()
        items=[]
        for row in rows:
            try:item=self.direct.resolve_item(owner,revision,config,kind,row['category'],row['item'])
            except ValueError:continue
            item['views']=row['views'];items.append(item)
        return items
    def playlist_rows(self,device):
        with self.store.connect() as db:
            db.execute('BEGIN')
            return self._playlist_rows(db,device)
    def _playlist_rows(self,db,device):
        rows=[]
        for p in db.execute('SELECT id,name FROM device_playlists WHERE device=? ORDER BY created,id',(device,)):
            a=self._active(db,p['id'])
            job=db.execute('SELECT state,count FROM import_jobs WHERE owner=? ORDER BY created DESC,rowid DESC LIMIT 1',(p['id'],)).fetchone()
            rows.append(dict(p,count=a['count'] if a else 0,mode=a['mode'] if a else None,ready=bool(a),state=job['state'] if job else 'ready' if a else None,processed=job['count'] if job else 0))
        default=self._active(db,device)
        if default:rows.insert(0,dict(id=device,name='Lista principal',count=default['count'],mode=default['mode'],ready=True,state='ready'))
        choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(device,)).fetchone()
        available=[r['id'] for r in rows if r['ready']]
        selected=None if choice and choice[0]=='!tv-detached' else choice[0] if choice and choice[0] in available else available[0] if available else None
        return [dict(r,selected=r['id']==selected) for r in rows]
    def android_playlist_snapshot(self,device,*,active=True):
        with self.store.connect() as db:
            db.execute('BEGIN')
            counter=db.execute('SELECT revision FROM android_playlist_revisions WHERE device=?',(device,)).fetchone()
            revision=counter[0] if counter else 0
            if not active:return [],revision,None,'',False,False
            rows=self._playlist_rows(db,device)
            selected=next((r['id'] for r in rows if r['selected']),None)
            choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(device,)).fetchone()
            primary_removed=bool(db.execute('SELECT 1 FROM removed_primary WHERE device=?',(device,)).fetchone())
            catalog=self._active(db,selected) if selected else None
            return rows,revision,selected,(catalog['id'] if catalog else ''),bool(choice and choice[0]=='!tv-detached'),primary_removed
    def selected_owner(self,device):
        with self.store.connect() as db:
            return self._selected_owner(db,device)

    @staticmethod
    def _selected_owner(db,device):
        # Ordering must match playlist_rows: explicit ready choice, primary,
        # then oldest ready additional list (id breaks timestamp ties).
        row=db.execute("""WITH candidates(id,priority,created) AS (
                SELECT ?,0,0
                UNION ALL
                SELECT id,1,created FROM device_playlists WHERE device=?
            )
            SELECT '!tv-detached' AS id,-1 AS priority,0 AS created
            FROM device_playlist_choice WHERE device=? AND playlist='!tv-detached'
            UNION ALL
            SELECT c.id,CASE WHEN c.id=(SELECT playlist FROM device_playlist_choice WHERE device=?) THEN 0 ELSE c.priority+1 END AS priority,c.created FROM candidates c
            WHERE (EXISTS(SELECT 1 FROM direct_playlists d WHERE d.owner=c.id)
               OR EXISTS(SELECT 1 FROM catalog_active a
                         JOIN catalog_versions v ON v.storage_id=a.version
                         WHERE a.owner=c.id))
            ORDER BY priority,created,id
            LIMIT 1""",(device,device,device,device)).fetchone()
        return None if row and row['id']=='!tv-detached' else row['id'] if row else device

    def activation_snapshot(self,db,device,legacy,*,diagnostics=False):
        # Same attached transaction as the license read. Neither legacy nor
        # a prior selection may mask a deliberate detach.
        counter=db.execute('SELECT revision FROM media.android_playlist_revisions WHERE device=?',(device,)).fetchone()
        owner=self._selected_owner(db,device)
        revision=counter[0] if counter else 0
        if owner is None:return owner,None,'[]','detached',revision
        if db.execute('SELECT 1 FROM media.removed_primary WHERE device=?',(device,)).fetchone():legacy='[]'
        catalog=self._active(db,owner)
        stage='ready' if catalog or legacy!='[]' else 'waiting'
        if stage=='waiting' and diagnostics:
            job=db.execute("SELECT state FROM media.import_jobs WHERE owner=? "
                "OR owner IN (SELECT id FROM media.device_playlists WHERE device=?) "
                "ORDER BY CASE WHEN state IN ('queued','running') THEN 0 ELSE 1 END, "
                "updated DESC,rowid DESC LIMIT 1",(device,device)).fetchone()
            if job and job['state'] in ('queued','running','failed'):
                stage='failed' if job['state']=='failed' else 'loading'
        return owner,catalog,legacy,stage,revision
    @staticmethod
    def has_saved_playlist(db,device):
        return bool(db.execute("""WITH owners(id) AS (
            SELECT ? UNION ALL SELECT id FROM media.device_playlists WHERE device=?)
            SELECT 1 FROM owners o WHERE EXISTS(SELECT 1 FROM media.direct_playlists WHERE owner=o.id)
            OR EXISTS(SELECT 1 FROM media.catalog_active a JOIN media.catalog_versions v
                ON v.storage_id=a.version WHERE a.owner=o.id AND v.count>0 AND v.state='ready') LIMIT 1""",
            (device,device)).fetchone())

    def publish_activation(self,db,device,staged,url):
        """Called only with the license DB transaction and attached catalog."""
        if db.execute("SELECT 1 FROM media.import_jobs WHERE owner=? AND state IN ('queued','running')",
                      (device,)).fetchone():
            raise ValueError('Já existe uma importação em andamento para este dispositivo.')
        revision=staged['version']
        row=db.execute("""SELECT storage_id FROM media.catalog_versions
            WHERE owner=? AND id=? AND state='loading' AND count>0""",(device,revision)).fetchone()
        if not row:raise ValueError('Lista não disponível para ativação.')
        source=self.vault.seal(url,'m3u:'+device+':'+revision)
        db.execute("""UPDATE media.catalog_versions SET state='retired'
            WHERE storage_id=(SELECT version FROM media.catalog_active WHERE owner=?)""",(device,))
        db.execute("UPDATE media.catalog_versions SET state='ready' WHERE storage_id=?",(row[0],))
        db.execute("""INSERT INTO media.catalog_active(owner,version) VALUES (?,?)
            ON CONFLICT(owner) DO UPDATE SET version=excluded.version""",(device,row[0]))
        db.execute('DELETE FROM media.direct_playlists WHERE owner=?',(device,))
        db.execute('DELETE FROM media.direct_views WHERE owner=?',(device,))
        db.execute('DELETE FROM media.removed_primary WHERE device=?',(device,))
        db.execute("""INSERT INTO media.m3u_refresh_sources VALUES (?,?,?) ON CONFLICT(owner)
            DO UPDATE SET revision=excluded.revision,source=excluded.source""",(device,revision,source))
        db.execute("""INSERT INTO media.device_playlist_choice VALUES (?,?)
            ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist""",(device,device))

    def detach_playlist(self,device):
        with self.store.connect() as db:
            db.execute('INSERT INTO device_playlist_choice VALUES (?,?) ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist',(device,'!tv-detached'))
    def select_playlist(self,device,ident):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if ident!=device and not db.execute('SELECT 1 FROM device_playlists WHERE id=? AND device=?',(ident,device)).fetchone():
                raise ValueError('Lista não vinculada ao dispositivo')
            if not self._active(db,ident):raise ValueError('Lista ainda não disponível')
            db.execute('INSERT INTO device_playlist_choice VALUES (?,?) ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist',(device,ident))
        return self.playlist_rows(device)
    def playlist_owner(self,device,ident):
        if not ident or ident==device:return device
        with self.store.connect() as db:
            if not db.execute('SELECT 1 FROM device_playlists WHERE device=? AND id=?',(device,ident)).fetchone():raise ValueError('Lista não vinculada ao dispositivo')
        return ident
    def add_playlist(self,device,name,url,*,apply=False):
        name=str(name).strip()
        if not 1<=len(name)<=80:raise ValueError('Nome da lista inválido')
        validate_url(url)
        ident=device+':'+uuid.uuid4().hex
        return self._enqueue(ident,url,new_playlist=(device,name),apply_device=device if apply else None)
    def rename_playlist(self,device,ident,name):
        name=str(name).strip()
        if not 1<=len(name)<=80:raise ValueError('Nome inválido')
        with self.store.connect() as db:
            if not db.execute('UPDATE device_playlists SET name=? WHERE device=? AND id=?',(name,device,ident)).rowcount:raise ValueError('Lista não encontrada')
        return self.playlist_rows(device)
    def primary_removed(self,device):
        with self.store.connect() as db:
            return bool(db.execute('SELECT 1 FROM removed_primary WHERE device=?',(device,)).fetchone())
    def remove_playlist(self,device,ident):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if ident!=device and not db.execute('SELECT 1 FROM device_playlists WHERE device=? AND id=?',(device,ident)).fetchone():raise ValueError('Lista não encontrada')
            if ident==device and not self._active(db,device):raise ValueError('Lista principal não encontrada')
            if db.execute("SELECT 1 FROM import_jobs WHERE owner=? AND state IN ('queued','running')",(ident,)).fetchone():raise ValueError('Aguarde a importação terminar')
            db.execute('DELETE FROM device_playlist_choice WHERE device=? AND playlist=?',(device,ident))
            db.execute("UPDATE catalog_versions SET state='retired' WHERE storage_id=(SELECT version FROM catalog_active WHERE owner=?)",(ident,))
            db.execute('DELETE FROM catalog_active WHERE owner=?',(ident,))
            db.execute('DELETE FROM direct_playlists WHERE owner=?',(ident,))
            db.execute('DELETE FROM m3u_refresh_sources WHERE owner=?',(ident,))
            db.execute('DELETE FROM direct_views WHERE owner=?',(ident,))
            db.execute('DELETE FROM device_playlists WHERE id=? AND device=?',(ident,device))
            if ident==device:db.execute('INSERT OR IGNORE INTO removed_primary(device) VALUES (?)',(device,))
        self.direct.invalidate(ident)
        self.wake.set()
        return self.playlist_rows(device)
    def recover(self):
        # Do not retry interrupted imports silently. Preserve the previous active catalog.
        with self.store.connect() as db:
            db.execute("UPDATE import_jobs SET state='failed',source='',message='Importação interrompida; envie novamente',updated=? WHERE state='running'",(int(time.time()),))
            db.execute("UPDATE catalog_versions SET state='failed' WHERE state='loading'")
            db.execute("""DELETE FROM android_pending_playlist_apply WHERE NOT EXISTS
                (SELECT 1 FROM import_jobs WHERE id=android_pending_playlist_apply.job AND state='queued')""")
        self.store.collect_inactive()
    def check_space(self):
        # Explicit budget also protects hosted volumes when statvfs reports the
        # underlying filesystem rather than the service's quota.
        path=Path(self.store.path)
        budget=int(os.getenv('WV_CATALOG_DISK_MB',str(DEFAULT_RAILWAY_BUDGET_MB if os.getenv('RAILWAY_SERVICE_ID') else 0)))
        size=0
        for suffix in ('','-wal','-shm','-journal'):
            try:size+=Path(str(path)+suffix).stat().st_size
            except FileNotFoundError:pass
        if (budget>0 and size>=budget*1_000_000) or shutil.disk_usage(path.parent).free<MIN_FREE_BYTES:
            raise ValueError('Espaço de armazenamento insuficiente para importar')
    def enqueue(self,owner,url,*,apply_device=None):
        validate_url(url)
        return self._enqueue(owner,url,apply_device=apply_device)
    def enqueue_provider(self,owner,code,user,password,output):
        request=self.provider.request(code,user,password,output)
        return self._enqueue(owner,json.dumps(request,ensure_ascii=False),initial_only=True)
    def enqueue_scoped_provider(self,owner,group,user,password,output,*,detached=False,origin_hint=None):
        from provider_registry import credentials, scoped_dns_origin
        if not self.scoped_provider_urls:raise ValueError('Provedor indisponível')
        urls=self.scoped_provider_urls(owner,group)
        if origin_hint is not None:
            # Only the matched registered origin gets the credentials. It is
            # checked again against the current scoped DNS list by the worker.
            urls=[scoped_dns_origin(origin_hint,urls)]
        if not urls:raise ValueError('Provedor sem DNS disponível')
        auth,output=credentials(user,password,output)
        request={'type':'provider','group':group,'auth':auth,'output':output,'urls':urls}
        if detached:
            target=owner+':'+uuid.uuid4().hex
            return self._enqueue(target,json.dumps(request,ensure_ascii=False),new_playlist=(owner,'Lista conectada pela TV'),detached=True)
        return self._enqueue(owner,json.dumps(request,ensure_ascii=False),initial_only=True)
    def _enqueue(self,owner,url,new_playlist=None,initial_only=False,expected_revision=None,detached=False,apply_device=None):
        # Direct sources do not need a full catalog on disk.
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if expected_revision is not None:
                active=self._active(db,owner)
                if not active or active['id']!=expected_revision:raise ValueError('Lista alterada; tente novamente')
            if initial_only:
                existing=self._active(db,owner)
                removed=db.execute('SELECT 1 FROM removed_primary WHERE device=?',(owner,)).fetchone()
                additional=db.execute('SELECT 1 FROM device_playlists WHERE device=? LIMIT 1',(owner,)).fetchone()
                if existing or removed or additional:raise ValueError('Lista protegida; alterações somente pelo administrador')
            if db.execute("SELECT 1 FROM import_jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchone():
                raise ValueError('Já existe uma importação para este dispositivo')
            if db.execute("SELECT count(*) FROM import_jobs WHERE state IN ('queued','running')").fetchone()[0]>=MAX_QUEUED:
                raise ValueError('Fila de importação cheia')
            now=int(time.time()); job=uuid.uuid4().hex
            if ':' in owner and not new_playlist and not db.execute('SELECT 1 FROM device_playlists WHERE id=?',(owner,)).fetchone():raise ValueError('Lista não encontrada')
            if new_playlist:
                device,name=new_playlist
                if detached:
                    if not db.execute("SELECT 1 FROM device_playlist_choice WHERE device=? AND playlist='!tv-detached'",(device,)).fetchone():
                        raise ValueError('A TV já selecionou outra lista')
                    if db.execute("SELECT 1 FROM import_jobs j JOIN device_playlists p ON j.owner=p.id WHERE p.device=? AND j.state IN ('queued','running')",(device,)).fetchone():
                        raise ValueError('Uma lista já está sendo conectada')
                if db.execute('SELECT count(*) FROM device_playlists WHERE device=?',(device,)).fetchone()[0]>=10:raise ValueError('Limite de 10 listas adicionais por dispositivo')
                db.execute('INSERT INTO device_playlists VALUES (?,?,?,?)',(owner,device,name,now))
            db.execute("INSERT INTO import_jobs(id,owner,source,state,created,updated) VALUES (?,?,?,'queued',?,?)",(job,owner,self.vault.seal(url,'job:'+owner+':'+job),now,now))
            if apply_device is not None:
                # The latest explicit push for this device has priority over
                # an older pending job (both can still publish their content).
                db.execute('DELETE FROM android_pending_playlist_apply WHERE device=?',(apply_device,))
                choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(apply_device,)).fetchone()
                db.execute('INSERT INTO android_pending_playlist_apply VALUES (?,?,?)',
                           (job,apply_device,choice[0] if choice else None))
        self.wake.set()
        return {'id':job,'state':'queued','playlist':owner}
    @staticmethod
    def _apply_published_playlist(db,job):
        row=db.execute('SELECT device,previous_choice FROM android_pending_playlist_apply WHERE job=?',
                       (job['id'],)).fetchone()
        if not row:return
        choice=db.execute('SELECT playlist FROM device_playlist_choice WHERE device=?',(row[0],)).fetchone()
        # A manual selection or logout after queueing wins over delayed publication.
        if (choice[0] if choice else None)==row[1]:
            db.execute("""INSERT INTO device_playlist_choice VALUES (?,?)
                ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist""",(row[0],job['owner']))
        db.execute('DELETE FROM android_pending_playlist_apply WHERE job=?',(job['id'],))
    @staticmethod
    def origin_key(url):
        u,port=validate_url(url)
        return (u.scheme,u.hostname.rstrip('.').lower(),port)
    def dns_usage(self,devices,servers):
        """Count sources without exposing URLs with credentials. Unverifiable sources block deletion."""
        keys={s['id']:self.origin_key(s['url']) for s in servers}
        counts={i:0 for i in keys}
        unknown=0;pending=0;seen=set()
        with self.store.connect() as db:
            db.execute('BEGIN')
            for r in db.execute("""SELECT owner,revision,source,'xtream' AS mode FROM direct_playlists
                UNION ALL SELECT owner,revision,source,'m3u' AS mode FROM m3u_refresh_sources"""):
                owner=r['owner']
                if owner.split(':',1)[0] not in devices:continue
                active=self._active(db,owner)
                if not active or active['id']!=r['revision']:continue
                seen.add(owner)
                try:
                    if r['mode']=='xtream':
                        conf=json.loads(self.vault.open(r['source'],'direct:'+owner+':'+r['revision']))
                        key=self.origin_key(conf['base'])
                    else:
                        key=self.origin_key(self.vault.open(r['source'],'m3u:'+owner+':'+r['revision']))
                    for ident,origin in keys.items():
                        if key==origin:counts[ident]+=1
                except Exception:unknown+=1
            for r in db.execute("SELECT owner FROM catalog_active UNION SELECT owner FROM direct_playlists"):
                if r['owner'].split(':',1)[0] in devices and r['owner'] not in seen:unknown+=1
            for r in db.execute("SELECT owner FROM import_jobs WHERE state IN ('queued','running')"):
                if r['owner'].split(':',1)[0] in devices:pending+=1
        return {"counts":counts,"unknown":unknown,"pending":pending}
    def migration_inventory(self,devices,old,new):
        """Read only saved sources, never return their credentials to the UI."""
        old_key=self.origin_key(old);destination=base_url(new)
        if old_key==self.origin_key(destination):raise ValueError('Escolha dois DNS diferentes')
        matches=[];unknown=0
        with self.store.connect() as db:
            db.execute('BEGIN')
            for r in db.execute("""SELECT owner,revision,source,'xtream' AS mode FROM direct_playlists
                UNION ALL SELECT owner,revision,source,'m3u' AS mode FROM m3u_refresh_sources"""):
                owner=r['owner'];device=owner.split(':',1)[0]
                if device not in devices:continue
                active=self._active(db,owner)
                if not active or active['id']!=r['revision']:continue
                try:
                    if r['mode']=='xtream':
                        conf=json.loads(self.vault.open(r['source'],'direct:'+owner+':'+r['revision']))
                        if self.origin_key(conf['base'])!=old_key:continue
                        source=destination+'/get.php?'+urlencode(dict(conf['auth'],type='m3u_plus',output=conf['output']))
                    else:
                        original=self.vault.open(r['source'],'m3u:'+owner+':'+r['revision'])
                        if self.origin_key(original)!=old_key:continue
                        u=urlsplit(original);v=urlsplit(destination)
                        source=urlunsplit((v.scheme,v.netloc,u.path,u.query,''))
                    validate_url(source)
                except Exception:
                    unknown+=1;continue
                pending=bool(db.execute("SELECT 1 FROM import_jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchone())
                name=db.execute('SELECT name FROM device_playlists WHERE id=?',(owner,)).fetchone()
                matches.append(dict(owner=owner,revision=r['revision'],device=device,mode=r['mode'],name=name[0] if name else 'Lista principal',pending=pending,source=source))
            # Legacy catalogs without a saved source must be reviewed manually.
            for r in db.execute("""SELECT a.owner FROM catalog_active a LEFT JOIN m3u_refresh_sources m ON m.owner=a.owner
                WHERE m.owner IS NULL"""):
                if r['owner'].split(':',1)[0] in devices:unknown+=1
        return matches,unknown
    def enqueue_migration_batch(self,rows):
        if not 1<=len(rows)<=MAX_QUEUED:raise ValueError('Selecione até 10 listas por lote')
        jobs=[]
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            pending=db.execute("SELECT count(*) FROM import_jobs WHERE state IN ('queued','running')").fetchone()[0]
            if pending+len(rows)>MAX_QUEUED:raise ValueError('Fila cheia; aguarde as importações atuais')
            for r in rows:
                owner=r['owner'];active=self._active(db,owner)
                if not active or active['id']!=r['revision']:raise ValueError('Lista alterada; consulte novamente')
                if db.execute("SELECT 1 FROM import_jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchone():raise ValueError('Lista com importação em andamento')
                request=json.dumps({'type':'migration','url':r['source'],'group':r['group'],'revision':r['revision'],'destination':r['destination']})
                now=int(time.time());job=uuid.uuid4().hex
                db.execute("INSERT INTO import_jobs(id,owner,source,state,created,updated) VALUES (?,?,?,'queued',?,?)",(job,owner,self.vault.seal(request,'job:'+owner+':'+job),now,now))
                jobs.append({'id':job,'owner':owner,'state':'queued'})
        self.wake.set()
        return jobs
    def verify_migration(self,owner,request):
        if not self.migration_allowed or not self.migration_allowed(owner.split(':',1)[0],request['group'],request['destination']):
            raise ValueError('Autorização de migração alterada')
        with self.store.connect() as db:
            active=self._active(db,owner)
            if not active or active['id']!=request['revision']:raise ValueError('Lista alterada')
    def refresh_selected(self,device,*,expected_owner=None,expected_revision=None):
        owner=self.selected_owner(device)
        if expected_owner is not None and expected_owner!=owner:
            raise ValueError('Lista alterada; tente novamente')
        direct=self.direct_source(owner)
        if direct:
            revision,config=direct
            if expected_revision is not None and expected_revision!=revision:
                raise ValueError('Lista alterada; tente novamente')
            self.direct.refresh(owner,revision,config)
            if self.selected_owner(device)!=owner or self.direct_source(owner)!=direct:raise ValueError('Lista alterada; tente novamente')
            return {'state':'ready','mode':'xtream','playlist':owner,'revision':revision}
        with self.store.connect() as db:
            active=self._active(db,owner)
            row=db.execute('SELECT revision,source FROM m3u_refresh_sources WHERE owner=?',(owner,)).fetchone()
        if not active or not row or row['revision']!=active['id']:
            raise ValueError('Lista antiga sem origem salva. Solicite ao administrador uma atualização da URL.')
        if expected_revision is not None and expected_revision!=row['revision']:
            raise ValueError('Lista alterada; tente novamente')
        source=self.vault.open(row['source'],'m3u:'+owner+':'+row['revision'])
        return dict(self._enqueue(owner,source,expected_revision=row['revision']),mode='m3u')
    def status(self,owner,job):
        with self.store.connect() as db:
            if job:
                r=db.execute('SELECT id,owner,state,count,message,created,updated FROM import_jobs WHERE id=? AND owner=?',(job,owner)).fetchone()
            else:
                r=db.execute('SELECT id,owner,state,count,message,created,updated FROM import_jobs WHERE owner=? ORDER BY created DESC,rowid DESC LIMIT 1',(owner,)).fetchone()
            return dict(r) if r else None
    def process_one(self):
        # One import at a time per service. Single-process worker is required.
        if not self.guard.acquire(blocking=False):return False
        try:
            with self.store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                job=db.execute("SELECT * FROM import_jobs WHERE state='queued' ORDER BY created,id LIMIT 1").fetchone()
                if not job:return False
                db.execute("UPDATE import_jobs SET state='running',updated=? WHERE id=?",(int(time.time()),job['id']))
            def progress(count):
                self.check_space()
                with self.store.connect() as db:
                    db.execute("UPDATE import_jobs SET count=?,updated=? WHERE id=?",(count,int(time.time()),job['id']))
            try:
                self.store.collect_inactive()
                source=self.vault.open(job['source'],'job:'+job['owner']+':'+job['id']); matched='';migration=None
                if source.startswith('{'):
                    request=json.loads(source)
                    if request.get('type')=='migration':
                        migration=request
                        self.verify_migration(job['owner'],migration)
                        source=migration['url']
                    elif request.get('type')!='provider':raise ValueError('Origem inválida')
                    elif 'group' in request:
                        if not self.scoped_provider_urls:raise ValueError('Provedor indisponível')
                        current=self.scoped_provider_urls(job['owner'].split(':',1)[0],request['group'])
                        enabled=set(request['urls'])
                        request['urls']=[u for u in current if u in enabled]
                    else:
                        enabled={s['url'] for s in self.provider.config()['servers'] if s['enabled']}
                        request['urls']=[u for u in request['urls'] if u in enabled]
                    if migration is None:source,matched=resolve(request,self.opener)
                origin,port=validate_url(source)
                direct=source_from_m3u(source)
                if direct is not None:
                    self.direct.probe(direct)
                    revision=uuid.uuid4().hex
                    for kind in ('live','movie','series'):self.direct.categories(job['owner'],revision,direct,kind)
                    if matched and 'group' in request and matched not in self.scoped_provider_urls(job['owner'].split(':',1)[0],request['group']):
                        raise ValueError('Autorização do provedor alterada')
                    if migration:self.verify_migration(job['owner'],migration)
                    with self.store.connect() as db:
                        db.execute('BEGIN IMMEDIATE')
                        db.execute("UPDATE catalog_versions SET state='retired' WHERE storage_id=(SELECT version FROM catalog_active WHERE owner=?)",(job['owner'],))
                        db.execute('DELETE FROM catalog_active WHERE owner=?',(job['owner'],))
                        db.execute('DELETE FROM m3u_refresh_sources WHERE owner=?',(job['owner'],))
                        db.execute('DELETE FROM direct_views WHERE owner=?',(job['owner'],))
                        db.execute('INSERT INTO direct_playlists VALUES (?,?,?) ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,source=excluded.source',(job['owner'],revision,self.vault.seal(json.dumps(direct),'direct:'+job['owner']+':'+revision)))
                        self._apply_published_playlist(db,job)
                        db.execute("UPDATE import_jobs SET state='ready',source='',count=0,message='Xtream conectado; catálogo sob demanda',updated=? WHERE id=?",(int(time.time()),job['id']))
                    self.direct.invalidate(job['owner'])
                    try:self.store.collect_inactive()
                    except Exception:pass  # Published revision is already committed; maintenance cannot mark it failed.
                    return True
                self.check_space()
                # Scope is derived only from the actual validated import origin, never a client-supplied ID.
                scope=origin.scheme+'://'+origin.hostname.lower()+':'+str(port)
                def publish_local(db):
                    owner=job['owner'];revision=self.store._active(db,owner)['id']
                    db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
                    db.execute('DELETE FROM direct_views WHERE owner=?',(owner,))
                    db.execute('INSERT INTO m3u_refresh_sources VALUES (?,?,?) ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,source=excluded.source',(owner,revision,self.vault.seal(source,'m3u:'+owner+':'+revision)))
                    self._apply_published_playlist(db,job)
                if migration:self.verify_migration(job['owner'],migration)
                with self.opener(source) as stream:
                    result=self.store.import_stream(job['owner'],stream,progress,scope=scope,publish_hook=publish_local)
                self.direct.invalidate(job['owner'])
                with self.store.connect() as db:
                    db.execute("UPDATE import_jobs SET state='ready',source='',count=?,message=?,updated=? WHERE id=?",(result['count'],('DNS selecionado: '+matched) if matched else '',int(time.time()),job['id']))
            except Exception as error:
                # Never persist raw exceptions, source URLs or credentials in public status.
                message='Limite de armazenamento atingido; catálogo anterior preservado.' if isinstance(error,ValueError) and str(error)=='Espaço de armazenamento insuficiente para importar' else 'Falha na importação. Confira catálogo, limites, conexão e espaço.'
                if isinstance(error,CatalogIntegrityError):message=str(error)
                elif isinstance(error,ValueError) and str(error)=='Transferência HTTP incompleta':message='Transferência HTTP incompleta; catálogo anterior preservado.'
                with self.store.connect() as db:
                    db.execute("UPDATE import_jobs SET state='failed',source='',message=?,updated=? WHERE id=? AND state='running'",(message,int(time.time()),job['id']))
                    db.execute('DELETE FROM android_pending_playlist_apply WHERE job=?',(job['id'],))
            try:self.store.collect_inactive()
            except Exception:pass  # Retry maintenance on the next import/startup.
            return True
        finally:
            self.guard.release()
    def start(self):
        if self.worker:return
        self.recover()
        self.worker=threading.Thread(target=self._loop,daemon=True,name='catalog-import')
        self.worker.start()
    def _loop(self):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                if self.process_one():continue
                # Process explicit removals even when there is no import queued.
                if self.guard.acquire(blocking=False):
                    try:self.store.collect_inactive()
                    finally:self.guard.release()
            except Exception:
                # Avoid printing origin information.
                pass
            self.wake.wait(5)
    def close(self):
        self.stop.set();self.wake.set()
        if self.worker:self.worker.join(timeout=2)

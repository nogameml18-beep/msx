"""Experimental persistent import queue for authorized M3U catalogs."""
import contextlib
import json
from provider_registry import ProviderRegistry, resolve
import http.client
import ipaddress
import shutil
import socket
import ssl
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from catalog_store import CatalogStore

ALLOWED_PORTS = (80,443,8080,8443,8000,25461)
MAX_QUEUED = 10
MIN_FREE_BYTES = 128 * 1024 * 1024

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

class TimedReader:
    def __init__(self,response,seconds=600):
        self.response=response
        self.deadline=time.monotonic()+seconds
    def readline(self,limit):
        if time.monotonic()>self.deadline:
            raise ValueError('Tempo limite de importação atingido')
        return self.response.readline(limit)

@contextlib.contextmanager
def open_catalog(url):
    u,port=validate_url(url)
    conn=None
    try:
        addresses=socket.getaddrinfo(u.hostname,port,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('Endereço de origem não público')
        ip=addresses[0][4][0]
        conn=(http.client.HTTPSConnection(u.hostname,port,timeout=15,context=ssl.create_default_context()) if u.scheme=='https' else http.client.HTTPConnection(u.hostname,port,timeout=15))
        conn._create_connection=lambda address,timeout=None,source_address=None: socket.create_connection((ip,port),timeout,source_address)
        conn.request('GET',(u.path or '/')+('?' + u.query if u.query else ''),headers={'Accept':'*/*','User-Agent':'WhoVision-Catalog/3.0','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status!=200:
            raise ValueError('Origem não retornou catálogo HTTP 200; redirecionamentos não aceitos')
        if response.getheader('Content-Encoding','identity').lower() not in ('','identity'):
            raise ValueError('Codificação de catálogo não suportada')
        yield TimedReader(response)
    except (OSError,http.client.HTTPException):
        raise ValueError('Falha de conexão com a origem do catálogo') from None
    finally:
        if conn:conn.close()

class CatalogJobs:
    def __init__(self,path,opener=open_catalog):
        self.store=CatalogStore(path)
        self.provider=ProviderRegistry(self.store)
        self.opener=opener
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
            """)
    def recover(self):
        # Do not retry interrupted imports silently. Preserve the previous active catalog.
        with self.store.connect() as db:
            db.execute("UPDATE import_jobs SET state='failed',source='',message='Importação interrompida; envie novamente',updated=? WHERE state='running'",(int(time.time()),))
            db.execute("UPDATE catalog_versions SET state='failed' WHERE state='loading'")
        self.store.collect_inactive()
    def check_space(self):
        if shutil.disk_usage(Path(self.store.path).parent).free<MIN_FREE_BYTES:
            raise ValueError('Espaço de armazenamento insuficiente para importar')
    def enqueue(self,owner,url):
        validate_url(url)
        return self._enqueue(owner,url)
    def enqueue_provider(self,owner,code,user,password,output):
        request=self.provider.request(code,user,password,output)
        return self._enqueue(owner,json.dumps(request,ensure_ascii=False))
    def _enqueue(self,owner,url):
        self.check_space()
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM import_jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchone():
                raise ValueError('Já existe uma importação para este dispositivo')
            if db.execute("SELECT count(*) FROM import_jobs WHERE state IN ('queued','running')").fetchone()[0]>=MAX_QUEUED:
                raise ValueError('Fila de importação cheia')
            now=int(time.time()); job=uuid.uuid4().hex
            db.execute("INSERT INTO import_jobs(id,owner,source,state,created,updated) VALUES (?,?,?,'queued',?,?)",(job,owner,url,now,now))
        self.wake.set()
        return {'id':job,'state':'queued'}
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
                self.check_space()
                source=job['source']; matched=''
                if source.startswith('{'):
                    request=json.loads(source)
                    if request.get('type')!='provider':raise ValueError('Origem inválida')
                    enabled={s['url'] for s in self.provider.config()['servers'] if s['enabled']}
                    request['urls']=[u for u in request['urls'] if u in enabled]
                    source,matched=resolve(request,self.opener)
                with self.opener(source) as stream:
                    result=self.store.import_stream(job['owner'],stream,progress)
                with self.store.connect() as db:
                    db.execute("UPDATE import_jobs SET state='ready',source='',count=?,message=?,updated=? WHERE id=?",(result['count'],('DNS selecionado: '+matched) if matched else '',int(time.time()),job['id']))
            except Exception:
                # Never persist raw exceptions, source URLs or credentials in public status.
                with self.store.connect() as db:
                    db.execute("UPDATE import_jobs SET state='failed',source='',message='Falha na importação. Confira catálogo, limites, conexão e espaço.',updated=? WHERE id=?",(int(time.time()),job['id']))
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
            except Exception:
                # Avoid printing origin information.
                pass
            self.wake.wait(5)
    def close(self):
        self.stop.set();self.wake.set()
        if self.worker:self.worker.join(timeout=2)

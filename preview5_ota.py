"""Private preview5 OTA. Opt-in and disabled by default; no upstream fetch."""
import hashlib
import hmac
import json
import os
import re
import stat
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

import credits
import sub_devices
from android_ota import MAX_CODE, clean_notes

PACKAGE='online.whovision.tv.nativepreview5'
CHANNEL='native-preview5'
VERSION_PATH='/api/device/android/native-preview5/version'
DOWNLOAD_PATH='/api/device/android/native-preview5/download'
DOWNLOAD_URL='https://tv.whovision.online'+DOWNLOAD_PATH
MAX_SIZE=256*1024*1024
BLOCK=128*1024
VERIFY_SECONDS=12
DOWNLOAD_SECONDS=600
_HASH=re.compile(r'[a-fA-F0-9]{64}')
_TOKEN=re.compile(r'[A-Za-z0-9_-]{32,128}')
_NAME=re.compile(r'[A-Za-z0-9._-]{1,80}')
_DEV=re.compile(r'[0-9A-F]{10}')
_SUB=re.compile(r'sub:[a-f0-9]{16}')
_DOWNLOAD_SLOTS=threading.BoundedSemaphore(2)
_VERIFY_LOCK=threading.Lock()
_verified=None

class Problem(Exception):
    def __init__(self,status,message,retry=None):
        super().__init__(message);self.status=status;self.retry=retry

@dataclass(frozen=True)
class Release:
    code:int
    name:str
    sha:str
    signer:str
    size:int
    root:str
    changelog:str
    @property
    def filename(self):
        # Only pins from configuration determine the basename, never a
        # caller's path, external URL, package string or HTTP header.
        return f'preview5-{self.code}-{self.sha}.apk'

def enabled():
    return os.getenv('WV_PREVIEW5_OTA_ENABLED','').strip().lower() in ('1','true','yes','on')

def allowed_subjects():
    raw=os.getenv('WV_PREVIEW5_OTA_DEVICE_CODES','').strip()
    if not raw or len(raw)>32768:return frozenset()
    keys=raw.split(',')
    if any(not (_DEV.fullmatch(key.strip()) or _SUB.fullmatch(key.strip())) for key in keys):return frozenset()
    return frozenset(k.strip() for k in keys)

def configured():
    if not enabled():return None
    code=os.getenv('WV_PREVIEW5_OTA_VERSION_CODE','').strip()
    version=os.getenv('WV_PREVIEW5_OTA_VERSION_NAME','').strip()
    sha=os.getenv('WV_PREVIEW5_OTA_SHA256','').strip()
    signer=os.getenv('WV_PREVIEW5_OTA_SIGNER_SHA256','').strip()
    size=os.getenv('WV_PREVIEW5_OTA_SIZE_BYTES','').strip()
    root=os.getenv('WV_PREVIEW5_OTA_ROOT','/data/private-preview5')
    if (not re.fullmatch(r'[0-9]{1,10}',code) or not 0<int(code)<=MAX_CODE or not _NAME.fullmatch(version)
        or not _HASH.fullmatch(sha) or not _HASH.fullmatch(signer) or not re.fullmatch(r'[0-9]{1,10}',size)
        or not 0<int(size)<=MAX_SIZE or not os.path.isabs(root) or os.path.normpath(root)!=root or not 1<len(root)<=512):
        return None
    return Release(int(code),version,sha.lower(),signer.lower(),int(size),root,
                   clean_notes(os.getenv('WV_PREVIEW5_OTA_CHANGELOG','')))

def authorize(connect,digest,token,now=None):
    if not isinstance(token,str) or not _TOKEN.fullmatch(token):raise Problem(401,'Dispositivo não autenticado')
    now=int(time.time()) if now is None else now
    hashed=digest(token)
    with connect() as db:
        row=db.execute("""SELECT d.code,d.platform,d.expires,d.blocked,
            COALESCE(m.archived,0) AS archived FROM devices d LEFT JOIN client_meta m ON d.code=m.code WHERE """+
            sub_devices.TOKEN_MATCH_D,(hashed,hashed)).fetchone()
        if not row:raise Problem(401,'Dispositivo não autenticado')
        sub=sub_devices.by_tokenhash(db,hashed)
        subject='sub:'+sub['id'] if sub and sub['parent_code']==row['code'] else row['code']
        platform=sub['platform'] if sub and sub['parent_code']==row['code'] else row['platform']
        if (row['archived'] or row['blocked'] or not row['expires'] or row['expires']<=now
                or credits.device_financial_blocked(db,row['code'],now)
                or platform not in ('android_mobile','android_tv')
                or subject not in allowed_subjects()):
            raise Problem(403,'Aplicativo não autorizado para esta atualização')
        return row['code'],subject

def client(package,installed,signer):
    if (package!=PACKAGE or type(installed) is not int or not 1<=installed<=MAX_CODE
            or not isinstance(signer,str) or not _HASH.fullmatch(signer)):
        raise Problem(400,'Aplicativo ou versão inválida')
    return installed,signer.lower()

def disabled():
    return dict(channel=CHANNEL,packageName=PACKAGE,versionCode=0,versionName='',apkUrl='',sha256='',
                signerSha256='',sizeBytes=0,changelog='',available=False,updateAvailable=False,mandatory=False)

def _identity(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns

def _directory(root):
    # Walk absolute components with openat/O_NOFOLLOW; even a symlink in an
    # ancestor or a replaced directory cannot redirect us into other files.
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC
    fd=os.open('/',flags)
    try:
        for component in root.split('/'):
            if not component:continue
            next_fd=os.open(component,flags,dir_fd=fd)
            os.close(fd);fd=next_fd
        return fd
    except BaseException:
        os.close(fd);raise

@contextmanager
def verified_file(release):
    """Open immutable pinned artifact only. Hash and size verified before HTTP200.
    Cache at most one verified inode identity; no unbounded file/RAM cache."""
    global _verified
    fd=None;directory=None
    try:
        directory=_directory(release.root)
        fd=os.open(release.filename,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK,dir_fd=directory)
        st=os.fstat(fd);identity=_identity(st)
        if not stat.S_ISREG(st.st_mode) or st.st_size!=release.size:
            raise Problem(503,'Atualização temporariamente indisponível')
        pin=(identity,release.sha)
        if _verified!=pin:
            if not _VERIFY_LOCK.acquire(blocking=False):raise Problem(503,'Atualização em verificação',2)
            try:
                if _verified!=pin:
                    deadline=time.monotonic()+VERIFY_SECONDS
                    total=0;hasher=hashlib.sha256()
                    while total<release.size:
                        if time.monotonic()>=deadline:raise Problem(503,'Atualização em verificação',2)
                        block=os.read(fd,min(BLOCK,release.size-total))
                        if not block:raise Problem(503,'Atualização temporariamente indisponível')
                        hasher.update(block);total+=len(block)
                    if (os.read(fd,1) or _identity(os.fstat(fd))!=identity
                        or not hmac.compare_digest(hasher.hexdigest(),release.sha)):
                        raise Problem(503,'Atualização temporariamente indisponível')
                    _verified=pin
            finally:_VERIFY_LOCK.release()
        if _identity(os.fstat(fd))!=identity:raise Problem(503,'Atualização temporariamente indisponível')
        os.lseek(fd,0,os.SEEK_SET)
        yield fd,identity
    except OSError:
        raise Problem(503,'Atualização temporariamente indisponível') from None
    finally:
        if fd is not None:os.close(fd)
        if directory is not None:os.close(directory)

def metadata(release,installed,signer):
    if release is None:return disabled()
    if not hmac.compare_digest(release.signer,signer):raise Problem(403,'Assinatura incompatível')
    if release.code<=installed:return disabled()
    with verified_file(release):pass
    return dict(channel=CHANNEL,packageName=PACKAGE,versionCode=release.code,versionName=release.name,
                apkUrl=DOWNLOAD_URL,sha256=release.sha,signerSha256=release.signer,sizeBytes=release.size,
                changelog=release.changelog,available=True,updateAvailable=True,mandatory=False)

def exact_download(release,installed,signer,sha):
    if (release is None or release.code<=installed or not isinstance(sha,str) or not _HASH.fullmatch(sha)
        or not hmac.compare_digest(release.signer,signer) or not hmac.compare_digest(release.sha,sha.lower())):
        raise Problem(409,'Atualização alterada ou indisponível')
    return release

@contextmanager
def download_slot():
    if not _DOWNLOAD_SLOTS.acquire(blocking=False):raise Problem(429,'Atualização ocupada; tente novamente',10)
    try:yield
    finally:_DOWNLOAD_SLOTS.release()

def blocks(release,fd,identity,recheck):
    """Read only pinned byte count, periodically revalidate entitlement/config.
    If file/release/session changes, abort before sending further content."""
    deadline=time.monotonic()+DOWNLOAD_SECONDS;checked=time.monotonic();total=0
    while total<release.size:
        now=time.monotonic()
        if now>=deadline or _identity(os.fstat(fd))!=identity:raise Problem(503,'Atualização interrompida')
        if now-checked>=1 or total%(4*1024*1024)==0:
            recheck()
            if configured()!=release:raise Problem(409,'Atualização alterada')
            checked=now
        chunk=os.read(fd,min(BLOCK,release.size-total))
        if not chunk:raise Problem(503,'Atualização interrompida')
        total+=len(chunk);yield chunk
    if _identity(os.fstat(fd))!=identity:raise Problem(503,'Atualização interrompida')

PRIVATE_HEADERS={'Cache-Control':'private, no-store, no-cache, must-revalidate, max-age=0, no-transform',
    'Vary':'Authorization','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Connection':'close'}

def routes(handler,path,connect,digest,*,local=False):
    """No redirects, no token URL, no public or resumable APK endpoint."""
    from urllib.parse import urlsplit
    sent=False
    handler.close_connection=True
    def reject_duplicates(pairs):
        out={}
        for key,value in pairs:
            if key in out:raise ValueError('Consulta inválida')
            out[key]=value
        return out
    def error(problem):
        headers=dict(PRIVATE_HEADERS)
        if problem.retry:headers['Retry-After']=str(problem.retry)
        return handler.send(problem.status,{'error':str(problem)},headers=headers)
    def only_header(name):
        values=handler.headers.get_all(name,[])
        if len(values)!=1:raise Problem(400,'Consulta inválida')
        return values[0]
    try:
        try:origin=handler.origin()
        except (PermissionError,ValueError):raise Problem(404,'Não encontrado') from None
        # Production may not redirect a credentialed request to another
        # domain (including the dashboard, a CDN or Railway public host).
        if origin!='https://tv.whovision.online' and not (local and re.fullmatch(r'http://(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?',origin)):
            raise Problem(404,'Não encontrado')
        origins=handler.headers.get_all('Origin',[]);sites=handler.headers.get_all('Sec-Fetch-Site',[])
        if origins and origins!=[origin] or len(sites)>1 or any(value.lower()=='cross-site' for value in sites):
            raise Problem(403,'Origem não autorizada')
        if urlsplit(handler.path).query:raise Problem(400,'Consulta inválida')
        if path==VERSION_PATH and handler.command!='POST' or path==DOWNLOAD_PATH and handler.command!='GET':
            return handler.send(405,{'error':'Método não autorizado'},headers=dict(PRIVATE_HEADERS,Allow='POST' if path==VERSION_PATH else 'GET'))
        if not handler.rate(('preview5-ota-ip',handler.client_address[0]),40,60):
            raise Problem(429,'Tente novamente em instantes',60)
        if path==VERSION_PATH:
            if not handler.headers.get('Content-Type','').startswith('application/json'):
                raise Problem(415,'Use JSON')
            body=json.loads(handler.read_body(2048),object_pairs_hook=reject_duplicates)
            if not isinstance(body,dict):raise ValueError('Consulta inválida')
            if set(body)!={'token','packageName','installedVersionCode','signerSha256'}:
                raise Problem(400,'Consulta inválida')
            installed,signer=client(body['packageName'],body['installedVersionCode'],body['signerSha256'])
            code,subject=authorize(connect,digest,body['token'])
            if not handler.rate(('preview5-ota-check',subject),10,60):
                raise Problem(429,'Tente novamente em instantes',60)
            release=configured()
            handler._arm_deadline(VERIFY_SECONDS+4)
            try:result=metadata(release,installed,signer)
            finally:handler._disarm_deadline()
            if authorize(connect,digest,body['token'])!=(code,subject):raise Problem(403,'Aplicativo não autorizado para esta atualização')
            if configured()!=release:raise Problem(409,'Atualização alterada')
            return handler.send(200,result,headers=PRIVATE_HEADERS)
        lengths=handler.headers.get_all('Content-Length',[])
        if handler.headers.get_all('Transfer-Encoding',[]) or lengths and lengths!=['0']:raise Problem(400,'Consulta inválida')
        if handler.headers.get_all('Range',[]):raise Problem(416,'Download parcial não disponível')
        auth=handler.headers.get_all('Authorization',[])
        match=re.fullmatch(r'Bearer ([A-Za-z0-9_-]{32,128})',auth[0]) if len(auth)==1 else None
        if not match:raise Problem(401,'Dispositivo não autenticado')
        token=match[1]
        raw=only_header('X-WV-Installed-Version-Code')
        if not re.fullmatch(r'[0-9]{1,10}',raw):raise Problem(400,'Consulta inválida')
        installed,signer=client(only_header('X-WV-Package'),int(raw),only_header('X-WV-Signer-SHA256'))
        release_sha=only_header('X-WV-Release-SHA256')
        code,subject=authorize(connect,digest,token)
        def recheck():
            if authorize(connect,digest,token)!=(code,subject):raise Problem(403,'Aplicativo não autorizado para esta atualização')
        release=exact_download(configured(),installed,signer,release_sha)
        with download_slot():
            if not handler.rate(('preview5-ota-download',subject),3,600):
                raise Problem(429,'Aguarde antes de baixar novamente',600)
            if not handler.rate('preview5-ota-download-global',20,60):
                raise Problem(429,'Aguarde antes de baixar novamente',60)
            with verified_file(release) as (fd,identity):
                recheck()
                if configured()!=release:raise Problem(409,'Atualização alterada')
                handler._arm_deadline(DOWNLOAD_SECONDS)
                try:
                    handler.send_response(200)
                    headers=dict(PRIVATE_HEADERS,**{
                        'Content-Type':'application/vnd.android.package-archive',
                        'Content-Length':str(release.size),
                        'Content-Disposition':'attachment; filename="WhoVision-Native-preview5.apk"',
                        'Accept-Ranges':'none','X-Accel-Buffering':'no','Cross-Origin-Resource-Policy':'same-origin'})
                    for key,value in headers.items():handler.send_header(key,value)
                    sent=True;handler.end_headers()
                    for chunk in blocks(release,fd,identity,recheck):handler.wfile.write(chunk)
                finally:handler._disarm_deadline()
    except Problem as exc:
        if sent:
            # Headers are already sent; never append JSON to the APK. An
            # incomplete response must fail client's exact-size/SHA check.
            handler.close_connection=True
        else:return error(exc)
    except (ValueError,TypeError):
        if sent:handler.close_connection=True
        else:return error(Problem(400,'Consulta inválida'))
    except sqlite3.Error:
        if sent:handler.close_connection=True
        else:return error(Problem(503,'Atualização temporariamente indisponível'))
    except (BrokenPipeError,ConnectionResetError,TimeoutError,OSError):
        handler.close_connection=True

# Operator staging is separate from the currently advertised release. No
# configuration, activation, entitlement or signing keys can be written here.
STAGE_CHUNK=16*1024*1024
STAGE_SIGNER_SHA256="04f1566246490a8a5146c606679f1cb8ea7c688473f1ccab814641ec66d923f0"
STAGE_PATH='/api/operator/android/native-preview5/stage'
_STAGE_SLOT=threading.Lock()

def staging_config():
    if os.getenv('WV_PREVIEW5_STAGE_ENABLED','')!='1':return None
    code=os.getenv('WV_PREVIEW5_STAGE_VERSION_CODE','')
    name=os.getenv('WV_PREVIEW5_STAGE_VERSION_NAME','')
    sha=os.getenv('WV_PREVIEW5_STAGE_SHA256','')
    size=os.getenv('WV_PREVIEW5_STAGE_SIZE_BYTES','')
    signer=os.getenv('WV_PREVIEW5_OTA_SIGNER_SHA256','')
    secret_hash=os.getenv('WV_PREVIEW5_STAGE_TOKEN_SHA256','')
    expires=os.getenv('WV_PREVIEW5_STAGE_EXPIRES_UNIX','')
    now=int(time.time())
    if (not re.fullmatch(r'[0-9]{1,12}',expires) or not now<int(expires)<=now+3600
            or not hmac.compare_digest(signer.lower(),STAGE_SIGNER_SHA256)):
        return None
    root=os.getenv('WV_PREVIEW5_OTA_ROOT','/data/private-preview5')
    if (not re.fullmatch(r'[0-9]{1,10}',code) or not 0<int(code)<=MAX_CODE or not _NAME.fullmatch(name)
            or not all(_HASH.fullmatch(x) for x in (sha,signer,secret_hash))
            or not re.fullmatch(r'[0-9]{1,10}',size) or not 0<int(size)<=MAX_SIZE
            or not os.path.isabs(root) or os.path.normpath(root)!=root or not 1<len(root)<=512
            or root=='/app' or root.startswith('/app/')):
        return None
    return Release(int(code),name,sha.lower(),signer.lower(),int(size),root,''),secret_hash.lower(),int(expires)

def stage_file(stream,release,recheck,offset,length,secret_hash):
    # Only the pinned release may use this private staging name. The prefix
    # binds partial bytes to the operator secret; offset is never a filename.
    parent,leaf=os.path.split(release.root)
    pfd=_directory(parent)
    try:
        try:os.mkdir(leaf,0o700,dir_fd=pfd)
        except FileExistsError:pass
    finally:os.close(pfd)
    directory=_directory(release.root)
    partial='.incoming-'+release.sha+'-'+secret_hash
    try:
        if os.fstat(directory).st_mode & 0o077:raise Problem(503,'Armazenamento privado indisponível')
        try:os.stat(release.filename,dir_fd=directory,follow_symlinks=False)
        except FileNotFoundError:pass
        else:
            with verified_file(release):pass
            recheck()
            return False,release.size
        if offset==0:
            flags=os.O_CREAT|os.O_EXCL|os.O_RDWR
            fs=os.fstatvfs(directory)
            if fs.f_bavail*fs.f_frsize < release.size+64*1024*1024:
                raise Problem(507,'Espaço insuficiente para atualização')
            try:fd=os.open(partial,flags|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=directory)
            except FileExistsError:fd=os.open(partial,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK,dir_fd=directory)
        else:
            try:fd=os.open(partial,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK,dir_fd=directory)
            except FileNotFoundError:raise Problem(409,'Reinicie o recebimento') from None
        with os.fdopen(fd,'r+b') as output:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_mode & 0o077 or st.st_size>release.size:
                raise Problem(503,'Armazenamento privado indisponível')
            # A crash can leave a partial chunk; roll it back deterministically.
            if st.st_size<release.size and st.st_size%STAGE_CHUNK:
                output.truncate(st.st_size-st.st_size%STAGE_CHUNK)
                output.flush();os.fsync(fd);st=os.fstat(fd)
            existing_final=False
            if offset<st.st_size and offset+length<=st.st_size:
                output.seek(offset);remaining=length
                while remaining:
                    chunk=stream.read(min(remaining,BLOCK))
                    if not chunk or not hmac.compare_digest(chunk,output.read(len(chunk))):
                        raise Problem(409,'Recebimento anterior diferente')
                    remaining-=len(chunk)
                recheck()
                if st.st_size<release.size:return False,st.st_size
                existing_final=True
            if not existing_final and offset!=st.st_size:
                raise Problem(409,'Recebimento fora de ordem')
            output.seek(offset);remaining=0 if existing_final else length
            try:
                while remaining:
                    chunk=stream.read(min(remaining,BLOCK))
                    if not chunk:raise Problem(400,'Recebimento interrompido')
                    output.write(chunk);remaining-=len(chunk)
                output.flush();os.fsync(fd)
                recheck()
            except BaseException:
                output.truncate(offset);output.flush();os.fsync(fd)
                raise
            total=release.size if existing_final else offset+length
            if total<release.size:return False,total
            output.seek(0);hasher=hashlib.sha256()
            while True:
                block=output.read(BLOCK)
                if not block:break
                hasher.update(block)
            if not hmac.compare_digest(hasher.hexdigest(),release.sha):
                os.unlink(partial,dir_fd=directory)
                raise Problem(422,'Integridade do arquivo inválida')
            recheck()
            os.link(partial,release.filename,src_dir_fd=directory,dst_dir_fd=directory,follow_symlinks=False)
            os.unlink(partial,dir_fd=directory)
            os.fsync(directory)
            return True,total
    finally:os.close(directory)

def staging_route(handler,*,local=False):
    from urllib.parse import urlsplit
    handler.close_connection=True
    def respond(code,body):return handler.send(code,body,headers=PRIVATE_HEADERS)
    try:
        try:origin=handler.origin()
        except (PermissionError,ValueError):raise Problem(404,'Não encontrado') from None
        if origin!='https://tv.whovision.online' and not (local and re.fullmatch(r'http://(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?',origin)):
            raise Problem(404,'Não encontrado')
        if handler.command!='POST' or urlsplit(handler.path).query:
            raise Problem(404,'Não encontrado')
        origins=handler.headers.get_all('Origin',[])
        sites=handler.headers.get_all('Sec-Fetch-Site',[])
        if origins and origins!=[origin] or len(sites)>1 or any(x.lower()=='cross-site' for x in sites):
            raise Problem(403,'Origem não autorizada')
        if not handler.rate(('preview5-stage-ip',handler.client_address[0]),20,60):
            raise Problem(429,'Tente novamente em instantes')
        config=staging_config()
        if config is None:raise Problem(404,'Não encontrado')
        release,hashed,_expires=config
        auth=handler.headers.get_all('Authorization',[])
        match=re.fullmatch(r'Bearer ([A-Za-z0-9_-]{43,128})',auth[0]) if len(auth)==1 else None
        if not match or not hmac.compare_digest(hashlib.sha256(match[1].encode()).hexdigest(),hashed):
            raise Problem(401,'Operador não autenticado')
        lengths=handler.headers.get_all('Content-Length',[])
        if (handler.headers.get_all('Transfer-Encoding',[]) or handler.headers.get_all('Expect',[])
                or handler.headers.get_all('Content-Encoding',[]) or handler.headers.get_all('Range',[])
                or len(lengths)!=1 or not re.fullmatch(r'[0-9]{1,10}',lengths[0]) ):
            raise Problem(400,'Enquadramento inválido')
        offset_headers=handler.headers.get_all('X-WV-Stage-Offset',[])
        raw=offset_headers[0] if len(offset_headers)==1 else '0' if not offset_headers else ''
        if not re.fullmatch(r'[0-9]{1,10}',raw):raise Problem(400,'Offset inválido')
        offset,length=int(raw),int(lengths[0])
        if offset%STAGE_CHUNK or offset>=release.size or length!=min(STAGE_CHUNK,release.size-offset):
            raise Problem(400,'Tamanho ou offset inválido')
        if handler.headers.get_all('Content-Type',[])!=['application/octet-stream']:
            raise Problem(415,'Formato inválido')
        if not _STAGE_SLOT.acquire(blocking=False):raise Problem(429,'Recebimento ocupado')
        try:
            def recheck():
                if staging_config()!=config:raise Problem(409,'Configuração alterada')
            handler._arm_deadline(min(900,30+length/32768))
            try:created,total=stage_file(handler.rfile,release,recheck,offset,length,hashed)
            finally:handler._disarm_deadline()
            return respond(201 if created else 200,{'staged':total==release.size,'created':created,'received':total})
        finally:_STAGE_SLOT.release()
    except Problem as exc:return respond(exc.status,{'error':str(exc)})
    except (OSError,ValueError):return respond(503,{'error':'Recebimento privado indisponível'})

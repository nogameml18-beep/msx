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

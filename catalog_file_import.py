"""Authenticated, bounded upload or streaming import of an authorized M3U.

No HTTP call to the provider is made here. Chunks are encrypted on the
catalog volume with an ephemeral per-upload key; the ordinary catalog
parser consumes them incrementally. A restart intentionally discards
incomplete transfers, rather than publishing partial catalogs. Native URL
imports use a bounded in-memory queue and incremental staging instead.
"""
import hashlib
import io
import os
import re
import secrets
import shutil
import struct
import tempfile
import threading
import time
from contextlib import suppress
from collections import deque
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from catalog_limits import budget, MiB, log_limit

CHUNK_BYTES = 4 * MiB
IDLE_TTL = 20 * 60
MAX_ACTIVE = 2
MAX_RECORDS = 32
STREAM_QUEUE_BLOCKS = 4
STREAM_IDLE_SECONDS = 300


def maximum_size(streaming=False):
    default = 2048 if streaming else 512
    raw = os.getenv('WV_M3U_NATIVE_UPLOAD_MB' if streaming else 'WV_M3U_FILE_UPLOAD_MB', str(default))
    try:
        mb = int(raw)
    except ValueError:
        mb = default
    return min(budget('M3U_MAX_BYTES'), max(1, min(65536 if streaming else 2048, mb)) * MiB)


class UploadError(ValueError):
    """Only constant user-safe messages may be carried here."""


class UploadBusy(UploadError):
    """The consumer is behind; retry the identical block."""


class StreamingReader(io.RawIOBase):
    def __init__(self, row):
        self.row = row
        self.pending = memoryview(b'')

    def readable(self):
        return True

    def readinto(self, target):
        if not target:
            return 0
        row = self.row
        with row['condition']:
            while not self.pending:
                if row['cancelled']:
                    raise UploadError('Transferência cancelada.')
                if row['queue']:
                    self.pending = memoryview(row['queue'].popleft())
                    break
                if row['eof']:
                    return 0
                remaining = STREAM_IDLE_SECONDS - (time.monotonic() - row['updated'])
                if remaining <= 0:
                    raise UploadError('A transferência parou antes de terminar.')
                row['condition'].wait(remaining)
            if row['cancelled']:
                raise UploadError('Transferência cancelada.')
        n = min(len(target), len(self.pending))
        target[:n] = self.pending[:n]
        self.pending = self.pending[n:]
        return n


class EncryptedReader(io.RawIOBase):
    def __init__(self, spool, cipher, total):
        self.spool, self.cipher, self.total = spool, cipher, total
        self.offset = 0
        self.pending = memoryview(b'')

    def readable(self):
        return True

    def readinto(self, target):
        if not target:
            return 0
        if not self.pending:
            if self.offset == self.total:
                if self.spool.read(1):
                    raise UploadError('Arquivo temporário inválido.')
                return 0
            header = self.spool.read(4)
            if len(header) != 4:
                raise UploadError('Arquivo recebido incompleto.')
            n = struct.unpack('!I', header)[0]
            if not 0 < n <= CHUNK_BYTES or self.offset + n > self.total:
                raise UploadError('Arquivo temporário inválido.')
            encrypted = self.spool.read(n + 16)
            if len(encrypted) != n + 16:
                raise UploadError('Arquivo recebido incompleto.')
            nonce = self.offset.to_bytes(12, 'big')
            try:
                data = self.cipher.decrypt(nonce, encrypted, header)
            except Exception:
                raise UploadError('Arquivo temporário inválido.') from None
            self.offset += n
            self.pending = memoryview(data)
        n = min(len(target), len(self.pending))
        target[:n] = self.pending[:n]
        self.pending = self.pending[n:]
        return n


class Uploads:
    def __init__(self):
        self.lock = threading.RLock()
        self.sessions = {}

    def _cleanup(self, key):
        row = self.sessions.pop(key, None)
        if row:
            if row.get('streaming'):
                row['cancelled'] = True
                row['queue'].clear()
                row['condition'].notify_all()
            with suppress(Exception):
                row['file'].close()

    def _expire(self, key):
        with self.lock:
            row = self.sessions.get(key)
            if not row:
                return
            delay = IDLE_TTL - (time.monotonic() - row['updated'])
            if row['state'] == 'importing':
                delay = IDLE_TTL
            if delay <= 0:
                self._cleanup(key)
                return
        self._timer(key, delay)

    def _timer(self, key, delay=IDLE_TTL):
        timer = threading.Timer(max(1, delay), self._expire, args=(key,))
        timer.daemon = True
        timer.start()

    def create(self, sid, size, directory, import_file, check_space, *, unknown=False, streaming=False):
        maximum = maximum_size(streaming)
        if not (unknown and size is None) and (type(size) is not int or not 0 < size <= maximum):
            if type(size) is int and size > maximum:
                log_limit('m3u_file_bytes', size, maximum, 'bytes', stage='upload')
            raise UploadError('Tamanho de arquivo M3U inválido ou acima do limite.')
        with self.lock:
            now = time.monotonic()
            for key, row in list(self.sessions.items()):
                if row['state'] != 'importing' and now - row['updated'] >= IDLE_TTL:
                    self._cleanup(key)
            if sum(r['state'] in ('uploading','importing') for r in self.sessions.values()) >= MAX_ACTIVE:
                raise UploadError('Há outras importações de arquivo em andamento. Aguarde.')
            if len(self.sessions) >= MAX_RECORDS:
                completed = [(r['updated'], k) for k,r in self.sessions.items() if r['state'] in ('ready','failed')]
                if not completed:
                    raise UploadError('Fila de arquivos cheia. Aguarde.')
                self._cleanup(min(completed)[1])
            check_space()
            # Anonymous temporary file on the volume, not a user-controlled path.
            # A fresh ephemeral cipher is used per file, and nonces never repeat.
            spool = None if streaming else tempfile.TemporaryFile(mode='w+b', dir=Path(directory))
            key = secrets.token_urlsafe(32)
            self.sessions[key] = dict(sid=sid, size=size, ceiling=maximum, received=0, file=spool,
                cipher=None if streaming else AESGCM(AESGCM.generate_key(bit_length=256)), state='uploading',
                updated=now, import_file=import_file, check_space=check_space,
                directory=Path(directory), last=None, streaming=streaming)
            if streaming:
                self.sessions[key].update(queue=deque(), condition=threading.Condition(self.lock),
                    cancelled=False, eof=False, started=False)
        self._timer(key)
        return {'ticket':key, 'chunk_bytes':CHUNK_BYTES, 'max_bytes':maximum}

    def _get(self, key, sid):
        row = self.sessions.get(key) if isinstance(key,str) and len(key)==43 else None
        if not row or not secrets.compare_digest(row['sid'], sid):
            raise PermissionError('Transferência não autorizada ou expirada.')
        return row

    def _view(self, row):
        result = {k:row[k] for k in ('state','received','size')}
        for k in ('count','playlist','message'):
            if k in row:
                result[k] = row[k]
        return result

    def status(self, key, sid):
        with self.lock:
            return self._view(self._get(key, sid))

    def verify_chunk(self, key, sid):
        with self.lock:
            if self._get(key,sid)['state'] != 'uploading':
                raise UploadError('Transferência não está recebendo dados.')

    def append(self, key, sid, offset, data):
        with self.lock:
            row = self._get(key, sid)
            if row['state'] != 'uploading' or type(offset) is not int or not 0 < len(data) <= CHUNK_BYTES:
                raise UploadError('Bloco inválido.')
            digest = hashlib.sha256(data).digest()
            if row['last'] == (offset, len(data), digest):
                return {'received':row['received']}  # lost HTTP response, exact repeat
            if offset != row['received'] or offset+len(data) > (row['size'] if row['size'] is not None else row['ceiling']):
                raise UploadError('Ordem dos blocos inválida.')
            if row['streaming'] and len(row['queue']) >= STREAM_QUEUE_BLOCKS:
                raise UploadBusy('O catálogo está processando os blocos recebidos.')
            row['check_space']()
            if shutil.disk_usage(row['directory']).free < len(data) + 64 * MiB:
                raise UploadError('Espaço insuficiente para receber a lista.')
            if row['streaming']:
                row['queue'].append(data)
            else:
                header = struct.pack('!I',len(data))
                ciphertext = row['cipher'].encrypt(offset.to_bytes(12,'big'),data,header)
                try:
                    row['file'].write(header)
                    row['file'].write(ciphertext)
                    row['file'].flush()
                except OSError:
                    self._cleanup(key)
                    raise UploadError('Não foi possível armazenar o bloco temporário.') from None
            row['received'] += len(data)
            row['last'] = (offset,len(data),digest)
            row['updated'] = time.monotonic()
            if row['streaming']:
                if not row['started']:
                    row['started']=True
                    threading.Thread(target=self._run, args=(key,row), daemon=True).start()
                row['condition'].notify_all()
            return {'received':row['received']}

    def abort(self, key, sid):
        with self.lock:
            row = self._get(key,sid)
            if row['state'] == 'importing':
                raise UploadError('Importação já em processamento.')
            self._cleanup(key)

    def finish(self, key, sid, *, received=None):
        with self.lock:
            row = self._get(key,sid)
            if row['state'] != 'uploading':
                return self._view(row)
            if row['size'] is None:
                if type(received) is not int or received != row['received'] or received <= 0:
                    raise UploadError('Arquivo ainda não recebido por completo.')
                row['size'] = received
            elif row['received'] != row['size'] or (received is not None and received!=row['received']):
                raise UploadError('Arquivo ainda não recebido por completo.')
            row['state'] = 'importing'
            row['updated'] = time.monotonic()
            if row['streaming']:
                row['eof']=True
                row['condition'].notify_all()
            else:
                threading.Thread(target=self._run, args=(key,row), daemon=True).start()
            return self._view(row)

    def _run(self,key,row):
        try:
            if row['streaming']:
                reader=StreamingReader(row)
            else:
                row['file'].seek(0)
                reader=EncryptedReader(row['file'],row['cipher'],row['size'])
            with io.BufferedReader(reader) as stream:
                result = row['import_file'](stream)
            with self.lock:
                row.update(state='ready',count=result['count'],playlist=result['playlist'])
        except (UploadError, PermissionError) as error:
            with self.lock:
                row.update(state='failed',message=str(error)[:150] if isinstance(error,UploadError) else 'Acesso alterado durante a importação.')
        except Exception:
            with self.lock:
                row.update(state='failed',message='Não foi possível validar o arquivo M3U. Nenhuma lista anterior foi alterada.')
        finally:
            with self.lock:
                with suppress(Exception):
                    row['file'].close()
                if row['streaming']:
                    row['queue'].clear()
                    row['condition'].notify_all()
                for k in ('cipher','import_file','check_space','last'):
                    row.pop(k,None)
                row['updated'] = time.monotonic()


def native_sid(access):
    if not isinstance(access,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',access):
        raise PermissionError('Transferência não autorizada.')
    return 'native:'+hashlib.sha256(access.encode('ascii')).hexdigest()


class NativeGrants:
    """Short-lived single-use authorization from an authenticated panel.

    The link carries only a random capability. The original source URL is
    returned after redemption over the trusted HTTPS API. The upload uses a
    different, scoped capability, never an admin or device session.
    """
    TTL = 300
    LIMIT = 16
    def __init__(self):
        self.lock=threading.Lock()
        self.pending={}
    def issue(self,claim):
        now=time.monotonic()
        with self.lock:
            for key,entry in list(self.pending.items()):
                if entry[0]<=now:self.pending.pop(key,None)
            if len(self.pending)>=self.LIMIT:
                raise UploadError('Aguarde outras importações por URL.')
            grant=secrets.token_urlsafe(32)
            key=hashlib.sha256(grant.encode('ascii')).hexdigest()
            self.pending[key]=(now+self.TTL,claim)
        timer=threading.Timer(self.TTL,self._expire,args=(key,))
        timer.daemon=True;timer.start()
        return {'grant':grant,'expires_in':self.TTL}
    def _expire(self,key):
        with self.lock:self.pending.pop(key,None)
    def redeem(self,grant):
        if not isinstance(grant,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',grant):
            raise PermissionError('Autorização inválida.')
        key=hashlib.sha256(grant.encode('ascii')).hexdigest()
        with self.lock:entry=self.pending.pop(key,None)
        if not entry or entry[0]<=time.monotonic():
            raise PermissionError('Autorização expirada ou já utilizada.')
        return entry[1]()


UPLOADS = Uploads()
NATIVE_GRANTS = NativeGrants()

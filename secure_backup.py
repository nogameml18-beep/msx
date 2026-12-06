"""Encrypted, consistent SQLite exports for WhoVision.

The administrator supplies a separate passphrase. Snapshots are made outside
the persistent volume; neither the archive nor its plaintext enters git/logs.
Restoration is offline, into a new directory, never over a live database.
"""
import contextlib
import os
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

MAGIC=b'WVBACKUP1'
CHUNK=1024*1024
NAMES=('whovision.sqlite3','catalog-v3.sqlite3')
MAX_ARCHIVE=600*1024*1024

def key_for(password,salt):
    if not isinstance(password,str) or not 16<=len(password)<=256:raise ValueError('Use uma frase secreta de 16 a 256 caracteres')
    return PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=600000).derive(password.encode('utf-8'))

class BackupGate:
    def __init__(self):
        self.lock=threading.Lock();self.active=0;self.exporting=False
    def enter(self):
        with self.lock:
            if self.exporting:return False
            self.active+=1;return True
    def leave(self):
        with self.lock:self.active-=1
    def begin(self):
        with self.lock:
            if self.exporting or self.active:return False
            self.exporting=True;return True
    def end(self):
        with self.lock:self.exporting=False

def snapshot(src,dst):
    with contextlib.closing(sqlite3.connect('file:'+Path(src).resolve().as_posix()+'?mode=ro',uri=True,timeout=10)) as source:
        with contextlib.closing(sqlite3.connect(dst)) as target:
            source.backup(target,pages=256,sleep=.05)
            if target.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Banco de dados inconsistente')
            target.commit()

@contextlib.contextmanager
def make_archive(db,catalog,gate,guard):
    with tempfile.TemporaryDirectory(prefix='wv-export-') as temp:
        root=Path(temp)
        if not gate.begin():raise RuntimeError('Operações em andamento. Tente novamente.')
        try:
            if not guard.acquire(blocking=False):raise RuntimeError('Importação em andamento. Tente após sua conclusão.')
            try:
                total=sum(Path(p).stat().st_size for p in (db,catalog))
                if total>MAX_ARCHIVE or shutil.disk_usage(root).free<2*total+32*1024*1024:
                    raise RuntimeError('Espaço temporário insuficiente para backup.')
                for src,name in zip((db,catalog),NAMES):snapshot(src,root/name)
            finally:guard.release()
        finally:gate.end()
        archive=root/'snapshot.zip'
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
            for name in NAMES:z.write(root/name,name)
        if archive.stat().st_size>MAX_ARCHIVE:raise RuntimeError('Backup excede limite suportado.')
        yield archive

def encrypt_archive(archive,password,out):
    salt=os.urandom(16);nonce=os.urandom(12);header=MAGIC+salt+nonce
    cipher=Cipher(algorithms.AES(key_for(password,salt)),modes.GCM(nonce)).encryptor()
    cipher.authenticate_additional_data(header);out.write(header)
    with open(archive,'rb') as f:
        while data:=f.read(CHUNK):out.write(cipher.update(data))
    out.write(cipher.finalize());out.write(cipher.tag)

def encrypted_size(archive):return len(MAGIC)+16+12+Path(archive).stat().st_size+16

def restore_backup(source,password,destination):
    dest=Path(destination)
    if dest.exists():raise ValueError('O destino deve ser uma pasta nova.')
    with tempfile.TemporaryDirectory(prefix='wv-restore-') as temp:
        root=Path(temp);archive=root/'snapshot.zip'
        with open(source,'rb') as f:
            size=os.fstat(f.fileno()).st_size
            header=f.read(len(MAGIC)+28)
            if not header.startswith(MAGIC) or len(header)!=len(MAGIC)+28 or not len(header)+16<size<=MAX_ARCHIVE+len(header)+16:raise ValueError('Arquivo inválido')
            salt=header[len(MAGIC):len(MAGIC)+16];nonce=header[-12:]
            f.seek(-16,os.SEEK_END);tag=f.read(16);f.seek(len(header))
            decrypt=Cipher(algorithms.AES(key_for(password,salt)),modes.GCM(nonce,tag)).decryptor()
            decrypt.authenticate_additional_data(header)
            remaining=size-len(header)-16
            with open(archive,'wb') as out:
                while remaining:
                    data=f.read(min(remaining,CHUNK))
                    if not data:raise ValueError('Backup incompleto')
                    remaining-=len(data);out.write(decrypt.update(data))
                out.write(decrypt.finalize())
        with zipfile.ZipFile(archive) as z:
            if sorted(z.namelist())!=sorted(NAMES):raise ValueError('Conteúdo inválido')
            if sum(i.file_size for i in z.infolist())>MAX_ARCHIVE:raise ValueError('Backup excede limite')
            for name in NAMES:
                with z.open(name) as src,open(root/name,'wb') as out:shutil.copyfileobj(src,out,CHUNK)
                with contextlib.closing(sqlite3.connect(root/name)) as db:
                    if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Banco inválido')
        dest.mkdir(mode=0o700)
        for name in NAMES:shutil.copyfile(root/name,dest/name);os.chmod(dest/name,0o600)

if __name__=='__main__':
    import argparse,getpass
    parser=argparse.ArgumentParser(description='Restauração offline de backup WhoVision')
    parser.add_argument('backup');parser.add_argument('new_directory')
    args=parser.parse_args()
    restore_backup(args.backup,getpass.getpass('Frase secreta: '),args.new_directory)
    print('Backup validado e restaurado em pasta nova. Nenhum banco em produção foi substituído.')

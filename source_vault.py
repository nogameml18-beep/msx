"""Authenticated encryption for queued sources and direct playlist credentials.

Production uses a separately configured Railway secret; local development uses
a private key file next to the database. Never derive keys from admin passwords.
"""
import base64
import os
import secrets
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX='enc:v1:'

class SourceVault:
    def __init__(self,path):
        configured=os.getenv('WV_SOURCE_KEY')
        if configured:
            try:key=base64.b64decode(configured,altchars=b'-_',validate=True)
            except Exception:raise RuntimeError('WV_SOURCE_KEY inválida') from None
        elif os.getenv('RAILWAY_SERVICE_ID') or os.getenv('RAILWAY_ENVIRONMENT_ID'):
            raise RuntimeError('Configure WV_SOURCE_KEY antes de iniciar o servidor')
        else:
            file=Path(str(path)+'.key')
            try:
                fd=os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            except FileExistsError:pass
            else:
                with os.fdopen(fd,'wb') as f:f.write(secrets.token_bytes(32))
            key=file.read_bytes()
        if len(key)!=32:raise RuntimeError('Chave de origem deve ter 32 bytes')
        self.cipher=AESGCM(key)

    def seal(self,value,context):
        if not value:return ''
        nonce=secrets.token_bytes(12)
        encrypted=self.cipher.encrypt(nonce,value.encode('utf-8'),context.encode('utf-8'))
        return PREFIX+base64.urlsafe_b64encode(nonce+encrypted).decode('ascii')

    def open(self,value,context):
        if not value.startswith(PREFIX):raise ValueError('Origem não criptografada')
        try:
            raw=base64.urlsafe_b64decode(value[len(PREFIX):])
            return self.cipher.decrypt(raw[:12],raw[12:],context.encode('utf-8')).decode('utf-8')
        except Exception:raise ValueError('Não foi possível abrir a origem protegida') from None

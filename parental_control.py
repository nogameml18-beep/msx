"""Server-owned parental PIN and opaque, revision-bound unlock grants."""
from dataclasses import dataclass
import hashlib
import hmac
import re
import secrets

TTL=300
ATTEMPTS=5
WINDOW=600
ITERATIONS=210_000
class InvalidPin(PermissionError):pass
class Locked(PermissionError):pass
class RateLimited(PermissionError):
    def __init__(self,wait):self.wait=wait

def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS parental_policy(
        device TEXT PRIMARY KEY REFERENCES devices(code) ON DELETE CASCADE,
        salt TEXT NOT NULL,verifier TEXT NOT NULL,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        generation INTEGER NOT NULL DEFAULT 1,failed INTEGER NOT NULL DEFAULT 0,
        retry_at INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS parental_unlocks(
        device TEXT PRIMARY KEY REFERENCES devices(code) ON DELETE CASCADE,
        generation INTEGER NOT NULL,grant_hash TEXT NOT NULL,tokenhash TEXT NOT NULL,
        owner TEXT NOT NULL,revision TEXT NOT NULL,logout_stamp TEXT NOT NULL,expires INTEGER NOT NULL)""")
    columns={r[1] for r in db.execute('PRAGMA table_info(parental_policy)')}
    if 'cleared' not in columns:
        # Reset administrativo vira tombstone: a geração continua monotônica
        # e tickets/grants antigos nunca voltam a valer para um PIN novo.
        db.execute('ALTER TABLE parental_policy ADD COLUMN cleared INTEGER NOT NULL DEFAULT 0')
    db.execute("""CREATE TABLE IF NOT EXISTS parental_admin_audit(
        id INTEGER PRIMARY KEY AUTOINCREMENT,device TEXT NOT NULL,
        actor TEXT NOT NULL,action TEXT NOT NULL,created_at INTEGER NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_parental_device_removed AFTER DELETE ON devices BEGIN
        DELETE FROM parental_policy WHERE device=OLD.code;
        DELETE FROM parental_unlocks WHERE device=OLD.code;
    END""")

def _row(db,device):
    return db.execute('SELECT * FROM parental_policy WHERE device=?',(device,)).fetchone()
def _configured(row):
    return bool(row and not row['cleared'])
def state(db,device):
    row=_row(db,device)
    return {'configured':_configured(row),'enabled':bool(_configured(row) and row['enabled'])}
def marker(db,device):
    row=_row(db,device)
    return (bool(_configured(row) and row['enabled']), row['generation'] if row else 0)
def admin_reset(db,device,actor,now):
    """Remove o PIN pelo painel (admin/revenda dona já autorizados pelo
    chamador, dentro da transação dele). O cliente cria um PIN novo no
    aplicativo; até lá o conteúdo fica sem trava. Retorna True se havia
    PIN configurado. Nunca registra o PIN, só ator e instante."""
    row=_row(db,device)
    existed=_configured(row)
    salt,verifier=secrets.token_hex(16),secrets.token_hex(32)
    if row:
        db.execute('''UPDATE parental_policy SET salt=?,verifier=?,enabled=0,cleared=1,
            generation=generation+1,failed=0,retry_at=0 WHERE device=?''',(salt,verifier,device))
    # Sem política prévia não há o que invalidar: nenhum tombstone é
    # criado e o status legado do aparelho não muda.
    db.execute('DELETE FROM parental_unlocks WHERE device=?',(device,))
    db.execute('INSERT INTO parental_admin_audit(device,actor,action,created_at) VALUES (?,?,?,?)',
               (device,str(actor)[:200],'reset_pin',int(now)))
    return existed
def _derive(pin,salt):
    return hashlib.pbkdf2_hmac('sha256',pin.encode('ascii'),bytes.fromhex(salt),ITERATIONS).hex()
def valid_pin(pin):
    if not isinstance(pin,str) or not re.fullmatch(r'[0-9]{4}',pin):
        raise ValueError('Informe um PIN de 4 dígitos')
    return pin
def _digest(value):return hashlib.sha256(value.encode('ascii')).hexdigest()
@dataclass(frozen=True)
class Access:
    configured:bool
    enabled:bool
    allowed:bool
    generation:int
    expires:int=0

def access(db,device,grant,binding,now):
    row=_row(db,device)
    if not _configured(row) or not row['enabled']:return Access(_configured(row),False,True,row['generation'] if row else 0)
    if isinstance(grant,str) and re.fullmatch(r'[A-Za-z0-9_-]{43}',grant) and binding:
        h,owner,rev,logout=binding
        unlocked=db.execute('SELECT * FROM parental_unlocks WHERE device=? AND generation=? AND expires>? AND tokenhash=? AND owner=? AND revision=? AND logout_stamp=?',
                            (device,row['generation'],now,h,owner,rev,str(logout))).fetchone()
        if unlocked and hmac.compare_digest(_digest(grant),unlocked['grant_hash']):
            return Access(True,True,True,row['generation'],unlocked['expires'])
    return Access(True,True,False,row['generation'])

def media_permitted(db,device,generation,adult,expires,now):
    enabled,current=marker(db,device)
    # Grants issued before policy installation or subsequent config changes
    # cannot race their way into a new policy generation.
    if current!=generation:return False
    return not (enabled and adult) or expires>0

def action(db,device,body,binding,now):
    """Caller holds a write transaction. Failed attempts must commit as well."""
    op=body.get('action','status')
    row=_row(db,device)
    if op=='status':return state(db,device),False
    if op=='setup':
        if _configured(row):raise ValueError('PIN já configurado')
        salt=secrets.token_hex(16);verifier=_derive(valid_pin(body.get('pin')),salt)
        if row:
            db.execute('''UPDATE parental_policy SET salt=?,verifier=?,enabled=1,cleared=0,
                generation=generation+1,failed=0,retry_at=0 WHERE device=?''',(salt,verifier,device))
        else:
            db.execute('INSERT INTO parental_policy(device,salt,verifier,enabled) VALUES (?,?,?,1)',(device,salt,verifier))
        return state(db,device),True
    if op not in ('lock','change','enable','disable','unlock'):raise ValueError('Ação inválida')
    if not _configured(row):
        if op=='lock':return state(db,device),False
        raise ValueError('Configure um PIN primeiro')
    if op=='lock':
        db.execute('UPDATE parental_policy SET generation=generation+1 WHERE device=?',(device,))
        db.execute('DELETE FROM parental_unlocks WHERE device=?',(device,))
        return state(db,device),True
    pin=valid_pin(body.get('pin'))
    if row['failed']>=ATTEMPTS and row['retry_at']>now:raise RateLimited(row['retry_at']-now)
    if not hmac.compare_digest(_derive(pin,row['salt']),row['verifier']):
        failed=(row['failed'] if row['retry_at']>now else 0)+1
        db.execute('UPDATE parental_policy SET failed=?,retry_at=? WHERE device=?',(failed,now+WINDOW,device))
        raise InvalidPin()
    db.execute('UPDATE parental_policy SET failed=0,retry_at=0 WHERE device=?',(device,))
    if op=='unlock':
        if not row['enabled']:return state(db,device),False
        if not binding:raise ValueError('Lista não selecionada')
        hashed,owner,rev,logout=binding
        grant=secrets.token_urlsafe(32)
        db.execute("""INSERT INTO parental_unlocks VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(device) DO UPDATE SET generation=excluded.generation,grant_hash=excluded.grant_hash,
            tokenhash=excluded.tokenhash,owner=excluded.owner,revision=excluded.revision,
            logout_stamp=excluded.logout_stamp,expires=excluded.expires""",
            (device,row['generation'],_digest(grant),hashed,owner,rev,str(logout),now+TTL))
        return {**state(db,device),'grant':grant,'expires_in':TTL},False
    if op=='change':
        salt=secrets.token_hex(16);verifier=_derive(valid_pin(body.get('new_pin')),salt)
        db.execute('UPDATE parental_policy SET salt=?,verifier=?,generation=generation+1 WHERE device=?',(salt,verifier,device))
    else:
        db.execute('UPDATE parental_policy SET enabled=?,generation=generation+1 WHERE device=?',(int(op=='enable'),device))
    db.execute('DELETE FROM parental_unlocks WHERE device=?',(device,))
    return state(db,device),True

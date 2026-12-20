"""Additional protection for panel writes, never a device login credential."""
import hashlib
import hmac
import secrets

# PBKDF2-HMAC-SHA256 is provided by the standard library/OpenSSL. Each record
# has its own random salt. No database changes to the device identity itself.
_ITERATIONS = 600_000
_MIN_LENGTH = 8
_MAX_LENGTH = 128


class PasswordRequired(PermissionError):
    pass


class TooManyAttempts(PermissionError):
    pass


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS device_mac_passwords(
        device TEXT PRIMARY KEY REFERENCES devices(code) ON DELETE CASCADE,
        principal TEXT NOT NULL,
        salt TEXT NOT NULL,
        verifier TEXT NOT NULL
    )""")
    # The cleanup also applies to SQLite connections with foreign keys disabled.
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_mac_admin_password_removed
        AFTER DELETE ON devices BEGIN
            DELETE FROM device_mac_passwords WHERE device=OLD.code;
        END""")


def principal(identity):
    if not identity or identity.get('delegated'):
        return None
    if identity['role']=='admin':
        return 'admin:'+identity['email'] if identity.get('email') else None
    # Resetting a reseller account's credentials must not let the replacement
    # login inherit exemption from the former titular's MAC password.
    return 'reseller:'+str(identity['id'])+':'+str(identity['generation'])


def _derive(password, salt):
    return hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),bytes.fromhex(salt),_ITERATIONS).hex()


def verify(db, code, identity, password, rate, validated):
    if not code:
        return
    row=db.execute('SELECT principal,salt,verifier FROM device_mac_passwords WHERE device=?',(code,)).fetchone()
    if not row or row['principal']==principal(identity):
        return
    marker=(code,row['salt'],row['verifier'])
    if marker in validated:
        return
    message='Este MAC está protegido por senha. Informe a senha do MAC para continuar.'
    if not isinstance(password,str) or not _MIN_LENGTH<=len(password)<=_MAX_LENGTH:
        raise PasswordRequired(message)
    operator=principal(identity) or ('delegated:'+str(identity.get('id','admin')))
    if not rate(('mac-admin-operator',operator,code),6,900) or not rate(('mac-admin-device',code),20,900) or not rate(('mac-admin-total',operator),30,900):
        raise TooManyAttempts('Limite de tentativas da senha do MAC. Tente novamente mais tarde.')
    try:
        valid=hmac.compare_digest(_derive(password,row['salt']),row['verifier'])
    except UnicodeError:
        valid=False
    if not valid:
        raise PasswordRequired(message)
    validated.add(marker)


def configure(db, code, identity, data):
    if 'new_mac_password' not in data and 'remove_mac_password' not in data:
        return
    holder=principal(identity)
    if not holder:
        raise PermissionError('Proteção do MAC indisponível no acesso delegado')
    new=data.get('new_mac_password')
    remove=data.get('remove_mac_password',False)
    if type(remove) is not bool or (remove and new is not None):
        raise ValueError('Escolha alterar ou remover a senha do MAC')
    if remove:
        db.execute('DELETE FROM device_mac_passwords WHERE device=?',(code,))
        return
    if not isinstance(new,str) or not _MIN_LENGTH<=len(new)<=_MAX_LENGTH or not new.strip():
        raise ValueError('A senha do MAC deve ter de 8 a 128 caracteres')
    salt=secrets.token_hex(16)
    try:
        verifier=_derive(new,salt)
    except UnicodeError:
        raise ValueError('A senha do MAC contém caracteres inválidos') from None
    db.execute("""INSERT INTO device_mac_passwords(device,principal,salt,verifier) VALUES (?,?,?,?)
        ON CONFLICT(device) DO UPDATE SET principal=excluded.principal,salt=excluded.salt,verifier=excluded.verifier""",
        (code,holder,salt,verifier))

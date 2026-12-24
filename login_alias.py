"""Login alias opcional por cliente (usuário/senha de login próprios).

O cliente pode entrar no aplicativo com um usuário e senha escolhidos no
painel (ex.: ``doctor123`` / ``admin123``) sem alterar os dados reais da
lista. O servidor resolve o alias para a lista real internamente; a
credencial real nunca é devolvida ao aplicativo nem aparece na resposta.

Regras:
- Um alias por cliente, único dentro do provedor/revenda (grupo dono).
- Senha do alias só como hash scrypt com salt próprio (nunca texto puro).
- Modo ``both``: login tradicional (usuário real da lista) continua valendo.
- Modo ``alias_only``: só o login novo entra; o tradicional é recusado com
  o mesmo erro genérico de credencial inválida (anti-enumeração).
- Desativar/remover volta ao comportamento tradicional.
- Migração de DNS preserva o alias: ele é chaveado pelo cliente, não pela
  lista/DNS, e a resolução lê a origem atual da lista a cada login.
"""
import hashlib
import hmac
import re
import secrets
import sqlite3

ALIAS_RE = re.compile(r'[a-z0-9][a-z0-9._-]{2,31}')
MODES = ('both', 'alias_only')
# Hash fictício para gastar o mesmo tempo quando o alias não existe ou está
# desativado: a resposta não revela se o usuário de login existe.
_DUMMY_SALT = '00' * 16
_DUMMY_HASH = None


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS client_login_alias(
        code TEXT PRIMARY KEY,
        group_id INTEGER NOT NULL DEFAULT 0,
        alias TEXT NOT NULL,
        alias_norm TEXT NOT NULL,
        salt TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        mode TEXT NOT NULL DEFAULT 'both' CHECK(mode IN ('both','alias_only')),
        enabled INTEGER NOT NULL DEFAULT 1,
        real_account_hash TEXT NOT NULL DEFAULT '',
        real_username_hash TEXT NOT NULL DEFAULT '',
        created_at INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL DEFAULT 0,
        last_used_at INTEGER NOT NULL DEFAULT 0)""")
    # Legado sem a coluna do hash de usuário (transferência entre grupos):
    # adiciona sem apagar nada; linhas antigas são preenchidas no próximo
    # login/painel, e a transferência confere antes de mutar.
    cols={r[1] for r in db.execute('PRAGMA table_info(client_login_alias)')}
    if 'real_username_hash' not in cols:
        db.execute("ALTER TABLE client_login_alias ADD COLUMN "
                   "real_username_hash TEXT NOT NULL DEFAULT ''")
    try:
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS client_login_alias_scope
            ON client_login_alias(group_id,alias_norm)""")
    except sqlite3.IntegrityError:
        # Duplicidade legada não pode travar o boot: a unicidade continua
        # conferida na escrita (set_alias/transferência) pelo dono atual.
        pass


def normalize_alias(value):
    if not isinstance(value, str):
        raise ValueError('Informe o usuário de login.')
    alias = value.strip().lower()
    if not ALIAS_RE.fullmatch(alias) or alias.isdigit():
        raise ValueError(
            'Usuário de login inválido: use de 3 a 32 caracteres com letras, '
            'números, ponto, hífen ou sublinhado, sem ser só números.')
    return alias


def validate_password(value):
    if not isinstance(value, str) or not 6 <= len(value) <= 128 \
            or any(ord(ch) < 32 for ch in value):
        raise ValueError('Senha de login inválida: use de 6 a 128 caracteres.')
    return value


def hash_password(password, salt):
    return hashlib.scrypt(password.encode('utf-8'), salt=bytes.fromhex(salt),
                          n=16384, r=8, p=1, dklen=32).hex()


def _dummy_verify(password):
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password('whovision-dummy', _DUMMY_SALT)
    candidate = hash_password(password if isinstance(password, str) else '',
                              _DUMMY_SALT)
    hmac.compare_digest(candidate, _DUMMY_HASH)


def public(row):
    if not row:
        return {'configured': False, 'enabled': False, 'mode': 'both',
                'alias': '', 'last_used_at': 0, 'updated_at': 0}
    return {'configured': True, 'enabled': bool(row['enabled']),
            'mode': row['mode'], 'alias': row['alias'],
            'last_used_at': row['last_used_at'] or 0,
            'updated_at': row['updated_at'] or 0}


def get(db, code):
    return db.execute('SELECT * FROM client_login_alias WHERE code=?',
                      (code,)).fetchone()


def set_alias(db, code, group, alias_value, password, mode, enabled,
              real_account_hash, now, real_username_hash=''):
    """Cria/atualiza o alias do cliente. ``password=None`` mantém a atual."""
    alias = normalize_alias(alias_value)
    if mode not in MODES:
        raise ValueError('Modo de login inválido.')
    if type(enabled) is not bool:
        raise ValueError('Estado do login novo inválido.')
    # Único no provedor/revenda: considera o dono ATUAL de cada cliente,
    # para transferência de revenda não abrir duplicidade.
    clash = db.execute(
        """SELECT a.code FROM client_login_alias a
           LEFT JOIN client_meta m ON m.code=a.code
           WHERE a.alias_norm=? AND COALESCE(m.group_id,0)=? AND a.code<>?""",
        (alias, group, code)).fetchone()
    if clash:
        raise ValueError('Este usuário de login já está em uso neste provedor.')
    current = get(db, code)
    if password is None:
        if not current:
            raise ValueError('Informe a senha do login novo.')
        salt, password_hash = current['salt'], current['password_hash']
    else:
        validate_password(password)
        salt = secrets.token_hex(16)
        password_hash = hash_password(password, salt)
    db.execute(
        """INSERT INTO client_login_alias
           (code,group_id,alias,alias_norm,salt,password_hash,mode,enabled,
            real_account_hash,real_username_hash,created_at,updated_at,last_used_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(code) DO UPDATE SET
             group_id=excluded.group_id,alias=excluded.alias,
             alias_norm=excluded.alias_norm,salt=excluded.salt,
             password_hash=excluded.password_hash,mode=excluded.mode,
             enabled=excluded.enabled,
             real_account_hash=excluded.real_account_hash,
             real_username_hash=CASE WHEN excluded.real_username_hash<>''
                 THEN excluded.real_username_hash ELSE real_username_hash END,
             updated_at=excluded.updated_at""",
        (code, group, alias, alias, salt, password_hash, mode,
         1 if enabled else 0, real_account_hash or '',
         real_username_hash or '',
         current['created_at'] if current else now, now,
         current['last_used_at'] if current else 0))
    return get(db, code)


def set_enabled(db, code, enabled, now):
    row = get(db, code)
    if not row:
        raise ValueError('Este cliente ainda não tem login novo configurado.')
    db.execute('UPDATE client_login_alias SET enabled=?,updated_at=? WHERE code=?',
               (1 if enabled else 0, now, code))
    return get(db, code)


def remove(db, code):
    if not get(db, code):
        raise ValueError('Este cliente ainda não tem login novo configurado.')
    db.execute('DELETE FROM client_login_alias WHERE code=?', (code,))


def verify(db, group, username, password):
    """Return (verified row, reserved name).

    A recognized but disabled/incorrect local login is not an upstream
    credential. Keep that distinction internally so it cannot fall through
    to an external server. A single lookup avoids a second match race.
    """
    if not isinstance(username, str) or not isinstance(password, str):
        _dummy_verify(password)
        return None, False
    alias = username.strip().lower()
    row = None
    if ALIAS_RE.fullmatch(alias) and not alias.isdigit():
        row = db.execute(
            """SELECT a.* FROM client_login_alias a
               LEFT JOIN client_meta m ON m.code=a.code
               WHERE a.alias_norm=? AND COALESCE(m.group_id,0)=?""",
            (alias, group)).fetchone()
    if not row or not row['enabled']:
        _dummy_verify(password)
        return None, row is not None
    candidate = hash_password(password, row['salt'])
    if not hmac.compare_digest(candidate, row['password_hash']):
        return None, True
    return row, True


def traditional_blocked(db, group, real_account_hash, real_username_hash=''):
    """Modo ``alias_only`` ativo para esta conta real da lista?

    Casa pelo hash escopado no grupo atual OU pelo hash do usuário real
    (independente de grupo): transferir o cliente de revenda não pode
    furar o ``alias_only`` só porque o hash antigo era de outro grupo.
    O escopo continua sendo o grupo dono atual (``client_meta``).
    """
    if not real_account_hash and not real_username_hash:
        return False
    cols={r[1] for r in db.execute('PRAGMA table_info(client_login_alias)')}
    username_clause=("OR (a.real_username_hash<>'' AND a.real_username_hash=?)"
                     if 'real_username_hash' in cols else '')
    params=[real_account_hash or '']
    if username_clause:
        params.append(real_username_hash or '')
    params.append(group)
    return bool(db.execute(
        """SELECT 1 FROM client_login_alias a
           LEFT JOIN client_meta m ON m.code=a.code
           WHERE a.enabled=1 AND a.mode='alias_only'
             AND (a.real_account_hash=? """ + username_clause + """)
             AND COALESCE(m.group_id,0)=?""",
        params).fetchone())


def touch(db, code, group, real_account_hash, now, real_username_hash=''):
    cols={r[1] for r in db.execute('PRAGMA table_info(client_login_alias)')}
    if 'real_username_hash' in cols:
        db.execute(
            """UPDATE client_login_alias
               SET last_used_at=?,group_id=?,
                   real_account_hash=CASE WHEN ?<>'' THEN ? ELSE real_account_hash END,
                   real_username_hash=CASE WHEN ?<>'' THEN ? ELSE real_username_hash END
               WHERE code=?""",
            (now, group, real_account_hash or '', real_account_hash or '',
             real_username_hash or '', real_username_hash or '', code))
    else:
        db.execute(
            """UPDATE client_login_alias
               SET last_used_at=?,group_id=?,
                   real_account_hash=CASE WHEN ?<>'' THEN ? ELSE real_account_hash END
               WHERE code=?""",
            (now, group, real_account_hash or '', real_account_hash or '', code))

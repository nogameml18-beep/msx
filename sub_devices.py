"""Sub-dispositivos de um cliente WhoVision (até 4, sem crédito extra).

Um cliente (aparelho principal, ``devices.code``) pode ter até
``MAX_SUB_DEVICES`` sub-dispositivos: outros aparelhos (MACs) que entram
com o mesmo login (tradicional ou login novo/alias) e compartilham a
licença mensal, a lista/catálogo, os perfis (máx. 4), favoritos e
progresso do cliente principal. Sub-dispositivo NÃO consome crédito,
NÃO cria cliente novo no painel e NÃO importa a lista de novo: ele
recebe um token de sessão próprio que resolve, no servidor, para o
cliente principal, com a identidade do sub preservada para presença,
monitoramento e administração (renomear/bloquear/revogar).

Regras:
- No máximo 4 sub-dispositivos ativos por cliente (revogado libera vaga).
- O limite de telas simultâneas da lista do provedor continua valendo
  para reprodução simultânea (presença); registrar sub não fura telas.
- Bloquear/revogar um sub derruba só a sessão dele; bloquear, arquivar,
  vencer ou forçar logout do principal derruba todos os subs.
- Sub não gerencia lista, não troca a conta vinculada e não reivindica
  a sessão do principal: ele só assiste com o perfil escolhido.
- O perfil em uso em cada sub (id/nome/avatar) fica registrado para o
  card do cliente no painel; perfis são do cliente, não do aparelho.
"""
import hashlib
import re
import secrets
import sqlite3

MAX_SUB_DEVICES = 4
MAX_PROFILES = 4

_NAME_RE = re.compile(r'[^\x00-\x1f\x7f]{1,60}')
_PROFILE_RE = re.compile(r'[a-z0-9_-]{1,60}')

# Fragmento SQL: o token do principal OU o token de um sub ativo dele
# resolve para a linha do cliente principal (``devices`` aliased ``d``).
# O mesmo hash entra duas vezes como parâmetro. Logout forçado do
# principal (``force_logout_at`` novo) invalida subs emitidos antes.
TOKEN_MATCH_D = (
    "(d.tokenhash=? OR d.code=(SELECT s.parent_code FROM sub_devices s "
    "WHERE s.tokenhash=? AND s.revoked_at IS NULL AND s.blocked=0 "
    "AND s.issued_logout_at IS d.force_logout_at))")
# Idem para consultas sem alias em ``devices``.
TOKEN_MATCH = (
    "(tokenhash=? OR code=(SELECT s.parent_code FROM sub_devices s "
    "WHERE s.tokenhash=? AND s.revoked_at IS NULL AND s.blocked=0 "
    "AND s.issued_logout_at IS devices.force_logout_at))")


class Problem(Exception):
    def __init__(self, status, message, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS sub_devices(
        id TEXT PRIMARY KEY,
        parent_code TEXT NOT NULL,
        mac TEXT NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        platform TEXT,
        app_version TEXT,
        tokenhash TEXT NOT NULL UNIQUE,
        blocked INTEGER NOT NULL DEFAULT 0,
        revoked_at INTEGER,
        profile_id TEXT,
        profile_name TEXT,
        profile_avatar INTEGER,
        issued_logout_at INTEGER,
        auth_kind TEXT NOT NULL DEFAULT '',
        auth_generation TEXT NOT NULL DEFAULT '',
        created_at INTEGER NOT NULL,
        last_seen_at INTEGER NOT NULL DEFAULT 0,
        last_login_at INTEGER NOT NULL DEFAULT 0)""")
    # Origem da sessão (alias x tradicional) para revogar só quem entrou
    # com a credencial antiga; legado sem as colunas ganha sem apagar.
    cols={r[1] for r in db.execute('PRAGMA table_info(sub_devices)')}
    for col in ('auth_kind', 'auth_generation'):
        if col not in cols:
            db.execute("ALTER TABLE sub_devices ADD COLUMN "+col+
                       " TEXT NOT NULL DEFAULT ''")
    # Um MAC pertence a no máximo um cliente como sub ativo; revogado
    # libera o MAC para vincular de novo (aqui ou em outro cliente).
    # Duplicidade legada não trava o boot; attach confere o dono atual.
    try:
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS sub_devices_mac_active
            ON sub_devices(mac) WHERE revoked_at IS NULL""")
    except sqlite3.IntegrityError:
        pass
    db.execute("""CREATE INDEX IF NOT EXISTS sub_devices_parent
        ON sub_devices(parent_code, revoked_at)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_sub_devices_parent_removed
        AFTER DELETE ON devices BEGIN
          DELETE FROM sub_devices WHERE parent_code=OLD.code;
        END""")


def clean_name(value, fallback=''):
    if not isinstance(value, str):
        return fallback
    name = ' '.join(value.split())[:60]
    return name if name and _NAME_RE.fullmatch(name) else fallback


def active(db, parent_code):
    return db.execute(
        """SELECT * FROM sub_devices WHERE parent_code=? AND revoked_at IS NULL
           ORDER BY created_at,rowid""", (parent_code,)).fetchall()


def count_active(db, parent_code):
    return db.execute(
        """SELECT COUNT(*) FROM sub_devices
           WHERE parent_code=? AND revoked_at IS NULL""",
        (parent_code,)).fetchone()[0]


def by_mac(db, mac):
    return db.execute(
        'SELECT * FROM sub_devices WHERE mac=? AND revoked_at IS NULL',
        (mac,)).fetchone()


def by_tokenhash(db, tokenhash):
    """Sub ativo dono deste token, ou None. Bloqueado/revogado não resolve."""
    if not tokenhash:
        return None
    return db.execute(
        """SELECT * FROM sub_devices WHERE tokenhash=?
           AND revoked_at IS NULL AND blocked=0""", (tokenhash,)).fetchone()


def by_id(db, parent_code, sub_id):
    if not isinstance(sub_id, str) or not sub_id:
        return None
    return db.execute(
        'SELECT * FROM sub_devices WHERE parent_code=? AND id=?',
        (parent_code, sub_id)).fetchone()


def attach(db, parent_code, mac, now, *, name='', platform=None,
           app_version=None, issued_logout_at=None, auth_kind='',
           auth_generation=''):
    """Vincula (ou renova a sessão de) um sub ao cliente principal.

    Retorna (row, token). Levanta Problem(403, code='sub_device_limit')
    quando o cliente já tem 4 subs ativos e este MAC é um quinto;
    Problem(409) quando o MAC já é sub ativo de outro cliente.
    Não consome crédito nem cria cliente: só a sessão do sub.
    """
    # Teste grátis sem dono vale só no aparelho ativado; sub-dispositivos
    # extras liberam após a ativação paga (conversão mensal).
    try:
        parent_meta = db.execute(
            "SELECT category FROM client_meta WHERE code=?",
            (parent_code,)).fetchone()
    except Exception:
        parent_meta = None
    if parent_meta and parent_meta[0] == 'free_trial':
        raise Problem(
            403,
            'O teste grátis vale neste aparelho. Sub-dispositivos liberam '
            'após a ativação do plano mensal.',
            'free_trial_no_sub_devices')
    existing = by_mac(db, mac)
    if existing and existing['parent_code'] != parent_code:
        raise Problem(409, 'Este aparelho já está vinculado a outro cliente.',
                      'sub_device_other_client')
    if existing and existing['blocked']:
        raise Problem(403, 'Este sub-dispositivo foi bloqueado no painel.',
                      'sub_device_blocked')
    if not existing and count_active(db, parent_code) >= MAX_SUB_DEVICES:
        raise Problem(
            403,
            f'Limite de {MAX_SUB_DEVICES} sub-dispositivos atingido para '
            'este cliente. Remova um sub-dispositivo no painel para '
            'vincular outro aparelho.',
            'sub_device_limit')
    token = secrets.token_urlsafe(32)
    if existing:
        db.execute(
            """UPDATE sub_devices SET tokenhash=?,last_seen_at=?,
                 last_login_at=?,issued_logout_at=?,auth_kind=?,
                 auth_generation=?,
                 platform=COALESCE(?,platform),
                 app_version=COALESCE(?,app_version),
                 name=CASE WHEN ?<>'' THEN ? ELSE name END
               WHERE id=?""",
            (_hash(token), now, now, issued_logout_at, auth_kind or '',
             auth_generation or '', platform,
             app_version, clean_name(name), clean_name(name), existing['id']))
        sub_id = existing['id']
    else:
        sub_id = secrets.token_hex(8)
        slot = count_active(db, parent_code) + 1
        db.execute(
            """INSERT INTO sub_devices(id,parent_code,mac,name,platform,
                 app_version,tokenhash,issued_logout_at,auth_kind,
                 auth_generation,created_at,last_seen_at,last_login_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sub_id, parent_code, mac,
             clean_name(name, f'Sub-dispositivo {slot}'), platform,
             app_version, _hash(token), issued_logout_at, auth_kind or '',
             auth_generation or '', now, now, now))
    row = db.execute('SELECT * FROM sub_devices WHERE id=?',
                     (sub_id,)).fetchone()
    return row, token


def touch(db, sub_id, now, *, platform=None, app_version=None):
    db.execute(
        """UPDATE sub_devices SET last_seen_at=?,
             platform=COALESCE(?,platform),
             app_version=COALESCE(?,app_version)
           WHERE id=? AND revoked_at IS NULL""",
        (now, platform, app_version, sub_id))


def set_profile(db, sub_id, profile_id, profile_name=None,
                profile_avatar=None):
    """Registra o perfil em uso no sub (para o card do painel)."""
    if profile_id is not None and not (
            isinstance(profile_id, str) and _PROFILE_RE.fullmatch(profile_id)):
        raise Problem(400, 'Perfil inválido.')
    name = clean_name(profile_name, '') or None
    avatar = profile_avatar if type(profile_avatar) is int and \
        0 <= profile_avatar <= 31 else None
    db.execute(
        """UPDATE sub_devices SET profile_id=?,profile_name=?,
             profile_avatar=? WHERE id=? AND revoked_at IS NULL""",
        (profile_id, name, avatar, sub_id))


def rename(db, parent_code, sub_id, name):
    row = by_id(db, parent_code, sub_id)
    if not row or row['revoked_at'] is not None:
        raise Problem(404, 'Sub-dispositivo não encontrado.')
    cleaned = clean_name(name)
    if not cleaned:
        raise Problem(400, 'Informe um nome de 1 a 60 caracteres.')
    db.execute('UPDATE sub_devices SET name=? WHERE id=?', (cleaned, sub_id))
    return by_id(db, parent_code, sub_id)


def set_blocked(db, parent_code, sub_id, blocked, now):
    row = by_id(db, parent_code, sub_id)
    if not row or row['revoked_at'] is not None:
        raise Problem(404, 'Sub-dispositivo não encontrado.')
    # Bloquear rotaciona o token: a sessão atual cai na hora e um
    # desbloqueio futuro exige login novo no aparelho.
    db.execute(
        'UPDATE sub_devices SET blocked=?,tokenhash=? WHERE id=?',
        (1 if blocked else 0, _hash(secrets.token_urlsafe(32)), sub_id))
    return by_id(db, parent_code, sub_id)


def revoke(db, parent_code, sub_id, now):
    row = by_id(db, parent_code, sub_id)
    if not row:
        raise Problem(404, 'Sub-dispositivo não encontrado.')
    if row['revoked_at'] is None:
        db.execute(
            """UPDATE sub_devices SET revoked_at=?,tokenhash=?
               WHERE id=?""",
            (now, _hash(secrets.token_urlsafe(32)), sub_id))
    return by_id(db, parent_code, sub_id)


def revoke_sessions(db, parent_code, kinds):
    """Rotaciona o token dos subs ativos cuja sessão veio de ``kinds``.

    Usado ao trocar/desativar/remover o login novo: quem entrou com a
    credencial antiga cai na hora; sessão tradicional legítima só cai
    se 'traditional' estiver em ``kinds`` (modo somente-novo). Retorna
    os ids derrubados. Habilitar de novo não ressuscita token antigo
    porque o hash já foi rotacionado.
    """
    kinds=tuple(kinds)
    if not kinds:
        return []
    marks=','.join('?' for _ in kinds)
    rows=db.execute(
        "SELECT id FROM sub_devices WHERE parent_code=? "
        "AND revoked_at IS NULL AND auth_kind IN ("+marks+")",
        (parent_code,)+kinds).fetchall()
    for row in rows:
        db.execute("UPDATE sub_devices SET tokenhash=?,auth_kind='',"
                   "auth_generation='' WHERE id=?",
                   (_hash(secrets.token_urlsafe(32)), row['id']))
    return [row['id'] for row in rows]


def public(row, *, presence=None, now=None):
    """Visão do painel/app: nunca inclui tokenhash."""
    item = {
        'id': row['id'],
        'name': row['name'],
        'mac': row['mac'],
        'platform': row['platform'],
        'app_version': row['app_version'],
        'blocked': bool(row['blocked']),
        'revoked': row['revoked_at'] is not None,
        'profile': ({'id': row['profile_id'], 'name': row['profile_name'],
                     'avatar': row['profile_avatar']}
                    if row['profile_id'] else None),
        'created_at': row['created_at'],
        'last_seen_at': row['last_seen_at'] or None,
        'last_login_at': row['last_login_at'] or None,
        'online': False,
        'watching': None,
    }
    if presence is not None:
        item['online'] = bool(presence.get('online'))
        item['watching'] = presence.get('watching')
        if presence.get('profile') and not item['profile']:
            item['profile'] = {'id': presence['profile'], 'name': None,
                               'avatar': None}
        item['last_activity_at'] = presence.get('last_activity_at')
    return item

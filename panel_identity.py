"""Identidade de login do painel: e-mail OU usuário, e-mail opcional.

Regras (pedido do Kauan):
- login do painel aceita e-mail ou nome de usuário;
- senha do painel com mínimo de 8 caracteres (contas existentes não são
  invalidadas: a regra vale ao criar/trocar/redefinir);
- e-mail opcional na criação de Master/Revenda — o usuário é o
  identificador garantido, único em toda a hierarquia (Administrador +
  Masters + Revendas), sem diferenciar maiúsculas;
- e-mail, quando informado, continua único;
- contas existentes migram sem quebrar: ganham usuário derivado do e-mail
  (parte local saneada, com sufixo se colidir) e seguem entrando pelo
  e-mail de sempre.

Recuperação sem e-mail: quem criou a conta (Administrador ou revenda
superior direta) redefine a senha no painel (ação existente, auditada);
não há fluxo de "esqueci a senha" por e-mail para conta sem e-mail.
"""
import re
import unicodedata

PASSWORD_MIN = 8
PASSWORD_MAX = 256
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")
_EMAIL = re.compile(r"[^\s@<>]+@[^\s@<>.]+(?:\.[^\s@<>.]+)+")


def valid_password(password):
    return isinstance(password, str) and PASSWORD_MIN <= len(password) <= PASSWORD_MAX


def password_error():
    return f"Senha deve ter de {PASSWORD_MIN} a {PASSWORD_MAX} caracteres"


def normalize_email(value):
    """E-mail opcional: ''/None -> None; inválido -> ValueError."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("E-mail inválido")
    email = value.strip().lower()
    if not email:
        return None
    if len(email) > 254 or not _EMAIL.fullmatch(email):
        raise ValueError("E-mail inválido")
    return email


def normalize_username(value):
    """Usuário opcional na entrada: ''/None -> None; inválido -> ValueError."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Usuário inválido")
    username = value.strip().lower()
    if not username:
        return None
    if not _USERNAME.fullmatch(username):
        raise ValueError(
            "Usuário deve ter de 3 a 32 caracteres (letras, números, ponto, "
            "hífen ou sublinhado), começando por letra ou número")
    return username


def derive_username(seed):
    """Deriva um usuário válido de nome/e-mail; nunca devolve vazio."""
    text = unicodedata.normalize("NFKD", str(seed or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = text.split("@")[0]
    text = re.sub(r"[^a-z0-9._-]+", "-", text).strip("._-")
    text = re.sub(r"[-._]{2,}", "-", text)[:32].strip("._-")
    if len(text) < 3:
        text = (text + "conta")[:32]
    return text


def _taken(db, username, email, exclude_group=None, exclude_admin=False):
    """True se usuário/e-mail já pertence a outra conta da hierarquia."""
    if username:
        if not exclude_admin and db.execute(
                "SELECT 1 FROM admin_identity WHERE username=? COLLATE NOCASE",
                (username,)).fetchone():
            return "Usuário já utilizado"
        row = db.execute(
            "SELECT group_id FROM reseller_accounts WHERE username=? COLLATE NOCASE",
            (username,)).fetchone()
        if row and row[0] != exclude_group:
            return "Usuário já utilizado"
    if email:
        if not exclude_admin and db.execute(
                "SELECT 1 FROM admin_identity WHERE email=? COLLATE NOCASE",
                (email,)).fetchone():
            return "E-mail já utilizado"
        row = db.execute(
            "SELECT group_id FROM reseller_accounts WHERE email=? COLLATE NOCASE",
            (email,)).fetchone()
        if row and row[0] != exclude_group:
            return "E-mail já utilizado"
    return None


def ensure_available(db, username, email, exclude_group=None, exclude_admin=False):
    problem = _taken(db, username, email, exclude_group, exclude_admin)
    if problem:
        raise ValueError(problem)


def unique_username(db, seed, exclude_group=None, exclude_admin=False):
    base = derive_username(seed)
    candidate, suffix = base, 2
    while _taken(db, candidate, None, exclude_group, exclude_admin):
        tail = f"-{suffix}"
        candidate = base[:32 - len(tail)].rstrip("._-") + tail
        suffix += 1
    return candidate


def resolve_creation(db, name, username, email, exclude_group=None):
    """Valida criação/edição: devolve (username, email|None) prontos."""
    email = normalize_email(email)
    username = normalize_username(username)
    if username is None:
        username = unique_username(db, email or name, exclude_group)
    ensure_available(db, username, email, exclude_group)
    return username, email


def migrate(db):
    """Idempotente: coluna username + e-mail anulável + backfill.

    Roda no boot (schema) sem manutenção pesada: só toca nas tabelas de
    conta do painel, que são pequenas.
    """
    admin_cols = {row[1] for row in db.execute("PRAGMA table_info(admin_identity)")}
    if admin_cols and "username" not in admin_cols:
        db.execute("ALTER TABLE admin_identity ADD COLUMN username TEXT")
    cols = {row[1]: row for row in db.execute("PRAGMA table_info(reseller_accounts)")}
    if cols and ("username" not in cols or cols["email"][3]):
        # email era NOT NULL UNIQUE: reconstrói anulável + username único.
        # Nenhuma tabela referencia reseller_accounts por FK.
        db.execute("""CREATE TABLE reseller_accounts_new(
            id INTEGER PRIMARY KEY,
            group_id INTEGER NOT NULL UNIQUE REFERENCES client_groups(id),
            email TEXT UNIQUE COLLATE NOCASE,
            username TEXT UNIQUE COLLATE NOCASE,
            salt TEXT NOT NULL, password_hash TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            generation INTEGER NOT NULL DEFAULT 1)""")
        has_username = "username" in cols
        db.execute(
            "INSERT INTO reseller_accounts_new(id,group_id,email,username,salt,"
            "password_hash,enabled,generation) SELECT id,group_id,"
            "NULLIF(email,'')," + ("username" if has_username else "NULL") +
            ",salt,password_hash,enabled,generation FROM reseller_accounts")
        db.execute("DROP TABLE reseller_accounts")
        db.execute("ALTER TABLE reseller_accounts_new RENAME TO reseller_accounts")
    # Pedidos de cadastro: e-mail opcional + usuário, mesmo desenho.
    req = {row[1]: row for row in db.execute("PRAGMA table_info(reseller_requests)")}
    if req and ("username" not in req or req["email"][3]):
        db.execute("""CREATE TABLE reseller_requests_new(
            id INTEGER PRIMARY KEY, parent_id INTEGER, name TEXT NOT NULL,
            email TEXT COLLATE NOCASE, username TEXT COLLATE NOCASE,
            phone TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL,
            annual INTEGER NOT NULL, monthly INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending'
                CHECK(state IN ('pending','approved','rejected')),
            decided_at INTEGER, decided_by TEXT, group_id INTEGER)""")
        has_username = "username" in req
        db.execute(
            "INSERT INTO reseller_requests_new SELECT id,parent_id,name,"
            "NULLIF(email,'')," + ("username" if has_username else "NULL") +
            ",phone,salt,password_hash,annual,monthly,created_at,state,"
            "decided_at,decided_by,group_id FROM reseller_requests")
        db.execute("DROP TABLE reseller_requests")
        db.execute("ALTER TABLE reseller_requests_new RENAME TO reseller_requests")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS reseller_pending_email "
                   "ON reseller_requests(email) WHERE state='pending' AND email IS NOT NULL")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS reseller_pending_username "
                   "ON reseller_requests(username) WHERE state='pending' AND username IS NOT NULL")
        db.execute("CREATE INDEX IF NOT EXISTS reseller_request_scope "
                   "ON reseller_requests(parent_id,state,id)")
    # Backfill: Administrador primeiro, depois revendas por id (estável).
    admin = db.execute(
        "SELECT email,username FROM admin_identity WHERE singleton=1").fetchone()
    if admin and not admin[1]:
        db.execute("UPDATE admin_identity SET username=? WHERE singleton=1",
                   (unique_username(db, admin[0] or "admin", exclude_admin=True),))
    for row in db.execute(
            "SELECT id,email FROM reseller_accounts WHERE username IS NULL "
            "OR username='' ORDER BY id").fetchall():
        db.execute("UPDATE reseller_accounts SET username=? WHERE id=?",
                   (unique_username(db, row[1] or f"revenda{row[0]}"), row[0]))

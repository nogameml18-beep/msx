"""Denúncias de direitos autorais e handoff da ativação da TV.

Denúncias ficam gravadas somente para leitura do Administrador no painel;
nenhum dado do formulário é exposto publicamente. O handoff guarda, selado
pelo cofre de fontes, a sessão de sub-dispositivo criada pela ativação
pública até a TV buscá-la no próximo status autenticado pelo token antigo.
Migrações são idempotentes e leves para não travar o boot.
"""
import re
import secrets

REPORT_STATUSES = ("received", "reviewing", "action_taken", "rejected")
HANDOFF_TTL = 900

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def migrate(c):
    c.execute(
        """CREATE TABLE IF NOT EXISTS copyright_reports(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            protocol TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            contact TEXT NOT NULL,
            rights_holder TEXT NOT NULL,
            source TEXT NOT NULL,
            work TEXT NOT NULL,
            process_ref TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'received'
                CHECK(status IN ('received','reviewing','action_taken','rejected')),
            ip_hash TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )"""
    )
    c.execute(
        "CREATE INDEX IF NOT EXISTS copyright_reports_status "
        "ON copyright_reports(status,id)"
    )
    c.execute(
        """CREATE TABLE IF NOT EXISTS tv_activation_handoffs(
            id TEXT PRIMARY KEY,
            device TEXT NOT NULL UNIQUE,
            sealed TEXT NOT NULL,
            parent_code TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            created_at INTEGER NOT NULL
        )"""
    )
    c.execute(
        """CREATE TRIGGER IF NOT EXISTS wv_tv_handoff_device_removed
            AFTER DELETE ON devices BEGIN
            DELETE FROM tv_activation_handoffs WHERE device=OLD.code;
            END"""
    )


def _clean(value, limit, label, required=True):
    if not isinstance(value, str):
        raise ValueError(label + " inválido")
    value = _CONTROL.sub("", value).strip()
    if required and not value:
        raise ValueError("Informe " + label.lower())
    if len(value) > limit:
        raise ValueError(label + " muito longo")
    return value


def validate_report(data):
    """Valida o formulário público; retorna dict pronto para gravar."""
    if not isinstance(data, dict):
        raise ValueError("Dados inválidos")
    if data.get("website"):
        # Honeypot preenchido: robô. O chamador responde sucesso genérico
        # sem gravar nada.
        return None
    if data.get("declaration") is not True:
        raise ValueError("Confirme a declaração de boa-fé")
    report = {
        "name": _clean(data.get("name"), 120, "Nome"),
        "contact": _clean(data.get("contact"), 254, "E-mail para contato"),
        "rights_holder": _clean(data.get("rights_holder"), 160,
                                "Titular dos direitos"),
        "source": _clean(data.get("source"), 500,
                         "Fonte ou identificador denunciado"),
        "work": _clean(data.get("work"), 300, "Obra ou conteúdo afetado"),
        "process_ref": _clean(data.get("process"), 300,
                              "Processo ou decisão", required=False),
        "description": _clean(data.get("description"), 4000, "Descrição"),
    }
    if not _EMAIL.fullmatch(report["contact"]):
        raise ValueError("Informe um e-mail válido para contato")
    if len(report["description"]) < 20:
        raise ValueError("Descreva a denúncia com um pouco mais de detalhe")
    return report


def create_report(c, report, ip_hash, now):
    protocol = "WV-" + secrets.token_hex(4).upper()
    cur = c.execute(
        """INSERT INTO copyright_reports(
            protocol,name,contact,rights_holder,source,work,process_ref,
            description,status,ip_hash,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,'received',?,?,?)""",
        (protocol, report["name"], report["contact"],
         report["rights_holder"], report["source"], report["work"],
         report["process_ref"], report["description"], ip_hash, now, now),
    )
    return cur.lastrowid, protocol


def list_reports(c, limit=100):
    rows = c.execute(
        """SELECT id,protocol,name,contact,rights_holder,source,work,
            process_ref,description,status,created_at,updated_at
            FROM copyright_reports ORDER BY id DESC LIMIT ?""",
        (max(1, min(int(limit), 200)),),
    ).fetchall()
    return [dict(row) for row in rows]


def update_report_status(c, report_id, status, now):
    if status not in REPORT_STATUSES:
        raise ValueError("Status inválido")
    if type(report_id) is not int or report_id <= 0:
        raise ValueError("Denúncia inválida")
    cur = c.execute(
        "UPDATE copyright_reports SET status=?,updated_at=? WHERE id=?",
        (status, now, report_id),
    )
    if not cur.rowcount:
        raise ValueError("Denúncia não encontrada")
    row = c.execute(
        "SELECT protocol,status FROM copyright_reports WHERE id=?",
        (report_id,),
    ).fetchone()
    return dict(row)


def store_handoff(c, device, sealed, parent_code, now, handoff_id=None):
    """Um handoff vivo por TV; o novo substitui o anterior."""
    handoff_id = handoff_id or secrets.token_hex(16)
    c.execute("DELETE FROM tv_activation_handoffs WHERE device=? OR expires_at<=?",
              (device, now))
    c.execute(
        """INSERT INTO tv_activation_handoffs(
            id,device,sealed,parent_code,expires_at,created_at)
            VALUES (?,?,?,?,?,?)""",
        (handoff_id, device, sealed, parent_code, now + HANDOFF_TTL, now),
    )
    return handoff_id


def consume_handoff(c, device, now):
    """Uso único: lê e apaga na mesma transação do chamador."""
    c.execute("DELETE FROM tv_activation_handoffs WHERE expires_at<=?", (now,))
    row = c.execute(
        "SELECT id,sealed,parent_code FROM tv_activation_handoffs WHERE device=?",
        (device,),
    ).fetchone()
    if not row:
        return None
    c.execute("DELETE FROM tv_activation_handoffs WHERE id=?", (row["id"],))
    return dict(row)

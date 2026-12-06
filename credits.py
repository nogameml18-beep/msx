"""Credit ledger for reseller wallets. All writes require an IMMEDIATE transaction."""
import sqlite3
import re

MAX_BALANCE = 1_000_000_000

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS reseller_credit_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL REFERENCES client_groups(id),
        request_id TEXT NOT NULL UNIQUE,
        delta INTEGER NOT NULL CHECK(delta != 0),
        balance_after INTEGER NOT NULL CHECK(balance_after >= 0),
        reason TEXT NOT NULL,
        actor TEXT NOT NULL,
        created_at INTEGER NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS credit_group_id ON reseller_credit_ledger(group_id,id)")

def balance(db, group):
    row = db.execute("SELECT balance_after FROM reseller_credit_ledger WHERE group_id=? ORDER BY id DESC LIMIT 1", (group,)).fetchone()
    return row[0] if row else 0

def adjust(db, data, actor, now):
    group, delta, request = data.get("group_id"), data.get("delta"), data.get("request_id")
    reason = data.get("reason")
    if type(group) is not int or group <= 0 or group > 2**63-1:
        raise ValueError("Revenda inválida")
    if type(delta) is not int or not 0 < abs(delta) <= MAX_BALANCE:
        raise ValueError("Informe uma quantidade inteira de créditos válida")
    if not isinstance(request, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,100}", request):
        raise ValueError("Identificador da operação inválido")
    if not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 250:
        raise ValueError("Informe uma justificativa de 3 a 250 caracteres")
    reason = reason.strip()
    prior = db.execute("SELECT * FROM reseller_credit_ledger WHERE request_id=?", (request,)).fetchone()
    if prior:
        if (prior["group_id"], prior["delta"], prior["reason"], prior["actor"]) != (group, delta, reason, actor):
            raise ValueError("Identificador já utilizado em outra operação")
        return {"ok": True, "id": prior["id"], "balance": balance(db, group), "replayed": True}
    account = db.execute("SELECT enabled FROM reseller_accounts WHERE group_id=?", (group,)).fetchone()
    if not account:
        raise ValueError("Conta de revenda não encontrada")
    if delta > 0 and not account["enabled"]:
        raise ValueError("Revenda suspensa")
    after = balance(db, group) + delta
    if not 0 <= after <= MAX_BALANCE:
        raise ValueError("Saldo insuficiente ou limite excedido")
    cur = db.execute("""INSERT INTO reseller_credit_ledger
        (group_id,request_id,delta,balance_after,reason,actor,created_at) VALUES (?,?,?,?,?,?,?)""",
        (group, request, delta, after, reason, actor, now))
    return {"ok": True, "id": cur.lastrowid, "balance": after, "replayed": False}

def snapshot(db, group=None):
    wallets = [dict(row) for row in db.execute("""SELECT a.group_id,g.name,a.enabled,
        COALESCE((SELECT l.balance_after FROM reseller_credit_ledger l
        WHERE l.group_id=a.group_id ORDER BY l.id DESC LIMIT 1),0) AS balance
        FROM reseller_accounts a JOIN client_groups g ON g.id=a.group_id
        WHERE (? IS NULL OR a.group_id=?) ORDER BY g.name COLLATE NOCASE""",(group,group))]
    entries = [dict(row) for row in db.execute("""SELECT l.id,l.group_id,g.name,l.delta,l.balance_after,l.reason,l.created_at
        FROM reseller_credit_ledger l JOIN client_groups g ON g.id=l.group_id
        WHERE (? IS NULL OR l.group_id=?) ORDER BY l.id DESC LIMIT 100""",(group,group))]
    return {"wallets":wallets,"entries":entries}

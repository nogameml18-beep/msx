"""Credit ledger for reseller wallets. All writes require an IMMEDIATE transaction."""
import sqlite3
import re
import hashlib
import json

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
    db.execute("""CREATE TABLE IF NOT EXISTS annual_credit_operations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
        fingerprint TEXT NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL,
        group_id INTEGER NOT NULL, delta INTEGER NOT NULL, root_after INTEGER NOT NULL,
        reason TEXT NOT NULL, created_at INTEGER NOT NULL, result TEXT NOT NULL)""")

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

def root_balance(db):
    row=db.execute("SELECT root_after FROM annual_credit_operations ORDER BY id DESC LIMIT 1").fetchone()
    return row[0] if row else 0

def operation(db, data, actor, now, reseller_group=None):
    """One atomic operation; caller must hold BEGIN IMMEDIATE."""
    kind=data.get("action")
    group=data.get("group_id",0)
    qty=data.get("quantity")
    request=data.get("request_id")
    reason=data.get("reason","")
    code=data.get("code","")
    if not isinstance(request,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,100}",request):
        raise ValueError("Identificador inválido")
    if type(group) is not int or not 0<=group<=2**63-1:
        raise ValueError("Revenda inválida")
    if not isinstance(reason,str) or not 3<=len(reason.strip())<=250:
        raise ValueError("Informe uma justificativa")
    reason=reason.strip()
    if kind=="annual":
        if reseller_group is None or group!=reseller_group:
            raise ValueError("Cliente não autorizado")
        if not isinstance(code,str) or not re.fullmatch(r"[0-9A-F]{10}",code):
            raise ValueError("Dispositivo inválido")
        qty=1
    elif reseller_group is not None:
        raise ValueError("Operação exclusiva do administrador")
    elif kind not in ("fund","transfer","collect") or type(qty) is not int or not 1<=qty<=MAX_BALANCE:
        raise ValueError("Operação ou quantidade inválida")
    if kind=="fund" and group!=0 or kind!="fund" and group==0:
        raise ValueError("Carteira inválida")
    fingerprint=json.dumps([kind,group,qty,reason,code,actor],ensure_ascii=False,separators=(",",":"))
    previous=db.execute("SELECT fingerprint,result FROM annual_credit_operations WHERE request_id=?",(request,)).fetchone()
    if previous:
        if previous["fingerprint"]!=fingerprint:raise ValueError("Identificador já utilizado em outra operação")
        return dict(json.loads(previous["result"]),replayed=True)
    root=root_balance(db)
    key="annual-"+hashlib.sha256(request.encode()).hexdigest()
    if kind=="fund":
        root+=qty
        if root>MAX_BALANCE:raise ValueError("Limite excedido")
        result={"balance":root}
        delta=qty
    elif kind in ("transfer","collect"):
        delta=qty if kind=="transfer" else -qty
        root-=delta
        if not 0<=root<=MAX_BALANCE:raise ValueError("Saldo principal insuficiente ou limite excedido")
        result=adjust(db,dict(group_id=group,delta=delta,request_id=key,reason=reason),actor,now)
    else:
        row=db.execute("""SELECT d.expires,d.blocked,m.archived,m.group_id FROM devices d
            JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
        if not row or row["group_id"]!=group:raise ValueError("Cliente não autorizado")
        if row["blocked"] or row["archived"]:raise ValueError("Cliente bloqueado ou arquivado")
        delta=-1
        result=adjust(db,dict(group_id=group,delta=delta,request_id=key,reason="Licença anual: "+code),actor,now)
        expires=max(now,row["expires"])+365*86400
        db.execute("UPDATE devices SET expires=? WHERE code=?",(expires,code))
        db.execute("UPDATE client_meta SET category='annual' WHERE code=?",(code,))
        result["expires"]=expires
    result.update(ok=True,replayed=False)
    if reseller_group is None:result["root_balance"]=root
    db.execute("""INSERT INTO annual_credit_operations(request_id,fingerprint,actor,kind,group_id,delta,root_after,reason,created_at,result)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",(request,fingerprint,actor,kind,group,delta,root,reason,now,json.dumps(result)))
    return result

def principal_history(db):
    return [dict(row) for row in db.execute("""SELECT kind,group_id,delta,root_after,reason,created_at
        FROM annual_credit_operations WHERE kind!='annual' ORDER BY id DESC LIMIT 100""")]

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

    db.execute("""CREATE TABLE IF NOT EXISTS reseller_parents (
        group_id INTEGER PRIMARY KEY REFERENCES client_groups(id),
        parent_id INTEGER NOT NULL REFERENCES client_groups(id),
        CHECK(group_id!=parent_id))""")
    db.execute("CREATE INDEX IF NOT EXISTS reseller_parent_idx ON reseller_parents(parent_id)")
    db.execute("""CREATE TABLE IF NOT EXISTS reseller_profiles (
        group_id INTEGER PRIMARY KEY, phone TEXT NOT NULL DEFAULT '', created_at INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS reseller_audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL,
        actor TEXT NOT NULL, action TEXT NOT NULL, created_at INTEGER NOT NULL)""")

def parent_of(db, group):
    row=db.execute("SELECT parent_id FROM reseller_parents WHERE group_id=?",(group,)).fetchone()
    return row[0] if row else None

def network(db, group=None):
    rows=db.execute("""SELECT a.group_id,g.name,a.email,a.enabled,p.parent_id,
        COALESCE((SELECT balance_after FROM reseller_credit_ledger l WHERE l.group_id=a.group_id ORDER BY l.id DESC LIMIT 1),0) AS balance
        FROM reseller_accounts a JOIN client_groups g ON g.id=a.group_id
        LEFT JOIN reseller_parents p ON p.group_id=a.group_id ORDER BY g.name COLLATE NOCASE""").fetchall()
    if group is None:return [dict(r) for r in rows]
    children={}
    for row in rows:children.setdefault(row["parent_id"],[]).append(row)
    result=[];seen={group};stack=list(reversed(children.get(group,[])))
    while stack:
        row=stack.pop();key=row["group_id"]
        if key in seen:continue
        seen.add(key);result.append(dict(row));stack.extend(reversed(children.get(key,[])))
    return result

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

def operation(db, data, actor, now, reseller_group=None):
    """Atomic movement. Root issues unlimited credits; finite wallets conserve credits."""
    kind=data.get("action")
    group=data.get("group_id",0)
    qty=data.get("quantity")
    request=data.get("request_id")
    reason=data.get("reason","")
    code=data.get("code","")
    if not isinstance(request,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,100}",request):
        raise ValueError("Identificador inválido")
    if type(group) is not int or not 1<=group<=2**63-1:
        raise ValueError("Revenda inválida")
    if not isinstance(reason,str) or not 3<=len(reason.strip())<=250:
        raise ValueError("Informe uma justificativa")
    reason=reason.strip()
    if kind=="annual":
        if reseller_group is None or group!=reseller_group:raise ValueError("Cliente não autorizado")
        if not isinstance(code,str) or not re.fullmatch(r"[0-9A-F]{10}",code):raise ValueError("Dispositivo inválido")
        qty=1
    elif kind in ("transfer","collect"):
        if type(qty) is not int or not 1<=qty<=MAX_BALANCE:raise ValueError("Quantidade inválida")
        if reseller_group is not None and parent_of(db,group)!=reseller_group:
            raise PermissionError("Somente sub-revendas diretas")
    else:raise ValueError("Operação inválida")
    fingerprint=json.dumps([kind,group,qty,reason,code,actor],ensure_ascii=False,separators=(",",":"))
    previous=db.execute("SELECT fingerprint,result FROM annual_credit_operations WHERE request_id=?",(request,)).fetchone()
    if previous:
        if previous["fingerprint"]!=fingerprint:raise ValueError("Identificador já utilizado em outra operação")
        result=json.loads(previous["result"])
        result.pop("root_balance",None)
        if reseller_group is None:result["unlimited"]=True
        return dict(result,replayed=True)
    key="annual-"+hashlib.sha256(request.encode()).hexdigest()
    if kind in ("transfer","collect"):
        delta=qty if kind=="transfer" else -qty
        # Both entries share a transaction; a failure rolls back the pair.
        if reseller_group is not None:
            adjust(db,dict(group_id=reseller_group,delta=-delta,request_id=key+"-parent",reason=reason),actor,now)
        result=adjust(db,dict(group_id=group,delta=delta,request_id=key,reason=reason),actor,now)
        if reseller_group is not None:result["own_balance"]=balance(db,reseller_group)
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
    if reseller_group is None:result["unlimited"]=True
    db.execute("""INSERT INTO annual_credit_operations(request_id,fingerprint,actor,kind,group_id,delta,root_after,reason,created_at,result)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",(request,fingerprint,actor,kind,group,delta,0,reason,now,json.dumps(result)))
    return result

def principal_history(db):
    return [dict(row) for row in db.execute("""SELECT kind,group_id,delta,reason,created_at
        FROM annual_credit_operations WHERE actor LIKE 'admin:%' AND kind IN ('transfer','collect') ORDER BY id DESC LIMIT 100""")]

def can_manage(db, target, viewer):
    return viewer is None or parent_of(db,target)==viewer

def detail(db, target, viewer, now):
    rows=network(db,viewer)
    row=next((r for r in rows if r["group_id"]==target),None)
    if not row:raise PermissionError("Revenda não autorizada")
    allowed=can_manage(db,target,viewer)
    profile=db.execute("SELECT phone,created_at FROM reseller_profiles WHERE group_id=?",(target,)).fetchone()
    parent=db.execute("SELECT name FROM client_groups WHERE id=?",(row["parent_id"],)).fetchone()
    own=network(db,target)
    counts=dict(db.execute("""SELECT COUNT(*) AS total,
        COALESCE(SUM(CASE WHEN d.expires>? AND d.blocked=0 AND m.archived=0 THEN 1 ELSE 0 END),0) AS active,
        COALESCE(SUM(CASE WHEN d.expires>? AND d.blocked=0 AND m.archived=0 AND m.category='annual' THEN 1 ELSE 0 END),0) AS annual,
        COALESCE(SUM(CASE WHEN d.expires>? AND d.blocked=0 AND m.archived=0 AND m.category='provider' THEN 1 ELSE 0 END),0) AS provider
        FROM devices d JOIN client_meta m ON m.code=d.code WHERE m.group_id=?""",(now,now,now,target)).fetchone())
    clients=[]; history=[]; entries=[]
    if allowed:
        clients=[dict(r) for r in db.execute("""SELECT d.code,d.name,d.expires,d.blocked,m.category,m.archived
            FROM devices d JOIN client_meta m ON m.code=d.code WHERE m.group_id=? ORDER BY d.seen DESC LIMIT 200""",(target,))]
        entries=snapshot(db,target)["entries"]
        history=[dict(r) for r in db.execute("SELECT action,created_at FROM reseller_audit WHERE group_id=? ORDER BY id DESC LIMIT 100",(target,))]
    return dict(row,phone=profile["phone"] if profile and allowed else "",
        created_at=profile["created_at"] if profile else None,parent_name=parent["name"] if parent else "WhoVision",
        counts=counts,children=own,can_manage=allowed,clients=clients,entries=entries,history=history,
        source_balance=balance(db,viewer) if viewer is not None else None,unlimited=viewer is None)

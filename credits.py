"""Credit ledger for reseller wallets. All writes require an IMMEDIATE transaction."""
import sqlite3
import re
import hashlib
import json
import ipaddress
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
from provider_registry import base_url

MAX_BALANCE = 1_000_000_000

def _history_columns(db, table, columns):
    # Table/column identifiers here are fixed migration constants, never user input.
    existing={row[1] for row in db.execute("PRAGMA table_info("+table+")")}
    for name, definition in columns:
        if name not in existing:
            db.execute("ALTER TABLE "+table+" ADD COLUMN "+name+" "+definition)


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
    db.execute("""CREATE TABLE IF NOT EXISTS admin_annual_events (
        id INTEGER PRIMARY KEY,group_id INTEGER,code TEXT NOT NULL,created_at INTEGER NOT NULL)""")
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
    _history_columns(db,"reseller_profiles",(("brand_name","TEXT NOT NULL DEFAULT ''"),("note","TEXT NOT NULL DEFAULT ''")))
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reseller_accounts'").fetchone():
        _history_columns(db,"reseller_accounts",(("username","TEXT"),))
    db.execute("""CREATE TABLE IF NOT EXISTS reseller_audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL,
        actor TEXT NOT NULL, action TEXT NOT NULL, created_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS reseller_tombstones (
        group_id INTEGER PRIMARY KEY, name TEXT NOT NULL, username TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '', hierarchy_label TEXT NOT NULL, parent_id INTEGER,
        actor TEXT NOT NULL, mode TEXT NOT NULL, impact TEXT NOT NULL, created_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS reseller_provider (
        group_id INTEGER PRIMARY KEY, alias TEXT NOT NULL DEFAULT '')""")
    db.execute("""CREATE TABLE IF NOT EXISTS reseller_dns (
        id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL,
        url TEXT NOT NULL,label TEXT NOT NULL,position INTEGER NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1,UNIQUE(group_id,url))""")
    db.execute("CREATE INDEX IF NOT EXISTS reseller_dns_scope ON reseller_dns(group_id,position,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS monthly_access (
        group_id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))""")
    db.execute("""CREATE TABLE IF NOT EXISTS monthly_operations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,request_id TEXT NOT NULL UNIQUE,
        fingerprint TEXT NOT NULL,group_id INTEGER,code TEXT NOT NULL,actor TEXT NOT NULL,
        previous_expires INTEGER NOT NULL,expires INTEGER NOT NULL,created_at INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS monthly_scope ON monthly_operations(group_id,id)")
    # Monthly prepaid credit is exactly 30 integer days, isolated from annual credits.
    db.execute("""CREATE TABLE IF NOT EXISTS monthly_day_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,group_id INTEGER REFERENCES client_groups(id),
        request_id TEXT NOT NULL UNIQUE,fingerprint TEXT NOT NULL,event_type TEXT NOT NULL
        CHECK(event_type IN ('monthly_credit_add','monthly_credit_renewal','monthly_expiry_adjust')),
        delta_days INTEGER NOT NULL CHECK(typeof(delta_days)='integer'),
        balance_after_days INTEGER CHECK(balance_after_days IS NULL OR
            (typeof(balance_after_days)='integer' AND balance_after_days>=0)),
        code TEXT,customer_name TEXT,old_expires INTEGER,new_expires INTEGER,
        added_days INTEGER NOT NULL CHECK(added_days>=0),reason TEXT NOT NULL,
        actor TEXT NOT NULL,created_at INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS monthly_day_scope ON monthly_day_events(group_id,id)")
    db.execute("CREATE INDEX IF NOT EXISTS monthly_day_period ON monthly_day_events(created_at,group_id,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS trial_operations (
        code TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, group_id INTEGER, actor TEXT NOT NULL,
        created_at INTEGER NOT NULL, expires INTEGER NOT NULL)""")
    # Teste grátis com a própria lista: registro operacional SEM dono de
    # painel (sem group_id). Só hashes de MAC/lista para antiabuso; nunca
    # credencial. A conversão paga grava converted_group nesse momento.
    db.execute("""CREATE TABLE IF NOT EXISTS free_trials (
        code TEXT PRIMARY KEY, mac_hash TEXT NOT NULL, list_hash TEXT NOT NULL,
        source TEXT NOT NULL CHECK(source IN ('xtream','m3u')),
        state TEXT NOT NULL DEFAULT 'active'
            CHECK(state IN ('active','expired','converted','purged')),
        started_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
        grace_until INTEGER NOT NULL, converted_group INTEGER,
        converted_at INTEGER)""")
    db.execute("CREATE INDEX IF NOT EXISTS free_trials_list ON free_trials(list_hash)")
    db.execute("CREATE INDEX IF NOT EXISTS free_trials_mac ON free_trials(mac_hash)")
    db.execute("CREATE INDEX IF NOT EXISTS monthly_period ON monthly_operations(created_at,group_id,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS billing_device_usage (
        code TEXT PRIMARY KEY, registered_at INTEGER NOT NULL, first_used_at INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS billing_archive_history (
        code TEXT PRIMARY KEY, archived_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS billing_terms (
        group_id INTEGER PRIMARY KEY, unit_cents INTEGER NOT NULL CHECK(unit_cents BETWEEN 0 AND 100000000),
        basis TEXT NOT NULL CHECK(basis IN ('operations','devices','active_network')), due_day INTEGER NOT NULL CHECK(due_day BETWEEN 1 AND 31),
        updated_at INTEGER NOT NULL)""")
    _terms_sql=db.execute("SELECT sql FROM sqlite_master WHERE name='billing_terms'").fetchone()[0]
    if "'active_network'" not in _terms_sql or "BETWEEN 1 AND 100000000" in _terms_sql :
        db.execute("ALTER TABLE billing_terms RENAME TO billing_terms_old")
        db.execute("""CREATE TABLE billing_terms (
            group_id INTEGER PRIMARY KEY, unit_cents INTEGER NOT NULL CHECK(unit_cents BETWEEN 0 AND 100000000),
            basis TEXT NOT NULL CHECK(basis IN ('operations','devices','active_network')),
            due_day INTEGER NOT NULL CHECK(due_day BETWEEN 1 AND 31),updated_at INTEGER NOT NULL)""")
        db.execute("INSERT INTO billing_terms(group_id,unit_cents,basis,due_day,updated_at) SELECT group_id,unit_cents,basis,due_day,updated_at FROM billing_terms_old")
        db.execute("DROP TABLE billing_terms_old")
    db.execute("""CREATE TABLE IF NOT EXISTS billing_ativos_terms (
        group_id INTEGER PRIMARY KEY, min_cents INTEGER NOT NULL DEFAULT 0 CHECK(min_cents BETWEEN 0 AND 100000000000),
        courtesy INTEGER NOT NULL DEFAULT 0 CHECK(courtesy IN (0,1)), first_due TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS monthly_invoices (
        id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL, period TEXT NOT NULL, basis TEXT NOT NULL,
        quantity INTEGER NOT NULL, unit_cents INTEGER NOT NULL, total_cents INTEGER NOT NULL,
        due_date TEXT NOT NULL, created_at INTEGER NOT NULL, UNIQUE(group_id,period))""")
    db.execute("""CREATE TABLE IF NOT EXISTS invoice_payments (
        id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES monthly_invoices(id),
        request_id TEXT NOT NULL UNIQUE, amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
        method TEXT NOT NULL, reference TEXT NOT NULL, created_at INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS invoice_payment_scope ON invoice_payments(invoice_id,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS invoice_receipt_audit (
        payment_id INTEGER PRIMARY KEY REFERENCES invoice_payments(id),
        receiver_group INTEGER, receiver_name TEXT NOT NULL, recorded_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS reseller_pix (
        owner INTEGER PRIMARY KEY,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        pix_key TEXT NOT NULL,name TEXT NOT NULL,city TEXT NOT NULL,updated_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS pix_confirmation_contacts (
        owner INTEGER PRIMARY KEY,phone TEXT NOT NULL,updated_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS pix_configuration_audit (
        id INTEGER PRIMARY KEY,owner INTEGER NOT NULL,action TEXT NOT NULL,
        previous_mask TEXT,new_mask TEXT,created_at INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS pix_config_audit_owner ON pix_configuration_audit(owner,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS pix_code_issuances (
        txid TEXT PRIMARY KEY,invoice_id INTEGER NOT NULL REFERENCES monthly_invoices(id),
        creditor_owner INTEGER NOT NULL,recipient_name TEXT NOT NULL,key_mask TEXT NOT NULL,
        amount_cents INTEGER NOT NULL CHECK(amount_cents>0),created_at INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS pix_issuance_invoice ON pix_code_issuances(invoice_id,created_at)")
    db.execute("""CREATE TABLE IF NOT EXISTS pix_reconciliations (
        bank_id TEXT PRIMARY KEY,invoice_id INTEGER NOT NULL REFERENCES monthly_invoices(id),
        payment_id INTEGER NOT NULL UNIQUE REFERENCES invoice_payments(id),
        amount_cents INTEGER NOT NULL CHECK(amount_cents>0),confirmed_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS billing_manual_blocks (
        group_id INTEGER PRIMARY KEY REFERENCES client_groups(id),
        reason TEXT NOT NULL, actor TEXT NOT NULL, created_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS billing_automation (
        group_id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), next_due TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS billing_closures (
        group_id INTEGER NOT NULL, period TEXT NOT NULL, due_date TEXT NOT NULL, state TEXT NOT NULL,
        invoice_id INTEGER, captured_at INTEGER NOT NULL, PRIMARY KEY(group_id,period))""")
    db.execute("""CREATE TABLE IF NOT EXISTS monthly_limits (
        group_id INTEGER PRIMARY KEY,max_active INTEGER NOT NULL CHECK(max_active>=0 AND max_active<=1000000000))""")
    db.execute("""CREATE TABLE IF NOT EXISTS annual_access (
        group_id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))""")

    _history_columns(db,"reseller_credit_ledger",(
        ("event_type","TEXT"),("device_code","TEXT"),("customer_name","TEXT"),("event_note","TEXT")))
    _history_columns(db,"monthly_operations",(
        ("event_type","TEXT"),("customer_name","TEXT"),("balance_after","INTEGER")))
    _history_columns(db,"admin_annual_events",(
        ("event_type","TEXT"),("actor","TEXT"),("customer_name","TEXT"),("balance_after","INTEGER")))
    db.execute("CREATE INDEX IF NOT EXISTS credit_history_period ON reseller_credit_ledger(created_at,group_id,id)")
    db.execute("CREATE INDEX IF NOT EXISTS admin_annual_history_period ON admin_annual_events(created_at,group_id,id)")
    for table in ("reseller_credit_ledger","monthly_operations","admin_annual_events","monthly_day_events"):
        for verb in ("UPDATE","DELETE"):
            db.execute("CREATE TRIGGER IF NOT EXISTS history_"+table+"_"+verb.lower()+
                       " BEFORE "+verb+" ON "+table+
                       " BEGIN SELECT RAISE(ABORT,'Histórico financeiro somente inclusão'); END")



# panel_activation_receipts is the queue receipt of the monthly route itself,
# so it is deliberately not a foreign route here.
_REQUEST_TABLES=("monthly_operations","trial_operations","annual_credit_operations",
                 "invoice_payments","reseller_credit_ledger","monthly_day_events")

def request_used_elsewhere(db,request,own_table):
    """A request_id is a global idempotency key: reusing it on another route
    must never execute a second, different operation."""
    for table in _REQUEST_TABLES:
        if table==own_table:continue
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                          (table,)).fetchone():continue
        if db.execute("SELECT 1 FROM "+table+" WHERE request_id=?",(request,)).fetchone():
            raise ValueError("Identificador já utilizado em outra operação")

def parent_of(db, group):
    row=db.execute("SELECT parent_id FROM reseller_parents WHERE group_id=?",(group,)).fetchone()
    return row[0] if row else None

def hierarchy_label(parent_id):
    """Rótulo da hierarquia: direto do Administrador é Master; qualquer
    nível abaixo de um Master é Revenda, continuamente. Só o rótulo muda;
    as funções e permissões são as mesmas em todos os níveis."""
    return "Master" if parent_id is None else "Revenda"

def brand_name(db, group):
    """Marca própria da revenda; sem marca definida, o nome da conta."""
    if not group:return "WhoVision"
    row=db.execute("""SELECT COALESCE(NULLIF(pf.brand_name,''),g.name) FROM client_groups g
        LEFT JOIN reseller_profiles pf ON pf.group_id=g.id WHERE g.id=?""",(group,)).fetchone()
    return row[0] if row and row[0] else "WhoVision"

def set_brand_name(db, group, name, actor, now):
    if not isinstance(name,str) or not 1<=len(name.strip())<=60 or \
            any(ord(ch)<32 or ord(ch)==127 for ch in name):
        raise ValueError("Nome da marca deve ter de 1 a 60 caracteres")
    if not db.execute("SELECT 1 FROM reseller_accounts WHERE group_id=?",(group,)).fetchone():
        raise ValueError("Revenda não encontrada")
    name=name.strip()
    db.execute("""INSERT INTO reseller_profiles(group_id,brand_name) VALUES (?,?)
        ON CONFLICT(group_id) DO UPDATE SET brand_name=excluded.brand_name""",(group,name))
    db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",
               (group,actor,"Marca atualizada: "+name,now))
    return name

def _ativos_card(db,row):
    item=dict(row,hierarchy_label=hierarchy_label(row["parent_id"]),monthly_credits=row["balance"])
    item["ativos"]=row["monthly_active"];item["teste_anuais"]=row["trial_active"]+row["annual_active"]
    try:
        terms=_terms(db,row["group_id"]) if _table_exists(db,"billing_terms") else None
    except Exception:
        terms=None
    item["fatura_cents"]=(ativos_total(row["monthly_active"],terms) if terms else None)
    item["fatura_due_day"]=terms.get("due_day") if terms else None
    item["em_dia"]=bool(row["enabled"])
    return item


def network(db, group=None):
    rows=db.execute("""SELECT a.group_id,g.name,COALESCE(a.email,'') AS email,COALESCE(a.username,'') AS username,a.enabled,p.parent_id,
        COALESCE(aa.enabled,0) AS annual_enabled,COALESCE(ma.enabled,0) AS monthly_enabled,
        COALESCE(n.annual_active,0) AS annual_active,COALESCE(n.monthly_active,0) AS monthly_active,
        COALESCE(n.other_active,0) AS other_active,COALESCE(n.trial_active,0) AS trial_active,
        COALESCE(n2.total,0) AS total_clients,COALESCE(pf.phone,'') AS phone,ml.max_active AS monthly_limit,
        COALESCE(NULLIF(pf.brand_name,''),g.name) AS brand_name,
        COALESCE((SELECT balance_after FROM reseller_credit_ledger l WHERE l.group_id=a.group_id ORDER BY l.id DESC LIMIT 1),0) AS balance
        FROM reseller_accounts a JOIN client_groups g ON g.id=a.group_id
        LEFT JOIN reseller_parents p ON p.group_id=a.group_id
        LEFT JOIN reseller_profiles pf ON pf.group_id=a.group_id
        LEFT JOIN (SELECT group_id,count(*) AS total FROM client_meta WHERE archived=0 GROUP BY group_id) n2 ON n2.group_id=a.group_id
        LEFT JOIN annual_access aa ON aa.group_id=a.group_id
        LEFT JOIN monthly_access ma ON ma.group_id=a.group_id
        LEFT JOIN monthly_limits ml ON ml.group_id=a.group_id
        LEFT JOIN (SELECT m.group_id,
            SUM(CASE WHEN m.category='annual' THEN 1 ELSE 0 END) AS annual_active,
            SUM(CASE WHEN m.category='monthly' THEN 1 ELSE 0 END) AS monthly_active,
            SUM(CASE WHEN m.category='trial' THEN 1 ELSE 0 END) AS trial_active,
            SUM(CASE WHEN m.category NOT IN ('annual','monthly','trial') THEN 1 ELSE 0 END) AS other_active
            FROM client_meta m JOIN devices d ON d.code=m.code
            WHERE d.expires>CAST(strftime('%s','now') AS INTEGER) AND d.blocked=0 AND m.archived=0
            GROUP BY m.group_id) n ON n.group_id=a.group_id
        ORDER BY g.name COLLATE NOCASE""").fetchall()
    if group is None:return [_ativos_card(db,r) for r in rows]
    children={}
    for row in rows:children.setdefault(row["parent_id"],[]).append(row)
    result=[];seen={group};stack=list(reversed(children.get(group,[])))
    while stack:
        row=stack.pop();key=row["group_id"]
        if key in seen:continue
        seen.add(key);item=_ativos_card(db,row)
        if item["parent_id"]!=group:item["phone"]=""
        result.append(item);stack.extend(reversed(children.get(key,[])))
    return result

def balance(db, group):
    row = db.execute("SELECT balance_after FROM reseller_credit_ledger WHERE group_id=? ORDER BY id DESC LIMIT 1", (group,)).fetchone()
    return row[0] if row else 0

def monthly_credits(db, group):
    """Saldo de créditos mensais da revenda, preservado 1:1 do ledger existente.

    O plano é só mensal de 30 dias: este saldo não é crédito anual, não
    converte para a carteira pré-paga em dias e movimenta somente por
    transferência/recolhimento auditado e idempotente.
    """
    return balance(db, group)

def adjust(db, data, actor, now, *, event_type=None, device_code=None, customer_name=None, event_note=None):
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
    request_used_elsewhere(db,request,"reseller_credit_ledger")
    account = db.execute("SELECT enabled FROM reseller_accounts WHERE group_id=?", (group,)).fetchone()
    if not account:
        raise ValueError("Conta de revenda não encontrada")
    if delta > 0 and not account["enabled"]:
        raise ValueError("Revenda suspensa")
    after = balance(db, group) + delta
    if not 0 <= after <= MAX_BALANCE:
        raise ValueError("Saldo insuficiente ou limite excedido")
    cur = db.execute("""INSERT INTO reseller_credit_ledger
        (group_id,request_id,delta,balance_after,reason,actor,created_at,event_type,device_code,customer_name,event_note)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (group, request, delta, after, reason, actor, now,event_type or ("credit_add" if delta>0 else "credit_remove"),
         device_code,customer_name,event_note))
    return {"ok": True, "id": cur.lastrowid, "balance": after, "replayed": False}

def snapshot(db, group=None):
    wallets = [dict(row,hierarchy_label=hierarchy_label(row["parent_id"]),monthly_credits=row["balance"])
        for row in db.execute("""SELECT a.group_id,g.name,a.enabled,p.parent_id,
        COALESCE(NULLIF(pf.brand_name,''),g.name) AS brand_name,
        COALESCE((SELECT l.balance_after FROM reseller_credit_ledger l
        WHERE l.group_id=a.group_id ORDER BY l.id DESC LIMIT 1),0) AS balance
        FROM reseller_accounts a JOIN client_groups g ON g.id=a.group_id
        LEFT JOIN reseller_parents p ON p.group_id=a.group_id
        LEFT JOIN reseller_profiles pf ON pf.group_id=a.group_id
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
        if not annual_enabled(db,reseller_group):raise PermissionError("Plano anual não liberado para esta revenda")
        qty=1
    elif kind in ("transfer","collect"):
        if type(qty) is not int or not 1<=qty<=MAX_BALANCE:raise ValueError("Quantidade inválida")
        if reseller_group is not None and parent_of(db,group)!=reseller_group:
            raise PermissionError("Somente sub-revendas diretas")
        if kind=="transfer" and reseller_group is not None and not all(
            monthly_enabled(db,owner) or annual_enabled(db,owner) for owner in (reseller_group,group)):
            raise PermissionError("O plano precisa estar liberado para ambas as revendas")
    else:raise ValueError("Operação inválida")
    fingerprint=json.dumps([kind,group,qty,reason,code,actor],ensure_ascii=False,separators=(",",":"))
    previous=db.execute("SELECT fingerprint,result FROM annual_credit_operations WHERE request_id=?",(request,)).fetchone()
    if previous:
        if previous["fingerprint"]!=fingerprint:raise ValueError("Identificador já utilizado em outra operação")
        result=json.loads(previous["result"])
        result.pop("root_balance",None)
        result.setdefault("monthly_credits",result.get("balance"))
        if reseller_group is None:result["unlimited"]=True
        return dict(result,replayed=True)
    request_used_elsewhere(db,request,"annual_credit_operations")
    key="annual-"+hashlib.sha256(request.encode()).hexdigest()
    if kind in ("transfer","collect"):
        delta=qty if kind=="transfer" else -qty
        # Both entries share a transaction; a failure rolls back the pair.
        if reseller_group is not None:
            adjust(db,dict(group_id=reseller_group,delta=-delta,request_id=key+"-parent",reason=reason),actor,now)
        result=adjust(db,dict(group_id=group,delta=delta,request_id=key,reason=reason),actor,now)
        if reseller_group is not None:
            result["own_balance"]=balance(db,reseller_group)
            result["own_monthly_credits"]=result["own_balance"]
        result["monthly_credits"]=result["balance"]
        # Auditoria da movimentação mensal, uma vez por operação (replay não
        # audita de novo: retorna antes, pelo recibo idempotente acima).
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reseller_audit'").fetchone():
            label="Créditos mensais "+("adicionados: +" if delta>0 else "recolhidos: ")+str(delta)+" ("+reason+")"
            db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",
                       (group,actor,label,now))
            if reseller_group is not None:
                db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",
                           (reseller_group,actor,"Créditos mensais "+("enviados: -" if delta>0 else "recebidos: +")+str(qty)+" ("+reason+")",now))
    else:
        row=db.execute("""SELECT d.expires,d.blocked,d.name,m.archived,m.group_id,m.category FROM devices d
            JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
        if not row or row["group_id"]!=group:raise ValueError("Cliente não autorizado")
        if row["blocked"] or row["archived"]:raise ValueError("Cliente bloqueado ou arquivado")
        delta=-1
        result=adjust(db,dict(group_id=group,delta=delta,request_id=key,reason="Licença anual: "+code),actor,now,
                      event_type="renewal" if row["category"]=="annual" else "activation_annual",
                      device_code=code,customer_name=row["name"],event_note=reason)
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

def _safe_forecast(db,target,now):
    try:
        return billing_forecast(db,target,now,_terms(db,target))
    except Exception:
        return None

def detail(db, target, viewer, now):
    rows=network(db,viewer)
    row=next((r for r in rows if r["group_id"]==target),None)
    if not row:raise PermissionError("Revenda não autorizada")
    allowed=can_manage(db,target,viewer)
    profile=db.execute("SELECT phone,created_at,note FROM reseller_profiles WHERE group_id=?",(target,)).fetchone()
    parent=db.execute("SELECT name FROM client_groups WHERE id=?",(row["parent_id"],)).fetchone()
    own=network(db,target)
    counts=dict(db.execute("""SELECT COUNT(*) AS total,
        COALESCE(SUM(CASE WHEN d.expires>? AND d.blocked=0 AND m.archived=0 THEN 1 ELSE 0 END),0) AS active,
        COALESCE(SUM(CASE WHEN d.expires>? AND d.blocked=0 AND m.archived=0 AND m.category='annual' THEN 1 ELSE 0 END),0) AS annual,
        COALESCE(SUM(CASE WHEN d.expires>? AND d.blocked=0 AND m.archived=0 AND m.category='monthly' THEN 1 ELSE 0 END),0) AS monthly,
        COALESCE(SUM(CASE WHEN d.expires>? AND d.blocked=0 AND m.archived=0 AND m.category='trial' THEN 1 ELSE 0 END),0) AS trial
        FROM devices d JOIN client_meta m ON m.code=d.code WHERE m.group_id=?""",(now,now,now,now,target)).fetchone())
    clients=[]; history=[]; entries=[]; monthly_history=[]
    if allowed:
        clients=[dict(r) for r in db.execute("""SELECT d.code,d.name,d.expires,d.blocked,d.seen,m.category,m.archived
            FROM devices d JOIN client_meta m ON m.code=d.code WHERE m.group_id=? ORDER BY d.seen DESC LIMIT 200""",(target,))]
        entries=snapshot(db,target)["entries"]
        history=[dict(r) for r in db.execute("SELECT action,actor,created_at FROM reseller_audit WHERE group_id=? ORDER BY id DESC LIMIT 100",(target,))]
        monthly_history=[dict(r) for r in db.execute("""SELECT code,actor,created_at,expires,previous_expires FROM monthly_operations
            WHERE group_id=? ORDER BY id DESC LIMIT 100""",(target,))]
    return dict(row,phone=profile["phone"] if profile and allowed else "",
        created_at=profile["created_at"] if profile else None,parent_name=parent["name"] if parent else "Administrador",
        counts=counts,tvs_status=tvs_status(db,target,now),sub_clients=sum(c["total_clients"] for c in own),forecast=(_safe_forecast(db,target,now) if allowed else None),branch_active=sum(c["monthly_active"]+c["annual_active"]+c["trial_active"]+c["other_active"] for c in own),note=(profile["note"] if profile and allowed else ""),ativos_terms=(_terms(db,target) or {} if allowed else {}),monthly_capacity=monthly_usage(db,target,now),children=own,can_manage=allowed,
        manual_financial_block=manual_financial_block(db,target) if allowed else None,financial_blocked=financial_blocked(db,target,now),clients=clients,entries=entries,history=history,monthly_history=monthly_history,
        source_balance=balance(db,viewer) if viewer is not None else None,unlimited=viewer is None,
        can_grant_annual=viewer is None or annual_enabled(db,viewer),
        can_grant_monthly=viewer is None or monthly_enabled(db,viewer))

def _table_exists(db,name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())

def _count_where(db,table,where,params):
    if not _table_exists(db,table):return 0
    return db.execute("SELECT count(*) FROM "+table+" WHERE "+where,params).fetchone()[0]

def _subtree_groups(db,target):
    return [r[0] for r in db.execute("""WITH RECURSIVE subtree(id) AS (
        SELECT ? UNION SELECT p.group_id FROM reseller_parents p JOIN subtree s ON p.parent_id=s.id
        ) SELECT id FROM subtree""",(target,))]

def delete_impact(db,target,viewer):
    """Prévia da exclusão permanente. Só o superior direto (ou o
    Administrador, superior da árvore) pode excluir; ninguém exclui a
    própria conta nem o Administrador (que não é revenda)."""
    row=db.execute("""SELECT a.group_id,g.name,COALESCE(a.username,'') AS username,
        COALESCE(a.email,'') AS email,a.enabled,p.parent_id FROM reseller_accounts a
        JOIN client_groups g ON g.id=a.group_id
        LEFT JOIN reseller_parents p ON p.group_id=a.group_id WHERE a.group_id=?""",(target,)).fetchone()
    if not row:raise ValueError("Revenda não encontrada")
    if viewer is not None and row["parent_id"]!=viewer:
        raise PermissionError("Somente o superior direto pode excluir esta revenda")
    groups=_subtree_groups(db,target)
    marks=",".join("?" for _ in groups)
    direct_children=[r[0] for r in db.execute(
        "SELECT group_id FROM reseller_parents WHERE parent_id=?",(target,))]
    codes=[r[0] for r in db.execute(
        "SELECT code FROM client_meta WHERE group_id IN ("+marks+")",tuple(groups))]
    direct_codes=[r[0] for r in db.execute(
        "SELECT code FROM client_meta WHERE group_id=?",(target,))]
    def code_count(table,column="code"):
        if not codes or not _table_exists(db,table):return 0
        cm=",".join("?" for _ in codes)
        return db.execute("SELECT count(*) FROM "+table+" WHERE "+column+
                          " IN ("+cm+")",tuple(codes)).fetchone()[0]
    return {
        "group_id":target,"name":row["name"],"username":row["username"],
        "email":row["email"],"enabled":bool(row["enabled"]),
        "hierarchy_label":hierarchy_label(row["parent_id"]),
        "parent_id":row["parent_id"],
        "sub_resellers":len(groups)-1,"direct_children":len(direct_children),
        "clients":len(codes),"direct_clients":len(direct_codes),
        "monthly_credits":balance(db,target),
        "network_monthly_credits":sum(balance(db,g) for g in groups),
        "prepaid_days":monthly_day_wallet(db,target)["available_days"] or 0,
        "network_prepaid_days":sum(monthly_day_wallet(db,g)["available_days"] or 0 for g in groups),
        "dns":_count_where(db,"reseller_dns","group_id IN ("+marks+")",tuple(groups)),
        "login_alias":code_count("client_login_alias"),
        "sub_devices":code_count("sub_devices","parent_code"),
        "groups":groups,
    }

def _collect_balances(db,groups,viewer,actor,now,request_seed):
    """Recolhe créditos mensais e pré-pago dos grupos excluídos para o
    superior (ou registra a baixa, se Administrador ilimitado). Ledger e
    eventos são append-only: nada some sem lançamento."""
    total_credits=0;total_days=0
    for group in groups:
        amount=balance(db,group)
        if amount:
            total_credits+=amount
            adjust(db,dict(group_id=group,delta=-amount,
                request_id="excluir-revenda-"+request_seed+"-"+str(group),
                reason="Exclusão permanente da revenda: créditos recolhidos"),actor,now,
                event_type="credit_remove",event_note="exclusao_permanente")
        days=monthly_day_wallet(db,group)["available_days"] or 0
        if days:
            total_days+=days
            _monthly_day_event(db,group=group,
                request="excluir-revenda-dias-"+request_seed+"-"+str(group),
                fingerprint=json.dumps(["delete_reseller",group,days,actor],separators=(",",":")),
                event="monthly_expiry_adjust",delta=-days,after=0,
                reason="Exclusão permanente da revenda: pré-pago recolhido",actor=actor,now=now)
    if viewer is not None and total_credits:
        adjust(db,dict(group_id=viewer,delta=total_credits,
            request_id="excluir-revenda-recebido-"+request_seed,
            reason="Créditos recolhidos de revenda excluída"),actor,now,
            event_type="credit_add",event_note="exclusao_permanente")
    if viewer is not None and total_days:
        after=(monthly_day_wallet(db,viewer)["available_days"] or 0)+total_days
        _monthly_day_event(db,group=viewer,
            request="excluir-revenda-dias-recebido-"+request_seed,
            fingerprint=json.dumps(["delete_reseller_received",viewer,total_days,actor],separators=(",",":")),
            event="monthly_credit_add",delta=total_days,after=after,days=total_days,
            reason="Pré-pago recolhido de revenda excluída",actor=actor,now=now)
    return total_credits,total_days

# Tabelas operacionais da conta (não financeiras): removidas com o grupo.
# Histórico financeiro/auditoria (ledger, eventos, operações, audit)
# é append-only e permanece, mesmo com o grupo excluído.
_GROUP_TABLES=("reseller_accounts","reseller_profiles","reseller_provider",
    "reseller_dns","monthly_access","annual_access","monthly_limits",
    "billing_terms","billing_automation","billing_closures",
    "billing_manual_blocks","reseller_invites")
_GROUP_OWNER_TABLES=("reseller_pix","pix_confirmation_contacts")

def _delete_group_rows(db,groups):
    marks=",".join("?" for _ in groups)
    for table in _GROUP_TABLES:
        column="owner" if table=="reseller_invites" else "group_id"
        if _table_exists(db,table):
            db.execute("DELETE FROM "+table+" WHERE "+column+" IN ("+marks+")",tuple(groups))
    for table in _GROUP_OWNER_TABLES:
        if _table_exists(db,table):
            db.execute("DELETE FROM "+table+" WHERE owner IN ("+marks+")",tuple(groups))
    db.execute("DELETE FROM reseller_parents WHERE group_id IN ("+marks+")",tuple(groups))
    if _table_exists(db,"reseller_requests"):
        db.execute("DELETE FROM reseller_requests WHERE parent_id IN ("+marks+")",tuple(groups))
    db.execute("DELETE FROM client_groups WHERE id IN ("+marks+")",tuple(groups))

def _delete_client_rows(db,codes):
    if not codes:return
    marks=",".join("?" for _ in codes)
    # Limpeza genérica por código do cliente nas tabelas operacionais;
    # histórico financeiro (operações) permanece append-only.
    keep={"monthly_operations","trial_operations","annual_credit_operations",
          "reseller_credit_ledger","monthly_day_events","devices","client_meta"}
    tables=[r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    for table in tables:
        if table in keep:continue
        columns={r[1] for r in db.execute("PRAGMA table_info("+table+")")}
        for column in ("code","device","parent_code"):
            if column in columns:
                db.execute("DELETE FROM "+table+" WHERE "+column+" IN ("+marks+")",tuple(codes))
    db.execute("DELETE FROM client_meta WHERE code IN ("+marks+")",tuple(codes))
    db.execute("DELETE FROM devices WHERE code IN ("+marks+")",tuple(codes))

def _transfer_conflicts(db,target,viewer):
    """Conflitos que impedem transferir clientes diretos ao superior.

    Conferido ANTES de qualquer mutação (crédito, cliente, DNS): colisão
    de login novo no destino nunca apaga o alias de ninguém, DNS já
    cadastrado mas desativado no destino não é reativado em silêncio e
    ``alias_only`` sem hash de usuário preservável não fura na troca de
    grupo. Mesmo alias em provedores diferentes continua válido: o
    escopo é só o grupo destino.
    """
    dest=viewer or 0
    if _table_exists(db,"client_login_alias"):
        cols={r[1] for r in db.execute("PRAGMA table_info(client_login_alias)")}
        clash=db.execute(
            """SELECT 1 FROM client_login_alias a
               JOIN client_meta mine ON mine.code=a.code AND mine.group_id=?
               JOIN client_login_alias b ON b.alias_norm=a.alias_norm
                 AND b.code<>a.code
               LEFT JOIN client_meta theirs ON theirs.code=b.code
               WHERE COALESCE(theirs.group_id,0)=? LIMIT 1""",
            (target,dest)).fetchone()
        if clash:
            raise ValueError(
                "Conflito de login novo: um cliente transferido usa o mesmo "
                "usuário de login de outro cliente do destino. Renomeie um "
                "dos logins novos antes de excluir/transferir; nada foi alterado.")
        if "real_username_hash" in cols:
            unpreservable=db.execute(
                """SELECT 1 FROM client_login_alias a
                   JOIN client_meta mine ON mine.code=a.code AND mine.group_id=?
                   WHERE a.enabled=1 AND a.mode='alias_only'
                     AND a.real_account_hash<>'' AND a.real_username_hash=''
                   LIMIT 1""",(target,)).fetchone()
            # O endpoint pode ter recalculado real_account_hash já para o
            # destino (marcando real_username_hash); sem isso, recusar é
            # o caminho seguro em vez de furar o somente-novo.
            if unpreservable:
                raise ValueError(
                    "Um cliente transferido usa somente login novo e a conta "
                    "real dele não pôde ser conferida para preservar a "
                    "proteção no destino. Abra o login novo desse cliente no "
                    "painel e salve novamente antes de excluir; nada foi alterado.")
    if viewer is not None and _table_exists(db,"reseller_dns"):
        disabled=db.execute(
            """SELECT 1 FROM reseller_dns mine
               JOIN reseller_dns theirs ON theirs.group_id=? AND theirs.url=mine.url
               WHERE mine.group_id=? AND mine.enabled=1 AND theirs.enabled=0
               LIMIT 1""",(viewer,target)).fetchone()
        if disabled:
            raise ValueError(
                "Um DNS ativo desta revenda já está cadastrado, mas desativado, "
                "no destino. Ative ou remova esse DNS no destino antes de "
                "excluir; nada foi alterado.")
        incoming=db.execute(
            """SELECT count(*) FROM reseller_dns mine WHERE mine.group_id=?
               AND NOT EXISTS(SELECT 1 FROM reseller_dns theirs
                              WHERE theirs.group_id=? AND theirs.url=mine.url)""",
            (target,viewer)).fetchone()[0]
        existing=db.execute(
            "SELECT count(*) FROM reseller_dns WHERE group_id=?",
            (viewer,)).fetchone()[0]
        if existing+incoming>20:
            raise ValueError(
                "O destino já tem o limite de DNS e não cabe preservar os "
                "servidores desta revenda. Libere espaço antes de excluir; "
                "nada foi alterado.")

def delete_reseller(db,target,viewer,data,actor,now):
    """Exclusão permanente de Master/Revenda.

    mode='transfer': sub-revendas e clientes diretos sobem para o
    superior (Administrador = raiz), só a conta alvo some.
    mode='cascade': toda a subárvore e os clientes dela são excluídos.
    Exige nome exato + digitar EXCLUIR; senha atual é conferida no
    endpoint. Sessões caem porque a conta some (generation/id deixam
    de validar). Tombstone + auditoria permanecem para sempre.
    """
    if not db.in_transaction:raise RuntimeError("Exclusão exige transação")
    mode=data.get("mode")
    if mode not in ("transfer","cascade"):
        raise ValueError("Escolha transferir a rede ou excluir junto")
    impact=delete_impact(db,target,viewer)
    if data.get("confirm_name")!=impact["name"]:
        raise ValueError("Digite o nome exato da revenda para confirmar")
    if data.get("confirm_word")!="EXCLUIR":
        raise ValueError("Digite EXCLUIR para confirmar a exclusão permanente")
    request=data.get("request_id")
    if not isinstance(request,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,100}",request):
        raise ValueError("Identificador da operação inválido")
    seed=hashlib.sha256(request.encode()).hexdigest()[:24]
    if mode=="transfer":
        _transfer_conflicts(db,target,viewer)
    groups=impact["groups"] if mode=="cascade" else [target]
    credits_back,days_back=_collect_balances(db,groups,viewer,actor,now,seed)
    if mode=="transfer":
        # Rede e clientes diretos sobem um nível; nada de cliente órfão.
        if viewer is None:
            db.execute("DELETE FROM reseller_parents WHERE parent_id=?",(target,))
        else:
            db.execute("UPDATE reseller_parents SET parent_id=? WHERE parent_id=?",(viewer,target))
        db.execute("UPDATE client_meta SET group_id=? WHERE group_id=?",(viewer,target))
        # Sem OR IGNORE+DELETE: colisão já foi recusada antes de mutar, e
        # alias/autorização/conta do provedor sobem inteiros com o cliente.
        # Hashes de conta casam também pelo hash de usuário (sem grupo),
        # então alias_only/telas/sub continuam valendo no novo grupo.
        for table,column in (("client_login_alias","group_id"),
                             ("provider_login_allowed","group_id"),
                             ("provider_account_devices","group_id")):
            if _table_exists(db,table):
                db.execute("UPDATE "+table+" SET "+column+"=? WHERE "+column+"=?",
                           (viewer or 0,target))
        # DNS da conta sobe para o superior quando não colide; o resto some.
        if viewer is not None and _table_exists(db,"reseller_dns"):
            db.execute("""UPDATE OR IGNORE reseller_dns SET group_id=?
                WHERE group_id=?""",(viewer,target))
        codes=[]
    else:
        marks=",".join("?" for _ in groups)
        codes=[r[0] for r in db.execute(
            "SELECT code FROM client_meta WHERE group_id IN ("+marks+")",tuple(groups))]
        _delete_client_rows(db,codes)
    _delete_group_rows(db,groups)
    label=impact["hierarchy_label"]
    action=("Exclusão permanente ("+label+" "+impact["name"]+"): "+
            ("rede e clientes transferidos ao superior" if mode=="transfer"
             else "subárvore e clientes excluídos junto")+
            "; créditos recolhidos "+str(credits_back)+
            "; pré-pago recolhido "+str(days_back)+" dias")
    for group in groups:
        db.execute("INSERT INTO reseller_tombstones(group_id,name,username,email,"
                   "hierarchy_label,parent_id,actor,mode,impact,created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (group,impact["name"] if group==target else "",
                    impact["username"] if group==target else "",
                    impact["email"] if group==target else "",
                    label if group==target else "Revenda",
                    impact["parent_id"] if group==target else None,
                    actor,mode,json.dumps(impact,ensure_ascii=False),now))
        db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",
                   (group,actor,action,now))
    if viewer is not None:
        db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",
                   (viewer,actor,action,now))
    return {"ok":True,"deleted_groups":groups,"mode":mode,
            "credits_collected":credits_back,"prepaid_days_collected":days_back,
            "clients_deleted":len(codes) if mode=="cascade" else 0,
            "impact":impact}


def provider_config(db,group):
    if not db.execute("SELECT 1 FROM reseller_accounts WHERE group_id=?",(group,)).fetchone():raise ValueError("Revenda não encontrada")
    row=db.execute("SELECT alias FROM reseller_provider WHERE group_id=?",(group,)).fetchone()
    return {"group_id":group,"alias":row["alias"] if row else "",
        "servers":[dict(r) for r in db.execute("SELECT id,url,label,position,enabled FROM reseller_dns WHERE group_id=? ORDER BY position,id",(group,))]}

def scoped_dns(value):
    # base_url already rejects private and NAT64/translation addresses.
    return base_url(value)

def provider_change(db,group,data,actor,now):
    config=provider_config(db,group)
    action=data.get("action")
    if action=="alias":
        alias=data.get("alias")
        if not isinstance(alias,str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _-]{1,38}[a-zA-Z0-9]",alias.strip()):raise ValueError("Nome do provedor: 3 a 40 caracteres")
        db.execute("INSERT INTO reseller_provider(group_id,alias) VALUES (?,?) ON CONFLICT(group_id) DO UPDATE SET alias=excluded.alias",(group,alias.strip()))
    elif action=="add":
        url=scoped_dns(data.get("url"));label=data.get("label","")
        if not isinstance(label,str) or len(label)>80:raise ValueError("Rótulo inválido")
        if len(config["servers"])>=20:raise ValueError("Limite de 20 DNS")
        if any(r["url"]==url for r in config["servers"]):raise ValueError("DNS já cadastrado")
        pos=max((r["position"] for r in config["servers"]),default=0)+1
        db.execute("INSERT INTO reseller_dns(group_id,url,label,position) VALUES (?,?,?,?)",(group,url,label.strip(),pos))
    elif action in ("edit","toggle","remove","move"):
        ident=data.get("id")
        if type(ident) is not int:raise ValueError("DNS inválido")
        rows=config["servers"];index=next((i for i,r in enumerate(rows) if r["id"]==ident),None)
        if index is None:raise PermissionError("DNS não autorizado")
        row=rows[index]
        if action=="toggle":db.execute("UPDATE reseller_dns SET enabled=1-enabled WHERE group_id=? AND id=?",(group,ident))
        elif action=="remove":db.execute("DELETE FROM reseller_dns WHERE group_id=? AND id=?",(group,ident))
        elif action=="edit":
            url=scoped_dns(data.get("url"));label=data.get("label","")
            if not isinstance(label,str) or len(label)>80:raise ValueError("Rótulo inválido")
            if any(r["url"]==url and r["id"]!=ident for r in rows):raise ValueError("DNS já cadastrado")
            db.execute("UPDATE reseller_dns SET url=?,label=? WHERE group_id=? AND id=?",(url,label.strip(),group,ident))
        else:
            direction=data.get("direction")
            if direction not in ("up","down"):raise ValueError("Direção inválida")
            j=index+(-1 if direction=="up" else 1)
            if 0<=j<len(rows):
                other=rows[j]
                db.execute("UPDATE reseller_dns SET position=? WHERE group_id=? AND id=?",(other["position"],group,ident))
                db.execute("UPDATE reseller_dns SET position=? WHERE group_id=? AND id=?",(row["position"],group,other["id"]))
    else:raise ValueError("Ação inválida")
    db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",(group,actor,"Provedor/DNS: "+action,now))
    return provider_config(db,group)

def annual_enabled(db,group):
    row=db.execute("SELECT a.enabled,m.enabled AS annual FROM reseller_accounts a LEFT JOIN annual_access m ON m.group_id=a.group_id WHERE a.group_id=?",(group,)).fetchone()
    return bool(row and row["enabled"] and row["annual"])

def set_modalities(db,group,annual,monthly,now,viewer=None):
    # A superior can modify only a modality it actually possesses, and only in its own subtree.
    if type(annual) is not bool or type(monthly) is not bool:raise ValueError("Selecione as modalidades")
    if viewer is not None:
        if not any(r["group_id"]==group for r in network(db,viewer)):
            raise PermissionError("Revenda fora da sua hierarquia")
        old=db.execute("""SELECT COALESCE(a.enabled,0),COALESCE(m.enabled,0)
            FROM reseller_accounts r LEFT JOIN annual_access a ON a.group_id=r.group_id
            LEFT JOIN monthly_access m ON m.group_id=r.group_id WHERE r.group_id=?""",(group,)).fetchone()
        if not old:raise ValueError("Revenda não encontrada")
        if annual!=bool(old[0]) and not annual_enabled(db,viewer):raise PermissionError("Plano anual não autorizado para conceder")
        if monthly!=bool(old[1]) and not monthly_enabled(db,viewer):raise PermissionError("Plano mensal não autorizado para conceder")
        if not (annual_enabled(db,viewer) or monthly_enabled(db,viewer)):
            raise PermissionError("Nenhuma modalidade autorizada para conceder")
    if type(annual) is not bool or type(monthly) is not bool:raise ValueError("Selecione as modalidades")
    if not db.execute("SELECT 1 FROM reseller_accounts WHERE group_id=?",(group,)).fetchone():raise ValueError("Revenda não encontrada")
    db.execute("INSERT INTO annual_access VALUES (?,?) ON CONFLICT(group_id) DO UPDATE SET enabled=excluded.enabled",(group,int(annual)))
    db.execute("INSERT INTO monthly_access VALUES (?,?) ON CONFLICT(group_id) DO UPDATE SET enabled=excluded.enabled",(group,int(monthly)))
    label=("Anual e mensal" if annual and monthly else "Anual" if annual else "Mensal" if monthly else "Nenhuma")
    db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",(group,"admin" if viewer is None else "reseller:"+str(viewer),"Modalidades: "+label,now))

def monthly_enabled(db,group):
    row=db.execute("SELECT a.enabled,m.enabled AS monthly FROM reseller_accounts a LEFT JOIN monthly_access m ON m.group_id=a.group_id WHERE a.group_id=?",(group,)).fetchone()
    return bool(row and row["enabled"] and row["monthly"])

def monthly_ancestors(db,group):
    if group is None:return set()
    return {r[0] for r in db.execute("""WITH RECURSIVE lineage(id) AS (
        SELECT ? UNION SELECT p.parent_id FROM reseller_parents p JOIN lineage l ON p.group_id=l.id WHERE p.parent_id IS NOT NULL
        ) SELECT id FROM lineage""",(group,))}

def monthly_usage(db,group,now):
    if group is None:
        return {"limit":None,"direct":0,"network":0}
    limit=db.execute("SELECT max_active FROM monthly_limits WHERE group_id=?",(group,)).fetchone()
    count=db.execute("""WITH RECURSIVE subtree(id) AS (
        SELECT ? UNION SELECT p.group_id FROM reseller_parents p JOIN subtree s ON p.parent_id=s.id
        ) SELECT count(*) AS total,COALESCE(sum(CASE WHEN m.group_id=? THEN 1 ELSE 0 END),0) AS direct
        FROM client_meta m JOIN devices d ON d.code=m.code WHERE m.group_id IN (SELECT id FROM subtree)
        AND m.category='monthly' AND m.archived=0 AND d.blocked=0 AND d.expires>?""",(group,group,now)).fetchone()
    return {"limit":limit[0] if limit else None,"direct":count["direct"],"network":count["total"]}

def monthly_memberships(db,code,now):
    r=db.execute("""SELECT m.group_id FROM client_meta m JOIN devices d ON d.code=m.code
        WHERE m.code=? AND m.category='monthly' AND m.archived=0 AND d.blocked=0 AND d.expires>?""",(code,now)).fetchone()
    return monthly_ancestors(db,r[0]) if r else set()

def check_monthly_capacity(db,code,before,now):
    # Called after the tentative mutation, inside BEGIN IMMEDIATE. A raised error rolls it back.
    for group in monthly_memberships(db,code,now)-before:
        usage=monthly_usage(db,group,now)
        if usage["limit"] is not None and usage["network"]>usage["limit"]:
            raise ValueError("Limite mensal de TVs ativas atingido na revenda ou em uma superior")

def set_monthly_limit(db,group,limit,now):
    if limit is not None and (type(limit) is not int or not 0<=limit<=1000000000):raise ValueError("Limite deve ser um inteiro de 0 a 1 bilhão ou ilimitado")
    if not db.execute("SELECT 1 FROM reseller_accounts WHERE group_id=?",(group,)).fetchone():raise ValueError("Revenda não encontrada")
    if limit is None:db.execute("DELETE FROM monthly_limits WHERE group_id=?",(group,))
    else:db.execute("INSERT INTO monthly_limits VALUES (?,?) ON CONFLICT(group_id) DO UPDATE SET max_active=excluded.max_active",(group,limit))
    db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",(group,"admin","Limite mensal: "+("ilimitado" if limit is None else str(limit)),now))
    return monthly_usage(db,group,now)

def monthly_snapshot(db,group=None):
    history=[dict(r) for r in db.execute("""SELECT o.code,o.group_id,o.previous_expires,o.expires,o.created_at,
        COALESCE(g.name,'WhoVision') AS reseller FROM monthly_operations o LEFT JOIN client_groups g ON g.id=o.group_id
        WHERE (? IS NULL OR o.group_id=?) ORDER BY o.id DESC LIMIT 100""",(group,group))]
    count=db.execute("SELECT count(*) FROM monthly_operations WHERE (? IS NULL OR group_id=?)",(group,group)).fetchone()[0]
    result={"enabled":group is None or monthly_enabled(db,group),"history":history,"total":count}
    if group is not None:result["capacity"]=monthly_usage(db,group,int(datetime.now(timezone.utc).timestamp()))
    if group is None:
        result["accounts"]=[dict(r) for r in db.execute("""SELECT a.group_id,g.name,a.enabled AS account_enabled,COALESCE(m.enabled,0) AS enabled
            FROM reseller_accounts a JOIN client_groups g ON g.id=a.group_id LEFT JOIN monthly_access m ON m.group_id=a.group_id ORDER BY g.name""")]
    return result


MONTHLY_DAYS_PER_CREDIT=30
MONTHLY_DAY_MAX=MAX_BALANCE*MONTHLY_DAYS_PER_CREDIT
MONTHLY_TZ=timezone(timedelta(hours=-3))

def monthly_day_wallet(db,group):
    if group is None:return {"enabled":True,"unlimited":True,"available_days":None}
    row=db.execute("""SELECT balance_after_days FROM monthly_day_events WHERE group_id=?
        AND balance_after_days IS NOT NULL ORDER BY id DESC LIMIT 1""",(group,)).fetchone()
    return {"enabled":bool(row),"unlimited":False,"available_days":row[0] if row else 0}

def monthly_day_invoice_conflict(db,group):
    lineage=monthly_ancestors(db,group)
    if not lineage:return False
    marks=','.join('?' for _ in lineage)
    return bool(db.execute("SELECT 1 FROM billing_terms WHERE group_id IN ("+marks+") LIMIT 1",tuple(lineage)).fetchone())

def _monthly_day_request(request):
    if not isinstance(request,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,100}",request):
        raise ValueError("Identificador da operação inválido")
    return request

def _monthly_day_prior(db,request,fingerprint):
    row=db.execute("SELECT * FROM monthly_day_events WHERE request_id=?",(request,)).fetchone()
    if row and row["fingerprint"]!=fingerprint:raise ValueError("Identificador já utilizado")
    return row

def _monthly_day_event(db,*,group,request,fingerprint,event,delta,after,code=None,name=None,old=None,new=None,days=0,reason,actor,now):
    if not db.in_transaction:raise RuntimeError("Créditos mensais exigem transação")
    if after is not None and not 0<=after<=MONTHLY_DAY_MAX:raise ValueError("Saldo mensal insuficiente ou limite excedido")
    request_used_elsewhere(db,request,"monthly_day_events")
    db.execute("""INSERT INTO monthly_day_events(group_id,request_id,fingerprint,event_type,delta_days,
       balance_after_days,code,customer_name,old_expires,new_expires,added_days,reason,actor,created_at)
       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (group,request,fingerprint,event,delta,after,code,name,old,new,days,reason,actor,now))

def monthly_day_grant(db,data,actor,now):
    group=data.get("group_id");quantity=data.get("quantity");reason=data.get("reason")
    request=_monthly_day_request(data.get("request_id"))
    if type(group) is not int or not 1<=group<=2**63-1 or type(quantity) is not int or not 1<=quantity<=MAX_BALANCE:
        raise ValueError("Revenda ou quantidade de créditos inválida")
    if not isinstance(reason,str) or not 3<=len(reason.strip())<=250:raise ValueError("Informe uma justificativa")
    reason=reason.strip()
    fp=json.dumps(["monthly_credit_add",group,quantity,reason,actor],separators=(",",":"))
    prior=_monthly_day_prior(db,request,fp)
    if prior:return {"ok":True,"available_days":prior["balance_after_days"],"replayed":True}
    if not monthly_enabled(db,group):raise ValueError("Plano mensal não liberado para esta revenda")
    if monthly_day_invoice_conflict(db,group):raise ValueError("Revenda já faturada por fatura; não some a carteira pré-paga à faturação")
    days=quantity*MONTHLY_DAYS_PER_CREDIT
    after=monthly_day_wallet(db,group)["available_days"]+days
    _monthly_day_event(db,group=group,request=request,fingerprint=fp,event="monthly_credit_add",
                       delta=days,after=after,reason=reason,actor=actor,now=now)
    return {"ok":True,"available_days":after,"replayed":False}

def _monthly_expiry_row(db,code,viewer):
    row=db.execute("""SELECT d.expires,d.name,d.blocked,m.group_id,
                COALESCE(m.category,'unclassified') AS category,COALESCE(m.archived,0) AS archived
                FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
    if not row or viewer is not None and row["group_id"]!=viewer:raise PermissionError("Cliente não autorizado")
    if row["category"] not in ("monthly","trial") or not row["expires"] or row["archived"]:
        raise ValueError("Ajuste disponível para clientes mensais ou em teste já ativados e não arquivados")
    return row

def monthly_expiry_quote(db,code,expected,target_date,now,viewer=None):
    row=_monthly_expiry_row(db,code,viewer)
    if type(expected) is not int or expected!=row["expires"]:raise ValueError("Validade mudou. Atualize a ficha.")
    if not isinstance(target_date,str) or not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}",target_date):
        raise ValueError("Data de vencimento inválida")
    try:target=datetime.strptime(target_date,"%Y-%m-%d").date()
    except ValueError:raise ValueError("Data de vencimento inválida") from None
    current=datetime.fromtimestamp(expected,MONTHLY_TZ)
    today=datetime.fromtimestamp(now,MONTHLY_TZ).date()
    if target<today or target>today+timedelta(days=3650):raise ValueError("Escolha uma data entre hoje e dez anos")
    new=int(datetime.combine(target,current.timetz()).timestamp())
    if new==expected:raise ValueError("Escolha outra data de vencimento")
    added=max(0,(target-max(current.date(),today)).days) if new>expected else 0
    if new>expected and not added:raise ValueError("Para prorrogar cliente vencido, escolha pelo menos o dia seguinte")
    group=row["group_id"];wallet=monthly_day_wallet(db,group);reason=None
    if added:
        if row["blocked"]:reason="Desbloqueie o cliente antes de prorrogar"
        elif group is not None and (not monthly_enabled(db,group) or financial_blocked(db,group,now)):
            reason="Rede sem autorização mensal ou com bloqueio financeiro"
        elif group is not None and monthly_day_invoice_conflict(db,group):
            reason="Revenda faturada por fatura: ajuste pré-pago indisponível para evitar cobrança dupla"
        elif not wallet["enabled"]:reason="Habilite a carteira mensal pré-paga em Revendas"
        elif wallet["available_days"] is not None and wallet["available_days"]<added:reason="Saldo mensal insuficiente"
    return {"code":code,"expected_expires":expected,"expires":new,"added_days":added,
            "charged_days":added if group is not None else 0,"available_days":wallet["available_days"],
            "unlimited":wallet["unlimited"],"can_apply":reason is None,"reason":reason,"refund_days":0}

def monthly_expiry_adjust(db,data,actor,now,viewer=None):
    code=data.get("code");expected=data.get("expected_expires");date=data.get("date")
    request=_monthly_day_request(data.get("request_id"))
    row=_monthly_expiry_row(db,code,viewer);group=row["group_id"]
    fp=json.dumps(["monthly_expiry_adjust",code,group,actor,expected,date,data.get("quoted_expires"),data.get("quoted_days")],separators=(",",":"))
    prior=_monthly_day_prior(db,request,fp)
    if prior:return {"ok":True,"expires":prior["new_expires"],"added_days":prior["added_days"],
        "charged_days":-prior["delta_days"],"available_days":prior["balance_after_days"],"replayed":True}
    quote=monthly_expiry_quote(db,code,expected,date,now,viewer)
    if not quote["can_apply"]:raise ValueError(quote["reason"])
    if "quoted_expires" in data or "quoted_days" in data:
        if type(data.get("quoted_expires")) is not int or type(data.get("quoted_days")) is not int or (
                data["quoted_expires"],data["quoted_days"])!=(quote["expires"],quote["charged_days"]):
            raise ValueError("Cotação alterada. Calcule novamente antes de confirmar.")
    wallet=monthly_day_wallet(db,group)
    after=None if not wallet["enabled"] or wallet["unlimited"] else wallet["available_days"]-quote["charged_days"]
    before=monthly_memberships(db,code,now)
    db.execute("UPDATE devices SET expires=? WHERE code=?",(quote["expires"],code))
    if row["category"]=="trial" and quote["added_days"]:
        db.execute("UPDATE client_meta SET category='monthly' WHERE code=?",(code,))
    check_monthly_capacity(db,code,before,now)
    _monthly_day_event(db,group=group,request=request,fingerprint=fp,event="monthly_expiry_adjust",
                       delta=-quote["charged_days"],after=after,code=code,name=row["name"],old=expected,
                       new=quote["expires"],days=quote["added_days"],reason="Validade alterada no painel",actor=actor,now=now)
    return dict(quote,ok=True,available_days=after,replayed=False)

def _monthly_day_renewal(db,group,code,request,actor,now,old,new,name):
    wallet=monthly_day_wallet(db,group)
    if group is None or not wallet["enabled"]:return
    if monthly_day_invoice_conflict(db,group):raise ValueError("Carteira mensal e faturação incompatíveis")
    internal="renew-day-"+hashlib.sha256(request.encode()).hexdigest()
    _monthly_day_event(db,group=group,request=internal,fingerprint=request,event="monthly_credit_renewal",
                       delta=-MONTHLY_DAYS_PER_CREDIT,after=wallet["available_days"]-MONTHLY_DAYS_PER_CREDIT,
                       code=code,name=name,old=old,new=new,days=MONTHLY_DAYS_PER_CREDIT,
                       reason="Ativação ou renovação mensal",actor=actor,now=now)

def monthly_activate(db,data,actor,now,group=None,allow_unenabled=False):
    request=data.get("request_id");code=data.get("code");name=data.get("name")
    if not isinstance(request,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,100}",request):raise ValueError("Identificador inválido")
    if not isinstance(code,str) or not re.fullmatch(r"[0-9A-F]{10}",code):raise ValueError("Dispositivo inválido")
    if name is not None and (not isinstance(name,str) or not 1<=len(name.strip())<=100):raise ValueError("Nome inválido")
    row=db.execute("""SELECT d.expires,d.blocked,d.name,m.group_id,COALESCE(m.category,'unclassified') AS category,COALESCE(m.archived,0) AS archived
        FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
    if not row or (group is not None and row["group_id"]!=group):raise PermissionError("Cliente não autorizado")
    if group is not None and not allow_unenabled and not monthly_enabled(db,group):raise PermissionError("Plano mensal não liberado para esta revenda")
    fingerprint=json.dumps([code,actor,row["group_id"],name],separators=(",",":"))
    previous=db.execute("SELECT fingerprint,expires FROM monthly_operations WHERE request_id=?",(request,)).fetchone()
    if previous:
        if previous["fingerprint"]!=fingerprint:raise ValueError("Identificador já utilizado")
        return {"ok":True,"expires":previous["expires"],"replayed":True}
    request_used_elsewhere(db,request,"monthly_operations")
    if row["blocked"] or row["archived"]:raise ValueError("Cliente bloqueado ou arquivado")
    if row["group_id"] is not None and financial_blocked(db,row["group_id"],now):raise PermissionError("Rede com bloqueio financeiro mensal")
    before=monthly_memberships(db,code,now)
    expires=max(now,row["expires"])+30*86400
    db.execute("UPDATE devices SET expires=? WHERE code=?",(expires,code))
    if name is not None:db.execute("UPDATE devices SET name=? WHERE code=?",(name.strip(),code))
    db.execute("INSERT INTO client_meta(code,category) VALUES (?,'monthly') ON CONFLICT(code) DO UPDATE SET category='monthly'",(code,))
    check_monthly_capacity(db,code,before,now)
    db.execute("DELETE FROM claimable_devices WHERE code=?",(code,))
    group_id=row["group_id"]
    _monthly_day_renewal(db,group_id,code,request,actor,now,row["expires"],expires,name.strip() if name else row["name"])
    db.execute("""INSERT INTO monthly_operations(request_id,fingerprint,group_id,code,actor,previous_expires,expires,created_at,event_type,customer_name,balance_after)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",(request,fingerprint,group_id,code,actor,0 if row["category"] in ("trial","free_trial") else row["expires"],expires,now,
        "renewal" if row["category"]=="monthly" else "activation_monthly",name.strip() if name else row["name"],
        balance(db,group_id) if group_id is not None else None))
    if row["category"]=="free_trial":
        try:
            db.execute("UPDATE free_trials SET state='converted',converted_group=?,converted_at=? WHERE code=? AND state!='converted'",
                       (group_id,now,code))
        except Exception:
            pass
    return {"ok":True,"expires":expires,"replayed":False}

def monthly_report(db,viewer,period,scope,page,now):
    # Competência em horário de Brasília, UTC-3; validade continua em segundos UTC.
    tz=timezone(timedelta(hours=-3))
    if period is None:period=datetime.fromtimestamp(now,tz).strftime('%Y-%m')
    if not isinstance(period,str) or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])',period):raise ValueError("Competência inválida")
    year,month=map(int,period.split('-'))
    start=int(datetime(year,month,1,tzinfo=tz).timestamp())
    end=int(datetime(year+(month==12),1 if month==12 else month+1,1,tzinfo=tz).timestamp())
    if type(page) is not int or not 1<=page<=100000:raise ValueError("Página inválida")
    if viewer is None:
        choices=[{"value":"all","label":"Toda a rede"},{"value":"owner","label":"WhoVision (admin)"}]
        choices += [{"value":str(r["group_id"]),"label":r["name"]} for r in network(db)]
        scope=scope or "all"
    else:
        choices=[{"value":str(viewer),"label":"Minha revenda"}]
        choices += [{"value":str(r["group_id"]),"label":r["name"]} for r in network(db,viewer) if r["parent_id"]==viewer]
        scope=scope or str(viewer)
    if scope not in {r["value"] for r in choices}:raise PermissionError("Extrato não autorizado")
    def predicate(column):
        if scope=="all":return "1=1",[]
        if scope=="owner":return column+" IS NULL",[]
        return column+"=?",[int(scope)]
    where,args=predicate("o.group_id")
    params=[start,end,*args]
    condition="o.created_at>=? AND o.created_at<? AND "+where
    totals=dict(db.execute("""SELECT count(*) AS operations,count(DISTINCT o.code) AS devices,
        COALESCE(sum(CASE WHEN o.previous_expires<=o.created_at THEN 1 ELSE 0 END),0) AS activations,
        COALESCE(sum(CASE WHEN o.previous_expires>o.created_at THEN 1 ELSE 0 END),0) AS renewals
        FROM monthly_operations o WHERE """+condition,params).fetchone())
    groups=[dict(r) for r in db.execute("""SELECT o.group_id,COALESCE(g.name,CASE WHEN o.group_id IS NULL THEN 'WhoVision' ELSE 'Revenda '+CAST(o.group_id AS TEXT) END) AS name,
        count(*) AS operations,count(DISTINCT o.code) AS devices,
        sum(CASE WHEN o.previous_expires<=o.created_at THEN 1 ELSE 0 END) AS activations,
        sum(CASE WHEN o.previous_expires>o.created_at THEN 1 ELSE 0 END) AS renewals
        FROM monthly_operations o LEFT JOIN client_groups g ON g.id=o.group_id WHERE """+condition+
        " GROUP BY o.group_id ORDER BY operations DESC,name",params)]
    pages=max(1,(totals["operations"]+49)//50)
    page=min(page,pages)
    history=[dict(r) for r in db.execute("""SELECT o.code,o.group_id,o.created_at,o.previous_expires,o.expires,
        COALESCE(g.name,CASE WHEN o.group_id IS NULL THEN 'WhoVision' ELSE 'Revenda '+CAST(o.group_id AS TEXT) END) AS reseller,
        CASE WHEN o.previous_expires<=o.created_at THEN 'activation' ELSE 'renewal' END AS kind
        FROM monthly_operations o LEFT JOIN client_groups g ON g.id=o.group_id WHERE """+condition+
        " ORDER BY o.created_at DESC,o.id DESC LIMIT 50 OFFSET ?",[*params,(page-1)*50])]
    active_where,active_args=predicate("m.group_id")
    active=dict(db.execute("""SELECT count(*) AS total,
        COALESCE(sum(CASE WHEN m.category='annual' THEN 1 ELSE 0 END),0) AS annual,
        COALESCE(sum(CASE WHEN m.category='monthly' THEN 1 ELSE 0 END),0) AS monthly,
        COALESCE(sum(CASE WHEN m.category='trial' THEN 1 ELSE 0 END),0) AS trial
        FROM devices d LEFT JOIN client_meta m ON m.code=d.code
        WHERE d.expires>? AND d.blocked=0 AND COALESCE(m.archived,0)=0 AND """+active_where,[now,*active_args]).fetchone())
    return {"period":period,"scope":scope,"choices":choices,"totals":totals,"groups":groups,"history":history,
        "active":active,"page":page,"pages":pages,"timezone":"UTC-03:00"}

TRIAL_DAYS=7

def trial_snapshot(db,group,now):
    enabled=group is None or annual_enabled(db,group) or monthly_enabled(db,group)
    rows=[dict(r) for r in db.execute("""SELECT d.code,d.name,d.expires,COALESCE(m.category,'unclassified') AS category
        FROM devices d LEFT JOIN client_meta m ON m.code=d.code LEFT JOIN trial_operations t ON t.code=d.code
        WHERE (? IS NULL OR m.group_id=?) AND d.expires=0 AND d.blocked=0 AND COALESCE(m.archived,0)=0
        AND t.code IS NULL AND COALESCE(m.category,'unclassified')='unclassified' ORDER BY d.seen DESC""",(group,group))]
    return {"enabled":enabled,"days":TRIAL_DAYS,"eligible":rows if enabled else []}

def trial_activate(db,data,actor,now,group=None):
    code=data.get("code");request=data.get("request_id");name=data.get("name")
    if not isinstance(code,str) or not re.fullmatch(r"[0-9A-F]{10}",code):raise ValueError("Dispositivo inválido")
    if not isinstance(request,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,100}",request):raise ValueError("Identificador inválido")
    if not isinstance(name,str) or not 1<=len(name.strip())<=100:raise ValueError("Informe o nome do cliente")
    row=db.execute("""SELECT d.expires,d.blocked,COALESCE(m.archived,0) AS archived,m.group_id,
        COALESCE(m.category,'unclassified') AS category FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
    if not row or (group is not None and row["group_id"]!=group):raise PermissionError("Cliente não autorizado")
    if group is not None and not (annual_enabled(db,group) or monthly_enabled(db,group)):raise PermissionError("Nenhuma modalidade comercial autorizada")
    existing=db.execute("SELECT * FROM trial_operations WHERE code=? OR request_id=?",(code,request)).fetchone()
    if existing:
        if existing["code"]==code and existing["request_id"]==request and existing["actor"]==actor and existing["group_id"]==row["group_id"]:
            return {"ok":True,"expires":existing["expires"],"replayed":True}
        raise ValueError("Este dispositivo já utilizou o teste gratuito ou identificador repetido")
    request_used_elsewhere(db,request,"trial_operations")
    if row["expires"] or row["blocked"] or row["archived"] or row["category"]!="unclassified":
        raise ValueError("Teste disponível somente para dispositivos novos, sem licença anterior")
    expires=now+TRIAL_DAYS*86400
    db.execute("UPDATE devices SET name=?,expires=? WHERE code=?",(name.strip(),expires,code))
    db.execute("INSERT INTO client_meta(code,category) VALUES (?,'trial') ON CONFLICT(code) DO UPDATE SET category='trial'",(code,))
    db.execute("DELETE FROM claimable_devices WHERE code=?",(code,))
    db.execute("INSERT INTO trial_operations VALUES (?,?,?,?,?,?)",(code,request,row["group_id"],actor,now,expires))
    if row["group_id"] is not None:
        db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",(row["group_id"],actor,"Teste gratuito de 7 dias: "+code,now))
    return {"ok":True,"expires":expires,"replayed":False}

FREE_TRIAL_GRACE_DAYS=30

def free_trial_row(db,code):
    try:
        return db.execute("SELECT * FROM free_trials WHERE code=?",(code,)).fetchone()
    except Exception:
        return None

def free_trial_public(db,code,now):
    row=free_trial_row(db,code)
    if not row:return None
    state=row["state"]
    if state=="active" and row["expires_at"]<=now:state="expired"
    return {"state":state,"started_at":row["started_at"],"expires_at":row["expires_at"],
            "grace_until":row["grace_until"],
            "remaining_seconds":max(0,row["expires_at"]-now) if state=="active" else 0,
            "converted":state=="converted"}

def start_free_trial(db,code,mac_hash,list_hash,source,now):
    """7 dias com a própria lista, sem dono: nenhum painel vê ou cobra."""
    if source not in ("xtream","m3u"):raise ValueError("Tipo de lista inválido")
    if not re.fullmatch(r"[0-9a-f]{64}",mac_hash or "") or not re.fullmatch(r"[0-9a-f]{64}",list_hash or ""):
        raise ValueError("Identidade do teste inválida")
    row=db.execute("""SELECT d.expires,d.name,d.blocked,m.code AS meta_code,m.group_id,
        COALESCE(m.category,'unclassified') AS category,COALESCE(m.archived,0) AS archived
        FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
    if not row:raise PermissionError("Aparelho não encontrado. Confira o MAC e o código de vínculo.")
    if row["blocked"] or row["archived"]:raise PermissionError("Este aparelho está bloqueado.")
    if free_trial_row(db,code) or db.execute("SELECT 1 FROM trial_operations WHERE code=?",(code,)).fetchone():
        raise PermissionError("Este aparelho já utilizou o teste grátis de 7 dias.")
    if db.execute("SELECT 1 FROM free_trials WHERE mac_hash=? OR list_hash=?",(mac_hash,list_hash)).fetchone():
        raise PermissionError("Esta lista ou aparelho já utilizou o teste grátis de 7 dias.")
    if row["expires"]>now:
        raise PermissionError("Este aparelho já está ativado; o teste grátis não é necessário.")
    if row["meta_code"] is not None and row["group_id"] is not None:
        raise PermissionError("Este aparelho já está vinculado a uma revenda. Ative pelo plano mensal.")
    if row["category"] not in ("unclassified",):
        raise PermissionError("Este aparelho já possui um plano. Fale com quem vendeu o acesso.")
    expires=now+TRIAL_DAYS*86400
    grace=expires+FREE_TRIAL_GRACE_DAYS*86400
    db.execute("INSERT INTO free_trials(code,mac_hash,list_hash,source,state,started_at,expires_at,grace_until) VALUES (?,?,?,?,'active',?,?,?)",
               (code,mac_hash,list_hash,source,now,expires,grace))
    db.execute("INSERT INTO trial_operations VALUES (?,?,?,?,?,?)",
               (code,"free-trial-"+code,None,"free-trial",now,expires))
    db.execute("""INSERT INTO client_meta(code,group_id,category) VALUES (?,NULL,'free_trial')
        ON CONFLICT(code) DO UPDATE SET group_id=NULL,category='free_trial'""",(code,))
    db.execute("UPDATE devices SET expires=?,name=CASE WHEN name='' THEN 'Teste grátis' ELSE name END WHERE code=?",(expires,code))
    db.execute("DELETE FROM claimable_devices WHERE code=?",(code,))
    return {"ok":True,"expires":expires,"started_at":now,"grace_until":grace,"replayed":False}

def convert_free_trial(db,code,group,actor,now,request_id):
    """Vínculo e cobrança só agora: trial sem dono vira mensal da revenda."""
    row=free_trial_row(db,code)
    if not row or row["state"]=="converted":return None
    if now>row["grace_until"]:
        raise PermissionError("O período para converter o teste grátis terminou. Cadastre o aparelho novamente.")
    db.execute("UPDATE client_meta SET group_id=? WHERE code=?",(group,code))
    result=monthly_activate(db,{"code":code,"request_id":request_id},actor,now,group,allow_unenabled=True)
    db.execute("UPDATE free_trials SET state='converted',converted_group=?,converted_at=? WHERE code=?",
               (group,now,code))
    if group is not None:
        db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",
                   (group,actor,"Conversão do teste grátis para mensal: "+code,now))
    return result

def provider_activate_paid(db,code,group,now):
    """Login com código de provedor é ativação paga mensal daquela revenda.

    O teste grátis não nasce aqui: ele é só com a própria lista em /ativar,
    sem dono. Aparelho já mensal ativo da mesma revenda não cobra de novo;
    trial sem dono converte (vínculo + crédito) somente neste momento.
    """
    row=db.execute("""SELECT d.expires,d.name,d.blocked,m.code AS meta_code,m.group_id,
        COALESCE(m.category,'unclassified') AS category,COALESCE(m.archived,0) AS archived
        FROM devices d LEFT JOIN client_meta m ON m.code=d.code WHERE d.code=?""",(code,)).fetchone()
    if not row or row["blocked"] or row["archived"]:
        raise PermissionError("Dispositivo bloqueado no painel.")
    owner=row["group_id"] or 0
    if row["category"]=="free_trial":
        if row["meta_code"] is not None and owner not in (0,group):
            raise PermissionError("MAC já cadastrado por outro usuário.")
        converted=convert_free_trial(db,code,group or None,"provider-login",now,
                                     "provider-paid-"+code+"-"+str(now))
        if converted:return converted
    if row["meta_code"] is not None and owner!=group:
        raise PermissionError("MAC já cadastrado por outro usuário.")
    if row["expires"]>now and row["category"] in ("monthly","annual","trial"):
        if row["category"]=="trial":
            # Trial legado de revenda converte para mensal na ativação paga.
            return monthly_activate(db,{"code":code,"request_id":"provider-paid-"+code+"-"+str(now)},
                                    "provider-login",now,group or None,allow_unenabled=True)
        return {"ok":True,"expires":row["expires"],"replayed":True}
    if row["expires"] and row["expires"]<=now and row["category"] in ("monthly","annual"):
        raise PermissionError("A licença deste aparelho venceu. Renove o plano mensal no painel.")
    if group and financial_blocked(db,group,now):
        raise PermissionError("A revenda deste aparelho está suspensa.")
    if row["category"]=="monthly" and not db.execute("SELECT 1 FROM monthly_operations WHERE code=?",(code,)).fetchone():
        db.execute("UPDATE client_meta SET category='unclassified' WHERE code=?",(code,))
    elif row["category"] not in ("unclassified","trial"):
        raise PermissionError("Este aparelho já possui cadastro de outra modalidade. Consulte o painel.")
    db.execute("INSERT INTO client_meta(code,group_id,category) VALUES (?,?,'unclassified') ON CONFLICT(code) DO UPDATE SET group_id=excluded.group_id",
               (code,group or None))
    return monthly_activate(db,{"code":code,"request_id":"provider-paid-"+code+"-"+str(now)},
                            "provider-login",now,group or None,allow_unenabled=True)

def provider_start_trial(db,code,group,now):
    # Compatibilidade: login de provedor não cria mais trial vinculado.
    return provider_activate_paid(db,code,group,now)


def _terms(db,group):
    row=db.execute("SELECT * FROM billing_terms WHERE group_id=?",(group,)).fetchone()
    if not row:return None
    out=dict(row);extra=db.execute("SELECT min_cents,courtesy,first_due FROM billing_ativos_terms WHERE group_id=?",(group,)).fetchone()
    out.update(dict(extra) if extra else {"min_cents":0,"courtesy":0,"first_due":None});return out

def ativos_total(quantity,terms):
    # Sistema de ativos: fatura = ativos x preco, com minimo mensal e cortesia.
    if not terms or terms.get("courtesy"):return 0
    total=quantity*terms["unit_cents"]
    if quantity>0:total=max(total,terms.get("min_cents") or 0)
    return total

def tvs_status(db,group,now):
    row=db.execute("""WITH RECURSIVE subtree(id) AS (
        SELECT ? UNION SELECT p.group_id FROM reseller_parents p JOIN subtree s ON p.parent_id=s.id)
        SELECT count(*) AS cadastradas,
        COALESCE(sum(CASE WHEN d.expires>? AND d.blocked=0 THEN 1 ELSE 0 END),0) AS funcionando,
        COALESCE(sum(CASE WHEN d.expires>? AND d.expires<=? AND d.blocked=0 THEN 1 ELSE 0 END),0) AS vencem_7d,
        COALESCE(sum(CASE WHEN d.expires<=? THEN 1 ELSE 0 END),0) AS vencidas
        FROM devices d JOIN client_meta m ON m.code=d.code
        WHERE m.group_id IN (SELECT id FROM subtree) AND m.archived=0 AND m.category IN ('monthly','annual')""",
        (group,now,now,now+7*86400,now)).fetchone()
    out=dict(row);out["pct_em_dia"]=round(100*out["funcionando"]/out["cadastradas"]) if out["cadastradas"] else 100
    return out

def billable_network(db,group,now):
    """Monthly category only; an expired or manually blocked device remains billable until archived."""
    row=db.execute("""WITH RECURSIVE subtree(id) AS (
        SELECT ? UNION SELECT p.group_id FROM reseller_parents p JOIN subtree s ON p.parent_id=s.id)
        SELECT count(*) AS registered,
            COALESCE(sum(CASE WHEN u.registered_at<=? AND u.first_used_at IS NOT NULL AND u.first_used_at<=? THEN 1 ELSE 0 END),0) AS billable,
            COALESCE(sum(CASE WHEN u.registered_at<=? AND u.first_used_at IS NOT NULL AND u.first_used_at<=? AND m.group_id=? THEN 1 ELSE 0 END),0) AS direct
        FROM devices d JOIN client_meta m ON m.code=d.code LEFT JOIN billing_device_usage u ON u.code=d.code
        WHERE m.group_id IN (SELECT id FROM subtree) AND m.category='monthly' AND m.archived=0""",
        (group,now-12*3600,now,now-12*3600,now,group)).fetchone()
    return dict(row,excluded=row["registered"]-row["billable"],subordinate=row["billable"]-row["direct"])

def billing_forecast(db,group,now,terms):
    usage=billable_network(db,group,now)
    current=datetime.fromtimestamp(now,timezone(timedelta(hours=-3)))
    period=current.strftime('%Y-%m')
    day=terms["due_day"] if terms else None
    auto=db.execute("SELECT next_due FROM billing_automation WHERE group_id=? AND enabled=1",(group,)).fetchone()
    due=auto["next_due"] if auto and terms and terms["basis"]=="active_network" else (f"{period}-{day:02d}" if day else None)
    if due:period=due[:7]
    return dict(usage,period=period,due_date=due,
        unit_cents=terms["unit_cents"] if terms and terms["basis"]=="active_network" else None,
        total_cents=ativos_total(usage["billable"],terms) if terms and terms["basis"]=="active_network" else None,min_cents=terms.get("min_cents") if terms else None,courtesy=bool(terms.get("courtesy")) if terms else False)

def billing_scope(db,viewer,group):
    if type(group) is not int or not 1<=group<=2**63-1:raise ValueError("Revenda inválida")
    if viewer is not None and viewer!=group and not can_manage(db,group,viewer):raise PermissionError("Financeiro não autorizado")
    if not db.execute("SELECT 1 FROM reseller_accounts WHERE group_id=?",(group,)).fetchone():raise ValueError("Revenda não encontrada")

def billing_invoice(db,row,now):
    payments=[dict(r) for r in db.execute("""SELECT p.id,p.amount_cents,p.method,p.reference,p.created_at,
        a.receiver_name AS recorded_by,
        CASE WHEN x.bank_id IS NOT NULL THEN 'manual_endtoend' ELSE 'manual' END AS confirmation_mode,
        x.bank_id AS bank_id
        FROM invoice_payments p LEFT JOIN invoice_receipt_audit a ON a.payment_id=p.id
        LEFT JOIN pix_reconciliations x ON x.payment_id=p.id
        WHERE p.invoice_id=? ORDER BY p.id""",(row["id"],))]
    paid=sum(p["amount_cents"] for p in payments)
    today=datetime.fromtimestamp(now,timezone(timedelta(hours=-3))).date().isoformat()
    return dict(row,paid_cents=paid,balance_cents=row["total_cents"]-paid,payments=payments,
        status="paid" if paid==row["total_cents"] else "overdue" if today>row["due_date"] else "partial" if paid else "open")

def billing_snapshot(db,viewer,group,now):
    choices=[{"id":r["group_id"],"name":r["name"]} for r in network(db,viewer) if viewer is None or r["parent_id"]==viewer]
    if viewer is not None:
        own=db.execute("SELECT name FROM client_groups WHERE id=?",(viewer,)).fetchone()
        choices.insert(0,{"id":viewer,"name":own[0]})
    if group is None:group=choices[0]["id"] if choices else None
    result={"choices":choices,"group_id":group,"can_write":viewer is None,"terms":None,"invoices":[]}
    if group is None:return result
    billing_scope(db,viewer,group)
    result["can_receive"]=viewer!=group and parent_of(db,group)==viewer
    creditor=parent_of(db,group)
    creditor_name=db.execute("SELECT name FROM client_groups WHERE id=?",(creditor,)).fetchone() if creditor is not None else None
    result["creditor_name"]="WhoVision" if creditor is None else creditor_name[0] if creditor_name else "Credor não encontrado"
    terms=_terms(db,group)
    result["terms"]=dict(terms) if terms else None
    result["forecast"]=billing_forecast(db,group,now,terms)
    automation=db.execute("SELECT * FROM billing_automation WHERE group_id=?",(group,)).fetchone()
    result["automation"]=dict(automation) if automation else None
    result["financial_blocked"]=financial_blocked(db,group,now)
    result["manual_financial_block"]=bool(manual_financial_block(db,group))
    result["closures"]=[dict(r) for r in db.execute("SELECT period,due_date,state,captured_at FROM billing_closures WHERE group_id=? ORDER BY period DESC LIMIT 24",(group,))]
    result["invoices"]=[billing_invoice(db,r,now) for r in db.execute("SELECT * FROM monthly_invoices WHERE group_id=? ORDER BY period DESC LIMIT 120",(group,))]
    if viewer==group or result["can_receive"]:
        for invoice in result["invoices"]:
            invoice["pix_issuances"]=[dict(r) for r in db.execute("""SELECT txid,recipient_name,key_mask,amount_cents,created_at
                FROM pix_code_issuances WHERE invoice_id=? ORDER BY created_at DESC,rowid DESC LIMIT 10""",(invoice["id"],))]
    return result

def billing_preview(db,group,period,now):
    billing_scope(db,None,group)
    if not isinstance(period,str) or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])',period):raise ValueError("Competência inválida")
    tz=timezone(timedelta(hours=-3))
    year,month=map(int,period.split('-'))
    start=int(datetime(year,month,1,tzinfo=tz).timestamp())
    year,month=year+(month==12),1 if month==12 else month+1
    end=int(datetime(year,month,1,tzinfo=tz).timestamp())
    terms=_terms(db,group)
    if not terms:raise ValueError("Configure o preço e a forma de cobrança primeiro")
    if terms["basis"]=="active_network":
        forecast=billing_forecast(db,group,now,terms)
        if period!=forecast["period"]:raise ValueError("Selecione a competência do próximo vencimento; não reconstruímos contagens passadas")
        if forecast["total_cents"]>10**14:raise ValueError("Total acima do limite")
        return {"group_id":group,"period":period,"basis":"active_network","quantity":forecast["billable"],"unit_cents":terms["unit_cents"],"min_cents":terms.get("min_cents",0),"courtesy":bool(terms.get("courtesy")),"total_cents":forecast["total_cents"],"due_date":forecast["due_date"],"issued":bool(db.execute("SELECT 1 FROM monthly_invoices WHERE group_id=? AND period=?",(group,period)).fetchone())}
    if end>now:raise ValueError("Somente competências encerradas podem ser faturadas")
    counts=db.execute("SELECT count(*) AS operations,count(DISTINCT code) AS devices FROM monthly_operations WHERE group_id=? AND created_at>=? AND created_at<?",(group,start,end)).fetchone()
    qty=counts[terms["basis"]];total=ativos_total(qty,terms)
    if total>10**14:raise ValueError("Total acima do limite")
    return {"group_id":group,"period":period,"basis":terms["basis"],"quantity":qty,"unit_cents":terms["unit_cents"],"total_cents":total,
        "due_date":f"{year:04d}-{month:02d}-{terms['due_day']:02d}","operations":counts["operations"],"devices":counts["devices"],
        "issued":bool(db.execute("SELECT 1 FROM monthly_invoices WHERE group_id=? AND period=?",(group,period)).fetchone())}

def billing_change(db,viewer,data,now):
    group=data.get("group_id");billing_scope(db,viewer,group)
    action=data.get("action")
    if action in ("payment","pix_reconcile"):
        if viewer==group or parent_of(db,group)!=viewer:
            raise PermissionError("Somente o credor direto pode registrar recebimentos")
    elif viewer is not None:
        raise PermissionError("Somente o administrador configura condições comerciais")
    if action=="automation":
        enabled=data.get("enabled")
        if type(enabled) is not bool:raise ValueError("Escolha habilitado ou desabilitado")
        terms=_terms(db,group)
        if enabled and (not terms or terms["basis"]!="active_network"):raise ValueError("Configure cobrança por TVs da rede primeiro")
        prior=db.execute("SELECT * FROM billing_automation WHERE group_id=?",(group,)).fetchone()
        if enabled and prior and prior["enabled"]:return {"ok":True}
        due=next_billing_due(now,terms["due_day"]) if enabled else (prior["next_due"] if prior else "")
        db.execute("INSERT INTO billing_automation VALUES (?,?,?) ON CONFLICT(group_id) DO UPDATE SET enabled=excluded.enabled,next_due=excluded.next_due",(group,int(enabled),due))
        return {"ok":True}
    if action=="terms":
        cents=data.get("unit_cents");basis=data.get("basis");day=data.get("due_day")
        min_cents=data.get("min_cents",0);courtesy=data.get("courtesy",False);note=data.get("note");first_due=data.get("first_due")
        if first_due is not None:
            if not isinstance(first_due,str) or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])',first_due):raise ValueError("Data da primeira fatura inválida")
            day=int(first_due[8:10])
        if type(min_cents) is not int or not 0<=min_cents<=100000000000 or type(courtesy) is not bool:raise ValueError("Mínimo mensal ou cortesia inválido")
        if note is not None and (not isinstance(note,str) or len(note.strip())>500):raise ValueError("Observação inválida")
        if (courtesy or cents==0) and not (note and note.strip()) and not db.execute("SELECT 1 FROM reseller_profiles WHERE group_id=? AND note<>''",(group,)).fetchone():
            raise ValueError("Observação obrigatória quando a revenda fica sem valor (cortesia ou preço zero)")
        if monthly_day_wallet(db,group)["enabled"] or db.execute("""WITH RECURSIVE subtree(id) AS (
            SELECT ? UNION SELECT p.group_id FROM reseller_parents p JOIN subtree s ON p.parent_id=s.id)
            SELECT 1 FROM monthly_day_events WHERE event_type='monthly_credit_add' AND group_id IN (SELECT id FROM subtree)
            LIMIT 1""",(group,)).fetchone():
            raise ValueError("Rede possui carteira mensal pré-paga; não adicione cobrança por fatura")
        if type(cents) is not int or not 0<=cents<=100000000 or basis not in ("operations","devices","active_network") or type(day) is not int or not 1<=day<=31:raise ValueError("Preço, forma de cobrança ou vencimento inválido")
        auto=db.execute("SELECT enabled FROM billing_automation WHERE group_id=?",(group,)).fetchone()
        if auto and auto["enabled"]:raise ValueError("Desative o fechamento automático antes de alterar as condições")
        db.execute("""INSERT INTO billing_terms VALUES (?,?,?,?,?) ON CONFLICT(group_id) DO UPDATE SET
            unit_cents=excluded.unit_cents,basis=excluded.basis,due_day=excluded.due_day,updated_at=excluded.updated_at""",
            (group,cents,basis,day,now))
        db.execute("""INSERT INTO billing_ativos_terms VALUES (?,?,?,?) ON CONFLICT(group_id) DO UPDATE SET
            min_cents=excluded.min_cents,courtesy=excluded.courtesy,first_due=excluded.first_due""",
            (group,min_cents,int(courtesy),first_due))
        if note is not None:
            db.execute("INSERT INTO reseller_profiles(group_id,phone,created_at,note) VALUES (?,'',?,?) ON CONFLICT(group_id) DO UPDATE SET note=excluded.note",(group,now,note.strip()))
        return {"ok":True}
    if action in ("preview","issue"):
        p=billing_preview(db,group,data.get("period"),now)
        if action=="preview":return p
        if p["issued"]:raise ValueError("Já existe fatura desta competência")
        if not p["quantity"] and not p.get("courtesy"):raise ValueError("Nenhuma TV ou operação faturável nesta competência")
        expected=data.get("expected")
        if not isinstance(expected,dict) or any(expected.get(k)!=p[k] for k in ("basis","quantity","unit_cents","total_cents","due_date")):raise ValueError("Prévia alterada; consulte novamente")
        ident=db.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(group,p["period"],p["basis"],p["quantity"],p["unit_cents"],p["total_cents"],p["due_date"],now)).lastrowid
        if p["basis"]=="active_network":
            auto=db.execute("SELECT next_due FROM billing_automation WHERE group_id=? AND enabled=1",(group,)).fetchone()
            if auto and auto["next_due"]==p["due_date"]:
                db.execute("INSERT OR IGNORE INTO billing_closures VALUES (?,?,?,?,?,?)",(group,p["period"],p["due_date"],"closed",ident,now))
        return {"ok":True,"invoice_id":ident}
    if action=="pix_reconcile":
        ident=data.get("invoice_id");amount=data.get("amount_cents");bank_id=data.get("bank_id")
        if data.get("confirmed") is not True:raise ValueError("Confirme o recebimento no extrato bancário")
        if type(ident) is not int or type(amount) is not int or amount<1 or not isinstance(bank_id,str) or not re.fullmatch(r'E[A-Za-z0-9]{31}',bank_id):raise ValueError("Informe valor e identificador EndToEnd do Pix válidos")
        row=db.execute("SELECT * FROM monthly_invoices WHERE id=? AND group_id=?",(ident,group)).fetchone()
        if not row:raise PermissionError("Fatura não autorizada")
        existing=db.execute("SELECT * FROM pix_reconciliations WHERE bank_id=?",(bank_id,)).fetchone()
        if existing:
            if (existing["invoice_id"],existing["amount_cents"])!=(ident,amount):raise ValueError("Pix já conciliado em outra operação")
            return {"ok":True,"replayed":True}
        if db.execute("SELECT 1 FROM invoice_payments WHERE method='pix' AND instr(reference,?)>0",(bank_id,)).fetchone():raise ValueError("Identificador já registrado em pagamento manual; confira o histórico")
        request="pix-reconcile-"+hashlib.sha256(bank_id.encode()).hexdigest()
        result=billing_change(db,viewer,{"action":"payment","group_id":group,"invoice_id":ident,"amount_cents":amount,"method":"pix","reference":"Pix conferido: "+bank_id,"request_id":request},now)
        payment=db.execute("SELECT id FROM invoice_payments WHERE request_id=?",(request,)).fetchone()
        db.execute("INSERT INTO pix_reconciliations VALUES (?,?,?,?,?)",(bank_id,ident,payment[0],amount,now))
        return result
    if action=="payment":
        ident=data.get("invoice_id");amount=data.get("amount_cents");method=data.get("method");reference=data.get("reference","");request=data.get("request_id")
        if type(ident) is not int or type(amount) is not int or amount<1 or method not in ("pix","cash","transfer","card","other") or not isinstance(reference,str) or not 1<=len(reference.strip())<=250 or not isinstance(request,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,100}',request):raise ValueError("Dados de pagamento inválidos")
        row=db.execute("SELECT * FROM monthly_invoices WHERE id=? AND group_id=?",(ident,group)).fetchone()
        if not row:raise PermissionError("Fatura não autorizada")
        existing=db.execute("SELECT * FROM invoice_payments WHERE request_id=?",(request,)).fetchone()
        if existing:
            if (existing["invoice_id"],existing["amount_cents"],existing["method"],existing["reference"])!=(ident,amount,method,reference.strip()):raise ValueError("Identificador já utilizado")
            return {"ok":True,"replayed":True}
        request_used_elsewhere(db,request,"invoice_payments")
        if method=="pix":
            for bank_id in re.findall(r'E[A-Za-z0-9]{31}',reference):
                if db.execute("SELECT 1 FROM pix_reconciliations WHERE bank_id=?",(bank_id,)).fetchone() or db.execute("SELECT 1 FROM invoice_payments WHERE method='pix' AND instr(reference,?)>0",(bank_id,)).fetchone():
                    raise ValueError("Pix já registrado; confira o histórico")
        if amount>billing_invoice(db,row,now)["balance_cents"]:raise ValueError("Pagamento excede saldo em aberto")
        payment_id=db.execute("INSERT INTO invoice_payments(invoice_id,request_id,amount_cents,method,reference,created_at) VALUES (?,?,?,?,?,?)",(ident,request,amount,method,reference.strip(),now)).lastrowid
        receiver=db.execute("SELECT name FROM client_groups WHERE id=?",(viewer,)).fetchone() if viewer is not None else None
        receiver_name="WhoVision" if viewer is None else receiver[0] if receiver else "Revenda não encontrada"
        db.execute("INSERT INTO invoice_receipt_audit VALUES (?,?,?,?)",(payment_id,viewer,receiver_name,now))
        if row["basis"]=="active_network" and billing_invoice(db,row,now)["balance_cents"]==0:
            settle_billing_cycle(db,group,row,now)
        return {"ok":True,"replayed":False}
    raise ValueError("Ação inválida")


def _home_snapshot(db,viewer,now,cards=None):
    """Dados reais do Inicio (padrao ativos), sempre no escopo do viewer.

    viewer None = Administrador (toda a rede); revenda = ela + sub-revendas.
    Nenhum numero ficticio: tudo vem de devices/client_meta/operacoes.
    """
    rows=network(db,viewer)
    if viewer is None:
        scope_ids=[r["group_id"] for r in rows]
        direct=[r for r in rows if r["parent_id"] is None]
    else:
        scope_ids=[viewer]+[r["group_id"] for r in rows]
        direct=[r for r in rows if r["parent_id"]==viewer]
    scope=set(scope_ids)
    def in_scope(gid): return gid in scope
    # TVs funcionando agora
    if viewer is not None:
        tvs=tvs_status(db,viewer,now)
    else:
        row=db.execute("""SELECT count(*) AS cadastradas,
            COALESCE(sum(CASE WHEN d.expires>? AND d.blocked=0 THEN 1 ELSE 0 END),0) AS funcionando,
            COALESCE(sum(CASE WHEN d.expires>? AND d.expires<=? AND d.blocked=0 THEN 1 ELSE 0 END),0) AS vencem_7d,
            COALESCE(sum(CASE WHEN d.expires<=? THEN 1 ELSE 0 END),0) AS vencidas
            FROM devices d JOIN client_meta m ON m.code=d.code
            WHERE m.archived=0 AND m.category IN ('monthly','annual')""",
            (now,now,now+7*86400,now)).fetchone()
        tvs=dict(row);tvs["pct_em_dia"]=round(100*tvs["funcionando"]/tvs["cadastradas"]) if tvs["cadastradas"] else 100
    # Para a fatura / minha fatura prevista
    if viewer is not None:
        terms=_terms(db,viewer);fc=billing_forecast(db,viewer,now,terms)
        fatura={"ativos":fc["billable"],"em_teste":fc["excluded"],"total_cents":fc["total_cents"],
                "due_date":fc["due_date"],"unit_cents":fc["unit_cents"],"min_cents":fc.get("min_cents"),
                "courtesy":fc.get("courtesy",False),"registered":fc["registered"]}
    else:
        ativos=teste=total=0;due=None
        for c in (cards or []):
            f=c.get("forecast") or {}
            ativos+=f.get("billable",0);teste+=f.get("excluded",0)
            if f.get("total_cents"):total+=f["total_cents"]
            if f.get("due_date") and (due is None or f["due_date"]<due):due=f["due_date"]
        fatura={"ativos":ativos,"em_teste":teste,"total_cents":total or None,"due_date":due,
                "unit_cents":None,"min_cents":None,"courtesy":False,"registered":ativos+teste}
    annual=db.execute("""SELECT count(*) FROM devices d JOIN client_meta m ON m.code=d.code
        WHERE m.archived=0 AND m.category='annual' AND d.expires>? AND d.blocked=0""",(now,)).fetchone()[0] if viewer is None else db.execute(
        """WITH RECURSIVE subtree(id) AS (SELECT ? UNION SELECT p.group_id FROM reseller_parents p JOIN subtree s ON p.parent_id=s.id)
        SELECT count(*) FROM devices d JOIN client_meta m ON m.code=d.code
        WHERE m.group_id IN (SELECT id FROM subtree) AND m.archived=0 AND m.category='annual' AND d.expires>? AND d.blocked=0""",(viewer,now)).fetchone()[0]
    fatura["anuais"]=annual
    # Precisa de voce: sub-revendas diretas com creditos acabando (<5)
    low=[{"group_id":r["group_id"],"name":r["name"],"balance":r["balance"]} for r in direct if r["balance"]<5]
    # Online agora (ultimos 10 min) no escopo
    online=0;recent=[]
    try:
        q="""SELECT d.code,d.name,d.seen,m.group_id,g.name AS group_name FROM devices d
             JOIN client_meta m ON m.code=d.code LEFT JOIN client_groups g ON g.id=m.group_id
             WHERE m.archived=0 AND d.seen>=?"""
        for r in db.execute(q,(now-600,)):
            if viewer is None or in_scope(r["group_id"]):online+=1
    except Exception:
        online=0
    # Ativacoes por mes (6 meses) e ultimos cadastros
    tz=timezone(timedelta(hours=-3));cur=datetime.fromtimestamp(now,tz)
    months=[]
    y,m=cur.year,cur.month
    for i in range(5,-1,-1):
        yy,mm=y,m-i
        while mm<=0:mm+=12;yy-=1
        months.append(f"{yy:04d}-{mm:02d}")
    acts={k:0 for k in months}
    try:
        for r in db.execute("""SELECT strftime('%Y-%m',created_at,'unixepoch','-3 hours') AS ym,group_id,count(*) AS n
                               FROM monthly_operations GROUP BY ym,group_id"""):
            if r["ym"] in acts and (viewer is None or in_scope(r["group_id"])):acts[r["ym"]]+=r["n"]
    except Exception:
        pass
    try:
        for r in db.execute("""SELECT u.code,u.registered_at,d.name,m.group_id,g.name AS group_name
                               FROM billing_device_usage u JOIN devices d ON d.code=u.code
                               JOIN client_meta m ON m.code=u.code LEFT JOIN client_groups g ON g.id=m.group_id
                               WHERE m.archived=0 ORDER BY u.registered_at DESC LIMIT 60"""):
            if viewer is None or in_scope(r["group_id"]):
                recent.append({"code":r["code"],"name":r["name"],"group_name":r["group_name"] or "WhoVision","registered_at":r["registered_at"]})
            if len(recent)>=6:break
    except Exception:
        recent=[]
    top=sorted(direct,key=lambda r:(-(r["total_clients"] or 0),r["name"].lower()))[:6]
    plano={"tvs_ativo":fatura["registered"],"tvs_anual":annual,
           "trabalha":"Os dois" if viewer is None or (annual_enabled(db,viewer) and monthly_enabled(db,viewer)) else
                     "Créditos anuais" if viewer is not None and annual_enabled(db,viewer) else "Ativos",
           "creditos_anuais":balance(db,viewer) if viewer is not None else None,
           "limite":(db.execute("SELECT max_active FROM monthly_limits WHERE group_id=?",(viewer,)).fetchone() or [None])[0] if viewer is not None else None}
    return {"updated_at":now,"tvs":tvs,"fatura":fatura,"precisa":low,"online_10min":online,
            "ativacoes_mes":acts[months[-1]],"ativacoes_6m":[{"month":k,"count":acts[k]} for k in months],
            "ultimos":recent,"top_sub":[{"group_id":r["group_id"],"name":r["name"],"tvs":r["total_clients"],"limite":r["monthly_limit"]} for r in top],
            "plano":plano}

def home_snapshot(db,viewer,now,cards=None):
    # Inicio nunca derruba o painel: sem snapshot, a UI usa os dados locais.
    try:
        return _home_snapshot(db,viewer,now,cards)
    except Exception:
        return None

def billing_overview(db,viewer,period,now,view='network',delegated=False):
    if not isinstance(period,str) or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])',period):raise ValueError("Competência inválida")
    if view not in ('network','receivables'):raise ValueError("Visão financeira inválida")
    rows=network(db,viewer)
    groups=[r for r in rows if (view=='network' and viewer is None) or r["parent_id"]==viewer]
    cards=[];outstanding=[]
    for g in groups:
        group=g["group_id"]
        terms=_terms(db,group)
        forecast=billing_forecast(db,group,now,terms)
        invoices=[billing_invoice(db,r,now) for r in db.execute("SELECT * FROM monthly_invoices WHERE group_id=? ORDER BY period DESC",(group,))]
        invoice=next((i for i in invoices if i["period"]==period),None)
        creditor=g["parent_id"]
        creditor_row=db.execute("SELECT name FROM client_groups WHERE id=?",(creditor,)).fetchone() if creditor is not None else None
        creditor_name="WhoVision" if creditor is None else creditor_row[0] if creditor_row else "Credor não encontrado"
        can_receive=not delegated and creditor==viewer
        cards.append({"group_id":group,"name":g["name"],"email":g["email"],"balance":g["balance"],
            "creditor_name":creditor_name,"can_receive":can_receive,
            "monthly_enabled":g["monthly_enabled"],"forecast":forecast if period==forecast["period"] else None,"invoice":invoice,"terms":dict(terms) if terms else None,
            "financial_blocked":financial_blocked(db,group,now)})
        for i in invoices:
            if i["balance_cents"]>0:outstanding.append(dict(i,name=g["name"],creditor_name=creditor_name,can_receive=can_receive))
    outstanding.sort(key=lambda i:i["due_date"])
    invoices=[g["invoice"] for g in cards if g["invoice"]]
    _direct=[c for c in cards if c["can_receive"]]
    _received=db.execute("""SELECT COALESCE(sum(p.amount_cents),0) FROM invoice_payments p
        JOIN monthly_invoices i ON i.id=p.invoice_id JOIN reseller_parents rp ON rp.group_id=i.group_id
        WHERE rp.parent_id IS ? AND strftime('%Y-%m',p.created_at,'unixepoch','-3 hours')=?""",(viewer,period)).fetchone()[0] if viewer is not None else db.execute(
        "SELECT COALESCE(sum(amount_cents),0) FROM invoice_payments WHERE strftime('%Y-%m',created_at,'unixepoch','-3 hours')=?",(period,)).fetchone()[0]
    _mine=None
    if viewer is not None:
        _t=_terms(db,viewer)
        _f=billing_forecast(db,viewer,now,_t)
        _mine={"total_cents":_f["total_cents"],"due_date":_f["due_date"],"billable":_f["billable"]}
    dashboard={"recebido_mes_cents":_received,
        "falta_receber_cents":sum(i["balance_cents"] for i in outstanding if i["can_receive"]),
        "atrasado_cents":sum(i["balance_cents"] for i in outstanding if i["can_receive"] and i["status"]=="overdue"),
        "atrasado_revendas":len({i["group_id"] for i in outstanding if i["can_receive"] and i["status"]=="overdue"}),
        "minha_fatura":_mine,
        "creditos_anuais":balance(db,viewer) if viewer is not None else None,
        "tvs_status":tvs_status(db,viewer,now) if viewer is not None else None,
        "home":home_snapshot(db,viewer,now,cards)}
    return {"period":period,"view":view,"dashboard":dashboard,"groups":cards,"outstanding":outstanding,"total_cents":sum(i["total_cents"] for i in invoices),
        "paid_cents":sum(i["paid_cents"] for i in invoices),"balance_cents":sum(i["balance_cents"] for i in invoices),
        "overdue_cents":sum(i["balance_cents"] for i in outstanding if i["status"]=="overdue"),
        "direct_outstanding_cents":sum(i["balance_cents"] for i in outstanding if i["can_receive"]),
        "direct_overdue_cents":sum(i["balance_cents"] for i in outstanding if i["can_receive"] and i["status"]=="overdue")}

BILLING_TZ=timezone(timedelta(hours=-3))

def _clamp_day(y,m,day):
    import calendar;return min(day,calendar.monthrange(y,m)[1])

def next_billing_due(now,day):
    current=datetime.fromtimestamp(now,BILLING_TZ)
    y,m=current.year,current.month
    if current.day>_clamp_day(y,m,day):y,m=y+(m==12),1 if m==12 else m+1
    return f"{y:04d}-{m:02d}-{_clamp_day(y,m,day):02d}"

def advance_billing_due(due,day):
    y,m=map(int,due[:7].split('-'))
    y,m=y+(m==12),1 if m==12 else m+1
    return f"{y:04d}-{m:02d}-{_clamp_day(y,m,day):02d}"

def manual_financial_block(db,group):
    row=db.execute("SELECT reason,actor,created_at FROM billing_manual_blocks WHERE group_id=?",(group,)).fetchone()
    return dict(row) if row else None

def set_manual_financial_block(db,group,viewer,enabled,reason,now):
    if not can_manage(db,group,viewer) or viewer==group:raise PermissionError("Somente o responsável autorizado pode alterar o bloqueio")
    if not db.execute("SELECT 1 FROM reseller_accounts WHERE group_id=?",(group,)).fetchone():raise ValueError("Revenda não encontrada")
    if type(enabled) is not bool or not isinstance(reason,str) or not 1<=len(reason.strip())<=240:raise ValueError("Informe um motivo de até 240 caracteres")
    actor="admin" if viewer is None else "reseller:"+str(viewer)
    previous=manual_financial_block(db,group)
    if previous and previous["actor"]=="admin" and viewer is not None:
        raise PermissionError("Somente o administrador pode alterar este bloqueio")
    # Administrator may take ownership of an existing direct-creditor block.
    if bool(previous)==enabled and not (enabled and viewer is None and previous["actor"]!="admin"):return False
    if enabled:
        db.execute("""INSERT INTO billing_manual_blocks VALUES (?,?,?,?)
            ON CONFLICT(group_id) DO UPDATE SET reason=excluded.reason,actor=excluded.actor,created_at=excluded.created_at""",(group,reason.strip(),actor,now))
    else:db.execute("DELETE FROM billing_manual_blocks WHERE group_id=?",(group,))
    db.execute("INSERT INTO reseller_audit(group_id,actor,action,created_at) VALUES (?,?,?,?)",(group,actor,("Bloqueio financeiro manual aplicado: " if enabled else "Bloqueio financeiro manual removido: ")+reason.strip(),now))
    return True

def financial_blocked(db,group,now):
    if group is None:return False
    if db.execute("""WITH RECURSIVE lineage(id) AS (
        SELECT ? UNION SELECT p.parent_id FROM reseller_parents p JOIN lineage l ON p.group_id=l.id WHERE p.parent_id IS NOT NULL)
        SELECT 1 FROM billing_manual_blocks WHERE group_id IN (SELECT id FROM lineage) LIMIT 1""",(group,)).fetchone():return True
    today=datetime.fromtimestamp(now,BILLING_TZ).date().isoformat()
    return bool(db.execute("""WITH RECURSIVE lineage(id) AS (
        SELECT ? UNION SELECT p.parent_id FROM reseller_parents p JOIN lineage l ON p.group_id=l.id WHERE p.parent_id IS NOT NULL)
        SELECT 1 FROM billing_closures c JOIN monthly_invoices i ON i.id=c.invoice_id
        WHERE c.group_id IN (SELECT id FROM lineage) AND c.state='closed' AND i.due_date<?
        AND i.total_cents>COALESCE((SELECT sum(p.amount_cents) FROM invoice_payments p WHERE p.invoice_id=i.id),0) LIMIT 1""",(group,today)).fetchone())

def device_financial_blocked(db,code,now):
    row=db.execute("SELECT group_id,category FROM client_meta WHERE code=?",(code,)).fetchone()
    return bool(row and row["category"]=="monthly" and financial_blocked(db,row["group_id"],now))

def billing_tick(db,now):
    """Close scheduled invoices near midnight. Never invent a historical count after an outage."""
    today=datetime.fromtimestamp(now,BILLING_TZ).date().isoformat()
    rows=db.execute("""SELECT a.group_id,a.next_due,t.unit_cents,t.due_day,COALESCE(x.min_cents,0) AS min_cents,COALESCE(x.courtesy,0) AS courtesy
        FROM billing_automation a JOIN billing_terms t ON t.group_id=a.group_id LEFT JOIN billing_ativos_terms x ON x.group_id=a.group_id
        WHERE a.enabled=1 AND t.basis='active_network' AND a.next_due<?
        AND NOT EXISTS (SELECT 1 FROM monthly_invoices i WHERE i.group_id=a.group_id AND i.basis='active_network'
            AND i.period<substr(a.next_due,1,7)
            AND i.total_cents>COALESCE((SELECT sum(p.amount_cents) FROM invoice_payments p WHERE p.invoice_id=i.id),0))
        ORDER BY a.group_id""",(today,)).fetchall()
    for r in rows:
        group=r["group_id"];due=r["next_due"];period=due[:7]
        cutoff=int((datetime.fromisoformat(due).replace(tzinfo=BILLING_TZ)+timedelta(days=1)).timestamp())
        invoice=db.execute("SELECT id FROM monthly_invoices WHERE group_id=? AND period=? AND basis='active_network'",(group,period)).fetchone()
        state="closed" if invoice else "review"
        ident=invoice[0] if invoice else None
        # If the server missed the cutoff by more than two minutes, require review.
        # The timestamp records the actual capture, not an invented historical snapshot.
        if not invoice and 0<=now-cutoff<=120:
            qty=billable_network(db,group,cutoff)["billable"]
            total=ativos_total(qty,dict(r))
            if total<=10**14 and not db.execute("SELECT 1 FROM monthly_invoices WHERE group_id=? AND period=?",(group,period)).fetchone():
                ident=db.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(group,period,"active_network",qty,r["unit_cents"],total,due,now)).lastrowid
                state="closed"
        db.execute("INSERT OR IGNORE INTO billing_closures VALUES (?,?,?,?,?,?)",(group,period,due,state,ident,now))
        db.execute("UPDATE billing_automation SET next_due=? WHERE group_id=?",(next_billing_due(now,r["due_day"]),group))
    return len(rows)

def archive_billing_device(db,code,now):
    db.execute("INSERT INTO billing_archive_history VALUES (?,?) ON CONFLICT(code) DO UPDATE SET archived_at=excluded.archived_at",(code,now))

def restore_billing_device(db,code,now):
    row=db.execute("SELECT archived_at FROM billing_archive_history WHERE code=?",(code,)).fetchone()
    if row and now-row["archived_at"]>30*86400:
        db.execute("UPDATE billing_device_usage SET registered_at=?,first_used_at=NULL WHERE code=?",(now,code))
    db.execute("DELETE FROM billing_archive_history WHERE code=?",(code,))

def settle_billing_cycle(db,group,invoice,now):
    auto=db.execute("""SELECT a.next_due,t.due_day FROM billing_automation a JOIN billing_terms t ON t.group_id=a.group_id LEFT JOIN billing_ativos_terms x ON x.group_id=a.group_id
        WHERE a.group_id=? AND a.enabled=1 AND t.basis='active_network'""",(group,)).fetchone()
    if not auto:return
    # Settle the cycle only when all outstanding active-network invoices are paid,
    # regardless of the order in which payments were received.
    latest=db.execute("SELECT max(due_date) FROM monthly_invoices WHERE group_id=? AND basis='active_network'",(group,)).fetchone()[0]
    outstanding=db.execute("""SELECT 1 FROM monthly_invoices i WHERE i.group_id=? AND i.basis='active_network'
        AND i.total_cents>COALESCE((SELECT sum(p.amount_cents) FROM invoice_payments p WHERE p.invoice_id=i.id),0) LIMIT 1""",(group,)).fetchone()
    if outstanding:return
    paid_period=datetime.fromtimestamp(now,BILLING_TZ).strftime('%Y-%m')
    proposed=advance_billing_due(paid_period,auto["due_day"])
    due=max(proposed,advance_billing_due(latest,auto["due_day"]),auto["next_due"])
    db.execute("UPDATE billing_automation SET next_due=? WHERE group_id=?",(due,group))

def financial_statement(db,viewer,period,scope,kind,page,now,export=False):
    if period is None:period=datetime.fromtimestamp(now,BILLING_TZ).strftime('%Y-%m')
    if not isinstance(period,str) or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])',period):raise ValueError("Competência inválida")
    if kind not in ("all","credits","invoices","payments","monthly"):raise ValueError("Tipo de movimentação inválido")
    if type(page) is not int or not 1<=page<=100000:raise ValueError("Página inválida")
    y,m=map(int,period.split('-'))
    start=int(datetime(y,m,1,tzinfo=BILLING_TZ).timestamp())
    end=int(datetime(y+(m==12),1 if m==12 else m+1,1,tzinfo=BILLING_TZ).timestamp())
    choices=[{"value":"all","label":"Toda a rede" if viewer is None else "Minha revenda e subordinadas diretas"}]
    if viewer is None:choices.append({"value":"owner","label":"WhoVision (administrador)"})
    else:choices.append({"value":str(viewer),"label":"Minha revenda"})
    choices.extend({"value":str(r["group_id"]),"label":r["name"]} for r in network(db,viewer) if viewer is None or r["parent_id"]==viewer)
    scope=scope or "all"
    if scope not in {r["value"] for r in choices}:raise PermissionError("Extrato não autorizado")
    if scope=="all":
        where="1=1" if viewer is None else "(e.group_id=? OR e.group_id IN (SELECT group_id FROM reseller_parents WHERE parent_id=?))"
        args=[] if viewer is None else [viewer,viewer]
    elif scope=="owner":where="e.group_id IS NULL";args=[]
    else:where="e.group_id=?";args=[int(scope)]
    if kind!="all":where+=" AND e.kind=?";args.append(kind)
    query="""WITH events AS (
        SELECT 'credit-'||l.id AS event_id,l.group_id,l.created_at,'credits' AS kind,
        CASE WHEN l.reason LIKE 'Licença anual: %' THEN 'Ativação / renovação anual'
             WHEN l.request_id LIKE 'annual-%-parent' THEN CASE WHEN l.delta<0 THEN 'Transferência enviada' ELSE 'Recolhimento recebido' END
             WHEN l.request_id LIKE 'annual-%' THEN CASE WHEN l.delta>0 THEN 'Créditos recebidos' ELSE 'Créditos recolhidos' END
             ELSE 'Ajuste de créditos' END AS description,l.reason AS reference,l.delta AS credits,NULL AS cents,l.balance_after AS balance
        FROM reseller_credit_ledger l
        UNION ALL SELECT 'admin-annual-'||a.id,a.group_id,a.created_at,'credits','Ativação anual pelo administrador',a.code,NULL,NULL,NULL FROM admin_annual_events a
        UNION ALL SELECT 'monthly-'||o.id,o.group_id,o.created_at,'monthly','Ativação / renovação mensal (30 dias)',o.code,NULL,NULL,NULL FROM monthly_operations o
        UNION ALL SELECT 'invoice-'||i.id,i.group_id,i.created_at,'invoices','Fatura emitida',i.period,NULL,i.total_cents,NULL FROM monthly_invoices i
        UNION ALL SELECT 'payment-'||p.id,i.group_id,p.created_at,'payments','Pagamento registrado',p.method||' · '||p.reference||' · '||i.period,NULL,p.amount_cents,NULL
        FROM invoice_payments p JOIN monthly_invoices i ON i.id=p.invoice_id
        ) """
    condition=" FROM events e LEFT JOIN client_groups g ON g.id=e.group_id WHERE e.created_at>=? AND e.created_at<? AND "+where
    params=[start,end,*args]
    totals=dict(db.execute(query+"""SELECT count(*) AS count,
        COALESCE(sum(CASE WHEN e.kind='invoices' THEN e.cents ELSE 0 END),0) AS invoiced_cents,
        COALESCE(sum(CASE WHEN e.kind='payments' THEN e.cents ELSE 0 END),0) AS received_cents,
        COALESCE(sum(CASE WHEN e.credits>0 THEN e.credits ELSE 0 END),0) AS credit_in,
        COALESCE(sum(CASE WHEN e.credits<0 THEN -e.credits ELSE 0 END),0) AS credit_out"""+condition,params).fetchone())
    pages=max(1,(totals["count"]+49)//50);page=min(page,pages)
    if export and totals["count"]>20000:raise ValueError("Exportação limitada a 20 mil registros; refine os filtros")
    rows=[dict(r) for r in db.execute(query+"""SELECT e.*,COALESCE(g.name,CASE WHEN e.group_id IS NULL THEN 'WhoVision' ELSE 'Revenda removida' END) AS reseller"""+condition+
        " ORDER BY e.created_at DESC,e.event_id DESC LIMIT ? OFFSET ?",[*params,20000 if export else 50,0 if export else (page-1)*50])]
    return {"period":period,"scope":scope,"kind":kind,"choices":choices,"rows":rows,"totals":totals,"page":page,"pages":pages}


def record_admin_annual(db,group,code,actor,now,renewal):
    # Admin issuance does not consume a reseller credit. Keep the exact wallet snapshot if linked.
    row=db.execute("SELECT name FROM devices WHERE code=?",(code,)).fetchone()
    db.execute("""INSERT INTO admin_annual_events(group_id,code,created_at,event_type,actor,customer_name,balance_after)
        VALUES (?,?,?,?,?,?,?)""",(group,code,now,"renewal" if renewal else "activation_annual",
        actor,row["name"],balance(db,group) if group is not None else None))


def credit_history(db,viewer,reseller_id,kind,period,page,now):
    """One audit view over the append-only credit, annual issuance, and monthly events."""
    kinds={"all","credit_add","credit_remove","activation_annual","activation_monthly","renewal",
           "monthly_credit_add","monthly_credit_renewal","monthly_expiry_adjust"}
    if kind not in kinds or period not in ("7d","30d","all") or type(page) is not int or not 1<=page<=100000:
        raise ValueError("Filtros do extrato inválidos")
    if reseller_id is not None and (type(reseller_id) is not int or not 1<=reseller_id<=2**63-1):
        raise ValueError("Revenda inválida")
    if viewer is not None and reseller_id not in (None,viewer):
        raise PermissionError("Extrato de outra revenda não autorizado")
    scope=viewer if viewer is not None else reseller_id
    # Apply the owner and time restriction at each source. Historical rows lack immutable snapshots;
    # show only values actually stored, never today's customer name or balance for an old event.
    where="WHERE created_at>=?"
    binds=[0 if period=="all" else now-int(period[:-1])*86400]
    if scope is not None:
        where+=" AND group_id=?"
        binds.append(scope)
    events=f"""WITH e AS (
      SELECT 'ledger-'||id AS id,created_at,group_id AS reseller_id,actor AS actor_id,
        COALESCE(event_type,CASE WHEN reason LIKE 'Licença anual: %' THEN 'activation_annual'
         WHEN delta>0 THEN 'credit_add' ELSE 'credit_remove' END) AS type,
        delta AS amount,balance_after,COALESCE(device_code,CASE WHEN reason LIKE 'Licença anual: %' THEN substr(reason,16) END) AS code,
        customer_name,COALESCE(event_note,reason) AS note,NULL AS amount_days,NULL AS balance_after_days FROM reseller_credit_ledger {where}
      UNION ALL SELECT 'monthly-'||id,created_at,group_id,actor,
        COALESCE(event_type,CASE WHEN previous_expires>created_at THEN 'renewal' ELSE 'activation_monthly' END),
        0,balance_after,code,customer_name,NULL,NULL,NULL FROM monthly_operations {where}
      UNION ALL SELECT 'admin-annual-'||id,created_at,group_id,COALESCE(actor,'admin'),
        COALESCE(event_type,'activation_annual'),0,balance_after,code,customer_name,NULL,NULL,NULL FROM admin_annual_events {where}
      UNION ALL SELECT 'monthly-day-'||id,created_at,group_id,actor,event_type,
        0,NULL,code,customer_name,reason,delta_days,balance_after_days FROM monthly_day_events {where}
    )"""
    condition="" if kind=="all" else "WHERE e.type=?"
    params=binds*4+([] if kind=="all" else [kind])
    count=db.execute(events+" SELECT COUNT(*) FROM e "+condition,params).fetchone()[0]
    pages=max(1,(count+49)//50)
    page=min(page,pages)
    rows=[dict(row) for row in db.execute(events+""" SELECT e.*,g.name AS reseller_name
        FROM e LEFT JOIN client_groups g ON g.id=e.reseller_id """+condition+
        " ORDER BY e.created_at DESC,e.id DESC LIMIT 50 OFFSET ?",[*params,(page-1)*50])]
    for row in rows:
        code=row.pop("code")
        row["device_mac"]=("02:"+":".join(code[i:i+2] for i in range(0,10,2))) if code and re.fullmatch(r"[0-9A-F]{10}",code) else None
        if viewer is not None:
            # Do not disclose the admin's login email or another reseller's account ID.
            row["actor_id"]="admin" if row["actor_id"].startswith("admin") else "reseller"
    wallets=[dict(row) for row in db.execute("""SELECT a.group_id AS id,g.name
        FROM reseller_accounts a JOIN client_groups g ON g.id=a.group_id
        ORDER BY g.name COLLATE NOCASE,a.group_id""")] if viewer is None else []
    return {"rows":rows,"page":page,"pages":pages,"count":count,"wallets":wallets,
            "balance":balance(db,scope) if scope is not None else None,"unlimited":scope is None,
            "monthly_day_wallet":monthly_day_wallet(db,scope)}

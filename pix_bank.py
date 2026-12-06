"""Internal settlement boundary for a future authenticated bank adapter.

No HTTP endpoint, credentials, or bank connector is implemented here. A provider
adapter must verify the incoming event against the provider's authenticated API
and verify the account/key ownership before invoking these functions. Never
construct VerifiedReceipt directly from untrusted webhook or browser JSON.
Caller owns a BEGIN IMMEDIATE transaction; all timestamps are UTC epoch seconds.
"""
from dataclasses import dataclass
import re
import credits
import pix_payload

def _ref(s):
    return isinstance(s,str) and bool(re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}",s))

def _owner(n):
    return type(n) is int and 0<=n<=2**63-1

def _require_transaction(db):
    if not db.in_transaction:raise RuntimeError("A transação de conciliação é obrigatória")

def bind_verified_account(db,owner,provider,account_ref,verified_key,now):
    """Called only after authenticated provider onboarding, never by the panel."""
    _require_transaction(db)
    if not _owner(owner) or not _ref(provider) or not _ref(account_ref):raise ValueError("Conta bancária inválida")
    if owner and not db.execute("SELECT 1 FROM reseller_accounts WHERE group_id=? AND enabled=1",(owner,)).fetchone():raise ValueError("Revenda indisponível")
    # Only persisted configuration can be bound; environment fallback is manual.
    cfg=db.execute("SELECT pix_key FROM reseller_pix WHERE owner=? AND enabled=1",(owner,)).fetchone()
    if not cfg or cfg[0]!=verified_key:raise ValueError("Chave não corresponde à conta bancária verificada")
    prior=db.execute("SELECT * FROM pix_bank_bindings WHERE provider=? AND account_ref=?",(provider,account_ref)).fetchone()
    if prior:
        if prior["owner"]!=owner:raise PermissionError("Conta já vinculada a outro recebedor")
        if prior["enabled"]:return prior["id"]
        # Do not revive an old binding: old issuance records must never silently become valid again.
        raise ValueError("Vínculo revogado; novo identificador de integração necessário")
    if db.execute("SELECT 1 FROM pix_bank_bindings WHERE owner=? AND enabled=1",(owner,)).fetchone():raise ValueError("Revogue a integração anterior primeiro")
    return db.execute("INSERT INTO pix_bank_bindings(owner,provider,account_ref,enabled,created_at) VALUES (?,?,?,1,?)",(owner,provider,account_ref,now)).lastrowid

@dataclass(frozen=True)
class VerifiedReceipt:
    provider: str
    account_ref: str
    event_ref: str
    bank_id: str
    txid: str
    amount_cents: int
    received_at: int

def _validate(e,now):
    if not isinstance(e,VerifiedReceipt) or not all(_ref(v) for v in (e.provider,e.account_ref,e.event_ref)):
        raise ValueError("Evento bancário inválido")
    if not isinstance(e.bank_id,str) or not re.fullmatch(r"E[A-Za-z0-9]{31}",e.bank_id):
        raise ValueError("EndToEnd inválido")
    if not isinstance(e.txid,str) or not re.fullmatch(r"[A-Za-z0-9]{1,25}",e.txid):
        raise ValueError("Txid inválido")
    if type(e.amount_cents) is not int or not 1<=e.amount_cents<=999999999999 or type(e.received_at) is not int or not 0<e.received_at<=now+300:
        raise ValueError("Valor ou data de recebimento inválidos")

def reconcile_verified_receipt(db,event,now):
    """Idempotent, conservative processing of an authenticated, settled Pix."""
    _require_transaction(db);_validate(event,now)
    e=event
    binding=db.execute("SELECT * FROM pix_bank_bindings WHERE provider=? AND account_ref=?",(e.provider,e.account_ref)).fetchone()
    if not binding:raise PermissionError("Conta bancária não vinculada")
    ident=binding["id"];owner=binding["owner"]
    prior=db.execute("SELECT * FROM pix_verified_receipts WHERE binding_id=? AND event_ref=?",(ident,e.event_ref)).fetchone()
    if prior:
        if (prior["bank_id"],prior["txid"],prior["amount_cents"],prior["received_at"])!=(e.bank_id,e.txid,e.amount_cents,e.received_at):
            raise ValueError("Evento bancário repetido com dados diferentes")
        return {"state":prior["state"],"reason":prior["reason"],"replayed":True}
    def record(state,reason,invoice_id=None,payment_id=None):
        db.execute("""INSERT INTO pix_verified_receipts(binding_id,event_ref,bank_id,txid,amount_cents,received_at,processed_at,state,reason,invoice_id,payment_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",(ident,e.event_ref,e.bank_id,e.txid,e.amount_cents,e.received_at,now,state,reason,invoice_id,payment_id))
        return {"state":state,"reason":reason,"replayed":False}
    if not binding["enabled"]:return record("review","binding_revoked")
    issue=db.execute("""SELECT p.*,b.binding_id FROM pix_code_issuances p
        JOIN pix_issuance_bank_binding b ON b.txid=p.txid WHERE p.txid=? AND b.binding_id=? AND p.creditor_owner=?""",(e.txid,ident,owner)).fetchone()
    if not issue:return record("review","unmatched_issuance")
    invoice_id=issue["invoice_id"]
    invoice=db.execute("SELECT * FROM monthly_invoices WHERE id=?",(invoice_id,)).fetchone()
    if not invoice or (credits.parent_of(db,invoice["group_id"]) or 0)!=owner:return record("review","creditor_changed",invoice_id)
    if e.received_at<issue["created_at"] or e.amount_cents!=issue["amount_cents"]:
        return record("review","amount_or_date_mismatch",invoice_id)
    prior_payment=db.execute("SELECT * FROM pix_reconciliations WHERE bank_id=?",(e.bank_id,)).fetchone()
    if prior_payment:
        if (prior_payment["invoice_id"],prior_payment["amount_cents"])==(invoice_id,e.amount_cents):
            return record("already_recorded","same_endtoend",invoice_id,prior_payment["payment_id"])
        return record("review","endtoend_conflict",invoice_id)
    # Earlier manual Pix entries without an EndToEnd cannot be disambiguated safely.
    if db.execute("""SELECT 1 FROM invoice_payments p LEFT JOIN pix_reconciliations x ON x.payment_id=p.id
        WHERE p.invoice_id=? AND p.method='pix' AND x.bank_id IS NULL""",(invoice_id,)).fetchone():
        return record("review","manual_pix_unmatched",invoice_id)
    if e.amount_cents>credits.billing_invoice(db,invoice,now)["balance_cents"]:
        return record("review","exceeds_balance",invoice_id)
    db.execute("SAVEPOINT bank_settlement")
    try:
        credits.billing_change(db,owner or None,{"action":"pix_reconcile","group_id":invoice["group_id"],
            "invoice_id":invoice_id,"amount_cents":e.amount_cents,"bank_id":e.bank_id,"confirmed":True},now)
        payment=db.execute("SELECT payment_id FROM pix_reconciliations WHERE bank_id=?",(e.bank_id,)).fetchone()
        if not payment:raise RuntimeError("Conciliação não registrada")
        result=record("applied","verified_bank_receipt",invoice_id,payment[0])
        db.execute("RELEASE bank_settlement")
        return result
    except (ValueError,PermissionError):
        db.execute("ROLLBACK TO bank_settlement");db.execute("RELEASE bank_settlement")
        return record("review","settlement_rejected",invoice_id)

def status(db,owner):
    binding=db.execute("SELECT provider,enabled,created_at,revoked_at FROM pix_bank_bindings WHERE owner=? ORDER BY enabled DESC,id DESC LIMIT 1",(owner or 0,)).fetchone()
    counts=dict(db.execute("""SELECT count(*) AS total,COALESCE(sum(CASE WHEN v.state='review' THEN 1 ELSE 0 END),0) AS review,
        COALESCE(sum(CASE WHEN v.state='applied' THEN 1 ELSE 0 END),0) AS applied FROM pix_verified_receipts v
        JOIN pix_bank_bindings b ON b.id=v.binding_id WHERE b.owner=?""",(owner or 0,)).fetchone())
    return {"adapter_available":False,"binding":dict(binding) if binding else None,"counts":counts}

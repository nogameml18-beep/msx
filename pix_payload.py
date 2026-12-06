"""Static Pix BR Code. No bank communication or automatic settlement."""
import binascii
import base64
import io
import qrcode
from qrcode.image.svg import SvgPathFillImage
import os
import re
import secrets
import unicodedata
from urllib.parse import urlencode, quote

def _field(tag,value):
    if not isinstance(value,str) or not value.isascii() or not 1<=len(value)<=99:
        raise ValueError("Campo Pix inválido")
    return f"{tag}{len(value):02d}{value}"

def _label(value,limit):
    value=unicodedata.normalize("NFKD",value).encode("ascii","ignore").decode("ascii").strip()
    if not 1<=len(value)<=limit or not re.fullmatch(r"[A-Za-z0-9 .,'&()/+-]+",value):
        raise ValueError("Nome ou cidade do recebedor Pix inválidos")
    return value

def _key(value):
    if not isinstance(value,str) or not value.isascii() or not 1<=len(value)<=77:
        raise ValueError("Chave Pix inválida")
    if not re.fullmatch(r"(?:[0-9]{11}|[0-9]{14}|\+[1-9][0-9]{7,14}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[a-z0-9.!#$%&'*+/=?^_{}|~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+)",value):
        raise ValueError("Formato de chave Pix inválido")
    return value

def configuration():
    if os.environ.get("WV_PIX_MANUAL_ENABLED")!="1":return None
    try:
        return {"key":_key(os.environ.get("WV_PIX_KEY","")),
            "name":_label(os.environ.get("WV_PIX_NAME",""),25),
            "city":_label(os.environ.get("WV_PIX_CITY",""),15)}
    except ValueError:return None

def own_configuration(db,owner):
    row=db.execute("SELECT * FROM reseller_pix WHERE owner=?",(owner or 0,)).fetchone()
    if row:return {"key":row["pix_key"],"name":row["name"],"city":row["city"]} if row["enabled"] else None
    return configuration() if not owner else None

def recipient_configuration(db,group):
    row=db.execute("SELECT parent_id FROM reseller_parents WHERE group_id=?",(group,)).fetchone()
    owner=row[0] if row else 0
    return own_configuration(db,owner)

def mask_key(key):
    if not key:return None
    if "@" in key:return "E-mail ••••"+key[-4:]
    if key.startswith("+"):return "Celular ••••"+key[-4:]
    if key.isdigit():return ("CPF" if len(key)==11 else "CNPJ")+" ••••"+key[-4:]
    return "Aleatória ••••"+key[-4:]

def configuration_history(db,owner):
    return [dict(r) for r in db.execute("""SELECT action,previous_mask,new_mask,created_at
        FROM pix_configuration_audit WHERE owner=? ORDER BY id DESC LIMIT 20""",(owner or 0,))]

def normalize_whatsapp(value):
    """Brazilian mobile/landline number, stored with country code."""
    if not isinstance(value,str) or len(value)>40 or not re.fullmatch(r"[0-9+().\s-]*",value):
        raise ValueError("Informe o WhatsApp com DDD")
    digits=re.sub(r"\D","",value)
    if not digits and not value.strip():return ""
    if len(digits) in (10,11) and not value.strip().startswith("+"):digits="55"+digits
    if not re.fullmatch(r"55[1-9][0-9][2-9][0-9]{7,8}",digits):
        raise ValueError("Informe um WhatsApp brasileiro válido com DDD")
    return digits

def confirmation_contact(db,owner):
    row=db.execute("SELECT phone FROM pix_confirmation_contacts WHERE owner=?",(owner or 0,)).fetchone()
    if row:return row[0]
    if owner:
        profile=db.execute("SELECT phone FROM reseller_profiles WHERE group_id=?",(owner,)).fetchone()
        if profile:
            try:return normalize_whatsapp(profile[0])
            except ValueError:pass
    return ""

def confirmation_message(db,group,invoice_id,amount,txid):
    invoice=db.execute("SELECT period FROM monthly_invoices WHERE id=? AND group_id=?",(invoice_id,group)).fetchone()
    if not invoice:raise ValueError("Fatura inválida")
    payer=db.execute("SELECT name FROM client_groups WHERE id=?",(group,)).fetchone()
    parent=db.execute("SELECT parent_id FROM reseller_parents WHERE group_id=?",(group,)).fetchone()
    owner=(parent[0] if parent else None) or 0
    creditor=db.execute("SELECT name FROM client_groups WHERE id=?",(owner,)).fetchone() if owner else None
    name=creditor[0] if creditor else "WhoVision"
    phone=confirmation_contact(db,owner)
    formatted=f"{amount//100},{amount%100:02d}"
    message=(f"Olá, {name}! Sou da revenda {payer[0] if payer else group}. "
        f"Realizei o Pix de R$ {formatted} referente à fatura #{invoice_id} ({invoice['period']}). "
        f"Identificador: {txid}. Pode conferir o recebimento e confirmar o pagamento no painel WhoVision? "
        "Posso enviar o comprovante nesta conversa. Obrigado!")
    return {"confirmation_message":message,
        "confirmation_url":"https://wa.me/"+phone+"?"+urlencode({"text":message},quote_via=quote) if phone else None}

def issue_code(db,group,invoice_id,amount,now):
    config=recipient_configuration(db,group)
    if not config:raise ValueError("Pix do credor direto ainda não configurado")
    row=db.execute("SELECT parent_id FROM reseller_parents WHERE group_id=?",(group,)).fetchone()
    owner=(row[0] if row else None) or 0
    txid="WV"+secrets.token_hex(10).upper()
    code=build_payload(config,amount,txid)
    qr=qr_svg_base64(code)
    db.execute("""INSERT INTO pix_code_issuances(txid,invoice_id,creditor_owner,recipient_name,key_mask,amount_cents,created_at)
        VALUES (?,?,?,?,?,?,?)""",(txid,invoice_id,owner,config["name"],mask_key(config["key"]),amount,now))
    return {"payload":code,"qr_svg_base64":qr,"amount_cents":amount,"txid":txid,"recipient":config["name"],
        "key_mask":mask_key(config["key"]),"mode":"manual","issued_at":now,
        **confirmation_message(db,group,invoice_id,amount,txid)}

def save_configuration(db,owner,data,now):
    before=own_configuration(db,owner)
    phone=normalize_whatsapp(data["whatsapp"]) if "whatsapp" in data else None
    enabled=data.get("enabled")
    if type(enabled) is not bool:raise ValueError("Configuração Pix inválida")
    if enabled:
        key=data.get("key");name=data.get("name");city=data.get("city")
        if not isinstance(name,str) or not isinstance(city,str):raise ValueError("Informe nome e cidade")
        config={"key":_key(key),"name":_label(name,25),"city":_label(city,15)}
        _field("26",_field("00","br.gov.bcb.pix")+_field("01",config["key"]))
    else:config={"key":"","name":"","city":""}
    db.execute("""INSERT INTO reseller_pix VALUES (?,?,?,?,?,?) ON CONFLICT(owner) DO UPDATE SET
        enabled=excluded.enabled,pix_key=excluded.pix_key,name=excluded.name,city=excluded.city,updated_at=excluded.updated_at""",
        (owner or 0,int(enabled),config["key"],config["name"],config["city"],now))
    if phone is not None:
        db.execute("""INSERT INTO pix_confirmation_contacts VALUES (?,?,?) ON CONFLICT(owner) DO UPDATE SET
            phone=excluded.phone,updated_at=excluded.updated_at""",(owner or 0,phone,now))
    after=config if enabled else None
    if before!=after:
        action="disabled" if not enabled else "updated" if before else "enabled"
        db.execute("INSERT INTO pix_configuration_audit(owner,action,previous_mask,new_mask,created_at) VALUES (?,?,?,?,?)",
            (owner or 0,action,mask_key(before["key"]) if before else None,mask_key(after["key"]) if after else None,now))
    return {"ok":True}

def build_payload(config,cents,txid):
    if type(cents) is not int or not 1<=cents<=999999999999:
        raise ValueError("Valor fora do limite do Pix Copia e Cola")
    if not isinstance(txid,str) or not re.fullmatch(r"[A-Za-z0-9]{1,25}",txid):
        raise ValueError("Identificador Pix inválido")
    amount=f"{cents//100}.{cents%100:02d}"
    data=(_field("00","01")+_field("26",_field("00","br.gov.bcb.pix")+_field("01",_key(config["key"])))
        +_field("52","0000")+_field("53","986")+_field("54",amount)+_field("58","BR")
        +_field("59",_label(config["name"],25))+_field("60",_label(config["city"],15))
        +_field("62",_field("05",txid))+"6304")
    return data+f"{binascii.crc_hqx(data.encode('ascii'),0xffff):04X}"

def qr_svg_base64(payload):
    """Render the exact server-generated BR Code locally, with a four-module quiet zone."""
    qr=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=10,border=4)
    qr.add_data(payload)
    qr.make(fit=True)
    img=qr.make_image(image_factory=SvgPathFillImage)
    out=io.BytesIO()
    img.save(out)
    return base64.b64encode(out.getvalue()).decode("ascii")

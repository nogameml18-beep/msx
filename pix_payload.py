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
    binding=db.execute("SELECT id FROM pix_bank_bindings WHERE owner=? AND enabled=1",(owner,)).fetchone()
    if binding:
        db.execute("INSERT INTO pix_issuance_bank_binding VALUES (?,?)",(txid,binding[0]))
    return {"payload":code,"qr_svg_base64":qr,"amount_cents":amount,"txid":txid,"recipient":config["name"],
        "key_mask":mask_key(config["key"]),"mode":"manual","issued_at":now}

def save_configuration(db,owner,data,now):
    before=own_configuration(db,owner)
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
    after=config if enabled else None
    if before!=after:
        # Re-onboarding is required after any change of recipient configuration.
        db.execute("UPDATE pix_bank_bindings SET enabled=0,revoked_at=? WHERE owner=? AND enabled=1",(now,owner or 0))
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

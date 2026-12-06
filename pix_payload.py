"""Static Pix BR Code. No bank communication or automatic settlement."""
import binascii
import os
import re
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

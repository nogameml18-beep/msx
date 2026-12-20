"""Canonical device identifiers. Identifiers never authorize a request."""
import re

_CODE = re.compile(r'[0-9A-F]{10}')


def normalize_mac(value):
    """Normalize a six-octet MAC, not arbitrary strings containing hex."""
    if not isinstance(value, str) or len(value) > 64:
        return ''
    value = value.strip().upper()
    if not re.fullmatch(r'(?:[0-9A-F]{12}|[0-9A-F]{2}(?:[-:\s]+[0-9A-F]{2}){5})', value):
        return ''
    raw = re.sub(r'[-:\s]', '', value)
    return ':'.join(raw[i:i+2] for i in range(0, 12, 2))


def device_mac(code):
    return normalize_mac('02' + code)


def device_code(value):
    """Preserve the deployed, stable 10-hex device primary key."""
    if not isinstance(value, str):
        return ''
    code = value.strip().upper()
    if _CODE.fullmatch(code):
        return code
    mac = normalize_mac(value)
    return mac.replace(':', '')[2:] if mac.startswith('02:') else ''


def operator_device_code(db, value):
    """Resolve existing Android aliases for authenticated panel operations only."""
    key = device_code(value)
    if key and db.execute('SELECT 1 FROM devices WHERE code=?', (key,)).fetchone():
        return key
    mac = normalize_mac(value)
    if mac:
        row = db.execute('''SELECT d.code FROM android_device_cloud a
            JOIN devices d ON d.code=a.device WHERE a.native_mac=?''', (mac,)).fetchone()
        if row:
            return row[0]
    return key

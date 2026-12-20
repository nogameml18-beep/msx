"""State for explicit Android installation approval, not authentication by MAC.

An incoming request is untrusted until an authorized operator selects its
opaque ID and confirms it explicitly, with an optional live identification
signal on the physical screen. The database never stores the browser's key or a
raw device bearer.
"""
import base64
import hashlib
import hmac
import re

REQUEST_TTL=15*60
SIGNAL_TTL_MS=30_000
ACTIVE_WINDOW=100
TERMINAL_TTL=24*3600
MAX_PENDING=20_000
MAX_PER_MAC=12


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS android_install_approvals (
        request_id TEXT PRIMARY KEY,
        native_mac TEXT NOT NULL,
        installation_hash TEXT NOT NULL UNIQUE,
        state TEXT NOT NULL CHECK(state IN ('pending','approved','cancelled','revoked')),
        created_at INTEGER NOT NULL,
        last_seen_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        identify_until INTEGER NOT NULL DEFAULT 0,
        identify_actor TEXT,
        identify_device TEXT,
        identify_confirmed INTEGER NOT NULL DEFAULT 0,
        device TEXT REFERENCES devices(code) ON DELETE CASCADE,
        approval_nonce TEXT,
        token_gate TEXT,
        approved_logout INTEGER,
        platform TEXT
    )""")
    if "platform" not in {row[1] for row in db.execute("PRAGMA table_info(android_install_approvals)")}:
        db.execute("ALTER TABLE android_install_approvals ADD COLUMN platform TEXT")
    db.execute("""CREATE INDEX IF NOT EXISTS wv_android_install_mac
        ON android_install_approvals(native_mac,state,last_seen_at)""")
    db.execute("""CREATE INDEX IF NOT EXISTS wv_android_install_gc
        ON android_install_approvals(state,expires_at)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS wv_android_install_active
        ON android_install_approvals(device) WHERE state='approved'""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_android_install_device_removed
        AFTER DELETE ON devices BEGIN
          DELETE FROM android_install_approvals WHERE device=OLD.code;
        END""")


def parse_key(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',value):
        return None
    raw=base64.urlsafe_b64decode(value+'=')
    canonical=base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')
    return raw if len(raw)==32 and hmac.compare_digest(canonical,value) else None


def installation_hash(key):
    return hashlib.sha256(b'whovision-android-installation-v1\0'+key).hexdigest()


def bearer(key, nonce):
    # Stable for retries/two tabs of the same approved installation. The
    # public nonce separates the V3 bearer from the browser's 256-bit key.
    tag=hmac.new(key,b'whovision-approved-android-bearer-v1\0'+bytes.fromhex(nonce),hashlib.sha256).digest()
    return base64.urlsafe_b64encode(tag).decode('ascii').rstrip('=')


def pending(row, now_ms, actor=None):
    deadline=row['identify_until']
    visible=deadline>now_ms and (actor is None or actor==row['identify_actor'])
    value = {
        'request_id':row['request_id'],
        'created_at':row['created_at'],
        'last_seen_at':row['last_seen_at'],
        'identify_until':deadline if visible else 0,
        'identify_for_ms':deadline-now_ms if visible else 0,
        'identified':bool(visible and row['identify_confirmed']),
    }
    if actor is not None:
        value.update(platform=row['platform'], request_code=row['request_id'][-8:].upper(),
                     online=row['last_seen_at']>now_ms//1000-ACTIVE_WINDOW)
    return value


def revoke_device(db, device, now):
    db.execute("""UPDATE android_install_approvals SET state='revoked',expires_at=?,
                   approval_nonce=NULL,token_gate=NULL
                   WHERE device=? AND state='approved'""",(now,device))


def sweep(db, now):
    db.execute("""DELETE FROM android_install_approvals
                  WHERE state IN ('pending','cancelled','revoked') AND expires_at<=?""",
               (now-TERMINAL_TTL,))

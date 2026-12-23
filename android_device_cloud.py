"""Private Android device metadata and cloud catalog revision counters.

An exact alias bound by an authenticated panel operation may open an Android
session through the fixed-MAC entry route, which also checks license status.
All other device and bootstrap operations still require their V3 bearer.
"""
from device_identity import normalize_mac


def normalize_native_mac(value):
    value = normalize_mac(value)
    if not value or int(value[:2], 16) & 3 != 2 or value == '02:00:00:00:00:00':
        raise ValueError('Identificador Android inválido')
    return value


def migrate(db):
    # Called in the same startup transaction as devices and client_meta.
    db.execute("""CREATE TABLE IF NOT EXISTS android_device_cloud(
        device TEXT PRIMARY KEY, native_mac TEXT UNIQUE, config_revision INTEGER NOT NULL DEFAULT 0,
        legacy_playlist_revision INTEGER NOT NULL DEFAULT 0
    )""")
    columns={row[1] for row in db.execute('PRAGMA table_info(android_device_cloud)')}
    if 'session_claimed_at' not in columns:
        db.execute('ALTER TABLE android_device_cloud ADD COLUMN session_claimed_at INTEGER')
        # Devices that already proved possession (continuity cookie or a
        # recovery code) keep their session claimed; a bare MAC must not
        # rotate their token after this migration.
        for table in ('android_session_continuity','android_device_recovery'):
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                          (table,)).fetchone():
                db.execute(f"""UPDATE android_device_cloud SET session_claimed_at=1
                    WHERE session_claimed_at IS NULL AND device IN (SELECT device FROM {table})""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_android_cloud_device_config
        AFTER UPDATE OF name,expires,blocked,ui_mode,player_config,force_logout_at ON devices
        WHEN OLD.name IS NOT NEW.name OR OLD.expires IS NOT NEW.expires
          OR OLD.blocked IS NOT NEW.blocked OR OLD.ui_mode IS NOT NEW.ui_mode
          OR OLD.player_config IS NOT NEW.player_config OR OLD.force_logout_at IS NOT NEW.force_logout_at
        BEGIN
          INSERT INTO android_device_cloud(device,config_revision) VALUES (NEW.code,1)
          ON CONFLICT(device) DO UPDATE SET config_revision=config_revision+1;
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_android_cloud_legacy_playlist
        AFTER UPDATE OF playlist ON devices WHEN OLD.playlist IS NOT NEW.playlist
        BEGIN
          INSERT INTO android_device_cloud(device,legacy_playlist_revision) VALUES (NEW.code,1)
          ON CONFLICT(device) DO UPDATE SET legacy_playlist_revision=legacy_playlist_revision+1;
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_android_cloud_device_removed
        AFTER DELETE ON devices BEGIN
          DELETE FROM android_device_cloud WHERE device=OLD.code;
        END""")
    for operation, row, fields, condition in (
        ('INSERT', 'NEW', '', ''),
        ('UPDATE', 'NEW', ' OF group_id,category,contact,notes,archived',
         ' WHEN OLD.group_id IS NOT NEW.group_id OR OLD.category IS NOT NEW.category'
         ' OR OLD.contact IS NOT NEW.contact OR OLD.notes IS NOT NEW.notes OR OLD.archived IS NOT NEW.archived'),
        ('DELETE', 'OLD', '', ''),
    ):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS wv_android_cloud_client_{operation.lower()}
            AFTER {operation}{fields} ON client_meta{condition}
            BEGIN
              INSERT INTO android_device_cloud(device,config_revision) VALUES ({row}.code,1)
              ON CONFLICT(device) DO UPDATE SET config_revision=config_revision+1;
            END""")
    for operation, row in (('INSERT','NEW'),('UPDATE','NEW'),('DELETE','OLD')):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS wv_device_provider_permission_{operation.lower()}
            AFTER {operation} ON provider_login_allowed
            WHEN EXISTS(SELECT 1 FROM devices WHERE code={row}.code)
            BEGIN
              INSERT INTO android_device_cloud(device,config_revision) VALUES ({row}.code,1)
              ON CONFLICT(device) DO UPDATE SET config_revision=config_revision+1;
            END""")


def register_alias(db, code, alias):
    # The caller must be a trusted panel write or a bearer-authenticated
    # bootstrap. Keep this helper free of request or identity assumptions.
    if alias.startswith('02:') and db.execute('SELECT 1 FROM devices WHERE code=? AND code<>?',
            (alias.replace(':', '')[2:], code)).fetchone():
        return False
    db.execute("""INSERT OR IGNORE INTO android_device_cloud(device,native_mac) VALUES (?,?)""", (code,alias))
    db.execute("""UPDATE OR IGNORE android_device_cloud SET native_mac=?
        WHERE device=? AND native_mac IS NULL""", (alias,code))
    row = db.execute('SELECT native_mac FROM android_device_cloud WHERE device=?', (code,)).fetchone()
    return bool(row and row[0] == alias)


def migrate_catalog(db):
    db.execute("""CREATE TABLE IF NOT EXISTS android_playlist_revisions(
        device TEXT PRIMARY KEY, revision INTEGER NOT NULL
    )""")
    # Counters are advanced in the same transaction as publication/selection,
    # never on queue acceptance. Published replace/switch may affect more than
    # one row; clients only rely on monotonicity, not a contiguous sequence.
    for table, key, operations, update_field in (
        ('catalog_active', 'owner', ('INSERT','UPDATE','DELETE'), 'version'),
        ('direct_playlists', 'owner', ('INSERT','UPDATE','DELETE'), 'revision'),
        ('device_playlist_choice', 'device', ('INSERT','UPDATE','DELETE'), 'playlist'),
        ('device_playlists', 'device', ('UPDATE',), 'name'),
        ('removed_primary', 'device', ('INSERT','DELETE'), None),
    ):
        for op in operations:
            row = 'OLD' if op == 'DELETE' else 'NEW'
            field = f' OF {update_field}' if op == 'UPDATE' else ''
            when = (f' WHEN OLD.{update_field} IS NOT NEW.{update_field}'
                    if op == 'UPDATE' else '')
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS wv_android_{table}_{op.lower()}
                AFTER {op}{field} ON {table}{when}
                BEGIN
                  INSERT INTO android_playlist_revisions(device,revision) VALUES(substr({row}.{key},1,10),1)
                  ON CONFLICT(device) DO UPDATE SET revision=revision+1;
                END""")

"""Phase-one admin metadata on the legacy single-admin Main branch.

Configuration is advertised; this does not claim that an old client can
change engines, revoke its local session or consume application notices.
"""
import json
import re

PLATFORMS=('msx_lg','msx_samsung','msx_roku','msx_generic','android_tv','android_mobile')
UI_MODES=('auto','animated','performance')
BUFFER_MODES=('low','balanced','high')
ENGINES=('exoplayer','web')
PLAYER_DEFAULT={'buffer_mode':'balanced','https_relay':True,'android_player':'exoplayer'}
NOTICE_TARGETS=('all','msx','android')
DEVICE_COLUMNS='platform,app_version,ui_mode,player_config,last_seen_at,force_logout_at'
_VERSION=re.compile(r'[0-9A-Za-z][.0-9A-Za-z_+\-]{0,39}')
_ALIASES={'mode':'buffer_mode','https_required':'https_relay','engine':'android_player'}
_LEGACY_BUFFER={'fast':'low','stable':'high'}
_LEGACY_ENGINE={'ExoPlayer':'exoplayer','native':'exoplayer','html5':'web'}
_NOTICE_ALIASES={'notice_message':'message','target_platform':'target','min_recommended_version_android':'recommended_android_version'}


def migrate(db):
    db.execute('BEGIN IMMEDIATE')
    columns={r[1] for r in db.execute('PRAGMA table_info(devices)')}
    fields={'platform':"TEXT NOT NULL DEFAULT 'msx_generic'", 'app_version':'TEXT',
            'ui_mode':"TEXT NOT NULL DEFAULT 'auto'",
            'player_config':"TEXT NOT NULL DEFAULT '"+json.dumps(PLAYER_DEFAULT,separators=(',',':'))+"'",
            'last_seen_at':'INTEGER', 'force_logout_at':'INTEGER', 'platform_observed_at':'INTEGER'}
    for field,definition in fields.items():
        if field not in columns:db.execute(f'ALTER TABLE devices ADD COLUMN {field} {definition}')
    db.execute('''CREATE TABLE IF NOT EXISTS app_notices(
        id INTEGER PRIMARY KEY CHECK(id=1), message TEXT NOT NULL,
        target TEXT NOT NULL CHECK(target IN ('all','msx','android')),
        active INTEGER NOT NULL CHECK(active IN (0,1)),
        recommended_android_version TEXT, updated_at INTEGER NOT NULL)''')


def version(value):
    if value in ('',None):return None
    if not isinstance(value,str) or not _VERSION.fullmatch(value):raise ValueError('Versão do aplicativo inválida')
    return value


def player_config(value,defaults=None):
    if not isinstance(value,dict):raise ValueError('Configuração do player inválida')
    result=dict(PLAYER_DEFAULT if defaults is None else defaults)
    supplied={}
    for key,val in value.items():
        prop=_ALIASES.get(key,key)
        if prop not in PLAYER_DEFAULT or prop in supplied:raise ValueError('Opção de player inválida')
        if key=='mode' and isinstance(val,str):val=_LEGACY_BUFFER.get(val,val)
        if key=='engine' and isinstance(val,str):val=_LEGACY_ENGINE.get(val,val)
        supplied[prop]=val
    result.update(supplied)
    if result['buffer_mode'] not in BUFFER_MODES or type(result['https_relay']) is not bool or result['android_player'] not in ENGINES:
        raise ValueError('Configuração do player inválida')
    return result


def status(row,now):
    if row['blocked']:return 'blocked'
    if not row['expires']:return 'pending'
    return 'active' if row['expires']>now else 'expired'


def parental_columns(alias='d'):
    """Colunas do estado real do PIN para device_fields(); alias é o da
    tabela devices na consulta do chamador (constante interna)."""
    return (f"EXISTS(SELECT 1 FROM parental_policy p WHERE p.device={alias}.code AND p.cleared=0)"
            f" AS parental_pin_configured,"
            f"EXISTS(SELECT 1 FROM parental_policy p WHERE p.device={alias}.code AND p.cleared=0 AND p.enabled=1)"
            f" AS parental_pin_enabled")


def device_fields(row,now):
    try:config=player_config(json.loads(row['player_config']))
    except (TypeError,ValueError):config=dict(PLAYER_DEFAULT)
    keys=row.keys() if hasattr(row,'keys') else ()
    enabled=bool(row['parental_pin_enabled']) if 'parental_pin_enabled' in keys else False
    configured=bool(row['parental_pin_configured']) if 'parental_pin_configured' in keys else enabled
    return {'platform':row['platform'] if row['platform'] in PLATFORMS else 'msx_generic',
            'app_version':row['app_version'],'ui_mode':row['ui_mode'] if row['ui_mode'] in UI_MODES else 'auto',
            'player_config':config,'last_seen_at':max(row['last_seen_at'] or 0,row['seen']),
            'force_logout_at':row['force_logout_at'],'status':status(row,now),
            'expires_at':row['expires'],'parental_pin_enabled':enabled,
            'parental_pin_configured':configured}


def notice(db,platform=None):
    row=db.execute('SELECT message,target,active,recommended_android_version,updated_at FROM app_notices WHERE id=1').fetchone()
    result=dict(row) if row else dict(message='',target='all',active=False,recommended_android_version=None,updated_at=None)
    result['active']=bool(result['active'])
    if platform and (not result['active'] or result['target'] not in ('all','android' if platform.startswith('android_') else 'msx')):
        return None
    if platform and not platform.startswith('android_'):
        result.pop('recommended_android_version',None)
    result['notice_message']=result['message']
    result['target_platform']=result['target']
    if 'recommended_android_version' in result:
        result['min_recommended_version_android']=result['recommended_android_version']
    return result


def save_notice(db,data,now):
    allowed={'message','target','active','recommended_android_version'}
    clean={}
    for key,val in data.items():
        key=_NOTICE_ALIASES.get(key,key)
        if key not in allowed or key in clean:raise ValueError('Campo de aviso inválido')
        clean[key]=val
    data=clean
    message=data.get('message','')
    active=data.get('active',False)
    target=data.get('target','all')
    recommendation=version(data.get('recommended_android_version'))
    if (not isinstance(message,str) or len(message)>1000 or not all(c.isprintable() or c in '\n\t' for c in message)
            or target not in NOTICE_TARGETS or type(active) is not bool or active and not (message.strip() or recommendation)):
        raise ValueError('Aviso global inválido')
    db.execute('''INSERT INTO app_notices(id,message,target,active,recommended_android_version,updated_at)
        VALUES (1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET message=excluded.message,target=excluded.target,
        active=excluded.active,recommended_android_version=excluded.recommended_android_version,updated_at=excluded.updated_at''',
        (message.strip(),target,int(active),recommendation,now))
    return notice(db)

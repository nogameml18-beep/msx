"""Publicações OTA Android geridas pelo painel (canais stable/preview).

Fonte de verdade das ofertas publicadas pelo administrador. O endpoint
público (``GET /api/android/version``) lê daqui; a API admin publica,
despublica, faz rollback e ajusta o rollout. Sem UI neste módulo.

Regras:
- ``versionCode`` estritamente crescente por (canal, pacote) em toda a
  história: republicar código igual/menor é recusado. A única volta é o
  rollback explícito, que reativa uma publicação anterior (o Android
  nunca faz downgrade; a oferta só aparece para quem está abaixo dela).
- APK só por HTTPS, sem credencial embutida na URL (userinfo ou
  parâmetro com cara de segredo) e sem fragmento.
- ``sha256`` do APK obrigatório (64 hex); ``signatureSha256`` opcional.
- Canal ``preview`` exige pacote ``*.nativepreview*`` e ``stable``
  recusa pacote de prévia: prévia nunca recebe o APK estável (pacote e
  assinatura diferentes não instalam por cima).
- Rollout percentual determinístico por aparelho (hash do identificador
  informado) e/ou restrito a revendas (``resellerGroupIds``). Sem
  identificador de aparelho, rollout parcial não oferta (conservador);
  sem revenda resolvida, publicação restrita não oferta. Quem fica fora
  do rollout da versão nova continua elegível à publicação anterior
  substituída (staged rollout de verdade), mas despublicar/rollback é
  kill-switch: a versão retirada não volta como fallback.
"""
import hashlib
import json
import re
import time
from urllib.parse import parse_qsl, urlsplit

import android_ota

CHANNELS = ('stable', 'preview')
STABLE_PACKAGE = 'online.whovision.tv'
MAX_APK_BYTES = 512 * 1024 * 1024
_PACKAGE = re.compile(r'[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+')
_VERSION_NAME = re.compile(r'[A-Za-z0-9._-]{1,80}')
_CREDENTIAL_PARAM = re.compile(
    r'(?:^|[_-])(?:password|passwd|pwd|secret|token|auth|api[_-]?key|access[_-]?key|'
    r'private|credential|session)(?:$|[_-])', re.I)

# Aceita camelCase (contrato do cliente/painel) e snake_case.
_ALIASES = {
    'channel': 'channel', 'packageName': 'package_name', 'package_name': 'package_name',
    'versionCode': 'version_code', 'version_code': 'version_code',
    'versionName': 'version_name', 'version_name': 'version_name',
    'apkUrl': 'apk_url', 'apk_url': 'apk_url', 'sha256': 'sha256',
    'signatureSha256': 'signature_sha256', 'signature_sha256': 'signature_sha256',
    'sizeBytes': 'size_bytes', 'size_bytes': 'size_bytes',
    'notes': 'notes', 'changelog': 'notes', 'mandatory': 'mandatory',
    'rolloutPercent': 'rollout_percent', 'rollout_percent': 'rollout_percent',
    'resellerGroupIds': 'reseller_group_ids', 'reseller_group_ids': 'reseller_group_ids',
    'groupIds': 'reseller_group_ids',
}


def migrate(db):
    db.execute('''CREATE TABLE IF NOT EXISTS android_ota_publications(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel TEXT NOT NULL CHECK(channel IN ('stable','preview')),
        package_name TEXT NOT NULL,
        version_code INTEGER NOT NULL CHECK(version_code>0),
        version_name TEXT NOT NULL,
        apk_url TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        signature_sha256 TEXT NOT NULL DEFAULT '',
        size_bytes INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '',
        mandatory INTEGER NOT NULL DEFAULT 0 CHECK(mandatory IN (0,1)),
        rollout_percent INTEGER NOT NULL DEFAULT 100
            CHECK(rollout_percent BETWEEN 0 AND 100),
        reseller_group_ids TEXT NOT NULL DEFAULT '[]',
        status TEXT NOT NULL DEFAULT 'active'
            CHECK(status IN ('active','superseded','unpublished','rolled_back')),
        actor TEXT NOT NULL DEFAULT '',
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        UNIQUE(channel,package_name,version_code))''')
    db.execute('''CREATE UNIQUE INDEX IF NOT EXISTS android_ota_one_active
        ON android_ota_publications(channel,package_name) WHERE status='active' ''')
    db.execute('''CREATE INDEX IF NOT EXISTS android_ota_history
        ON android_ota_publications(channel,package_name,version_code DESC)''')
    db.execute('''CREATE TABLE IF NOT EXISTS android_ota_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        publication_id INTEGER NOT NULL REFERENCES android_ota_publications(id),
        action TEXT NOT NULL, actor TEXT NOT NULL DEFAULT '',
        detail TEXT NOT NULL DEFAULT '{}', created_at INTEGER NOT NULL)''')


def _fields(data):
    if not isinstance(data, dict):
        raise ValueError('Publicação inválida')
    out = {}
    for key, value in data.items():
        field = _ALIASES.get(key)
        if field is None:
            continue  # action/id e campos futuros do painel não quebram
        if field in out and out[field] != value:
            raise ValueError('Campo repetido com valores diferentes: ' + key)
        out[field] = value
    return out


def valid_package(value):
    return isinstance(value, str) and len(value) <= 255 and bool(_PACKAGE.fullmatch(value))


def valid_channel_package(channel, package):
    if channel not in CHANNELS or not valid_package(package):
        return False
    preview_pkg = package.startswith(STABLE_PACKAGE + '.nativepreview')
    return preview_pkg if channel == 'preview' else not preview_pkg


def clean_apk_url(value):
    """HTTPS sem credencial embutida; devolve a URL ou levanta ValueError."""
    parsed = android_ota.https_url(value.strip() if isinstance(value, str) else value)
    if parsed is None:
        raise ValueError('URL do APK precisa ser HTTPS válida, sem fragmento')
    if parsed.username is not None or parsed.password is not None:
        raise ValueError('URL do APK não pode conter usuário/senha')
    if parsed.port not in (None, 443):
        raise ValueError('URL do APK precisa usar a porta HTTPS padrão')
    for key, _ in parse_qsl(parsed.query, keep_blank_values=True):
        if _CREDENTIAL_PARAM.search(key):
            raise ValueError('URL do APK não pode conter credencial em parâmetro')
    return value.strip()


def _hash(value, field, required):
    if value in (None, ''):
        if required:
            raise ValueError(field + ' é obrigatório (64 caracteres hexadecimais)')
        return ''
    if not isinstance(value, str) or not android_ota.VALID_HASH.fullmatch(value.strip()):
        raise ValueError(field + ' inválido (64 caracteres hexadecimais)')
    return value.strip().lower()


def _rollout(value):
    if value is None:
        return 100
    if type(value) is not int or not 0 <= value <= 100:
        raise ValueError('Rollout precisa ser um percentual inteiro de 0 a 100')
    return value


def _groups(db, value):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 500:
        raise ValueError('Revendas do rollout inválidas')
    groups = []
    for item in value:
        if type(item) is not int or not 1 <= item <= 2 ** 63 - 1:
            raise ValueError('Revenda do rollout inválida')
        if item not in groups:
            groups.append(item)
    if groups and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_groups'").fetchone():
        known = {row[0] for row in db.execute(
            'SELECT id FROM client_groups WHERE id IN (%s)' % ','.join('?' * len(groups)), groups)}
        missing = [g for g in groups if g not in known]
        if missing:
            raise ValueError('Revenda não encontrada: ' + ', '.join(map(str, missing)))
    return sorted(groups)


def _validate(db, data):
    f = _fields(data)
    channel, package = f.get('channel'), f.get('package_name')
    if channel not in CHANNELS:
        raise ValueError('Canal precisa ser stable ou preview')
    if not valid_package(package):
        raise ValueError('Pacote (packageName) inválido')
    if not valid_channel_package(channel, package):
        raise ValueError('Pacote não pertence ao canal ' + channel)
    code = f.get('version_code')
    if type(code) is not int or not 0 < code <= android_ota.MAX_CODE:
        raise ValueError('versionCode inválido')
    name = f.get('version_name')
    if not isinstance(name, str) or not _VERSION_NAME.fullmatch(name.strip()):
        raise ValueError('versionName inválido')
    size = f.get('size_bytes') or 0
    if type(size) is not int or not 0 <= size <= MAX_APK_BYTES:
        raise ValueError('sizeBytes inválido')
    mandatory = f.get('mandatory', False)
    if type(mandatory) is not bool:
        raise ValueError('mandatory precisa ser verdadeiro ou falso')
    return dict(
        channel=channel, package_name=package, version_code=code,
        version_name=name.strip(), apk_url=clean_apk_url(f.get('apk_url')),
        sha256=_hash(f.get('sha256'), 'sha256', True),
        signature_sha256=_hash(f.get('signature_sha256'), 'signatureSha256', False),
        size_bytes=size, notes=android_ota.clean_notes(f.get('notes')),
        mandatory=mandatory, rollout_percent=_rollout(f.get('rollout_percent')),
        reseller_group_ids=_groups(db, f.get('reseller_group_ids')))


def _event(db, publication_id, action, actor, now, detail=None):
    db.execute('INSERT INTO android_ota_events(publication_id,action,actor,detail,created_at)'
               ' VALUES (?,?,?,?,?)',
               (publication_id, action, actor or '', json.dumps(detail or {}), now))


def public(row):
    """Representação completa (admin/histórico) de uma publicação."""
    return dict(
        id=row['id'], channel=row['channel'], packageName=row['package_name'],
        versionCode=row['version_code'], versionName=row['version_name'],
        apkUrl=row['apk_url'], sha256=row['sha256'],
        signatureSha256=row['signature_sha256'], sizeBytes=row['size_bytes'],
        notes=row['notes'], mandatory=bool(row['mandatory']),
        rolloutPercent=row['rollout_percent'],
        resellerGroupIds=json.loads(row['reseller_group_ids'] or '[]'),
        status=row['status'], actor=row['actor'],
        createdAt=row['created_at'], updatedAt=row['updated_at'])


def publish(db, data, actor='', now=None):
    now = int(time.time()) if now is None else now
    migrate(db)
    values = _validate(db, data)
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    highest = db.execute(
        'SELECT MAX(version_code) FROM android_ota_publications'
        ' WHERE channel=? AND package_name=?',
        (values['channel'], values['package_name'])).fetchone()[0]
    if highest is not None and values['version_code'] <= highest:
        raise ValueError(
            'versionCode precisa ser maior que o já publicado neste canal/pacote (%d);'
            ' para voltar, use rollback' % highest)
    db.execute(
        "UPDATE android_ota_publications SET status='superseded',updated_at=?"
        " WHERE channel=? AND package_name=? AND status='active'",
        (now, values['channel'], values['package_name']))
    cur = db.execute(
        '''INSERT INTO android_ota_publications(channel,package_name,version_code,
           version_name,apk_url,sha256,signature_sha256,size_bytes,notes,mandatory,
           rollout_percent,reseller_group_ids,status,actor,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'active',?,?,?)''',
        (values['channel'], values['package_name'], values['version_code'],
         values['version_name'], values['apk_url'], values['sha256'],
         values['signature_sha256'], values['size_bytes'], values['notes'],
         int(values['mandatory']), values['rollout_percent'],
         json.dumps(values['reseller_group_ids']), actor or '', now, now))
    _event(db, cur.lastrowid, 'publish', actor, now,
           {'rolloutPercent': values['rollout_percent'],
            'resellerGroupIds': values['reseller_group_ids']})
    return public(_row(db, cur.lastrowid))


def _row(db, publication_id):
    return db.execute('SELECT * FROM android_ota_publications WHERE id=?',
                      (publication_id,)).fetchone()


def _target(db, data):
    """Publicação ativa por id ou por canal+pacote (despublicar/rollout)."""
    if not isinstance(data, dict):
        raise ValueError('Publicação inválida')
    if type(data.get('id')) is int:
        row = _row(db, data['id'])
        if not row:
            raise ValueError('Publicação não encontrada')
        return row
    f = _fields(data)
    channel, package = f.get('channel'), f.get('package_name')
    if channel not in CHANNELS or not valid_package(package):
        raise ValueError('Informe o id ou o canal e o pacote da publicação')
    row = db.execute(
        "SELECT * FROM android_ota_publications WHERE channel=? AND package_name=?"
        " AND status='active'", (channel, package)).fetchone()
    if not row:
        raise ValueError('Nenhuma publicação ativa neste canal/pacote')
    return row


def unpublish(db, data, actor='', now=None):
    now = int(time.time()) if now is None else now
    migrate(db)
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    row = _target(db, data)
    if row['status'] != 'active':
        raise ValueError('Somente a publicação ativa pode ser despublicada')
    db.execute("UPDATE android_ota_publications SET status='unpublished',updated_at=?"
               ' WHERE id=?', (now, row['id']))
    _event(db, row['id'], 'unpublish', actor, now)
    return public(_row(db, row['id']))


def rollback(db, data, actor='', now=None):
    """Reativa a publicação indicada (ou a anterior à ativa) e retira a atual."""
    now = int(time.time()) if now is None else now
    migrate(db)
    if not isinstance(data, dict):
        raise ValueError('Publicação inválida')
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    if type(data.get('id')) is int:
        target = _row(db, data['id'])
        if not target:
            raise ValueError('Publicação não encontrada')
    else:
        f = _fields(data)
        channel, package = f.get('channel'), f.get('package_name')
        if channel not in CHANNELS or not valid_package(package):
            raise ValueError('Informe o id ou o canal e o pacote da publicação')
        current = db.execute(
            "SELECT * FROM android_ota_publications WHERE channel=? AND package_name=?"
            " AND status='active'", (channel, package)).fetchone()
        ceiling = current['version_code'] if current else android_ota.MAX_CODE + 1
        target = db.execute(
            'SELECT * FROM android_ota_publications WHERE channel=? AND package_name=?'
            " AND version_code<? AND status IN ('superseded','unpublished','rolled_back')"
            ' ORDER BY version_code DESC LIMIT 1',
            (channel, package, ceiling)).fetchone()
        if not target:
            raise ValueError('Não há publicação anterior para rollback')
    current = db.execute(
        "SELECT * FROM android_ota_publications WHERE channel=? AND package_name=?"
        " AND status='active'", (target['channel'], target['package_name'])).fetchone()
    if current and current['id'] == target['id']:
        raise ValueError('Esta publicação já está ativa')
    if current:
        if target['version_code'] > current['version_code']:
            raise ValueError('Rollback só reativa versão anterior à ativa;'
                             ' para avançar, publique uma nova')
        db.execute("UPDATE android_ota_publications SET status='rolled_back',updated_at=?"
                   ' WHERE id=?', (now, current['id']))
        _event(db, current['id'], 'rolled_back', actor, now, {'toId': target['id']})
    db.execute("UPDATE android_ota_publications SET status='active',updated_at=? WHERE id=?",
               (now, target['id']))
    _event(db, target['id'], 'rollback', actor, now,
           {'fromId': current['id'] if current else None})
    return public(_row(db, target['id']))


def update_rollout(db, data, actor='', now=None):
    now = int(time.time()) if now is None else now
    migrate(db)
    f = _fields(data)
    if 'rollout_percent' not in f and 'reseller_group_ids' not in f:
        raise ValueError('Informe rolloutPercent e/ou resellerGroupIds')
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    row = _target(db, data)
    if row['status'] != 'active':
        raise ValueError('Rollout só pode ser ajustado na publicação ativa')
    percent = _rollout(f['rollout_percent']) if 'rollout_percent' in f else row['rollout_percent']
    groups = (_groups(db, f['reseller_group_ids']) if 'reseller_group_ids' in f
              else json.loads(row['reseller_group_ids'] or '[]'))
    db.execute('UPDATE android_ota_publications SET rollout_percent=?,reseller_group_ids=?,'
               'updated_at=? WHERE id=?', (percent, json.dumps(groups), now, row['id']))
    _event(db, row['id'], 'rollout', actor, now,
           {'rolloutPercent': percent, 'resellerGroupIds': groups})
    return public(_row(db, row['id']))


def history(db, limit=100):
    migrate(db)
    limit = max(1, min(int(limit), 500))
    rows = db.execute('SELECT * FROM android_ota_publications ORDER BY id DESC LIMIT ?',
                      (limit,)).fetchall()
    events = db.execute(
        'SELECT publication_id,action,actor,detail,created_at FROM android_ota_events'
        ' ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
    publications = [public(r) for r in rows]
    return dict(
        publications=publications,
        active=[p for p in publications if p['status'] == 'active'],
        events=[dict(publicationId=e['publication_id'], action=e['action'], actor=e['actor'],
                     detail=json.loads(e['detail'] or '{}'), createdAt=e['created_at'])
                for e in events])


def bucket(channel, package, version_code, device_key):
    digest = hashlib.sha256(
        ('%s:%s:%d:%s' % (channel, package, version_code, device_key)).encode()).digest()
    return int.from_bytes(digest[:8], 'big') % 100


def _eligible(row, device_key, group_id):
    groups = json.loads(row['reseller_group_ids'] or '[]')
    if groups and group_id not in groups:
        return False
    percent = row['rollout_percent']
    if percent >= 100:
        return True
    if percent <= 0 or not device_key:
        return False
    return bucket(row['channel'], row['package_name'], row['version_code'],
                  device_key) < percent


def offer(db, channel, package, device_key='', group_id=None):
    """Melhor publicação ofertável, ou None.

    Ativa primeiro; fora do rollout/revenda dela, a substituída anterior
    continua ofertável. Despublicada/rollback nunca é fallback. Se a
    ativa foi despublicada não há ativa e nada é ofertado.
    """
    migrate(db)
    rows = db.execute(
        'SELECT * FROM android_ota_publications WHERE channel=? AND package_name=?'
        " AND status IN ('active','superseded') ORDER BY version_code DESC",
        (channel, package)).fetchall()
    if not rows or rows[0]['status'] != 'active':
        return None
    for row in rows:
        if _eligible(row, device_key, group_id):
            return public(row)
    return None

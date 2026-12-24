"""Presença do player para o Monitoramento do painel WhoVision.

Contrato (frente painel/player consome exatamente isto):

POST /api/device/player-presence   (app; Authorization: Bearer <token do aparelho>)
  O MAC, quando enviado, é só conferência de identidade: nunca autoriza
  sozinho. Corpo JSON (campos extras são recusados):
    {
      "session": "0123456789abcdef0123456789abcdef",  // id opaco da sessão do player
      "action": "heartbeat" | "stop",                 // padrão "heartbeat"
      "state": "playing" | "paused" | "buffering" | "idle",
      "mac": "02:AA:BB:CC:DD:EE",                     // opcional, conferido
      "profile": "principal",                         // opcional
      "platform": "android_tv",                       // opcional; enum do painel
                                                      // ou apelido nativo
                                                      // (android, fire_tv, roku…)
      "app_version": "2.0.6",                         // opcional, aditivo
      "content": null | {
        "kind": "live" | "movie" | "series" | "episode",
        "title": "Nome do canal/filme/episódio",
        "series_title": "Nome da série",              // só episode/series
        "season": 1, "episode": 2,                    // só episode
        "category": "Filmes"                          // opcional
      },
      "position_seconds": 123,                        // opcional
      "duration_seconds": 3600                        // opcional
    }
  Resposta 200: {"ok": true, "online": bool, "server_time": epoch,
    "heartbeat_interval_seconds": 15, "online_window_seconds": 45,
    "started_at": epoch, "watching_seconds": int, "last_heartbeat_at": epoch}
  "started_at"/"watching_seconds" são medidos pelo servidor (relógio do
  cliente nunca é aceito): troca de sessão/conteúdo reinicia a contagem e
  pausas/lacunas offline (>45s sem heartbeat) não somam tempo assistido.

POST /api/presence/watching  (alias do player; mesmo Bearer)
  {"watching": true, "title": str, "kind": "live|movie|episode|series",
   "episode": "T1 E2 · nome" | "", "platform": "web|android|msx|android_tv|…",
   "app_version": "2.0.6", "started_at": epoch}
  ou  {"watching": false} para parar/pausar. platform/app_version são
  aditivos: heartbeat sem eles continua aceito e preserva o último valor.
  started_at do cliente só é aceito dentro de [agora-12h, agora+60s].

GET /api/admin/monitoring[?status=all|online|offline&limit=1..500]
  (painel; cookie de sessão admin/revenda. Admin vê todos; revenda — inclusive
  acesso delegado — só aparelhos do seu group_id, igual a /api/admin/devices,
  que já expõe o MAC completo dos próprios clientes.)
  Resposta 200: {"server_time": epoch, "online_window_seconds": 45,
    "heartbeat_interval_seconds": 15, "retention_seconds": 604800,
    "summary": {"total": int, "online": int, "offline": int, "watching": int},
    "items": [{
      "device_code": str, "mac": str, "name": str, "group_id": int|null,
      "reseller_name": str|null, "platform": str|null,
      "app_version": str|null, "profile": str|null,
      "online": bool, "state": "playing"|"paused"|"buffering"|"idle"|"stopped",
      "content": null | {"kind": str, "title": str|null,
        "series_title": str|null, "season": int|null, "episode": int|null,
        "category": str|null, "restricted": bool},
      "position_seconds": number|null, "duration_seconds": number|null,
      "started_at": epoch, "watching_seconds": int,
      "last_heartbeat_at": epoch, "last_activity_at": epoch,
      "expires_at": epoch, "device_status": "active"|"blocked"|"expired"
    }]}
  Online = heartbeat há no máximo 45s, aparelho com licença ativa e sessão
  ainda vigente (token não revogado/rotacionado). Sem heartbeat novo, a linha
  vira "última atividade" e é apagada após a retenção (7 dias). Conteúdo de
  categoria adulta explícita é redigido (title/category null, restricted true).
"""
import hashlib
import math
import re
import time

import admin_multiplatform as multi
import credits
from device_identity import device_mac, normalize_mac
from parental_categories import adult_category

PRESENCE_PATH = '/api/device/player-presence'
# Alias do bundle do player (cinema_watching_presence.py), traduzido abaixo.
WATCHING_PATH = '/api/presence/watching'
PANEL_PATH = '/api/admin/monitoring'
ONLINE_WINDOW_SECONDS = 45
HEARTBEAT_INTERVAL_SECONDS = 15
RETENTION_SECONDS = 7 * 86400
DEFAULT_LIMIT = 200
MAX_LIMIT = 500

_TOKEN = re.compile(r'[A-Za-z0-9_-]{32,128}')
_SESSION = re.compile(r'[A-Za-z0-9_-]{16,64}')
_PROFILE = re.compile(r'[a-z0-9_-]{1,60}')
_STATES = ('playing', 'paused', 'buffering', 'idle')
_KINDS = ('live', 'movie', 'series', 'episode')
_BODY_KEYS = {'session', 'action', 'state', 'mac', 'profile', 'platform',
              'app_version', 'content', 'position_seconds', 'duration_seconds'}
# Apelidos que clientes nativos podem informar além do enum do painel.
# O valor guardado é o apelido normalizado; o painel rotula para exibição.
_PLATFORM_ALIASES = {'android': 'android', 'android_native': 'android',
                     'native_android': 'android', 'fire_tv': 'fire_tv',
                     'firetv': 'fire_tv', 'roku': 'roku', 'web': 'web',
                     'msx': 'msx'}


def _platform(value):
    if value is None:
        return None
    if value in multi.PLATFORMS:
        return value
    if isinstance(value, str) and value.lower() in _PLATFORM_ALIASES:
        return _PLATFORM_ALIASES[value.lower()]
    _reject()


def _app_version(value):
    try:
        return multi.version(value)
    except ValueError:
        _reject()
_CONTENT_KEYS = {'kind', 'title', 'series_title', 'season', 'episode', 'category'}
# Título/categoria nunca podem carregar URL nem credencial do provedor.
_UNSAFE_TEXT = re.compile(
    r'://|\bwww\.|\b(?:password|passwd|username|api[_-]?key|token|bearer)\s*[:=]',
    re.I)

_clock = time.time


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _reject(message='Dados de presença inválidos'):
    raise Problem(400, message)


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS player_presence(
        device TEXT PRIMARY KEY,
        binding TEXT NOT NULL,
        session_hash TEXT NOT NULL,
        state TEXT NOT NULL,
        profile TEXT,
        platform TEXT,
        kind TEXT,
        title TEXT,
        series_title TEXT,
        season INTEGER,
        episode INTEGER,
        category TEXT,
        restricted INTEGER NOT NULL DEFAULT 0,
        position_seconds REAL,
        duration_seconds REAL,
        started_at INTEGER NOT NULL,
        watching_seconds INTEGER NOT NULL DEFAULT 0,
        last_heartbeat_at INTEGER NOT NULL
      )""")
    columns = {r[1] for r in db.execute('PRAGMA table_info(player_presence)')}
    if 'app_version' not in columns:
        db.execute('ALTER TABLE player_presence ADD COLUMN app_version TEXT')
    db.execute("""CREATE INDEX IF NOT EXISTS player_presence_recent
        ON player_presence(last_heartbeat_at DESC)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS wv_player_presence_device_removed
        AFTER DELETE ON devices BEGIN
          DELETE FROM player_presence WHERE device=OLD.code;
        END""")


def _text(value, limit=180):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(not c.isprintable() for c in value)
            or _UNSAFE_TEXT.search(value)):
        _reject()
    return value.strip()


def _seconds(value, *, allow_zero):
    if type(value) not in (int, float) or not math.isfinite(value):
        _reject()
    if value < 0 or value > 432_000 or (value == 0 and not allow_zero):
        _reject()
    return round(float(value), 3)


def _content(value):
    if value is None:
        return None
    if not isinstance(value, dict) or not {'kind', 'title'} <= set(value) <= _CONTENT_KEYS:
        _reject()
    kind = value['kind']
    if kind not in _KINDS:
        _reject()
    title = _text(value['title'])
    category = _text(value['category']) if 'category' in value else None
    series_title = season = episode = None
    if kind in ('series', 'episode'):
        if 'series_title' in value:
            series_title = _text(value['series_title'])
    elif 'series_title' in value:
        _reject()
    if kind == 'episode':
        for key in ('season', 'episode'):
            if key in value:
                if type(value[key]) is not int or not 0 <= value[key] <= 9999:
                    _reject()
        season, episode = value.get('season'), value.get('episode')
    elif 'season' in value or 'episode' in value:
        _reject()
    if adult_category(category):
        # Categoria adulta explícita da lista: o painel vê que está assistindo
        # algo restrito, sem título/categoria do conteúdo.
        return {'kind': kind, 'title': None, 'series_title': None,
                'season': season, 'episode': episode, 'category': None,
                'restricted': True}
    return {'kind': kind, 'title': title, 'series_title': series_title,
            'season': season, 'episode': episode, 'category': category,
            'restricted': False}


def _payload(body):
    if not isinstance(body, dict) or not {'session', 'state'} <= set(body) <= _BODY_KEYS:
        _reject()
    session, state = body['session'], body['state']
    action = body.get('action', 'heartbeat')
    if (not isinstance(session, str) or not _SESSION.fullmatch(session)
            or state not in _STATES or action not in ('heartbeat', 'stop')):
        _reject()
    profile = body.get('profile')
    if profile is not None and (not isinstance(profile, str)
                                or not _PROFILE.fullmatch(profile)):
        _reject()
    platform = _platform(body.get('platform'))
    app_version = _app_version(body.get('app_version'))
    mac = body.get('mac')
    if mac is not None:
        mac = normalize_mac(mac)
        if not mac:
            _reject('MAC inválido')
    content = _content(body.get('content'))
    if state == 'idle' and content is not None:
        _reject()
    if state != 'idle' and content is None:
        _reject()
    position = (_seconds(body['position_seconds'], allow_zero=True)
                if 'position_seconds' in body else None)
    duration = (_seconds(body['duration_seconds'], allow_zero=False)
                if 'duration_seconds' in body else None)
    if position is not None and duration is not None and position > duration:
        _reject()
    return {'session': session, 'action': action, 'state': state, 'mac': mac,
            'profile': profile, 'platform': platform,
            'app_version': app_version, 'content': content,
            'position_seconds': position, 'duration_seconds': duration,
            'started_at_hint': None}


def execute_presence(connect, token, rate, body):
    """Registra heartbeat do player; só o Bearer do aparelho autoriza."""
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise Problem(401, 'Dispositivo não autenticado')
    return _execute(connect, token, rate, _payload(body))


_EPISODE_LABEL = re.compile(r'T(\d{1,4}) E(\d{1,4})(?: · (.+))?$')


def execute_watching(connect, token, rate, body):
    """Traduz o heartbeat simples do bundle do player para o contrato acima."""
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise Problem(401, 'Dispositivo não autenticado')
    if not isinstance(body, dict) or body.get('watching') not in (True, False):
        _reject()
    if body['watching'] is False:
        if set(body) != {'watching'}:
            _reject()
        return _execute(connect, token, rate, {
            'session': 'watching-stop', 'action': 'stop', 'state': 'idle',
            'mac': None, 'profile': None, 'platform': None,
            'app_version': None, 'content': None,
            'position_seconds': None, 'duration_seconds': None,
            'started_at_hint': None})
    if not {'watching', 'title', 'kind'} <= set(body) <= {
            'watching', 'title', 'kind', 'episode', 'platform',
            'app_version', 'started_at'}:
        _reject()
    kind, title = body['kind'], _text(body['title'], 160)
    if kind not in _KINDS:
        _reject()
    episode_label = body.get('episode', '')
    if not isinstance(episode_label, str) or len(episode_label) > 160:
        _reject()
    episode_label = episode_label.strip()
    platform = _platform(body.get('platform'))
    app_version = _app_version(body.get('app_version'))
    content = {'kind': kind, 'title': title, 'series_title': None,
               'season': None, 'episode': None, 'category': None,
               'restricted': False}
    if kind in ('series', 'episode'):
        content['series_title'] = title
    if kind == 'episode' and episode_label:
        match = _EPISODE_LABEL.fullmatch(episode_label)
        if match:
            content['season'] = int(match[1])
            content['episode'] = int(match[2])
            if match[3]:
                content['title'] = _text(match[3], 160)
        else:
            content['title'] = _text(episode_label, 160)
    elif episode_label:
        _reject()
    hint = body.get('started_at')
    now = int(_clock())
    if type(hint) is not int or not now - 43200 <= hint <= now + 60:
        hint = None
    session = 'watching-' + _hash('|'.join(
        (kind, title, episode_label, platform or '')))[:24]
    return _execute(connect, token, rate, {
        'session': session, 'action': 'heartbeat', 'state': 'playing',
        'mac': None, 'profile': None, 'platform': platform,
        'app_version': app_version,
        'content': content, 'position_seconds': None,
        'duration_seconds': None, 'started_at_hint': hint})


def _execute(connect, token, rate, data):
    hashed = _hash(token)
    if not rate(('player-presence', hashed), 60, 60):
        raise Problem(429, 'Tente novamente em instantes')
    now = int(_clock())
    binding = _hash('player-presence:' + hashed)
    session_hash = _hash('player-session:' + data['session'])
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM player_presence WHERE last_heartbeat_at<?',
                   (now - RETENTION_SECONDS,))
        row = db.execute("""SELECT d.code,d.expires,d.blocked,d.seen,d.last_seen_at,
                d.platform AS device_platform,d.app_version AS device_app_version,
                COALESCE(m.archived,0) AS archived,a.native_mac
            FROM devices d LEFT JOIN client_meta m ON m.code=d.code
            LEFT JOIN android_device_cloud a ON a.device=d.code
            WHERE d.tokenhash=?""", (hashed,)).fetchone()
        if not row:
            raise Problem(401, 'Dispositivo não autenticado')
        code = row['code']
        if data['mac'] and data['mac'] not in (device_mac(code), row['native_mac']):
            raise Problem(401, 'Dispositivo não autenticado')
        if (row['blocked'] or row['archived'] or not row['expires']
                or row['expires'] <= now
                or credits.device_financial_blocked(db, code, now)):
            # Licença caiu no meio da sessão: some do monitoramento na hora.
            db.execute('DELETE FROM player_presence WHERE device=? AND binding=?',
                       (code, binding))
            db.commit()  # connect() desfaz a transação ao propagar o erro
            raise Problem(403, 'Dispositivo sem licença ativa')
        previous = db.execute(
            'SELECT * FROM player_presence WHERE device=?', (code,)).fetchone()
        if previous and previous['binding'] == binding:
            # platform/app_version são aditivos: heartbeat que omite os
            # campos não apaga o que o app já informou nesta sessão.
            if data['platform'] is None:
                data = dict(data, platform=previous['platform'])
            if data['app_version'] is None:
                data = dict(data, app_version=previous['app_version'])
        content = data['content']
        if (data['action'] == 'stop' and content is None and previous
                and previous['binding'] == binding):
            # Parada sem repetir o conteúdo (alias do player): preserva o que
            # estava tocando como última atividade, sem inventar nada.
            session_hash = previous['session_hash']
            data = dict(data, profile=data['profile'] or previous['profile'],
                        platform=data['platform'] or previous['platform'])
            if previous['kind']:
                content = {'kind': previous['kind'], 'title': previous['title'],
                           'series_title': previous['series_title'],
                           'season': previous['season'],
                           'episode': previous['episode'],
                           'category': previous['category'],
                           'restricted': bool(previous['restricted'])}
        identity = (session_hash, content['kind'] if content else None,
                    content['title'] if content else None,
                    content['series_title'] if content else None,
                    content['season'] if content else None,
                    content['episode'] if content else None)
        if data['action'] == 'stop' and content is None:
            # Parada sem presença anterior (ou de sessão já revogada): nada a
            # registrar, nenhum cliente "offline" inventado no painel.
            db.commit()
            return {'ok': True, 'online': False, 'server_time': now,
                    'heartbeat_interval_seconds': HEARTBEAT_INTERVAL_SECONDS,
                    'online_window_seconds': ONLINE_WINDOW_SECONDS,
                    'started_at': now, 'watching_seconds': 0,
                    'last_heartbeat_at': now}
        same = bool(previous and previous['binding'] == binding
                    and (previous['state'] != 'stopped'
                         or data['action'] == 'stop')
                    and (previous['session_hash'], previous['kind'],
                         previous['title'], previous['series_title'],
                         previous['season'], previous['episode']) == identity)
        if same:
            started_at = previous['started_at']
            watching = previous['watching_seconds']
            gap = now - previous['last_heartbeat_at']
            if previous['state'] in ('playing', 'buffering') and 0 < gap <= ONLINE_WINDOW_SECONDS:
                watching += gap
        else:
            started_at, watching = now, 0
            hint = data.get('started_at_hint')
            if hint is not None and content is not None:
                started_at = min(hint, now)
                watching = now - started_at
        state = 'stopped' if data['action'] == 'stop' else data['state']
        db.execute("""INSERT INTO player_presence(device,binding,session_hash,state,
                profile,platform,app_version,kind,title,series_title,season,episode,category,
                restricted,position_seconds,duration_seconds,started_at,
                watching_seconds,last_heartbeat_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(device) DO UPDATE SET binding=excluded.binding,
                session_hash=excluded.session_hash,state=excluded.state,
                profile=excluded.profile,platform=excluded.platform,
                app_version=excluded.app_version,
                kind=excluded.kind,title=excluded.title,
                series_title=excluded.series_title,season=excluded.season,
                episode=excluded.episode,category=excluded.category,
                restricted=excluded.restricted,
                position_seconds=excluded.position_seconds,
                duration_seconds=excluded.duration_seconds,
                started_at=excluded.started_at,
                watching_seconds=excluded.watching_seconds,
                last_heartbeat_at=excluded.last_heartbeat_at""",
            (code, binding, session_hash, state, data['profile'],
             data['platform'], data['app_version'],
             content['kind'] if content else None,
             content['title'] if content else None,
             content['series_title'] if content else None,
             content['season'] if content else None,
             content['episode'] if content else None,
             content['category'] if content else None,
             int(content['restricted']) if content else 0,
             data['position_seconds'], data['duration_seconds'],
             started_at, watching, now))
        # Plataforma/versão canônicas informadas pelo app autenticado também
        # valem para a ficha do cliente; apelido genérico não sobrescreve.
        if (data['platform'] in multi.PLATFORMS
                and data['platform'] != row['device_platform']):
            db.execute('''UPDATE devices SET platform=?,platform_observed_at=?
                WHERE code=?''', (data['platform'], now, code))
        if (data['app_version']
                and data['app_version'] != row['device_app_version']):
            db.execute('UPDATE devices SET app_version=? WHERE code=?',
                       (data['app_version'], code))
        # Última atividade geral do aparelho, no máximo 1 escrita/minuto.
        if max(row['seen'] or 0, row['last_seen_at'] or 0) < now - 60:
            db.execute('UPDATE devices SET seen=?,last_seen_at=? WHERE code=?',
                       (now, now, code))
    return {'ok': True, 'online': state != 'stopped', 'server_time': now,
            'heartbeat_interval_seconds': HEARTBEAT_INTERVAL_SECONDS,
            'online_window_seconds': ONLINE_WINDOW_SECONDS,
            'started_at': started_at, 'watching_seconds': watching,
            'last_heartbeat_at': now}


def snapshot(connect, identity, status='all', limit=DEFAULT_LIMIT):
    """Monitoramento do painel, escopado por admin/revenda da sessão."""
    if status not in ('all', 'online', 'offline'):
        _reject('Filtro de monitoramento inválido')
    if type(limit) is not int or not 1 <= limit <= MAX_LIMIT:
        _reject('Limite de monitoramento inválido')
    if not identity or identity.get('role') not in ('admin', 'reseller'):
        raise Problem(401, 'Entre no painel')
    now = int(_clock())
    group = identity.get('group_id') if identity['role'] == 'reseller' else None
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM player_presence WHERE last_heartbeat_at<?',
                   (now - RETENTION_SECONDS,))
        if group is not None and not db.execute(
                """SELECT 1 FROM reseller_accounts
                   WHERE id=? AND group_id=? AND enabled=1 AND generation=?""",
                (identity['id'], group, identity['generation'])).fetchone():
            db.commit()
            raise Problem(401, 'Sessão inválida')
        rows = db.execute("""SELECT p.*,d.name,d.expires,d.blocked,d.tokenhash,
                d.platform AS device_platform,d.app_version AS device_app_version,
                m.group_id,m.category AS plan_category,
                g.name AS reseller_name,a.native_mac
            FROM player_presence p JOIN devices d ON d.code=p.device
            LEFT JOIN client_meta m ON m.code=d.code
            LEFT JOIN client_groups g ON g.id=m.group_id
            LEFT JOIN android_device_cloud a ON a.device=d.code
            WHERE COALESCE(m.archived,0)=0 AND (? IS NULL OR m.group_id=?)
            ORDER BY p.last_heartbeat_at DESC""", (group, group)).fetchall()
        financial = {}
        items = []
        for row in rows:
            # Token rotacionado/revogado (ex.: force logout) mata a presença
            # antiga mesmo dentro da janela online.
            if row['binding'] != _hash('player-presence:' + row['tokenhash']):
                continue
            bucket = row['group_id']
            if bucket not in financial:
                financial[bucket] = credits.financial_blocked(db, bucket, now)
            financially_blocked = bool(row['plan_category'] == 'monthly'
                                       and financial[bucket])
            if row['blocked']:
                device_status = 'blocked'
            elif not row['expires'] or row['expires'] <= now:
                device_status = 'expired'
            else:
                device_status = 'active'
            online = bool(row['state'] != 'stopped'
                          and now - row['last_heartbeat_at'] <= ONLINE_WINDOW_SECONDS
                          and device_status == 'active'
                          and not financially_blocked)
            watching = row['watching_seconds']
            if online and row['state'] in ('playing', 'buffering'):
                watching += max(0, min(now - row['last_heartbeat_at'],
                                       ONLINE_WINDOW_SECONDS))
            content = None
            if row['kind']:
                content = {'kind': row['kind'], 'title': row['title'],
                           'series_title': row['series_title'],
                           'season': row['season'], 'episode': row['episode'],
                           'category': row['category'],
                           'restricted': bool(row['restricted'])}
            items.append({
                'device_code': row['device'],
                'mac': row['native_mac'] or device_mac(row['device']),
                'name': row['name'], 'group_id': bucket,
                'reseller_name': row['reseller_name'],
                'platform': row['platform'] or row['device_platform'],
                'app_version': row['app_version'] or row['device_app_version'],
                'profile': row['profile'], 'online': online,
                'state': row['state'], 'content': content,
                'position_seconds': row['position_seconds'],
                'duration_seconds': row['duration_seconds'],
                'started_at': row['started_at'],
                'watching_seconds': watching,
                'last_heartbeat_at': row['last_heartbeat_at'],
                'last_activity_at': row['last_heartbeat_at'],
                'expires_at': row['expires'],
                'device_status': device_status})
    items.sort(key=lambda item: (not item['online'], -item['last_heartbeat_at']))
    summary = {'total': len(items),
               'online': sum(item['online'] for item in items),
               'watching': sum(item['online'] and item['content'] is not None
                               and item['state'] in ('playing', 'buffering')
                               for item in items)}
    summary['offline'] = summary['total'] - summary['online']
    if status != 'all':
        items = [item for item in items if item['online'] == (status == 'online')]
    return {'server_time': now,
            'online_window_seconds': ONLINE_WINDOW_SECONDS,
            'heartbeat_interval_seconds': HEARTBEAT_INTERVAL_SECONDS,
            'retention_seconds': RETENTION_SECONDS,
            'summary': summary, 'items': items[:limit]}

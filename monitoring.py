"""Presença do player para o Monitoramento do painel WhoVision.

Contrato (frente painel/player consome exatamente isto):

POST /api/device/player-presence   (app; Authorization: Bearer <token do aparelho>)
  O MAC, quando enviado, é só conferência de identidade: nunca autoriza
  sozinho. Corpo JSON canônico (formatos nativos equivalentes também são
  aceitos, ver "Tolerância" abaixo):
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
      "surface": "preview"|"fullscreen"|"vod",        // opcional: prévia
                                                      // encaixada, tela cheia
                                                      // ao vivo ou VOD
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
    "started_at": epoch, "watching_seconds": int, "last_heartbeat_at": epoch,
    "surface": "preview"|"fullscreen"|"vod"|null}
  Sem surface informada, o servidor deriva do conteúdo (live=fullscreen,
  filme/série/episódio=vod) e preserva a surface anterior quando o mesmo
  conteúdo segue tocando; prévia -> tela cheia do mesmo canal não reinicia
  o tempo assistindo, só muda o rótulo no painel.

  Tolerância a formatos nativos (app ChatGPT/nativo e clientes antigos):
  presença é telemetria de melhor esforço — formato divergente não pode
  zerar o monitoramento. São aceitos, nos dois endpoints: campos planos
  (title/name/channel, kind/type, category/group, series_title/series,
  season/season_number, episode/episode_number ou rótulo "T1 E2"),
  apelidos de kind (channel/ao_vivo/filme/serie/episodio), de state
  (play/watching/pause/loading/stopped/ended), de action
  (start/resume/pause/release/end), de surface (previa/docked/mini/pip,
  full_screen/tela_cheia, video) ou flags booleanas preview/fullscreen,
  session_id/presence_id (UUID com hífens ok; ausente é derivado do
  conteúdo), profile_id ou profile como objeto {id|name}, platform com
  hífen/espaço (android-tv, firetv, webos, tizen…), version/appVersion,
  position_ms/duration_ms, started_at em ms, números como string e
  campos extras benignos (modelo do aparelho etc., ignorados). Plataforma
  ou versão desconhecidas são descartadas (null), nunca derrubam o
  heartbeat. Chaves de credencial (password/token/secret/username…)
  seguem recusadas com 400; url/stream_url/video_url são ignoradas e
  nunca gravadas. Só o Bearer autoriza, como sempre.
  "started_at"/"watching_seconds" são medidos pelo servidor (relógio do
  cliente nunca é aceito): troca de sessão/conteúdo reinicia a contagem e
  pausas/lacunas offline (>45s sem heartbeat) não somam tempo assistido.

POST /api/presence/watching  (alias do player; mesmo Bearer)
  {"watching": true, "title": str, "kind": "live|movie|episode|series",
   "episode": "T1 E2 · nome" | "", "platform": "web|android|msx|android_tv|…",
   "app_version": "2.0.6", "surface": "preview|fullscreen|vod",
   "started_at": epoch}
  ou  {"watching": false} para parar/pausar (campos extras benignos no
  stop são aceitos). platform/app_version/surface são aditivos: heartbeat
  sem eles continua aceito e preserva o último valor do mesmo conteúdo.
  started_at do cliente (s ou ms) só é aceito dentro de
  [agora-12h, agora+60s]. A prévia ao vivo encaixada (web/MSX) conta como
  assistindo com surface=preview; promover para tela cheia mantém o
  started_at e troca o rótulo.

GET /api/admin/monitoring[?status=all|online|offline&limit=1..500]
  (painel; cookie de sessão admin/revenda. Admin vê todos; revenda — inclusive
  acesso delegado — só aparelhos do seu group_id, igual a /api/admin/devices,
  que já expõe o MAC completo dos próprios clientes.)
  Resposta 200: {"server_time": epoch, "online_window_seconds": 45,
    "heartbeat_interval_seconds": 15, "retention_seconds": 604800,
    "summary": {"total": int, "online": int, "offline": int, "watching": int},
    "surface_summary": {"preview": int, "fullscreen": int, "vod": int},
    "items": [{
      "device_code": str, "mac": str, "name": str, "group_id": int|null,
      "reseller_name": str|null, "platform": str|null,
      "app_version": str|null, "profile": str|null,
      "online": bool, "state": "playing"|"paused"|"buffering"|"idle"|"stopped",
      "surface": "preview"|"fullscreen"|"vod"|null,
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
import sub_devices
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
_STATES = ('playing', 'paused', 'buffering', 'idle')
_KINDS = ('live', 'movie', 'series', 'episode')
SURFACES = ('preview', 'fullscreen', 'vod')
_STATE_ALIASES = {'playing': 'playing', 'play': 'playing',
                  'watching': 'playing', 'active': 'playing',
                  'paused': 'paused', 'pause': 'paused',
                  'buffering': 'buffering', 'loading': 'buffering',
                  'idle': 'idle', 'stopped': 'idle', 'stop': 'idle',
                  'ended': 'idle', 'released': 'idle'}
_ACTION_ALIASES = {'heartbeat': 'heartbeat', 'start': 'heartbeat',
                   'resume': 'heartbeat', 'playing': 'heartbeat',
                   'pause': 'heartbeat', 'paused': 'heartbeat',
                   'stop': 'stop', 'release': 'stop', 'end': 'stop',
                   'ended': 'stop', 'stopped': 'stop'}
_KIND_ALIASES = {'live': 'live', 'channel': 'live', 'ao_vivo': 'live',
                 'tv': 'live', 'movie': 'movie', 'filme': 'movie',
                 'vod': 'movie', 'series': 'series', 'serie': 'series',
                 'episode': 'episode', 'episodio': 'episode'}
_SURFACE_ALIASES = {'preview': 'preview', 'previa': 'preview',
                    'docked': 'preview', 'mini': 'preview', 'pip': 'preview',
                    'picture_in_picture': 'preview', 'inline': 'preview',
                    'fullscreen': 'fullscreen', 'full_screen': 'fullscreen',
                    'tela_cheia': 'fullscreen', 'full': 'fullscreen',
                    'player': 'fullscreen', 'vod': 'vod', 'video': 'vod'}
# Credencial no corpo continua recusada; URL de stream é só ignorada
# (nunca gravada nem exibida), para não derrubar heartbeat nativo.
_CREDENTIAL_KEYS = {'password', 'passwd', 'username', 'user_name', 'token',
                    'access_token', 'refresh_token', 'secret', 'api_key',
                    'apikey', 'authorization', 'cookie', 'credential',
                    'credentials'}
# Apelidos que clientes nativos podem informar além do enum do painel.
# O valor guardado é o apelido normalizado; o painel rotula para exibição.
_PLATFORM_ALIASES = {'android': 'android', 'android_native': 'android',
                     'native_android': 'android', 'androidtv': 'android_tv',
                     'android_phone': 'android_mobile',
                     'android_tablet': 'android_mobile',
                     'fire_tv': 'fire_tv', 'firetv': 'fire_tv',
                     'fire_os': 'fire_tv', 'fireos': 'fire_tv',
                     'roku': 'roku', 'web': 'web', 'browser': 'web',
                     'msx': 'msx', 'lg': 'msx_lg', 'webos': 'msx_lg',
                     'samsung': 'msx_samsung', 'tizen': 'msx_samsung',
                     'generic_msx': 'msx_generic'}


def _norm_key(value):
    if not isinstance(value, str):
        return ''
    return re.sub(r'[\s-]+', '_', value.strip().lower())


def _first(body, *keys):
    for key in keys:
        if isinstance(body, dict) and body.get(key) is not None:
            return body[key]
    return None


def _check_credentials(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key.lower() in _CREDENTIAL_KEYS:
                _reject()
            _check_credentials(item)
    elif isinstance(value, list):
        for item in value:
            _check_credentials(item)


def _platform(value):
    # Plataforma desconhecida é descartada, não derruba a presença:
    # o painel só usa o rótulo para exibição.
    if value is None:
        return None
    normalized = _norm_key(value)
    if normalized in multi.PLATFORMS:
        return normalized
    return _PLATFORM_ALIASES.get(normalized)


def _app_version(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    try:
        return multi.version(value)
    except ValueError:
        return None


def _surface(body, content):
    raw = _first(body, 'surface', 'playback_surface', 'view', 'mode')
    surface = _SURFACE_ALIASES.get(_norm_key(raw)) if raw is not None else None
    if surface is None:
        if body.get('preview') is True:
            surface = 'preview'
        elif body.get('fullscreen') is True or body.get('full_screen') is True:
            surface = 'fullscreen'
    return surface


def _default_surface(content):
    if not content:
        return None
    return 'fullscreen' if content.get('kind') == 'live' else 'vod'


# Título/categoria nunca podem carregar URL nem credencial do provedor.
_UNSAFE_TEXT = re.compile(
    r'://|\bwww\.|\b(?:password|passwd|username|api[_-]?key|token|bearer)\s*[:=]',
    re.I)

_clock = time.time


class Problem(Exception):
    def __init__(self, status, message, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


def _reject(message='Dados de presença inválidos'):
    raise Problem(400, message)


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def migrate(db):
    # Keep the full upgrade, including the cross-table trigger, atomic
    # even if the caller has not started a SQLite transaction yet.
    db.execute('SAVEPOINT wv_player_presence_migration')
    try:
        _migrate_player_presence(db)
    except Exception:
        db.execute('ROLLBACK TO wv_player_presence_migration')
        db.execute('RELEASE wv_player_presence_migration')
        raise
    else:
        db.execute('RELEASE wv_player_presence_migration')


def _migrate_player_presence(db):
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
    if 'surface' not in columns:
        db.execute('ALTER TABLE player_presence ADD COLUMN surface TEXT')
        columns.add('surface')
    if 'sub_id' not in columns:
        # Principal e cada sub-dispositivo têm presença própria:
        # reconstrói com PK (device, sub_id), sub_id='' é o principal.
        # The original legacy table remains canonical. Rebuild any
        # orphan staging table from the intact original after a failed upgrade.
        db.execute('DROP TABLE IF EXISTS player_presence_new')
        db.execute('''CREATE TABLE player_presence_new(
            device TEXT NOT NULL, sub_id TEXT NOT NULL DEFAULT '',
            binding TEXT NOT NULL, session_hash TEXT NOT NULL,
            state TEXT NOT NULL, profile TEXT, platform TEXT,
            app_version TEXT, surface TEXT, kind TEXT, title TEXT,
            series_title TEXT, season INTEGER, episode INTEGER,
            category TEXT, restricted INTEGER NOT NULL DEFAULT 0,
            position_seconds REAL, duration_seconds REAL,
            started_at INTEGER NOT NULL,
            watching_seconds INTEGER NOT NULL DEFAULT 0,
            last_heartbeat_at INTEGER NOT NULL,
            PRIMARY KEY(device, sub_id))''')
        db.execute('''INSERT INTO player_presence_new(device,sub_id,binding,
                session_hash,state,profile,platform,app_version,surface,
                kind,title,series_title,season,episode,category,restricted,
                position_seconds,duration_seconds,started_at,watching_seconds,
                last_heartbeat_at)
            SELECT device,'',binding,session_hash,state,profile,platform,
                app_version,surface,kind,title,series_title,season,episode,
                category,restricted,position_seconds,duration_seconds,
                started_at,watching_seconds,last_heartbeat_at
            FROM player_presence''')
        # The trigger belongs to devices, not player_presence. SQLite
        # validates it during ALTER TABLE RENAME and rejects a dangling
        # reference unless the trigger is removed before the table swap.
        db.execute('DROP TRIGGER IF EXISTS wv_player_presence_device_removed')
        db.execute('DROP TABLE player_presence')
        db.execute('ALTER TABLE player_presence_new RENAME TO player_presence')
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


def _opt_text(value, limit=180):
    """Texto opcional tolerante: inválido vira None, não derruba o beat."""
    if value is None:
        return None
    try:
        return _text(value, limit)
    except Problem:
        return None


def _seconds(value, *, allow_zero):
    if isinstance(value, str):
        try:
            value = float(value.strip().replace(',', '.'))
        except ValueError:
            return None
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    if value < 0 or value > 432_000 or (value == 0 and not allow_zero):
        return None
    return round(float(value), 3)


def _position(body, seconds_keys, ms_keys, *, allow_zero):
    value = _first(body, *seconds_keys)
    if value is not None:
        return _seconds(value, allow_zero=allow_zero)
    value = _first(body, *ms_keys)
    if value is not None:
        seconds = _seconds(value, allow_zero=True)
        if seconds is None:
            return None
        return _seconds(seconds / 1000, allow_zero=allow_zero)
    return None


def _int_field(value):
    if type(value) is int:
        number = value
    elif isinstance(value, str):
        match = re.fullmatch(r'[TtEe]?(\d{1,4})', value.strip())
        if not match:
            return None
        number = int(match[1])
    else:
        return None
    return number if 0 <= number <= 9999 else None


_EPISODE_LABEL = re.compile(r'T(\d{1,4}) E(\d{1,4})(?: · (.+))?$')


def _content(body):
    """Conteúdo aninhado canônico ou campos planos de clientes nativos."""
    nested = body.get('content') if isinstance(body, dict) else None
    if isinstance(nested, str):
        nested = {'title': nested}
    source = nested if isinstance(nested, dict) else {}
    merged = dict(source)
    for key in ('kind', 'type', 'content_kind', 'title', 'name', 'channel',
                'program', 'series_title', 'series', 'series_name',
                'season', 'season_number', 'episode', 'episode_number',
                'episode_num', 'episode_title', 'category', 'group',
                'category_name'):
        if merged.get(key) is None and body.get(key) is not None:
            merged[key] = body[key]
    if not merged:
        return None
    kind = _KIND_ALIASES.get(_norm_key(
        _first(merged, 'kind', 'type', 'content_kind')))
    title = _opt_text(_first(merged, 'title', 'name', 'channel', 'program'),
                      180)
    category = _opt_text(
        _first(merged, 'category', 'group', 'category_name'), 180)
    series_title = _opt_text(
        _first(merged, 'series_title', 'series', 'series_name'), 180)
    season = _int_field(_first(merged, 'season', 'season_number'))
    episode_raw = _first(merged, 'episode', 'episode_number', 'episode_num')
    episode = _int_field(episode_raw)
    episode_title = _opt_text(merged.get('episode_title'), 160)
    if isinstance(episode_raw, str) and episode is None:
        label = episode_raw.strip()
        match = _EPISODE_LABEL.fullmatch(label)
        if match:
            season = season if season is not None else int(match[1])
            episode = int(match[2])
            if match[3] and not episode_title:
                episode_title = _opt_text(match[3], 160)
        elif label and kind in (None, 'episode'):
            episode_title = episode_title or _opt_text(label, 160)
    if kind is None and (season is not None or episode is not None
                         or episode_title):
        kind = 'episode'
    if kind in ('series', 'episode'):
        if series_title is None and title is not None and episode_title:
            series_title = title
        if episode_title and kind == 'episode':
            title = episode_title
        if series_title is None and kind == 'series':
            series_title = title
    if kind in ('live', 'movie'):
        season = episode = None
        series_title = None
    if kind is None and title is None and series_title is None:
        return None
    if adult_category(category):
        # Categoria adulta explícita da lista: o painel vê que está assistindo
        # algo restrito, sem título/categoria do conteúdo.
        return {'kind': kind, 'title': None, 'series_title': None,
                'season': season, 'episode': episode, 'category': None,
                'restricted': True}
    return {'kind': kind, 'title': title, 'series_title': series_title,
            'season': season, 'episode': episode, 'category': category,
            'restricted': False}


def _profile(value):
    if isinstance(value, dict):
        value = _first(value, 'id', 'profile', 'name')
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    value = value.strip()
    if (not value or len(value) > 60
            or any(not c.isprintable() for c in value)
            or _UNSAFE_TEXT.search(value)):
        return None
    return value


def _started_hint(body):
    value = _first(body, 'started_at', 'startedAt', 'start_at', 'started')
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if type(value) not in (int, float) or isinstance(value, bool):
        return None
    hint = int(value // 1000) if value > 10_000_000_000 else int(value)
    now = int(_clock())
    return hint if now - 43200 <= hint <= now + 60 else None


def _payload(body, *, watching_alias=False):
    if not isinstance(body, dict):
        _reject()
    _check_credentials(body)
    action = _ACTION_ALIASES.get(_norm_key(body.get('action')))
    watching = body.get('watching')
    if watching is False or action == 'stop':
        action = 'stop'
    elif action is None:
        action = 'heartbeat'
    content = _content(body)
    state = _STATE_ALIASES.get(_norm_key(
        _first(body, 'state', 'playback_state', 'status')))
    if action == 'stop':
        state = 'idle'
        content = None
    elif state is None:
        state = 'playing' if content is not None or watching is True else 'idle'
    if state == 'idle':
        content = None
    elif content is None:
        # Tocando sem identificar o conteúdo: conta online, sem inventar
        # título. O painel mostra "Conteúdo não informado".
        content = {'kind': None, 'title': None, 'series_title': None,
                   'season': None, 'episode': None, 'category': None,
                   'restricted': False}
    session = _first(body, 'session', 'session_id', 'presence_id',
                     'player_session', 'device_session')
    if session is not None and not isinstance(session, str):
        session = str(session)
    if session is not None:
        session = session.strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{4,128}', session):
            session = None
    if session is None:
        seed = '|'.join(str(part or '') for part in (
            content['kind'] if content else None,
            content['title'] if content else None,
            content['series_title'] if content else None,
            content['season'] if content else None,
            content['episode'] if content else None,
            _norm_key(body.get('platform'))))
        session = 'derived-' + _hash(seed)[:24]
    mac = _first(body, 'mac', 'device_mac', 'mac_address')
    if mac is not None:
        mac = normalize_mac(mac) or None
        # MAC ilegível é ignorado (só conferência); MAC válido de outro
        # aparelho continua recusado em _execute.
    position = _position(body, ('position_seconds', 'position',
                                'current_position', 'elapsed_seconds'),
                         ('position_ms', 'current_position_ms'),
                         allow_zero=True)
    duration = _position(body, ('duration_seconds', 'duration',
                                'total_seconds'),
                         ('duration_ms', 'total_ms'), allow_zero=False)
    if position is not None and duration is not None and position > duration:
        position = duration
    return {'session': session, 'action': action, 'state': state, 'mac': mac,
            'profile': _profile(_first(body, 'profile', 'profile_id')),
            'platform': _platform(_first(body, 'platform', 'device_platform',
                                         'client_platform')),
            'app_version': _app_version(_first(
                body, 'app_version', 'appVersion', 'version',
                'version_name')),
            'surface': _surface(body, content) if content else None,
            'content': content,
            'position_seconds': position, 'duration_seconds': duration,
            'started_at_hint': _started_hint(body) if content else None}


def execute_presence(connect, token, rate, body):
    """Registra heartbeat do player; só o Bearer do aparelho autoriza."""
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise Problem(401, 'Dispositivo não autenticado')
    return _execute(connect, token, rate, _payload(body))


def execute_watching(connect, token, rate, body):
    """Alias simples do bundle do player; mesma tolerância do nativo."""
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise Problem(401, 'Dispositivo não autenticado')
    if not isinstance(body, dict):
        _reject()
    if body.get('watching') is False and 'action' not in body \
            and 'state' not in body:
        _check_credentials(body)
        return _execute(connect, token, rate, {
            'session': 'watching-stop', 'action': 'stop', 'state': 'idle',
            'mac': None, 'profile': None, 'platform': None,
            'app_version': None, 'surface': None, 'content': None,
            'position_seconds': None, 'duration_seconds': None,
            'started_at_hint': None})
    return _execute(connect, token, rate, _payload(body, watching_alias=True))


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
            WHERE """ + sub_devices.TOKEN_MATCH_D, (hashed, hashed)).fetchone()
        if not row:
            raise Problem(401, 'Dispositivo não autenticado')
        code = row['code']
        sub = sub_devices.by_tokenhash(db, hashed)
        sub_id = sub['id'] if sub and sub['parent_code'] == code else ''
        if data['mac'] and data['mac'] not in (
                device_mac(code), row['native_mac'],
                sub['mac'] if sub_id else None):
            raise Problem(401, 'Dispositivo não autenticado')
        if (row['blocked'] or row['archived'] or not row['expires']
                or row['expires'] <= now
                or credits.device_financial_blocked(db, code, now)):
            # Licença caiu no meio da sessão: some do monitoramento na hora.
            db.execute('DELETE FROM player_presence WHERE device=? AND sub_id=? AND binding=?',
                       (code, sub_id, binding))
            db.commit()  # connect() desfaz a transação ao propagar o erro
            raise Problem(403, 'Dispositivo sem licença ativa')
        previous = db.execute(
            'SELECT * FROM player_presence WHERE device=? AND sub_id=?',
            (code, sub_id)).fetchone()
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
                        platform=data['platform'] or previous['platform'],
                        surface=data.get('surface') or (
                            previous['surface']
                            if 'surface' in previous.keys() else None))
            if previous['kind'] or previous['title']:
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
                    'last_heartbeat_at': now, 'surface': None}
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
        if state in ('playing', 'buffering') and content is not None:
            screens_row = db.execute(
                'SELECT screens FROM provider_account_devices WHERE device=?',
                (code,)).fetchone()
            screens = screens_row[0] if screens_row and \
                type(screens_row[0]) is int and screens_row[0] >= 1 else 1
            others = db.execute(
                '''SELECT COUNT(*) FROM player_presence
                   WHERE device=? AND sub_id<>? AND state IN ('playing','buffering')
                     AND last_heartbeat_at>=?''',
                (code, sub_id, now - ONLINE_WINDOW_SECONDS)).fetchone()[0]
            already = bool(previous and previous['binding'] == binding
                           and previous['state'] in ('playing', 'buffering')
                           and now - previous['last_heartbeat_at'] <= ONLINE_WINDOW_SECONDS)
            if not already and others >= screens:
                raise Problem(
                    403,
                    f'Limite de telas simultâneas atingido: sua lista '
                    f'permite {screens} {"tela" if screens == 1 else "telas"} '
                    'ao mesmo tempo. Pare a reprodução em outro aparelho.',
                    'screen_limit')
        # Surface explícita manda; omitida preserva a do mesmo conteúdo
        # (prévia segue prévia) e, em conteúdo novo, deriva do tipo.
        # Trocar prévia->tela cheia do mesmo canal só muda o rótulo:
        # identity/started_at acima não incluem surface.
        surface = data.get('surface')
        if surface is None and same and previous is not None:
            surface = (previous['surface']
                       if 'surface' in previous.keys() else None)
        if surface is None:
            surface = _default_surface(content)
        db.execute("""INSERT INTO player_presence(device,sub_id,binding,session_hash,state,
                profile,platform,app_version,surface,kind,title,series_title,season,episode,category,
                restricted,position_seconds,duration_seconds,started_at,
                watching_seconds,last_heartbeat_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(device,sub_id) DO UPDATE SET binding=excluded.binding,
                session_hash=excluded.session_hash,state=excluded.state,
                profile=excluded.profile,platform=excluded.platform,
                app_version=excluded.app_version,surface=excluded.surface,
                kind=excluded.kind,title=excluded.title,
                series_title=excluded.series_title,season=excluded.season,
                episode=excluded.episode,category=excluded.category,
                restricted=excluded.restricted,
                position_seconds=excluded.position_seconds,
                duration_seconds=excluded.duration_seconds,
                started_at=excluded.started_at,
                watching_seconds=excluded.watching_seconds,
                last_heartbeat_at=excluded.last_heartbeat_at""",
            (code, sub_id, binding, session_hash, state, data['profile'],
             data['platform'], data['app_version'], surface,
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
        if sub_id:
            sub_devices.touch(db, sub_id, now,
                              platform=data['platform']
                              if data['platform'] in multi.PLATFORMS else None,
                              app_version=data['app_version'])
            if data['profile']:
                # Perfil informado pode ser nome ("Principal") ou id;
                # normaliza para id válido sem derrubar o heartbeat.
                pid = re.sub(r'[^a-z0-9_-]', '-', data['profile'].lower())[:60].strip('-')
                if pid:
                    sub_devices.set_profile(db, sub_id, pid,
                                            data['profile'])
        else:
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
            'last_heartbeat_at': now, 'surface': surface,
            'sub_device_id': sub_id or None}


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
                g.name AS reseller_name,a.native_mac,
                s.name AS sub_name,s.mac AS sub_mac,s.tokenhash AS sub_tokenhash,
                s.blocked AS sub_blocked,s.revoked_at AS sub_revoked_at,
                s.profile_name AS sub_profile_name,
                s.profile_avatar AS sub_profile_avatar
            FROM player_presence p JOIN devices d ON d.code=p.device
            LEFT JOIN sub_devices s ON s.id=p.sub_id AND s.parent_code=p.device
            LEFT JOIN client_meta m ON m.code=d.code
            LEFT JOIN client_groups g ON g.id=m.group_id
            LEFT JOIN android_device_cloud a ON a.device=d.code
            WHERE COALESCE(m.archived,0)=0 AND COALESCE(m.category,'')<>'free_trial' AND (? IS NULL OR m.group_id=?)
            ORDER BY p.last_heartbeat_at DESC""", (group, group)).fetchall()
        financial = {}
        items = []
        for row in rows:
            # Token rotacionado/revogado (ex.: force logout) mata a presença
            # antiga mesmo dentro da janela online.
            expected = row['sub_tokenhash'] if row['sub_id'] else row['tokenhash']
            if not expected or row['binding'] != _hash('player-presence:' + expected):
                continue
            if row['sub_id'] and (row['sub_blocked'] or row['sub_revoked_at']):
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
            if row['kind'] or row['title']:
                content = {'kind': row['kind'], 'title': row['title'],
                           'series_title': row['series_title'],
                           'season': row['season'], 'episode': row['episode'],
                           'category': row['category'],
                           'restricted': bool(row['restricted'])}
            items.append({
                'device_code': row['device'],
                'sub_device': ({'id': row['sub_id'], 'name': row['sub_name'],
                                'mac': row['sub_mac']}
                               if row['sub_id'] else None),
                'mac': row['sub_mac'] or row['native_mac'] or device_mac(row['device']),
                'name': row['name'], 'group_id': bucket,
                'reseller_name': row['reseller_name'],
                'platform': row['platform'] or row['device_platform'],
                'app_version': row['app_version'] or row['device_app_version'],
                'profile': row['sub_profile_name'] or row['profile'],
                'profile_id': row['profile'], 'online': online,
                'state': row['state'],
                'surface': (row['surface']
                            if 'surface' in row.keys() else None),
                'content': content,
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
    surface_summary = {
        surface: sum(item['online'] and item['content'] is not None
                     and item['state'] in ('playing', 'buffering')
                     and item['surface'] == surface for item in items)
        for surface in SURFACES}
    if status != 'all':
        items = [item for item in items if item['online'] == (status == 'online')]
    return {'server_time': now,
            'online_window_seconds': ONLINE_WINDOW_SECONDS,
            'heartbeat_interval_seconds': HEARTBEAT_INTERVAL_SECONDS,
            'retention_seconds': RETENTION_SECONDS,
            'summary': summary, 'surface_summary': surface_summary,
            'items': items[:limit]}

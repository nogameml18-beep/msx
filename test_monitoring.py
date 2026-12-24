"""Contratos HTTP reais do Monitoramento: presença do player e painel."""
import http.client
import json
import time
import unittest
from unittest.mock import patch

import monitoring
import server
import test_catalog_api as fixture

SESSION = '0123456789abcdef0123456789abcdef'


class MonitoringTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def setUp(self):
        fixture.ApiTests.setUp(self)
        self.clock = 1_800_000_000.0
        mock = patch.object(monitoring, '_clock', lambda: self.clock)
        mock.start()
        self.addCleanup(mock.stop)

    def request(self, method, path, body=None, cookie=None, token=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
        all_headers = dict(headers or {})
        if body is not None:
            all_headers['Content-Type'] = 'application/json'
        if cookie:
            all_headers['Cookie'] = cookie
        if token is not None:
            all_headers['Authorization'] = 'Bearer ' + token
        try:
            conn.request(method, path,
                         body=None if body is None else json.dumps(body),
                         headers=all_headers)
            response = conn.getresponse()
            return (response.status, json.loads(response.read()),
                    dict(response.getheaders()))
        finally:
            conn.close()

    def admin(self):
        status, body, cookie = self.post(
            '/api/admin/login',
            {'email': 'admin@example.invalid', 'password': server.PASSWORD})
        self.assertEqual(status, 200, body)
        return cookie.split(';')[0]

    def device(self, name='Cliente', group=None, expires=None):
        status, device, _ = self.post('/api/device/register', {})
        self.assertEqual(status, 200, device)
        with server.connect() as db:
            db.execute('UPDATE devices SET name=?,expires=? WHERE code=?',
                       (name, int(self.clock) + 86400 if expires is None else expires,
                        device['code']))
            if group is not None:
                db.execute(
                    "INSERT INTO client_meta(code,group_id,category) VALUES (?,?,'monthly')",
                    (device['code'], group))
        return device

    def heartbeat(self, device, content=None, state='playing', **extra):
        if content is None and state != 'idle':
            content = {'kind': 'live', 'title': 'Canal Exemplo',
                       'category': 'Abertos'}
        body = {'session': SESSION, 'state': state, 'content': content, **extra}
        return self.request('POST', monitoring.PRESENCE_PATH, body,
                            token=device.get('token', ''))

    def panel(self, cookie, query=''):
        return self.request('GET', monitoring.PANEL_PATH + query, cookie=cookie)

    def test_heartbeat_online_watching_pause_gap_stop_and_expiry(self):
        admin = self.admin()
        device = self.device('Maria')
        status, body, headers = self.heartbeat(
            device, mac=device['mac'], profile='principal',
            platform='android_tv')
        self.assertEqual(status, 200, body)
        self.assertEqual(set(body), {'ok', 'online', 'server_time',
                                     'heartbeat_interval_seconds',
                                     'online_window_seconds', 'started_at',
                                     'watching_seconds', 'last_heartbeat_at',
                                     'surface', 'sub_device_id'})
        self.assertEqual(body['surface'], 'fullscreen')
        self.assertEqual((body['online'], body['online_window_seconds'],
                          body['watching_seconds']), (True, 45, 0))
        self.assertIn('private', headers['Cache-Control'])
        self.assertIn('no-store', headers['Cache-Control'])
        self.assertIn('authorization', headers['Vary'].lower())

        self.clock += 15
        self.assertEqual(self.heartbeat(device)[1]['watching_seconds'], 15)
        self.clock += 15
        paused = self.heartbeat(device, state='paused')[1]
        self.assertEqual(paused['watching_seconds'], 30)
        self.clock += 15  # pausa não soma tempo assistido
        episode = {'kind': 'episode', 'title': 'O Começo',
                   'series_title': 'Série Exemplo', 'season': 1, 'episode': 2,
                   'category': 'Séries'}
        changed = self.heartbeat(device, episode, position_seconds=60,
                                 duration_seconds=1800)[1]
        self.assertEqual((changed['started_at'], changed['watching_seconds']),
                         (int(self.clock), 0))  # troca de conteúdo reinicia

        status, panel, headers = self.panel(admin)
        self.assertEqual(status, 200, panel)
        self.assertIn('no-store', headers['Cache-Control'])
        self.assertEqual(panel['summary'],
                         {'total': 1, 'online': 1, 'offline': 0, 'watching': 1})
        item = panel['items'][0]
        self.assertEqual(item['mac'], device['mac'])
        self.assertEqual(item['name'], 'Maria')
        self.assertEqual(item['content'],
                         {'kind': 'episode', 'title': 'O Começo',
                          'series_title': 'Série Exemplo', 'season': 1,
                          'episode': 2, 'category': 'Séries',
                          'restricted': False})
        self.assertEqual((item['online'], item['state'],
                          item['position_seconds'], item['duration_seconds']),
                         (True, 'playing', 60, 1800))
        self.assertEqual(item['last_activity_at'], int(self.clock))

        self.clock += 46  # passou da janela de 45s: offline, última atividade fica
        panel = self.panel(admin)[1]
        self.assertEqual(panel['summary'],
                         {'total': 1, 'online': 0, 'offline': 1, 'watching': 0})
        self.assertEqual(panel['items'][0]['watching_seconds'], 0)
        self.assertEqual(self.panel(admin, '?status=online')[1]['items'], [])
        self.assertEqual(len(self.panel(admin, '?status=offline')[1]['items']), 1)

        # Lacuna offline não vira tempo assistido ao voltar.
        self.assertEqual(self.heartbeat(device, episode)[1]['watching_seconds'], 0)
        self.clock += 10
        stopped = self.heartbeat(device, episode, action='stop')[1]
        self.assertEqual((stopped['online'], stopped['watching_seconds']),
                         (False, 10))
        item = self.panel(admin)[1]['items'][0]
        self.assertEqual((item['online'], item['state']), (False, 'stopped'))

        self.clock += monitoring.RETENTION_SECONDS + 1
        self.assertEqual(self.panel(admin)[1]['summary']['total'], 0)

    def test_admin_sees_all_reseller_only_own_clients(self):
        admin = self.admin()
        with server.connect() as db:
            db.execute("INSERT INTO client_groups(id,name) VALUES (1,'Revenda A'),(2,'Revenda B')")
            salt = 'a' * 32
            db.execute(
                'INSERT INTO reseller_accounts(group_id,email,salt,password_hash) '
                'VALUES (1,?,?,?)',
                ('seller@example.invalid', salt,
                 server.reseller_hash('senha-de-teste', salt)))
        own = self.device('Da A', group=1)
        other = self.device('Da B', group=2)
        root = self.device('Direto')
        for device in (own, other, root):
            self.assertEqual(self.heartbeat(device)[0], 200)

        status, body, cookie = self.post(
            '/api/admin/login',
            {'email': 'seller@example.invalid', 'password': 'senha-de-teste'})
        self.assertEqual(status, 200, body)
        seller = cookie.split(';')[0]
        panel = self.panel(seller)[1]
        self.assertEqual([item['device_code'] for item in panel['items']],
                         [own['code']])
        self.assertEqual(panel['items'][0]['reseller_name'], 'Revenda A')
        # Mesmo padrão de /api/admin/devices: revenda vê o MAC dos próprios clientes.
        self.assertEqual(panel['items'][0]['mac'], own['mac'])
        self.assertEqual(self.panel(admin)[1]['summary']['total'], 3)

        self.assertEqual(self.panel(None)[0], 401)
        self.assertEqual(self.panel(admin, '?status=talvez')[0], 400)
        self.assertEqual(self.panel(admin, '?limit=0')[0], 400)
        self.assertEqual(self.panel(admin, '?limit=501')[0], 400)
        self.assertEqual(self.request('POST', monitoring.PANEL_PATH, {},
                                      cookie=admin)[0], 405)
        self.assertEqual(self.request('GET', monitoring.PRESENCE_PATH)[0], 405)

    def test_presence_requires_bearer_and_active_license(self):
        admin = self.admin()
        device = self.device()
        body = {'session': SESSION, 'state': 'playing', 'mac': device['mac'],
                'content': {'kind': 'movie', 'title': 'Filme Exemplo'}}
        # MAC sozinho nunca autoriza.
        self.assertEqual(self.request('POST', monitoring.PRESENCE_PATH, body)[0], 401)
        self.assertEqual(self.request('POST', monitoring.PRESENCE_PATH, body,
                                      token='x' * 43)[0], 401)
        wrong_mac = dict(body, mac='02:00:00:00:00:01')
        self.assertEqual(self.request('POST', monitoring.PRESENCE_PATH, wrong_mac,
                                      token=device['token'])[0], 401)
        self.assertEqual(self.request(
            'POST', monitoring.PRESENCE_PATH, body, token=device['token'],
            headers={'Origin': 'https://evil.example'})[0], 403)
        for invalid in (dict(body, password='segredo'),
                        dict(body, content={'kind': 'movie', 'title': 'Filme',
                                            'token': 'segredo'})):
            self.assertEqual(self.request('POST', monitoring.PRESENCE_PATH, invalid,
                                          token=device['token'])[0], 400, invalid)
        # Formatos divergentes de cliente nativo não zeram o monitoramento:
        # URL nunca vira título, season de filme é descartado, posição é
        # limitada à duração e idle com conteúdo conta como online parado.
        status, tolerant, _ = self.request(
            'POST', monitoring.PRESENCE_PATH,
            dict(body, content={'kind': 'movie',
                                'title': 'https://example.invalid/filme',
                                'season': 1},
                 position_seconds=10, duration_seconds=5),
            token=device['token'])
        self.assertEqual(status, 200, tolerant)
        item = self.panel(admin)[1]['items'][0]
        self.assertIsNone(item['content']['title'])
        self.assertIsNone(item['content']['season'])
        self.assertEqual(item['position_seconds'], 5)
        status, idle, _ = self.request(
            'POST', monitoring.PRESENCE_PATH, dict(body, state='idle'),
            token=device['token'])
        self.assertEqual((status, idle['online']), (200, True))
        self.assertEqual(self.heartbeat(
            device, {'kind': 'movie', 'title': 'Filme Exemplo'})[0], 200)

        # Bloqueio no painel derruba a presença imediatamente.
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?', (device['code'],))
        self.assertEqual(self.heartbeat(device)[0], 403)
        self.assertEqual(self.panel(admin)[1]['summary']['total'], 0)

        # Token rotacionado (force logout) invalida a presença antiga no painel.
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=0 WHERE code=?', (device['code'],))
        self.assertEqual(self.heartbeat(device)[0], 200)
        with server.connect() as db:
            db.execute('UPDATE devices SET tokenhash=? WHERE code=?',
                       (server.digest('novo-token-' + 'y' * 32), device['code']))
        self.assertEqual(self.panel(admin)[1]['summary']['total'], 0)
        self.assertEqual(self.heartbeat(device)[0], 401)

        expired = self.device('Vencido', expires=int(self.clock) - 1)
        self.assertEqual(self.heartbeat(expired)[0], 403)

    def test_adult_category_is_redacted_and_rate_limit(self):
        admin = self.admin()
        device = self.device()
        status, _, _ = self.heartbeat(
            device, {'kind': 'live', 'title': 'Canal Reservado',
                     'category': 'Adultos +18'})
        self.assertEqual(status, 200)
        content = self.panel(admin)[1]['items'][0]['content']
        self.assertEqual(content, {'kind': 'live', 'title': None,
                                   'series_title': None, 'season': None,
                                   'episode': None, 'category': None,
                                   'restricted': True})
        self.assertNotIn('Reservado', json.dumps(content))

        limited = self.device('Limite')
        statuses = [self.heartbeat(limited, state='idle', content=None)[0]
                    for _ in range(61)]
        self.assertEqual(statuses[:60], [200] * 60)
        self.assertEqual(statuses[60], 429)


    def test_native_platform_and_app_version_are_additive(self):
        admin = self.admin()
        device = self.device('Nativo')
        # Heartbeat sem platform/app_version continua aceito.
        self.assertEqual(self.heartbeat(device)[0], 200)
        item = self.panel(admin)[1]['items'][0]
        self.assertIsNone(item['app_version'])
        # App nativo informa plataforma/versão; painel expõe os dois.
        status, body, _ = self.heartbeat(
            device, platform='android_tv', app_version='2.0.6')
        self.assertEqual(status, 200, body)
        item = self.panel(admin)[1]['items'][0]
        self.assertEqual((item['platform'], item['app_version']),
                         ('android_tv', '2.0.6'))
        # Omitir nos próximos heartbeats não apaga o que foi informado.
        self.clock += 15
        self.assertEqual(self.heartbeat(device)[0], 200)
        item = self.panel(admin)[1]['items'][0]
        self.assertEqual((item['platform'], item['app_version']),
                         ('android_tv', '2.0.6'))
        # Ficha do aparelho acompanha a plataforma/versão canônicas.
        with server.connect() as db:
            row = db.execute(
                'SELECT platform,app_version,platform_observed_at '
                'FROM devices WHERE code=?', (device['code'],)).fetchone()
        self.assertEqual((row['platform'], row['app_version']),
                         ('android_tv', '2.0.6'))
        self.assertIsInstance(row['platform_observed_at'], int)
        # Apelido nativo genérico é aceito sem sobrescrever a plataforma.
        self.assertEqual(self.heartbeat(
            device, platform='android', app_version='2.0.7')[0], 200)
        item = self.panel(admin)[1]['items'][0]
        self.assertEqual((item['platform'], item['app_version']),
                         ('android', '2.0.7'))
        with server.connect() as db:
            self.assertEqual(db.execute(
                'SELECT platform FROM devices WHERE code=?',
                (device['code'],)).fetchone()[0], 'android_tv')
        # Versão/plataforma desconhecidas são descartadas (null/preserva a
        # anterior), nunca derrubam a presença do player.
        self.assertEqual(self.heartbeat(
            device, app_version='versão com espaço')[0], 200)
        self.assertEqual(self.heartbeat(
            device, platform='desconhecida')[0], 200)
        item = self.panel(admin)[1]['items'][0]
        self.assertEqual((item['platform'], item['app_version']),
                         ('android', '2.0.7'))
        # Alias watching também aceita app_version aditivo.
        other = self.device('Watching')
        status, body, _ = self.request(
            'POST', monitoring.WATCHING_PATH,
            {'watching': True, 'title': 'Canal', 'kind': 'live',
             'platform': 'fire_tv', 'app_version': '2.0.6',
             'started_at': int(self.clock)}, token=other['token'])
        self.assertEqual(status, 200, body)
        item = next(i for i in self.panel(admin)[1]['items']
                    if i['device_code'] == other['code'])
        self.assertEqual((item['platform'], item['app_version']),
                         ('fire_tv', '2.0.6'))

    def test_player_watching_alias_contract(self):
        # Payload exato de cinema_watching_presence.py (frente player).
        admin = self.admin()
        device = self.device('Player')
        started = int(self.clock) - 120
        status, body, _ = self.request(
            'POST', monitoring.WATCHING_PATH,
            {'watching': True, 'title': 'Série Exemplo', 'kind': 'episode',
             'episode': 'T2 E3 · O Retorno', 'platform': 'android',
             'started_at': started}, token=device['token'])
        self.assertEqual(status, 200, body)
        self.assertEqual((body['started_at'], body['watching_seconds']),
                         (started, 120))
        item = self.panel(admin)[1]['items'][0]
        self.assertEqual(item['content'],
                         {'kind': 'episode', 'title': 'O Retorno',
                          'series_title': 'Série Exemplo', 'season': 2,
                          'episode': 3, 'category': None, 'restricted': False})
        self.assertEqual((item['online'], item['platform']), (True, 'android'))
        self.clock += 15
        self.request('POST', monitoring.WATCHING_PATH,
                     {'watching': True, 'title': 'Série Exemplo',
                      'kind': 'episode', 'episode': 'T2 E3 · O Retorno',
                      'platform': 'android', 'started_at': started},
                     token=device['token'])
        self.assertEqual(self.panel(admin)[1]['items'][0]['watching_seconds'], 135)
        # Parada repetida (retry do cliente) não apaga tempo/conteúdo.
        for _ in range(2):
            status, body, _ = self.request(
                'POST', monitoring.WATCHING_PATH, {'watching': False},
                token=device['token'])
            self.assertEqual((status, body['online']), (200, False))
        item = self.panel(admin)[1]['items'][0]
        self.assertEqual((item['online'], item['state'],
                          item['watching_seconds'], item['content']['title']),
                         (False, 'stopped', 135, 'O Retorno'))
        # started_at absurdo do cliente é ignorado, não vira tempo inventado.
        other = self.device('Relógio')
        status, body, _ = self.request(
            'POST', monitoring.WATCHING_PATH,
            {'watching': True, 'title': 'Canal', 'kind': 'live',
             'episode': '', 'platform': 'web', 'started_at': 1},
            token=other['token'])
        self.assertEqual((status, body['watching_seconds']), (200, 0))
        self.assertEqual(self.request(
            'POST', monitoring.WATCHING_PATH,
            {'watching': False, 'device_model': 'TV Exemplo'},
            token=other['token'])[0], 200)


    def test_surface_preview_fullscreen_vod_and_native_formats(self):
        admin = self.admin()
        device = self.device('Prévia')
        # Prévia ao vivo conta como assistindo, com surface=preview.
        status, body, _ = self.request(
            'POST', monitoring.WATCHING_PATH,
            {'watching': True, 'title': 'Canal Um', 'kind': 'live',
             'episode': '', 'platform': 'web', 'surface': 'preview',
             'started_at': int(self.clock)}, token=device['token'])
        self.assertEqual((status, body['surface']), (200, 'preview'))
        panel = self.panel(admin)[1]
        self.assertEqual(panel['summary']['watching'], 1)
        self.assertEqual(panel['surface_summary'],
                         {'preview': 1, 'fullscreen': 0, 'vod': 0})
        self.assertEqual(panel['items'][0]['surface'], 'preview')
        # Promover para tela cheia: mesmo canal, tempo não reinicia.
        self.clock += 20
        status, body, _ = self.request(
            'POST', monitoring.WATCHING_PATH,
            {'watching': True, 'title': 'Canal Um', 'kind': 'live',
             'episode': '', 'platform': 'web', 'surface': 'fullscreen',
             'started_at': int(self.clock)}, token=device['token'])
        self.assertEqual((status, body['surface'], body['watching_seconds']),
                         (200, 'fullscreen', 20))
        panel = self.panel(admin)[1]
        self.assertEqual(panel['surface_summary'],
                         {'preview': 0, 'fullscreen': 1, 'vod': 0})
        # Omitir surface no mesmo conteúdo preserva tela cheia.
        self.clock += 15
        self.request('POST', monitoring.WATCHING_PATH,
                     {'watching': True, 'title': 'Canal Um', 'kind': 'live',
                      'platform': 'web'}, token=device['token'])
        self.assertEqual(self.panel(admin)[1]['items'][0]['surface'],
                         'fullscreen')
        # Formato nativo plano (app ChatGPT/nativo): apelidos, UUID,
        # profile_id, version, position_ms, flags e extras benignos.
        native = self.device('Nativo plano')
        status, body, _ = self.request(
            'POST', monitoring.PRESENCE_PATH,
            {'session_id': '123e4567-e89b-12d3-a456-426614174000',
             'action': 'start', 'state': 'watching', 'type': 'channel',
             'channel': 'Canal Nativo', 'group': 'Abertos',
             'profile_id': 'principal', 'platform': 'android-tv',
             'version': '2.0.8-native-preview', 'fullscreen': True,
             'position_ms': 30000, 'device_model': 'TV Exemplo',
             'stream_url': 'https://example.invalid/nao-gravar'},
            token=native['token'])
        self.assertEqual((status, body['surface']), (200, 'fullscreen'), body)
        item = next(i for i in self.panel(admin)[1]['items']
                    if i['device_code'] == native['code'])
        self.assertEqual((item['platform'], item['app_version'],
                          item['profile'], item['position_seconds']),
                         ('android_tv', '2.0.8-native-preview',
                          'principal', 30))
        self.assertEqual(item['content']['title'], 'Canal Nativo')
        self.assertNotIn('example.invalid', json.dumps(item))
        # VOD nativo sem surface explícita deriva surface=vod.
        vod = self.device('VOD')
        status, body, _ = self.request(
            'POST', monitoring.PRESENCE_PATH,
            {'state': 'play', 'kind': 'filme', 'name': 'Um Filme',
             'platform': 'firetv', 'appVersion': '2.0.8'},
            token=vod['token'])
        self.assertEqual((status, body['surface']), (200, 'vod'), body)
        panel = self.panel(admin)[1]
        self.assertEqual(panel['surface_summary']['vod'], 1)
        # Episódio plano com números como string e rótulo de surface.
        ep = self.device('Episódio')
        status, body, _ = self.request(
            'POST', monitoring.PRESENCE_PATH,
            {'state': 'playing', 'type': 'episodio', 'title': 'O Começo',
             'series': 'Série Exemplo', 'season_number': '1',
             'episode_number': 'E2', 'surface': 'video'},
            token=ep['token'])
        self.assertEqual((status, body['surface']), (200, 'vod'), body)
        item = next(i for i in self.panel(admin)[1]['items']
                    if i['device_code'] == ep['code'])
        self.assertEqual((item['content']['season'],
                          item['content']['episode'],
                          item['content']['series_title']),
                         (1, 2, 'Série Exemplo'))


if __name__ == '__main__':
    unittest.main()

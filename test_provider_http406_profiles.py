"""HTTP 406 do provedor: cascata de perfis legítimos (fixtures sintéticas).

Servidor HTTP local responde 406/403/429 conforme UA/Accept; o cliente
real (open_catalog/login/EPG/capa/relay/download) é exercitado com DNS
mockado para IP público e conexão redirecionada ao fixture — o pin SSRF
continua sendo o código de produção.
"""
import http.client
import json
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import provider_http_profiles as profiles
import catalog_jobs as cj
from provider_registry import resolve_account, ProviderLoginError

PUBLIC = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('198.50.100.7', 80))]
BASE = 'http://provedor.example.invalid'
AUTH = {'username': 'demo+user', 'password': 'demo pass'}


class Fixture:
    """rule(headers, path) -> (status, content_type, body, extra_headers)"""

    def __init__(self, rule):
        self.rule = rule
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append((self.path, dict(self.headers)))
                status, ctype, body, extra = outer.rule(dict(self.headers), self.path)
                self.send_response(status)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                for name, value in (extra or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def conn_class(self):
        port = self.port

        class LocalConn(http.client.HTTPConnection):
            def __init__(self, host, port_=None, timeout=None, **kw):
                super().__init__('127.0.0.1', port, timeout=timeout)

            def connect(self):
                # Ignora o _create_connection pinado (IP público fictício)
                # e disca o fixture local sem passar por getaddrinfo
                # (mockado nos testes de catálogo/login).
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(self.timeout)
                sock.connect(('127.0.0.1', port))
                self.sock = sock

        return LocalConn

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def uas(self):
        return [h.get('User-Agent') for _p, h in self.requests]


def only_okhttp(headers, path):
    if headers.get('User-Agent', '').startswith('okhttp'):
        return 200, 'text/plain', b'#EXTM3U\n', {}
    return 406, 'text/html', b'not acceptable', {}


class ProfileModuleTests(unittest.TestCase):
    def setUp(self):
        profiles.MEMORY.clear()

    def tearDown(self):
        profiles.MEMORY.clear()

    def test_ordem_e_cache_por_origem(self):
        url = BASE + '/get.php?username=x&password=y'
        self.assertEqual(profiles.cascade_order(url),
                         ['atual', 'okhttp-iptv', 'smarters', 'xciptv', 'vlc', 'navegador'])
        profiles.MEMORY.remember(profiles.origin_key(url), 'smarters')
        self.assertEqual(profiles.cascade_order(url)[0], 'smarters')
        # Outra porta/scheme = outra origem, sem herdar perfil.
        self.assertEqual(profiles.cascade_order('http://provedor.example.invalid:8080/get.php')[0], 'atual')
        self.assertEqual(profiles.cascade_order('https://provedor.example.invalid/get.php')[0], 'atual')
        profiles.MEMORY.invalidate(profiles.origin_key(url), 'smarters')
        self.assertEqual(profiles.cascade_order(url)[0], 'atual')

    def test_ttl_expira(self):
        origin = profiles.origin_key(BASE + '/get.php')
        profiles.MEMORY.remember(origin, 'vlc', now=1000.0)
        self.assertEqual(profiles.MEMORY.cached_profile(origin, now=1001.0), 'vlc')
        self.assertIsNone(profiles.MEMORY.cached_profile(origin, now=1000.0 + 90000))

    def test_headers_coerentes_e_encoding_limitado(self):
        h = profiles.headers_for('navegador', current_user_agent='X',
                                 allow_encoding=('gzip', 'deflate'))
        self.assertIn('Mozilla', h['User-Agent'])
        self.assertIn('text/html', h['Accept'])
        self.assertTrue(h['Accept-Language'].startswith('pt-BR'))
        self.assertEqual(h['Accept-Encoding'], 'gzip, deflate')  # br fora: chamador não decodifica
        self.assertEqual(h['Connection'], 'keep-alive')
        img = profiles.headers_for('okhttp-iptv', current_user_agent='X', accept_kind='image')
        self.assertTrue(img['Accept'].startswith('image/*'))
        atual = profiles.headers_for('atual', current_user_agent='VLC/3.0.21 LibVLC/3.0.21',
                                     current_encoding='identity')
        self.assertEqual(atual, {'Accept': '*/*', 'User-Agent': 'VLC/3.0.21 LibVLC/3.0.21',
                                 'Accept-Encoding': 'identity'})

    def test_cookie_so_mesma_origem(self):
        origin = profiles.origin_key(BASE + '/player_api.php')
        profiles.MEMORY.store_cookies(origin, ['PHPSESSID=abc123; Path=/; HttpOnly',
                                               'evil=value; Domain=outro.example'])
        self.assertIn('PHPSESSID=abc123', profiles.MEMORY.cookie_header(origin))
        other = profiles.origin_key('http://outro.example.invalid/player_api.php')
        self.assertIsNone(profiles.MEMORY.cookie_header(other))

    def test_regra_cascata(self):
        self.assertTrue(profiles.should_cascade(406, lambda n: None))
        self.assertFalse(profiles.should_cascade(429, lambda n: 'text/html'))
        self.assertFalse(profiles.should_cascade(401, lambda n: 'text/html'))
        self.assertFalse(profiles.should_cascade(
            403, lambda n: 'application/json' if n == 'Content-Type' else None))
        self.assertTrue(profiles.should_cascade(
            403, lambda n: 'text/html; charset=utf-8' if n == 'Content-Type' else None))
        self.assertTrue(profiles.should_cascade(
            403, lambda n: 'abc123' if n == 'CF-Ray' else 'application/json'))

    def test_query_encoding(self):
        self.assertEqual(profiles.provider_query(AUTH),
                         'username=demo%2Buser&password=demo%20pass')


class OpenCatalogCascadeTests(unittest.TestCase):
    def setUp(self):
        profiles.MEMORY.clear()
        self.fixture = None

    def tearDown(self):
        profiles.MEMORY.clear()
        if self.fixture:
            self.fixture.close()

    def open(self, url, **kwargs):
        with mock.patch('catalog_jobs.socket.getaddrinfo', return_value=PUBLIC), \
                mock.patch('catalog_jobs.http.client.HTTPConnection', self.fixture.conn_class()), \
                mock.patch('catalog_jobs.time.sleep', lambda *_: None):
            with cj.open_catalog(url, timeout=5, seconds=20, **kwargs) as stream:
                return stream.read(65536), stream

    def test_406_atual_depois_okhttp_e_cache(self):
        self.fixture = Fixture(only_okhttp)
        body, stream = self.open(BASE + '/get.php?username=demo&password=demo&type=m3u_plus')
        self.assertEqual(body, b'#EXTM3U\n')
        self.assertEqual(stream.profile, 'okhttp-iptv')
        self.assertEqual(stream.profiles_tried, ['atual', 'okhttp-iptv'])
        self.assertTrue(self.fixture.uas()[0].startswith('VLC'))
        self.assertTrue(self.fixture.uas()[1].startswith('okhttp'))
        # Accept-Language coerente no perfil que funcionou.
        self.assertTrue(self.fixture.requests[1][1].get('Accept-Language', '').startswith('pt-BR'))
        # Segunda chamada (EPG xmltv, mesmo host): começa no cache.
        self.fixture.requests.clear()
        body, stream = self.open(BASE + '/xmltv.php?username=demo&password=demo')
        self.assertEqual(len(self.fixture.requests), 1)
        self.assertTrue(self.fixture.uas()[0].startswith('okhttp'))

    def test_cache_invalida_quando_volta_406(self):
        state = {'ok': 'okhttp'}
        def rule(headers, path):
            ua = headers.get('User-Agent', '')
            if ua.startswith(state['ok']):
                return 200, 'text/plain', b'ok', {}
            return 406, 'text/html', b'no', {}
        self.fixture = Fixture(rule)
        self.open(BASE + '/get.php?username=demo&password=demo')
        state['ok'] = 'IPTVSmartersPlayer'
        self.fixture.requests.clear()
        _body, stream = self.open(BASE + '/get.php?username=demo&password=demo')
        self.assertEqual(stream.profiles_tried, ['okhttp-iptv', 'atual', 'smarters'])
        self.assertEqual(profiles.MEMORY.cached_profile(profiles.origin_key(BASE)), 'smarters')

    def test_429_sem_cascata(self):
        self.fixture = Fixture(lambda h, p: (429, 'text/html', b'slow', {'Retry-After': '30'}))
        with self.assertRaises(Exception) as ctx:
            self.open(BASE + '/get.php?username=demo&password=demo')
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(len(self.fixture.requests), 1)

    def test_403_json_sem_cascata_403_html_com_cascata(self):
        self.fixture = Fixture(lambda h, p: (403, 'application/json', b'{"auth":0}', {}))
        with self.assertRaises(Exception) as ctx:
            self.open(BASE + '/player_api.php?username=demo&password=demo')
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(len(self.fixture.requests), 1)
        self.fixture.close()
        profiles.MEMORY.clear()
        def waf(headers, path):
            if headers.get('User-Agent', '').startswith('okhttp'):
                return 200, 'application/json', b'{"user_info":{"auth":1}}', {}
            return 403, 'text/html', b'blocked', {'Server': 'cloudflare'}
        self.fixture = Fixture(waf)
        body, stream = self.open(BASE + '/player_api.php?username=demo&password=demo')
        self.assertEqual(stream.profile, 'okhttp-iptv')

    def test_todos_406_causa_com_perfis_sem_ua(self):
        self.fixture = Fixture(lambda h, p: (406, 'text/html', b'no', {}))
        with self.assertRaises(Exception) as ctx:
            self.open(BASE + '/get.php?username=demo&password=demo', follow_m3u_redirects=True)
        error = ctx.exception
        self.assertEqual(error.status, 406)
        self.assertEqual(error.profiles_tried, list(profiles.PROFILE_NAMES))
        self.assertEqual(cj.CatalogJobs._import_error_code(error), 'upstream_406')
        reason = cj._failure_reason('upstream_406', 'm3u_download', 406,
                                    profiles_tried=error.profiles_tried)
        self.assertIn('HTTP 406', reason)
        self.assertIn('okhttp-iptv', reason)
        self.assertNotIn('VLC/', reason)
        self.assertNotIn('demo', reason)

    def test_cookie_do_406_reenviado_no_proximo_perfil(self):
        def rule(headers, path):
            if 'PHPSESSID=fixture1' in headers.get('Cookie', ''):
                return 200, 'text/plain', b'ok', {}
            return 406, 'text/html', b'no', {'Set-Cookie': 'PHPSESSID=fixture1; Path=/'}
        self.fixture = Fixture(rule)
        body, _stream = self.open(BASE + '/get.php?username=demo&password=demo')
        self.assertEqual(body, b'ok')
        self.assertEqual(len(self.fixture.requests), 2)

    def test_cookie_de_uma_conta_nao_vaza_para_outra(self):
        def rule(headers, path):
            if 'username=alice' in path:
                return 200, 'text/plain', b'alice', {'Set-Cookie': 'PHPSESSID=private-alice; Path=/'}
            return 200, 'text/plain', b'bob', {}
        self.fixture = Fixture(rule)
        self.open(BASE + '/get.php?username=alice&password=demo')
        self.open(BASE + '/get.php?username=bob&password=demo')
        self.assertNotIn('Cookie', self.fixture.requests[-1][1])

    def test_ssrf_ip_privado_nao_disca(self):
        self.fixture = Fixture(only_okhttp)
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.168.0.10', 80))]
        with mock.patch('catalog_jobs.socket.getaddrinfo', return_value=private), \
                mock.patch('catalog_jobs.http.client.HTTPConnection', self.fixture.conn_class()):
            with self.assertRaises(Exception):
                with cj.open_catalog(BASE + '/get.php?username=demo&password=demo'):
                    pass
        self.assertEqual(self.fixture.requests, [])

    def test_login_406_para_200_e_encoding(self):
        def rule(headers, path):
            if not headers.get('User-Agent', '').startswith('okhttp'):
                return 406, 'text/html', b'no', {}
            body = json.dumps({'user_info': {'auth': 1, 'status': 'Active',
                                             'exp_date': 4102444800,
                                             'max_connections': 2}}).encode()
            return 200, 'application/json', body, {}
        self.fixture = Fixture(rule)
        with mock.patch('catalog_jobs.socket.getaddrinfo', return_value=PUBLIC), \
                mock.patch('catalog_jobs.http.client.HTTPConnection', self.fixture.conn_class()), \
                mock.patch('catalog_jobs.time.sleep', lambda *_: None):
            url, base, info = resolve_account(
                {'auth': AUTH, 'urls': [BASE], 'output': 'mpegts'},
                lambda u: cj.open_catalog(u, timeout=5, seconds=20))
        self.assertEqual(base, BASE)
        self.assertEqual(info['max_connections'], 2)
        self.assertIn('username=demo%2Buser&password=demo%20pass', url)
        self.assertIn('username=demo%2Buser&password=demo%20pass', self.fixture.requests[-1][0])

    def test_login_todos_406_causa(self):
        self.fixture = Fixture(lambda h, p: (406, 'text/html', b'no', {}))
        with mock.patch('catalog_jobs.socket.getaddrinfo', return_value=PUBLIC), \
                mock.patch('catalog_jobs.http.client.HTTPConnection', self.fixture.conn_class()), \
                mock.patch('catalog_jobs.time.sleep', lambda *_: None):
            with self.assertRaises(ProviderLoginError) as ctx:
                resolve_account({'auth': AUTH, 'urls': [BASE], 'output': 'mpegts'},
                                lambda u: cj.open_catalog(u, timeout=5, seconds=20))
        self.assertEqual(ctx.exception.status, 406)
        self.assertEqual(ctx.exception.profiles_tried, list(profiles.PROFILE_NAMES))
        self.assertIn('HTTP 406', str(ctx.exception))
        self.assertIn('okhttp-iptv', str(ctx.exception))
        self.assertNotIn('demo', str(ctx.exception))


class ArtworkRelayTests(unittest.TestCase):
    def setUp(self):
        profiles.MEMORY.clear()
        self.fixture = None

    def tearDown(self):
        profiles.MEMORY.clear()
        if self.fixture:
            self.fixture.close()

    def test_capa_mesmo_perfil_do_catalogo(self):
        import artwork_thumbs as art
        self.fixture = Fixture(lambda h, p: (200, 'image/jpeg', b'\xff\xd8fake', {})
                               if h.get('User-Agent', '').startswith('okhttp')
                               else (406, 'text/html', b'no', {}))
        # Catálogo já descobriu o perfil deste host.
        profiles.MEMORY.remember(profiles.origin_key(BASE), 'okhttp-iptv')
        url = art.provider_url(BASE + '/capa.jpg')
        with mock.patch('artwork_thumbs.public_addresses_list', return_value=['198.50.100.7']), \
                mock.patch('artwork_thumbs.http.client.HTTPConnection', self.fixture.conn_class()), \
                mock.patch('artwork_thumbs.time.sleep', lambda *_: None):
            raw, kind = art.download(url)
        self.assertEqual(kind, 'image/jpeg')
        self.assertEqual(len(self.fixture.requests), 1)
        self.assertTrue(self.fixture.requests[0][1].get('Accept', '').startswith('image/*'))

    def test_capa_429_sem_cascata(self):
        import artwork_thumbs as art
        self.fixture = Fixture(lambda h, p: (429, 'text/html', b'slow', {'Retry-After': '9'}))
        url = art.provider_url(BASE + '/capa.jpg')
        with mock.patch('artwork_thumbs.public_addresses_list', return_value=['198.50.100.7']), \
                mock.patch('artwork_thumbs.http.client.HTTPConnection', self.fixture.conn_class()):
            with self.assertRaises(art.ArtworkFailure) as ctx:
                art.download(url)
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(len(self.fixture.requests), 1)

    def test_relay_406_para_okhttp_e_429_sem_cascata(self):
        import tv_media_relay as relay
        self.fixture = Fixture(lambda h, p: (200, 'video/mp2t', b'ts-bytes', {})
                               if h.get('User-Agent', '').startswith('okhttp')
                               else (406, 'text/html', b'no', {}))
        with mock.patch('tv_media_relay.public_addresses_list', return_value=['198.50.100.7']), \
                mock.patch('tv_media_relay.http.client.HTTPConnection', self.fixture.conn_class()), \
                mock.patch('tv_media_relay.time.sleep', lambda *_: None):
            with relay.upstream(BASE + '/live/demo/demo/1.ts', live=True) as (response, _url):
                self.assertEqual(response.read(), b'ts-bytes')
        self.assertEqual(self.fixture.uas()[0], 'WhoVision-Media/1.0')
        self.assertTrue(self.fixture.uas()[1].startswith('okhttp'))
        self.fixture.close()
        profiles.MEMORY.clear()
        self.fixture = Fixture(lambda h, p: (429, 'text/html', b'slow', {'Retry-After': '9'}))
        with mock.patch('tv_media_relay.public_addresses_list', return_value=['198.50.100.7']), \
                mock.patch('tv_media_relay.http.client.HTTPConnection', self.fixture.conn_class()):
            with self.assertRaises(relay.OriginFailure) as ctx:
                with relay.upstream(BASE + '/live/demo/demo/1.ts', live=True):
                    pass
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(len(self.fixture.requests), 1)

    def test_download_catalog_legado_406(self):
        import server
        self.fixture = Fixture(lambda h, p: (200, 'text/plain', b'#EXTM3U\n', {})
                               if h.get('User-Agent', '').startswith('okhttp')
                               else (406, 'text/html', b'no', {}))
        with mock.patch('server.socket.getaddrinfo', return_value=PUBLIC), \
                mock.patch('server.http.client.HTTPConnection', self.fixture.conn_class()), \
                mock.patch('server.time.sleep', lambda *_: None):
            text = server.download_catalog(BASE + '/get.php?username=demo&password=demo')
        self.assertEqual(text, '#EXTM3U\n')
        self.assertEqual(self.fixture.uas()[0], 'WhoVision-Catalog/2.0')


if __name__ == '__main__':
    unittest.main()

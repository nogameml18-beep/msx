"""Rotas públicas /msx/*: schema do start, CORS, HEAD/OPTIONS, boot e cache.

A entrada do Media Station X é buscada de outra origem (msx.benzac.de e os
aparelhos), sem credenciais. Estes testes fixam o contrato do servidor:
start.json no schema oficial, CORS aberto só em /msx/*, HEAD/OPTIONS
funcionando, isenção do boot_gate para start/plugin, redirect do domínio
do painel para o do aplicativo e cache curto/versionado.
"""
import http.client
import json
import threading
import unittest

import server

TIZEN = 'Mozilla/5.0 (SMART-TV; Linux; Tizen 6.5) MSX'
PANEL = 'painel.whovision.online'
APP = 'tv.whovision.online'


class MsxServerRoutesTests(unittest.TestCase):
    def setUp(self):
        self._saved = (server.PUBLIC, server.PUBLIC_ORIGINS, server.RAILWAY,
                       dict(server.BOOT_STATE))
        server.PUBLIC = ''
        server.PUBLIC_ORIGINS = {}
        server.RAILWAY = False
        server.BOOT_STATE.update(state='ready', stage='ready')
        self.http = server.BoundedHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever,
                                       daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        (server.PUBLIC, server.PUBLIC_ORIGINS,
         server.RAILWAY, boot) = self._saved
        server.BOOT_STATE.update(boot)

    def request(self, method, path, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1',
                                          self.http.server_port, timeout=5)
        try:
            conn.request(method, path, headers=headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def test_start_schema_oficial_sem_tvurl(self):
        status, headers, body = self.request(
            'GET', '/msx/start.json',
            {'User-Agent': TIZEN, 'Origin': 'https://msx.benzac.de'})
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'],
                         'application/json; charset=utf-8')
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        start = json.loads(body)
        self.assertEqual(set(start), {'name', 'version', 'parameter'})
        self.assertNotIn('tvUrl', start)
        self.assertEqual(start['name'], 'WhoVision')
        origin = f'http://127.0.0.1:{self.http.server_port}'
        self.assertEqual(start['parameter'], 'content:'+origin+'/msx/launch.json')
        _, _, body = self.request('GET', '/msx/start.json?mode=plugin', {'User-Agent': TIZEN})
        self.assertEqual(json.loads(body)['parameter'],
                         'content:request:interaction:launch@'+origin+
                         '/msx/plugin.html?v='+server.MSX_CINEMA_BUILD)

    def test_start_modo_json_e_windows_home(self):
        _, _, body = self.request('GET', '/msx/start.json?mode=json',
                                  {'User-Agent': TIZEN})
        native = json.loads(body)
        self.assertEqual(set(native), {'name', 'version', 'parameter'})
        self.assertIn('interaction:home@', native['parameter'])
        self.assertTrue(native['parameter'].endswith(
            '/msx/plugin.html?v=' + server.MSX_CINEMA_BUILD + '&mode=json'))
        _, _, body = self.request(
            'GET', '/msx/start.json',
            {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0) MSX'})
        win = json.loads(body)
        self.assertIn('interaction:home@', win['parameter'])
        self.assertNotIn('tvUrl', win)

    def test_start_cache_curto_e_plugin_versionado(self):
        _, headers, _ = self.request('GET', '/msx/start.json',
                                     {'User-Agent': TIZEN})
        self.assertEqual(headers['Cache-Control'],
                         'private, max-age=60, must-revalidate')
        self.assertNotIn('Pragma', headers)
        self.assertIn('User-Agent', headers['Vary'])

        versioned = '/msx/plugin.html?v=' + server.MSX_CINEMA_BUILD
        status, headers, body = self.request('GET', versioned)
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
        self.assertEqual(headers['Cache-Control'],
                         'public, max-age=31536000, immutable')
        self.assertEqual(headers['ETag'],
                         '"' + server.MSX_CINEMA_BUILD + '"')
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        self.assertEqual(body, server.ASSETS['plugin.html'].encode())

        status, headers, body = self.request(
            'GET', versioned,
            {'If-None-Match': '"' + server.MSX_CINEMA_BUILD + '"'})
        self.assertEqual((status, body), (304, b''))
        self.assertIn('immutable', headers['Cache-Control'])
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')

        for path in ('/msx/plugin.html', '/msx/plugin.html?v=velha'):
            with self.subTest(path=path):
                _, headers, _ = self.request('GET', path)
                self.assertIn('no-store', headers['Cache-Control'])
                self.assertEqual(headers['Pragma'], 'no-cache')

    def test_head_igual_ao_get_sem_corpo(self):
        for path in ('/msx/start.json', '/msx/launch.json',
                     '/msx/plugin.html?v=' + server.MSX_CINEMA_BUILD,
                     '/msx/plugin.html', '/msx/cinema?from=msx',
                     '/msx/cinema-bg.png', '/msx/inexistente'):
            with self.subTest(path=path):
                get_status, get_headers, get_body = self.request(
                    'GET', path, {'User-Agent': TIZEN})
                status, headers, body = self.request(
                    'HEAD', path, {'User-Agent': TIZEN})
                self.assertEqual(status, get_status)
                self.assertEqual(body, b'')
                self.assertEqual(headers['Content-Type'],
                                 get_headers['Content-Type'])
                self.assertEqual(headers['Cache-Control'],
                                 get_headers['Cache-Control'])
                self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
                if status != 304:
                    self.assertEqual(int(headers['Content-Length']),
                                     len(get_body))

    def test_options_preflight_cors(self):
        for path in ('/msx/start.json', '/msx/launch.json', '/msx/plugin.html', '/msx/cinema'):
            with self.subTest(path=path):
                status, headers, body = self.request('OPTIONS', path, {
                    'Origin': 'https://msx.benzac.de',
                    'Access-Control-Request-Method': 'GET',
                    'Access-Control-Request-Headers': 'If-None-Match'})
                self.assertEqual((status, body), (204, b''))
                self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
                self.assertEqual(headers['Access-Control-Allow-Methods'],
                                 'GET, HEAD, OPTIONS')
                self.assertEqual(headers['Access-Control-Allow-Headers'],
                                 'If-None-Match')
        status, headers, _ = self.request('OPTIONS', '/msx/inexistente')
        self.assertEqual(status, 404)
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')

    def test_cors_nao_vaza_para_fora_de_msx(self):
        _, headers, _ = self.request('GET', '/health')
        self.assertNotIn('Access-Control-Allow-Origin', headers)

    def test_start_no_painel_redireciona_para_tv(self):
        for method in ('GET', 'HEAD'):
            with self.subTest(method=method):
                status, headers, body = self.request(
                    method, '/msx/start.json?mode=json', {'Host': PANEL})
                self.assertEqual(status, 302)
                self.assertEqual(body, b'')
                self.assertEqual(headers['Location'],
                                 'https://' + APP + '/msx/start.json?mode=json')
                self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        # Preflight não segue redirect: responde 204 e o GET redireciona.
        status, headers, _ = self.request('OPTIONS', '/msx/start.json',
                                          {'Host': PANEL})
        self.assertEqual(status, 204)
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        # No domínio do aplicativo o start responde direto, apontando p/ tv.
        status, _, body = self.request('GET', '/msx/start.json',
                                       {'Host': APP, 'User-Agent': TIZEN})
        self.assertEqual(status, 200)
        self.assertEqual('content:https://' + APP + '/msx/launch.json',
                      json.loads(body)['parameter'])

    def test_boot_gate_isenta_start_e_plugin(self):
        server.BOOT_STATE.update(state='starting', stage='catalog_schema')
        self.assertIsNone(server.boot_gate('/msx/start.json'))
        self.assertIsNone(server.boot_gate('/msx/launch.json'))
        self.assertIsNone(server.boot_gate('/msx/plugin.html'))
        self.assertIsNotNone(server.boot_gate('/msx/cinema'))
        self.assertIsNotNone(server.boot_gate('/tv'))

        status, headers, body = self.request('GET', '/msx/start.json',
                                             {'User-Agent': TIZEN})
        self.assertEqual(status, 200)
        self.assertEqual(set(json.loads(body)),
                         {'name', 'version', 'parameter'})
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        status, headers, body = self.request(
            'GET', '/msx/plugin.html?v=' + server.MSX_CINEMA_BUILD)
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
        self.assertEqual(body, server.ASSETS['plugin.html'].encode())
        for method, path in (('HEAD', '/msx/start.json'),
                             ('HEAD', '/msx/plugin.html'),
                             ('OPTIONS', '/msx/start.json'),
                             ('OPTIONS', '/msx/plugin.html')):
            with self.subTest(method=method, path=path):
                status, headers, _ = self.request(method, path)
                self.assertIn(status, (200, 204))
                self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        # O resto continua 503 honesto durante o boot, com CORS em /msx/*.
        status, headers, _ = self.request('GET', '/msx/cinema?from=msx',
                                          {'User-Agent': TIZEN})
        self.assertEqual(status, 503)
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        status, headers, _ = self.request('GET', '/tv')
        self.assertEqual(status, 503)
        self.assertNotIn('Access-Control-Allow-Origin', headers)


if __name__ == '__main__':
    unittest.main()

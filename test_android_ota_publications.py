import http.client
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import android_ota
import android_ota_publications as pubs
import server

STABLE = 'online.whovision.tv'
PREVIEW = 'online.whovision.tv.nativepreview2'


def release(code=22, channel='stable', package=STABLE, **extra):
    data = dict(channel=channel, packageName=package, versionCode=code,
                versionName='2.0.%d' % code,
                apkUrl='https://cdn.example.com/whovision-%d.apk' % code,
                sha256='a' * 64, signatureSha256='b' * 64, sizeBytes=5_000_000,
                notes='Correções')
    data.update(extra)
    return data


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE client_groups(id INTEGER PRIMARY KEY, name TEXT)')
        self.db.executemany('INSERT INTO client_groups VALUES (?,?)', [(1, 'A'), (2, 'B')])
        pubs.migrate(self.db)

    def publish(self, *args, **kwargs):
        result = pubs.publish(self.db, *args, **kwargs)
        self.db.commit()
        return result

    def test_publish_offer_history_and_crescente(self):
        first = self.publish(release(22), actor='admin@example.test', now=100)
        self.assertEqual(first['status'], 'active')
        offer = pubs.offer(self.db, 'stable', STABLE)
        self.assertEqual((offer['versionCode'], offer['sha256']), (22, 'a' * 64))
        # Prévia nunca recebe a oferta estável e vice-versa.
        self.assertIsNone(pubs.offer(self.db, 'preview', PREVIEW))
        for code in (22, 21):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, 'maior'):
                pubs.publish(self.db, release(code), now=101)
            self.db.rollback()
        second = self.publish(release(23), now=102)
        history = pubs.history(self.db)
        self.assertEqual([p['versionCode'] for p in history['publications']], [23, 22])
        self.assertEqual([p['id'] for p in history['active']], [second['id']])
        self.assertEqual(history['publications'][1]['status'], 'superseded')
        self.assertEqual([e['action'] for e in history['events']], ['publish', 'publish'])

    def test_validation_https_sha_channel_package_rollout_revenda(self):
        bad = [
            release(apkUrl='http://cdn.example.com/a.apk'),
            release(apkUrl='https://user:pass@cdn.example.com/a.apk'),
            release(apkUrl='https://cdn.example.com/a.apk?token=segredo'),
            release(apkUrl='https://cdn.example.com:8443/a.apk'),
            release(apkUrl='https://cdn.example.com/a.apk#frag'),
            release(sha256=''),
            release(sha256='xyz'),
            release(signatureSha256='curta'),
            release(channel='beta'),
            release(channel='preview'),                    # pacote estável na prévia
            release(package=PREVIEW),                      # pacote prévia no estável
            release(packageName='sem-ponto'),
            release(versionCode=0),
            release(versionCode=True),
            release(versionName='2.0 beta'),
            release(sizeBytes=pubs.MAX_APK_BYTES + 1),
            release(rolloutPercent=101),
            release(rolloutPercent=50.5),
            release(resellerGroupIds=[999]),
            release(resellerGroupIds=['1']),
            release(mandatory='sim'),
        ]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                pubs.publish(self.db, data, now=100)
            self.db.rollback()
        self.assertEqual(pubs.history(self.db)['publications'], [])
        # Query inocente e hash maiúsculo são aceitos e normalizados.
        ok = self.publish(release(apkUrl='https://cdn.example.com/a.apk?v=22',
                                  sha256='A' * 64), now=100)
        self.assertEqual(ok['sha256'], 'a' * 64)

    def test_preview_channel_isolated(self):
        self.publish(release(30, channel='preview', package=PREVIEW), now=100)
        self.assertEqual(pubs.offer(self.db, 'preview', PREVIEW)['versionCode'], 30)
        self.assertIsNone(pubs.offer(self.db, 'stable', STABLE))
        self.assertIsNone(pubs.offer(self.db, 'preview', 'online.whovision.tv.nativepreview3'))

    def test_rollout_percentual_deterministico_com_fallback(self):
        self.publish(release(22), now=100)
        self.publish(release(23, rolloutPercent=50), now=101)
        inside = [k for k in ('dev-%d' % i for i in range(200))
                  if pubs.bucket('stable', STABLE, 23, k) < 50]
        outside = [k for k in ('dev-%d' % i for i in range(200))
                   if pubs.bucket('stable', STABLE, 23, k) >= 50]
        self.assertTrue(inside and outside)
        self.assertEqual(pubs.offer(self.db, 'stable', STABLE, inside[0])['versionCode'], 23)
        # Fora do rollout continua elegível à anterior substituída.
        self.assertEqual(pubs.offer(self.db, 'stable', STABLE, outside[0])['versionCode'], 22)
        # Sem identificador, rollout parcial não oferta a nova.
        self.assertEqual(pubs.offer(self.db, 'stable', STABLE)['versionCode'], 22)
        # Ampliar o rollout não exige nova publicação.
        pubs.update_rollout(self.db, {'channel': 'stable', 'packageName': STABLE,
                                      'rolloutPercent': 100}, now=102)
        self.db.commit()
        self.assertEqual(pubs.offer(self.db, 'stable', STABLE)['versionCode'], 23)

    def test_rollout_por_revenda(self):
        self.publish(release(22), now=100)
        self.publish(release(23, resellerGroupIds=[2]), now=101)
        self.assertEqual(pubs.offer(self.db, 'stable', STABLE, group_id=2)['versionCode'], 23)
        self.assertEqual(pubs.offer(self.db, 'stable', STABLE, group_id=1)['versionCode'], 22)
        self.assertEqual(pubs.offer(self.db, 'stable', STABLE)['versionCode'], 22)

    def test_unpublish_kill_switch_e_rollback(self):
        self.publish(release(22), now=100)
        self.publish(release(23), now=101)
        rolled = pubs.rollback(self.db, {'channel': 'stable', 'packageName': STABLE}, now=102)
        self.db.commit()
        self.assertEqual(rolled['versionCode'], 22)
        self.assertEqual(pubs.offer(self.db, 'stable', STABLE)['versionCode'], 22)
        statuses = {p['versionCode']: p['status'] for p in pubs.history(self.db)['publications']}
        self.assertEqual(statuses, {23: 'rolled_back', 22: 'active'})
        # Republicar o código retirado continua proibido (crescente na história).
        with self.assertRaises(ValueError):
            pubs.publish(self.db, release(23), now=103)
        self.db.rollback()
        pubs.unpublish(self.db, {'channel': 'stable', 'packageName': STABLE}, now=104)
        self.db.commit()
        self.assertIsNone(pubs.offer(self.db, 'stable', STABLE))
        actions = [e['action'] for e in pubs.history(self.db)['events']]
        self.assertEqual(actions, ['unpublish', 'rollback', 'rolled_back', 'publish', 'publish'])


class HttpTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / 'devices.sqlite3'
        context = patch.multiple(server, DB=self.db, PASSWORD='senha-admin-teste',
                                 CATALOG_V3=None, ADMIN_EMAIL='admin@example.test',
                                 PUBLIC='', PUBLIC_ORIGINS={}, SESSIONS={}, ATTEMPTS={})
        context.start()
        self.addCleanup(context.stop)
        env = patch.dict(android_ota.os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        server.init()
        http = server.BoundedHTTPServer(('127.0.0.1', 0), server.Handler)
        self.addCleanup(http.server_close)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.shutdown)
        self.port = http.server_port

    def request(self, method, path, body=None, cookie=None):
        headers = {}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        if cookie:
            headers['Cookie'] = cookie
        client = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            client.request(method, path,
                           json.dumps(body) if body is not None else None, headers)
            response = client.getresponse()
            return response.status, json.loads(response.read()), response.getheader('Set-Cookie')
        finally:
            client.close()

    def admin_cookie(self):
        status, _, cookie = self.request(
            'POST', '/api/admin/login',
            {'email': 'admin@example.test', 'password': 'senha-admin-teste'})
        self.assertEqual(status, 200)
        return cookie.split(';')[0]

    def test_admin_api_e_endpoint_publico_compativel(self):
        # Sem login, nada de publicar nem ver histórico.
        self.assertEqual(self.request('GET', '/api/admin/android-ota')[0], 401)
        self.assertEqual(self.request('POST', '/api/admin/android-ota',
                                      dict(action='publish', **release()))[0], 401)
        # Sessão delegada (admin vendo como revenda) também não publica.
        with server.connect() as db:
            db.execute("INSERT INTO client_groups(id,name) VALUES (7,'Revenda teste')")
            db.execute("INSERT INTO reseller_accounts(id,group_id,email,salt,password_hash)"
                       " VALUES (7,7,'seller@example.test','x','x')")
        server.SESSIONS['delegada'] = {'role': 'reseller', 'id': 7, 'group_id': 7,
                                       'generation': 1, 'delegated': True,
                                       'expires': time.time() + 3600,
                                       'original_expires': time.time() + 3600,
                                       'original_email': 'admin@example.test'}
        self.assertEqual(self.request('GET', '/api/admin/android-ota',
                                      cookie='wv_session=delegada')[0], 403)
        self.assertEqual(self.request('POST', '/api/admin/android-ota',
                                      dict(action='publish', **release()),
                                      'wv_session=delegada')[0], 403)
        cookie = self.admin_cookie()
        status, body, _ = self.request('POST', '/api/admin/android-ota',
                                       dict(action='publish', **release(22)), cookie)
        self.assertEqual(status, 200)
        self.assertEqual(body['publication']['versionCode'], 22)
        self.assertIn('envOverride', body['history'])
        self.assertFalse(body['history']['envOverride'])

        # Legado sem parâmetros: só os cinco campos históricos.
        status, legacy, _ = self.request('GET', '/api/android/version')
        self.assertEqual(status, 200)
        self.assertEqual(legacy, dict(versionCode=22, versionName='2.0.22',
                                      apkUrl='https://cdn.example.com/whovision-22.apk',
                                      changelog='Correções', mandatory=False))
        # Contrato do cliente nativo.
        status, info, _ = self.request(
            'GET', '/api/android/version?versionCode=21&channel=stable&packageName=' + STABLE)
        self.assertEqual(status, 200)
        self.assertTrue(info['available'] and info['updateAvailable'])
        self.assertEqual((info['channel'], info['packageName'], info['latestVersionCode'],
                          info['sha256'], info['signatureSha256'], info['sizeBytes']),
                         ('stable', STABLE, 22, 'a' * 64, 'b' * 64, 5_000_000))
        _, info, _ = self.request('GET', '/api/android/version?versionCode=22')
        self.assertFalse(info['updateAvailable'])
        # Prévia sem publicação não recebe o APK estável.
        _, info, _ = self.request(
            'GET', '/api/android/version?versionCode=1&channel=preview&packageName=' + PREVIEW)
        self.assertFalse(info['available'] or info['updateAvailable'])
        self.assertEqual(info['apkUrl'], '')
        # Parâmetros inválidos são 400, não oferta parcial.
        for path in ('/api/android/version?versionCode=x',
                     '/api/android/version?versionCode=1&channel=beta',
                     '/api/android/version?versionCode=1&packageName=sem-ponto',
                     '/api/android/version?versionCode=1&groupId=0',
                     '/api/android/version?versionCode=1&versionCode=2'):
            with self.subTest(path=path):
                self.assertEqual(self.request('GET', path)[0], 400)

        # Publicação inválida pela API vira 400 com causa, sem gravar.
        status, body, _ = self.request(
            'POST', '/api/admin/android-ota',
            dict(action='publish', **release(23, apkUrl='http://inseguro.example/a.apk')), cookie)
        self.assertEqual(status, 400)
        self.assertIn('HTTPS', body['error'])
        # Despublicar tira a oferta; histórico continua visível ao admin.
        status, _, _ = self.request('POST', '/api/admin/android-ota',
                                    {'action': 'unpublish', 'channel': 'stable',
                                     'packageName': STABLE}, cookie)
        self.assertEqual(status, 200)
        _, info, _ = self.request('GET', '/api/android/version?versionCode=1')
        self.assertFalse(info['available'])
        status, history, _ = self.request('GET', '/api/admin/android-ota', cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(history['publications'][0]['status'], 'unpublished')
        self.assertIn('envOverride', history)


if __name__ == '__main__':
    unittest.main()

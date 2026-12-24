"""Aparelho novo: código do provedor + usuário/senha vincula e ativa o MAC.

Fixtures 100% sintéticas (.invalid). O provedor Xtream falso informa
exp_date/max_connections por conta, como um painel real.
"""
import contextlib
import http.client
import io
import json
import time
import unittest
from urllib.parse import parse_qs, urlsplit

import server
import test_catalog_api as fixture

CONNECT = '/api/device/provider/connect'
STATUS = '/api/device/provider/status'
ORIGIN = 'https://tv.whovision.online'
MAC1 = '02:11:22:33:44:61'
MAC2 = '02:11:22:33:44:62'
MAC3 = '02:11:22:33:44:63'


class NovoAparelhoTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def admin(self):
        status, data, cookie = self.post('/api/admin/login', {
            'email': 'admin@example.invalid', 'password': server.PASSWORD})
        self.assertEqual(status, 200, data)
        return cookie.split(';', 1)[0]

    def reseller(self, admin, email='r@example.invalid'):
        status, owner, _ = self.post('/api/admin/subresellers', {
            'name': 'Revenda '+email.split('@')[0], 'email': email,
            'password': 'fixture-password-123', 'annual': True}, admin)
        self.assertEqual(status, 201, owner)
        return owner['group_id']

    def add_dns(self, admin, url, group):
        status, data, _ = self.post('/api/admin/reseller-provider', {
            'action': 'add', 'url': url, 'group_id': group}, admin)
        self.assertEqual(status, 200, data)
        return data

    def provider_code(self, group):
        with server.connect() as db:
            import credits
            alias = credits.provider_config(db, group)['alias']
        return server.CATALOG_V3.provider.identity(group, alias)['code']

    def accounts_opener(self, accounts):
        """accounts: user -> dict(exp_days, screens, status, password)."""
        self.calls = []

        @contextlib.contextmanager
        def opener(url):
            u = urlsplit(url)
            self.calls.append(u.scheme+'://'+u.netloc)
            q = parse_qs(u.query)
            if u.path == '/player_api.php' and not q.get('action'):
                user = q['username'][0]
                acct = accounts.get(user)
                ok = acct and q['password'][0] == acct.get('password', 'fixture')
                info = {'auth': 1 if ok else 0,
                        'status': acct.get('status', 'Active') if acct else 'Active'}
                if ok:
                    if acct.get('exp_days') is not None:
                        info['exp_date'] = str(int(time.time()) + acct['exp_days']*86400)
                    if acct.get('screens') is not None:
                        info['max_connections'] = str(acct['screens'])
                yield io.BytesIO(json.dumps({'user_info': info}).encode())
                return
            with fixture.fake_open(url) as body:
                yield body
        server.CATALOG_V3.opener = opener
        server.CATALOG_V3.direct.opener = opener

    def mac_post(self, path, payload):
        server.PUBLIC = ORIGIN
        con = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
        try:
            con.request('POST', path, body=json.dumps(payload), headers={
                'Content-Type': 'application/json', 'Origin': ORIGIN})
            res = con.getresponse()
            return res.status, json.loads(res.read())
        finally:
            con.close()

    def mac_connect(self, provider, username='alice', password='fixture', mac=MAC1):
        return self.mac_post(CONNECT, {'native_mac': mac, 'provider': provider,
                                       'username': username, 'password': password})

    def bound(self, mac):
        with server.connect() as db:
            return db.execute(
                'SELECT d.code,d.expires,d.blocked,m.group_id FROM android_device_cloud a '
                'JOIN devices d ON d.code=a.device LEFT JOIN client_meta m ON m.code=d.code '
                'WHERE a.native_mac=?', (mac,)).fetchone()

    def setup_reseller(self, accounts):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://good.example.invalid', group)
        self.accounts_opener(accounts)
        return admin, group, self.provider_code(group)

    # -- aparelho novo entra direto --------------------------------------
    def test_new_mac_activates_binds_and_claims_session(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 2}})
        before = int(time.time())
        status, job = self.mac_connect(code)
        self.assertEqual(status, 202, job)
        self.assertTrue(job.get('claim_proof'))
        row = self.bound(MAC1)
        self.assertIsNotNone(row)
        self.assertEqual(row['group_id'], group)
        # Licença conforme o provedor (10 dias), nunca além do mensal.
        self.assertGreater(row['expires'], before + 9*86400)
        self.assertLessEqual(row['expires'], before + 10*86400 + 60)
        self.assertTrue(server.CATALOG_V3.process_one())
        status, state = self.mac_post(STATUS, {
            'native_mac': MAC1, 'claim_proof': job['claim_proof'],
            'id': job['id'], 'playlist': job['playlist']})
        self.assertEqual((status, state['state']), (200, 'ready'), state)
        status, session = self.mac_post('/api/android/device/session', {
            'action': 'claim', 'native_mac': MAC1, 'job': job['id'],
            'proof': job['claim_proof']})
        self.assertEqual(status, 200, session)
        current = self.post('/api/device/status', {'token': session['token']})[1]
        self.assertEqual(current['status'], 'active')
        self.assertEqual(current.get('catalog_mode'), 'xtream')
        # MAC sozinho continua sem abrir sessão (#209).
        status, denied = self.mac_post('/api/android/device/session',
                                       {'action': 'open', 'native_mac': MAC1})
        self.assertEqual((status, denied['state']), (409, 'session_active'))

    def test_new_mac_by_registered_dns_and_expiry_capped_monthly(self):
        admin, group, code = self.setup_reseller(
            {'erin': {'exp_days': 90, 'screens': 1}})
        before = int(time.time())
        status, job = self.mac_connect('good.example.invalid', username='erin')
        self.assertEqual(status, 202, job)
        row = self.bound(MAC1)
        self.assertLessEqual(row['expires'], before + 30*86400 + 60)
        self.assertGreater(row['expires'], before + 29*86400)

    def test_screen_limit_blocks_extra_mac_with_true_error(self):
        admin, group, code = self.setup_reseller(
            {'bob': {'exp_days': 20, 'screens': 1},
             'alice': {'exp_days': 20, 'screens': 2}})
        self.assertEqual(self.mac_connect(code, username='bob', mac=MAC1)[0], 202)
        status, data = self.mac_connect(code, username='bob', mac=MAC2)
        self.assertEqual(status, 403, data)
        self.assertEqual(data.get('state'), 'screen_limit', data)
        self.assertIn('tela', data['error'].lower())
        self.assertIsNone(self.bound(MAC2))
        # Conta de 2 telas aceita dois aparelhos e barra o terceiro.
        self.assertEqual(self.mac_connect(code, mac=MAC2)[0], 202)
        self.assertEqual(self.mac_connect(code, mac=MAC3)[0], 202)
        status, data = self.mac_connect(code, mac='02:11:22:33:44:64')
        self.assertEqual((status, data.get('state')), (403, 'screen_limit'), data)

    def test_reseller_monthly_tv_limit_blocks_self_activation(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 2}})
        with server.connect() as db:
            db.execute('INSERT INTO monthly_limits VALUES (?,0)', (group,))
        status, data = self.mac_connect(code)
        self.assertEqual(status, 400, data)
        self.assertIn('Limite mensal', data['error'])
        self.assertIsNone(self.bound(MAC1))

    def test_invalid_or_expired_account_creates_nothing(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 2},
             'carol': {'exp_days': -1, 'screens': 1},
             'dave': {'exp_days': 10, 'screens': 1, 'status': 'Expired'}})
        status, data = self.mac_connect(code, password='wrong')
        self.assertEqual(status, 401, data)
        self.assertIn('credenciais', data['error'].lower())
        self.assertIsNone(self.bound(MAC1))
        for user in ('carol', 'dave'):
            status, data = self.mac_connect(code, username=user)
            self.assertEqual(status, 403, data)
            self.assertEqual(data.get('error_code'), 'account_inactive', data)
            self.assertIsNone(self.bound(MAC1))

    def test_unknown_code_or_unregistered_dns_never_receives_credentials(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 2}})
        status, data = self.mac_connect('000000')
        self.assertIn(status, (400, 403), data)
        status, data = self.mac_connect('http://stranger.example.invalid')
        self.assertEqual(status, 403, data)
        self.assertIn('código', data['error'].lower())
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.bound(MAC1))

    def test_empty_fields_clear_validation_and_nothing_created(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 2}})
        for payload, needle in (
                ({'provider': code, 'username': 'alice', 'password': ''}, 'senha'),
                ({'provider': code, 'username': '', 'password': 'fixture'}, 'usuário'),
                ({'provider': '', 'username': 'alice', 'password': 'fixture'}, 'provedor')):
            status, data = self.mac_post(CONNECT, dict(payload, native_mac=MAC1))
            self.assertEqual(status, 400, data)
            self.assertIn(needle, data['error'].lower())
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.bound(MAC1))

    def test_bound_mac_is_not_stolen_by_other_account_or_reseller(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 2},
             'bob': {'exp_days': 10, 'screens': 2}})
        other = self.reseller(admin, 'b@example.invalid')
        self.add_dns(admin, 'http://other.example.invalid', other)
        self.assertEqual(self.mac_connect(code)[0], 202)
        self.assertTrue(server.CATALOG_V3.process_one())
        # Outra conta válida da mesma revenda não toma o aparelho vinculado.
        status, data = self.mac_connect(code, username='bob')
        self.assertEqual(status, 403, data)
        # Código de outra revenda também não.
        status, data = self.mac_connect(self.provider_code(other))
        self.assertEqual(status, 403, data)
        self.assertEqual(self.bound(MAC1)['group_id'], group)

    def test_expired_self_activated_renews_with_valid_credentials(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 1}})
        self.assertEqual(self.mac_connect(code)[0], 202)
        self.assertTrue(server.CATALOG_V3.process_one())
        row = self.bound(MAC1)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time()) - 10, row['code']))
        status, data = self.mac_connect(code, password='wrong')
        self.assertEqual(status, 401, data)
        self.assertLess(self.bound(MAC1)['expires'], int(time.time()))
        status, data = self.mac_connect(code)
        self.assertEqual(status, 200, data)
        self.assertEqual(data['state'], 'ready')
        self.assertGreater(self.bound(MAC1)['expires'], int(time.time()) + 9*86400)
        current = self.post('/api/device/status', {'token': data['token']})[1]
        self.assertEqual(current['status'], 'active')

    # -- paridade TV/MSX: aparelho pendente com token ---------------------
    def test_pending_tv_token_self_activates(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 1}})
        status, device, _ = self.post('/api/device/register', {})
        self.assertEqual(status, 200, device)
        current = self.post('/api/device/status', {'token': device['token']})[1]
        self.assertEqual(current['status'], 'pending')
        self.assertTrue(current.get('provider_login'), current)
        status, job, _ = self.post(CONNECT, {
            'token': device['token'], 'provider': code,
            'username': 'alice', 'password': 'fixture'})
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        current = self.post('/api/device/status', {'token': device['token']})[1]
        self.assertEqual(current['status'], 'active')
        self.assertEqual(current.get('catalog_mode'), 'xtream')
        with server.connect() as db:
            meta = db.execute('SELECT group_id,category FROM client_meta WHERE code=?',
                              (device['code'],)).fetchone()
        self.assertEqual((meta['group_id'], meta['category']), (group, 'monthly'))

    def test_pending_assigned_to_other_reseller_is_not_reassigned(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 10, 'screens': 1}})
        other = self.reseller(admin, 'b@example.invalid')
        status, device, _ = self.post('/api/device/register', {})
        self.assertEqual(status, 200, device)
        with server.connect() as db:
            db.execute("INSERT INTO client_meta(code,group_id,category) VALUES (?,?,'monthly')",
                       (device['code'], other))
        status, data, _ = self.post(CONNECT, {
            'token': device['token'], 'provider': code,
            'username': 'alice', 'password': 'fixture'})
        self.assertEqual(status, 403, data)
        current = self.post('/api/device/status', {'token': device['token']})[1]
        self.assertEqual(current['status'], 'pending')


if __name__ == '__main__':
    unittest.main()

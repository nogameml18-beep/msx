"""Login urgente: código do provedor, DNS direta e MAC já vinculado.

Fixtures 100% sintéticas (.invalid, usuários fictícios). Reproduz os três
fluxos da evidência: (a) código da revenda + usuário/senha, (b) DNS direta
http sem porta, (c) MAC já vinculado com sessão ativa.
"""
import contextlib
import http.client
import json
import time
import unittest
from urllib.parse import urlsplit

import server
import test_catalog_api as fixture

CONNECT = '/api/device/provider/connect'
STATUS = '/api/device/provider/status'
ORIGIN = 'https://tv.whovision.online'
MAC = '02:11:22:33:44:55'


class UrgenteLoginTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    # -- helpers ---------------------------------------------------------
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

    def add_dns(self, admin, url, group=None):
        path = '/api/admin/provider' if group is None else '/api/admin/reseller-provider'
        payload = {'action': 'add', 'url': url}
        if group is not None:
            payload['group_id'] = group
        status, data, _ = self.post(path, payload, admin)
        self.assertEqual(status, 200, data)
        return data

    def provider_code(self, group):
        if group:
            with server.connect() as db:
                import credits
                alias = credits.provider_config(db, group)['alias']
            return server.CATALOG_V3.provider.identity(group, alias)['code']
        return server.CATALOG_V3.provider.config()['code']

    def new_device(self, admin, *, group=None, active=True, authorize=False):
        status, device, _ = self.post('/api/device/register', {})
        self.assertEqual(status, 200, device)
        if group is not None:
            status, data, _ = self.post('/api/admin/clients', {
                'action': 'edit', 'code': device['code'], 'name': 'Fixture',
                'group_id': group, 'category': 'monthly'}, admin)
            self.assertEqual(status, 200, data)
        if active:
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',
                           (int(time.time()) + 30 * 86400, device['code']))
        if authorize:
            status, data, _ = self.post('/api/admin/provider-login', {
                'action': 'enable', 'code': device['code']}, admin)
            self.assertEqual(status, 200, data)
        return device

    def record_hosts(self, dead=()):
        self.calls = []

        @contextlib.contextmanager
        def opener(url):
            u = urlsplit(url)
            host = u.scheme + '://' + u.netloc
            self.calls.append(host)
            if host in dead:
                raise OSError('synthetic dead dns')
            with fixture.fake_open(url) as body:
                yield body
        server.CATALOG_V3.opener = opener
        server.CATALOG_V3.direct.opener = opener

    def connect(self, device, provider, username='alice', password='fixture'):
        return self.post(CONNECT, {'token': device['token'], 'provider': provider,
                                   'username': username, 'password': password})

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

    def mac_connect(self, provider, username='alice', password='fixture', mac=MAC):
        return self.mac_post(CONNECT, {'native_mac': mac, 'provider': provider,
                                       'username': username, 'password': password})

    def bind_mac(self, code, group=None, expires=None):
        with server.connect() as db:
            db.execute('INSERT INTO android_device_cloud(device,native_mac) VALUES (?,?)'
                       ' ON CONFLICT(device) DO UPDATE SET native_mac=excluded.native_mac',
                       (code, MAC))
            if expires is not None:
                db.execute('UPDATE devices SET expires=? WHERE code=?', (expires, code))

    def admin_devices(self, cookie):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            c.request('GET','/api/admin/devices',headers={'Cookie':cookie})
            r=c.getresponse();self.assertEqual(r.status,200)
            return json.loads(r.read())
        finally:c.close()

    def test_new_native_login_activates_monthly_before_catalog_finishes(self):
        admin=self.admin()
        owner=self.reseller(admin,'trial-owner@example.invalid')
        other=self.reseller(admin,'trial-other@example.invalid')
        self.add_dns(admin,'http://good.example.invalid',owner)
        self.add_dns(admin,'http://other.example.invalid',other)
        self.record_hosts()
        provider=self.provider_code(owner)
        self.assertEqual(self.mac_connect(provider,username='bad')[0],401)
        self.assertFalse(any(x.get('mac')==MAC for x in self.admin_devices(admin)))
        started=int(time.time())
        status,job=self.mac_connect(provider)
        self.assertEqual(status,202,job)
        card=next(x for x in self.admin_devices(admin) if x['mac']==MAC)
        self.assertEqual((card['category'],card['status'],card['group_id']),('monthly','active',owner))
        self.assertGreaterEqual(card['expires'],started+30*86400)
        self.assertLessEqual(card['expires'],int(time.time())+30*86400)
        first_expiry=card['expires'];code=card['code']
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM trial_operations WHERE code=?',(code,)).fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM monthly_operations WHERE code=?',(code,)).fetchone()[0],1)
        self.assertEqual(self.mac_connect(self.provider_code(other))[0],403) # queued, no reassignment
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.mac_connect(self.provider_code(other))[0],403)
        status,_=self.mac_connect(provider)
        self.assertEqual(status,200)
        self.assertEqual(next(x for x in self.admin_devices(admin) if x['code']==code)['expires'],first_expiry)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())-1,code))
        status,result=self.mac_connect(provider)
        self.assertEqual(status,403,result)
        self.assertEqual(result['state'],'expired')
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM monthly_operations WHERE code=?',(code,)).fetchone()[0],1)

    def test_token_login_activates_monthly_and_preserves_reseller_scope(self):
        admin=self.admin();owner=self.reseller(admin,'token-trial@example.invalid')
        self.add_dns(admin,'http://good.example.invalid',owner)
        device=self.new_device(admin,active=False)
        started=int(time.time())
        status,job,_=self.connect(device,self.provider_code(owner))
        self.assertEqual(status,202,job)
        card=next(x for x in self.admin_devices(admin) if x['code']==device['code'])
        self.assertEqual((card['category'],card['status'],card['group_id']),('monthly','active',owner))
        self.assertGreaterEqual(card['expires'],started+30*86400)
        self.assertLessEqual(card['expires'],int(time.time())+30*86400)
        self.assertTrue(server.CATALOG_V3.process_one())
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())-1,device['code']))
        code,body,_=self.connect(device,self.provider_code(owner))
        self.assertEqual(code,403,body)
        self.assertEqual(body['state'],'expired')

    # -- (a) código do provedor ------------------------------------------
    def test_code_login_tries_next_active_dns_of_same_reseller(self):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://dead.example.invalid', group)
        self.add_dns(admin, 'http://good.example.invalid', group)
        # Sem "Autorizar conexão por provedor" manual e sem lista pronta:
        # licença ativa + código da própria revenda entra direto.
        device = self.new_device(admin, group=group)
        self.record_hosts(dead={'http://dead.example.invalid'})
        status, job, _ = self.connect(device, self.provider_code(group))
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        state = self.post(STATUS, {'token': device['token'], 'id': job['id']})[1]
        self.assertEqual(state['state'], 'ready', state)
        self.assertEqual(self.calls[0], 'http://dead.example.invalid')
        self.assertIn('http://good.example.invalid', self.calls)
        current = self.post('/api/device/status', {'token': device['token']})[1]
        self.assertEqual(current.get('catalog_mode'), 'xtream')

    def test_code_of_other_reseller_never_receives_credentials(self):
        admin = self.admin()
        mine = self.reseller(admin, 'a@example.invalid')
        other = self.reseller(admin, 'b@example.invalid')
        self.add_dns(admin, 'http://mine.example.invalid', mine)
        self.add_dns(admin, 'http://other.example.invalid', other)
        device = self.new_device(admin, group=mine)
        self.record_hosts()
        status, data, _ = self.connect(device, self.provider_code(other))
        self.assertEqual(status, 403, data)
        self.assertIn('revenda', data['error'])
        status, data, _ = self.connect(device, 'http://other.example.invalid')
        self.assertEqual(status, 403, data)
        self.assertFalse(server.CATALOG_V3.process_one())
        self.assertEqual(self.calls, [])

    def test_invalid_credentials_and_dead_provider_have_true_causes(self):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://one.example.invalid', group)
        self.add_dns(admin, 'http://two.example.invalid', group)
        device = self.new_device(admin, group=group)
        self.record_hosts()
        # Causa real na hora, sem enfileirar importação com credencial
        # errada nem criar sessão/sub: o aparelho pode tentar de novo.
        status, job, _ = self.connect(device, self.provider_code(group), username='bad')
        self.assertEqual(status, 401, job)
        self.assertEqual(job.get('state'), 'unauthorized', job)
        self.assertFalse(server.CATALOG_V3.process_one())

        device2 = self.new_device(admin, group=group)
        self.record_hosts(dead={'http://one.example.invalid', 'http://two.example.invalid'})
        status, job, _ = self.connect(device2, self.provider_code(group))
        self.assertEqual(status, 503, job)
        self.assertEqual(job.get('state'), 'provider_unavailable', job)
        self.assertFalse(server.CATALOG_V3.process_one())

    # -- (b) DNS direta http sem porta ------------------------------------
    def test_direct_http_dns_without_port_and_default_port_spelling(self):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://direct.example.invalid', group)
        self.record_hosts()
        principal = None
        for typed in ('http://direct.example.invalid', 'http://direct.example.invalid:80',
                      'direct.example.invalid'):
            device = self.new_device(admin, group=group)
            status, job, _ = self.connect(device, typed)
            if principal is None:
                self.assertEqual(status, 202, (typed, job))
                self.assertTrue(server.CATALOG_V3.process_one())
                state = self.post(STATUS, {'token': device['token'], 'id': job['id']})[1]
                self.assertEqual(state['state'], 'ready', (typed, state))
                principal = device['code']
            else:
                # Mesma conta já vinculada: aparelho seguinte vira
                # sub-dispositivo do principal, sem importar de novo.
                self.assertEqual((status, job.get('state')), (200, 'ready'),
                                 (typed, job))
                self.assertEqual(job.get('code'), principal, (typed, job))
                self.assertIn('sub_device', job)
        self.assertEqual(set(self.calls), {'http://direct.example.invalid'})

    # -- importação falhada não prende ------------------------------------
    def test_failed_panel_import_does_not_trap_provider_login(self):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://good.example.invalid', group)
        device = self.new_device(admin, group=group)
        # Painel tenta importar lista e falha (apaga provider_login_allowed).
        status, job, _ = self.post('/api/admin/catalog/import', {
            'code': device['code'], 'action': 'import',
            'url': 'http://good.example.invalid/bad'}, admin)
        self.assertEqual(status, 202, job)
        self.record_hosts()
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(server.CATALOG_V3.status(device['code'], job['id'])['state'], 'failed')
        status, job, _ = self.connect(device, self.provider_code(group))
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        state = self.post(STATUS, {'token': device['token'], 'id': job['id']})[1]
        self.assertEqual(state['state'], 'ready', state)

    def test_pending_panel_import_returns_importing_then_login_retries(self):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://good.example.invalid', group)
        device = self.new_device(admin, group=group)
        self.bind_mac(device['code'])
        status, job, _ = self.post('/api/admin/catalog/import', {
            'code': device['code'], 'action': 'import',
            'url': 'http://good.example.invalid/bad'}, admin)
        self.assertEqual(status, 202, job)
        self.record_hosts()
        for _ in range(3):
            status, data = self.mac_connect(self.provider_code(group))
            self.assertEqual((status, data.get('state')), (409, 'importing'), data)
        self.assertTrue(server.CATALOG_V3.process_one())  # importação falha
        status, job = self.mac_connect(self.provider_code(group))
        self.assertEqual(status, 202, job)

    # -- (c) MAC já vinculado ----------------------------------------------
    def test_mac_without_list_logs_in_by_code_and_claims_session(self):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://dead.example.invalid', group)
        self.add_dns(admin, 'http://good.example.invalid', group)
        device = self.new_device(admin, group=group)
        self.bind_mac(device['code'])
        self.record_hosts(dead={'http://dead.example.invalid'})
        status, job = self.mac_connect(self.provider_code(group))
        self.assertEqual(status, 202, job)
        self.assertTrue(job.get('claim_proof'))
        self.assertTrue(server.CATALOG_V3.process_one())
        status, state = self.mac_post(STATUS, {
            'native_mac': MAC, 'claim_proof': job['claim_proof'],
            'id': job['id'], 'playlist': job['playlist']})
        self.assertEqual((status, state['state']), (200, 'ready'), state)
        status, session = self.mac_post('/api/android/device/session', {
            'action': 'claim', 'native_mac': MAC, 'job': job['id'],
            'proof': job['claim_proof']})
        self.assertEqual(status, 200, session)
        current = self.post('/api/device/status', {'token': session['token']})[1]
        self.assertEqual(current['status'], 'active')
        self.assertEqual(current.get('catalog_mode'), 'xtream')
        # Proof é de uso único.
        status, _ = self.mac_post('/api/android/device/session', {
            'action': 'claim', 'native_mac': MAC, 'job': job['id'],
            'proof': job['claim_proof']})
        self.assertNotEqual(status, 200)

    def test_claimed_mac_reenters_with_credentials_without_recovery_code(self):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://good.example.invalid', group)
        device = self.new_device(admin, group=group)
        self.bind_mac(device['code'])
        self.record_hosts()
        # Primeira entrada pelo formulário (sem token): sincroniza e vincula.
        status, job = self.mac_connect(self.provider_code(group))
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        status, first = self.mac_post('/api/android/device/session', {
            'action': 'claim', 'native_mac': MAC, 'job': job['id'],
            'proof': job['claim_proof']})
        self.assertEqual(status, 200, first)
        # MAC sozinho continua sem derrubar a sessão (#209).
        status, denied = self.mac_post('/api/android/device/session',
                                       {'action': 'open', 'native_mac': MAC})
        self.assertEqual((status, denied['state']), (409, 'session_active'))
        self.assertEqual(self.post('/api/device/status',
                                   {'token': first['token']})[1]['status'], 'active')
        # Credencial errada não derruba nem prende o legítimo.
        status, data = self.mac_connect(self.provider_code(group), username='bad')
        self.assertIn(status, (401, 403), data)
        self.assertIn('credenciais', data['error'].lower())
        self.assertEqual(self.post('/api/device/status',
                                   {'token': first['token']})[1]['status'], 'active')
        # Mesmo aparelho, dados limpos: código+usuário+senha reentra direto.
        status, second = self.mac_connect(self.provider_code(group))
        self.assertEqual(status, 200, second)
        self.assertEqual(second['state'], 'ready')
        self.assertNotEqual(second['token'], first['token'])
        self.assertEqual(self.post('/api/device/status',
                                   {'token': first['token']})[0], 401)
        self.assertEqual(self.post('/api/device/status',
                                   {'token': second['token']})[1]['status'], 'active')

    def test_mac_login_true_causes_expired_pending_unknown_blocked(self):
        admin = self.admin()
        group = self.reseller(admin)
        self.add_dns(admin, 'http://good.example.invalid', group)
        code = self.provider_code(group)
        self.record_hosts()
        # MAC desconhecido não exige pré-cadastro: credencial errada é
        # recusada e a válida vincula/ativa o aparelho novo.
        status, data = self.mac_connect(code, username='bad')
        self.assertEqual(status, 401, data)
        status, data = self.mac_connect(code, mac='02:11:22:33:44:66')
        self.assertEqual(status, 202, data)
        # Pendente vinculado sem lista ativa pelo login válido.
        device = self.new_device(admin, group=group, active=False)
        self.bind_mac(device['code'], expires=0)
        status, data = self.mac_connect(code, username='maria')
        self.assertEqual(status, 202, data)
        # Vencido do painel (sem ativação pelo login) renova só no painel.
        panel = self.new_device(admin, group=group, active=False)
        with server.connect() as db:
            db.execute('INSERT INTO android_device_cloud(device,native_mac) VALUES (?,?) '
                       'ON CONFLICT(device) DO UPDATE SET native_mac=excluded.native_mac',
                       (panel['code'], '02:11:22:33:44:67'))
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time()) - 10, panel['code']))
        status, data = self.mac_connect(code, mac='02:11:22:33:44:67')
        self.assertEqual(status, 403, data)
        self.assertEqual(data.get('state'), 'expired', data)
        self.assertIn('venceu', data['error'])
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1,expires=? WHERE code=?',
                       (int(time.time()) + 86400, panel['code']))
        status, data = self.mac_connect(code, mac='02:11:22:33:44:67')
        self.assertEqual(status, 403, data)
        self.assertEqual(data.get('state'), 'blocked', data)


if __name__ == '__main__':
    unittest.main()

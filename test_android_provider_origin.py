"""Direct Xtream input uses the device's existing, scoped DNS authorizations."""
from contextlib import contextmanager
import time
import unittest
from urllib.parse import urlsplit

import server
import test_catalog_api as fixture


CONNECT = '/api/device/provider/connect'


class AndroidProviderOriginTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def admin(self):
        status, data, cookie = self.post('/api/admin/login', {
            'email': 'admin@example.invalid', 'password': server.PASSWORD})
        self.assertEqual(status, 200, data)
        return cookie.split(';', 1)[0]

    def new_device(self, admin, *, active=True, authorize=True, group=None):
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
                           (int(time.time()) + 86400, device['code']))
        if authorize:
            status, data, _ = self.post('/api/admin/provider-login', {
                'action': 'enable', 'code': device['code']}, admin)
            self.assertEqual(status, 200, data)
        return device

    def add_dns(self, admin, url, group=None):
        path = '/api/admin/provider' if group is None else '/api/admin/reseller-provider'
        payload = {'action': 'add', 'url': url}
        if group is not None:
            payload['group_id'] = group
        status, data, _ = self.post(path, payload, admin)
        self.assertEqual(status, 200, data)
        return next(item['id'] for item in data['servers'] if item['url'] == url)

    def connect(self, device, provider, username='alice'):
        return self.post(CONNECT, {'token': device['token'], 'provider': provider,
                                   'username': username, 'password': 'fixture'})

    def record_login_hosts(self):
        self.calls = []
        @contextmanager
        def opener(url):
            u = urlsplit(url)
            self.calls.append(u.scheme + '://' + u.netloc)
            with fixture.fake_open(url) as body:
                yield body
        server.CATALOG_V3.opener = opener

    def test_exact_url_selects_single_dns_and_publishes_existing_device(self):
        admin = self.admin()
        for url in ('https://not-chosen.example.invalid', 'http://example.invalid:8080'):
            self.add_dns(admin, url)
        device = self.new_device(admin)
        self.record_login_hosts()
        status, job, _ = self.connect(device, 'http://EXAMPLE.invalid:8080/')
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        state = self.post('/api/device/provider/status', {'token': device['token'], 'id': job['id']})
        self.assertEqual(state[1]['state'], 'ready')
        # Probe síncrono valida a credencial e o worker importa: duas
        # autenticações na MESMA DNS digitada, nenhuma na outra.
        self.assertEqual(self.calls, ['http://example.invalid:8080']*2)
        status, device_status, _ = self.post('/api/device/status', {'token': device['token']})
        self.assertEqual(status, 200)
        self.assertEqual(device_status['catalog_mode'], 'xtream')
        self.assertEqual(device_status['code'], device['code'])
        # Reconexão da mesma conta no mesmo aparelho: ready, sem vaga nova.
        self.assertEqual(self.connect(device, 'http://example.invalid:8080')[0], 200)
        # Outra conta não toma aparelho já vinculado.
        self.assertEqual(self.connect(device, 'http://example.invalid:8080', username='bob')[0], 403)

    def test_bare_dns_ambiguity_and_untrusted_input_do_not_contact_provider(self):
        admin = self.admin()
        self.add_dns(admin, 'https://example.invalid')
        self.add_dns(admin, 'http://example.invalid')
        self.add_dns(admin, 'http://other.example.invalid:8080')
        device = self.new_device(admin)
        self.record_login_hosts()
        for raw in ('example.invalid', 'https://example.invalid@another.invalid',
                    'https://example.invalid/live', 'https://example.invalid?key=1',
                    'https://example.invalid#q', 'https://example.invalid:8080',
                    'https://example.invalid.attacker.invalid', 'http://127.0.0.1:8080'):
            with self.subTest(raw=raw):
                # Use a fresh device for each request; never weaken the rate limit.
                self.assertEqual(self.connect(self.new_device(admin), raw)[0], 403)
        self.assertFalse(server.CATALOG_V3.process_one())
        self.assertEqual(self.calls, [])
        status, job, _ = self.connect(device, 'OTHER.example.invalid:8080')
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.calls, ['http://other.example.invalid:8080']*2)  # probe + importação

    def test_authorization_and_reseller_scopes_stay_enforced(self):
        admin = self.admin()
        status, owner, _ = self.post('/api/admin/subresellers', {
            'name': 'Fixture', 'email': 'r@example.invalid',
            'password': 'fixture-password-123', 'annual': True}, admin)
        self.assertEqual(status, 201, owner)
        self.add_dns(admin, 'https://root.example.invalid')
        self.add_dns(admin, 'https://scoped.example.invalid', owner['group_id'])
        pending = self.new_device(admin, active=False, authorize=False)
        not_enabled = self.new_device(admin, authorize=False)
        scoped = self.new_device(admin, group=owner['group_id'])
        self.record_login_hosts()
        # Aparelho pendente sem dono ativa pelo login válido no escopo do
        # provedor informado, sem pré-cadastro no painel.
        status, job, _ = self.connect(pending, 'https://root.example.invalid')
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        # Validação síncrona da licença + importação enfileirada.
        self.assertEqual(self.calls, ['https://root.example.invalid']*2)
        # Aparelho de uma revenda nunca usa DNS de outra.
        self.assertEqual(self.connect(scoped, 'https://root.example.invalid')[0], 403)
        status, job, _ = self.connect(scoped, 'https://scoped.example.invalid')
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.calls[-1], 'https://scoped.example.invalid')
        # Licença ativa sem lista pronta entra direto no escopo da própria
        # revenda, sem clique extra de autorização no painel.
        # Usuário diferente: 'alice' já virou cliente principal acima e
        # um aparelho novo com a mesma conta viraria sub-dispositivo.
        status, job, _ = self.connect(not_enabled, 'https://root.example.invalid', username='bob')
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.calls[-1], 'https://root.example.invalid')
        # Com lista pronta vinculada, outra conta não troca a lista.
        self.assertEqual(self.connect(not_enabled, 'https://root.example.invalid', username='carol')[0], 403)

    def test_dns_disable_between_queue_and_run_fails_over_same_reseller(self):
        admin = self.admin()
        ident = self.add_dns(admin, 'https://example.invalid')
        self.add_dns(admin, 'https://alternative.example.invalid')
        device = self.new_device(admin)
        self.record_login_hosts()
        status, job, _ = self.connect(device, 'https://example.invalid')
        self.assertEqual(status, 202, job)
        status, data, _ = self.post('/api/admin/provider', {'action': 'toggle', 'id': ident}, admin)
        self.assertEqual(status, 200, data)
        calls_before_run = list(self.calls)  # probe síncrono, ainda ativa
        self.assertTrue(server.CATALOG_V3.process_one())
        status, data, _ = self.post('/api/device/provider/status', {'token': device['token'], 'id': job['id']})
        self.assertEqual(status, 200, data)
        # Anti-queda: depois de desativada, a digitada nunca mais recebe
        # credencial; a outra DNS ativa da mesma revenda assume no worker
        # e a lista publica.
        self.assertEqual(data['state'], 'ready')
        new_calls = self.calls[len(calls_before_run):]
        self.assertTrue(new_calls)
        self.assertTrue(all(c=='https://alternative.example.invalid' for c in new_calls))
        self.assertEqual(self.connect(device, 'https://example.invalid')[0], 403)

    def test_wrong_xtream_credentials_try_same_reseller_dns_and_do_not_publish(self):
        admin = self.admin()
        self.add_dns(admin, 'https://example.invalid')
        self.add_dns(admin, 'https://alternative.example.invalid')
        device = self.new_device(admin)
        self.record_login_hosts()
        status, job, _ = self.connect(device, 'https://example.invalid', username='bad')
        # Senha errada: recusa síncrona com causa real, sem job/sessão.
        self.assertEqual(status, 401, job)
        self.assertEqual(job['state'], 'unauthorized')
        self.assertFalse(server.CATALOG_V3.process_one())
        # Tentou as DNS ativas da mesma revenda (digitada primeiro) e
        # não publica nada nem cria sessão pronta.
        self.assertEqual(self.calls, ['https://example.invalid',
                                      'https://alternative.example.invalid'])
        current = self.post('/api/device/status', {'token': device['token']})[1]
        self.assertTrue(current.get('provider_login'))
        self.assertNotIn('catalog_v3', current)


if __name__ == '__main__':
    unittest.main()

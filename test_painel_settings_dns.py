import tempfile
import unittest
from pathlib import Path

from catalog_jobs import CatalogJobs
from provider_registry import base_url
import admin_v2_page
import http.client
import json
import server
import test_catalog_api as fixture


class ProviderCodeWindowTests(unittest.TestCase):
    def registry(self, tmp):
        return CatalogJobs(Path(tmp) / 'catalog.sqlite3').provider

    def test_reseller_code_once_per_30_days_admin_exempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.registry(tmp)
            ident = p.identity(7)
            self.assertIsNone(ident['code_changed_at'])
            now = 1_800_000_000
            changed = p.identity_change(7, 'code', '654321', actor='reseller:7', now=now)
            self.assertEqual(changed['code'], '654321')
            self.assertEqual(changed['code_changed_at'], now)
            with self.assertRaises(PermissionError):
                p.identity_change(7, 'code', '654322', actor='reseller:7', now=now + 86400)
            # Administrador altera a qualquer momento.
            admin = p.identity_change(7, 'code', '654323', actor_is_admin=True, actor='admin', now=now + 86400)
            self.assertEqual(admin['code'], '654323')
            # Após 30 dias da última alteração, a revenda pode de novo.
            later = p.identity_change(7, 'code', '654324', actor='reseller:7', now=now + 86400 + 30 * 86400)
            self.assertEqual(later['code'], '654324')

    def test_code_unique_and_same_code_no_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.registry(tmp)
            p.identity_change(7, 'code', '654321', now=1_800_000_000)
            with self.assertRaises(ValueError):
                p.identity_change(8, 'code', '654321', actor_is_admin=True, now=1_800_000_100)
            again = p.identity_change(7, 'code', '654321', now=1_800_000_100)
            self.assertEqual(again['code_changed_at'], 1_800_000_000)

    def test_dns_ssrf_blocked(self):
        for url in ('http://127.0.0.1:8080', 'http://10.0.0.5', 'http://192.168.1.1',
                    'http://169.254.169.254', 'http://localhost:8080', 'http://servidor.local'):
            with self.assertRaises(ValueError, msg=url):
                base_url(url)
        self.assertEqual(base_url('https://dns.example.com:8443'), 'https://dns.example.com:8443')


class AdminSettingsUiTests(unittest.TestCase):
    def test_settings_tab_history_and_handlers(self):
        html = admin_v2_page.render()
        for marker in ('data-nav="settings"', 'Configurações', 'drawSettings',
                       "api('settings')", 'Código do provedor', 'DNS', 'data-settings-action',
                       'pushState', 'popstate', "pushHistory", 'next_code_change_at',
                       'can_change_code'):
            self.assertIn(marker, html, marker)

    def test_every_nav_button_has_page(self):
        html = admin_v2_page.render()
        for page in ('home', 'clients', 'activate', 'settings', 'resellers'):
            self.assertIn('data-nav="%s"' % page, html)
            self.assertIn("page==='%s'" % page if page != 'home' else "page==='home'", html)


if __name__ == '__main__':
    unittest.main()


class SettingsEndpointTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def get(self, path, cookie):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
        try:
            c.request('GET', path, headers={'Cookie': cookie})
            r = c.getresponse(); return r.status, json.loads(r.read())
        finally:
            c.close()

    def test_admin_settings_dns_and_code(self):
        status, data, cookie = self.post('/api/admin/login',
            {'email': 'admin@example.invalid', 'password': server.PASSWORD})
        self.assertEqual(status, 200, data)
        cookie = cookie.split(';', 1)[0]
        status, data = self.get('/api/admin/settings', cookie)
        self.assertEqual(status, 200, data)
        self.assertRegex(data['code'], r'^[1-9][0-9]{5}$')
        self.assertTrue(data['can_change_code'])
        self.assertIn('resellers', data)
        status, data, _ = self.post('/api/admin/settings',
            {'action': 'add', 'group_id': 0, 'url': 'https://dns.example.com:8080', 'label': 'Principal'}, cookie)
        self.assertEqual(status, 200, data)
        self.assertEqual(data['servers'][0]['url'], 'https://dns.example.com:8080')
        status, data, _ = self.post('/api/admin/settings',
            {'action': 'add', 'group_id': 0, 'url': 'http://127.0.0.1:8080'}, cookie)
        self.assertEqual(status, 400, data)
        status, data, _ = self.post('/api/admin/settings',
            {'action': 'code', 'group_id': 0, 'code': '654321'}, cookie)
        self.assertEqual(status, 200, data)
        self.assertEqual(data['code'], '654321')
        self.assertIsNotNone(data['code_changed_at'])

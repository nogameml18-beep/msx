"""Compatibilidade de administração do app nativo (backend + painel).

Sem APK/layout do app: reset de PIN escopado e auditado, estado real do
PIN, telas/validade do provedor somente leitura, configuração honesta
para plataforma nativa, monitoramento com plataforma/versão e contrato
do ticket de capas (artwork_thumbs).
"""
import http.client
import json
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import artwork_thumbs as thumbs
import parental_control as parental
import server
from admin_v2_page import render


class NativeAdminHttpTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / 'devices.sqlite3'
        context = patch.multiple(
            server, DB=self.db, PASSWORD='test-admin-credential',
            CATALOG_V3=None, ADMIN_EMAIL='admin@example.test', PUBLIC='',
            PUBLIC_ORIGINS={}, SESSIONS={}, ATTEMPTS={})
        context.start()
        self.addCleanup(context.stop)
        server.init()
        http = server.BoundedHTTPServer(('127.0.0.1', 0), server.Handler)
        self.addCleanup(http.server_close)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.shutdown)
        self.port = http.server_port
        self.now = int(time.time())

    def request(self, method, path, body=None, cookie=None, bearer=None):
        headers = {}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        if cookie:
            headers['Cookie'] = cookie
        if bearer:
            headers['Authorization'] = 'Bearer ' + bearer
        client = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            client.request(method, path,
                           json.dumps(body) if body is not None else None,
                           headers)
            response = client.getresponse()
            return (response.status, json.loads(response.read()),
                    response.getheader('Set-Cookie'))
        finally:
            client.close()

    def login(self, email, password):
        status, _, session = self.request(
            'POST', '/api/admin/login', {'email': email, 'password': password})
        self.assertEqual(status, 200)
        return session.split(';')[0]

    def device(self, group=None, pin=True):
        _, device, _ = self.request('POST', '/api/device/register', {})
        with server.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (self.now + 86400, device['code']))
            if group is not None:
                db.execute(
                    "INSERT INTO client_meta(code,group_id,category) "
                    "VALUES (?,?,'monthly')", (device['code'], group))
            if pin:
                parental.action(db, device['code'],
                                {'action': 'setup', 'pin': '1234'}, None,
                                self.now)
        return device

    def test_reset_pin_scope_audit_and_real_state(self):
        admin = self.login('admin@example.test', server.PASSWORD)
        own = self.device(group=1)
        foreign = self.device(group=2)
        direct = self.device()
        with server.connect() as db:
            db.execute("INSERT INTO client_groups(id,name) VALUES "
                       "(1,'Própria'),(2,'Outra')")
            salt = 'a' * 32
            db.execute(
                'INSERT INTO reseller_accounts(group_id,email,salt,'
                'password_hash) VALUES (1,?,?,?)',
                ('seller@example.test', salt,
                 server.reseller_hash('seller-password', salt)))
            # Telas/validade já gravadas do provedor (somente leitura).
            db.execute(
                'INSERT INTO provider_account_devices VALUES (?,?,?,?,?,1,?)',
                (own['code'], 1, 'hash', 2, self.now + 30 * 86400, self.now))
            # Registro de outro grupo não vaza para a ficha deste cliente.
            db.execute(
                'INSERT INTO provider_account_devices VALUES (?,?,?,?,?,1,?)',
                (foreign['code'], 1, 'hash', 5, self.now + 86400, self.now))
        seller = self.login('seller@example.test', 'seller-password')

        # Estado real do PIN + telas/provedor na lista do painel.
        rows = {r['code']: r for r in
                self.request('GET', '/api/admin/devices', cookie=admin)[1]}
        self.assertTrue(rows[own['code']]['parental_pin_configured'])
        self.assertTrue(rows[own['code']]['parental_pin_enabled'])
        self.assertEqual(rows[own['code']]['screens'], 2)
        self.assertEqual(rows[own['code']]['provider_expires'],
                         self.now + 30 * 86400)
        self.assertIsNone(rows[foreign['code']]['screens'])
        self.assertIsNone(rows[foreign['code']]['provider_expires'])
        self.assertIsNone(rows[direct['code']]['screens'])

        # Bootstrap do aparelho também enxerga o estado real.
        boot = self.request(
            'GET', f"/api/device/bootstrap?mac={own['mac']}"
                   '&platform=android_tv&version=2.0.6',
            bearer=own['token'])[1]
        self.assertTrue(boot['parental_pin_enabled'])
        self.assertTrue(boot['parental_pin_configured'])

        action = lambda d: f"/api/admin/devices/{d['mac']}/actions"
        # Sem sessão e revenda estranha: recusado, PIN intacto.
        self.assertEqual(self.request(
            'POST', action(own), {'action': 'reset_pin'})[0], 401)
        self.assertEqual(self.request(
            'POST', action(foreign), {'action': 'reset_pin'},
            cookie=seller)[0], 403)
        # Revenda dona redefine o do próprio cliente.
        status, result, _ = self.request(
            'POST', action(own), {'action': 'reset_pin'}, cookie=seller)
        self.assertEqual(status, 200, result)
        self.assertTrue(result['parental_pin_reset'])
        self.assertFalse(result['parental_pin_configured'])
        self.assertFalse(result['parental_pin_enabled'])
        # Admin redefine cliente direto (sem grupo de revenda).
        status, result, _ = self.request(
            'POST', action(direct), {'action': 'reset_pin'}, cookie=admin)
        self.assertEqual((status, result['parental_pin_reset']), (200, True))

        with server.connect() as db:
            audit = [tuple(r) for r in db.execute(
                'SELECT device,actor,action FROM parental_admin_audit '
                'ORDER BY id')]
            self.assertEqual(audit, [
                (own['code'], 'reseller:1', 'reset_pin'),
                (direct['code'], 'admin:admin@example.test', 'reset_pin')])
            history = [tuple(r) for r in db.execute(
                'SELECT group_id,action FROM reseller_audit '
                "WHERE action LIKE 'PIN parental%'")]
            self.assertEqual(history,
                             [(1, 'PIN parental redefinido: ' + own['code'])])
            self.assertEqual(parental.state(db, foreign['code']),
                             {'configured': True, 'enabled': True})
            # Cliente cria PIN novo depois do reset.
            parental.action(db, own['code'],
                            {'action': 'setup', 'pin': '9876'}, None, self.now)
            self.assertEqual(parental.state(db, own['code']),
                             {'configured': True, 'enabled': True})


class ArtworkTicketContractTests(unittest.TestCase):
    def test_ticket_is_opaque_relative_and_scoped(self):
        now = [1000]
        cache = thumbs.ArtworkThumbs(clock=lambda: now[0])
        scope = ('device-code', 'owner', 'revision-1')
        url = 'https://covers.example.org/posters/filme.png'
        reference = cache.issue(url, scope, credentials=('segredo-do-provedor',))
        # Contrato que o app nativo consome: caminho relativo opaco, sem
        # host, URL da lista nem credencial.
        self.assertRegex(reference,
                         r'^/api/device/artwork-thumb/[A-Za-z0-9_-]{32}$')
        self.assertNotIn('example.org', reference)
        self.assertNotIn('segredo', reference)
        # Mesmo escopo reaproveita; outro aparelho/revisão gera outro ticket.
        self.assertEqual(cache.issue(url, scope), reference)
        self.assertNotEqual(
            cache.issue(url, ('outro', 'owner', 'revision-1')), reference)
        self.assertNotEqual(
            cache.issue(url, ('device-code', 'owner', 'revision-2')),
            reference)
        ticket = reference.removeprefix(thumbs.PREFIX)
        grant = cache.grant(ticket)
        self.assertIsNotNone(grant)
        self.assertEqual(grant[2], scope)
        # Ticket inválido/adulterado e expirado não concedem nada.
        self.assertIsNone(cache.grant('x' * 32))
        self.assertIsNone(cache.grant(ticket + 'x'))
        self.assertIsNone(cache.grant('../' + ticket))
        now[0] += thumbs.TICKET_AGE + 1
        self.assertIsNone(cache.grant(ticket))


class NativeAdminUiTests(unittest.TestCase):
    def test_native_detail_honest_config_pin_and_monitoring(self):
        from playwright.sync_api import expect, sync_playwright
        now = int(time.time())
        native = dict(code='aaaaaaaaaa', name='Cliente nativo',
                      native_mac='02:00:00:00:12:34', platform='android_tv',
                      platform_observed_at=now - 60, app_version='2.0.6',
                      ui_mode='performance',
                      player_config=dict(buffer_mode='high', https_relay=False,
                                         android_player='web'),
                      parental_pin_configured=True, parental_pin_enabled=True,
                      screens=2, provider_expires=now + 30 * 86400,
                      category='monthly', expires=now + 86400 * 15,
                      last_seen_at=now - 60, group_id=2, lists_count=1)
        msx = dict(code='bbbbbbbbbb', name='Cliente MSX',
                   mac='02:BB:BB:BB:BB:BB', platform='msx_lg',
                   platform_observed_at=now - 60, ui_mode='auto',
                   player_config=dict(buffer_mode='balanced',
                                      https_relay=True,
                                      android_player='exoplayer'),
                   parental_pin_configured=False, parental_pin_enabled=False,
                   category='monthly', expires=now + 86400 * 15,
                   last_seen_at=now - 60, group_id=2, lists_count=1)
        calls = []

        def serve(route):
            path = urlsplit(route.request.url).path
            if path == '/admin':
                return route.fulfill(content_type='text/html', body=render())
            data = (route.request.post_data_json
                    if route.request.method == 'POST' else None)
            if data is not None:
                calls.append((path, data))
            if path.endswith('/actions') and data.get('action') == 'reset_pin':
                native['parental_pin_configured'] = False
                native['parental_pin_enabled'] = False
                return route.fulfill(json=dict(ok=True, parental_pin_reset=True))
            if path.endswith('/config'):
                return route.fulfill(json=dict(ok=True))
            if path == '/api/admin/playlists':
                return route.fulfill(json=[])
            return route.fulfill(json={
                '/api/admin/account': dict(role='admin',
                                           email='operator@example.test'),
                '/api/admin/devices': [native, msx],
                '/api/admin/client-groups': [dict(id=2, name='Revenda')],
                '/api/admin/dashboard/summary': dict(credits=7),
                '/api/admin/monitoring': dict(
                    server_time=now, summary=dict(online=1, total=1),
                    items=[dict(name='Cliente nativo', mac=native['native_mac'],
                                platform='android_tv', app_version='2.0.6',
                                online=True, state='playing',
                                content=dict(kind='movie', title='Filme'),
                                watching_seconds=60, started_at=now - 60,
                                last_activity_at=now)]),
                '/api/admin/settings': dict(code='123456', servers=[]),
                '/api/admin/app-notice': dict(message='', target='all',
                                              active=False,
                                              recommended_android_version=None),
            }.get(path, dict(ok=True)))

        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page = browser.new_page(viewport=dict(width=390, height=844),
                                    has_touch=True)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.route('http://whovision.invalid/**', serve)
            page.goto('http://whovision.invalid/admin')
            # Monitoramento exibe plataforma/versão do app nativo.
            expect(page.locator('#monitoringBody')).to_contain_text(
                'Android TV · v2.0.6')
            page.locator('[data-nav=clients]').click()
            page.locator('[data-client="aaaaaaaaaa"] '
                         '[data-client-action=detail]').click()
            expect(page.locator('#detailIdentity')).to_contain_text('2.0.6')
            expect(page.locator('#detailIdentity')).to_contain_text('2 telas')
            expect(page.locator('#detailIdentity')).to_contain_text(
                'Validade da lista (provedor)')
            expect(page.locator('#detailSecurity')).to_contain_text(
                'PIN parental ativo')
            # Configuração que o nativo não consome: rotulada e desativada.
            expect(page.locator('#detailApp')).to_contain_text(
                'não consome modo de interface, buffer, relay HTTPS')
            for selector in ('#detailUiMode', '#detailBufferMode',
                             '#detailAndroidPlayer', '#detailRelayHttps',
                             '#detailAppSave'):
                expect(page.locator(selector)).to_be_disabled()
            # Botão de reset habilitado e funcional.
            page.get_by_role('button', name='Redefinir PIN parental').click()
            modal = page.locator('#operation')
            expect(modal).to_contain_text('criar um novo PIN no aplicativo')
            modal.get_by_role('button', name='Redefinir PIN').click()
            expect(page.locator('#toast')).to_contain_text(
                'PIN parental removido')
            expect(page.locator('#detailSecurity')).to_contain_text(
                'PIN parental não configurado')
            self.assertIn(('/api/admin/devices/aaaaaaaaaa/actions',
                           dict(action='reset_pin')), calls)
            # MSX mantém as opções habilitadas e salva pelo endpoint atual.
            page.locator('#detailBack').click()
            page.locator('[data-client="bbbbbbbbbb"] '
                         '[data-client-action=detail]').click()
            expect(page.locator('#detailApp')).to_contain_text(
                'aplicadas ao cliente web/MSX')
            for selector in ('#detailUiMode', '#detailBufferMode',
                             '#detailAndroidPlayer', '#detailRelayHttps',
                             '#detailAppSave'):
                expect(page.locator(selector)).to_be_enabled()
            page.locator('#detailUiMode').select_option('performance')
            page.locator('#detailBufferMode').select_option('high')
            page.locator('#detailRelayHttps').uncheck()
            page.locator('#detailAppSave').click()
            expect(page.locator('#toast')).to_contain_text(
                'Configuração do aparelho salva')
            self.assertIn(('/api/admin/devices/bbbbbbbbbb/config', dict(
                ui_mode='performance',
                player_config=dict(buffer_mode='high', https_relay=False,
                                   android_player='exoplayer'))), calls)
            # Aviso global mantido nas Configurações do administrador.
            page.locator('[data-nav=settings]').click()
            expect(page.locator('#settingsBody')).to_contain_text(
                'Aviso no aplicativo')
            expect(page.locator('#settingsBody')).to_contain_text(
                'app nativo atual pode não exibir o aviso')
            self.assertTrue(
                page.evaluate('document.documentElement.scrollWidth '
                              '<= innerWidth'))
            self.assertEqual(errors, [])
            browser.close()


if __name__ == '__main__':
    unittest.main()

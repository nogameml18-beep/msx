"""Fatais de segurança/ativação/painel: cada teste reproduz o defeito auditado.

Credenciais aqui são sintéticas (fixture), nunca reais.
"""
import contextlib
import http.client
import io
import json
import sqlite3
import time
import unittest
from unittest.mock import patch

import credits
import server
import test_catalog_api as fixtures
import test_tv_https_relay as relay_fixtures
from admin_v2_page import render as render_admin
from artwork_thumbs import provider_url
from home_curator import valid_art
from provider_registry import base_url, resolve
from tv_media_relay import public_addresses


class SsrfCapaTests(unittest.TestCase):
    def test_porta_arbitraria_em_capa_rejeitada(self):
        for url in ('http://cdn.example.invalid:22/poster.jpg',
                    'http://cdn.example.invalid:2375/poster.jpg',
                    'https://cdn.example.invalid:6379/poster.jpg'):
            self.assertIsNone(provider_url(url), url)
        for url in ('http://cdn.example.invalid/poster.jpg',
                    'http://cdn.example.invalid:8080/poster.jpg',
                    'http://cdn.example.invalid:25461/poster.jpg',
                    'https://cdn.example.invalid:8443/poster.jpg'):
            self.assertIsNotNone(provider_url(url), url)

    def test_nat64_rejeitado_em_todas_as_superficies(self):
        nat64 = '64:ff9b::a9fe:a9fe'  # NAT64 embutindo 169.254.169.254
        self.assertIsNone(provider_url(f'http://[{nat64}]/poster.jpg'))
        self.assertFalse(valid_art(f'https://[{nat64}]/poster.jpg'))
        with self.assertRaises(ValueError):
            base_url(f'http://[{nat64}]:8080')
        with self.assertRaises(ValueError):
            credits.scoped_dns(f'http://[{nat64}]:8080')

        def resolve_nat64(host, port, type=None):
            return [(10, 1, 6, '', (nat64, port, 0, 0))]
        with self.assertRaises(ValueError):
            public_addresses('cdn.example.invalid', 80, resolve=resolve_nat64)

        def resolve_local_nat64(host, port, type=None):
            return [(10, 1, 6, '', ('64:ff9b:1::7f00:1', port, 0, 0))]
        with self.assertRaises(ValueError):
            public_addresses('cdn.example.invalid', 80, resolve=resolve_local_nat64)

    def test_download_catalogo_nat64_rejeitado(self):
        def fake_getaddrinfo(host, port, type=None):
            return [(10, 1, 6, '', ('64:ff9b::7f00:1', port, 0, 0))]
        with patch.object(server.socket, 'getaddrinfo', fake_getaddrinfo):
            with self.assertRaises(ValueError):
                server.download_catalog('http://lista.example.invalid:8080/get.php')


class CredencialDnsTests(unittest.TestCase):
    def test_credencial_so_nos_dns_do_escopo_em_ordem(self):
        # request['urls'] já é o escopo autorizado (DNS ativas da revenda
        # dona do aparelho, ou o único DNS digitado e cadastrado). O login
        # por código tenta essas DNS em ordem e para na que aceita; DNS de
        # outra revenda/estranha nunca entra na lista (ver
        # test_urgente_login.test_code_of_other_reseller_never_receives_credentials).
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            auth = 1 if 'segundo' in url else 0
            yield io.BytesIO(json.dumps(
                {'user_info': {'auth': auth, 'status': 'Active'}}).encode())

        request = {'auth': {'username': 'fixture-user', 'password': 'fixture-pass'},
                   'output': 'm3u8',
                   'urls': ['http://primeiro.example.invalid',
                            'http://segundo.example.invalid',
                            'http://terceiro.example.invalid']}
        source, matched = resolve(request, opener)
        self.assertEqual(matched, 'http://segundo.example.invalid')
        self.assertEqual(len(calls), 2, calls)
        self.assertIn('primeiro.example.invalid', calls[0])
        self.assertIn('segundo.example.invalid', calls[1])


def credits_db():
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE devices(code TEXT PRIMARY KEY,name TEXT NOT NULL DEFAULT '',"
               "expires INTEGER NOT NULL DEFAULT 0,blocked INTEGER NOT NULL DEFAULT 0,"
               "playlist TEXT NOT NULL DEFAULT '[]',seen INTEGER NOT NULL DEFAULT 0)")
    db.execute("CREATE TABLE client_meta(code TEXT PRIMARY KEY,group_id INTEGER,"
               "category TEXT NOT NULL DEFAULT 'unclassified',contact TEXT NOT NULL DEFAULT '',"
               "notes TEXT NOT NULL DEFAULT '',archived INTEGER NOT NULL DEFAULT 0,"
               "was_blocked INTEGER NOT NULL DEFAULT 0)")
    db.execute("CREATE TABLE client_groups(id INTEGER PRIMARY KEY,name TEXT)")
    db.execute("CREATE TABLE claimable_devices(code TEXT PRIMARY KEY)")
    credits.init(db)
    return db


class TrialEReplayTests(unittest.TestCase):
    def test_conversao_trial_preserva_dias_restantes(self):
        db = credits_db()
        now = 1_800_000_000
        db.execute("INSERT INTO devices(code,name,expires) VALUES ('ABCDEF1234','Cliente',?)",
                   (now + 5 * 86400,))
        db.execute("INSERT INTO client_meta(code,category) VALUES ('ABCDEF1234','trial')")
        result = credits.monthly_activate(
            db, {'code': 'ABCDEF1234', 'request_id': 'trial-convert-fatal-01'}, 'admin', now)
        self.assertEqual(result['expires'], now + 35 * 86400)

    def test_replay_entre_rotas_rejeitado(self):
        db = credits_db()
        now = 1_800_000_000
        db.execute("INSERT INTO devices(code,name,expires) VALUES ('ABCDEF1234','Cliente',0)")
        db.execute("INSERT INTO devices(code,name,expires) VALUES ('ABCDEF5678','Outro',0)")
        db.execute("INSERT INTO client_meta(code,category) VALUES ('ABCDEF1234','unclassified')")
        db.execute("INSERT INTO client_meta(code,category) VALUES ('ABCDEF5678','unclassified')")
        credits.trial_activate(db, {'code': 'ABCDEF1234', 'name': 'Cliente',
                                    'request_id': 'cross-route-fatal-0001'}, 'admin', now)
        # Mesmo request_id em outra rota (mensal) não pode executar de novo.
        with self.assertRaises(ValueError):
            credits.monthly_activate(
                db, {'code': 'ABCDEF5678', 'request_id': 'cross-route-fatal-0001'}, 'admin', now)
        # E o inverso: mensal primeiro, trial depois com o mesmo id.
        credits.monthly_activate(
            db, {'code': 'ABCDEF5678', 'request_id': 'cross-route-fatal-0002'}, 'admin', now)
        db.execute("INSERT INTO devices(code,name,expires) VALUES ('ABCDEF9999','Terceiro',0)")
        db.execute("INSERT INTO client_meta(code,category) VALUES ('ABCDEF9999','unclassified')")
        with self.assertRaises(ValueError):
            credits.trial_activate(db, {'code': 'ABCDEF9999', 'name': 'Terceiro',
                                        'request_id': 'cross-route-fatal-0002'}, 'admin', now)
        # Replay legítimo na mesma rota continua idempotente.
        replay = credits.trial_activate(db, {'code': 'ABCDEF1234', 'name': 'Cliente',
                                             'request_id': 'cross-route-fatal-0001'}, 'admin', now)
        self.assertTrue(replay['replayed'])


class PainelUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = render_admin()

    def test_desativar_dns_exige_confirmacao(self):
        self.assertIn('Desativar servidor DNS', self.html)

    def test_sessao_expirada_volta_ao_login(self):
        self.assertIn('showSessionExpired', self.html)
        self.assertIn('Sessão expirada', self.html)

    def test_ativacao_mac_ja_ativo_exige_confirmacao(self):
        self.assertIn('MAC já ativo', self.html)

    def test_voltar_fecha_modal_e_preserva_trabalho(self):
        self.assertIn('closeDialogs', self.html)
        self.assertIn('detailDraft', self.html)

    def test_salvar_cliente_nao_reenvia_grupo(self):
        self.assertNotIn('group_id:d.group_id', self.html)
        self.assertNotIn('category:d.category', self.html)


class IntegracaoFatalTests(unittest.TestCase):
    setUp = fixtures.ApiTests.setUp
    tearDown = fixtures.ApiTests.tearDown
    post = fixtures.ApiTests.post
    FIXED_MAC = '06:D5:D4:BB:50:70'

    def get(self, path, cookie=None):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
        try:
            c.request('GET', path, headers={'Cookie': cookie} if cookie else {})
            r = c.getresponse()
            return r.status, json.loads(r.read())
        finally:
            c.close()

    def admin(self):
        status, _, cookie = self.post('/api/admin/login',
                                      {'email': 'admin@example.invalid',
                                       'password': server.PASSWORD})
        self.assertEqual(status, 200)
        return cookie.split(';')[0]

    def android_open(self):
        origin = 'https://tv.whovision.online'
        server.PUBLIC = origin
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
        try:
            c.request('POST', '/api/android/device/session',
                      body=json.dumps({'action': 'open', 'native_mac': self.FIXED_MAC}),
                      headers={'Content-Type': 'application/json', 'Origin': origin})
            r = c.getresponse()
            return r.status, json.loads(r.read())
        finally:
            c.close()

    def test_android_open_nao_rotaciona_nem_derruba_legitimo(self):
        cookie = self.admin()
        server.CATALOG_V3.opener = fixtures.fake_open
        status, body, _ = self.post('/api/admin/monthly', {
            'action': 'activate', 'plan': 'monthly', 'days': 30, 'category': 'monthly',
            'code': self.FIXED_MAC, 'request_id': 'fatal-android-open-0001',
            'name': 'Android MAC fixo', 'm3u_url': 'https://example.invalid/catalog'}, cookie)
        self.assertEqual(status, 200, body)
        status, first = self.android_open()
        self.assertEqual(status, 200, first)
        # Só com o MAC, de novo: não pode rotacionar nem derrubar o legítimo.
        status, second = self.android_open()
        self.assertEqual(status, 409, second)
        self.assertEqual(second.get('state'), 'session_active')
        self.assertEqual(self.post('/api/device/status', {'token': first['token']})[0], 200)
        # Painel libera novo acesso (force_logout) e aí sim abre de novo.
        status, body, _ = self.post(
            f"/api/admin/devices/{first['code']}/actions", {'action': 'force_logout'}, cookie)
        self.assertEqual(status, 200, body)
        status, third = self.android_open()
        self.assertEqual(status, 200, third)
        self.assertNotEqual(third['token'], first['token'])

    def _delegated(self):
        admin = self.admin()
        status, group, _ = self.post('/api/admin/subresellers', {
            'name': 'FatalReseller', 'email': 'fatal@example.invalid',
            'password': 'fixture-password-123'}, admin)
        self.assertEqual(status, 201, group)
        status, _, cookie = self.post('/api/admin/delegation/start',
                                      {'group_id': group['group_id']}, admin)
        self.assertEqual(status, 200)
        return admin, group['group_id'], cookie.split(';')[0]

    def test_delegado_nao_contorna_configuracoes(self):
        _, group, delegated = self._delegated()
        self.assertEqual(self.get(f'/api/admin/reseller-provider?group_id={group}',
                                  delegated)[0], 403)
        self.assertEqual(self.post('/api/admin/reseller-provider',
                                   {'group_id': group, 'action': 'add',
                                    'url': 'http://dns.example.invalid:8080',
                                    'label': 'X'}, delegated)[0], 403)
        self.assertEqual(self.post('/api/admin/settings',
                                   {'group_id': group, 'action': 'add',
                                    'url': 'http://dns.example.invalid:8080',
                                    'label': 'X'}, delegated)[0], 403)
        self.assertEqual(self.post('/api/admin/provider-test',
                                   {'group_id': group, 'id': 1,
                                    'username': 'fixture', 'password': 'fixture'},
                                   delegated)[0], 403)

    def test_retorno_delegacao_preserva_admin_para_ativacao(self):
        _, _, delegated = self._delegated()
        status, _, cookie = self.post('/api/admin/delegation/return', {}, delegated)
        self.assertEqual(status, 200)
        restored = cookie.split(';')[0]
        status, account = self.get('/api/admin/account', restored)
        self.assertEqual(status, 200)
        self.assertEqual(account['role'], 'admin')
        self.assertEqual(account.get('email'), 'admin@example.invalid')
        # Ativação paga (server_first) após retorno não pode quebrar por
        # identidade admin sem e-mail no commit.
        server.CATALOG_V3.opener = fixtures.fake_open
        status, body, _ = self.post('/api/admin/monthly', {
            'action': 'activate', 'plan': 'monthly', 'days': 30, 'category': 'monthly',
            'code': self.FIXED_MAC, 'request_id': 'fatal-delegation-return-1',
            'name': 'Pos retorno', 'm3u_url': 'https://example.invalid/catalog',
            'server_first': True}, restored)
        self.assertIn(status, (200, 202), body)
        if status == 202:
            self.assertTrue(server.CATALOG_V3.process_one())
            with server.connect() as db:
                row = db.execute('SELECT expires FROM devices WHERE code IN '
                                 '(SELECT device FROM android_device_cloud '
                                 'WHERE native_mac=?)', (self.FIXED_MAC,)).fetchone()
            self.assertGreater(row[0], int(time.time()))

    def test_desativar_unico_dns_ativo_bloqueado(self):
        admin = self.admin()
        status, cfg, _ = self.post('/api/admin/settings',
                                   {'action': 'add', 'url': 'http://dns.example.invalid:8080',
                                    'label': 'Principal'}, admin)
        self.assertEqual(status, 200, cfg)
        server_id = cfg['servers'][0]['id']
        # Simula lista vinculada / origem não verificável: toggle-off deve travar
        # igual a remover/editar.
        with patch.object(server, 'dns_usage',
                          return_value={'counts': {server_id: 3}, 'pending': 0, 'unknown': 0}):
            status, body, _ = self.post('/api/admin/settings',
                                        {'action': 'toggle', 'id': server_id}, admin)
        self.assertEqual(status, 400, body)
        status, cfg = self.get('/api/admin/settings', admin)
        self.assertEqual(status, 200)
        self.assertTrue(cfg['servers'][0]['enabled'])


class RelaySemFlagTests(unittest.TestCase):
    setUp = relay_fixtures.TvHttpsRelayTests.setUp
    start_http = relay_fixtures.TvHttpsRelayTests.start_http
    exchange = relay_fixtures.TvHttpsRelayTests.exchange
    post = relay_fixtures.TvHttpsRelayTests.post
    setup_m3u = relay_fixtures.TvHttpsRelayTests.setup_m3u
    def test_omitir_tv_relay_nao_vaza_credencial(self):
        version, items = self.setup_m3u()
        seq = items[0]['seq']
        for flags in ({}, {'tv_relay': False}, {'tv_relay': False, 'tv_protected': False}):
            status, media = self.post('catalog/play',
                                      {'token': self.token, 'version': version,
                                       'seq': seq, **flags})
            self.assertEqual(status, 200, media)
            self.assertTrue(media['url'].startswith(relay_fixtures.TV_ORIGIN +
                                                     '/api/device/tv-media/'), media)
            self.assertNotIn('media-fixture', json.dumps(media))


if __name__ == '__main__':
    unittest.main()

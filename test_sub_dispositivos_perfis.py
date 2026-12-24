"""Sub-dispositivos (máx. 4, sem crédito) e perfis (máx. 4) WhoVision.

Fixtures 100% sintéticas (.invalid), reaproveitando o cenário do login
novo: cliente principal com lista pronta, alias doctor123/admin123.
"""
import http.client
import json
import time
import unittest

import admin_v2_page
import server
import sub_devices
from test_login_alias_cliente import LoginAliasTests, MAC1, MAC2, MAC3, MAC4, MAC5

MAC6 = '02:11:22:33:44:76'
MAC7 = '02:11:22:33:44:77'


class SubDispositivosTests(LoginAliasTests):
    def bearer(self, path, token, payload):
        con = http.client.HTTPConnection('127.0.0.1', self.http.server_port,
                                         timeout=5)
        try:
            con.request('POST', path, body=json.dumps(payload), headers={
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token,
                'Origin': 'https://tv.whovision.online'})
            res = con.getresponse()
            return res.status, json.loads(res.read() or b'{}')
        finally:
            con.close()

    def setup_cliente_alias(self, screens=1):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 20, 'screens': screens}})
        status, job = self.mac_connect(code, mac=MAC1)
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        cliente = self.bound(MAC1)['code']
        status, data, _ = self.post('/api/admin/login-alias', {
            'action': 'set', 'code': cliente, 'alias': 'doctor123',
            'password': 'admin123', 'mode': 'both', 'enabled': True}, admin)
        self.assertEqual(status, 200, data)
        return admin, group, code, cliente

    def sub_connect(self, code, mac):
        status, data = self.mac_connect(code, username='doctor123',
                                        password='admin123', mac=mac)
        self.assertEqual((status, data.get('state')), (200, 'ready'), data)
        return data

    def test_alias_novo_aparelho_vira_sub_sem_credito_nem_importacao(self):
        admin, group, code, cliente = self.setup_cliente_alias()
        with server.connect() as db:
            devices_before = db.execute(
                'SELECT COUNT(*) FROM devices').fetchone()[0]
            ledger_before = db.execute(
                'SELECT COUNT(*) FROM reseller_credit_ledger').fetchone()[0] \
                if db.execute("SELECT 1 FROM sqlite_master WHERE "
                              "name='reseller_credit_ledger'").fetchone() else 0
        data = self.sub_connect(code, MAC2)
        self.assertEqual(data['code'], cliente)
        self.assertEqual(data['max_sub_devices'], 4)
        self.assertEqual(data['max_profiles'], 4)
        self.assertEqual(data['sub_device']['mac'], MAC2)
        self.assertIsNone(self.bound(MAC2))
        with server.connect() as db:
            self.assertEqual(db.execute(
                'SELECT COUNT(*) FROM devices').fetchone()[0], devices_before)
            self.assertEqual(sub_devices.count_active(db, cliente), 1)
        # Status com token do sub: catálogo/licença do principal, MAC do sub.
        status, st = self.mac_post('/api/device/status',
                                   {'token': data['token'],
                                    'native_mac': MAC2})
        self.assertEqual(status, 200, st)
        self.assertEqual(st['code'], cliente)
        self.assertEqual(st['mac'], MAC2)
        self.assertEqual(st['status'], 'active')
        self.assertIn('sub_device', st)
        # Sub não desvincula a lista do principal: sair revoga só ele.
        status, out = self.mac_post('/api/device/playlists/detach',
                                    {'token': data['token']})
        self.assertEqual(status, 200, out)
        self.assertTrue(out.get('sub_device_revoked'))
        with server.connect() as db:
            self.assertEqual(sub_devices.count_active(db, cliente), 0)
            # Lista do principal intacta (catálogo continua pronto).
            self.assertTrue(server.CATALOG_V3.playlist_rows(cliente))

    def test_limite_quatro_bloquear_revogar_renomear_card(self):
        admin, group, code, cliente = self.setup_cliente_alias()
        subs = [self.sub_connect(code, mac)
                for mac in (MAC2, MAC3, MAC4, MAC5)]
        status, data = self.mac_connect(code, username='doctor123',
                                        password='admin123', mac=MAC6)
        self.assertEqual(status, 403, data)
        self.assertEqual(data.get('state'), 'sub_device_limit')
        # Card do painel: 4 subs, perfis, sem token exposto.
        status, card, _ = self.post('/api/admin/sub-devices',
                                    {'action': 'get', 'code': cliente}, admin)
        self.assertEqual(status, 200, card)
        self.assertEqual(len(card['sub_devices']), 4)
        self.assertEqual(card['max_sub_devices'], 4)
        self.assertEqual(card['max_profiles'], 4)
        self.assertNotIn('tokenhash', json.dumps(card))
        first = card['sub_devices'][0]
        # Renomear + perfil em uso aparecem no card.
        status, card, _ = self.post('/api/admin/sub-devices', {
            'action': 'rename', 'code': cliente, 'sub_id': first['id'],
            'name': 'TV do quarto'}, admin)
        self.assertEqual(status, 200, card)
        self.assertEqual(next(r for r in card['sub_devices'] if r['id']==first['id'])['name'], 'TV do quarto')
        status, prof = self.mac_post('/api/device/sub-device/profile', {
            'token': subs[0]['token'],
            'profile': {'id': 'principal', 'name': 'Principal', 'avatar': 2},
            'platform': 'Android TV', 'app_version': '2.0.6'})
        self.assertEqual(status, 200, prof)
        status, card, _ = self.post('/api/admin/sub-devices',
                                    {'action': 'get', 'code': cliente}, admin)
        row0=next(r for r in card['sub_devices'] if r['mac']==MAC2)
        self.assertEqual(row0['profile']['name'], 'Principal')
        self.assertEqual(row0['platform'], 'Android TV')
        # Bloquear derruba a sessão do sub; desbloquear exige login novo.
        status, card, _ = self.post('/api/admin/sub-devices', {
            'action': 'block', 'code': cliente, 'sub_id': first['id']}, admin)
        self.assertEqual(status, 200, card)
        status, st = self.mac_post('/api/device/status',
                                   {'token': subs[0]['token']})
        self.assertEqual(status, 401, st)
        status, data = self.mac_connect(code, username='doctor123',
                                        password='admin123', mac=MAC2)
        self.assertEqual(status, 403, data)
        self.assertEqual(data.get('state'), 'sub_device_blocked')
        status, card, _ = self.post('/api/admin/sub-devices', {
            'action': 'unblock', 'code': cliente, 'sub_id': first['id']}, admin)
        self.assertEqual(status, 200, card)
        again = self.sub_connect(code, MAC2)
        self.assertEqual(again['sub_device']['id'], first['id'])
        # Revogar libera a vaga para o quinto aparelho.
        status, card, _ = self.post('/api/admin/sub-devices', {
            'action': 'revoke', 'code': cliente, 'sub_id': first['id']}, admin)
        self.assertEqual(status, 200, card)
        self.assertEqual(len(card['sub_devices']), 3)
        self.sub_connect(code, MAC6)

    def test_presenca_por_sub_e_telas_simultaneas(self):
        admin, group, code, cliente = self.setup_cliente_alias(screens=1)
        sub = self.sub_connect(code, MAC2)
        watching = {'watching': True, 'kind': 'live',
                    'title': 'Canal Fixture', 'surface': 'fullscreen',
                    'platform': 'android', 'profile': 'Principal'}
        status, data = self.bearer('/api/presence/watching', sub['token'],
                                   watching)
        self.assertEqual(status, 200, data)
        self.assertEqual(data.get('sub_device_id'), sub['sub_device']['id'])
        # Card mostra online + conteúdo do sub.
        status, card, _ = self.post('/api/admin/sub-devices',
                                    {'action': 'get', 'code': cliente}, admin)
        row = card['sub_devices'][0]
        self.assertTrue(row['online'])
        self.assertEqual(row['watching']['title'], 'Canal Fixture')
        # Segunda tela simultânea com screens=1 é recusada (outro sub).
        other = self.sub_connect(code, MAC3)
        status, data = self.bearer('/api/presence/watching', other['token'], {
            'watching': True, 'kind': 'live', 'title': 'Outro Canal',
            'surface': 'fullscreen', 'platform': 'android'})
        self.assertEqual(status, 403, data)
        self.assertEqual(data.get('error_code'), 'screen_limit')

    def test_perfis_maximo_quatro_e_marcadores_painel(self):
        admin, group, code, cliente = self.setup_cliente_alias()
        page = admin_v2_page.render()
        for marker in ('Sub-dispositivos e perfis', 'subDevicesBody',
                       'bindSubDevices', 'APARELHOS DA FAMÍLIA'):
            self.assertIn(marker, page)
        # Limite de perfis na nuvem: principal implícito + 3 = 4.
        import profile_cloud
        self.assertEqual(profile_cloud.sub_devices.MAX_PROFILES, 4)
        status, card, _ = self.post('/api/admin/sub-devices',
                                    {'action': 'get', 'code': cliente}, admin)
        self.assertEqual(status, 200, card)
        self.assertLessEqual(len(card['profiles']), 4)
        self.assertEqual(card['profiles'][0]['id'], 'principal')


if __name__ == '__main__':
    unittest.main()

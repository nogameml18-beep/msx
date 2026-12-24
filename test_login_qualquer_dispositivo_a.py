"""Frente A: login novo/tradicional em qualquer dispositivo (backend).

Matriz sintética (.invalid): rota por token web/MSX, sub até 4,
revogação por troca do login novo, transferência/exclusão preservando
alias/DNS/hashes, estados reais e migração legada tolerante.
"""
import contextlib
import io
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import credits
import login_alias
import server
import sub_devices
import test_catalog_api as fixture
from test_login_alias_cliente import LoginAliasTests, MAC1, MAC2, MAC3, MAC4, MAC5

MAC6 = '02:11:22:33:44:76'
MAC7 = '02:11:22:33:44:77'
MAC8 = '02:11:22:33:44:78'
CONNECT = '/api/device/provider/connect'


class QualquerDispositivoTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post
    admin = LoginAliasTests.admin
    reseller = LoginAliasTests.reseller
    add_dns = LoginAliasTests.add_dns
    provider_code = LoginAliasTests.provider_code
    accounts_opener = LoginAliasTests.accounts_opener
    mac_post = LoginAliasTests.mac_post
    mac_connect = LoginAliasTests.mac_connect
    bound = LoginAliasTests.bound
    setup_reseller = LoginAliasTests.setup_reseller
    cliente_com_lista = LoginAliasTests.cliente_com_lista
    set_alias = LoginAliasTests.set_alias

    def cliente_alias(self, mode='both'):
        admin, group, code, cliente = self.cliente_com_lista()
        status, data, _ = self.set_alias(admin, cliente, mode=mode)
        self.assertEqual(status, 200, data)
        return admin, group, code, cliente

    def pending_token(self):
        status, device, _ = self.post('/api/device/register', {})
        self.assertEqual(status, 200, device)
        return device

    def token_connect(self, token, provider, username, password, **extra):
        payload = {'token': token, 'provider': provider,
                   'username': username, 'password': password}
        payload.update(extra)
        return self.post(CONNECT, payload)

    def status_of(self, token):
        return self.mac_post('/api/device/status', {'token': token})

    def counts(self):
        with server.connect() as db:
            return (db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],
                    db.execute('SELECT COUNT(*) FROM sub_devices '
                               'WHERE revoked_at IS NULL').fetchone()[0])

    def assert_no_leak(self, data):
        text = json.dumps(data)
        for secret in ('alice', 'fixture', 'good.example.invalid',
                       'admin123', 'tokenhash'):
            self.assertNotIn(secret, text)

    # -- rota por token: tradicional/alias já vinculado vira sub -------
    def test_token_pendente_tradicional_vira_sub_sem_trial_nem_importacao(self):
        admin, group, code, cliente = self.cliente_alias()
        device = self.pending_token()
        devices_before, _ = self.counts()
        status, data, _ = self.token_connect(
            device['token'], code, 'alice', 'fixture')
        self.assertEqual((status, data['state']), (200, 'ready'), data)
        self.assertEqual(data['code'], cliente)
        self.assertIn('sub_device', data)
        # Casca pendente some (sem identidade dupla) e nenhum cliente
        # novo/trial foi criado: dispositivos não aumentam.
        devices_after, subs = self.counts()
        self.assertEqual(devices_after, devices_before - 1)
        self.assertEqual(subs, 1)
        self.assertEqual(self.status_of(device['token'])[0], 401)
        status, st = self.status_of(data['token'])
        self.assertEqual((status, st['status'], st['code']),
                         (200, 'active', cliente), st)
        self.assertIn('sub_device', st)

    def test_token_pendente_alias_vira_sub_e_senha_errada_nao_cria_nada(self):
        admin, group, code, cliente = self.cliente_alias()
        for username, password in (('doctor123', 'errada123'),
                                   ('alice', 'errada123')):
            device = self.pending_token()
            before = self.counts()
            status, data, _ = self.token_connect(
                device['token'], code, username, password)
            self.assertEqual(status, 401, data)
            self.assertEqual(data.get('state'), 'unauthorized', data)
            self.assert_no_leak(data)
            self.assertEqual(self.counts(), before)
            # Casca continua para retry com a senha certa.
            status, st = self.status_of(device['token'])
            self.assertEqual(st['status'], 'pending', st)
        device = self.pending_token()
        status, data, _ = self.token_connect(
            device['token'], code, 'doctor123', 'admin123')
        self.assertEqual((status, data['state'], data['code']),
                         (200, 'ready', cliente), data)
        self.assert_no_leak(data)

    def test_token_ativo_casca_alias_e_tradicional_codigo_errado_recusa(self):
        admin, group, code, cliente = self.cliente_alias()
        other = self.reseller(admin, 'b@example.invalid')
        self.add_dns(admin, 'http://other.example.invalid', other)
        other_code = self.provider_code(other)
        for username, password in (('doctor123', 'admin123'),
                                   ('alice', 'fixture')):
            device = self.pending_token()
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',
                           (int(time.time()) + 86400, device['code']))
                db.execute("INSERT INTO client_meta(code,group_id,category) "
                           "VALUES (?,?,'monthly')", (device['code'], group))
            before = self.counts()
            # Código de outro provedor: não vira sub nem recebe credencial.
            calls_before = len(self.calls)
            status, data, _ = self.token_connect(
                device['token'], other_code, username, password)
            self.assertEqual(status, 403, data)
            self.assertEqual(self.counts(), before)
            self.assertEqual(len(self.calls), calls_before)
            status, data, _ = self.token_connect(
                device['token'], code, username, password)
            self.assertEqual((status, data['state'], data['code']),
                             (200, 'ready', cliente), data)
            self.assertEqual(self.status_of(device['token'])[0], 401)

    def test_sub_nao_nasce_sem_catalogo_principal_pronto(self):
        admin, group, code, cliente = self.cliente_alias()
        server.CATALOG_V3.detach_playlist(cliente)
        device = self.pending_token()
        before = self.counts()
        status, data, _ = self.token_connect(
            device['token'], code, 'doctor123', 'admin123')
        self.assertEqual(status, 409, data)
        self.assertEqual(data.get('state'), 'list_not_ready', data)
        self.assert_no_leak(data)
        # Não ocupou vaga nem destruiu a casca: dá para tentar de novo
        # depois que o painel sincronizar/selecionar a lista.
        self.assertEqual(self.counts(), before)
        server.CATALOG_V3.select_playlist(cliente, cliente)
        status, data, _ = self.token_connect(
            device['token'], code, 'doctor123', 'admin123')
        self.assertEqual((status, data['state']), (200, 'ready'), data)

    def test_limite_quatro_reconexao_sem_vaga_e_quinto_recusado(self):
        admin, group, code, cliente = self.cliente_alias()
        subs = []
        for mac in (MAC2, MAC3, MAC4, MAC5):
            status, data = self.mac_connect(
                code, username='doctor123', password='admin123', mac=mac)
            self.assertEqual((status, data['state']), (200, 'ready'), data)
            subs.append(data)
        device = self.pending_token()
        status, data, _ = self.token_connect(
            device['token'], code, 'doctor123', 'admin123')
        self.assertEqual(status, 403, data)
        self.assertEqual(data.get('state'), 'sub_device_limit', data)
        self.assertIn('4', data['error'])
        self.assertEqual(self.counts()[1], 4)
        # Reconexão de sub existente não consome vaga nova.
        status, data = self.mac_connect(
            code, username='doctor123', password='admin123', mac=MAC2)
        self.assertEqual((status, data['state']), (200, 'ready'), data)
        self.assertEqual(data['sub_device']['id'], subs[0]['sub_device']['id'])
        self.assertEqual(self.counts()[1], 4)
        # Card do painel em ordem de vínculo, com perfil do sub.
        status, prof = self.mac_post('/api/device/sub-device/profile', {
            'token': data['token'],
            'profile': {'id': 'principal', 'name': 'Principal', 'avatar': 1}})
        self.assertEqual(status, 200, prof)
        status, card, _ = self.post('/api/admin/sub-devices',
                                    {'action': 'get', 'code': cliente}, admin)
        self.assertEqual(status, 200, card)
        self.assertEqual([r['mac'] for r in card['sub_devices']],
                         [MAC2, MAC3, MAC4, MAC5])
        self.assertEqual(card['sub_devices'][0]['profile']['name'], 'Principal')
        self.assert_no_leak(card)

    def test_somente_novo_recusa_tradicional_e_mesmo_alias_outro_provedor(self):
        admin, group, code, cliente = self.cliente_alias(mode='alias_only')
        device = self.pending_token()
        before = self.counts()
        status, data, _ = self.token_connect(
            device['token'], code, 'alice', 'fixture')
        self.assertEqual(status, 401, data)
        self.assertEqual(data.get('state'), 'unauthorized', data)
        self.assertEqual(self.counts(), before)
        # Mesmo alias em outro provedor é outro cliente, sem colisão.
        other = self.reseller(admin, 'b@example.invalid')
        self.add_dns(admin, 'http://other.example.invalid', other)
        self.accounts_opener({'alice': {'exp_days': 20, 'screens': 6},
                              'bob': {'exp_days': 20, 'screens': 6}})
        other_code = self.provider_code(other)
        status, job = self.mac_connect(other_code, username='bob', mac=MAC6)
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        outro = self.bound(MAC6)['code']
        status, data, _ = self.set_alias(admin, outro)
        self.assertEqual(status, 200, data)
        status, data = self.mac_connect(
            other_code, username='doctor123', password='admin123', mac=MAC7)
        self.assertEqual((status, data['code']), (200, outro), data)
        status, data = self.mac_connect(
            code, username='doctor123', password='admin123', mac=MAC8)
        self.assertEqual((status, data['code']), (200, cliente), data)

    def test_estados_bloqueado_vencido_inativo_e_provedor_fora(self):
        admin, group, code, cliente = self.cliente_alias()
        # Conta inativa no provedor: estado real, nada criado.
        self.accounts_opener(
            {'alice': {'exp_days': 20, 'screens': 6, 'status': 'Expired'}})
        device = self.pending_token()
        before = self.counts()
        status, data, _ = self.token_connect(
            device['token'], code, 'alice', 'fixture')
        self.assertEqual(status, 403, data)
        self.assertEqual(data.get('state'), 'account_inactive', data)
        self.assertEqual(self.counts(), before)
        # Provedor fora do ar: 503 provider_unavailable, nada criado.
        def down(url):
            raise OSError('synthetic down')
        server.CATALOG_V3.opener = down
        server.CATALOG_V3.direct.opener = down
        status, data, _ = self.token_connect(
            device['token'], code, 'doctor123', 'admin123')
        self.assertEqual(status, 503, data)
        self.assertEqual(data.get('state'), 'provider_unavailable', data)
        self.assert_no_leak(data)
        self.assertEqual(self.counts(), before)
        self.accounts_opener({'alice': {'exp_days': 20, 'screens': 6}})
        # Principal bloqueado: estado blocked (senha do alias conferiu).
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?', (cliente,))
        status, data, _ = self.token_connect(
            device['token'], code, 'doctor123', 'admin123')
        self.assertEqual((status, data.get('state')), (403, 'blocked'), data)
        self.assertEqual(self.counts(), before)
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=0,expires=? WHERE code=?',
                       (int(time.time()) - 10, cliente))
        status, data, _ = self.token_connect(
            device['token'], code, 'doctor123', 'admin123')
        self.assertEqual((status, data.get('state')), (403, 'expired'), data)
        status, data, _ = self.token_connect(
            device['token'], code, 'alice', 'fixture')
        self.assertEqual((status, data.get('state')), (403, 'expired'), data)
        self.assertEqual(self.counts(), before)

    # -- revogação ------------------------------------------------------
    def test_revogacao_troca_desativa_habilita_modo_remove(self):
        admin, group, code, cliente = self.cliente_alias()
        status, sub_alias = self.mac_connect(
            code, username='doctor123', password='admin123', mac=MAC2)
        self.assertEqual(status, 200, sub_alias)
        status, sub_trad = self.mac_connect(code, mac=MAC3)
        self.assertEqual(status, 200, sub_trad)
        status, principal = self.mac_connect(
            code, username='doctor123', password='admin123', mac=MAC1)
        self.assertEqual(status, 200, principal)
        # Trocar a senha do login novo: sessões alias caem, tradicional fica.
        status, data, _ = self.set_alias(admin, cliente, password='nova-senha-1')
        self.assertEqual(status, 200, data)
        self.assertEqual(self.status_of(principal['token'])[0], 401)
        self.assertEqual(self.status_of(sub_alias['token'])[0], 401)
        self.assertEqual(self.status_of(sub_trad['token'])[0], 200)
        status, data = self.mac_connect(
            code, username='doctor123', password='admin123', mac=MAC4)
        self.assertEqual(status, 401, data)
        status, sub_alias = self.mac_connect(
            code, username='doctor123', password='nova-senha-1', mac=MAC2)
        self.assertEqual(status, 200, sub_alias)
        # Desativar: alias cai, tradicional continua e volta a entrar.
        status, data, _ = self.post('/api/admin/login-alias',
                                    {'action': 'disable', 'code': cliente}, admin)
        self.assertEqual(status, 200, data)
        self.assertEqual(self.status_of(sub_alias['token'])[0], 401)
        self.assertEqual(self.status_of(sub_trad['token'])[0], 200)
        status, data = self.mac_connect(
            code, username='doctor123', password='nova-senha-1', mac=MAC4)
        self.assertEqual(status, 401, data)
        # Habilitar não ressuscita o token antigo do alias.
        status, data, _ = self.post('/api/admin/login-alias',
                                    {'action': 'enable', 'code': cliente}, admin)
        self.assertEqual(status, 200, data)
        self.assertEqual(self.status_of(sub_alias['token'])[0], 401)
        status, sub_alias = self.mac_connect(
            code, username='doctor123', password='nova-senha-1', mac=MAC2)
        self.assertEqual(status, 200, sub_alias)
        # Somente-novo: sessão tradicional também cai.
        status, data, _ = self.set_alias(
            admin, cliente, password='', mode='alias_only')
        self.assertEqual(status, 200, data)
        self.assertEqual(self.status_of(sub_trad['token'])[0], 401)
        self.assertEqual(self.status_of(sub_alias['token'])[0], 401)
        status, sub_alias = self.mac_connect(
            code, username='doctor123', password='nova-senha-1', mac=MAC2)
        self.assertEqual(status, 200, sub_alias)
        # Remover: alias cai e o tradicional volta.
        status, data, _ = self.post('/api/admin/login-alias',
                                    {'action': 'remove', 'code': cliente}, admin)
        self.assertEqual(status, 200, data)
        self.assertEqual(self.status_of(sub_alias['token'])[0], 401)
        status, data = self.mac_connect(code, mac=MAC3)
        self.assertEqual((status, data['state']), (200, 'ready'), data)

    # -- transferência --------------------------------------------------
    def test_transferencia_preserva_alias_dns_e_hashes(self):
        admin, group, code, cliente = self.cliente_alias(mode='alias_only')
        dest = self.reseller(admin, 'destino@example.invalid')
        status, data, _ = self.post('/api/admin/clients', {
            'action': 'edit', 'code': cliente, 'group_id': dest}, admin)
        self.assertEqual(status, 200, data)
        with server.connect() as db:
            meta = db.execute('SELECT group_id FROM client_meta WHERE code=?',
                              (cliente,)).fetchone()
            alias = login_alias.get(db, cliente)
            pad = db.execute('SELECT * FROM provider_account_devices '
                             'WHERE device=?', (cliente,)).fetchone()
            dns = [r['url'] for r in db.execute(
                'SELECT url FROM reseller_dns WHERE group_id=? AND enabled=1',
                (dest,))]
        self.assertEqual(meta['group_id'], dest)
        self.assertEqual(alias['group_id'], dest)
        self.assertEqual(alias['real_account_hash'],
                         server.provider_account_hash(dest, 'alice'))
        self.assertEqual(alias['real_username_hash'],
                         server.provider_username_hash('alice'))
        self.assertEqual(pad['group_id'], dest)
        self.assertEqual(pad['account_hash'],
                         server.provider_account_hash(dest, 'alice'))
        self.assertIn('http://good.example.invalid', dns)
        dest_code = self.provider_code(dest)
        # Somente-novo não fura no destino; código antigo não vale mais.
        status, data = self.mac_connect(dest_code, mac=MAC2)
        self.assertEqual(status, 401, data)
        # Código antigo: alias não existe mais naquele escopo (401
        # genérico anti-enumeração), nenhum sub criado.
        status, data = self.mac_connect(
            code, username='doctor123', password='admin123', mac=MAC2)
        self.assertEqual(status, 401, data)
        status, data = self.mac_connect(
            dest_code, username='doctor123', password='admin123', mac=MAC2)
        self.assertEqual((status, data['code']), (200, cliente), data)

    def test_transferencia_colisao_alias_recusa_sem_apagar(self):
        admin, group, code, cliente = self.cliente_alias()
        dest = self.reseller(admin, 'destino@example.invalid')
        self.add_dns(admin, 'http://good.example.invalid', dest)
        self.accounts_opener({'alice': {'exp_days': 20, 'screens': 6},
                              'bob': {'exp_days': 20, 'screens': 6}})
        status, job = self.mac_connect(
            self.provider_code(dest), username='bob', mac=MAC6)
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        outro = self.bound(MAC6)['code']
        status, data, _ = self.set_alias(admin, outro)
        self.assertEqual(status, 200, data)
        status, data, _ = self.post('/api/admin/clients', {
            'action': 'edit', 'code': cliente, 'group_id': dest}, admin)
        self.assertEqual(status, 400, data)
        self.assertIn('login novo', data['error'])
        with server.connect() as db:
            self.assertEqual(db.execute(
                'SELECT group_id FROM client_meta WHERE code=?',
                (cliente,)).fetchone()[0], group)
            self.assertIsNotNone(login_alias.get(db, cliente))
            self.assertIsNotNone(login_alias.get(db, outro))

    def test_transferencia_admin_sobe_dns_para_raiz(self):
        admin, group, code, cliente = self.cliente_alias()
        status, data, _ = self.post('/api/admin/clients', {
            'action': 'edit', 'code': cliente, 'group_id': None}, admin)
        self.assertEqual(status, 200, data)
        root = server.CATALOG_V3.provider.config()
        self.assertIn('http://good.example.invalid',
                      [s['url'] for s in root['servers'] if s['enabled']])
        with server.connect() as db:
            self.assertIsNone(db.execute(
                'SELECT group_id FROM client_meta WHERE code=?',
                (cliente,)).fetchone()[0])
            self.assertEqual(login_alias.get(db, cliente)['group_id'], 0)
        status, data = self.mac_connect(
            root['code'], username='doctor123', password='admin123', mac=MAC2)
        self.assertEqual((status, data['code']), (200, cliente), data)

    def test_excluir_revenda_transfer_admin_preserva_cliente_alias_dns(self):
        admin, group, code, cliente = self.cliente_alias(mode='alias_only')
        status, data, _ = self.post('/api/admin/reseller-delete', {
            'group_id': group, 'mode': 'transfer',
            'confirm_name': 'Revenda r', 'confirm_word': 'EXCLUIR',
            'request_id': 'excluir-frente-a-123456',
            'current_password': server.PASSWORD}, admin)
        self.assertEqual(status, 200, data)
        root = server.CATALOG_V3.provider.config()
        self.assertIn('http://good.example.invalid',
                      [s['url'] for s in root['servers'] if s['enabled']])
        with server.connect() as db:
            self.assertIsNone(db.execute(
                'SELECT group_id FROM client_meta WHERE code=?',
                (cliente,)).fetchone()[0])
            alias = login_alias.get(db, cliente)
            self.assertIsNotNone(alias)
            self.assertEqual(alias['group_id'], 0)
            self.assertEqual(alias['real_account_hash'],
                             server.provider_account_hash(0, 'alice'))
        # Código da revenda excluída não resolve; raiz entra com alias e
        # o tradicional continua recusado (somente-novo preservado).
        status, data = self.mac_connect(
            code, username='doctor123', password='admin123', mac=MAC2)
        self.assertEqual(status, 403, data)
        status, data = self.mac_connect(root['code'], mac=MAC2)
        self.assertEqual(status, 401, data)
        status, data = self.mac_connect(
            root['code'], username='doctor123', password='admin123', mac=MAC2)
        self.assertEqual((status, data['code']), (200, cliente), data)


class ExcluirColisaoUnitTests(unittest.TestCase):
    def test_colisao_alias_destino_nao_apaga_nem_muta(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE client_groups(id INTEGER PRIMARY KEY, name TEXT)')
        db.execute('CREATE TABLE reseller_accounts(id INTEGER PRIMARY KEY,'
                   ' group_id INTEGER UNIQUE, email TEXT, username TEXT,'
                   ' salt TEXT, password_hash TEXT, enabled INTEGER DEFAULT 1,'
                   ' generation INTEGER DEFAULT 1)')
        db.execute('CREATE TABLE client_meta(code TEXT PRIMARY KEY,'
                   ' group_id INTEGER, category TEXT DEFAULT \'monthly\','
                   ' archived INTEGER DEFAULT 0)')
        db.execute('CREATE TABLE devices(code TEXT PRIMARY KEY,'
                   ' name TEXT DEFAULT \'\', expires INTEGER DEFAULT 0,'
                   ' blocked INTEGER DEFAULT 0, seen INTEGER DEFAULT 0)')
        db.executemany('INSERT INTO client_groups VALUES (?,?)',
                       [(1, 'Master'), (2, 'Revenda')])
        db.executemany('INSERT INTO reseller_accounts(group_id,email,username,'
                       'salt,password_hash) VALUES (?,?,?,\'s\',\'h\')',
                       [(1, 'a@example.test', 'master'),
                        (2, 'b@example.test', 'revenda')])
        credits.init(db)
        login_alias.migrate(db)
        sub_devices.migrate(db)
        db.execute('INSERT INTO reseller_parents VALUES (?,?)', (2, 1))
        db.executemany('INSERT INTO devices(code) VALUES (?)',
                       [('AAAAAAAAAA',), ('BBBBBBBBBB',)])
        db.executemany('INSERT INTO client_meta(code,group_id) VALUES (?,?)',
                       [('AAAAAAAAAA', 1), ('BBBBBBBBBB', 2)])
        for code, group in (('AAAAAAAAAA', 1), ('BBBBBBBBBB', 2)):
            db.execute('INSERT INTO client_login_alias(code,group_id,alias,'
                       'alias_norm,salt,password_hash) VALUES (?,?,?,?,?,?)',
                       (code, group, 'cliente1', 'cliente1', 's', 'h'))
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        with self.assertRaises(ValueError) as ctx:
            credits.delete_reseller(
                db, 2, 1,
                {'mode': 'transfer', 'confirm_name': 'Revenda',
                 'confirm_word': 'EXCLUIR',
                 'request_id': 'excluir-colisao-123456'},
                'reseller:1', 200)
        db.rollback()
        self.assertIn('login novo', str(ctx.exception))
        self.assertEqual(db.execute(
            'SELECT COUNT(*) FROM client_login_alias').fetchone()[0], 2)
        self.assertEqual(db.execute(
            'SELECT group_id FROM client_meta WHERE code=?',
            ('BBBBBBBBBB',)).fetchone()[0], 2)
        self.assertIsNotNone(db.execute(
            'SELECT 1 FROM reseller_accounts WHERE group_id=2').fetchone())
        db.close()


class MigracaoLegadoTests(unittest.TestCase):
    def test_boot_tolerante_legado_duplicado_e_sem_colunas_novas(self):
        tmp = tempfile.TemporaryDirectory()
        old_db = server.DB
        try:
            path = Path(tmp.name) / 'legacy.sqlite3'
            db = sqlite3.connect(path)
            db.execute('CREATE TABLE devices(code TEXT PRIMARY KEY,'
                       ' tokenhash TEXT NOT NULL UNIQUE, name TEXT DEFAULT \'\','
                       ' expires INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0,'
                       ' playlist TEXT DEFAULT \'[]\', seen INTEGER DEFAULT 0)')
            db.execute('CREATE TABLE client_meta(code TEXT PRIMARY KEY,'
                       ' group_id INTEGER, category TEXT DEFAULT \'unclassified\','
                       ' contact TEXT DEFAULT \'\', notes TEXT DEFAULT \'\','
                       ' archived INTEGER DEFAULT 0, was_blocked INTEGER DEFAULT 0)')
            db.execute('CREATE TABLE client_login_alias(code TEXT PRIMARY KEY,'
                       ' group_id INTEGER DEFAULT 0, alias TEXT, alias_norm TEXT,'
                       ' salt TEXT, password_hash TEXT, mode TEXT DEFAULT \'both\','
                       ' enabled INTEGER DEFAULT 1,'
                       ' real_account_hash TEXT DEFAULT \'\','
                       ' created_at INTEGER DEFAULT 0, updated_at INTEGER DEFAULT 0,'
                       ' last_used_at INTEGER DEFAULT 0)')
            # Duplicidade legada no mesmo grupo: boot não pode travar.
            for code in ('AAAAAAAAAA', 'BBBBBBBBBB'):
                db.execute('INSERT INTO devices(code,tokenhash,seen) VALUES (?,?,0)',
                           (code, 'hash-' + code))
                db.execute('INSERT INTO client_login_alias VALUES '
                           '(?,0,?,?,?,?,?,1,\'\',0,0,0)',
                           (code, 'cliente1', 'cliente1', 's', 'h', 'both'))
            db.execute('CREATE TABLE sub_devices(id TEXT PRIMARY KEY,'
                       ' parent_code TEXT, mac TEXT, name TEXT DEFAULT \'\','
                       ' platform TEXT, app_version TEXT, tokenhash TEXT UNIQUE,'
                       ' blocked INTEGER DEFAULT 0, revoked_at INTEGER,'
                       ' profile_id TEXT, profile_name TEXT, profile_avatar INTEGER,'
                       ' issued_logout_at INTEGER, created_at INTEGER,'
                       ' last_seen_at INTEGER DEFAULT 0,'
                       ' last_login_at INTEGER DEFAULT 0)')
            for sub_id, parent in (('sub1', 'AAAAAAAAAA'), ('sub2', 'BBBBBBBBBB')):
                db.execute('INSERT INTO sub_devices(id,parent_code,mac,tokenhash,'
                           'created_at) VALUES (?,?,?,?,0)',
                           (sub_id, parent, 'AA:BB:CC:DD:EE:FF', 'th-' + sub_id))
            db.execute('CREATE TABLE provider_account_devices(device TEXT PRIMARY KEY,'
                       ' group_id INTEGER, account_hash TEXT, screens INTEGER,'
                       ' provider_expires INTEGER, self_activated INTEGER DEFAULT 0,'
                       ' updated_at INTEGER DEFAULT 0)')
            db.execute('CREATE TABLE android_provider_claims(job TEXT PRIMARY KEY,'
                       ' device TEXT, playlist TEXT, proof_hash TEXT,'
                       ' expires_at INTEGER)')
            db.commit()
            db.close()
            server.DB = path
            server.init()
            with server.connect() as c:
                cols = {r[1] for r in c.execute('PRAGMA table_info(devices)')}
                self.assertIn('session_auth_kind', cols)
                cols = {r[1] for r in c.execute(
                    'PRAGMA table_info(client_login_alias)')}
                self.assertIn('real_username_hash', cols)
                cols = {r[1] for r in c.execute('PRAGMA table_info(sub_devices)')}
                self.assertIn('auth_kind', cols)
                cols = {r[1] for r in c.execute(
                    'PRAGMA table_info(provider_account_devices)')}
                self.assertIn('username_hash', cols)
                cols = {r[1] for r in c.execute(
                    'PRAGMA table_info(android_provider_claims)')}
                self.assertIn('auth_kind', cols)
                self.assertEqual(c.execute(
                    'SELECT COUNT(*) FROM client_login_alias').fetchone()[0], 2)
                self.assertEqual(c.execute(
                    'SELECT COUNT(*) FROM sub_devices').fetchone()[0], 2)
        finally:
            server.DB = old_db
            tmp.cleanup()


if __name__ == '__main__':
    unittest.main()

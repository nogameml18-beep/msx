"""Login novo opcional por cliente (alias), sem alterar a lista real.

Fixtures 100% sintéticas (.invalid): a lista real é alice/fixture e o
login novo escolhido no painel é doctor123/admin123.
"""
import contextlib
import http.client
import io
import json
import time
import unittest
from urllib.parse import parse_qs, urlsplit

import admin_v2_page
import server
import test_catalog_api as fixture

MAC1 = '02:11:22:33:44:71'
MAC2 = '02:11:22:33:44:72'
MAC3 = '02:11:22:33:44:73'
MAC4 = '02:11:22:33:44:74'
MAC5 = '02:11:22:33:44:75'
CONNECT = '/api/device/provider/connect'
ORIGIN = 'https://tv.whovision.online'


class LoginAliasTests(unittest.TestCase):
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

    def cliente_com_lista(self):
        admin, group, code = self.setup_reseller(
            {'alice': {'exp_days': 20, 'screens': 6}})
        status, job = self.mac_connect(code, mac=MAC1)
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        cliente = self.bound(MAC1)['code']
        return admin, group, code, cliente

    def set_alias(self, admin, cliente, **extra):
        payload = {'action': 'set', 'code': cliente, 'alias': 'doctor123',
                   'password': 'admin123', 'mode': 'both', 'enabled': True}
        payload.update(extra)
        return self.post('/api/admin/login-alias', payload, admin)

    def test_alias_login_both_modes_and_lifecycle(self):
        admin, group, code, cliente = self.cliente_com_lista()

        status, data, _ = self.set_alias(admin, cliente)
        self.assertEqual(status, 200, data)
        self.assertEqual(data['login_alias']['alias'], 'doctor123')
        self.assertNotIn('fixture', json.dumps(data))
        self.assertNotIn('alice', json.dumps(data))
        with server.connect() as db:
            row = db.execute('SELECT * FROM client_login_alias WHERE code=?',
                             (cliente,)).fetchone()
            self.assertNotEqual(row['password_hash'], 'admin123')
            self.assertNotIn('admin123', row['password_hash'])
            audit = db.execute(
                "SELECT action FROM reseller_audit WHERE group_id=? "
                "AND action LIKE 'Login novo%'", (group,)).fetchall()
            self.assertTrue(audit)

        # Aparelho novo entra com o login novo e vira sub-dispositivo do
        # cliente (sem cliente novo, sem crédito, sem reimportar); a
        # lista real é resolvida no servidor e nunca aparece na resposta.
        status, job = self.mac_connect(code, username='doctor123',
                                       password='admin123', mac=MAC2)
        self.assertEqual((status, job['state']), (200, 'ready'), job)
        self.assertEqual(job['code'], cliente)
        self.assertIn('sub_device', job)
        self.assertNotIn('alice', json.dumps(job))
        self.assertNotIn('fixture', json.dumps(job))
        self.assertIsNone(self.bound(MAC2))

        # O próprio aparelho do cliente também entra com o login novo.
        status, session = self.mac_connect(code, username='Doctor123',
                                           password='admin123', mac=MAC1)
        self.assertEqual((status, session['state']), (200, 'ready'), session)

        # Senha do alias errada: mesmo erro genérico, nada criado.
        status, data = self.mac_connect(code, username='doctor123',
                                        password='errada123', mac=MAC3)
        self.assertEqual(status, 401, data)
        self.assertEqual(data.get('error_code'), 'unauthorized')
        self.assertIsNone(self.bound(MAC3))

        # Migração/troca de origem da lista preserva o alias: a resolução
        # lê a origem atual, com o mesmo usuário/senha reais.
        server.CATALOG_V3.enqueue(
            cliente,
            'http://good.example.invalid/get.php?username=alice'
            '&password=fixture&type=m3u_plus&output=m3u8')
        self.assertTrue(server.CATALOG_V3.process_one())
        status, data, _ = self.post(
            '/api/admin/login-alias', {'action': 'get', 'code': cliente}, admin)
        self.assertTrue(data['login_alias']['configured'])
        self.assertEqual(data['login_alias']['alias'], 'doctor123')

        # Único no provedor: outro cliente da mesma revenda não repete.
        self.accounts_opener({'alice': {'exp_days': 20, 'screens': 6},
                              'bob': {'exp_days': 20, 'screens': 2}})
        status, job = self.mac_connect(code, username='bob', mac=MAC5)
        self.assertEqual(status, 202, job)
        self.assertTrue(server.CATALOG_V3.process_one())
        outro = self.bound(MAC5)['code']
        status, data, _ = self.set_alias(admin, outro)
        self.assertEqual(status, 400, data)
        self.assertIn('já está em uso', data['error'])

        # Somente login novo: tradicional recusado com o mesmo erro
        # genérico; senha vazia no painel mantém a senha atual do alias.
        status, data, _ = self.set_alias(admin, cliente, password='',
                                         mode='alias_only')
        self.assertEqual(status, 200, data)
        status, data = self.mac_connect(code, mac=MAC3)
        self.assertEqual(status, 401, data)
        self.assertEqual(data.get('error_code'), 'unauthorized')
        self.assertIsNone(self.bound(MAC3))
        status, job = self.mac_connect(code, username='doctor123',
                                       password='admin123', mac=MAC3)
        self.assertEqual((status, job['state']), (200, 'ready'), job)
        self.assertEqual(job['code'], cliente)

        # Desativar: alias para de entrar e o tradicional volta.
        status, data, _ = self.post(
            '/api/admin/login-alias',
            {'action': 'disable', 'code': cliente}, admin)
        self.assertEqual(status, 200, data)
        self.assertFalse(data['login_alias']['enabled'])
        status, data = self.mac_connect(code, username='doctor123',
                                        password='admin123', mac=MAC4)
        self.assertEqual(status, 401, data)
        self.assertIsNone(self.bound(MAC4))
        # Tradicional volta: mesma conta em aparelho novo vira
        # sub-dispositivo do mesmo cliente, sem importar de novo.
        status, job = self.mac_connect(code, mac=MAC4)
        self.assertEqual((status, job['state']), (200, 'ready'), job)
        self.assertEqual(job['code'], cliente)
        self.assertIsNone(self.bound(MAC4))

        # Remover volta ao estado sem login novo.
        status, data, _ = self.post(
            '/api/admin/login-alias',
            {'action': 'remove', 'code': cliente}, admin)
        self.assertEqual(status, 200, data)
        self.assertFalse(data['login_alias']['configured'])

    def test_bound_alias_reuses_authorized_catalog_without_upstream_probe(self):
        from unittest.mock import patch
        admin,group,code,cliente=self.cliente_com_lista()
        # Select a completed indexed M3U (not the initial direct Xtream list).
        status,job,_=self.post('/api/admin/playlists',{'action':'add','code':cliente,'name':'Indexed fixture',
            'url':'http://good.example.invalid/catalog?username=alice&password=fixture'},admin)
        self.assertEqual(status,202,job);self.assertTrue(server.CATALOG_V3.process_one())
        server.CATALOG_V3.select_playlist(cliente,job['playlist'])
        # Synthetic distinct alias, not external account credentials.
        alias='local-fixture-login';password='fixture-local-password'
        self.assertEqual(self.set_alias(admin,cliente,alias=alias,password=password)[0],200)
        jobs=server.CATALOG_V3
        with server.connect() as db:
            before=tuple(db.execute('SELECT count(*),sum(expires) FROM devices').fetchone())
            account=tuple(db.execute('SELECT * FROM provider_account_devices WHERE device=?',(cliente,)).fetchone())
        selected=jobs.selected_owner(cliente)
        with jobs.store.connect() as db:
            active=jobs._active(db,selected);self.assertEqual(active['mode'],'m3u');revision=active['id']
            imports=db.execute('SELECT count(*) FROM import_jobs').fetchone()[0]
        # Simulate upstream 406 or timeout: the verified local alias on the
        # same main MAC must never attempt that provider probe or reimport.
        with patch.object(server,'provider_probe',side_effect=AssertionError('unexpected provider probe')):
            status,result=self.mac_connect(code,username=alias,password=password,mac=MAC1)
            self.assertEqual((status,result['state']),(200,'ready'))
            self.assertEqual(result['code'],cliente)
        with server.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT count(*),sum(expires) FROM devices').fetchone()),before)
            self.assertEqual(tuple(db.execute('SELECT * FROM provider_account_devices WHERE device=?',(cliente,)).fetchone()),account)
        with jobs.store.connect() as db:
            self.assertEqual(jobs._active(db,selected)['id'],revision)
            self.assertEqual(db.execute('SELECT count(*) FROM import_jobs').fetchone()[0],imports)
        status,info=self.mac_post('/api/device/status',{'token':result['token'],'native_mac':MAC1,'supports_v3':True})
        self.assertEqual(status,200);self.assertEqual(info['revision'],revision)
        # Unverified traditional credentials / forged internal flags cannot
        # use the local alias-only path.
        with patch.object(server,'provider_probe',side_effect=server.ProviderLoginError('unauthorized')):
            status,data=self.mac_post(CONNECT,{'native_mac':MAC1,'provider':code,'username':'not-alias','password':'wrong-fixture','_alias_owner':cliente,'_alias_generation':['forged']})
            self.assertEqual(status,401);self.assertNotIn('token',data)
        # Admin edits between scrypt proof and issuance invalidate the old
        # generation rather than issuing access on stale authentication.
        original=server.resolve_login_alias
        def revoke_after_proof(*args):
            real=original(*args)
            with server.connect() as db:
                server.login_alias.set_enabled(db,cliente,False,int(time.time()))
            return real
        with patch.object(server,'resolve_login_alias',side_effect=revoke_after_proof):
            status,data=self.mac_connect(code,username=alias,password=password,mac=MAC1)
            self.assertEqual(status,401);self.assertNotIn('token',data)

    def test_reserved_local_alias_never_leaks_failed_credentials_to_provider(self):
        from unittest.mock import patch
        admin, group, provider, cliente = self.cliente_com_lista()
        self.assertEqual(self.set_alias(admin, cliente, alias='local-login-fixture',
            password='fixture-local-password')[0], 200)
        # Wrong passwords for a locally reserved username must produce local
        # authorization refusal, even if a provider responds 406 or is down.
        with patch.object(server, 'provider_probe', side_effect=server.ProviderLoginError('provider_unavailable',status=406)) as probe:
            for mac in (MAC1, MAC2):
                status, data = self.mac_connect(provider, username='local-login-fixture',
                    password='fixture-wrong-password', mac=mac)
                self.assertEqual((status, data.get('error_code')), (401, 'unauthorized'))
                self.assertNotIn('token', data)
            self.assertEqual(self.post('/api/admin/login-alias',
                {'action':'disable', 'code':cliente}, admin)[0], 200)
            status, data = self.mac_connect(provider, username='local-login-fixture',
                password='fixture-local-password', mac=MAC1)
            self.assertEqual((status, data.get('error_code')), (401, 'unauthorized'))
            self.assertNotIn('token', data)
            probe.assert_not_called()

    def test_panel_activated_main_alias_reconnects_without_import(self):
        from unittest.mock import patch
        admin = self.admin()
        # Create the account/list in the panel, not through provider login.
        provider = self.add_dns(admin, 'http://good.example.invalid', 0)['code']
        status, result, _ = self.post('/api/admin/update', {
            'action':'activate','code':MAC1,'days':30,'category':'monthly','name':'Fixture panel activation',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'}, admin)
        self.assertEqual(status, 200, result)
        cliente = self.bound(MAC1)['code']
        self.assertEqual(self.set_alias(admin, cliente, alias='local-login-fixture',
            password='fixture-local-password')[0], 200)
        status, first = self.mac_post('/api/android/device/session', {'action':'open', 'native_mac':MAC1})
        self.assertEqual(status, 200, first)
        self.assertEqual(self.mac_post('/api/android/device/session', {'action':'open','native_mac':MAC1})[0], 409)
        with patch.object(server, 'provider_probe', side_effect=AssertionError('unexpected upstream call')) as probe:
            status, second = self.mac_connect(provider, username='local-login-fixture',
                password='fixture-local-password', mac=MAC1)
            self.assertEqual((status, second.get('state')), (200, 'ready'))
            self.assertEqual(second['code'], cliente)
            self.assertNotEqual(first['token'], second['token'])
            probe.assert_not_called()

    def test_panel_list_rejects_unrelated_login_without_provider_probe(self):
        from unittest.mock import patch
        admin = self.admin()
        provider = self.add_dns(admin, 'http://good.example.invalid', 0)['code']
        status, result, _ = self.post('/api/admin/update', {
            'action':'activate','code':MAC1,'days':30,'category':'monthly','name':'Fixture panel activation',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'}, admin)
        self.assertEqual(status, 200, result)
        status, first = self.mac_post('/api/android/device/session', {'action':'open', 'native_mac':MAC1})
        self.assertEqual(status, 200, first)
        # No local alias or provider account record was configured. Even a
        # valid but unrelated provider account cannot claim this catalogue.
        with patch.object(server, 'provider_probe', return_value={'max_connections':2}) as probe:
            for username,password in (('unknown-local-login','fixture-password'),('alice','wrong-fixture')):
                status, result = self.mac_connect(provider,username=username,password=password)
                self.assertEqual((status,result.get('error_code')), (401,'unauthorized'))
                self.assertNotIn('token',result)
            probe.assert_not_called()
        self.assertEqual(self.mac_post('/api/device/status', {'token':first['token'],'native_mac':MAC1})[0],200)
        # Correct original credentials still require normal upstream authorization.
        with patch.object(server,'provider_probe',side_effect=server.ProviderLoginError('provider_unavailable',status=406)) as probe:
            status,result=self.mac_connect(provider)
            self.assertEqual(status,503)
            probe.assert_called_once()
        with patch.object(server,'provider_probe',return_value={'max_connections':2}) as probe:
            status,result=self.mac_connect(provider)
            self.assertEqual((status,result.get('state')),(200,'ready'))
            probe.assert_called_once()

    def test_panel_source_change_during_auth_does_not_rotate_session(self):
        from unittest.mock import patch
        admin = self.admin()
        provider = self.add_dns(admin, 'http://good.example.invalid', 0)['code']
        status, _, _ = self.post('/api/admin/update', {
            'action':'activate','code':MAC1,'days':30,'category':'monthly','name':'Fixture panel activation',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'}, admin)
        self.assertEqual(status,200)
        cliente=self.bound(MAC1)['code']
        status, first=self.mac_post('/api/android/device/session',{'action':'open','native_mac':MAC1})
        self.assertEqual(status,200)
        def change_source(*args):
            server.CATALOG_V3.enqueue(cliente,'http://good.example.invalid/catalog?username=other&password=other-fixture')
            self.assertTrue(server.CATALOG_V3.process_one())
            return {'max_connections':2}
        with patch.object(server,'provider_probe',side_effect=change_source):
            status,result=self.mac_connect(provider)
            self.assertEqual((status,result.get('state')),(409,'list_changed'))
            self.assertNotIn('token',result)
        self.assertEqual(self.mac_post('/api/device/status',{'token':first['token'],'native_mac':MAC1})[0],200)

    def test_panel_reconnection_reissues_session_without_reimport_or_new_client(self):
        from unittest.mock import patch
        admin=self.admin()
        self.add_dns(admin,'http://good.example.invalid',0)
        status, _, _=self.post('/api/admin/update',{'action':'activate','code':MAC1,'days':30,
            'category':'monthly','name':'Fixture panel activation',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'},admin)
        self.assertEqual(status,200)
        cliente=self.bound(MAC1)['code'];expires=self.bound(MAC1)['expires']
        opener={'action':'open','native_mac':MAC1}
        with patch.object(server,'provider_probe',side_effect=AssertionError('unexpected provider call')) as probe:
            status, first=self.mac_post('/api/android/device/session',opener)
            self.assertEqual(status,200)
            before=self.mac_post('/api/device/status',{'token':first['token'],'native_mac':MAC1})[1]
            self.assertEqual(self.mac_post('/api/android/device/session',opener)[0],409)
            reset='/api/admin/devices/'+cliente+'/actions'
            self.assertEqual(self.post(reset,{'action':'force_logout'})[0],401)
            self.assertEqual(self.mac_post('/api/android/device/session',opener)[0],409)
            self.assertEqual(self.post(reset,{'action':'force_logout'},admin)[0],200)
            status, second=self.mac_post('/api/android/device/session',opener)
            self.assertEqual(status,200);self.assertEqual(second['code'],cliente)
            self.assertNotEqual(first['token'],second['token'])
            after=self.mac_post('/api/device/status',{'token':second['token'],'native_mac':MAC1})[1]
            self.assertEqual(after['revision'],before['revision'])
            self.assertEqual(self.mac_post('/api/device/status',{'token':first['token'],'native_mac':MAC1})[0],401)
            self.assertEqual(self.mac_post('/api/android/device/session',opener)[0],409)
            probe.assert_not_called()
        self.assertEqual(self.bound(MAC1)['expires'],expires)
        with server.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM devices').fetchone()[0],1)

    def test_installation_proof_automatic_reopen_without_panel_or_import(self):
        from unittest.mock import patch
        import secrets
        admin=self.admin()
        self.add_dns(admin,'http://good.example.invalid',0)
        status,_,_=self.post('/api/admin/update',{'action':'activate','code':MAC1,'days':30,
            'category':'monthly','name':'Fixture durable device',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'},admin)
        self.assertEqual(status,200)
        client=self.bound(MAC1)['code'];expires=self.bound(MAC1)['expires']
        proof=secrets.token_urlsafe(32)
        endpoint='/api/android/device/session'
        opener={'action':'open','native_mac':MAC1,'installation_proof':proof}
        with patch.object(server,'provider_probe',side_effect=AssertionError('unexpected provider call')) as probe:
            code,first=self.mac_post(endpoint,opener)
            self.assertEqual(code,200)
            before=self.mac_post('/api/device/status',{'token':first['token'],'native_mac':MAC1})[1]
            # MAC alone and an unrelated secret can never rotate this bearer.
            self.assertEqual(self.mac_post(endpoint,{'action':'open','native_mac':MAC1})[0],409)
            self.assertEqual(self.mac_post(endpoint,dict(opener,installation_proof=secrets.token_urlsafe(32)))[0],409)
            # Same installation secret can recover even if previous response was lost.
            for _ in range(2):
                code,restored=self.mac_post(endpoint,opener)
                self.assertEqual(code,200);self.assertEqual(restored['code'],client)
                self.assertNotEqual(restored['token'],first['token'])
                code,after=self.mac_post('/api/device/status',{'token':restored['token'],'native_mac':MAC1})
                self.assertEqual(code,200);self.assertEqual(after['revision'],before['revision'])
                self.assertEqual(self.mac_post('/api/device/status',{'token':first['token'],'native_mac':MAC1})[0],401)
                first=restored
            probe.assert_not_called()
        self.assertEqual(self.bound(MAC1)['expires'],expires)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM devices').fetchone()[0],1)
            # Credential never travels through DB as plaintext.
            self.assertNotIn(proof,str(tuple(db.execute('SELECT * FROM android_native_installation').fetchone())))
            db.execute('UPDATE devices SET tokenhash=? WHERE code=?',(server.digest(secrets.token_urlsafe(32)),client))
            db.execute('UPDATE android_device_cloud SET session_claimed_at=NULL WHERE device=?',(client,))
        # An independent authentication/revocation prevents an old proof resuming
        # even if an older credential flow clears the claimed marker.
        self.assertEqual(self.mac_post(endpoint,opener)[0],409)

    def test_existing_bearer_can_enroll_installation_but_wrong_mac_cannot(self):
        import secrets
        admin=self.admin()
        self.add_dns(admin,'http://good.example.invalid',0)
        status,_,_=self.post('/api/admin/update',{'action':'activate','code':MAC1,'days':30,
            'category':'monthly','name':'Existing fixture',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'},admin)
        self.assertEqual(status,200)
        endpoint='/api/android/device/session'
        code,first=self.mac_post(endpoint,{'action':'open','native_mac':MAC1})
        self.assertEqual(code,200)
        proof=secrets.token_urlsafe(32)
        bind={'action':'bind_installation','native_mac':MAC1,'token':first['token'],'installation_proof':proof}
        self.assertEqual(self.mac_post(endpoint,dict(bind,native_mac=MAC2))[0],401)
        self.assertEqual(self.mac_post(endpoint,dict(bind,token=secrets.token_urlsafe(32)))[0],401)
        self.assertEqual(self.mac_post(endpoint,bind)[0],200)
        opener={'action':'open','native_mac':MAC1,'installation_proof':proof}
        code,next_session=self.mac_post(endpoint,opener)
        self.assertEqual(code,200);self.assertEqual(next_session['code'],first['code'])
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(first['code'],))
        self.assertEqual(self.mac_post(endpoint,opener)[0],403)
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=0,expires=1 WHERE code=?',(first['code'],))
        self.assertEqual(self.mac_post(endpoint,opener)[0],403)

    def test_activation_check_every_five_seconds_is_read_only_and_rechecks_binding(self):
        import secrets
        from unittest.mock import patch
        admin=self.admin()
        self.add_dns(admin,'http://good.example.invalid',0)
        endpoint='/api/android/device/session'
        proof=secrets.token_urlsafe(32)
        check={'action':'check','native_mac':MAC1,'installation_proof':proof}
        self.assertEqual(self.mac_post(endpoint,check)[0],404)
        status,_,_=self.post('/api/admin/update',{'action':'activate','code':MAC1,'days':30,
            'category':'monthly','name':'Poll fixture',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'},admin)
        self.assertEqual(status,200)
        device=self.bound(MAC1)['code']
        def snapshot():
            with server.connect() as db:
                d=db.execute('SELECT tokenhash,expires,seen FROM devices WHERE code=?',(device,)).fetchone()
                c=db.execute('SELECT session_claimed_at FROM android_device_cloud WHERE device=?',(device,)).fetchone()
                return tuple(d)+tuple(c)
        before=snapshot()
        with patch.object(server,'provider_probe',side_effect=AssertionError('no provider calls')), patch.object(server.TV_MEDIA,'release_device',wraps=server.TV_MEDIA.release_device) as release:
            # 12 checks per minute must not consume the six claim attempts or rotate anything.
            for _ in range(12):
                code,result=self.mac_post(endpoint,check)
                self.assertEqual((code,result),(200,{'state':'ready'}))
            self.assertEqual(snapshot(),before)
            release.assert_not_called()
            code,opened=self.mac_post(endpoint,dict(check,action='open'))
            self.assertEqual(code,200);self.assertEqual(opened['code'],device)
            claimed=snapshot()
            self.assertEqual(self.mac_post(endpoint,dict(check,installation_proof=secrets.token_urlsafe(32)))[0],409)
            self.assertEqual(self.mac_post(endpoint,check),(200,{'state':'ready'}))
            self.assertEqual(snapshot(),claimed)
            self.assertEqual(release.call_count,1)
            self.assertEqual(self.mac_post(endpoint,check),(200,{'state':'ready'}))
            self.assertEqual(self.mac_post(endpoint,check)[0],429)
            # Check budget does not affect authorized open and vice versa.
            self.assertEqual(self.mac_post(endpoint,dict(check,action='open'))[0],200)

    def test_native_status_reports_installed_version_before_catalog_ready(self):
        from unittest.mock import patch
        admin=self.admin()
        self.add_dns(admin,'http://good.example.invalid',0)
        status,_,_=self.post('/api/admin/update',{'action':'activate','code':MAC1,'days':30,
            'category':'monthly','name':'Version test',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'},admin)
        self.assertEqual(status,200)
        code,opened=self.mac_post('/api/android/device/session',{'action':'open','native_mac':MAC1})
        self.assertEqual(code,200)
        def version():
            with server.connect() as db:return db.execute('SELECT app_version FROM devices WHERE code=?',(opened['code'],)).fetchone()[0]
        data={'token':opened['token'],'native_mac':MAC1,'platform':'android_mobile','app_version':'2.0.18-native-preview-debug','supports_v3':True,'supports_xtream':True}
        with patch.object(server.CATALOG_V3,'activation_snapshot',return_value=(opened['code'],None,'[]','waiting',0)):
            self.assertEqual(self.mac_post('/api/device/status',data)[0],200)
        self.assertEqual(version(),data['app_version'])
        self.assertEqual(self.mac_post('/api/device/status',dict(data,native_mac=MAC2,app_version='9.9.9'))[0],403)
        self.assertEqual(version(),data['app_version'])
        self.assertEqual(self.mac_post('/api/device/status',dict(data,token='wrong',app_version='9.9.9'))[0],401)
        self.assertEqual(version(),data['app_version'])

    def test_authenticated_startup_refreshes_stale_selected_catalog_once_in_background(self):
        import contextlib,io,os,time
        from unittest.mock import patch
        admin=self.admin()
        self.add_dns(admin,'http://good.example.invalid',0)
        status,_,_=self.post('/api/admin/update',{'action':'activate','code':MAC1,'days':30,
            'category':'monthly','name':'Auto refresh fixture',
            'm3u_url':'http://good.example.invalid/catalog?username=alice&password=fixture'},admin)
        self.assertEqual(status,200)
        code,opened=self.mac_post('/api/android/device/session',{'action':'open','native_mac':MAC1})
        self.assertEqual(code,200)
        catalog=server.CATALOG_V3;owner=opened['code'];original=catalog.store.summary(owner)
        with catalog.store.connect() as db:
            db.execute('UPDATE import_jobs SET updated=1 WHERE owner=?',(owner,))
            db.execute('UPDATE catalog_versions SET created=1 WHERE owner=?',(owner,))
        payload={'token':opened['token'],'native_mac':MAC1,'supports_v3':True,'supports_xtream':True,'auto_refresh':True}
        with patch.dict(os.environ,{'WV_CATALOG_BACKGROUND_REFRESH_SECONDS':'900'}):
            # Immediate status remains the prior published catalogue.
            for _ in range(3):
                status,current=self.mac_post('/api/device/status',payload)
                self.assertEqual(status,200);self.assertEqual(current['revision'],original['version'])
            deadline=time.monotonic()+3
            while catalog._auto_refresh_pending and time.monotonic()<deadline:time.sleep(.01)
            with catalog.store.connect() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM import_jobs WHERE owner=? AND state='queued'",(owner,)).fetchone()[0],1)
            @contextlib.contextmanager
            def defective(_):yield io.BytesIO(b'invalid')
            with patch.object(catalog,'opener',defective):
                self.assertTrue(catalog.process_one())
            self.assertEqual(catalog.store.summary(owner)['version'],original['version'])
            catalog._auto_refresh_recent.clear()
            self.assertEqual(self.mac_post('/api/device/status',payload)[0],200)
            deadline=time.monotonic()+3
            while catalog._auto_refresh_pending and time.monotonic()<deadline:time.sleep(.01)
            with catalog.store.connect() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM import_jobs WHERE owner=? AND state='queued'",(owner,)).fetchone()[0],0)

    def test_alias_validation_and_panel_markers(self):
        admin, group, code, cliente = self.cliente_com_lista()
        for extra, needle in (
                ({'alias': '123456'}, 'inválido'),
                ({'alias': 'alice'}, 'diferente'),
                ({'password': '123'}, 'Senha'),
                ({'mode': 'x'}, 'Modo')):
            status, data, _ = self.set_alias(admin, cliente, **extra)
            self.assertEqual(status, 400, data)
            self.assertIn(needle, data['error'])
        # Sem sessão do painel, nada é exposto.
        status, _data, _ = self.post(
            '/api/admin/login-alias', {'action': 'get', 'code': cliente})
        self.assertEqual(status, 401)
        page = admin_v2_page.render()
        for marker in ('Login do cliente', 'loginAliasBody',
                       'Somente login novo', 'doctor123'):
            self.assertIn(marker, page)


if __name__ == '__main__':
    unittest.main()

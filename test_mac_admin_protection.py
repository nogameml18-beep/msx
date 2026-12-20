"""Device passwords are a second check on authenticated panel writes."""
import json
import os
import sqlite3
import unittest
from urllib.parse import quote

import server
import credits
from catalog_jobs import CatalogJobs
from secure_backup import BackupGate, encrypt_archive, make_archive, restore_backup
import test_admin_multiplatform as fixtures


class MacAdminProtectionTests(unittest.TestCase):
    setUp = fixtures.MultiplatformTests.setUp
    request = fixtures.MultiplatformTests.request
    start_http = fixtures.MultiplatformTests.start_http

    def fixture(self):
        self.start_http()
        code = self.request('POST', '/api/device/register', {})[1]['code']
        with server.connect() as db:
            first = db.execute("INSERT INTO client_groups(name) VALUES ('Owner')").lastrowid
            other = db.execute("INSERT INTO client_groups(name) VALUES ('Other')").lastrowid
            for group, name in [(first, 'owner'), (other, 'other')]:
                salt='a'*32
                db.execute('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)',
                           (group, name+'@example.test', salt, server.reseller_hash('test-reseller-credential',salt)))
            db.execute('INSERT INTO client_meta(code,group_id) VALUES (?,?)', (code,first))
            db.execute('INSERT INTO monthly_access VALUES (?,1)', (first,))
        cookies = []
        for name, password in [('owner','test-reseller-credential'),('other','test-reseller-credential'),
                               ('admin','test-admin-credential')]:
            status, _, cookie = self.request('POST','/api/admin/login',{'email':name+'@example.test','password':password})
            self.assertEqual(status,200)
            cookies.append(cookie.split(';',1)[0])
        return code, *cookies

    def post(self, path, data, cookie, expected):
        status, body, _ = self.request('POST',path,data,cookie=cookie)
        self.assertEqual(status,expected,body)
        return body

    def test_password_guards_in_scope_operations_without_granting_role_scope(self):
        code, owner, other, admin = self.fixture()
        secret = 'Use a separate MAC password!'
        self.post('/api/admin/clients',{'action':'mac_password','code':code,'new_mac_password':secret},owner,200)
        client = {'action':'edit','code':code,'name':'Revised','category':'unclassified','group_id':1}
        for guess in ('', 'wrong password'):
            result=self.post('/api/admin/clients',dict(client,mac_password=guess),admin,403)
            self.assertEqual(result['error_code'],'mac_password_required')
        self.post('/api/admin/clients',dict(client,mac_password=secret),other,403)
        self.post('/api/admin/clients',dict(client,group_id=2,mac_password=secret),owner,403)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT name FROM devices WHERE code=?',(code,)).fetchone()['name'],'')
            self.assertEqual(db.execute('SELECT group_id FROM client_meta WHERE code=?',(code,)).fetchone()['group_id'],1)
        self.post('/api/admin/clients',dict(client,mac_password=secret),admin,200)
        self.post('/api/admin/clients',{'action':'whatsapp','code':code,'customer_whatsapp':'71999999999'},admin,403)
        self.post('/api/admin/clients',{'action':'whatsapp','code':code,'customer_whatsapp':'71999999999','mac_password':secret},admin,200)
        self.post('/api/admin/clients',{'action':'mac_password','code':code,'new_mac_password':'Changed MAC password!'},owner,200)
        self.post('/api/admin/clients',dict(client,mac_password=secret),admin,403)
        self.post('/api/admin/clients',dict(client,mac_password='Changed MAC password!'),admin,200)
        self.post('/api/admin/clients',{'action':'mac_password','code':code,'remove_mac_password':True},owner,200)
        self.post('/api/admin/clients',client,admin,200)

    def test_protection_is_hashed_and_all_mutations_obey_it(self):
        code, owner, _, admin = self.fixture()
        secret = 'Protect only this installation!'
        self.post('/api/admin/clients',{'action':'mac_password','code':code,'new_mac_password':secret},owner,200)
        server.init()
        with server.connect() as db:
            row=dict(db.execute('SELECT * FROM device_mac_passwords WHERE device=?',(code,)).fetchone())
            self.assertNotIn(secret,json.dumps(row))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
        status, body, _ = self.request('GET','/api/admin/devices',cookie=admin)
        self.assertEqual(status,200)
        self.assertTrue(body[0]['mac_password_protected'])
        self.assertNotIn(row['verifier'],json.dumps(body))
        alias='06:D5:D4:BB:50:70'
        with server.connect() as db:
            db.execute('UPDATE android_device_cloud SET native_mac=? WHERE device=?',(alias,code))
        ident=quote(alias)
        self.post('/api/admin/devices/'+ident+'/config',{'ui_mode':'performance'},admin,403)
        self.post('/api/admin/devices/'+ident+'/actions',{'action':'block'},admin,403)
        self.post('/api/admin/update',{'action':'activate','code':code,'category':'monthly','days':30},admin,403)
        self.post('/api/admin/monthly',{'action':'activate','code':code},admin,403)
        self.post('/api/admin/trial',{'code':'06-d5-d4-bb-50-70'},admin,403)
        self.post('/api/admin/clients',{'action':'archive','codes':[code]},admin,403)
        self.post('/api/admin/devices/'+ident+'/config',{'ui_mode':'performance','mac_password':secret},admin,200)
        self.assertEqual(self.request('GET','/api/admin/devices',cookie=admin)[1][0]['mac'],alias)

    def test_rate_limits_password_attempts_and_keeps_titular_access(self):
        code, owner, _, admin = self.fixture()
        secret = 'Only for protecting this MAC'
        self.post('/api/admin/clients',{'action':'mac_password','code':code,'new_mac_password':secret},owner,200)
        for _ in range(6):
            self.post('/api/admin/clients',{'action':'block','code':code,'mac_password':'wrong password'},admin,403)
        self.post('/api/admin/clients',{'action':'block','code':code,'mac_password':secret},admin,429)
        self.post('/api/admin/clients',{'action':'block','code':code},owner,200)

    def test_activation_can_set_protection_and_backup_restore_preserves_it(self):
        code, owner, _, admin = self.fixture()
        secret='Trial protection password!'
        activation={'code':code,'name':'TV','request_id':'protect-test-activation','new_mac_password':secret}
        self.post('/api/admin/trial',activation,owner,200)
        self.post('/api/admin/trial',dict(activation,new_mac_password='Never overwrite on retry'),owner,200)
        with server.connect() as db:
            credits.adjust(db,{'group_id':1,'delta':7,'request_id':'credit-fixture-for-restore','reason':'Crédito de teste'},'admin',125)
            row=tuple(db.execute('SELECT * FROM device_mac_passwords WHERE device=?',(code,)).fetchone())
            client=tuple(db.execute('SELECT code,group_id,category FROM client_meta WHERE code=?',(code,)).fetchone())
        self.post('/api/admin/clients',{'action':'block','code':code,'mac_password':secret},admin,200)
        jobs=CatalogJobs(self.root/'catalog-v3.sqlite3')
        self.addCleanup(jobs.close)
        backup=self.root/'backup.enc'; folder=self.root/'restored'
        recovery='Private fixture backup phrase!'
        with make_archive(self.db,jobs.store.path,BackupGate(),jobs.guard) as archive:
            with backup.open('wb') as out:encrypt_archive(archive,recovery,out)
        restore_backup(backup,recovery,folder)
        with sqlite3.connect(folder/'whovision.sqlite3') as db:
            self.assertEqual(db.execute('SELECT * FROM device_mac_passwords WHERE device=?',(code,)).fetchone(),row)
            self.assertEqual(db.execute('SELECT code,group_id,category FROM client_meta WHERE code=?',(code,)).fetchone(),client)
            self.assertEqual(db.execute('SELECT blocked FROM devices WHERE code=?',(code,)).fetchone(),(1,))
            self.assertEqual(db.execute('SELECT delta,balance_after,reason FROM reseller_credit_ledger WHERE group_id=1').fetchall(),[(7,7,'Crédito de teste')])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM trial_operations').fetchone(),(1,))

    def test_panel_masks_password_and_prompts_before_a_protected_edit(self):
        from playwright.sync_api import expect, sync_playwright
        code, owner, _, admin=self.fixture()
        secret='Protect this TV in the panel!'
        root=f'http://127.0.0.1:{self.port}/'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            for cookie, setting in ((owner,True),(admin,False)):
                context=browser.new_context()
                context.add_cookies([{'name':'wv_session','value':cookie.split('=',1)[1],'url':root}])
                page=context.new_page()
                page.goto(root+'admin')
                expect(page.locator('#app')).to_be_visible()
                page.locator('#nav [data-nav=clients]').click()
                client=page.locator('.client[data-client="'+code+'"]')
                client.locator('[data-client-action=options]').click()
                options=page.locator('#operation')
                if setting:
                    options.get_by_role('button',name='Senha do MAC',exact=True).click()
                    field=options.locator('#clientMacPassword')
                    expect(field).to_have_attribute('type','password')
                    field.fill(secret)
                    options.get_by_role('button',name='Salvar senha',exact=True).click()
                    expect(page.locator('#toast')).to_have_text('Senha salva.')
                    client.locator('[data-client-action=options]').click()
                    options.get_by_role('button',name='Senha do MAC',exact=True).click()
                    expect(options.get_by_role('button',name='Remover senha',exact=True)).to_be_visible()
                else:
                    options.get_by_role('button',name='Editar nome e WhatsApp',exact=True).click()
                    options.locator('#editName').fill('Novo nome protegido')
                    options.get_by_role('button',name='Salvar cliente',exact=True).click()
                    prompt=page.get_by_role('dialog',name='MAC protegido por senha')
                    expect(prompt).to_be_visible()
                    expect(prompt.get_by_label('Senha do MAC')).to_have_attribute('type','password')
                    prompt.get_by_label('Senha do MAC').fill(secret)
                    prompt.get_by_role('button',name='Confirmar').click()
                    expect(prompt).to_have_count(0)
                    expect(page.get_by_text('Cliente atualizado.',exact=True)).to_be_visible()
                    client.locator('[data-client-action=options]').click()
                    options.get_by_role('button',name='Senha do MAC',exact=True).click()
                    options.get_by_role('button',name='Remover senha',exact=True).click()
                    options.get_by_role('button',name='Remover senha',exact=True).click()
                    expect(prompt).to_be_visible()
                    prompt.get_by_label('Senha do MAC').fill(secret)
                    prompt.get_by_role('button',name='Confirmar').click()
                    expect(prompt).to_have_count(0)
                    expect(page.get_by_text('Senha removida.',exact=True)).to_be_visible()
                    client.locator('[data-client-action=options]').click()
                    options.get_by_role('button',name='Senha do MAC',exact=True).click()
                    expect(options.locator('#removeMacPassword')).to_have_count(0)
                context.close()
            browser.close()
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT name FROM devices WHERE code=?',(code,)).fetchone()['name'],'Novo nome protegido')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM device_mac_passwords').fetchone()[0],0)


if __name__ == '__main__':
    unittest.main()

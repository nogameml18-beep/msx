from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit
import unittest
import sqlite3

import customer_whatsapp as whatsapp


class CustomerWhatsAppTests(unittest.TestCase):
    def test_normalize_valid_and_invalid_numbers(self):
        for supplied in ('(71) 99999-9999', '+55 (71) 99999-9999', '5571999999999'):
            self.assertEqual(whatsapp.normalize(supplied), '5571999999999')
        self.assertEqual(whatsapp.normalize('71 3333-2222'), '557133332222')
        self.assertEqual(whatsapp.normalize('+1 202 555 0123'), '12025550123')
        self.assertEqual(whatsapp.normalize(''), '')
        for supplied in (None, {}, True, '---', '00000000000', 'https://wa.me/5571999999999', '71 99999-9999 ramal 2'):
            with self.subTest(number=supplied), self.assertRaises(ValueError):
                whatsapp.normalize(supplied)

    def test_drafts_use_correct_template_and_encode_customer_name(self):
        now = int(datetime(2026, 12, 20, 12, tzinfo=timezone.utc).timestamp())
        for offset, prefix in ((3, 'vence em 3 dias'), (1, 'vence em breve'), (0.1, 'vence em breve'), (-1, 'venceu em'), (10, 'foi ativado com sucesso')):
            with self.subTest(offset=offset):
                draft = whatsapp.draft('João & Ana', int(now + 86400*offset), False, '5571999999999', now)
                self.assertIn(prefix, draft['message'])
                self.assertIn('Olá João & Ana', draft['message'])
                link = urlsplit(draft['url'])
                self.assertEqual((link.scheme, link.netloc, link.path), ('https', 'wa.me', '/5571999999999'))
                self.assertEqual(parse_qs(link.query), {'text':[draft['message']]})
        self.assertIsNone(whatsapp.draft('Pessoa', 0, False, '', now)['url'])
        self.assertNotIn('foi ativado', whatsapp.draft('Pessoa', now+10000, True, '', now)['message'])

    def test_repeatable_migration_preserves_existing_names_numbers(self):
        for existing in (False, True):
            with self.subTest(existing=existing), sqlite3.connect(':memory:') as db:
                db.execute('CREATE TABLE client_meta(code TEXT PRIMARY KEY, contact TEXT NOT NULL DEFAULT "")')
                if existing:
                    db.execute("INSERT INTO client_meta VALUES ('old', 'contact')")
                whatsapp.migrate(db)
                whatsapp.save(db, 'new', '5571999999999')
                whatsapp.migrate(db)
                self.assertEqual(db.execute('SELECT contact,customer_whatsapp FROM client_meta WHERE code=?',('new',)).fetchone(), ('','5571999999999'))
                if existing:
                    self.assertEqual(db.execute('SELECT contact, customer_whatsapp FROM client_meta WHERE code=?',('old',)).fetchone(), ('contact',''))


class CustomerWhatsAppApiTests(unittest.TestCase):
    def setUp(self):
        import test_catalog_api as fixture
        fixture.ApiTests.setUp(self)

    def tearDown(self):
        import test_catalog_api as fixture
        fixture.ApiTests.tearDown(self)

    def post(self, *args):
        import test_catalog_api as fixture
        return fixture.ApiTests.post(self,*args)

    def login(self, email, password):
        st, _, cookie=self.post('/api/admin/login', {'email':email,'password':password})
        self.assertEqual(st,200)
        return cookie.split(';')[0]

    def get(self, path, cookie=None):
        import http.client
        import json
        conn=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            conn.request('GET', path, headers={'Cookie':cookie} if cookie else {})
            res=conn.getresponse()
            return res.status,json.loads(res.read())
        finally:
            conn.close()

    def test_only_device_owner_can_view_and_change_draft(self):
        import server
        owner=self.login('admin@example.invalid', server.PASSWORD)
        def add_reseller(name):
            email=name.lower().replace(' ','-')+'@example.invalid'
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':email,'password':'fixture-password-123','annual':True},owner)
            self.assertEqual(st,201)
            return g['group_id'],self.login(email,'fixture-password-123')
        group,reseller=add_reseller('WhatsApp A')
        _,other=add_reseller('WhatsApp B')
        d=self.post('/api/device/register',{})[1]
        pin=self.post('/api/device/status',{'token':d['token']})[1]['pairing_pin']
        st,_,_=self.post('/api/admin/clients',{'action':'claim','code':d['code'],'pin':pin,'name':'João & Ana','customer_whatsapp':'(71) 99999-9999'},reseller)
        self.assertEqual(st,200)
        change={'action':'whatsapp','code':d['code'],'customer_whatsapp':'(71) 3333-2222'}
        self.assertEqual(self.post('/api/admin/clients',change)[0],401)
        self.assertEqual(self.post('/api/admin/clients',change,other)[0],403)
        self.assertEqual(self.get('/api/admin/devices',other),(200,[]))
        st,records=self.get('/api/admin/devices',reseller)
        self.assertEqual(st,200)
        self.assertEqual(records[0]['customer_whatsapp'],'5571999999999')
        self.assertEqual(self.post('/api/admin/clients',dict(change,customer_whatsapp='javascript:foo'),reseller)[0],400)
        st,data,_=self.post('/api/admin/clients',change,reseller)
        self.assertEqual(st,200)
        self.assertEqual(data['customer_whatsapp'],'557133332222')
        self.assertEqual(urlsplit(data['whatsapp_draft']['url']).path,'/557133332222')
        self.assertNotIn('customer_whatsapp',self.post('/api/device/status',{'token':d['token']})[1])
        server.init()
        edit={'action':'edit','code':d['code'],'name':'João & Ana','group_id':group,'customer_whatsapp':''}
        self.assertEqual(self.post('/api/admin/clients',edit,reseller)[0],200)
        self.assertEqual(self.get('/api/admin/devices',reseller)[1][0]['customer_whatsapp'],'')

    def test_activation_preserves_m3u_rule_and_trial_without_m3u(self):
        import server
        admin=self.login('admin@example.invalid',server.PASSWORD)
        d=self.post('/api/device/register',{})[1]
        active={'action':'activate','code':d['code'],'name':'Ativação Fixture','category':'monthly','days':30,'customer_whatsapp':'(71) 99999-9999'}
        self.assertEqual(self.post('/api/admin/update',active,admin)[0],400)
        self.assertEqual(self.get('/api/admin/devices',admin)[1][0]['customer_whatsapp'],'')
        response=self.post('/api/admin/update',dict(active,m3u_url='https://example.invalid/catalog'),admin)
        self.assertEqual(response[0],200,response[1])
        data=self.get('/api/admin/devices',admin)[1][0]
        self.assertEqual(data['customer_whatsapp'],'5571999999999')
        self.assertIn('ativado com sucesso',data['whatsapp_draft']['message'])
        trial=self.post('/api/device/register',{})[1]
        response=self.post('/api/admin/trial',{'code':trial['code'],'name':'Teste Fixture','customer_whatsapp':'71 3333-2222','request_id':'fixture-trial-whatsapp'},admin)
        self.assertEqual(response[0],200,response[1])
        data={item['code']:item for item in self.get('/api/admin/devices',admin)[1]}
        self.assertEqual(data[trial['code']]['customer_whatsapp'],'557133332222')

    def test_admin_mobile_message_only_shows_whatsapp_for_registered_number(self):
        import os
        import server
        from playwright.sync_api import expect,sync_playwright
        d=self.post('/api/device/register',{})[1]
        admin=self.login('admin@example.invalid',server.PASSWORD)
        self.assertEqual(self.post('/api/admin/update',dict(action='activate',code=d['code'],name='João & Ana',days=30,m3u_url='https://example.invalid/catalog'),admin)[0],200)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?', (int(__import__('time').time())+3*86400,d['code']))
        origin=f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            context=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,permissions=['clipboard-read','clipboard-write'])
            context.add_cookies([{'name':'wv_session','value':admin.split('=',1)[1],'url':origin}])
            context.route('https://wa.me/**',lambda route:route.fulfill(status=200,body='fixture'))
            page=context.new_page()
            page.goto(origin+'/admin')
            page.locator('#nav [data-nav=clients]').click()
            row=page.locator('.client').filter(has_text='João & Ana')
            expect(row.locator('[data-client-action=options]')).to_have_count(0)
            row.get_by_role('button',name='Mensagem',exact=True).click()
            modal=page.get_by_role('dialog',name='Mensagem do cliente')
            expect(modal).to_be_visible()
            expect(modal.locator('#openWhatsApp')).to_have_count(0)
            modal.get_by_role('button',name='Copiar mensagem').click()
            self.assertIn('vence em 3 dias',page.evaluate('navigator.clipboard.readText()'))
            modal.get_by_role('button',name='Cancelar').click()
            row.get_by_role('button',name='Editar cliente').click()
            expect(page.get_by_role('button',name='Liberar novo acesso Android')).to_have_count(0)
            page.locator('#detailPhone').fill('(71) 99999-9999')
            page.locator('#detailSave').click()
            expect(page.locator('#detailSaveStatus')).to_have_text('Dados salvos.')
            page.locator('#detailBack').click()
            row.get_by_role('button',name='Mensagem',exact=True).click()
            expect(modal.locator('#openWhatsApp svg')).to_be_visible()
            modal.locator('#clientMessageText').fill('Olá João & Ana! Mensagem personalizada.')
            with context.expect_page() as popup_result:
                modal.get_by_role('button',name='Abrir WhatsApp').click()
            popup=popup_result.value
            popup.wait_for_url('https://wa.me/**')
            self.assertEqual(urlsplit(popup.url).path,'/5571999999999')
            self.assertEqual(parse_qs(urlsplit(popup.url).query)['text'][0],'Olá João & Ana! Mensagem personalizada.')
            popup.close()
            browser.close()

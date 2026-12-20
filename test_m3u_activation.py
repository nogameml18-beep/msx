"""Exercise paid activation over local HTTP with the normal V3 store and a fake M3U host."""
import os
import unittest
from urllib.parse import quote

from playwright.sync_api import sync_playwright, expect

import server
import test_catalog_api as fixture


URL='https://example.invalid/catalog?password=fixture-secret'


class ActivationTests(unittest.TestCase):
    post=fixture.ApiTests.post
    tearDown=fixture.ApiTests.tearDown

    def setUp(self):
        fixture.ApiTests.setUp(self)
        self.origin=f'http://127.0.0.1:{self.http.server_port}'
        self.password='reseller-password-123'
        self.admin=self.login('admin@example.invalid',server.PASSWORD)
        self.device=self.post('/api/device/register',{})[1]
        code=self.device['code']
        status,account,_=self.post('/api/admin/subresellers',dict(
            name='Loja',email='reseller@example.invalid',password=self.password,annual=True,monthly=True),self.admin)
        self.assertEqual(status,201)
        group=account['group_id']
        self.assertEqual(self.post('/api/admin/reseller-provider',dict(
            action='add',group_id=group,url='https://example.invalid'),self.admin)[0],200)
        self.assertEqual(self.post('/api/admin/clients',dict(action='edit',code=code,
            group_id=group,name='Teste',category='annual'),self.admin)[0],200)
        self.assertEqual(self.post('/api/admin/credits',dict(action='transfer',group_id=group,
            quantity=2,request_id='fixture-transfer-100',reason='Saldo de teste'),self.admin)[0],200)
        self.seller=self.login('reseller@example.invalid',self.password)
        self.annual=dict(action='annual',group_id=group,code=code,request_id='fixture-annual-100',reason='Licença anual')

    def login(self,email,password):
        status,_,cookie=self.post('/api/admin/login',dict(email=email,password=password))
        self.assertEqual(status,200)
        return cookie.split(';')[0]

    def state(self):
        with server.connect() as db:
            return (server.credits.balance(db,self.annual['group_id']),
                    db.execute('SELECT expires FROM devices WHERE code=?',(self.device['code'],)).fetchone()[0])

    def test_no_debit_on_missing_invalid_or_failed_source(self):
        code=self.device['code']
        for path,data,cookie in [
            ('/api/admin/credits',self.annual,self.seller),
            ('/api/admin/monthly',dict(action='activate',code=code,request_id='fixture-monthly-100'),self.seller),
            ('/api/admin/update',dict(action='activate',code=code,days=365),self.admin),
            ('/api/admin/devices/'+code+'/actions',dict(action='renew',plan='annual',
                request_id='fixture-renew-100',reason='Renovação'),self.seller)]:
            for value in (None,'   ','abc123','ftp://example.invalid','https://','https://example.invalid/bad'):
                with self.subTest(path=path,value=value):
                    payload=dict(data,m3u_url=value) if value is not None else data
                    status,body,_=self.post(path,payload,cookie)
                    self.assertEqual(status,400,body)
                    self.assertIn('M3U',body['error'])
                    self.assertEqual(self.state(),(2,0))
                    self.assertFalse(server.CATALOG_V3.playlist_rows(code))
        self.assertEqual(self.post('/api/admin/credits',dict(self.annual,m3u_url='https://outside.invalid/list'),self.seller)[0],403)
        self.assertEqual(self.state(),(2,0))

    def test_paid_activation_replay_renew_and_rollback(self):
        path='/api/admin/credits'
        code=self.device['code']
        first=dict(self.annual,m3u_url='  '+URL+'  ')
        status,body,_=self.post(path,first,self.seller)
        self.assertEqual(status,200,body)
        expiry=body['expires']
        self.assertEqual(self.state(),(1,expiry))
        version=server.CATALOG_V3.store.summary(code)['version']
        self.assertTrue(self.post(path,first,self.seller)[1]['replayed'])
        self.assertEqual(self.state(),(1,expiry))
        with server.CATALOG_V3.store.connect() as db:
            source=db.execute('SELECT source FROM m3u_refresh_sources WHERE owner=?',(code,)).fetchone()[0]
            self.assertNotIn('fixture-secret',source)
            self.assertEqual(server.CATALOG_V3.vault.open(source,'m3u:'+code+':'+version),URL)
        with sync_playwright() as pw:
            api=pw.request.new_context(base_url=self.origin)
            boot=api.get('/api/device/bootstrap?mac='+quote(self.device['mac']),
                         headers={'Authorization':'Bearer '+self.device['token']}).json()
            self.assertEqual(boot['status'],'active')
            self.assertEqual(boot['playlists'],[dict(id=code,name='Lista principal',count=2,mode='m3u',selected=True)])
            rows=api.get('/api/admin/devices',headers={'Cookie':self.seller}).json()
            self.assertTrue(rows[0]['has_catalog'])
            self.assertNotIn('fixture-secret',str([rows,boot]))
            api.dispose()
        renewal=dict(self.annual,request_id='fixture-annual-101')
        self.assertEqual(self.post(path,renewal,self.seller)[0],200)
        self.assertEqual(self.state(),(0,expiry+365*86400))
        failed=dict(first,request_id='fixture-annual-102',m3u_url=URL+'2')
        self.assertEqual(self.post(path,failed,self.seller)[0],400)
        self.assertEqual(self.state(),(0,expiry+365*86400))
        self.assertEqual(server.CATALOG_V3.store.summary(code)['version'],version)

    def test_frontend_and_monthly_replace(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page()
            page.set_default_timeout(4000)
            errors=[];posts=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
            page.on('dialog',lambda d:d.accept())
            page.goto(self.origin+'/admin')
            page.fill('#email','admin@example.invalid')
            page.fill('#password',server.PASSWORD)
            page.click('#loginForm button')
            page.click('#nav [data-page=activation]')
            page.fill('#activationCode',self.device['mac'])
            field=page.locator('#m3uUrl')
            def invalid(button):
                before=len(posts)
                for value in ('','abc123','ftp://example.invalid/list'):
                    field.fill(value)
                    page.click(button)
                    expect(page.locator('#m3uError')).to_contain_text('M3U')
                    self.assertEqual(len(posts),before)
            invalid('#activateForm button')
            page.goto(self.origin+'/admin/monthly')
            expect(page.locator('#name')).to_have_value('Teste')
            invalid('#activate')
            field.fill(URL)
            page.click('#activate')
            expect(page.locator('#status')).to_contain_text('Licença mensal registrada')
            expect(page.locator('#m3uHint')).to_contain_text('mantida')
            expect(field).to_have_value('')
            wallet,expiry=self.state()
            self.assertEqual(wallet,2)
            old=server.CATALOG_V3.store.summary(self.device['code'])['version']
            page.goto(self.origin+'/admin')
            page.click('#nav [data-page=activation]')
            page.fill('#activationCode',self.device['code'])
            expect(page.locator('#m3uHint')).to_contain_text('mantida')
            field.fill(URL+'2')
            page.click('#activateForm button')
            expect(page.locator('#message')).to_contain_text('sucesso')
            self.assertNotEqual(server.CATALOG_V3.store.summary(self.device['code'])['version'],old)
            self.assertEqual(self.state(),(2,expiry+365*86400))
            self.assertFalse(errors)
            browser.close()

    def test_reseller_annual_form_and_renewal(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport={'width':390,'height':844})
            page.set_default_timeout(4500)
            page.on('dialog',lambda d:d.accept())
            errors=[];requests=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('request',lambda r:requests.append(r.url) if r.method=='POST' else None)
            page.goto(self.origin+'/admin')
            page.fill('#email','reseller@example.invalid')
            page.fill('#password',self.password)
            page.click('#loginForm button')
            expect(page.locator('#app')).to_be_visible()
            page.goto(self.origin+'/admin/credits')
            field=page.locator('#m3uUrl')
            expect(field).to_be_visible()
            before=len(requests)
            for value in ('','abc123','ftp://example.invalid/catalog'):
                field.fill(value)
                page.click('#activate')
                expect(page.locator('#m3uError')).to_contain_text('M3U')
            self.assertEqual(len(requests),before)
            field.fill(URL)
            page.click('#activate')
            expect(page.locator('#status')).to_contain_text('Licença registrada')
            expect(field).to_have_value('')
            expect(page.locator('#m3uHint')).to_contain_text('mantida')
            self.assertFalse(field.evaluate('e=>e.required'))
            version=server.CATALOG_V3.store.summary(self.device['code'])['version']
            balance,expiry=self.state()
            self.assertEqual(balance,1)
            with page.expect_response(lambda r:r.url.endswith('/api/admin/credits') and r.request.method=='POST') as response:
                page.click('#activate')
            self.assertEqual(response.value.status,200)
            self.assertEqual(self.state(),(0,expiry+365*86400))
            self.assertEqual(server.CATALOG_V3.store.summary(self.device['code'])['version'],version)
            self.assertFalse(errors)
            browser.close()

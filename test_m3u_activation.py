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
            group_id=group,name='Teste',category='monthly'),self.admin)[0],200)
        self.assertEqual(self.post('/api/admin/credits',dict(action='transfer',group_id=group,
            quantity=2,request_id='fixture-transfer-100',reason='Saldo de teste'),self.admin)[0],200)
        self.seller=self.login('reseller@example.invalid',self.password)
        self.group=group
        self.monthly=dict(action='activate',code=code,request_id='fixture-monthly-100')

    def login(self,email,password):
        status,_,cookie=self.post('/api/admin/login',dict(email=email,password=password))
        self.assertEqual(status,200)
        return cookie.split(';')[0]

    def state(self):
        with server.connect() as db:
            return (server.credits.balance(db,self.group),
                    db.execute('SELECT expires FROM devices WHERE code=?',(self.device['code'],)).fetchone()[0])

    def test_no_debit_on_missing_invalid_or_failed_source(self):
        code=self.device['code']
        for path,data,cookie in [
            ('/api/admin/monthly',dict(action='activate',code=code,request_id='fixture-monthly-100'),self.seller),
            ('/api/admin/update',dict(action='activate',code=code,days=30),self.admin),
            ('/api/admin/devices/'+code+'/actions',dict(action='renew',plan='monthly',
                request_id='fixture-renew-100',reason='Renovação'),self.seller)]:
            for value in (None,'   ','abc123','ftp://example.invalid','https://','https://example.invalid/bad'):
                with self.subTest(path=path,value=value):
                    payload=dict(data,m3u_url=value) if value is not None else data
                    status,body,_=self.post(path,payload,cookie)
                    self.assertEqual(status,400,body)
                    self.assertIn('M3U',body['error'])
                    self.assertEqual(self.state(),(2,0))
                    self.assertFalse(server.CATALOG_V3.playlist_rows(code))
        self.assertEqual(self.post('/api/admin/monthly',dict(self.monthly,m3u_url='https://outside.invalid/list'),self.seller)[0],403)
        self.assertEqual(self.state(),(2,0))

    def test_paid_activation_replay_renew_and_rollback(self):
        path='/api/admin/monthly'
        code=self.device['code']
        first=dict(self.monthly,m3u_url='  '+URL+'  ')
        status,body,_=self.post(path,first,self.seller)
        self.assertEqual(status,200,body)
        expiry=body['expires']
        self.assertEqual(self.state(),(2,expiry))
        version=server.CATALOG_V3.store.summary(code)['version']
        self.assertTrue(self.post(path,first,self.seller)[1]['replayed'])
        self.assertEqual(self.state(),(2,expiry))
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
        renewal=dict(self.monthly,request_id='fixture-monthly-101')
        self.assertEqual(self.post(path,renewal,self.seller)[0],200)
        self.assertEqual(self.state(),(2,expiry+30*86400))
        failed=dict(first,request_id='fixture-monthly-102',m3u_url='https://example.invalid/bad')
        self.assertEqual(self.post(path,failed,self.seller)[0],400)
        self.assertEqual(self.state(),(2,expiry+30*86400))
        self.assertEqual(server.CATALOG_V3.store.summary(code)['version'],version)

    def test_panel_queues_before_provider_and_commits_only_valid_catalog(self):
        from unittest.mock import patch
        code=self.device['code']; jobs=server.CATALOG_V3; path='/api/admin/monthly'
        payload=dict(self.monthly,m3u_url=URL,server_first=True,name='Assíncrona')
        with patch.object(jobs,'opener',side_effect=AssertionError('network before returning 202')):
            status,body,_=self.post(path,payload,self.seller)
        self.assertEqual(status,202,body)
        job=body['catalog_sync']
        self.assertEqual((job['state'],job['playlist']),('queued',code))
        self.assertNotIn('expires',body)
        self.assertNotIn('fixture-secret',str(body))
        self.assertEqual(self.state(),(2,0))
        self.assertEqual(self.post(path,payload,self.seller)[:2],(202,body))
        self.assertEqual(self.post(path,dict(payload,name='Outro cliente'),self.seller)[0],400)
        self.assertEqual(self.post(path,dict(payload,request_id='async-duplicate-m3u'),self.seller)[0],400)
        with jobs.store.connect() as db:
            source=db.execute('SELECT payload FROM catalog_activation_intents WHERE job=?',(job['id'],)).fetchone()[0]
            self.assertNotIn('fixture-secret',source)
        self.assertTrue(jobs.process_one())
        ready=jobs.status(code,job['id'])
        self.assertEqual(ready['state'],'ready',ready)
        self.assertEqual(jobs.store.summary(code)['count'],2)
        expiry=self.state()[1]
        self.assertGreater(expiry,0)
        self.assertEqual(self.post(path,payload,self.seller)[1]['expires'],expiry)
        old=jobs.store.summary(code)['version']
        failed=dict(payload,request_id='async-failed-content',m3u_url='https://example.invalid/bad')
        status,body,_=self.post(path,failed,self.seller)
        self.assertEqual(status,202,body)
        self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.status(code,body['catalog_sync']['id'])['state'],'failed')
        self.assertEqual(self.state(),(2,expiry))
        self.assertEqual(jobs.store.summary(code)['version'],old)

    def test_queued_activation_is_revoked_by_removal_or_ownership_change(self):
        code=self.device['code']; jobs=server.CATALOG_V3; path='/api/admin/monthly'
        payload=dict(self.monthly,m3u_url=URL,server_first=True)
        response=self.post(path,payload,self.seller)
        self.assertEqual(response[0],202,response[1])
        removed=response[1]['catalog_sync']['id']
        self.assertEqual(self.post('/api/admin/playlists',dict(action='remove',code=code,playlist=code),self.admin)[0],200)
        self.assertIsNone(jobs.status(code,removed))
        self.assertFalse(jobs.process_one())
        self.assertEqual(self.post(path,payload,self.seller)[0],400)
        new_response=self.post(path,dict(payload,request_id='async-test-owner-change'),self.seller)
        self.assertEqual(new_response[0],202,new_response[1])
        with server.connect() as db:db.execute('UPDATE client_meta SET group_id=NULL WHERE code=?',(code,))
        self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.status(code,new_response[1]['catalog_sync']['id'])['state'],'failed')
        self.assertEqual(self.state(),(2,0))
        self.assertTrue(jobs.primary_removed(code))
        self.assertFalse(jobs.store.summary(code)['version'])

    def test_replacing_pending_monthly_source_never_charges_old_intent(self):
        jobs=server.CATALOG_V3;code=self.device['code'];path='/api/admin/monthly'
        first=dict(self.monthly,request_id='replace-pending-source-a',m3u_url=URL,server_first=True)
        status,a,_=self.post(path,first,self.seller);self.assertEqual(status,202,a)
        second=dict(first,request_id='replace-pending-source-b',m3u_url=URL.replace('fixture-secret','fixture-other'))
        status,b,_=self.post(path,second,self.seller);self.assertEqual(status,202,b)
        self.assertNotEqual(a['catalog_sync']['id'],b['catalog_sync']['id'])
        self.assertEqual(self.state(),(2,0))
        old=jobs.status(code,a['catalog_sync']['id'],progress_detail=True)
        self.assertEqual((old['state'],old['error_code']),('failed','superseded'))
        self.assertEqual(self.post(path,first,self.seller)[0],400)
        self.assertTrue(jobs.process_one())
        self.assertTrue(jobs.status(code,b['catalog_sync']['id'],progress_detail=True)['ready'])
        self.assertGreater(self.state()[1],0)
        with server.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM monthly_operations').fetchone()[0],1)

    def test_failed_enqueue_rolls_back_new_mac_and_job(self):
        from unittest.mock import patch
        jobs=server.CATALOG_V3; original=jobs.queue_activation
        def fail(*args,**kwargs):
            original(*args,**kwargs)
            raise ValueError('Falha simulada da fila')
        mac='06:D5:D4:BB:50:70'
        body=dict(action='activate',code=mac,request_id='async-rollback-new-mac',
                  m3u_url=URL,server_first=True)
        with patch.object(jobs,'queue_activation',side_effect=fail):
            self.assertEqual(self.post('/api/admin/monthly',body,self.admin)[0],400)
        with server.connect() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM android_device_cloud WHERE native_mac=?',(mac,)).fetchone())
            self.assertFalse(db.execute('SELECT 1 FROM panel_activation_receipts').fetchone())
            self.assertFalse(db.execute('SELECT 1 FROM monthly_operations').fetchone())
        with jobs.store.connect() as db:self.assertFalse(db.execute('SELECT 1 FROM import_jobs').fetchone())

    def test_frontend_and_monthly_replace(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page()
            page.set_default_timeout(5000)
            errors=[];posts=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
            page.goto(self.origin+'/admin')
            page.fill('#email','admin@example.invalid')
            page.fill('#password',server.PASSWORD)
            page.click('#loginForm button')
            page.click('#nav [data-nav=activate]')
            page.fill('#activationCode',self.device['mac'])
            field=page.locator('#m3uUrl')
            before=len(posts)
            for value in ('','abc123','ftp://example.invalid/list'):
                field.fill(value)
                page.click('#activate')
                self.assertFalse(field.evaluate('e=>e.checkValidity()'))
            self.assertEqual(len(posts),before)
            field.fill(URL)
            page.click('#activate')
            expect(page.locator('#activationStatus')).to_contain_text('Lista enviada')
            expect(field).to_have_value('')
            self.assertTrue(server.CATALOG_V3.process_one())
            wallet,expiry=self.state()
            self.assertEqual(wallet,2)
            old=server.CATALOG_V3.store.summary(self.device['code'])['version']
            page.goto(self.origin+'/admin/monthly?code='+self.device['code'])
            expect(page.locator('#activationCode')).to_have_value(self.device['code'])
            field.fill(URL+'2')
            page.click('#activate')
            expect(page.locator('#activationStatus')).to_contain_text('Lista enviada')
            self.assertTrue(server.CATALOG_V3.process_one())
            self.assertNotEqual(server.CATALOG_V3.store.summary(self.device['code'])['version'],old)
            self.assertEqual(self.state(),(2,expiry+30*86400))
            self.assertFalse(errors)
            browser.close()

    def test_reseller_monthly_form_and_renewal(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport={'width':390,'height':844})
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(self.origin+'/admin')
            page.fill('#email','reseller@example.invalid')
            page.fill('#password',self.password)
            page.click('#loginForm button')
            expect(page.locator('#app')).to_be_visible()
            page.goto(self.origin+'/admin/monthly?code='+self.device['code'])
            page.locator('#m3uUrl').fill(URL)
            page.click('#activate')
            expect(page.locator('#activationStatus')).to_contain_text('Lista enviada')
            expect(page.locator('#m3uUrl')).to_have_value('')
            self.assertTrue(server.CATALOG_V3.process_one())
            expect(page.locator('#activationStatus')).to_contain_text('Ativação registrada')
            revision=server.CATALOG_V3.store.summary(self.device['code'])['version']
            balance,expiry=self.state()
            self.assertEqual(balance,2)
            page.locator('#nav [data-nav=clients]').click()
            page.get_by_role('button',name='Renovar (+30d)').click()
            with page.expect_response(lambda r:r.url.endswith('/actions') and r.request.method=='POST') as response:
                page.get_by_role('button',name='Confirmar renovação').click()
            self.assertEqual(response.value.status,200)
            expect(page.locator('#toast')).to_contain_text('Renovação registrada')
            self.assertEqual(self.state(),(2,expiry+30*86400))
            self.assertEqual(server.CATALOG_V3.store.summary(self.device['code'])['version'],revision)
            self.assertFalse(errors)
            browser.close()

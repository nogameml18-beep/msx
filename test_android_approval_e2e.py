"""Exercise a real HTTPS approval, same-MAC isolation and clean installation."""
import re
import unittest
from urllib.parse import quote

from playwright.sync_api import expect

import server
import test_android_cloud_ui as android_ui


MAC='06:D5:D4:BB:50:70'
APPROVAL='/api/android/device/approval'
ADMIN='/api/admin/android-pairing'


class AndroidApprovalE2E(unittest.TestCase):
    setUp=android_ui.AndroidCloudUiTests.setUp
    tearDown=android_ui.AndroidCloudUiTests.tearDown
    https=android_ui.AndroidCloudUiTests.https
    page=android_ui.AndroidCloudUiTests.page
    home=android_ui.AndroidCloudUiTests.home

    def start_android(self, width=390, height=844):
        page,url=self.page(width,height,native_mac=MAC)
        with page.expect_response(lambda r:r.url.endswith(APPROVAL) and
            r.request.post_data_json.get('action')=='request',timeout=12000) as initial:
            page.goto(url)
        r=initial.value
        self.assertEqual(r.status,200,r.text())
        info=r.json()
        self.assertEqual(info['state'],'pending')
        self.assertNotIn('token',info)
        self.assertNotIn('m3u_url',info)
        expect(page.locator('#wvAndroidEntryMac')).to_have_text('MAC: '+MAC)
        expect(page.locator('#check')).to_have_count(0)
        expect(page.locator('#pairing')).to_have_count(0)
        return page,info['request_id']

    def approve(self,panel,app,not_selected,request_id,reconnect=False):
        if reconnect:
            panel.goto(self.origin+'/admin')
            panel.get_by_role('button',name='Abrir menu').click(timeout=8000)
            panel.locator('#nav [data-page=clients]').click()
            panel.locator('.clientIdentity').filter(has_text='Aparelho de teste').click()
            panel.get_by_role('button',name='Aprovar / Reconectar aparelho',exact=True).click()
        else:
            # Opening from the free trial page does not itself grant a trial.
            panel.goto(self.origin+'/admin/trial')
            panel.locator('#deviceMac').fill(MAC)
            panel.get_by_role('button',name='Aprovar aparelho Android').click()
        dialog=panel.get_by_role('dialog',name='Aprovar / Reconectar aparelho')
        pick=dialog.get_by_role('combobox',name='Pedido da instalação')
        expect(pick.locator('option[value="'+request_id+'"]')).to_have_count(1)
        expect(pick).to_have_value('')
        pick.select_option(request_id)
        check=dialog.get_by_role('checkbox',name=re.compile('Vi a logomarca'))
        allow=dialog.get_by_role('button',name='Aprovar aparelho',exact=True)
        expect(check).to_be_disabled()
        expect(allow).to_be_disabled()
        dialog.get_by_role('button',name='Identificar aparelho',exact=True).click()
        expect(app.locator('#wvAndroidEntry')).to_have_class(re.compile('wv-android-identify'),timeout=12000)
        expect(not_selected.locator('#wvAndroidEntry')).not_to_have_class(re.compile('wv-android-identify'))
        expect(check).to_be_enabled(timeout=10000)
        expect(allow).to_be_disabled()
        check.check()
        with panel.expect_response(lambda r:r.url.endswith(ADMIN) and
            r.request.post_data_json.get('action')=='approve') as confirm:
            allow.click()
        pending=confirm.value
        self.assertEqual(pending.status,200,pending.text())
        self.assertTrue(pending.request.post_data_json['reconnect'] is reconnect)
        self.assertNotIn('token',pending.json())
        dialog.get_by_role('button',name='Fechar').click()
        return pending.json()['code']

    def test_new_and_clean_storage_require_exact_human_approval(self):
        self.https()
        app,id1=self.start_android()
        other,id2=self.start_android(1280,720)
        self.assertNotEqual(id1,id2)
        panel=self.browser.new_page(ignore_https_errors=True,viewport={'width':390,'height':844})
        login=panel.request.post(self.origin+'/api/admin/login',
                                 data={'email':'admin@example.invalid','password':server.PASSWORD})
        self.assertEqual(login.status,200,login.text())

        code=self.approve(panel,app,other,id1)
        expect(app.locator('#catalog')).to_be_hidden()
        active=panel.request.post(self.origin+'/api/admin/update',data={
            'action':'activate','code':MAC,'days':365,'category':'annual',
            'name':'Aparelho de teste','m3u_url':'https://example.invalid/catalog'})
        self.assertEqual(active.status,200,active.text())
        self.home(app)
        old=app.evaluate("localStorage.getItem('wv_device_token')")
        self.assertRegex(old,r'^[A-Za-z0-9_-]{43}$')
        unauthorized=other.request.get(self.origin+'/api/device/bootstrap?mac='+quote(MAC))
        self.assertIn(unauthorized.status,(401,403))
        expect(other.locator('#catalog')).to_be_hidden()

        # A new browser context represents complete erasure of cookies and data.
        clean,id3=self.start_android()
        self.assertNotIn(id3,(id1,id2))
        expect(clean.locator('#catalog')).to_be_hidden()
        expect(app.locator('#catalog')).to_be_visible()
        self.assertEqual(self.approve(panel,clean,other,id3,reconnect=True),code)
        self.home(clean)
        new=clean.evaluate("localStorage.getItem('wv_device_token')")
        self.assertNotEqual(new,old)
        self.assertIn(app.request.get(self.origin+'/api/device/bootstrap?mac='+quote(MAC),
                        headers={'Authorization':'Bearer '+old}).status,(401,403))
        with server.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM devices').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT native_mac FROM android_device_cloud WHERE device=?',
                                       (code,)).fetchone()[0],MAC)

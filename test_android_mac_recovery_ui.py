"""Boot and recovery UX against the Android-only bridge and /tv."""
import json
import re
import unittest

from playwright.sync_api import expect

import test_tv_bootstrap as fixture


class AndroidMacRecoveryUiTests(unittest.TestCase):
    setUp = fixture.TvBootstrapTests.setUp
    tearDown = fixture.TvBootstrapTests.tearDown
    def home(self,page):
        expect(page.locator('#catalog')).to_be_visible()
        expect(page.locator('#activation')).to_be_hidden()
        expect(page.locator('#wvEntryProfiles')).to_have_count(0)

    def open_android(self, native_mac, mobile=False, msx=False, existing=False):
        size = dict(width=390, height=844) if mobile else dict(width=1280, height=720)
        user_agent=('Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/120.0.0.0 Mobile Safari/537.36'
                    if mobile else 'WhoVision Android TV Chrome/120.0.0.0')
        page = self.browser.new_page(user_agent=user_agent,viewport=size,has_touch=mobile)
        page.set_default_timeout(4500)
        if native_mac:
            page.add_init_script('window.WhoVisionNative={getDeviceMac:()=>'+json.dumps(native_mac)+'};')
        if existing:
            key="wv_native_token" if msx else "wv_device_token"
            page.add_init_script('if(!sessionStorage.seeded){localStorage.setItem("'+key+'",'+
                                 json.dumps(self.device['token'])+');sessionStorage.seeded="1";}')
        return page,self.origin+('/tv?from=msx' if msx else '/tv?recover=1' if native_mac and not existing else '/tv')

    def test_android_clean_storage_requires_code_then_restores_existing_tv_or_mobile(self):
        for mobile in (False,True):
            with self.subTest(mobile=mobile):
                page,url=self.open_android('B2:10:20:30:40:50',mobile)
                calls=[]
                reg=[]
                page.route('**/api/device/register',lambda r:(reg.append(r.request.url),r.continue_()))
                def receive(route):
                    payload=route.request.post_data_json
                    calls.append(payload)
                    if payload.get('recovery_code')!='ABCD-EFGH-JKLM-NPQR':
                        route.fulfill(status=401,json={'error':'Verifique o código.'})
                    else:
                        route.fulfill(status=200,json={**self.device,'mac':payload['native_mac']})
                page.route('**/api/android/device/recovery',receive)
                page.goto(url)
                expect(page.locator('#wvAndroidEntryMac')).to_have_text('MAC: B2:10:20:30:40:50')
                self.assertEqual(reg,[])
                code=page.get_by_role('textbox',name='Código de recuperação')
                code.fill('ZZZZ-ZZZZ-ZZZZ-ZZZZ')
                page.get_by_role('button',name='Confirmar recuperação').click()
                expect(page.get_by_role('status').filter(has_text='Verifique o código.')).to_be_visible()
                self.assertIsNone(page.evaluate('localStorage.getItem("wv_device_token")'))
                code.fill('ABCD-EFGH-JKLM-NPQR')
                with page.expect_response('**/api/device/status?*') as status:
                    page.get_by_role('button',name='Confirmar recuperação').click()
                self.assertEqual(status.value.request.post_data_json['token'],self.device['token'])
                self.home(page)
                self.assertEqual(calls[-1]['native_mac'],'B2:10:20:30:40:50')
                self.assertEqual(page.evaluate('localStorage.getItem("wv_android_mac_v1")'),'B2:10:20:30:40:50')
                self.assertEqual(reg,[])
                page.close()

    def test_android_existing_token_generates_offline_code_and_normal_browser_hidden(self):
        page,url=self.open_android('02:10:20:30:40:50',existing=True)
        def receive(route):
            self.assertEqual(route.request.post_data_json,
                             {'action':'prepare','token':self.device['token'],'native_mac':'02:10:20:30:40:50'})
            route.fulfill(status=200,json={'recovery_code':'ABCD-EFGH-JKLM-NPQR','expires_at':4102444800})
        page.route('**/api/android/device/recovery',receive)
        page.goto(url)
        self.home(page)
        page.locator('#settingsShortcut').click()
        page.get_by_role('button',name=re.compile('Código de recuperação Android')).click()
        page.get_by_role('button',name='Gerar código de uso único').click()
        expect(page.get_by_text('ABCD-EFGH-JKLM-NPQR',exact=True)).to_be_visible()
        self.assertFalse(page.evaluate('JSON.stringify(localStorage).includes("ABCD-EFGH-JKLM-NPQR")'))
        page.close()
        for args in ((None,False,False),('02:10:20:30:40:50',False,True),('FF:FF:FF:FF:FF:FF',False,False)):
            with self.subTest(args=args):
                page,url=self.open_android(*args,existing=args[2])
                page.goto(url)
                expect(page.get_by_role('button',name='Recuperar acesso')).to_have_count(0)
                self.assertIsNone(page.evaluate('localStorage.getItem("wv_android_mac_v1")'))
                page.close()

    def test_recovery_round_trip_after_app_data_clear_uses_real_server_and_no_new_registration(self):
        page,url=self.open_android('B2:10:20:30:40:50',existing=True)
        page.goto(url)
        self.home(page)
        page.locator('#settingsShortcut').click()
        page.get_by_role('button',name=re.compile('Código de recuperação Android')).click()
        with page.expect_response('**/api/android/device/recovery') as issued:
            page.get_by_role('button',name='Gerar código de uso único').click()
        self.assertEqual(issued.value.status,200)
        saved_code=issued.value.json()['recovery_code']
        expect(page.get_by_text(saved_code,exact=True)).to_be_visible()
        self.assertFalse(page.evaluate('JSON.stringify(localStorage).includes('+json.dumps(saved_code)+')'))
        page.close()

        # A new WebView context has neither localStorage nor the old token.
        fresh,url=self.open_android('B2:10:20:30:40:50',mobile=True)
        registers=[]
        fresh.route('**/api/device/register',lambda r:(registers.append(r.request.url),r.continue_()))
        fresh.goto(url)
        expect(fresh.locator('#wvAndroidEntryMac')).to_have_text('MAC: B2:10:20:30:40:50')
        self.assertIsNone(fresh.evaluate('localStorage.getItem("wv_device_token")'))
        fresh.get_by_role('textbox',name='Código de recuperação').fill(saved_code)
        with fresh.expect_response('**/api/device/bootstrap?**') as bootstrap:
            fresh.get_by_role('button',name='Confirmar recuperação').click()
        self.assertEqual(bootstrap.value.status,200)
        data=bootstrap.value.json()
        self.assertEqual(data['code'],self.device['code'])
        self.assertEqual(data['ui_mode'],'performance')
        self.assertEqual(data['player_config']['buffer_mode'],'high')
        self.assertTrue(data['playlists'])
        self.home(fresh)
        self.assertEqual(registers,[])
        self.assertNotEqual(fresh.evaluate('localStorage.getItem("wv_device_token")'),self.device['token'])
        fresh.close()

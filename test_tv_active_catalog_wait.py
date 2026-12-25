"""The active-device waiting and provider flows through the APK's /tv route."""
import json
import re
import time
import unittest

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


class ActiveCatalogWaitTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def open_pending(self,width,height,*,provider=False,virtual_clock=False):
        context=self.browser.new_context(viewport={'width':width,'height':height},
                                         device_scale_factor=2,
                                         user_agent='Mozilla/5.0 (Linux; Android 11; TV; wv) Chrome/108.0')
        self.addCleanup(context.close)
        page=context.new_page()
        page.set_default_timeout(7000)
        if virtual_clock:
            page.clock.install()
        device=page.request.post(self.origin+'/api/device/register',data={}).json()
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time())+30*86400,device['code']))
        page.add_init_script("sessionStorage.setItem('wv_opening_animation_20261224','1');localStorage.setItem('wv_device_token',"+json.dumps(device['token'])+");")
        if provider:
            def allow(route):
                response=route.fetch()
                route.fulfill(response=response,json=dict(response.json(),provider_login=True))
            page.route('**/api/device/status?*',allow)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(self.origin+'/tv')
        expect(page.locator('#activation')).to_be_visible()
        return page,device,errors

    def assert_fits(self, page, w, h, *selectors):
        for selector in selectors:
            box = page.locator(selector).bounding_box()
            self.assertIsNotNone(box, selector)
            for coordinate in ('x','y'):
                self.assertGreaterEqual(box[coordinate], -1, selector)
            self.assertLessEqual(box['x'] + box['width'], w+1, selector)
            self.assertLessEqual(box['y'] + box['height'], h+1, selector)
        self.assertLessEqual(page.evaluate('document.documentElement.scrollHeight'), h+1)
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), w+1)

    def test_landscape_buttons_mac_and_waiting_panel_fit_at_high_dpi(self):
        for w,h in ((640,360),(960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(w,h)):
                page,device,errors=self.open_pending(w,h)
                expect(page.locator('body')).to_have_class(re.compile('layout-modern'))
                expect(page.locator('#state')).to_contain_text('Dispositivo pronto.')
                expect(page.locator('#code')).to_have_text(device['mac'])
                expect(page.locator('#check')).to_be_focused()
                self.assert_fits(page,w,h,'.wvActivationBrand','#code','#state','#check')
                expect(page.locator('#catalog')).to_be_hidden()
                self.assertEqual(errors,[])
                page.close()

    def test_manual_verify_and_automatic_poll_show_linked_catalog(self):
        page,device,errors=self.open_pending(960,540,virtual_clock=True)
        check=page.get_by_role('button',name=re.compile('Aguardando ativação|Verificando ativação|Ativado'))
        with page.expect_response('**/api/device/status?*') as active:
            page.keyboard.press('Enter')
        self.assertEqual(active.value.json()['status'],'active')
        expect(check).to_be_focused()

        # Attach via the real catalog job so the underlying TV poll, not a
        # synthetic status, proves readiness and causes the shared Home to open.
        jobs=server.CATALOG_V3
        jobs.enqueue(device['code'],'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
        self.assertTrue(jobs.process_one())
        with page.expect_response('**/api/device/status?*',timeout=10000) as polled:
            # Stop after the next entry poll, before the dialog's intentional
            # seven-second auto-release from the first verified catalog.
            page.clock.run_for(3050)
        self.assertTrue(polled.value.json()['catalog_v3'])
        expect(page.locator('#activation')).to_be_hidden()
        expect(page.locator('#wvEntryProfiles button').first).to_be_focused()
        page.keyboard.press('Enter')
        expect(page.locator('.homeHero')).to_be_visible()
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        page.locator('#topNav [data-nav=home]').focus()
        page.keyboard.press('ArrowRight')
        expect(page.locator('#topNav [data-nav=live]')).to_be_focused()
        self.assert_fits(page,960,540,'.top','#searchShortcut','#settingsShortcut','#profileShortcut')
        self.assertEqual(errors,[])

    def test_authorized_provider_form_fits_and_submits_only_on_login(self):
        for w,h in ((640,360),(960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(w,h)):
                page,device,errors=self.open_pending(w,h,provider=True)
                expect(page.locator('#state')).to_contain_text('Dispositivo pronto.')
                expect(page.locator('#code')).to_have_text(device['mac'])
                form=page.locator('#providerLoginForm')
                expect(form).to_be_visible()
                fields=[form.locator('#connect-'+name) for name in ('provider','username','password')]
                self.assert_fits(page,w,h,'#connect-provider','#connect-username','#connect-password',
                                 '#providerLoginForm button','#check')
                fields[0].focus()
                page.keyboard.press('ArrowDown')
                expect(fields[1]).to_be_focused()
                page.keyboard.press('ArrowDown')
                expect(fields[2]).to_be_focused()
                seen=[]
                def connect(route):
                    seen.append(route.request.post_data_json)
                    route.fulfill(status=401,json={'error':'Provedor de teste recusado'})
                page.route('**/api/device/provider/connect',connect)
                for field,value in zip(fields,('provedor-de-teste','cliente-de-teste','senha-ficticia')):
                    field.fill(value)
                page.keyboard.press('ArrowDown')
                expect(form.get_by_role('button',name='Entrar')).to_be_focused()
                page.keyboard.press('Enter')
                expect(form.get_by_role('status')).to_contain_text('O provedor recusou o usuário ou a senha')
                self.assertEqual(seen,[dict(token=device['token'],provider='provedor-de-teste',
                                            username='cliente-de-teste',password='senha-ficticia')])
                expect(fields[0]).to_have_value('provedor-de-teste')
                expect(fields[1]).to_have_value('cliente-de-teste')
                expect(fields[2]).to_have_value('')
                expect(fields[2]).to_be_focused()
                page.keyboard.press('ArrowDown')
                expect(form.get_by_role('button',name='Tentar novamente')).to_be_focused()
                page.keyboard.press('ArrowDown')
                expect(page.locator('#check')).to_be_focused()
                with page.expect_response('**/api/device/status?*'):
                    page.keyboard.press('Enter')
                self.assertEqual(len(seen),1)
                self.assertEqual(errors,[])
                page.close()

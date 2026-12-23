"""OTA release checks from the real /tv Settings surface."""
import json
import unittest

from playwright.sync_api import expect

from test_android_ota import MANIFEST
import test_tv_home_profile_cache as home_fixture
import test_tv_mobile_portrait as phone_fixture


class AndroidOtaUiTests(unittest.TestCase):
    setUp = home_fixture.HomeTvProfileCacheTests.setUp
    open_page = home_fixture.HomeTvProfileCacheTests.open_page
    phone = phone_fixture.MobilePortraitTests.phone

    def app(self, phone, enabled=True):
        if phone:
            page = self.phone((390, 844))
        else:
            page = self.open_page(user_agent='Mozilla/5.0 Android 9 AFTMM Fire TV Chrome/120.0.0.0')
            page.add_init_script('localStorage.setItem("wv_device_token",'+json.dumps(self.device['token'])+')')
        page.add_init_script("""window.WhoVisionNative={
            getAppVersion:function(){return {versionCode:10,versionName:'1.1.0',selfUpdateEnabled:%s,serverUpdateUi:true}},
            downloadAndInstallUpdate:function(url,sha){window.wvRequestedInstall=[url,sha];return true},
            getPlatform:function(){return '%s'}
        };""" % (json.dumps(enabled), 'android_mobile' if phone else 'android_tv'))
        return page

    def appear(self, page, portrait, suffix=''):
        page.goto(self.origin+'/tv'+suffix)
        expect(page.locator('#catalog')).to_be_visible(timeout=15000)
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        # Automatic prompt is intentionally deferred for the existing manual
        # Settings tests; a separate test exercises startup confirmation.
        prompt=page.get_by_role('dialog',name='Nova versão disponível')
        if page.evaluate("!!window.WhoVisionNative && window.WhoVisionNative.getAppVersion().selfUpdateEnabled") and getattr(self,'expect_auto',False):
            expect(prompt).to_be_visible(timeout=8000)
            prompt.get_by_role('button',name='Agora não').click()
        control=page.locator('#settingsShortcut')
        if portrait:
            control.tap()
        else:
            control.focus()
            page.keyboard.press('Enter')
        expect(page.get_by_role('heading',name='Configurações',exact=True)).to_be_visible()

    def test_install_release_and_progress_on_touch_and_dpad(self):
        for portrait in (True,False):
            with self.subTest(portrait=portrait):
                self.expect_auto=True
                page=self.app(portrait)
                def ota(route):
                    self.assertTrue(route.request.url.endswith('?versionCode=10'))
                    route.fulfill(json=dict(MANIFEST,available=True,updateAvailable=True,
                                       latestVersionCode=11,latestVersionName='1.1.1'))
                page.route('**/api/android/version?*',ota)
                self.appear(page,portrait)
                section=page.locator('#wvAndroidUpdate')
                check=section.get_by_role('button',name='Buscar atualizações',exact=False)
                if portrait: check.tap()
                else:
                    check.focus()
                    page.keyboard.press('Enter')
                install=section.get_by_role('button',name='Baixar e instalar atualização',exact=True)
                expect(install).to_be_visible()
                expect(section.get_by_role('status')).to_contain_text('1.1.1')
                if portrait: install.tap()
                else:
                    page.keyboard.press('ArrowRight')
                    expect(install).to_be_focused()
                    page.keyboard.press('Enter')
                self.assertEqual(page.evaluate('window.wvRequestedInstall'),[MANIFEST['apkUrl'],MANIFEST['sha256']])
                page.evaluate("""document.dispatchEvent(new CustomEvent('whovision-update-status',{
                    detail:{state:'downloading',progress:63}}))""")
                expect(section.get_by_role('status')).to_contain_text('63%')
                for state,phrase in [('permission_required','Autorize'),('installing','Confirme'),('error','Não foi possível')]:
                    page.evaluate("""s=>document.dispatchEvent(new CustomEvent('whovision-update-status',
                                    {detail:{state:s}}))""",state)
                    expect(section.get_by_role('status')).to_contain_text(phrase)
                expect(install).to_be_visible()
                page.close()

    def test_current_build_and_disabled_bridge(self):
        p=self.app(True)
        p.route('**/api/android/version?*',lambda r:r.fulfill(json=dict(available=True,updateAvailable=False,
                    latestVersionCode=10,latestVersionName='1.1.0',apkUrl='',sha256='')))
        self.appear(p,True)
        section=p.locator('#wvAndroidUpdate')
        section.get_by_role('button',name='Buscar atualizações',exact=False).tap()
        expect(section.get_by_role('status')).to_have_text('Seu aplicativo já está na versão mais recente')
        expect(section.get_by_role('button',name='Baixar e instalar atualização',exact=True)).to_have_count(0)
        p.unroute('**/api/android/version?*')
        p.route('**/api/android/version?*',lambda r:r.fulfill(json=dict(available=False,updateAvailable=False)))
        section.get_by_role('button',name='Buscar atualizações',exact=False).tap()
        expect(section.get_by_role('status')).to_have_text('Não foi possível buscar atualizações. Tente novamente.')
        expect(section.get_by_role('button',name='Baixar e instalar atualização',exact=True)).to_have_count(0)
        p.close()
        p=self.app(True,enabled=False)
        self.appear(p,True)
        expect(p.locator('#wvAndroidUpdate')).to_have_count(0)
        p.close()

    def test_startup_prompt_accept_and_defer_without_forced_install(self):
        for portrait in (True,False):
            with self.subTest(portrait=portrait):
                page=self.app(portrait);requests=[]
                def ota(route):
                    requests.append(route.request.url)
                    route.fulfill(json=dict(MANIFEST,available=True,updateAvailable=True,
                        latestVersionCode=11,latestVersionName='1.1.1'))
                page.route('**/api/android/version?*',ota)
                page.goto(self.origin+'/tv')
                prompt=page.get_by_role('dialog',name='Nova versão disponível')
                expect(prompt).to_be_visible(timeout=10000)
                expect(prompt).to_contain_text('1.1.1')
                self.assertEqual(requests,[requests[0]])
                self.assertIsNone(page.evaluate('window.wvRequestedInstall||null'))
                later=prompt.get_by_role('button',name='Agora não')
                if portrait:later.tap()
                else:
                    expect(later).to_be_focused()
                    page.keyboard.press('Enter')
                expect(prompt).to_have_count(0)
                self.assertIsNone(page.evaluate('window.wvRequestedInstall||null'))
                page.reload()
                expect(prompt).to_be_visible(timeout=10000)
                install=prompt.get_by_role('button',name='Atualizar agora')
                if portrait:install.tap()
                else:
                    page.keyboard.press('ArrowRight');expect(install).to_be_focused()
                    page.keyboard.press('Enter')
                self.assertEqual(page.evaluate('window.wvRequestedInstall'),[MANIFEST['apkUrl'],MANIFEST['sha256']])
                page.evaluate("document.dispatchEvent(new CustomEvent('whovision-update-status',{detail:{state:'downloading',progress:47}}))")
                expect(prompt.get_by_role('status')).to_contain_text('47%')
                page.close()

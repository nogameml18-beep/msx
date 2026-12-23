"""Back stack through real WhoVision UI actions and browser history."""
import re
import unittest

from playwright.sync_api import expect
import test_tv_mobile_portrait as portrait


class MobileBackTests(unittest.TestCase):
    setUp = portrait.MobilePortraitTests.setUp
    open_page = portrait.MobilePortraitTests.open_page
    phone = portrait.MobilePortraitTests.phone

    def open(self, android=False):
        page = self.phone((390, 844))
        if android:
            page.add_init_script("window.WhoVisionNative={getPlatform(){return 'android_mobile'}}")
        page.goto(self.origin + '/tv')
        expect(page.locator('.homeHero h1')).to_be_visible()
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        return page

    def back(self, page, answer='handled'):
        self.assertEqual(page.evaluate('WhoVisionHandleBack()'), answer)

    def test_native_back_restores_detail_filter_and_home_in_order(self):
        page = self.open(android=True)
        nav = page.locator('#mobileNav')
        nav.locator('[data-nav=movie]').tap()
        trigger=page.locator('.wvCompactCategoryTrigger');expect(trigger).to_have_attribute('aria-expanded','false');trigger.tap()
        categories = page.locator('.vodCategories .categoryButton')
        expect(categories.first).to_be_visible()
        self.back(page);expect(trigger).to_have_attribute('aria-expanded','false');trigger.tap()
        categories.nth(1).tap()
        page.locator('.vodGrid .tile').first.tap()
        expect(page.locator('#detail')).to_be_visible()
        self.back(page)
        expect(page.locator('#detail')).to_be_hidden()
        expect(nav.locator('[data-nav=movie]')).to_have_attribute('aria-current', 'page')
        self.back(page)
        expect(nav.locator('[data-nav=movie]')).to_have_attribute('aria-current', 'page')
        self.back(page)
        expect(nav.locator('[data-nav=home]')).to_have_attribute('aria-current', 'page')
        self.back(page)
        expect(page.locator('#wvBackExitToast')).to_have_text('Toque novamente para sair')
        expect(page.locator('#wvBackExitToast')).to_be_visible()
        self.back(page, 'exit')
        expect(page.locator('#wvBackExitToast')).to_be_hidden()
        self.back(page)
        expect(page.locator('#wvBackExitToast')).to_be_hidden(timeout=3500)
        self.back(page)
        page.close()

    def test_browser_history_closes_search_and_settings_without_leaving(self):
        page = self.open()
        page.locator('#mobileNav [data-nav=movie]').tap()
        expect(page.locator('.vodGrid .tile').first).to_be_visible()
        page.locator('#settingsShortcut').tap()
        expect(page.locator('#content .settingsScreen')).to_be_visible()
        page.locator('#wvPlayerSettings').tap()
        expect(page.locator('#settingsModal')).to_be_visible()
        page.evaluate('history.back()')
        expect(page.locator('#settingsModal')).to_be_hidden()
        expect(page.locator('#content .settingsScreen')).to_be_visible()
        page.wait_for_function('history.state.wvCinemaBack===1')
        page.evaluate('history.back()')
        expect(page.locator('#content .vodGrid')).to_be_visible()
        page.locator('#searchShortcut').tap()
        expect(page.locator('#search')).to_be_visible()
        page.locator('#search').fill('Filme')
        expect(page.locator('#content h1').first).to_have_text('Pesquisar no catálogo')
        page.keyboard.press('Escape')
        expect(page.locator('#search')).to_be_hidden()
        expect(page.locator('#content .vodGrid')).to_be_visible()
        expect(page.locator('#mobileNav [data-nav=movie]')).to_have_attribute('aria-current','page')
        self.assertTrue(page.url.endswith('/tv'))
        page.close()


    def test_fullscreen_back_keeps_live_preview_and_does_not_leave_tab(self):
        page = self.open()
        page.route('**/api/device/xtream/play', lambda route: route.fulfill(
            json={'url': self.origin+'/test-stream.webm'}))
        page.route('**/test-stream.webm', lambda route: None)
        page.locator('#mobileNav [data-nav=live]').tap()
        player = page.locator('#play')
        expect(player).to_have_class(re.compile('wvLiveDocked'))
        page.wait_for_function("document.getElementById('video').getAttribute('src')?.endsWith('/test-stream.webm')")
        video = page.locator('#video')
        page.evaluate("window.priorVideo=document.getElementById('video')")
        page.locator('#wvMobileLiveFull').tap()
        expect(player).not_to_have_class(re.compile('wvLiveDocked'))
        expect(player).to_be_visible()
        self.back(page)
        expect(player).to_have_class(re.compile('wvLiveDocked'))
        self.assertTrue(video.evaluate('v=>v===window.priorVideo'))
        expect(page.locator('#mobileNav [data-nav=live]')).to_have_attribute('aria-current','page')
        self.back(page)
        expect(page.locator('#mobileNav [data-nav=home]')).to_have_attribute('aria-current','page')
        page.close()

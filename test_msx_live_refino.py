"""MSX-only live controls: durable OSD and per-channel favorites."""
import json
import re
import unittest

from playwright.sync_api import expect, sync_playwright

import server
from tv_browser_test_setup import select_startup_profile
import test_tv_live_controls as live_fixture


class MsxLiveRefinoTests(unittest.TestCase):
    def setUp(self):
        Fixture = live_fixture.LiveTvControlsTests
        for method in ('start_http', 'exchange', 'post', 'configure_live', 'decoded', 'launch'):
            setattr(self, method, getattr(Fixture, method).__get__(self))
        Fixture.setUp(self)

    def page(self, browser):
        page = browser.new_page(ignore_https_errors=True, user_agent='SMART-TV Tizen MSX',
                                viewport={'width': 1280, 'height': 720})
        select_startup_profile(page)
        page.set_default_timeout(12000)
        page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
        page.goto(self.tv_origin + server.MSX_CINEMA_ENTRY)
        page.locator('#topNav [data-nav=live]').click()
        self.decoded(page, '#play.wvLiveDocked #video')
        return page

    def test_remote_star_toggles_without_tuning_and_menu_hint(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser = self.launch(pw)
            page = self.page(browser)
            rows = page.locator('.liveCinema .channelButton')
            expect(rows).to_have_count(28)
            selected = rows.first.get_attribute('data-live-key')
            row = rows.nth(1)
            row.focus()
            page.keyboard.press('ArrowRight')
            expect(row).to_have_attribute('data-wv-star-focus', 'true')
            page.keyboard.press('Enter')
            expect(row.locator('.wvChannelStar')).to_have_attribute('aria-pressed', 'true')
            expect(page.locator('.channelButton.selected')).to_have_attribute('data-live-key', selected)
            expect(page.locator('#play.wvLiveDocked #video')).to_be_visible()
            page.keyboard.press('Enter')
            expect(row.locator('.wvChannelStar')).to_have_attribute('aria-pressed', 'false')
            expect(page.locator('.channelButton.selected')).to_have_attribute('data-live-key', selected)
            # Pointer click on the same icon also uses the grouped favorite path.
            row.locator('.wvChannelStar').click()
            expect(row.locator('.wvChannelStar')).to_have_attribute('aria-pressed', 'true')
            expect(page.locator('.channelButton.selected')).to_have_attribute('data-live-key', selected)
            row.locator('.wvChannelStar').click()
            expect(row.locator('.wvChannelStar')).to_have_attribute('aria-pressed', 'false')
            # Real guide remains in the same compact card with its actions.
            schedule = page.locator('.wvGradeGuide')
            expect(schedule).to_contain_text('Programa atual')
            self.assertTrue(schedule.evaluate("node => node.nextElementSibling.classList.contains('wvUnifiedActions')"))
            row.focus()
            page.keyboard.press('ArrowLeft')
            expect(row).not_to_have_attribute('data-wv-star-focus', 'true')
            # Top orientation is a small but functional button, not the former pill.
            button = page.locator('.wvLiveContextAside .wvMsxLiveBackHint')
            expect(button).to_contain_text('VOLTAR')
            button.click()
            expect(page.locator('body')).to_have_class(re.compile('wvUnifiedMenu'))
            expect(page.locator('#topNav [data-nav=live]')).to_be_focused()
            page.wait_for_timeout(1500)
            expect(page.locator('body')).to_have_class(re.compile('wvUnifiedMenu'))
            browser.close()

    def test_fullscreen_controls_stay_open_and_keep_focus(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser = self.launch(pw)
            page = self.page(browser)
            row = page.locator('.channelButton.selected')
            row.focus()
            page.keyboard.press('Enter')
            self.decoded(page, '#play:not(.wvLiveDocked) #video')
            page.keyboard.press('Enter')
            quality = page.locator('#wvQualityButton')
            quality.focus()
            # #186 reordered the buttons every 700 ms, stealing actual focus.
            page.wait_for_timeout(1800)
            expect(quality).to_be_focused()
            # The old 5 second timer closed the OSD while reading its options.
            page.wait_for_timeout(4500)
            expect(page.locator('#play')).to_have_class(re.compile('wvLiveControlMode'))
            expect(quality).to_be_focused()
            # Explicit Back still closes the controls, without stopping the stream.
            page.keyboard.press('Escape')
            expect(page.locator('#play')).not_to_have_class(re.compile('wvLiveControlMode'))
            expect(page.locator('#play:not(.wvLiveDocked) #video')).to_be_visible()
            browser.close()


class MsxLiveRefinoBundleTests(unittest.TestCase):
    def test_android_and_legacy_unmodified(self):
        for name in ('msx-tv.html', 'tv-layout-legacy.html'):
            self.assertNotIn('data-wv-star-focus', server.ASSETS[name])
            self.assertNotIn('wvMsxLiveBackHint', server.ASSETS[name])

    def test_msx_has_star_controls_and_idle_guard(self):
        html = server.ASSETS['msx-cinema.html']
        self.assertIn('data-wv-star-focus', html)
        self.assertIn('wvMsxLiveBackHint', html)
        self.assertIn('if(liveControlMode())return;', html)

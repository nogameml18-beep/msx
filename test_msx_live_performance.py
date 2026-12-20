"""Remote-only virtual drawer through the actual MSX HTML and live relay."""
import json
import re
import unittest

from playwright.sync_api import expect, sync_playwright

import server
from tv_browser_test_setup import select_startup_profile
import test_tv_live_controls as live_fixture


class MsxVirtualLiveTest(unittest.TestCase):
    def test_drawer_keeps_root_focus_and_tunes_across_pages(self):
        Fixture = live_fixture.LiveTvControlsTests
        for method in ('start_http', 'exchange', 'post', 'configure_live', 'decoded'):
            setattr(self, method, getattr(Fixture, method).__get__(self))
        Fixture.setUp(self)
        self.configure_live()
        original = server.ASSETS['msx-tv.html']
        self.assertNotIn('wvMsxVirtualChannels', original)
        with sync_playwright() as pw:
            browser = Fixture.launch(self, pw)
            for width, height in ((1280, 720), (1920, 1080)):
                ua='SMART-TV Tizen MSX' if width==1280 else 'Mozilla/5.0 Android 5.1.1 AFTM MSX'
                page=browser.new_page(ignore_https_errors=True,user_agent=ua,viewport={'width':width,'height':height})
                select_startup_profile(page)
                page.set_default_timeout(10000)
                page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
                page.goto(self.tv_origin+server.MSX_CINEMA_ENTRY)
                page.locator('#topNav [data-nav=live]').click()
                self.decoded(page, '#play.wvLiveDocked #video')
                Fixture.remote(page, page.locator('.liveCinema .channelButton').first)
                page.keyboard.press('Enter')
                Fixture.remote(page, Fixture.button(page, 'channels'))
                drawer = page.locator('#wvLiveChannelDrawer')
                root = drawer.locator('.wvMsxVirtualChannels')
                expect(root).to_be_focused()
                expect(root).to_have_attribute('aria-activedescendant', 'wvMsxLiveVirtual0')
                for _ in range(18):
                    page.keyboard.press('ArrowDown')
                expect(root).to_have_attribute('aria-activedescendant', 'wvMsxLiveVirtual18')
                expect(root).to_be_focused()
                self.assertEqual(root.evaluate('node => node.scrollTop'), 0)
                page.keyboard.press('Enter')
                expect(drawer).to_have_count(0)
                expect(page.locator('#playTitle')).to_have_text(re.compile('Canal 19'))
                self.decoded(page, '#play:not(.wvLiveDocked) #video')
                page.close()
            browser.close()


if __name__ == '__main__':
    unittest.main()

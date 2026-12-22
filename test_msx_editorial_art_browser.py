"""Actual MSX tab header with only a source poster and no wide backdrop."""
import json
import unittest
from playwright.sync_api import expect
from tv_browser_test_setup import expect_catalog_focus
import test_tv_home_profile_cache as fixture


class EditorialArtBrowserTests(unittest.TestCase):
    setUp=fixture.HomeTvProfileCacheTests.setUp
    open_page=fixture.HomeTvProfileCacheTests.open_page
    home=fixture.HomeTvProfileCacheTests.home

    def test_current_title_has_real_art_in_both_catalog_headers(self):
        for width,height in ((960,540),(1280,720)):
            with self.subTest(size=(width,height)):
                page=self.open_page(user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM) Chrome/59 Safari/537.36 MSX')
                page.set_viewport_size({'width':width,'height':height})
                token=json.dumps(self.device['token'])
                page.add_init_script(f'localStorage.setItem("wv_device_token",{token});localStorage.setItem("wv_native_token",{token});')
                page.goto(self.origin+'/msx/cinema?from=msx')
                self.home(page)
                for kind in ('movie','series'):
                    page.locator(f'#topNav [data-nav={kind}]').click()
                    root=page.locator('.wvVodCatalog')
                    root.locator('[data-vod-category=all]').focus()
                    page.keyboard.press('ArrowRight')
                    first=root.locator('[data-vod-index="0"]')
                    expect_catalog_focus(first)
                    current=root.locator('.wvVodBackdropOn')
                    expect(current).to_have_count(1,timeout=12000)
                    page.wait_for_function("() => {var n=document.querySelector('.wvVodCatalog .wvVodBackdropOn');var a=document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement;return n&&a.dataset.itemKey&&n._wvEditorialKey===a.dataset.itemKey.split('|').slice(-3).join('|')&&n.naturalWidth>0&&Number(getComputedStyle(n).opacity)>0;}",timeout=8000)
                    if kind=='series':
                        expect(root.locator('.wvVodEditorialPortrait.wvVodBackdropOn')).to_have_count(1)
                    # The image belongs to the focused title, not a previous item.
                    page.keyboard.press('ArrowRight')
                    second=root.locator('[data-vod-index="1"]')
                    expect_catalog_focus(second)
                    expect(root.locator('.wvVodTitle')).to_have_text(second.get_attribute('aria-label'))
                    page.wait_for_function("() => {var n=document.querySelector('.wvVodCatalog .wvVodBackdropOn'); var a=document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement;return n&&a.dataset.itemKey&&n._wvEditorialKey===a.dataset.itemKey.split('|').slice(-3).join('|')&&n.naturalWidth>0&&Number(getComputedStyle(n).opacity)>0;}",timeout=8000)
                    if kind=='series':
                        expect(root.locator('.wvVodEditorialPortrait.wvVodBackdropOn')).to_have_count(1)
                page.close()

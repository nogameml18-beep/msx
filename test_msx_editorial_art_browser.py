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
        for width,height in ((960,540),(1280,720),(1920,1080)):
            with self.subTest(size=(width,height)):
                page=self.open_page(user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM) Chrome/59 Safari/537.36 MSX')
                errors=[]
                page.on('pageerror',lambda error: errors.append(str(error)))
                page.set_viewport_size({'width':width,'height':height})
                token=json.dumps(self.device['token'])
                page.add_init_script(f'localStorage.setItem("wv_device_token",{token});localStorage.setItem("wv_native_token",{token});')
                page.goto(self.origin+'/msx/cinema?from=msx')
                self.home(page)
                for kind in ('movie','series'):
                    if kind=='series':
                        # TV catalog hides the top navigation until the remote Back action.
                        page.keyboard.press('Escape')
                        expect(page.locator('#topNav [data-nav=movie]')).to_be_focused()
                    page.locator(f'#topNav [data-nav={kind}]').click()
                    root=page.locator('.wvVodCatalog')
                    root.locator('[data-vod-category=all]').focus()
                    page.keyboard.press('ArrowRight')
                    first=root.locator('[data-vod-index="0"]')
                    expect_catalog_focus(first)
                    index=0
                    if kind=='movie':
                        # Aurora 2 sorts first and intentionally has a broken
                        # image in the fixture. There is no TMDB key here.
                        self.assertIn('Aurora 2',first.get_attribute('aria-label'))
                        page.keyboard.press('ArrowRight')
                        index=1
                        first=root.locator('[data-vod-index="1"]')
                        expect_catalog_focus(first)
                        self.assertIn('Aurora [4K]',first.get_attribute('aria-label'))
                    current=root.locator('.wvVodBackdropOn')
                    try:
                        expect(current).to_have_count(1,timeout=12000)
                    except AssertionError as exc:
                        diagnostic=root.evaluate("node=>({title:node.querySelector('.wvVodTitle').textContent,cards:[...node.querySelectorAll('.wvVodCard')].slice(0,3).map(c=>[c.getAttribute('aria-label'),c.querySelector('img').complete,c.querySelector('img').naturalWidth]),pending:!!node.querySelector('.wvVodEditorial')._wvBackdropPending})")
                        raise AssertionError(f'{kind}: {diagnostic}, page errors={errors}') from exc
                    page.wait_for_function("() => {var n=document.querySelector('.wvVodCatalog .wvVodBackdropOn');var a=document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement;return n&&a.dataset.itemKey&&n._wvEditorialKey===a.dataset.itemKey.split('|').slice(-3).join('|')&&n.naturalWidth>0&&Number(getComputedStyle(n).opacity)>0;}",timeout=8000)
                    if kind=='series':
                        expect(root.locator('.wvVodEditorialPortrait.wvVodBackdropOn')).to_have_count(1)
                    # The image belongs to the focused title, not a previous item.
                    page.keyboard.press('ArrowRight')
                    second=root.locator(f'[data-vod-index="{index+1}"]')
                    expect_catalog_focus(second)
                    expect(root.locator('.wvVodTitle')).to_have_text(second.get_attribute('aria-label'))
                    page.wait_for_function("() => {var n=document.querySelector('.wvVodCatalog .wvVodBackdropOn'); var a=document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement;return n&&a.dataset.itemKey&&n._wvEditorialKey===a.dataset.itemKey.split('|').slice(-3).join('|')&&n.naturalWidth>0&&Number(getComputedStyle(n).opacity)>0;}",timeout=8000)
                    if kind=='series':
                        expect(root.locator('.wvVodEditorialPortrait.wvVodBackdropOn')).to_have_count(1)
                page.close()

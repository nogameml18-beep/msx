"""Real /tv settings, Hero occlusion, and held D-pad behavior in Chromium."""
import json
import re
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus, expect_catalog_focus

import test_tv_home_profile_cache as fixture
import test_tv_vod_virtual_catalog as vod_fixture


def repeat_pair(page, key):
    # Deliver the two repeats in one browser task. Separate Playwright calls
    # and locator assertions can cost over 100 ms on a shared runner, making
    # the supposedly fast second repeat eligible to advance another card.
    page.evaluate("""key=>{
        const options={key,repeat:true,bubbles:true,cancelable:true};
        const target=document.activeElement;
        target.dispatchEvent(new KeyboardEvent('keydown',options));
        target.dispatchEvent(new KeyboardEvent('keydown',options));
    }""",key)


class TvPerformanceModeTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_hero_and_held_keys_at_tv_resolutions(self):
        for width, height in ((960, 540), (1280, 720), (1920, 1080)):
            with self.subTest(viewport=(width, height)):
                page = self.boot(width, height)
                hero = page.locator('.homeHero')
                backdrop = hero.locator('.wvHeroBackdrop').first
                expect(hero).to_have_css('visibility', 'visible')
                self.assertEqual(backdrop.evaluate('n=>[n.getBoundingClientRect().left,n.getBoundingClientRect().top,n.getBoundingClientRect().right]'), [0, 0, width])
                original_height = hero.evaluate('n=>n.offsetHeight')
                page.locator('#topNav [data-nav=home]').focus()
                page.wait_for_function('wvTourTimers.size === 1')
                page.locator('.homeHero .heroActions .primary').focus()
                page.keyboard.press('ArrowDown')
                expect(hero).to_have_css('visibility', 'hidden')
                self.assertEqual(hero.evaluate('n=>n.offsetHeight'), original_height)
                self.assertEqual(page.evaluate('wvTourTimers.size'), 0)
                rail = page.locator('.homeRankings .rankRail').first
                track = rail.locator('.wvPivotTrack')
                expect_home_focus(rail.locator('.tile').first)
                expect(page.locator('.wvHomeView')).to_have_css('transition-duration', '0s')
                page.wait_for_function("""()=> {
                    const title=document.querySelector('.homeRankings h2');
                    const bar=document.querySelector('.top').getBoundingClientRect();
                    return Math.abs(title.getBoundingClientRect().top-bar.bottom-14)<2;
                }""")
                # Start just before the safe edge; crossing it animates the rail.
                edge=rail.evaluate('''r=>{
                    const w=r.clientWidth, cards=[...r.querySelectorAll('.tile')];
                    const clip=r.getBoundingClientRect();
                    return cards.filter(c=>c.getBoundingClientRect().right<=clip.left+w-7).length-2;
                }''')
                rail.locator('.tile').nth(edge-1).focus()
                page.keyboard.down('ArrowRight')
                expect_home_focus(rail.locator('.tile').nth(edge))
                expect(track).to_have_css('transition-duration', '0s' if page.evaluate("document.body.classList.contains('wv-tv-ultra')") else '0.072s')
                page.wait_for_timeout(120)
                repeat_pair(page,'ArrowRight')
                expect_home_focus(rail.locator('.tile').nth(edge+1))
                expect(track).to_have_css('transition-duration', '0s')
                page.keyboard.up('ArrowRight')
                expect(track).to_have_css('transition-duration', '0s' if page.evaluate("document.body.classList.contains('wv-tv-ultra')") else '0.072s')
                page.wait_for_timeout(150)
                expect_home_focus(rail.locator('.tile').nth(edge+1))
                page.keyboard.press('ArrowUp')
                expect(hero).to_have_css('visibility', 'visible')
                self.assertEqual(page.locator('.wvHomeView').evaluate('n=>new DOMMatrix(n.style.transform).m42'), 0)
                expect_home_focus(hero.locator('.heroActions .primary'))
                self.assertEqual(page.evaluate('wvTourTimers.size'), 0)
                page.locator('#topNav [data-nav=home]').focus()
                page.wait_for_function('wvTourTimers.size === 1')
                page.close()

    def test_remote_setting_is_immediate_persistent_and_manual_hero_works(self):
        page = self.boot(960, 540)
        toggle = page.locator('#wvPerformanceMode')
        self.settings(page)
        expect(toggle).to_have_attribute('aria-pressed', 'false')
        page.keyboard.press('Enter')
        expect(toggle).to_be_focused()
        expect(toggle).to_have_attribute('aria-pressed', 'true')
        expect(page.locator('body')).to_have_class(re.compile(r'\bperf-lite\b'))
        expect(toggle).to_have_css('outline-width', '3px')
        page.reload()
        self.home(page)
        expect(page.locator('body')).to_have_class(re.compile(r'\bperf-lite\b'))
        self.assertEqual(page.evaluate('wvTourTimers.size'), 0)
        dots = page.locator('.homeHero .dots button')
        expect(dots.nth(1)).to_be_visible()
        dots.nth(1).focus()
        page.keyboard.press('Enter')
        expect(dots.nth(1)).to_have_attribute('aria-pressed', 'true')
        page.locator('.homeHero .heroActions .primary').focus()
        page.keyboard.press('ArrowDown')
        expect_home_focus(page.locator('.homeRankings .rankRail').first.locator('.tile').first)
        expect(page.locator('.wvHomeView')).to_have_css('transition-duration', '0s')
        page.keyboard.press('ArrowUp')
        expect(page.locator('.homeHero')).to_have_css('visibility', 'visible')
        expect_home_focus(page.locator('.homeHero .heroActions .primary'))
        self.settings(page)
        expect(toggle).to_have_attribute('aria-pressed', 'true')
        page.keyboard.press('Enter')
        expect(toggle).to_have_attribute('aria-pressed', 'false')
        page.reload()
        self.home(page)
        page.locator('#topNav [data-nav=home]').focus()
        page.wait_for_function('wvTourTimers.size === 1')

    def boot(self, width, height):
        page = self.open_page()
        page.set_viewport_size({'width': width, 'height': height})
        page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
        page.add_init_script("""{
            const start=window.setTimeout, stop=window.clearTimeout;
            const timers=window.wvTourTimers=new Set();
            window.setTimeout=function(fn,ms,...args){
                if(ms!==8000||!String(fn).includes('_wvTourTick'))return start.call(this,fn,ms,...args);
                const id=start.call(this,function(...params){
                    timers.delete(id);return fn.apply(this,params);
                },ms,...args);
                timers.add(id);return id;
            };
            window.clearTimeout=function(id){timers.delete(id);return stop.call(this,id)};
        }""")
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        return page

    def settings(self, page):
        shortcut = page.locator('#settingsShortcut')
        shortcut.focus()
        expect(shortcut).to_be_focused()
        page.keyboard.press('Enter')
        expect(page.get_by_role('heading', name='Configurações', exact=True)).to_be_visible()
        # Start from the adjacent tools and use the real remote mapping.
        page.get_by_role('button', name='Modo da tela', exact=False).focus()
        page.keyboard.press('ArrowDown')
        expect(page.locator('#wvPerformanceMode')).to_be_focused()


class VodPerformanceModeTests(unittest.TestCase):
    setUp = vod_fixture.VodVirtualCatalogTests.setUp
    page_at = vod_fixture.VodVirtualCatalogTests.page_at
    remote = staticmethod(vod_fixture.VodVirtualCatalogTests.remote)

    def test_vod_tracks_share_the_short_and_immediate_repeat_modes(self):
        for kind, (width, height) in (('movie', (960, 540)), ('series', (1920, 1080))):
            with self.subTest(kind=kind, viewport=(width, height)):
                page, root, _, errors = self.page_at(width, height, kind)
                track = root.locator('.wvVodTrack')
                def card(index):
                    return root.locator(f'[data-vod-index="{index}"]')

                expect(card(0)).to_be_visible()
                page.wait_for_function("""()=>document.querySelector('.wvVodTrack')
                    .getBoundingClientRect().height>0""")
                card(0).focus()
                page.keyboard.down('ArrowDown')
                expect_catalog_focus(card(6))
                expect(track).to_have_css('transition-duration', '0s' if page.evaluate("document.body.classList.contains('wv-tv-ultra')") else '0.072s')
                page.wait_for_timeout(125)
                repeat_pair(page,'ArrowDown')
                expect_catalog_focus(card(12))
                expect(track).to_have_css('transition-duration', '0s')
                page.keyboard.up('ArrowDown')
                expect(track).to_have_css('transition-duration', '0s' if page.evaluate("document.body.classList.contains('wv-tv-ultra')") else '0.072s')
                page.wait_for_timeout(150)
                expect_catalog_focus(card(12))
                self.assertFalse(errors, errors)
                page.close()


class TvSurfaceStyleTests(unittest.TestCase):
    def test_msx_css_has_no_expensive_layer_effects(self):
        css = fixture.server.ASSETS['msx-tv.html'].split('<style>', 1)[1].split('</style>', 1)[0]
        self.assertNotRegex(css, r'mix-blend-mode\s*:|filter\s*:\s*blur\(')
        self.assertNotRegex(css, r'backdrop-filter\s*:(?!\s*none\b)')
        for shadow in re.findall(r'box-shadow\s*:([^;}]+)', css):
            lengths = re.findall(r'(?:^|\s)(-?\d+(?:\.\d+)?)(?:px)?(?=\s|$)', shadow)
            self.assertTrue(len(lengths) < 3 or float(lengths[2]) == 0, shadow)

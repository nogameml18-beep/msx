"""Check the actual painted focus surface, not merely document.activeElement."""
import unittest

from playwright.sync_api import expect
from tv_focus_fixture import register_focus_device
from tv_browser_test_setup import expect_home_focus

import test_tv_home_profile_cache as fixture
import test_tv_performance_mode as settings_fixture


class HomeFocusPaintTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home
    seed = fixture.HomeTvProfileCacheTests.seed
    register_fixture_device = register_focus_device
    checkpoint = fixture.HomeTvProfileCacheTests.checkpoint
    settings = settings_fixture.TvPerformanceModeTests.settings

    def assert_ring(self, page, target, surface=None, *, overlay=True):
        expect_home_focus(target)
        if surface is None:
            surface = target
        # The physical ring is inset; also verify it isn't occluded/clipped at
        # its edges once the compositor is at the target position.
        result = surface.evaluate("""(n,overlay)=>{
          const r=n.getBoundingClientRect(), style=getComputedStyle(n,overlay?'::after':null),
            visible=getComputedStyle(n), part=overlay?'border':'outline';
          const points=[[r.left+3,r.top+r.height/2],[r.right-3,r.top+r.height/2],
            [r.left+r.width/2,r.top+3],[r.left+r.width/2,r.bottom-3]];
          return {text:(document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement).textContent, content:style.content,
            color:style[part+'Color'], size:parseFloat(style[part+'Width']),
            line:style[part+'Style'], opaque:style.opacity, visibility:visible.visibility,
            clipped:r.left<0||r.top<0||r.bottom>innerHeight+.5||r.right>innerWidth+.5,
            uncovered:points.every(([x,y])=>n.contains(document.elementFromPoint(x,y))),
            unique:document.querySelectorAll('[data-tv-focus=true]').length,
            bounds:[r.x,r.y,r.width,r.height]};
        }""", overlay)
        self.assertEqual(result['color'], 'rgb(255, 255, 255)', result)
        self.assertGreaterEqual(result['size'], 2.5, result)
        self.assertEqual(result['line'], 'solid', result)
        self.assertGreater(float(result['opaque']), .9, result)
        self.assertEqual(result['visibility'], 'visible', result)
        self.assertFalse(result['clipped'], result)
        self.assertTrue(result['uncovered'], result)
        self.assertEqual(result['unique'], 1, result)
        if overlay:
            self.assertNotIn(result['content'], ('none', 'normal'), result)

    @staticmethod
    def settle(page):
        page.wait_for_function("""()=>Array.from(document.querySelectorAll(
          '.wvHomeView,.wvPivotTrack')).every(n=>n.getAnimations().every(a=>a.playState==='finished'))""")

    def test_white_focus_in_both_modes_at_all_tv_sizes(self):
        for width, height in ((960,540), (1280,720), (1920,1080)):
            for lite in (False, True):
                with self.subTest(size=(width,height), performance_mode=lite):
                    # Each run really deletes the checkpoint, including its
                    # cloud copy. Re-seeding the same device would only supply
                    # stale local state superseded by that remote tombstone.
                    page = self.page = self.open_page()
                    self.register_fixture_device()
                    self.seed()
                    page.set_viewport_size({'width':width,'height':height})
                    page.goto(self.origin+'/tv?from=msx')
                    self.home(page)
                    if lite:
                        self.settings(page)
                        page.keyboard.press('Enter')
                        self.assert_ring(page, page.locator('#wvPerformanceMode'), overlay=False)
                        page.keyboard.press('Escape')
                        expect(page.locator('body.perf-lite')).to_have_count(1)
                    page.locator('#topNav [data-nav=home]').focus()
                    self.assert_ring(page, page.locator('#topNav [data-nav=home]'), overlay=False)
                    page.keyboard.press('ArrowDown')
                    actions = page.locator('.homeHero .heroActions>button')
                    for i in range(3):
                        self.assert_ring(page, actions.nth(i))
                        if i<2:
                            page.keyboard.press('ArrowRight')
                    page.keyboard.press('ArrowDown')
                    resume = page.locator('.continueTile')
                    expect_home_focus(resume)
                    self.settle(page)
                    self.assert_ring(page, resume, resume.locator('.continueArt'))
                    page.keyboard.press('ArrowRight')
                    remove = page.locator('.resumeRemove')
                    self.assert_ring(page, remove)
                    page.keyboard.press('Enter')
                    expect(page.locator('.continueSection')).to_have_count(0)
                    self.assert_ring(page, actions.first)
                    page.keyboard.press('ArrowDown')
                    ranks = page.locator('.rankRail')
                    for lane in range(2):
                        cards = ranks.nth(lane).locator('.tile')
                        expect_home_focus(cards.first)
                        self.settle(page)
                        self.assert_ring(page, cards.first, cards.first.locator('.poster'))
                        for i in range(1,10):
                            page.keyboard.press('ArrowRight')
                            expect_home_focus(cards.nth(i))
                        self.settle(page)
                        self.assert_ring(page,cards.last,cards.last.locator('.poster'))
                        page.keyboard.press('ArrowDown')
                    trending = page.locator('.wvHomeView .rail:not(.rankRail)').first.locator('.tile').first
                    expect_home_focus(trending)
                    self.settle(page)
                    self.assert_ring(page, trending, trending.locator('.poster'))
                    # Real category shelves replace the generic utility cards.
                    for section in page.locator('.homeCategories .homeSection').all():
                        page.keyboard.press('ArrowDown')
                        category = section.locator('.tile').first
                        expect_home_focus(category)
                        self.settle(page)
                        self.assert_ring(page, category, category.locator('.poster'))
                    expect(page.locator('#wvSurpriseShortcut')).to_have_count(0)
                    expect(page.locator('.homeUtilities')).to_have_count(0)
                    page.close()

    def test_both_next_shelves_load_without_first_descent(self):
        page = self.page
        self.seed()
        page.set_viewport_size({'width':960,'height':540})
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        page.wait_for_function("""()=>{
          const shelves=document.querySelectorAll('.wvHomeView .rail');
          return shelves.length>=3&&[shelves[1],shelves[2]].every(rail=>{
            const posters=[...rail.querySelectorAll('.poster img')].slice(0,8);
            return posters.length===8&&posters.every(img=>img.complete&&img.naturalWidth>0&&
              img.currentSrc.includes('/w185/'));
          })&&new DOMMatrix(document.querySelector('.wvHomeView').style.transform).m42===0;
        }""")

"""Home viewport geometry with normal and two-shelf remote modes."""
import json
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus

import test_tv_home_profile_cache as fixture


class TvHomeShelfGeometryTests(unittest.TestCase):
    setUp=fixture.HomeTvProfileCacheTests.setUp
    open_page=fixture.HomeTvProfileCacheTests.open_page
    home=fixture.HomeTvProfileCacheTests.home

    def test_normal_and_shelf_camera_across_tv_sizes(self):
        for width,height in ((960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                page.goto(self.origin+'/tv?from=msx')
                self.home(page)
                expect(page.locator('.wvHeroBackdrop.wvHeroOn')).to_have_count(1)
                def measure():
                    return page.evaluate("""()=>{
                      const root=document.querySelector('.wvHomeView'), h=document.querySelector('.stage>.top');
                      const rect=n=>{if(!n)return null;const b=n.getBoundingClientRect();return [b.top,b.bottom]};
                      const shelves=[...root.querySelectorAll('.wvPivotShelf')],hero=root.querySelector('.homeHero');
                      const artwork=root.querySelector('.wvHeroBackdrop.wvHeroOn')||root.querySelector('.wvHeroBackdrop');
                      const dots=hero.querySelector('.dots'), actions=rect(root.querySelector('.heroActions'));
                      return {bar:rect(h)[1], actions:actions[1],
                              dots:dots&&!dots.hidden?rect(dots):null,
                              controls:rect(root.querySelector('.wvHeroCommand'))[1],
                              viewport:innerHeight, clip:getComputedStyle(document.getElementById('catalog')).clipPath,
                              art:rect(artwork),artVisible:!!artwork&&getComputedStyle(artwork).visibility==='visible',
                              heroHeight:hero.offsetHeight,artHeight:artwork&&artwork.offsetHeight,
                              shelves:shelves.map(n=>[...rect(n),...rect(n.querySelector('h2'))]),
                              utility:rect(root.querySelector('.homeUtilities')),
                              tailTitle:rect(shelves[shelves.length-1].querySelector('h2'))};
                    }""")
                page.wait_for_function("document.querySelectorAll('.wvPivotShelf').length >= 2")
                normal=measure()
                self.assertEqual(normal['clip'],'none')
                # Keep the same gap below the final control row, now the dots.
                self.assertIsNotNone(normal['dots'],normal)
                self.assertGreater(normal['dots'][0],normal['actions'],normal)
                gap=normal['shelves'][0][2]-normal['controls']
                self.assertGreaterEqual(gap,16,normal)
                self.assertLessEqual(gap,28,normal)
                self.assertLessEqual(normal['shelves'][0][1],height+.6,normal)
                self.assertLessEqual(normal['shelves'][1][3],height+.6,normal)
                self.assertLessEqual(height-normal['shelves'][1][3],18,normal)
                self.assertGreater(normal['art'][1],normal['shelves'][0][2],normal)
                page.locator('#topNav [data-nav=home]').focus()
                page.keyboard.press('ArrowDown')
                expect_home_focus(page.locator('.homeHero .heroActions .primary'))
                page.keyboard.press('ArrowDown')
                expect_home_focus(page.locator('.rankRail').first.locator('.tile').first)
                page.wait_for_function("""()=>document.body.classList.contains('wvHomeShelves')&&
                   !document.querySelector('.wvHomeView').getAnimations().some(a=>a.playState==='running')""")
                pair=measure()
                self.assertEqual(pair['clip'],f"inset({int(pair['bar'])}px 0px 0px)",pair)
                self.assertGreaterEqual(pair['shelves'][0][2]-pair['bar'],8,pair)
                self.assertLessEqual(pair['shelves'][0][2]-pair['bar'],14.5,pair)
                self.assertFalse(pair['artVisible'],pair)
                self.assertEqual((pair['heroHeight'],pair['artHeight']),
                                 (normal['heroHeight'],normal['artHeight']),pair)
                self.assertAlmostEqual(pair['shelves'][1][1],height,delta=2)
                self.assertGreaterEqual(pair['shelves'][0][0],pair['bar']-1,pair)
                expect(page.locator('.homeUtilities')).to_have_count(0)
                last_shelf=page.locator('.wvPivotShelf').last
                for _ in range(page.locator('.wvPivotShelf').count()+2):
                    if last_shelf.locator('.tile.tv-focused').count():
                        break
                    page.keyboard.press('ArrowDown')
                    page.wait_for_timeout(50)
                expect(last_shelf.locator('.tile.tv-focused')).to_have_count(1)
                page.wait_for_function("""()=>!document.querySelector('.wvHomeView').getAnimations()
                    .some(a=>a.playState==='running')""")
                tail=measure()
                self.assertGreaterEqual(tail['shelves'][-1][0],tail['bar']-1,tail)
                self.assertLessEqual(tail['shelves'][-1][1],height+1,tail)
                self.assertGreaterEqual(tail['tailTitle'][0],tail['bar']+8,tail)
                self.assertIsNone(tail['utility'],tail)
                page.close()

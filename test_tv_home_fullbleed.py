"""Full-bleed artwork and safe interactive content on the actual MSX Home."""
import json
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus
import test_tv_home_profile_cache as fixture


class HomeFullbleedTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_backdrop_is_viewport_wide_behind_toolbar_and_hidden_on_shelves(self):
        for width, height in ((1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.open_page(reduced_motion='reduce')
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                page.goto(self.origin+'/tv?from=msx')
                self.home(page)
                header=page.locator('.stage>.top')
                hero=page.locator('.homeHero')
                art=hero.locator('.wvHeroBackdrop.wvHeroOn')
                expect(art).to_be_visible()
                box=art.evaluate("""img=>{
                    const hero=img.closest('.homeHero'), header=document.querySelector('.stage>.top');
                    const r=img.getBoundingClientRect(), bar=header.getBoundingClientRect();
                    const style=getComputedStyle(img), h=getComputedStyle(hero), top=getComputedStyle(header);
                    const text=hero.querySelector('.heroInfoLine').getBoundingClientRect();
                    const hit=document.elementFromPoint(innerWidth-3,bar.top+4);
                    return {top:r.top,left:r.left,right:r.right,bottom:r.bottom,viewport:innerWidth,
                            underToolbar:!!hit&&header.contains(hit),barBottom:bar.bottom,
                            barBackground:top.backgroundColor,textTop:text.top,heroOverflow:h.overflow,
                            marginLeft:h.marginLeft,marginRight:h.marginRight,radius:h.borderTopRightRadius,
                            fit:style.objectFit,position:style.objectPosition};
                }""")
                self.assertLessEqual(box['top'],0,box)
                self.assertLessEqual(box['left'],0,box)
                self.assertGreaterEqual(box['right'],box['viewport'],box)
                self.assertGreater(box['bottom'],box['barBottom'],box)
                self.assertTrue(box['underToolbar'],box)
                self.assertEqual(box['barBackground'],'rgba(0, 0, 0, 0)',box)
                self.assertGreaterEqual(box['textTop'],box['barBottom']+12,box)
                self.assertEqual((box['heroOverflow'],box['marginLeft'],box['marginRight'],box['radius']),
                                 ('visible','0px','0px','0px'),box)
                self.assertEqual((box['fit'],box['position']),('cover','50% 20%'),box)

                page.locator('#topNav [data-nav=home]').focus()
                page.keyboard.press('ArrowDown')
                expect_home_focus(hero.locator('.heroActions .primary'))
                page.keyboard.press('ArrowDown')
                expect_home_focus(page.locator('.rankRail').first.locator('.tile').first)
                expect(header).to_have_css('background-color','rgb(11, 14, 23)')
                covers=page.evaluate("""()=>{
                    const viewport=document.getElementById('catalog'),bar=document.querySelector('.stage>.top').getBoundingClientRect();
                    const artwork=document.querySelector('.wvHeroBackdrop.wvHeroOn').getBoundingClientRect();
                    const rows=[...document.querySelectorAll('.wvPivotShelf')].slice(0,2).map(e=>e.getBoundingClientRect());
                    return {bar:bar.bottom,art:artwork.bottom,
                        clipped:getComputedStyle(viewport).clipPath.startsWith('inset(')||viewport.getBoundingClientRect().top>=bar.bottom-.5,
                        rows:rows.map(r=>[r.top,r.bottom]),height:innerHeight};
                }""")
                expect(hero).to_have_css('visibility', 'hidden')
                self.assertLessEqual(covers['art'],covers['bar']+40,covers)
                self.assertTrue(covers['clipped'],covers)
                self.assertEqual(len(covers['rows']),2,covers)
                self.assertTrue(all(a>=covers['bar']-1 and b<=covers['height']+1 for a,b in covers['rows']),covers)
                page.close()

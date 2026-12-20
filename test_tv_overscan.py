"""Remote TV header and Home content fit the safe viewport at common TV sizes."""
import json
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus

import test_tv_home_profile_cache as home_fixture


class TvOverscanTests(unittest.TestCase):
    setUp=home_fixture.HomeTvProfileCacheTests.setUp
    open_page=home_fixture.HomeTvProfileCacheTests.open_page
    home=home_fixture.HomeTvProfileCacheTests.home

    def test_remote_safe_viewport(self):
        for width,height in ((960,540),(1280,720),(1366,768),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                page.goto(self.origin+'/tv?from=msx')
                self.home(page)
                spec=page.locator('meta[name=viewport]').get_attribute('content')
                self.assertEqual(set(x.strip() for x in spec.split(',')),
                                 {'width=device-width','initial-scale=1','maximum-scale=1','user-scalable=no'})
                hero=page.locator('.homeHero')
                # A two-line headline and visible validity pill exercise the
                # background layer independently of the safe interactive area.
                hero.locator('h1').evaluate("n=>n.textContent='HOMEM-ARANHA UM NOVO DIA COM UMA LONGA HISTÓRIA NA CIDADE'")
                badge=page.locator('#expiryNotice')
                badge.evaluate("e=>{e.hidden=false;e.textContent='Vence em 3650 dias'}")
                def verify_toolbar():
                    rows=page.evaluate("""()=>{
                      const selectors=['.top .brand','#topNav button','#refresh','#expiryNotice','#topClock',
                                       '#searchShortcut','#settingsShortcut','#profileShortcut'];
                      return selectors.flatMap(selector=>Array.from(document.querySelectorAll(selector),
                        n=>{const b=n.getBoundingClientRect(),s=getComputedStyle(n);
                            return {name:n.id||n.textContent.trim(),left:b.left,right:b.right,
                                    width:b.width,client:n.clientWidth,scroll:n.scrollWidth,
                                    visible:s.visibility==='visible'&&s.display!=='none'}}))
                    }""")
                    self.assertGreaterEqual(rows[0]['left'],width*.02-1)
                    self.assertLessEqual(rows[-1]['right'],width-max(12,width*.02-1))
                    for row in rows:
                        self.assertTrue(row['visible'] and row['width']>0,row)
                        self.assertLessEqual(row['scroll'],row['client']+1,row)
                    self.assertTrue(all(a['right']<=b['left']+1 for a,b in zip(rows,rows[1:])),rows)
                verify_toolbar()
                header=page.locator('.stage>.top')
                top=header.evaluate('n=>n.getBoundingClientRect().bottom')
                actions=hero.locator('.wvHeroCommand')
                box=actions.bounding_box()
                self.assertGreaterEqual(hero.locator('h1').bounding_box()['y'],top+12)
                self.assertGreaterEqual(box['x'],width*.02)
                self.assertLessEqual(box['x']+box['width'],width-12)
                self.assertLessEqual(box['y']+box['height'],hero.evaluate('n=>n.getBoundingClientRect().bottom')-2)

                home=page.locator('#topNav [data-nav=home]')
                home.focus()
                page.keyboard.press('ArrowDown')
                expect_home_focus(hero.locator('.heroActions .primary'))
                page.keyboard.press('ArrowDown')
                first=page.locator('.rankRail').first.locator('.tile').first
                expect_home_focus(first)
                page.wait_for_function("""()=>!document.querySelector('.wvHomeView')
                     .getAnimations().some(a=>a.playState==='running')""")
                poster=first.locator('.poster')
                self.assertTrue(poster.evaluate("n=>getComputedStyle(n,'::after').borderTopWidth==='4px'&&getComputedStyle(n,'::after').borderTopColor==='rgb(255, 255, 255)'"))
                rect=poster.bounding_box()
                self.assertGreaterEqual(rect['y'],top)
                self.assertLessEqual(rect['y']+rect['height'],height-2)
                self.assertGreaterEqual(rect['x'],width*.02)
                self.assertLessEqual(rect['x']+rect['width'],width-12)
                for control in ('#refresh','#searchShortcut','#settingsShortcut','#profileShortcut'):
                    button=page.locator(control)
                    button.focus()
                    expect(button).to_be_focused()
                    expect(button).to_have_css('outline-width','4px')
                page.locator('#settingsShortcut').click()
                expect(page.get_by_role('heading',name='Configurações')).to_be_visible()
                verify_toolbar()
                page.close()

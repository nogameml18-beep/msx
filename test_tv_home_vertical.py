"""Home camera behavior on the real HTML route in Chromium."""
from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus
import unittest

import test_tv_home_profile_cache as cache_tests
import test_tv_focus as focus_tests


class HomeVerticalTests(unittest.TestCase):
    open_page = cache_tests.HomeTvProfileCacheTests.open_page
    checkpoint = cache_tests.HomeTvProfileCacheTests.checkpoint
    seed = cache_tests.HomeTvProfileCacheTests.seed
    home = cache_tests.HomeTvProfileCacheTests.home

    def setUp(self):
        cache_tests.HomeTvProfileCacheTests.setUp(self)
        self.seed()

    def test_vertical_focus_and_camera(self):
        page = self.page
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        expect(page.locator('.continueTile')).to_have_count(1)
        header = page.locator('#topNav [data-nav=home]')
        track = page.locator('.wvHomeView')
        hero = page.locator('.homeHero .heroActions .primary')
        press = page.keyboard.press
        for width,height in ((1280,720),(1920,1080)):
            with self.subTest(width=width):
                page.set_viewport_size({'width':width,'height':height})
                header.focus()
                expect(track).to_have_css('will-change','auto')
                expect(page.locator('#catalog')).to_have_css('position','fixed')
                expect(page.locator('#catalog')).to_have_css('overflow-y','clip')
                page.evaluate("""() => {
                    window.rows = [...document.querySelectorAll('.wvHomeView .rail,.wvHomeView .continueRail,.homeUtilities section')];
                    window.cards = window.rows.map(row=>[...row.children]);
                    window.smoothCalls=0;
                    window.nativeIntoView ||= Element.prototype.scrollIntoView;
                    Element.prototype.scrollIntoView=function(opts){
                      if(opts&&opts.behavior==='smooth')window.smoothCalls++;
                      return window.nativeIntoView.apply(this,arguments);
                    };
                }""")
                targets = [hero, page.locator('.continueTile'),
                           *[page.locator('.homeSection').nth(i).locator('.tile').first for i in range(3)],
                           page.locator('#wvSurpriseShortcut')]
                saved = page.locator('#wvLaterShortcut')
                for direction, itinerary in [('ArrowDown',targets),('ArrowUp',list(reversed(targets[:-1]))+[header])]:
                    for target in itinerary:
                        press(direction)
                        expect_home_focus(target)
                        page.wait_for_function("""() => {
                          const t=document.querySelector('.wvHomeView');
                          return !t.getAnimations().some(a=>a.playState==='running');
                        }""")
                        focus_tests.TvFocusTests.assert_cursor(self,page,target)
                        self.assertEqual(page.evaluate('document.scrollingElement.scrollTop + document.getElementById("catalog").scrollTop'),0)
                    if direction=='ArrowDown':
                        expect(track).to_have_css('transition-property','none')
                        self.assertLess(track.evaluate('t=>new DOMMatrix(getComputedStyle(t).transform).m42'),0)
                        press('ArrowRight')
                        expect_home_focus(saved)
                        focus_tests.TvFocusTests.assert_cursor(self,page,saved)
                        press('ArrowLeft')
                        expect_home_focus(targets[-1])
                self.assertEqual(track.evaluate('t=>new DOMMatrix(getComputedStyle(t).transform).m42'),0)
                self.assertEqual(page.evaluate("document.scrollingElement.scrollTop"),0)
                for key,target in [('ArrowDown',hero),('ArrowUp',header)]:
                    result=page.evaluate("""async key=>{
                      const anchor=document.activeElement,start=performance.now();
                      const original=Element.prototype.getBoundingClientRect;
                      let reads=0;
                      Element.prototype.getBoundingClientRect=function(){reads++;return original.apply(this,arguments)};
                      for(let n=0;n<12;n++)anchor.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
                      const inKey=reads;
                      Element.prototype.getBoundingClientRect=original;
                      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                      return {inKey,elapsed:performance.now()-start};
                    }""",key)
                    expect_home_focus(target)
                    self.assertEqual(result['inKey'],0)
                    self.assertLess(result['elapsed'],300)
                    print(f" Home {width}x{height} {key}: {result['elapsed']:.1f} ms to two frames, layout reads in dispatch: {result['inKey']}",flush=True)
                page.wait_for_function("new DOMMatrix(getComputedStyle(document.querySelector('.wvHomeView')).transform).m42===0")
                self.assertTrue(page.evaluate("""()=>!window.smoothCalls&&window.rows.every((r,i)=>r.isConnected&&
                    window.cards[i].every((n,j)=>r.children[j]===n))"""))
                self.assertTrue(page.evaluate("""()=>[document.querySelector('.top'),document.querySelector('.homeHero'),
                         ...document.querySelectorAll('.wvHomeView .tile')].every(n=>{
                          const s=getComputedStyle(n);
                          return (!s.backdropFilter||s.backdropFilter==='none')&&!s.filter.includes('blur(');
                         })"""))

    def test_personal_rows_reposition_camera_and_keep_focus_720p(self):
        self.check_personal_rows(1280,720)

    def test_personal_rows_reposition_camera_and_keep_focus_1080p(self):
        self.check_personal_rows(1920,1080)

    def check_personal_rows(self,width,height):
        # Each viewport gets a fresh account fixture. A localStorage write
        # must never resurrect an item deleted by the real cloud tombstone.
        page=self.page
        page.set_viewport_size({'width':width,'height':height})
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        shortcut=page.locator('#profileShortcut')
        shortcut.click()
        page.locator('.profileChoice').filter(has_text='Segundo').click()
        expect(page.locator('.continueName')).to_have_text('O Viajante')
        remove=page.locator('.resumeRemove')
        remove.focus()
        expect(page.locator('.wvHomeView')).to_have_css('will-change','auto')
        page.keyboard.press('Enter')
        expect(page.locator('.continueSection')).to_have_count(0)
        hero=page.locator('.homeHero .heroActions .primary')
        expect(hero).to_be_focused()
        page.keyboard.press('ArrowDown')
        tile=page.locator('.rankRail').first.locator('.tile').first
        expect_home_focus(tile)
        page.wait_for_function("!document.querySelector('.wvHomeView').getAnimations().some(a=>a.playState==='running')")
        focus_tests.TvFocusTests.assert_cursor(self,page,tile)
        shortcut.click()
        page.locator('.profileChoice').filter(has_text='Principal').click()
        expect(page.locator('.continueTile')).to_have_count(1)

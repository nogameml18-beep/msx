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
                    window.rows = [...document.querySelectorAll('.wvHomeView .rail,.wvHomeView .continueRail')];
                    window.cards = window.rows.map(row=>[...row.children]);
                    window.smoothCalls=0;
                    window.nativeIntoView ||= Element.prototype.scrollIntoView;
                    Element.prototype.scrollIntoView=function(opts){
                      if(opts&&opts.behavior==='smooth')window.smoothCalls++;
                      return window.nativeIntoView.apply(this,arguments);
                    };
                }""")
                targets = [hero, page.locator('.continueTile'),
                           *[section.locator('.tile').first for section in page.locator('.homeSection:has(.rail)').all()]]
                self.assertGreaterEqual(len(targets),5)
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
                        last_rail = targets[-1].locator('xpath=ancestor::*[contains(concat(" ",normalize-space(@class)," ")," rail ")][1]')
                        next_card = last_rail.locator('.tile').nth(1)
                        press('ArrowRight')
                        expect_home_focus(next_card)
                        focus_tests.TvFocusTests.assert_cursor(self,page,next_card)
                        press('ArrowLeft')
                        expect_home_focus(targets[-1])
                        # The compact Minha Lista action has no fake shelf,
                        # but remains accessible to the same virtual D-pad.
                        press('ArrowDown')
                        saved=page.locator('#wvLaterShortcut')
                        expect_home_focus(saved)
                        focus_tests.TvFocusTests.assert_cursor(self,page,saved)
                        self.assertEqual(page.evaluate('document.scrollingElement.scrollTop + document.getElementById("catalog").scrollTop'),0)
                        press('ArrowUp')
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

    def test_loaded_artwork_and_titles_survive_remote_round_trip_aftm(self):
        self.page=self.open_page(user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LMY47O) AppleWebKit/537.36 Chrome/59.0.3071.125 Safari/537.36 MSX')
        self.seed()
        page=self.page
        page.set_viewport_size({'width':960,'height':540})
        page.goto(self.origin+'/msx/cinema?from=msx')
        self.home(page)
        page.locator('#topNav [data-nav=home]').focus()
        page.keyboard.press('ArrowDown')
        expect_home_focus(page.locator('.homeHero .heroActions .primary'))
        page.keyboard.press('ArrowDown')
        cont=page.locator('.continueTile')
        expect_home_focus(cont)
        page.wait_for_function("""()=>{const image=document.querySelector('.continueArt img');
            return image&&image.complete&&image.naturalWidth>0}""")
        page.evaluate("""()=>{const image=document.querySelector('.continueArt img');
            window.contImage={node:image,src:image.getAttribute('src')};
            window.decoded=[];}""")
        sections=page.locator('.wvHomeView .homeSection')
        expect(sections.nth(2)).to_be_attached()
        targets=[sections.nth(i).locator('.tile').first for i in range(sections.count())]
        for target in targets:
            page.keyboard.press('ArrowDown')
            expect_home_focus(target)
            page.wait_for_function("""()=>!document.querySelector('.wvHomeView').getAnimations().some(a=>a.playState==='running')""")
            # Retain every cover that has actually decoded, not unvisited/deferred art.
            target.locator('.poster img').first.evaluate("""img=>new Promise((resolve,reject)=>{
                const at=performance.now();function poll(){if(img.complete&&img.naturalWidth>0)resolve();
                    else if(performance.now()-at>5000)reject(Error('Image never decoded'));else setTimeout(poll,30);}
                poll();})""")
            page.evaluate("""()=>document.querySelectorAll('.wvHomeView .homeSection .poster img').forEach(img=>{
                if(img.complete&&img.naturalWidth>0&&!window.decoded.some(x=>x.node===img))
                    window.decoded.push({node:img,src:img.getAttribute('src')});
            })""")
            self.assertTrue(page.evaluate("""()=>{const headings=[...document.querySelectorAll('.wvPivotShelf h2')];
                 return headings.length>=4&&headings.every((h,i)=>i===0||
                  headings[i-1].getBoundingClientRect().bottom<=h.getBoundingClientRect().top);}"""))
            self.assertEqual(page.evaluate('document.scrollingElement.scrollTop+document.getElementById("catalog").scrollTop'),0)
        # Let the off-camera scheduler run past its quiet window while Continue
        # remains clipped. The artwork's original src and node must survive.
        page.wait_for_timeout(500)
        self.assertTrue(page.evaluate("""()=>{const image=window.contImage;
            return image.node.isConnected&&image.src===image.node.getAttribute('src')&&image.node.naturalWidth>0;}"""))
        for target in list(reversed(targets[:-1]))+[cont]:
            page.keyboard.press('ArrowUp')
            expect_home_focus(target)
        page.wait_for_timeout(500)
        self.assertTrue(page.evaluate("""()=>window.decoded.length>=3&&
            window.decoded.every(i=>i.node.isConnected&&i.node.getAttribute('src')===i.src&&i.node.naturalWidth>0)
            &&getComputedStyle(window.contImage.node).visibility==='visible'"""))
        self.assertEqual(page.evaluate('document.scrollingElement.scrollTop+document.getElementById("catalog").scrollTop'),0)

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

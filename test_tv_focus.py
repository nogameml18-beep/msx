"""Smart TV focus indicators and D-pad topology in the real MSX /tv route."""
import re
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus


class TvFocusTests(unittest.TestCase):
    def assert_cursor(self, page, target):
        if target.evaluate("node=>!!node.closest('.wvHomeView,.stage>.top')"):
            expect_home_focus(target)
        else:
            expect(target).to_be_focused()
        expect(page.locator('.tv-focused')).to_have_count(1)
        expect(target).to_have_class(re.compile(r'\btv-focused\b'))
        if target.evaluate("node=>!!node.closest('.wvHomeView')"):
            page.evaluate("() => new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
            page.wait_for_function("""() => {const focus=document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement;const view=focus.closest('.wvHomeView');
              const track=focus.closest('.wvPivotTrack');return [view,track].every(node=>!node||
                !node.getAnimations().some(a=>a.playState==='running'));}""")
        state = target.evaluate("""e=>{
          const art=e.querySelector('.poster,.continueArt')||e,s=getComputedStyle(art),b=art.getBoundingClientRect();
          const parent=e.closest('.rail,.continueRail,.liveScroll,.wvDayPrograms,.wvQualityChoices');
          const box=parent&&parent.getBoundingClientRect();
          return {rect:b.toJSON(),port:box&&box.toJSON(),width:parseFloat(s.outlineWidth),color:s.outlineColor,visible:b.width>0&&b.height>0&&
            b.left>=-1&&b.top>=-1&&b.right<=innerWidth+1&&b.bottom<=innerHeight+1&&
            (!box||b.left>=box.left-1&&b.right<=box.right+1&&b.top>=box.top-1&&b.bottom<=box.bottom+1)};
        }""")
        self.assertGreaterEqual(state['width'],3)
        self.assertEqual(state['color'], 'rgb(203, 154, 255)' if target.evaluate("node=>!!node.closest('.stage>.top')") else 'rgb(255, 255, 255)')
        self.assertTrue(state['visible'],state)

    def test_cursor_across_tv_areas_and_stable_navigation(self):
        from test_tv_home_controls import HomeTvControlsTests
        HomeTvControlsTests.setUp(self)
        page=self.page
        press=page.keyboard.press
        for width,height in ((1280,720),(1920,1080)):
            with self.subTest(width=width):
                page.set_viewport_size({'width':width,'height':height})
                nav=page.locator('#topNav')
                nav.locator('[data-nav=home]').focus()
                self.assert_cursor(page,nav.locator('[data-nav=home]'))
                for selector in ('#searchShortcut','#refresh','#settingsShortcut','#profileShortcut'):
                    button=page.locator(selector);button.focus();self.assert_cursor(page,button)
                nav.locator('[data-nav=home]').focus();press('ArrowDown')
                hero=page.locator('.homeHero .heroActions .primary')
                self.assert_cursor(page,hero)
                press('ArrowDown')
                first_rail=page.locator('.rankRail').first
                tiles=first_rail.locator('.tile')
                self.assert_cursor(page,tiles.first if width==1280 else first_rail.locator('.tile.tv-focused'))
                tiles.first.focus()
                self.assert_cursor(page,tiles.first)
                result=page.evaluate("""async()=>{
                  const area=document.querySelector('.rankRail'),rail=area.querySelector('.wvPivotTrack')||area,nodes=Array.from(rail.children);
                  let smooth=0;const native=Element.prototype.scrollIntoView;
                  Element.prototype.scrollIntoView=function(o){if(o&&o.behavior==='smooth')smooth++;return native.apply(this,arguments)};
                  const anchor=document.activeElement;
                  for(let n=0;n<10;n++)anchor.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}));
                  await new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok)));
                  Element.prototype.scrollIntoView=native;
                  return {same:nodes.every((e,i)=>rail.children[i]===e),smooth};
                }""")
                self.assertEqual(result,{'same':True,'smooth':0})
                self.assert_cursor(page,tiles.nth(1))
                tiles.first.focus()
                page.evaluate('''async()=>{
                  const e=document.activeElement,ev=(type,repeat)=>new KeyboardEvent(type,{key:'ArrowRight',repeat,bubbles:true,cancelable:true});
                  e.dispatchEvent(ev('keydown',false));
                  for(let i=0;i<18;i++)e.dispatchEvent(ev('keydown',true));
                  e.dispatchEvent(ev('keyup',false));
                  await new Promise(done=>setTimeout(done,120));
                }''')
                self.assert_cursor(page,tiles.nth(1))
                tiles.last.focus()
                # An asynchronous replacement must restore the equivalent card.
                # A new card from SWR has no transient cursor attributes.
                # Copying them makes the assertion race the repair frame.
                tiles.last.evaluate('''e=>{
                  const card=e.cloneNode(true);
                  card.removeAttribute('data-tv-focus');
                  card.classList.remove('tv-focused','tv-poster-focused');
                  e.replaceWith(card);
                }''')
                self.assert_cursor(page,tiles.last)
                press('ArrowUp')
                self.assert_cursor(page,hero)
                page.locator('#settingsShortcut').focus();press('Enter')
                expect(page.get_by_role('heading',name='Configurações')).to_be_visible()
                focus=page.locator('#content button').first
                focus.focus();self.assert_cursor(page,focus)
                press('Escape')
                self.assert_cursor(page,page.locator('#settingsShortcut'))
                expect(page.locator('.homeHero h1')).to_be_visible()
                page.locator('#profileShortcut').focus();press('Enter')
                profile=page.locator('.profileChoice').first
                profile.focus();self.assert_cursor(page,profile)
                press('Escape')
                for route in ('movie','series'):
                    nav.locator('[data-nav='+route+']').click()
                    tile=page.locator('.wvVodCatalog .wvVodCard').first
                    tile.focus();self.assert_cursor(page,tile)
                    press('Escape')
                    self.assert_cursor(page,nav.locator('[data-nav='+route+']'))
                    press('Escape')
                    self.assert_cursor(page,nav.locator('[data-nav=home]'))
                nav.locator('[data-nav=live]').click()
                cat=page.locator('.liveCategories .categoryButton').first
                cat.focus();self.assert_cursor(page,cat)
                channels=page.locator('.liveChannels .channelButton')
                expect(channels.first).to_be_visible()
                press('ArrowRight')
                active=page.locator('.liveChannels .channelButton:focus')
                self.assert_cursor(page,active)
                snapshot=channels.first.element_handle()
                for _ in range(5):
                    press('ArrowDown');press('ArrowUp')
                self.assertTrue(channels.first.evaluate('(n,old)=>n===old',snapshot))
                press('ArrowRight')
                self.assert_cursor(page,page.locator('.wvUnifiedActions button').first)
                press('ArrowRight')
                guide=page.locator('.wvUnifiedActions button').last
                self.assert_cursor(page,guide)
                press('Enter')
                expect(page.get_by_role('dialog',name='Programação')).to_be_visible()
                self.assert_cursor(page,page.locator('#wvEpgFull button:focus'))
                press('Escape')
                self.assert_cursor(page,guide)
                press('Escape');press('Enter')
                # Selecting Ao vivo again closes its menu; use header navigation to Home.
                press('Escape');nav.locator('[data-nav=home]').click()
                expect(page.locator('.homeHero h1')).to_be_visible()

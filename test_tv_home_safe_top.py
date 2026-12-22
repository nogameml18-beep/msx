"""Geometry at the two supported TV resolutions on the actual MSX route."""
import json
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus
import test_tv_home_profile_cache as home_fixture


class HomeSafeTopTests(unittest.TestCase):
    open_page = home_fixture.HomeTvProfileCacheTests.open_page
    home = home_fixture.HomeTvProfileCacheTests.home

    def setUp(self):
        home_fixture.HomeTvProfileCacheTests.setUp(self)

    def test_hero_toolbar_clipping_and_secondary_headings(self):
        for width, height in ((1280,720), (1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                page.goto(self.origin+'/tv?from=msx')
                self.home(page)
                expect(page.locator('.wvGranted')).to_have_count(0)
                hero=page.locator('.homeHero')
                header=page.locator('.stage>.top')
                hero.locator('h1').evaluate("h=>h.textContent='HOMEM-ARANHA UM NOVO DIA COM UMA LONGA HISTÓRIA NA CIDADE'")
                self.assertTrue(hero.locator('h1').evaluate("""n=>{
                    const s=getComputedStyle(n);return n.offsetHeight>=1.8*parseFloat(s.lineHeight);
                }"""),'fixture failed to exercise a two-line title')
                bounds=page.evaluate("""()=>{
                    const header=document.querySelector('.stage>.top').getBoundingClientRect();
                    const rect=s=>document.querySelector(s).getBoundingClientRect();
                    return [header.bottom,header.height,rect('.homeHero .heroInfoLine').top,rect('.homeHero h1').top,rect('.homeHero .heroActions').bottom,rect('.homeHero').bottom]
                }""")
                self.assertGreaterEqual(bounds[1],64,bounds)
                self.assertLessEqual(bounds[1],72,bounds)
                self.assertGreaterEqual(bounds[2],bounds[0]+16,bounds)
                self.assertGreaterEqual(bounds[3],bounds[0]+16,bounds)
                self.assertLessEqual(bounds[4],bounds[5]-2,bounds)

                notice=page.locator('#expiryNotice')
                notice.evaluate("""e=>{e.hidden=false;e.textContent=
                    'Renove a sua assinatura 31/12/2026 para continuar assistindo ao catálogo'}""")
                for name in ('#searchShortcut','#refresh','#settingsShortcut','#profileShortcut'):
                    button=page.locator(name)
                    b=button.evaluate("""n=>{const r=n.getBoundingClientRect(),s=getComputedStyle(n);
                       return [r.left,r.right,r.width,s.display,+s.opacity,innerWidth]}""")
                    self.assertGreaterEqual(b[0],4,(name,b))
                    self.assertLessEqual(b[1],b[5]-4,(name,b))
                    self.assertGreater(b[2],0,(name,b))
                    self.assertNotEqual(b[3],'none',(name,b))
                    self.assertGreater(b[4],0,(name,b))
                    button.focus()
                    expect(button).to_be_focused()
                    expect(button).to_have_css('outline-width','4px')
                notice.evaluate('e=>e.hidden=true')
                topnav=page.locator('#topNav [data-nav=home]')
                topnav.focus()
                page.keyboard.press('ArrowDown')
                expect_home_focus(hero.locator('.heroActions .primary'))
                page.keyboard.press('ArrowDown')
                first=page.locator('.rankRail').first.locator('.tile').first
                expect_home_focus(first)
                page.wait_for_function("""() => !document.querySelector('.wvHomeView')
                  .getAnimations().some(a=>a.playState==='running')""")
                clipped=page.evaluate("""()=>{
                   const h=document.querySelector('.stage>.top'), c=document.getElementById('catalog'),
                         hbox=h.getBoundingClientRect(), box=c.getBoundingClientRect();
                   const above=[42,innerWidth*.40,innerWidth*.77].every(x=>{
                     const e=document.elementFromPoint(x,hbox.bottom-3);return !!e&&!c.contains(e);
                   });
                   const section=document.querySelector('.homeRankings .homeSection').getBoundingClientRect(),
                         clip=getComputedStyle(c).clipPath;
                   return {above,clip,hardTop:box.top>=hbox.bottom-1,
                           opaque:getComputedStyle(h).backgroundColor==='rgb(11, 14, 23)',
                           first:section.top,top:hbox.bottom};
                }""")
                self.assertTrue(clipped['above'] and clipped['opaque'],clipped)
                self.assertTrue(clipped['hardTop'] or clipped['clip'].startswith('inset('),clipped)
                self.assertGreaterEqual(clipped['first'],clipped['top']-1,clipped)
                for shelf in page.locator('.homeRankings .homeSection:has(.rankRail)').all():
                    self.assertTrue(shelf.evaluate("""n=>{
                      const r=n.getBoundingClientRect(),h=document.querySelector('.stage>.top').getBoundingClientRect();
                      return r.top>=h.bottom-1&&r.bottom<=innerHeight+1;
                    }"""))
                self.assertEqual(first.locator('.poster').evaluate('n=>getComputedStyle(n).outlineWidth'),'4px')
                page.evaluate("""()=>{
                  const layer=document.querySelector('.wvHomeView'),port=document.getElementById('catalog');
                  const time=performance.now();window.safeFrames=[];
                  function inspect(){
                    const y=new DOMMatrix(getComputedStyle(layer).transform).m42;
                    window.safeFrames.push([y,getComputedStyle(port).clipPath]);
                    if(performance.now()-time<350)requestAnimationFrame(inspect);
                  }
                  requestAnimationFrame(inspect);
                }""")
                page.keyboard.press('ArrowUp')
                expect_home_focus(hero.locator('.heroActions .primary'))
                page.wait_for_function("""() => new DOMMatrix(getComputedStyle(
                    document.querySelector('.wvHomeView')).transform).m42===0""")
                expect(page.locator('#catalog')).to_have_css('clip-path','none')
                self.assertTrue(page.evaluate("safeFrames.some(([y])=>y<-.5)&&safeFrames.every(([y,clip])=>y>=-.5||clip.startsWith('inset('))"))

                expect(page.locator('#wvSurpriseShortcut')).to_have_count(0)
                for shortcut,title in (('#wvLaterShortcut','Assistir mais tarde'),):
                    button=page.locator(shortcut)
                    button.focus()
                    page.keyboard.press('Enter')
                    head=page.get_by_role('heading',name=title,exact=True)
                    expect(head).to_be_visible()
                    self.assertGreaterEqual(head.evaluate('n=>n.getBoundingClientRect().top'),
                        header.evaluate('n=>n.getBoundingClientRect().bottom')+8)
                    expect(header).to_have_css('background-color','rgb(0, 0, 0)')
                    page.keyboard.press('Escape')
                    expect(button).to_be_focused()
                    expect(hero).to_have_css('visibility', 'hidden')
                    expect(page.locator('.rankRail')).to_have_count(2)
                    page.keyboard.press('Escape')
                    expect(hero).to_be_visible()
                page.locator('#profileShortcut').click()
                page.locator('.profilePersonal button').filter(has_text='Vistos por último').click()
                head=page.get_by_role('heading',name='Vistos por último',exact=True)
                expect(head).to_be_visible()
                self.assertGreaterEqual(head.evaluate('n=>n.getBoundingClientRect().top'),
                    header.evaluate('n=>n.getBoundingClientRect().bottom')+8)
                page.close()

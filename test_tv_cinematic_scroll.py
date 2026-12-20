"""D-Pad geometry and real CSS on the two shared TV routes under CDP 4× CPU."""
import itertools
import json
import statistics
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus, expect_catalog_focus
import test_tv_home_profile_cache as fixture


class CinematicScrollTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_cinematic_scroll_on_both_tv_entries(self):
        sizes = ((960, 540), (1280, 720), (1920, 1080))
        for path, (width, height) in itertools.product(('/tv?from=msx', '/tv'), sizes):
            with self.subTest(path=path, size=(width, height)):
                ua = 'SMART-TV Tizen MSX' if '?from=msx' in path else 'Mozilla/5.0 Android TV Chrome/120.0.0.0'
                page = self.open_page(user_agent=ua)
                page.set_viewport_size({'width': width, 'height': height})
                token = json.dumps(self.device['token'])
                page.add_init_script(f'localStorage.setItem("wv_native_token",{token});'
                                     f'localStorage.setItem("wv_device_token",{token});')
                page.goto(self.origin + path)
                self.home(page)
                page.context.new_cdp_session(page).send('Emulation.setCPUThrottlingRate', {'rate': 4})
                self.check_home(page, path, width)
                self.check_catalog(page, 'movie')
                self.check_catalog(page, 'series')
                page.close()

    def check_home(self, page, path, width):
        hero = page.locator('.homeHero')
        primary = hero.locator('.heroActions .primary')
        track = page.locator('.wvHomeView')
        rows = track.locator('.wvPivotShelf')
        self.assertGreaterEqual(rows.count(), 2)
        # Compare layout coordinates (not moving visual coordinates).
        geometry = """()=>[document.querySelector('.homeHero').offsetHeight,
          ...[...document.querySelectorAll('.wvPivotShelf')].map(e=>e.offsetTop)]"""
        initial = page.evaluate(geometry)
        # A different slide must not change the vertical anchor cache.
        previous_title = hero.locator('h1').evaluate("""h=>{
          const old=h.textContent;
          h.textContent='UM TÍTULO MUITO MAIS LONGO EM DUAS LINHAS PARA O TESTE DA GEOMETRIA DO CATÁLOGO';
          return old;
        }""")
        self.assertEqual(initial, page.evaluate(geometry))
        hero.locator('h1').evaluate('(h,title)=>h.textContent=title', previous_title)

        styles = page.evaluate("""()=>{
          const bg=getComputedStyle(document.body), plane=getComputedStyle(document.body,'::before'),
                refresh=document.querySelector('#refresh');
          return [bg.backgroundImage,plane.content,plane.position,plane.animationName,
            getComputedStyle(refresh,'::after').animationName,refresh.getAnimations({subtree:true}).length];
        }""")
        self.assertIn('linear-gradient', styles[0])
        self.assertEqual(styles[0].count('gradient('), 1)
        self.assertEqual(styles[1:], ['none', 'static', 'none', 'none', 0])
        page.locator('#topNav [data-nav=home]').focus()
        page.keyboard.press('ArrowDown')
        expect_home_focus(primary)
        # Real computed foreground/background and plate, not theme constants
        # alone. The white focus border is checked frame by frame below.
        contrast = page.evaluate(r'''()=>{
          const b=document.querySelector('.homeHero .heroActions .primary');
          const card=document.querySelector('.homeUtilities>section');
          function rgb(value){return value.match(/[\d.]+/g).slice(0,3).map(Number)}
          function lum(value){
            return rgb(value).map(x=>x/255).map(x=>x<=.04045?x/12.92:Math.pow((x+.055)/1.055,2.4))
              .reduce((n,x,i)=>n+x*[.2126,.7152,.0722][i],0);
          }
          return [[b,b],[card.querySelector('h2'),card],[card.querySelector('p'),card]].map(([text,back])=>{
            const values=[lum(getComputedStyle(text).color),lum(getComputedStyle(back).backgroundColor)].sort((a,b)=>b-a);
            return (values[0]+.05)/(values[1]+.05);
          });
        }''')
        self.assertTrue(all(ratio >= 7 for ratio in contrast), contrast)
        for row in rows.all():
            page.keyboard.press('ArrowDown')
            expect(row.locator('.tv-focused')).to_have_count(1)
            self.settled(track)
            header = page.locator('.stage>.top')
            expect(header).to_have_css('background-color','rgb(17, 22, 43)')
            expect(header).to_have_css('backdrop-filter','none')
            self.assertTrue(row.locator('h2').evaluate("""n=>n.getBoundingClientRect().top>=
                document.querySelector('.stage>.top').getBoundingClientRect().bottom+2"""))
            self.assertEqual(page.evaluate(geometry), initial)
            expect(hero).to_have_css('visibility','hidden')
        for row in list(reversed(rows.all()))[1:]:
            page.keyboard.press('ArrowUp')
            expect(row.locator('.tv-focused')).to_have_count(1)
        page.keyboard.press('ArrowUp')
        expect_home_focus(primary)
        self.settled(track)
        first_row = rows.first
        tiles = first_row.locator('.wvPivotTrack .tile')
        page.keyboard.press('ArrowDown')
        expect_home_focus(tiles.first)
        self.settled(track)
        expect(track).to_have_css('transition-duration', '0s')
        frame_gaps = page.evaluate("""async()=>{
          const effective=()=>document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement;
          const frames=[], rail=effective().closest('.rail'), holders=[...rail.querySelectorAll('.tile')];
          let reads=0,smooth=0;
          const rect=Element.prototype.getBoundingClientRect, scroll=Element.prototype.scrollIntoView;
          for (const key of [...Array(9).fill('ArrowRight'),...Array(9).fill('ArrowLeft')]) {
            Element.prototype.getBoundingClientRect=function(){reads++;return rect.apply(this,arguments)};
            Element.prototype.scrollIntoView=function(options){if(options&&options.behavior==='smooth')smooth++;return scroll.apply(this,arguments)};
            try {document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));}
            finally {Element.prototype.getBoundingClientRect=rect;Element.prototype.scrollIntoView=scroll;}
            await new Promise(done=>requestAnimationFrame(at=>{
              const active=effective(), art=active.querySelector('.poster');
              const box=art&&rect.call(art), clip=rect.call(rail);
              frames.push({at,index:holders.indexOf(active),marked:art&&
                getComputedStyle(art,'::after').borderTopColor==='rgb(255, 255, 255)',
                inside:box&&box.left>=clip.left-1&&box.right<=clip.right+1});
              done();
            }));
          }
          return {frames,reads,smooth, scrollLeft:rail.scrollLeft, scrollTop:document.getElementById('catalog').scrollTop};
        }""")
        frames = frame_gaps['frames']
        self.assertEqual([f['index'] for f in frames], list(range(1,10))+list(range(8,-1,-1)))
        self.assertTrue(all(f['marked'] and f['inside'] for f in frames), frames)
        self.assertEqual([frame_gaps[k] for k in ('reads','smooth','scrollLeft','scrollTop')], [0]*4, frame_gaps)
        gaps = [b['at']-a['at'] for a,b in zip(frames,frames[1:])]
        print(f'4× {path} {width}: Home mediana={statistics.median(gaps):.1f} ms, máximo={max(gaps):.1f} ms')
        self.assertLess(statistics.median(gaps), 35)
        self.assertLess(max(gaps), 120)

    def settled(self, track):
        track.evaluate("""async n=>{await Promise.all(n.getAnimations().map(a=>a.finished.catch(()=>{})))}""")

    def check_catalog(self, page, kind):
        if page.locator('.wvVodCatalog').count():
            page.keyboard.press('Escape')
        page.locator(f'#topNav [data-nav={kind}]').click()
        vod = page.locator('.wvVodCatalog')
        first = vod.locator('[data-vod-index="0"]')
        vod.locator('[data-vod-category=all]').focus()
        page.keyboard.press('ArrowRight')
        expect_catalog_focus(first)
        viewport = vod.locator('.wvVodViewport')
        for index in (6, 12, 6, 0):
            press = 'ArrowDown' if index > int(page.evaluate("(document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement).dataset.vodIndex")) else 'ArrowUp'
            page.keyboard.press(press)
            expect_catalog_focus(vod.locator(f'[data-vod-index="{index}"]'))
        track = vod.locator('.wvVodTrack')
        self.assertIn('translate3d', track.evaluate('n=>n.style.transform'))
        expect(track).to_have_css('transition-duration', '0s' if page.evaluate("document.body.classList.contains('wv-tv-ultra')") else '0.072s')
        expect(track).to_have_css('will-change','auto')
        self.assertEqual(viewport.evaluate('n=>n.scrollTop'), 0)
        self.assertLessEqual(vod.locator('.wvVodCard').count(), 42)

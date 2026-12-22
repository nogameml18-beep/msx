"""Chromium regressions for the Home Cinema Pivot on the actual MSX HTML route."""
import json
import re
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus

import test_tv_home_profile_cache as home_fixture


class CinemaPivotTests(unittest.TestCase):
    open_page = home_fixture.HomeTvProfileCacheTests.open_page
    checkpoint = home_fixture.HomeTvProfileCacheTests.checkpoint
    seed = home_fixture.HomeTvProfileCacheTests.seed
    home = home_fixture.HomeTvProfileCacheTests.home

    def setUp(self):
        home_fixture.HomeTvProfileCacheTests.setUp(self)

    def route_home(self, width, *, resume=False):
        page = self.open_page()
        page.set_viewport_size({'width': width, 'height': 720 if width == 1280 else 1080})
        if resume:
            self.page = page
            self.seed()
        else:
            page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        for rail in page.locator('.homeRankings .rankRail').all():
            expect(rail.locator('.tile')).to_have_count(10)
        page.wait_for_function('''key=>{const value=JSON.parse(localStorage.getItem(key)||'null');
          return value&&value.movie.length>=10&&value.series.length>=10}''',arg=self.snapshot_key)
        expect(page.locator('.wvGranted')).to_have_count(0)
        return page

    def settled(self, page, selector=None):
        page.wait_for_function("""selector=>{
          const layer=document.querySelector(selector||'.wvHomeView');
          return layer && [layer, ...layer.querySelectorAll('.wvPivotTrack')].every(e=>
            e.getAnimations().every(a=>a.playState!=='running'&&a.playState!=='pending'));
        }""", arg=selector)

    def shift(self, target, axis='x'):
        return target.evaluate("""(node,axis)=>{
          const value=getComputedStyle(node).transform;
          const matrix=new DOMMatrix(value==='none'?undefined:value);
          return axis==='x'?matrix.m41:matrix.m42;
        }""", axis)

    def focus(self, page, node):
        expect_home_focus(node)
        expect(page.locator('.tv-focused')).to_have_count(1)
        self.settled(page)
        stats = node.evaluate("""button=>{
          const poster=button.querySelector('.poster,.continueArt')||button;
          const rect=poster.getBoundingClientRect(),css=getComputedStyle(poster);
          const rail=button.closest('.rail,.continueRail');
          const clip=rail?rail.getBoundingClientRect():null,epsilon=1.5;
          return {width:css.outlineWidth,color:css.outlineColor,
            visible:rect.width>0&&rect.height>0&&rect.left>=-epsilon&&rect.top>=-epsilon&&
                rect.right<=innerWidth+epsilon&&rect.bottom<=innerHeight+epsilon&&
                (!clip||rect.left>=clip.left-epsilon&&rect.right<=clip.right+epsilon&&
                rect.top>=clip.top-epsilon&&rect.bottom<=clip.bottom+epsilon),
            x:rect.left,y:rect.top,rect:rect.toJSON(),clip:clip&&clip.toJSON()};
        }""")
        self.assertEqual(stats['width'],'4px',stats)
        self.assertEqual(stats['color'],'rgb(255, 255, 255)',stats)
        self.assertTrue(stats['visible'],stats)
        return stats

    def shelves_in_view(self, page, shelves):
        for section in shelves:
            bounds=section.evaluate("""e=>{
              const h=e.querySelector('h2').getBoundingClientRect(),b=e.getBoundingClientRect();
              const header=document.querySelector('.stage>.top').getBoundingClientRect();
              return [h.top,b.bottom,innerHeight,header.bottom];
            }""")
            self.assertGreaterEqual(bounds[0],bounds[3]-1.5,bounds)
            self.assertLessEqual(bounds[1],bounds[2]+1.5,bounds)

    def assert_rail(self, rail, tile_class='.tile'):
        expect(rail).to_have_attribute('data-wv-pivot',re.compile(r'.*'))
        expect(rail.locator(':scope > *')).to_have_count(1)
        track=rail.locator(':scope > .wvPivotTrack')
        expect(track).to_have_count(1)
        self.assertGreater(track.locator(tile_class).count(),0)
        self.assertRegex(rail.evaluate('n=>getComputedStyle(n).overflowX'),r'^(?:hidden|clip)$')
        return track

    def instrument(self, page):
        page.evaluate("""()=>{
          const view=document.querySelector('.wvHomeView');
          window.pivotLog={
            rails:[...view.querySelectorAll('.rail,.continueRail')].map(rail=>{
              const track=rail.querySelector('.wvPivotTrack');
              return {rail,track,cards:[...track.children]};
            }),
            smooth:0
          };
          const original=Element.prototype.scrollIntoView;
          Element.prototype.scrollIntoView=function(options){
            if(options&&options.behavior==='smooth')pivotLog.smooth++;
            return original.apply(this,arguments);
          };
        }""")

    def assert_stable(self, page):
        self.assertTrue(page.evaluate("""()=>pivotLog.smooth===0&&
          pivotLog.rails.every(({rail,track,cards})=>rail.isConnected&&track.parentNode===rail&&
            rail.children.length===1&&rail.scrollLeft===0&&cards.length===track.children.length&&
            cards.every((card,i)=>track.children[i]===card))"""))

    def burst(self, page, key, count=14):
        metrics=page.evaluate("""async ([key,count])=>{
          const anchor=document.activeElement,original=Element.prototype.getBoundingClientRect;
          const started=performance.now();let reads=0;
          Element.prototype.getBoundingClientRect=function(){
            reads++;return original.apply(this,arguments);
          };
          try{
            // One delivered input per presentation frame. Excess packets
            // in one frame are tested separately by the hardware battery.
            for(let i=0;i<count;i++){
              document.activeElement.dispatchEvent(new KeyboardEvent('keydown',
                {key,bubbles:true,cancelable:true}));
              await new Promise(done=>requestAnimationFrame(done));
            }
          }finally{Element.prototype.getBoundingClientRect=original}
          return {keydownReads:reads,elapsed:performance.now()-started};
        }""",[key,count])
        self.assertEqual(metrics['keydownReads'],0,metrics)
        self.assertLess(metrics['elapsed'],650,metrics)

    def test_pivot_geometry_focus_and_input_at_720p_and_1080p(self):
        for width in (1280,1920):
            with self.subTest(width=width):
                page=self.route_home(width)
                header=page.locator('#topNav [data-nav=home]')
                hero=page.locator('.homeHero')
                primary=hero.locator('.heroActions .primary')
                view=page.locator('.wvHomeView')
                movie=page.locator('.homeRankings .rankRail').first
                series=page.locator('.homeRankings .rankRail').last
                films=movie.locator('.tile')
                shows=series.locator('.tile')
                film_track=self.assert_rail(movie)
                series_track=self.assert_rail(series)
                sections=page.locator('.homeRankings .homeSection:has(.rankRail)')
                self.instrument(page)

                header.focus()
                page.keyboard.press('ArrowDown')
                self.focus(page,primary)
                self.assertEqual(self.shift(view,'y'),0)
                expect(hero.locator('.heroTag')).to_be_visible()
                top,bottom,height=hero.evaluate('e=>{const r=e.getBoundingClientRect();return [r.top,r.bottom,innerHeight]}')
                self.assertGreaterEqual(top,-1.5)
                self.assertLessEqual(bottom,height+1.5)
                expect(hero.locator('.heroMeta')).to_contain_text('2025')
                expect(hero.locator('.heroSynopsis')).to_be_visible()
                expect(hero.locator('.heroActions > button')).to_have_count(3)
                expect(hero.locator('.dots button').first).to_be_visible()
                self.assertTrue(films.first.locator('.poster').evaluate(
                    "el=>{const r=el.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}"))
                self.assertTrue(sections.last.locator('h2').evaluate(
                    "el=>el.getBoundingClientRect().top<innerHeight"))


                page.keyboard.press('ArrowDown')
                first_x=self.focus(page,films.first)['x']
                self.assertLess(self.shift(view,'y'),0)
                self.assertLessEqual(hero.evaluate('e=>e.getBoundingClientRect().bottom'),page.locator('.stage>.top').evaluate('e=>e.getBoundingClientRect().bottom')+1.5)
                self.assertTrue(page.locator('#catalog').evaluate("e=>getComputedStyle(e).clipPath.startsWith('inset(')"))
                self.shelves_in_view(page,[sections.first,sections.last])
                series_before=self.shift(series_track)
                sampled=[(first_x,self.shift(film_track))]
                for i in range(1,8):
                    page.keyboard.press('ArrowRight')
                    cursor=self.focus(page,films.nth(i))
                    sampled.append((cursor['x'],self.shift(film_track)))
                self.assertGreater(sampled[1][0],first_x+12)
                self.assertEqual(sampled[1][1],sampled[0][1])
                self.assertTrue(any(abs(a[0]-b[0])<=3 and abs(a[1]-b[1])>12
                                    for a,b in zip(sampled,sampled[1:])),sampled)
                self.assertEqual(self.shift(series_track),series_before)
                self.assertLess(self.shift(film_track),0)
                film_before=self.shift(film_track)
                page.keyboard.press('ArrowDown')
                expect(page.locator('.rankRail').last.locator('.tv-focused')).to_have_count(1)
                self.focus(page,series.locator('.tv-focused'))
                self.shelves_in_view(page,[sections.first,sections.last])
                self.burst(page,'ArrowRight')
                self.focus(page,shows.last)
                self.assertLess(self.shift(series_track),series_before)
                self.assertEqual(self.shift(film_track),film_before)
                self.burst(page,'ArrowLeft')
                self.focus(page,shows.first)
                self.burst(page,'ArrowUp')
                self.focus(page,header)
                self.assertEqual(self.shift(view,'y'),0)
                self.assertEqual(page.evaluate('document.scrollingElement.scrollTop'),0)
                self.assert_stable(page)

    def test_continue_rail_is_pivot_viewport_without_horizontal_shift(self):
        for width in (1280,1920):
            with self.subTest(width=width):
                page=self.route_home(width,resume=True)
                resume=page.locator('.continueRail')
                expect(resume.locator('.continueTile')).to_have_count(1)
                resume_track=self.assert_rail(resume,'.continueCard')
                self.instrument(page)
                page.locator('#topNav [data-nav=home]').focus()
                page.keyboard.press('ArrowDown')
                self.focus(page,page.locator('.homeHero .heroActions .primary'))
                page.keyboard.press('ArrowDown')
                card=resume.locator('.continueTile')
                self.focus(page,card)
                self.assertEqual(self.shift(resume_track),0)
                self.shelves_in_view(page,[
                    page.locator('.continueSection'),
                    page.locator('.homeRankings .homeSection').first,
                ])
                self.assert_stable(page)

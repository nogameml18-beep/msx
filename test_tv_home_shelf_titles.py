"""Chromium checks for projected Home titles and the end-of-rail pivot."""
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus

import test_tv_home_pivot as pivot
import test_tv_home_profile_cache as fixture


class HomeShelfTitlesTests(unittest.TestCase):
    setUp = pivot.CinemaPivotTests.setUp
    open_page = pivot.CinemaPivotTests.open_page
    checkpoint = pivot.CinemaPivotTests.checkpoint
    seed = pivot.CinemaPivotTests.seed
    register_fixture_device = fixture.HomeTvProfileCacheTests.register_fixture_device
    home = pivot.CinemaPivotTests.home
    settled = pivot.CinemaPivotTests.settled

    def assert_shelf_title(self,page,section,*,normal):
        self.settled(page)
        title=section.locator('h2')
        expect(title).to_be_visible()
        box=title.evaluate("""h=>{
          const b=h.getBoundingClientRect(), bar=document.querySelector('.stage>.top').getBoundingClientRect(),
                actions=document.querySelector('.homeHero .heroActions').getBoundingClientRect();
          const text=document.createRange();text.selectNodeContents(h);
          const t=text.getBoundingClientRect(), x=t.left+t.width/2, y=t.top+t.height/2;
          const hit=document.elementFromPoint(x,y);
          const cat=getComputedStyle(document.getElementById('catalog')).clipPath;
          return {top:b.top,bottom:b.bottom,height:b.height,bar:bar.bottom,actions:actions.bottom,
            hit:h.contains(hit),hitName:hit&&hit.className,clip:cat,viewport:innerHeight};
        }""")
        self.assertGreater(box['height'],8,box)
        self.assertTrue(box['hit'],box)
        self.assertLessEqual(box['bottom'],box['viewport']+1,box)
        if normal:
            self.assertEqual(box['clip'],'none',box)
            self.assertGreaterEqual(box['top'],box['actions']+14,box)
        else:
            self.assertNotEqual(box['clip'],'none',box)
            self.assertGreaterEqual(box['top'],box['bar']+10,box)

    def test_shelf_titles_before_after_removal_and_when_scrolling(self):
        for width,height in ((960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.open_page()
                page.set_viewport_size({'width':width,'height':height})
                self.page=page
                # A fresh browser context alone still shares the server-side
                # deletion of Continue assistindo with the previous viewport.
                self.register_fixture_device()
                self.seed()
                page.goto(self.origin+'/tv?from=msx')
                self.home(page)
                cont=page.locator('.continueSection')
                rails=page.locator('.homeRankings .rankRail')
                movies=rails.first.locator('.tile')
                series=rails.last.locator('.tile')
                sections=page.locator('.homeRankings .homeSection')
                primary=page.locator('.homeHero .heroActions .primary')
                expect(cont.locator('.continueCard')).to_have_count(1)
                expect(movies).to_have_count(10)
                expect(series).to_have_count(10)
                page.locator('#topNav [data-nav=home]').focus()
                page.keyboard.press('ArrowDown')
                expect_home_focus(primary)
                self.assert_shelf_title(page,cont,normal=True)

                for shelf,focus in ((cont,cont.locator('.continueTile')),(sections.first,movies.first),
                                    (sections.last,series.first)):
                    page.keyboard.press('ArrowDown')
                    expect_home_focus(focus)
                    self.assert_shelf_title(page,shelf,normal=False)
                for shelf,focus in ((sections.first,movies.first),(cont,cont.locator('.continueTile'))):
                    page.keyboard.press('ArrowUp')
                    expect_home_focus(focus)
                    self.assert_shelf_title(page,shelf,normal=False)

                # Remove using the real remote control action from the lower
                # shelf rather than touching localStorage or reloading the page.
                cont.locator('.resumeRemove').focus()
                page.keyboard.press('Enter')
                expect(cont).to_have_count(0)
                expect(primary).to_be_focused()
                self.assert_shelf_title(page,sections.first,normal=True)
                page.keyboard.press('ArrowDown')
                expect_home_focus(movies.first)
                self.assert_shelf_title(page,sections.first,normal=False)
                self.assert_tail_and_reversal(page,rails.first)
                page.close()

    def assert_tail_and_reversal(self,page,rail):
        tiles=rail.locator('.tile')
        position=lambda i:tiles.nth(i).locator('.poster').evaluate('e=>e.getBoundingClientRect().left')
        first_left=position(0)
        for i in range(1,tiles.count()):
            page.keyboard.press('ArrowRight')
            expect_home_focus(tiles.nth(i))
        self.settled(page)
        tail=rail.evaluate("""r=>{
          const clip=r.getBoundingClientRect(),track=r.querySelector('.wvPivotTrack');
          const rects=[...track.querySelectorAll('.tile .poster')].map(x=>x.getBoundingClientRect());
          const first=rects.findIndex(x=>x.left>=clip.left-1&&x.right<=clip.right+1), end=rects.at(-1);
          return {first,left:first<0?null:rects[first].left,right:end.right,
                  clipRight:clip.right, x:new DOMMatrix(track.style.transform).m41};
        }""")
        self.assertLess(tail['x'],-10,tail)
        self.assertGreater(tail['first'],0,tail)
        self.assertLessEqual(tail['right'],tail['clipRight']+1,tail)
        self.assertAlmostEqual(tail['left'],first_left,delta=2,msg=str(tail))
        # At the final group of fully visible cards, move in the same frame
        # when the cursor reaches the safe edge, before it can be clipped.
        crossing=tail['first']+1
        probe=page.evaluate("""async (index)=>{
          const r=document.querySelector('.homeRankings .rankRail'), track=r.querySelector('.wvPivotTrack');
          const tiles=[...track.querySelectorAll('.tile')], results=[];
          const x=()=>new DOMMatrix(track.style.transform).m41;
          const effective=()=>document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement;
          while(effective()!==tiles[index]&&results.length<tiles.length){
            const before=x();
            document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{
              key:'ArrowLeft',bubbles:true,cancelable:true
            }));
            await new Promise(done=>requestAnimationFrame(frame=>setTimeout(()=>{
              results.push({frame,before,after:x(),focus:tiles.indexOf(effective())});
              done();
            },0)));
          }
          return results;
        }""",crossing)
        for step,index in zip(probe,range(tiles.count()-2,crossing-1,-1)):
            self.assertEqual(step['focus'],index,probe)
            self.assertGreaterEqual(step['after'],step['before']-0.5,probe)
        self.assertEqual(probe[-1]['focus'],crossing,probe)
        self.assertGreater(probe[-1]['after'],probe[-1]['before']+5,probe)

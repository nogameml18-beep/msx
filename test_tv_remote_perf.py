"""Regression for D-Pad input work and Home compositor stability."""
import json
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus

import test_tv_home_profile_cache as home_fixture


class HomeRemotePerformanceTests(unittest.TestCase):
    setUp = home_fixture.HomeTvProfileCacheTests.setUp
    open_page = home_fixture.HomeTvProfileCacheTests.open_page
    home = home_fixture.HomeTvProfileCacheTests.home

    def test_direction_burst_does_not_measure_layout_or_rebuild_shelves_in_dispatch(self):
        for width, height in ((960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page = self.open_page()
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                page.goto(self.origin+'/tv?from=msx')
                self.home(page)
                row = page.locator('.homeRankings .rankRail').first
                home = page.locator('#topNav [data-nav=home]')
                home.focus()
                page.keyboard.press('ArrowDown')
                expect_home_focus(page.locator('.homeHero .heroActions .primary'))
                page.keyboard.press('ArrowDown')
                expect_home_focus(row.locator('.tile').first)
                result = page.evaluate("""async ()=>{
                    const tiles=[...document.querySelectorAll('.homeRankings .tile')];
                    const track=document.querySelector('.wvHomeView');
                    let reads=0, scans=0, dispatching=false;
                    const rect=Element.prototype.getBoundingClientRect;
                    const queries=Element.prototype.querySelectorAll;
                    const offset=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'offsetTop');
                    Element.prototype.getBoundingClientRect=function(){reads+=+dispatching;return rect.apply(this,arguments)};
                    Element.prototype.querySelectorAll=function(){scans+=+dispatching;return queries.apply(this,arguments)};
                    Object.defineProperty(HTMLElement.prototype,'offsetTop',{
                      configurable:true,get(){reads+=+dispatching;return offset.get.call(this)}});
                    function send(k,repeat=false) {
                      const old=document.activeElement, t=performance.now();
                      dispatching=true;
                      old.dispatchEvent(new KeyboardEvent('keydown',{key:k,repeat,bubbles:true,cancelable:true}));
                      dispatching=false;
                      return performance.now()-t;
                    }
                    const elapsed=[];
                    try{
                      const frame=()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok)));
                      for(let j=0;j<3;j++){
                        for(const key of ['ArrowRight','ArrowRight','ArrowLeft','ArrowDown','ArrowUp']){
                          elapsed.push(send(key));
                          document.activeElement.dispatchEvent(new KeyboardEvent('keyup',{key,bubbles:true}));
                          await frame();
                        }
                      }
                      const logical=()=>document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement;
                      const before=logical();
                      elapsed.push(send('ArrowLeft'));
                      const synchronous=document.querySelector('.tv-focused')===before.previousElementSibling;
                      for(let j=0;j<12;j++) send('ArrowLeft',true);
                      before.dispatchEvent(new KeyboardEvent('keyup',{key:'ArrowLeft',bubbles:true}));
                      await frame();
                      const index=[...before.closest('.wvPivotTrack').querySelectorAll('.tile')].indexOf(before);
                      const active=[...before.closest('.wvPivotTrack').querySelectorAll('.tile')].indexOf(logical());
                      const current=[...document.querySelectorAll('.homeRankings .tile')];
                      const css=[document.querySelector('.top'),track,...current].map(n=>getComputedStyle(n));
                      return {reads,scans,elapsed,index,active,synchronous,
                        stillSame:current.length===tiles.length&&current.every((n,i)=>n===tiles[i]),
                        focus:document.querySelectorAll('.tv-focused').length,
                        all:css.some(s=>s.transitionProperty==='all'&&parseFloat(s.transitionDuration)>0),
                        filter:css.some(s=>s.backdropFilter!=='none')};
                    }finally{
                      Element.prototype.getBoundingClientRect=rect;
                      Element.prototype.querySelectorAll=queries;
                      Object.defineProperty(HTMLElement.prototype,'offsetTop',offset);
                    }
                }""")
                self.assertTrue(result['stillSame'], result)
                self.assertEqual(result['focus'],1,result)
                self.assertEqual(result['reads'],0,result)
                self.assertEqual(result['scans'],0,result)
                self.assertEqual(result['active'],result['index']-1,result)
                self.assertFalse(result['synchronous'],result)
                self.assertFalse(result['all'] or result['filter'],result)
                average = sum(result['elapsed']) / len(result['elapsed'])
                print(f' Chromium {width}×{height}: {average:.2f} ms mean synchronous key dispatch')
                self.assertLess(average,16,result)
                page.close()

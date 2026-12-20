"""Frame-by-frame Home compositor regression on Chromium, not a physical TV FPS assertion."""
import json
import statistics
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus

import test_tv_home_profile_cache as fixture


class HomeCompositorTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_pivot_commits_in_first_frame_without_rail_dom_churn(self):
        for width,height in ((960,540),(1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page = self.open_page()
                page.set_viewport_size({'width':width,'height':height})
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
                page.goto(self.origin+'/tv?from=msx')
                self.home(page)
                page.wait_for_function('''key=>{
                    const snapshot=JSON.parse(localStorage.getItem(key)||'null');
                    return snapshot&&snapshot.movie.length>=10&&snapshot.series.length>=10;
                }''',arg=self.snapshot_key)
                ranks = page.locator('.homeRankings .rankRail')
                for rail in ranks.all():
                    expect(rail.locator('.wvPivotTrack .tile')).to_have_count(10)

                films = ranks.first.locator('.tile')
                first = films.first
                header = page.locator('#topNav [data-nav=home]')
                header.focus()
                page.keyboard.press('ArrowDown')
                expect_home_focus(page.locator('.homeHero .heroActions .primary'))
                page.keyboard.press('ArrowDown')
                expect_home_focus(first)
                page.wait_for_function("""()=>[document.querySelector('.wvHomeView'),
                  ...document.querySelectorAll('.wvPivotTrack')].every(el=>
                  el&&el.getAnimations().every(a=>a.playState!=='running'&&a.playState!=='pending'))""")
                edge = ranks.first.evaluate('''r=>{
                  const rail=r.getBoundingClientRect();
                  return [...r.querySelectorAll('.tile')].filter(n=>n.getBoundingClientRect().right<=rail.right-7).length-2
                }''')
                films.nth(edge-1).focus()
                self.install_probe(page,edge)
                # Use a real keyboard event; the listener registered after app scripts samples
                # the first frame after dispatch, not a late wait for animations to finish.
                page.keyboard.press('ArrowRight')
                page.wait_for_function('window.wvCompositorProbe.first!==null')
                immediate = page.evaluate('window.wvCompositorProbe.first')
                self.assertTrue(immediate['next'],immediate)
                self.assertTrue(immediate['finite'],immediate)
                self.assertLess(immediate['x'],immediate['before']-5,immediate)
                self.assertIn('translate3d',immediate['style'])
                expect_home_focus(films.nth(edge))

                sample = self.burst(page)
                self.assertTrue(sample['longTaskSupported'],'Chromium must supply real long-task telemetry')
                self.assertEqual(len(sample['frames']),20,sample)
                self.assertTrue(all(frame['topSafe'] and frame['maskSafe'] for frame in sample['frames']),sample)
                self.assertTrue(all(frame['stableHints'] for frame in sample['frames']),sample)
                self.assertEqual(sample['childChanges'],0,sample)
                self.assertTrue(sample['sameNodes'],sample)
                self.assertEqual(sample['focusedCount'],1,sample)
                self.assertTrue(sample['clipped'],sample)
                self.assertTrue(sample['movedY'],sample)
                gaps = [b['at']-a['at'] for a,b in zip(sample['frames'],sample['frames'][1:])]
                p95 = sorted(gaps)[int(.95*(len(gaps)-1))]
                print(f'Home RAF {width}x{height}: {len(sample["frames"])} frames; '
                      f'median={statistics.median(gaps):.1f}ms p95={p95:.1f}ms '
                      f'longTasks={sample["longTasks"]}',flush=True)
                # Stable CI bounds (not a 60fps pass gate); >50ms tasks come from
                # PerformanceObserver, not a guessed conversion from frame gaps.
                self.assertLessEqual(p95,100,sample)
                self.assertLessEqual(max(gaps),300,sample)
                self.assertLessEqual(len(sample['longTasks']),2,sample)
                self.assertTrue(all(task['duration']<=180 for task in sample['longTasks']),sample)
                page.close()

    def install_probe(self,page,edge):
        page.evaluate("""edge=>{
          const view=document.querySelector('.wvHomeView');
          const rails=[...view.querySelectorAll('[data-wv-pivot]')].map(rail=>{
            const track=rail.querySelector('.wvPivotTrack');
            return {rail,track,children:[...track.children]};
          });
          const film=rails.find(row=>row.rail.matches('.homeRankings .rankRail'));
          const tiles=film.children;
          const support=PerformanceObserver.supportedEntryTypes.includes('longtask');
          const probe=window.wvCompositorProbe={view,rails,first:null,childChanges:0,longTasks:[],
            longTaskSupported:support};
          const observer=new MutationObserver(rs=>{
            rs.forEach(r=>probe.childChanges+=r.addedNodes.length+r.removedNodes.length);
          });
          // All descendants: recycling or aggregate updates must not hide a
          // removed/added card by ending with its original structure.
          rails.forEach(({rail})=>observer.observe(rail,{subtree:true,childList:true}));
          if(support){
            probe.observer=new PerformanceObserver(list=>{
              list.getEntries().forEach(e=>probe.longTasks.push({at:e.startTime,duration:e.duration}));
            });
            probe.observer.observe({entryTypes:['longtask']});
          }
          const val=()=>new DOMMatrix(film.track.style.transform||'translate3d(0px,0px,0px)').m41;
          const before=val();
          document.addEventListener('keydown',function inspect(e){
            if(e.key!=='ArrowRight')return;
            document.removeEventListener('keydown',inspect,true);
            // Schedule a task from the very first paint callback so it observes
            // all app callbacks of that frame, not just callbacks before ours.
            requestAnimationFrame(at=>setTimeout(()=>{
              probe.first={at,before,x:val(),style:film.track.style.transform,
                           next:(document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement)===tiles[edge],finite:Number.isFinite(val())};
            },0));
          },true);
        }""",edge)

    def burst(self,page):
        return page.evaluate("""async()=>{
          const p=window.wvCompositorProbe, start=performance.now(), frames=[];
          const bar=document.querySelector('.stage>.top');
          const rails=p.rails.map(e=>e.rail);
          const keys=[...Array(7).fill('ArrowRight'), 'ArrowDown',
                      ...Array(8).fill('ArrowLeft'), 'ArrowDown','ArrowUp','ArrowUp','ArrowUp'];
          function y(){return new DOMMatrix(p.view.style.transform||'translate3d(0px,0px,0px)').m42}
          const y0=y();
          let movedY=false;
          for(const k of keys){
            document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true}));
            await new Promise(done=>requestAnimationFrame(at=>{
              const r=bar.getBoundingClientRect(), x=r.left+r.width/2, yy=r.top+r.height/2;
              const hit=document.elementFromPoint(x,yy);
              const current=y();
              const mask=getComputedStyle(document.getElementById('catalog')).clipPath;
              const movingY=new DOMMatrix(getComputedStyle(p.view).transform).m42;
              const edge=parseFloat((mask.match(/inset\\(([-.0-9]+)px/)||[])[1]);
              movedY=movedY||Math.abs(y0-current)>2;
              frames.push({at,y:current,
                topSafe:r.width>0&&r.height>0&&bar.contains(hit)&&!p.view.contains(bar),
                maskSafe:movingY>=-1||edge>=r.bottom-1,
                stableHints:getComputedStyle(p.view).willChange==='auto'&&
                  p.rails.every(a=>getComputedStyle(a.track).willChange==='auto')});
              done();
            }));
          }
          await new Promise(done=>setTimeout(done,100));
          const clip=(n)=>['hidden','clip'].includes(getComputedStyle(n).overflowX);
          return {frames,movedY,childChanges:p.childChanges,longTaskSupported:p.longTaskSupported,
            longTasks:p.longTasks.filter(e=>e.at>=start),
            focusedCount:document.querySelectorAll('.tv-focused').length,
            clipped:rails.every(clip)&&clip(document.getElementById('catalog')),
            sameNodes:p.rails.every(({rail,track,children})=>track.parentNode===rail&&
              track.children.length===children.length&&children.every((card,i)=>card===track.children[i]))};
        }""")

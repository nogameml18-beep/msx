"""Six Chromium stress scenarios for the shared television HTML entry.

WV_HARDWARE_BASELINE=1 reports the same measurements without acceptance
assertions, for comparison against the production parent. Reported painted
latency is synthetic DOM keydown → CDP compositor frame with a unique tag
placed only once the new focus is observable. This measures renderer output
(including capture overhead), not key-to-photon latency on a physical TV.
"""
import base64
import io
import itertools
import json
import os
import re
import statistics
import unittest

from PIL import Image
from playwright.sync_api import expect

import test_tv_home_profile_cache as fixture


BURST = r"""async () => {
  const main = document.querySelector('.wvHomeView');
  const rail = main.querySelector('.wvPivotTrack');
  const tiles = [...rail.querySelectorAll('.tile')];
  const rows = [...main.querySelectorAll('.wvPivotShelf')];
  const hero = main.querySelector('.homeHero');
  const catalog = document.querySelector('#catalog');
  const header = document.querySelector('.stage>.top');
  const utility=main.querySelector('.homeUtilities');
  const initialHero = hero.querySelector('h1').textContent;
  const rect = Element.prototype.getBoundingClientRect;
  const css = getComputedStyle.bind(window);
  const results = [], probes = [], restore = [];
  let tracking = false;
  let current = '', nativeFocusCalls=0, cardFocusCalls=0;
  function probe(proto, name) {
    const desc = Object.getOwnPropertyDescriptor(proto,name);
    if (!desc || !desc.configurable) return;
    const record = () => { if (tracking) probes.push([current,name]); };
    if (desc.get) {
      Object.defineProperty(proto,name,{...desc,get(){record();return desc.get.call(this)}});
    } else {
      Object.defineProperty(proto,name,{...desc,value:function(...args){record();return desc.value.apply(this,args)}});
    }
    restore.push(()=>Object.defineProperty(proto,name,desc));
  }
  for (const name of ['getBoundingClientRect','getClientRects','clientWidth','clientHeight','scrollHeight','scrollWidth']) probe(Element.prototype,name);
  for (const name of ['offsetTop','offsetLeft','offsetWidth','offsetHeight']) probe(HTMLElement.prototype,name);
  probe(window,'getComputedStyle');
  const nativeFocus=HTMLElement.prototype.focus;
  HTMLElement.prototype.focus=function(){
    if(tracking){nativeFocusCalls++;if(this.closest('.wvHomeView,.wvVodCatalog'))cardFocusCalls++}
    return nativeFocus.apply(this,arguments);
  };
  restore.push(()=>{HTMLElement.prototype.focus=nativeFocus});

  const marker = document.createElement('div');
  marker.style.cssText='position:fixed;left:0;top:0;width:48px;height:48px;z-index:2147483647;pointer-events:none;background:#000';
  document.body.appendChild(marker);
  const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
  const send=(key, repeat=false)=>document.activeElement.dispatchEvent(
    new KeyboardEvent('keydown',{key,repeat,bubbles:true,cancelable:true}));
  const active=()=>document.getElementById(document.activeElement.getAttribute('aria-activedescendant')) || document.activeElement;
  function keyUp(key){
    document.activeElement.dispatchEvent(new KeyboardEvent('keyup',{key,bubbles:true,cancelable:true}));
  }
  const rowOf=node=>{
    if(hero.contains(node)) return -1;
    if(utility&&utility.contains(node)) return rows.length;
    const index=rows.indexOf(node.closest('.wvPivotShelf'));
    return index<0?-2:index;
  };
  const location=()=>({index:tiles.indexOf(active()), row:rowOf(active())});
  const layout = () => [hero.offsetHeight, ...rows.map(n=>n.offsetTop)];
  const geometry = layout();
  const sections=[hero,...rows,...(utility?[utility]:[])];
  const overlap=()=>sections.some((n,i)=>i>0&&rect.call(sections[i-1]).bottom>rect.call(n).top+1);
  const heroChanges = [];
  const observed = new MutationObserver(()=>{ if (hero.querySelector('h1').textContent !== initialHero)
    heroChanges.push(performance.now()); });
  observed.observe(hero,{subtree:true,childList:true,characterData:true, attributes:true});
  async function one(key, target, axis) {
    current = key;
    const start=performance.timeOrigin+performance.now();
    tracking = true;
    send(key);
    keyUp(key);
    // Include synchronous and queued rAF navigation in the read probes.
    await frame();
    tracking = false;
    const focused = active();
    const loc=location();
    const art=focused.querySelector('.poster') || focused;
    const focusStyle=[css(art,'::after'),css(focused),css(art,'::before')];
    const id=results.length+1;
    if (loc[axis]===target) {
      marker.style.backgroundColor='rgb('+(id*7)+',233,117)';
    }
    const railViewport = focused.closest('.rail');
    const row = rows[loc.row];
    const visibleTitle=row && row.querySelector('h2');
    // Geometry is deliberately outside the keydown/rAF layout-read probes.
    const headerBottom=rect.call(header).bottom;
    const artBox=rect.call(art), clip=railViewport&&rect.call(railViewport);
    const paintedFocus=artBox.bottom>headerBottom-1 && artBox.top<innerHeight && artBox.width>0 &&
      (!clip||artBox.left>=clip.left-2&&artBox.right<=clip.right+2);
    const marks=focusStyle.some(s=>(s.borderTopColor==='rgb(255, 255, 255)'&&parseFloat(s.borderTopWidth)>=3)
       ||(s.outlineColor==='rgb(255, 255, 255)'&&parseFloat(s.outlineWidth)>=3));
    results.push({id,start,axis,target,...loc,marks,paintedFocus,
      titleClear:!visibleTitle||rect.call(visibleTitle).top>=headerBottom-1,
      overlap:overlap(),
      liveRow:!row||(css(row).visibility==='visible' && css(row).contentVisibility!=='auto' &&
        rect.call(row).bottom>headerBottom && rect.call(row).top<innerHeight),
      scrolls:[catalog.scrollTop,catalog.scrollLeft,railViewport?railViewport.scrollLeft:0],
      hero:hero.querySelector('h1').textContent});
    await frame();
  }
  try {
    if (tiles.length<10 || rows.length<3) throw Error('stress fixture needs 10 posters and 3 shelves');
    // Fast, however each discrete touch is given at least one presentation
    // opportunity. Repeat flooding is checked independently below.
    performance.mark('wv-burst-start');
    for(let i=1;i<=9;i++) await one('ArrowRight',i,'index');
    for(let i=8;i>=0;i--) await one('ArrowLeft',i,'index');
    const last=utility?rows.length:rows.length-1;
    const far=Math.min(last,5);
    for(let i=1;i<=far;i++) await one('ArrowDown',i,'row');
    for(let i=far-1;i>=-1;i--) await one('ArrowUp',i,'row');
    await one('ArrowDown',0,'row');
    for(let i=2*far+2;i<12;i++){
      await one(i%2===0?'ArrowDown':'ArrowUp',i%2===0?1:0,'row');
    }
    performance.mark('wv-burst-end');
    const initial = location().index;
    tracking=true;
    current='repeat';
    for(let i=0;i<30;i++) send('ArrowRight', i>0);
    keyUp('ArrowRight');
    await frame();
    tracking=false;
    const held=location().index;
    // Keep tracking intermediate focus for 450 ms; an accumulated repeat
    // queue must not walk more cards after the final received frame.
    const deadline=performance.now()+450;
    let furthest=held;
    while(performance.now()<deadline){
      await frame();
      furthest=Math.max(furthest, location().index);
    }
    const heldTrace=[];
    // Simulate a held key with one repeat per frame, followed by a burst of
    // delayed events stamped before a main-thread stall.
    for(let i=0;i<4;i++){
      const before=location().index;
      send('ArrowRight',true);
      await frame();
      heldTrace.push(location().index-before);
    }
    keyUp('ArrowRight');
    const beforeStale=location().index;
    const stale=new KeyboardEvent('keydown',{key:'ArrowRight',repeat:true,bubbles:true,cancelable:true});
    // If performance.now() is still close to startup, wait long enough for
    // this native timestamp to be stale without monkeypatching browser time.
    await new Promise(done=>setTimeout(done,160));
    document.activeElement.dispatchEvent(stale);
    keyUp('ArrowRight');
    await frame();
    const movedStale=location().index!==beforeStale;
    return {results,probes,heroChanges,initial,held,furthest,heldTrace,movedStale,nativeFocusCalls,cardFocusCalls,
      layoutStable:JSON.stringify(geometry)===JSON.stringify(layout())};
  } finally {
    marker.remove();
    observed.disconnect();
    for(const undo of restore.reverse()) undo();
  }
}"""


IDLE = r"""() => {
  const track=document.querySelector('.wvHomeView');
  const header=document.querySelector('.stage>.top');
  const elements=[track,header,...track.querySelectorAll('*'),...header.querySelectorAll('*')];
  const all=[...new Set(elements)];
  const infinite=all.flatMap(e=>e.getAnimations()).filter(a=>a.effect.getTiming().iterations===Infinity);
  const hints=all.filter(e=>getComputedStyle(e).willChange.includes('transform'));
  const filters=all.filter(e=>getComputedStyle(e).backdropFilter!=='none');
  const visibility=all.filter(e=>getComputedStyle(e).contentVisibility==='auto');
  const original=[...track.querySelectorAll('.tile img')].map(e=>e.currentSrc||e.src)
    .filter(u=>/image\.tmdb\.org\/t\/p\/(original|w780|w1280)\//i.test(u));
  return {infinite:infinite.length,hints:hints.length,filters:filters.length,visibility:visibility.length,original,
    fixedBackground:getComputedStyle(document.body,'::before').position==='fixed',
    background:getComputedStyle(document.body).backgroundImage,
    utility:getComputedStyle(track.querySelector('.homeUtilities>section')).backgroundColor};
}"""


class TvHardwareNavigationTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_6x_remote_burst_and_compositor_delivery(self):
        for path, (width, height) in itertools.product(
                ('/tv?from=msx', '/tv'), ((960, 540), (1280, 720), (1920, 1080))):
            with self.subTest(path=path, size=f'{width}x{height}'):
                self.measure(path, width, height)

    def test_two_over_budget_frames_keep_cursor_and_disable_motion(self):
        page = self.open_page(user_agent='Mozilla/5.0 Android TV Chrome/120.0.0.0')
        try:
            page.set_viewport_size({'width': 960, 'height': 540})
            token = json.dumps(self.device['token'])
            page.add_init_script(f'localStorage.setItem("wv_device_token",{token});')
            page.goto(self.origin + '/tv')
            self.home(page)
            self.assertFalse(page.locator('body').evaluate("b=>b.classList.contains('perf-lite')"))
            nav = page.locator('#topNav [data-nav=home]')
            nav.focus()
            page.evaluate("""async () => {
              // Impose real work on four consecutive rAFs, not fabricated
              // timestamps: the production sampler only receives frame times.
              let count=0;
              await new Promise(resolve=>{
                function slowFrame(){
                  const start=performance.now();
                  while(performance.now()-start<36) {}
                  if(++count<4)requestAnimationFrame(slowFrame);else resolve();
                }
                requestAnimationFrame(slowFrame);
                document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{
                  key:'ArrowDown',bubbles:true,cancelable:true
                }));
              });
            }""")
            expect(page.locator('body')).to_have_class(re.compile(r'\bwv-tv-ultra\b'))
            hero=page.locator('.homeHero .heroActions .primary')
            expect(hero).to_have_attribute('data-tv-focus','true')
            page.keyboard.press('ArrowDown')
            card=page.locator('.wvPivotTrack .tile').first
            expect(card).to_have_attribute('data-tv-focus','true')
            self.assertTrue(card.evaluate("""b=>{
              const s=getComputedStyle(b.querySelector('.poster'),'::after');
              return s.borderTopColor==='rgb(255, 255, 255)' && parseFloat(s.borderTopWidth)>=3;
            }"""))
            expect(card.locator('xpath=..')).to_have_css('transition-duration','0s')
        finally:
            page.close()

    def test_6x_fire_tv_first_generation(self):
        for path, (width, height) in itertools.product(
                ('/tv?from=msx', '/tv'), ((960, 540), (1280, 720), (1920, 1080))):
            with self.subTest(path=path, size=f'{width}x{height}', device='AFTM'):
                self.measure(path, width, height, aftm=True)

    def test_fire_memory_window_releases_distant_poster_sources(self):
        page = self.open_page(user_agent=self.fire_ua)
        try:
            token = json.dumps(self.device['token'])
            page.add_init_script(f'localStorage.setItem("wv_native_token",{token});')
            page.goto(self.origin + '/tv?from=msx')
            self.home(page)
            header = page.locator('#topNav [data-nav=home]')
            header.focus()
            page.keyboard.press('ArrowDown')
            page.keyboard.press('ArrowDown')
            first = page.locator('.wvPivotTrack .tile img').first
            expect(first).to_have_attribute('src', re.compile(r'w(?:185|300)/'))
            # The rank shelf must keep its original geometry even after the
            # attached source is released on a distant viewport.
            size=first.locator('xpath=..').evaluate("p=>[p.offsetWidth,p.offsetHeight]")
            for _ in range(4):
                page.keyboard.press('ArrowDown')
                page.wait_for_timeout(35)
            expect(first).not_to_have_attribute('src', re.compile('.+'))
            self.assertEqual(first.locator('xpath=..').evaluate("p=>[p.offsetWidth,p.offsetHeight]"),size)
            for _ in range(4):
                page.keyboard.press('ArrowUp')
                page.wait_for_timeout(35)
            expect(first).to_have_attribute('src', re.compile(r'w(?:185|300)/'))
        finally:
            page.close()

    fire_ua = ('Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LVY48F; wv) '
               'AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 '
               'Chrome/59.0.3071.125 Mobile Safari/537.36')

    def measure(self, path, width, height, aftm=False):
        ua = self.fire_ua if aftm else ('SMART-TV Tizen MSX' if '?' in path else
              'Mozilla/5.0 Android TV Chrome/120.0.0.0')
        page = self.open_page(user_agent=ua)
        try:
            page.set_viewport_size({'width': width, 'height': height})
            token = json.dumps(self.device['token'])
            page.add_init_script(f'localStorage.setItem("wv_native_token",{token});'
                                 f'localStorage.setItem("wv_device_token",{token});')
            if aftm:
                page.add_init_script("""for(const key of ['IntersectionObserver','ResizeObserver','AbortController']){
                    Object.defineProperty(window,key,{value:undefined,configurable:true});
                }
                delete HTMLImageElement.prototype.decode;""")
            page.goto(self.origin + path)
            self.home(page)
            cdp = page.context.new_cdp_session(page)
            cdp.send('Emulation.setCPUThrottlingRate', {'rate': 6})
            idle = page.evaluate(IDLE)
            page.locator('#topNav [data-nav=home]').focus()
            page.keyboard.press('ArrowDown')
            expect(page.locator('.homeHero .heroActions .primary')).to_have_attribute('data-tv-focus','true')
            page.keyboard.press('ArrowDown')
            expect(page.locator('.wvPivotTrack .tile').first).to_have_attribute('data-tv-focus','true')
            # The first motion may occur before capture; begin from a stable row.
            page.locator('.wvHomeView').evaluate(
                'async n=>{await Promise.all(n.getAnimations().map(a=>a.finished.catch(()=>{})))}')
            frames, layouts, layer_counts, trace_done = [], [], [], []
            def add_trace(event):
                layouts.extend(e for e in event.get('value', []) if e.get('name') == 'Layout')
            def count_layers(event):
                layer_counts.append(sum(bool(layer.get('drawsContent'))
                                        for layer in event.get('layers', [])))
            cdp.on('Tracing.dataCollected', add_trace)
            cdp.on('Tracing.tracingComplete', lambda _: trace_done.append(True))
            cdp.on('LayerTree.layerTreeDidChange', count_layers)
            cdp.send('LayerTree.enable')
            cdp.send('Tracing.start', {
                'categories': 'devtools.timeline,disabled-by-default-devtools.timeline.stack',
                'transferMode': 'ReportEvents',
            })
            def capture(event):
                cdp.send('Page.screencastFrameAck', {'sessionId': event['sessionId']})
                frames.append((event['metadata'].get('timestamp'), event['data']))
            cdp.on('Page.screencastFrame', capture)
            cdp.send('Page.startScreencast', {'format': 'png', 'maxWidth': 320, 'maxHeight': 180})
            try:
                data = page.evaluate(BURST)
            finally:
                cdp.send('Page.stopScreencast')
                cdp.send('Tracing.end')
            for _ in range(40):
                if trace_done:
                    break
                page.wait_for_timeout(50)
            self.assertTrue(trace_done, 'CDP layout trace did not finish')
            forced = []
            for event in layouts:
                args = event.get('args', {})
                stack = args.get('beginData', {}).get('stackTrace') or args.get('data', {}).get('stackTrace') or []
                names = [frame.get('functionName', '') for frame in stack]
                if any(name.startswith(('homeNavCommit', 'homeCameraRefresh', 'homeRemoteKey',
                                        'homeCameraPosition', 'tvReveal', 'focusRemote'))
                       for name in names):
                    forced.append(names)
            first = {}
            for timestamp, png in frames:
                if timestamp is None:
                    continue
                with Image.open(io.BytesIO(base64.b64decode(png))) as image:
                    red, green, blue = image.getpixel((3, 3))[:3]
                if green == 233 and blue == 117 and red and red % 7 == 0:
                    first.setdefault(red // 7, timestamp * 1000)
            latencies = [round(first[f['id']] - f['start'], 1)
                         for f in data['results'] if f['id'] in first]
            wrong = sum(f[f['axis']] != f['target'] for f in data['results'])
            scroll = sum(any(f['scrolls']) for f in data['results'])
            hidden = sum(not f['liveRow'] for f in data['results'])
            title = sum(not f['titleClear'] for f in data['results'])
            intermediate = sum(f['hero'] != data['results'][0]['hero'] for f in data['results'])
            metrics = {'route': path, 'device': 'AFTM' if aftm else 'TV', 'size': [width,height], 'cpu': 6, 'steps': len(data['results']),
                       'bad_step': wrong, 'layout_read_calls': len(data['probes']),
                       'native_focus_calls':data['nativeFocusCalls'],'card_focus_calls':data['cardFocusCalls'],
                       'traced_layouts_in_navigation': len(forced), 'draw_layers_max': max(layer_counts, default=None),
                       'first_layout_stack': forced[0] if forced else None,
                       'geometry_overlaps': sum(f['overlap'] for f in data['results']),
                       'focus_outside_viewport': sum(not f['paintedFocus'] for f in data['results']), 'native_scroll': scroll,
                       'empty_rows': hidden, 'covered_titles': title, 'intermediate_hero': intermediate,
                       'captured_focus_frames': len(latencies), 'p50_ms': statistics.median(latencies) if latencies else None,
                       'p95_ms': sorted(latencies)[max(0, int(len(latencies)*.95+.9999)-1)] if latencies else None,
                       'max_ms': max(latencies) if latencies else None,
                       'repeat_immediate': data['held']-data['initial'],
                       'repeat_after_frame': data['furthest']-data['held'],
                       'held_steps': data['heldTrace'], 'stale_moved_focus': data['movedStale'],
                       'stable_layout': data['layoutStable'], **idle}
            print('WV_HW ' + json.dumps(metrics), flush=True)
            if os.environ.get('WV_HARDWARE_BASELINE') == '1':
                return
            self.assertEqual(wrong, 0, [f for f in data['results'] if f[f['axis']] != f['target']])
            self.assertEqual(data['probes'], [], 'layout reads during keydown or focus frame')
            self.assertEqual(forced, [], 'CDP attributed layout to application navigation')
            self.assertEqual(data['nativeFocusCalls'],0,'D-pad must leave native focus on its owner')
            self.assertEqual(data['cardFocusCalls'],0)
            self.assertIn('linear-gradient',idle['background'])
            self.assertIn('rgb(23, 22, 52)',idle['background'])
            self.assertIn('rgb(7, 9, 19)',idle['background'])
            self.assertEqual(idle['utility'],'rgb(17, 22, 43)')

            self.assertEqual(metrics['geometry_overlaps'], 0)
            self.assertEqual(metrics['focus_outside_viewport'], 0)
            self.assertEqual(scroll, 0)
            self.assertEqual(hidden, 0)
            self.assertEqual(title, 0)
            self.assertEqual(intermediate, 0)
            self.assertTrue(data['layoutStable'])
            self.assertTrue(all(f['marks'] for f in data['results']))
            self.assertIn(metrics['repeat_immediate'], (0, 1))
            self.assertEqual(metrics['repeat_after_frame'], 0)
            self.assertTrue(all(n in (0,1) for n in data['heldTrace']))
            self.assertGreater(sum(data['heldTrace']), 0, 'holding must still navigate')
            self.assertFalse(data['movedStale'])
            self.assertGreaterEqual(len(latencies), 20, 'compositor sampling must actually cover the burst')
            self.assertGreaterEqual(min(latencies), 0)
            self.assertLess(max(latencies), 250, 'keydown → tagged compositor frame must avoid long stalls')
            self.assertEqual((idle['infinite'], idle['filters'], idle['visibility']), (0,0,0))
            self.assertLessEqual(idle['hints'], 2)
            self.assertFalse(idle['fixedBackground'])
            self.assertEqual(idle['original'], [])
            self.check_handoff(page)
        finally:
            page.close()

    def check_handoff(self, page):
        anchor = page.locator('.stage[aria-activedescendant]')
        expect(anchor).to_be_focused()
        target_id = anchor.get_attribute('aria-activedescendant')
        card = page.locator('#' + target_id)
        expect(card).to_have_attribute('data-tv-focus', 'true')
        page.keyboard.press('Enter')
        expect(page.locator('#detail')).to_be_visible()
        expect(anchor).to_have_count(0)
        page.keyboard.press('Escape')
        expect(page.locator('#detail')).to_be_hidden()
        expect(card).to_be_focused()
        page.keyboard.press('Escape')
        home = page.locator('#topNav [data-nav=home]')
        expect(home).to_be_focused()
        page.keyboard.press('ArrowDown')
        expect(anchor).to_be_focused()
        page.keyboard.press('Tab')
        expect(anchor).to_have_count(0)
        self.assertFalse(page.evaluate("document.activeElement.matches('.stage')"))

"""Activation-to-Home loading, focus gate, and bounded artwork on both TV HTML routes."""
import json
import time
import unittest

from playwright.sync_api import expect

from tv_browser_test_setup import select_startup_profile

import server
import test_tv_home_profile_cache as fixture


class TvHomePreloadTests(unittest.TestCase):
    auto_profile = False
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def scenarios(self, msx, size, *, stalled=False):
        page = self.open_page()
        page.set_viewport_size(dict(width=size[0],height=size[1]))
        page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.device['token'])+");"+
                             "localStorage.setItem('wv_device_token',"+json.dumps(self.device['token'])+");")
        page.add_init_script("""(()=>{
          window.preloadSamples=[];
          document.addEventListener('DOMContentLoaded',()=>{
            const seen=()=>{const stage=document.querySelector('#wvHomePreload .wvHomePreloadStage');
              const text=stage&&stage.textContent;if(text&&preloadSamples.at(-1)!==text)preloadSamples.push(text)};
            new MutationObserver(seen).observe(document.body,{childList:true,subtree:true,characterData:true});seen();
          },{once:true})
        })()""")
        # Hold catalogue source data until the initial overlay is visible;
        # no player/autoplay or relay calls are necessary to prepare Home.
        held_catalog=[]
        gate={'active':True}
        pattern='**/api/device/catalog/home'
        def hold_catalog(route):
            if gate['active']:
                held_catalog.append(route)
            else:route.continue_()
        page.route(pattern,hold_catalog)
        art=[]
        holding_art={'active':True}
        def release_art(route):
            width,height=(1280,720) if 'landscape' in route.request.url else (340,510)
            route.fulfill(content_type='image/svg+xml',body=(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"/>'))
        if stalled:
            page.unroute('https://image.tmdb.org/**')
            def art_route(route):
                if route.request.url.endswith('/broken.jpg'):
                    art.append(None)
                    route.fulfill(status=404)
                elif holding_art['active']:art.append(route)
                else:release_art(route)
            page.route('https://image.tmdb.org/**',art_route)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=0 WHERE code=?',(self.device['code'],))
        page.goto(self.origin+('/tv?from=msx' if msx else '/tv'),wait_until='domcontentloaded')
        expect(page.locator('#activation')).to_be_visible()
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+14*86400,self.device['code']))
        with page.expect_request(pattern):
            page.locator('#check').click()
        expect(page.locator('#wvEntryProfiles .wvEntryProfileChoice').first).to_be_focused()
        page.keyboard.press('Enter')
        loader=page.locator('#wvHomePreload')
        expect(loader).to_be_visible()
        expect(loader.locator('.wvHomePreloadTitle')).to_have_text('Principal')
        expect(loader.locator('.wvHomePreloadStage')).to_have_text('Preparando sua experiência...')
        page.keyboard.press('ArrowRight')
        page.keyboard.press('Enter')
        expect(loader).to_be_visible()
        expect(page.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current','page')
        expect(page.locator('#detail')).to_be_hidden()
        expect(page.locator('#play')).to_be_hidden()
        phase=page.evaluate("performance.now()")
        gate['active']=False
        for route in held_catalog:route.continue_()
        expect(loader).to_have_count(0,timeout=5200)
        focus=page.locator('.wvHomeLaunchFocus')
        expect(focus).to_be_focused()
        self.assertTrue(focus.evaluate("""e=>[e,e.querySelector('.poster,.continueArt')].some(n=>{
          if(!n)return false;const c=getComputedStyle(n);
          return c.outlineColor==='rgb(255, 255, 255)'&&c.outlineStyle!=='none'&&parseFloat(c.outlineWidth)>=2
        })"""))
        self.assertIsNone(page.locator('#catalog').get_attribute('aria-busy'))
        self.assertEqual(errors,[])
        if not stalled:
            expect(page.locator('.homeHero h1')).to_be_visible()
            self.assertIn('Preparando a Home...',page.evaluate('preloadSamples'))
            expect(page.locator('.homeHero img[fetchpriority=high]')).to_have_count(1)
        else:
            elapsed=page.evaluate('performance.now()')-phase
            # A selected profile should not hold the Home until the full
            # entry budget expires while its artwork is still in flight.
            self.assertLess(elapsed,2700,elapsed)
            # Loading is lazy now: look at actual intercepted requests, not
            # the presence of the Hero image, which may still be queued.
            for _ in range(5):
                if any(route is not None for route in art):break
                page.wait_for_timeout(80)
            self.assertTrue(any(route is not None for route in art))
            self.assertGreater(page.locator('.rail .tile').count(),0)
            focus.evaluate('el=>{window.launchFocus=el}')
            holding_art['active']=False
            for route in art[:]:
                if route is not None:release_art(route)
            # A delayed image must not create a second startup barrier or steal the cursor.
            page.wait_for_timeout(250)
            expect(loader).to_have_count(0)
            self.assertTrue(page.evaluate('document.activeElement===window.launchFocus'))
        page.close()

    def test_mac_activation_gates_first_home_in_both_html_routes(self):
        for msx in (False,True):
            for size in ((960,540),(1280,720),(1920,1080)):
                with self.subTest(msx=msx,size=size):
                    self.scenarios(msx,size)

    def test_failed_and_stalled_posters_cannot_hold_home(self):
        for msx in (False,True):
            with self.subTest(msx=msx):
                self.scenarios(msx,(1280,720),stalled=True)

    def test_standalone_swr_preserves_focused_poster_and_camera_position(self):
        select_startup_profile(self.page)
        self.page.add_init_script("localStorage.setItem('wv_device_token',"+json.dumps(self.device['token'])+");")
        self.page.goto(self.origin+'/tv')
        self.home(self.page)
        expect(self.page.locator('#wvHomePreload')).to_have_count(0)
        self.page.wait_for_function("""key=>{const s=JSON.parse(localStorage.getItem(key)||'null');
            return s&&s.movie.length>=10&&s.series.length>=10}""",arg=self.snapshot_key)
        page=self.open_page(storage_state=self.page.context.storage_state())
        select_startup_profile(page)
        pending={}
        page.route('**/api/device/catalog/home',
                   lambda route: pending.update({route.request.post_data_json['kind']:route}))
        page.goto(self.origin+'/tv',wait_until='domcontentloaded')
        series=page.locator('.homeRankings .rankRail').last
        movie=page.locator('.homeRankings .rankRail').first
        expect(series.locator('.tile')).to_have_count(10)
        expect(page.locator('.wvHomeLaunchFocus')).to_be_focused()
        old_key=movie.locator('.tile').last.get_attribute('data-item-key')
        cursor=series.locator('.tile').nth(2)
        cursor.focus()
        expect(cursor).to_be_focused()
        page.wait_for_function("""() => document.activeElement.querySelector('.poster')
            && document.activeElement.querySelector('.poster').getBoundingClientRect().top >= 0""")
        page.wait_for_timeout(170)
        old=cursor.evaluate("""node=>{
            window.saved={node,hero:document.querySelector('.homeHero')};
            const r=node.querySelector('.poster').getBoundingClientRect();
            return [r.x,r.y,r.width,r.height,document.scrollingElement.scrollTop]
        }""")
        limit=time.monotonic()+7
        while set(pending)!={'movie','series'} and time.monotonic()<limit:
            page.wait_for_timeout(25)
        self.assertEqual(set(pending),{'movie','series'})
        pending['series'].continue_()
        response=pending['movie'].fetch()
        payload=response.json()
        names=page.evaluate('key=>JSON.parse(localStorage.getItem(key)).movie.slice(0,9).map(x=>x.name)',
                            self.snapshot_key)
        payload['items']=[row for row in payload['items'] if row['name'] in names]
        self.assertGreater(len(payload['items']),0)
        pending['movie'].fulfill(response=response,json=payload)
        expect(movie.locator(f'.tile[data-item-key="{old_key}"]')).to_have_count(0)
        expect(cursor).to_be_focused()
        new=cursor.evaluate("""node=>{
            if(node!==window.saved.node||document.querySelector('.homeHero')!==window.saved.hero)return null;
            const r=node.querySelector('.poster').getBoundingClientRect();
            return [r.x,r.y,r.width,r.height,document.scrollingElement.scrollTop]
        }""")
        self.assertIsNotNone(new,'SWR substituted the focused poster or Hero')
        for before,after in zip(old,new):
            self.assertAlmostEqual(after,before,delta=1)
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        page.close()

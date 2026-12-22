"""TV Home: a shared visual snapshot and strictly profile-scoped viewing history."""
import contextlib
import io
import json
import os
import threading
import tempfile
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from tv_browser_test_setup import select_startup_profile

import server
from catalog_jobs import CatalogJobs
from test_tv_home import provider, fixture_artwork


@contextlib.contextmanager
def public_art_provider(url):
    # Make fixture artwork eligible for the same public static-art checks as
    # production, and serve every matching URL locally through Playwright.
    with provider(url) as response:
        payload = response.read().replace(b'https://art.example.org/fixtures/',
                                          b'https://image.tmdb.org/t/p/w500/').replace(b'.svg', b'.jpg')
    yield io.BytesIO(payload)


class HomeTvProfileCacheTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        jobs = CatalogJobs(folder/'catalog.db', opener=public_art_provider)
        stack.callback(jobs.close)
        stack.enter_context(patch.multiple(
            server, DB=folder/'db.sqlite3', CATALOG_V3=jobs,
            PUBLIC='', RAILWAY=False, SESSIONS={}, ATTEMPTS={}, ARTWORK_THUMBS=fixture_artwork()
        ))
        server.init()
        http = stack.enter_context(ThreadingHTTPServer(('127.0.0.1', 0), server.Handler))
        threading.Thread(target=http.serve_forever, daemon=True).start()
        stack.callback(http.shutdown)
        self.origin = f'http://127.0.0.1:{http.server_port}'
        pw = stack.enter_context(sync_playwright())
        self.browser = pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,
                                         args=['--no-proxy-server'])
        stack.callback(self.browser.close)
        self.page = self.open_page()
        self.device = self.page.request.post(self.origin+'/api/device/register', data={}).json()
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time())+30*86400, self.device['code']))
        jobs.enqueue(self.device['code'], 'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
        self.assertTrue(jobs.process_one())
        self.revision, _ = jobs.direct_source(self.device['code'])
        self.snapshot_key = f'wv_home_snapshot_v1:{self.device["code"]}:{self.revision}'

    auto_profile = True

    def open_page(self, **kwargs):
        width = int(os.environ.get('WV_HOME_PROFILE_WIDTH', '1280'))
        context = self.browser.new_context(viewport={'width':width,'height':1080 if width==1920 else 720},
                                           user_agent=kwargs.pop('user_agent', 'SMART-TV Tizen MSX'), **kwargs)
        self.addCleanup(context.close)
        page = context.new_page()
        if getattr(self, "auto_profile", True):
            select_startup_profile(page)
        page.set_default_timeout(8000)
        def artwork(route):
            name = urlsplit(route.request.url).path.rsplit('/',1)[-1]
            if name == 'broken.jpg':
                route.fulfill(status=404, body='Not found')
                return
            width, height = (1280,720) if name == 'landscape.jpg' else (340,500)
            route.fulfill(content_type='image/svg+xml', body=(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">'
                '<rect width="100%" height="100%" fill="#5868a7"/></svg>'
            ))
        page.route('https://image.tmdb.org/**', artwork)
        return page

    def checkpoint(self, n, title, position=100):
        return dict(id=str(n), version=self.revision, kind='movie', direct=True, category='1',
                    name=title, group='Lançamentos', position=position, duration=500,
                    updated=1700000000000+n)

    def seed(self, *, history=False):
        device = self.device['code']
        storage = {'wv_native_token': self.device['token']}
        values = {
            f'wv_profiles_v1:{device}': {
                'selected':'principal',
                'profiles':[{'id':'principal','name':'Principal','avatar':0},
                            {'id':'other','name':'Segundo','avatar':1}]}}
        def entries(*records):
            return {f'x|{self.revision}|movie|1|{r["id"]}':r for r in records}
        main = self.checkpoint(1, '[Lançamento] Aurora [DUB] FHD')
        alternative = self.checkpoint(2, 'Aurora [4K] [LEG]')
        other = self.checkpoint(4, 'O Viajante')
        silent = self.checkpoint(25, 'Filme 25')
        values[f'wv_resume_v1:{device}:principal'] = entries(main, alternative) if history else entries(main)
        values[f'wv_resume_v1:{device}:other'] = entries(other)
        if history:
            values[f'wv_recent_v1:{device}:principal'] = entries(main, alternative, silent)
            values[f'wv_recent_v1:{device}:other'] = entries(other)
        storage.update({key:json.dumps(value) for key,value in values.items()})
        self.page.add_init_script(
            f'Object.entries({json.dumps(storage)}).forEach(([k,v])=>localStorage.setItem(k,v));'
        )

    def home(self, page):
        hero = page.locator('.homeHero')
        # Real provider-validated movies and series can win the async opening
        # race. Explicitly select the fixture movie when tests require its
        # exact synopsis, historical checkpoint and warm visual snapshot.
        expect(hero.locator('h1')).to_be_visible()
        expect(page.locator('.homeRankings .rankRail')).to_have_count(2)
        expect(page.locator('.homeRankings .rankRail').first.locator('.tile')).to_have_count(10)
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        if hero.locator('h1').text_content() != 'Aurora':
            index=page.wait_for_function("""()=>{
                const h=document.querySelector('.homeHero');
                const index=(h._wvSlides||[]).findIndex(item=>String(item.id)==='1'&&item.kind==='movie');
                return index>=0?{index}:null;
            }""").json_value()['index']
            hero.locator('.dots button').nth(index).click()
        expect(hero.locator('h1')).to_have_text('Aurora')


    def measure_profile_switch(self, page):
        select = page.locator('.profileChoice').filter(has_text='Segundo')
        select.evaluate('''button=>{
          window.profileSwitchTiming=null;
          button.addEventListener('click',function(){
            const started=performance.now(),result={personal:null,complete:null};
            const observer=new MutationObserver(probe);
            function probe(){
              const profile=document.getElementById('profileShortcut');
              const personal=[...document.querySelectorAll('.continueName')].map(node=>node.textContent.trim());
              if(!profile || profile.getAttribute('aria-label')!=='Trocar perfil: Segundo' ||
                 personal.join('|')!=='O Viajante')return;
              if(result.personal===null)result.personal=performance.now()-started;
              if(!document.querySelector('.homeHero h1') ||
                 document.querySelectorAll('.homeRankings .rankRail').length!==2)return;
              result.complete=performance.now()-started;
              window.profileSwitchTiming=result;
              observer.disconnect();
            }
            observer.observe(document.body,{subtree:true,childList:true,attributes:true,characterData:true});
            Promise.resolve().then(probe);
          },{capture:true,once:true});
        }''')
        select.click()
        page.wait_for_function('window.profileSwitchTiming!==null', timeout=8000)
        return page.evaluate('window.profileSwitchTiming')

    def test_profile_switch_preserves_shared_home_and_does_not_refetch(self):
        page = self.page
        self.seed()
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        expect(page.locator('.continueName')).to_have_text(['Aurora'])
        # Wait for both catalog shelves, not unrelated third-party requests.
        page.wait_for_function('''key=>{const snap=JSON.parse(localStorage.getItem(key)||'null');
          return snap&&snap.movie.length>=10&&snap.series.length>=10}''', arg=self.snapshot_key)
        page.evaluate("""() => {
          window.previousHome=[document.querySelector('.homeHero'),...document.querySelectorAll('.homeRankings .rankRail')];
        }""")
        after_switch = []
        def capture(request):
            url = request.url
            if '/api/device/xtream/' in url or '/api/device/catalog/home' in url or urlsplit(url).hostname == 'api.themoviedb.org':
                after_switch.append(urlsplit(url).path)
        page.locator('#profileShortcut').click()
        expect(page.get_by_role('heading', name='Quem vai assistir?')).to_be_visible()
        # Start observing at selection, excluding background work queued by the old Home.
        page.on('request', capture)
        timing = self.measure_profile_switch(page)
        print(' profile switch: personalized DOM {:.1f}ms; with Hero + both Top rails {:.1f}ms'.format(
              timing['personal'], timing['complete']), flush=True)
        expect(page.locator('#profileShortcut')).to_have_attribute('aria-label','Trocar perfil: Segundo')
        expect(page.locator('.continueName')).to_have_text(['O Viajante'])
        expect(page.locator('.continueSection')).not_to_contain_text('Aurora')
        self.home(page)
        self.assertTrue(page.evaluate("""() => {
          const current=[document.querySelector('.homeHero'),...document.querySelectorAll('.homeRankings .rankRail')];
          return current.length===3 && current.every((node,i)=>node===window.previousHome[i]);
        }"""), 'switching profile replaced a shared Home node')
        # Observe any immediate or scheduled catalog refresh after the switch.
        page.wait_for_timeout(750)
        self.assertEqual(after_switch, [], 'switching profile refetched the shared Home')
        page.locator('#profileShortcut').click()
        page.locator('.profileChoice').filter(has_text='Principal').click()
        expect(page.locator('.continueName')).to_have_text(['Aurora'])

    def test_reload_draws_local_snapshot_while_home_api_is_held(self):
        page = self.page
        self.seed()
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        page.wait_for_function('key=>!!localStorage.getItem(key)', arg=self.snapshot_key, timeout=8000)
        snapshot = page.evaluate('key=>localStorage.getItem(key)', self.snapshot_key)
        decoded = json.loads(snapshot)
        self.assertEqual(decoded['schema'], 1)
        self.assertTrue(any(row.get('logo','').startswith('https://image.tmdb.org/')
                            for row in decoded['movie']))
        self.assertFalse(self.device['token'] in snapshot, 'device token leaked into the visual snapshot')
        self.assertNotIn('username=', snapshot)
        self.assertNotIn('password=', snapshot)
        self.assertNotIn('position', snapshot)
        restored = self.open_page(storage_state=page.context.storage_state())
        pending = []
        def hold(route):
            pending.append(route)
        restored.route('**/api/device/catalog/home', hold)
        tick = time.monotonic()
        restored.goto(self.origin+'/tv?from=msx', wait_until='domcontentloaded')
        expect(restored.locator('.homeHero h1')).to_have_text('Aurora', timeout=1800)
        expect(restored.locator('.homeRankings .rankRail')).to_have_count(2, timeout=1800)
        expect(restored.locator('.wvGranted')).to_have_count(0)
        poster = restored.locator('.homeRankings .rankRail .tile img').first
        expect(poster).to_be_visible(timeout=1800)
        poster.evaluate('img=>img.decode()')
        first_paint = time.monotonic()-tick
        # No Home API responses were available before the cached visual content.
        restored.wait_for_timeout(max(0, (2.0-(time.monotonic()-tick))*1000))
        self.assertTrue(pending, 'opening Home did not revalidate the local snapshot')
        for route in pending[:]:
            route.continue_()
        self.assertLess(first_paint, 2.0, f'cached Home only appeared after {first_paint:.3f}s')
        print(f' cached Home + decoded poster after {first_paint:.3f}s with curation held 2s', flush=True)

    def test_swr_restores_cursor_within_the_updated_shelf(self):
        self.seed()
        page = self.page
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        page.wait_for_function(
            """key=>{const s=JSON.parse(localStorage.getItem(key)||'null');return s&&s.series.length>=10}""",
            arg=self.snapshot_key,
        )
        stored = page.context.storage_state()
        for width, height in ((1280,720), (1920,1080)):
            with self.subTest(width=width):
                restored = self.open_page(storage_state=stored)
                restored.set_viewport_size({'width':width,'height':height})
                pending = {}
                restored.route('**/api/device/catalog/home',
                               lambda route: pending.update({route.request.post_data_json['kind']:route}))
                restored.goto(self.origin+'/tv?from=msx', wait_until='domcontentloaded')
                rail = restored.locator('.homeRankings .rankRail').last
                tiles = rail.locator('.tile')
                expect(tiles).to_have_count(10)
                expect(restored.locator('#catalog')).not_to_have_attribute('inert','')
                expect(restored.locator('.wvHomeLaunchFocus')).to_be_focused()
                # A cache refresh may update art for a focused item, or remove it.
                # If removed, the cursor must stay on this shelf, not jump to films.
                cursor = tiles.last
                cursor.focus()
                expect(cursor).to_be_focused()
                old_key = cursor.get_attribute('data-item-key')
                next_key = tiles.nth(8).get_attribute('data-item-key')
                until = time.monotonic() + 5
                while set(pending) != {'movie', 'series'} and time.monotonic() < until:
                    restored.wait_for_timeout(20)
                self.assertEqual(set(pending), {'movie', 'series'})
                pending['movie'].continue_()
                response = pending['series'].fetch()
                data = response.json()
                # Use the focus key rendered by the app, matching the snapshot's row id.
                stored_series = restored.evaluate('key=>JSON.parse(localStorage.getItem(key)).series', self.snapshot_key)
                removed_name = stored_series[9]['name']
                original_len = len(data['items'])
                names = {row['name'] for row in stored_series[:9]}
                data['items'] = [row for row in data['items'] if row['name'] in names and row['name'] != removed_name]
                self.assertLess(len(data['items']), original_len)
                pending['series'].fulfill(response=response, json=data)
                expect(rail.locator(f'.tile[data-item-key="{old_key}"]')).to_have_count(0)
                target = rail.locator(f'.tile[data-item-key="{next_key}"]')
                expect(target).to_be_focused()
                restored.wait_for_function("""() => {
                    const port=document.getElementById('catalog');
                    const item=document.activeElement.querySelector('.poster');
                    return port.scrollTop===0&&item&&item.getBoundingClientRect().top>=0;
                }""")
                from test_tv_focus import TvFocusTests
                TvFocusTests.assert_cursor(self, restored, target)
                self.assertEqual(target.locator('.poster').evaluate(
                    'node=>getComputedStyle(node).outlineWidth'), '4px')
                self.assertEqual('rgb(255, 255, 255)', target.locator('.poster').evaluate(
                    "node=>getComputedStyle(node,'::after').borderColor"))
                self.assertIn('rgb(168, 85, 247)', target.locator('.poster').evaluate(
                    "node=>getComputedStyle(node,'::after').boxShadow"))

    def test_remove_continue_clears_all_title_variants_and_recent_cards_have_covers(self):
        page = self.page
        self.seed(history=True)
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        expect(page.locator('.continueName')).to_have_text(['Aurora'])
        page.locator('.continueCard .resumeRemove').first.click()
        expect(page.locator('.continueSection')).to_have_count(0)
        page.locator('#profileShortcut').click()
        page.locator('.profilePersonal button').filter(has_text='Vistos por último').click()
        expect(page.get_by_role('heading', name='Vistos por último')).to_be_visible()
        cards = page.locator('.recentHistoryTile')
        expect(cards).to_have_count(1)
        expect(cards).to_contain_text('Filme 25')
        expect(cards).not_to_contain_text('Aurora')
        expect(cards.locator('.poster img')).to_be_visible()
        page.wait_for_function("""() => {
          const img=document.querySelector('.recentHistoryTile .poster img');
          return img && img.complete && img.naturalWidth>0;
        }""", timeout=6000)
        page.keyboard.press('Escape')
        self.home(page)
        expect(page.locator('.continueSection')).to_have_count(0)
        page.locator('#profileShortcut').click()
        page.locator('.profileChoice').filter(has_text='Segundo').click()
        expect(page.locator('.continueName')).to_have_text(['O Viajante'])

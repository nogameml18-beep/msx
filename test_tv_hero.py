"""Verify Hero priority, real portrait fallback and rotation in Chromium."""
import contextlib
import io
import json
import os
import re
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from tv_browser_test_setup import select_startup_profile

import server
from catalog_jobs import CatalogJobs


MOVIES = ('Retrato Apenas', 'Primeiro Fundo', 'Segundo Fundo')


@contextlib.contextmanager
def hero_provider(url):
    params = parse_qs(urlsplit(url).query)
    action = params.get('action', [''])[0]
    art = 'https://hero.example.invalid/'
    if not action:
        result = {'user_info': {'auth': 1, 'status': 'Active'}}
    elif action.endswith('_categories'):
        result = [{'category_id': '1', 'category_name': 'Geral'}]
    elif action == 'get_vod_streams':
        result = [{'stream_id': i, 'category_id': '1', 'name': name,
                   'stream_icon': art+'poster.svg', 'rating': 11-i}
                  for i, name in enumerate(MOVIES, 1)]
    elif action == 'get_vod_info':
        result = {'info': {'backdrop_path': [
            art+('portrait.svg', 'wide-first.svg', 'wide-second.svg')[int(params['vod_id'][0])-1]
        ]}}
    elif action == 'get_series':
        result = []
    else:
        raise AssertionError(action)
    yield io.BytesIO(json.dumps(result).encode())


class TvHeroTests(unittest.TestCase):
    def test_hero_prefers_verified_widescreen_and_can_use_real_poster_fallback(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
            folder = Path(directory)
            jobs = CatalogJobs(folder/'catalog.db', opener=hero_provider)
            stack.callback(jobs.close)
            stack.enter_context(patch.multiple(server, DB=folder/'db.sqlite3', CATALOG_V3=jobs,
                             PUBLIC='', RAILWAY=False, SESSIONS={}, ATTEMPTS={}))
            server.init()
            http = stack.enter_context(ThreadingHTTPServer(('127.0.0.1',0),server.Handler))
            threading.Thread(target=http.serve_forever,daemon=True).start()
            stack.callback(http.shutdown)
            origin=f'http://127.0.0.1:{http.server_port}'
            pw=stack.enter_context(sync_playwright())
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            stack.callback(browser.close)
            api=browser.new_context().request
            device=api.post(origin+'/api/device/register',data={}).json()
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+30*86400,device['code']))
            jobs.enqueue(device['code'],'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
            self.assertTrue(jobs.process_one())

            def open_page(artworks):
                page=browser.new_page(viewport={'width':1280,'height':720},user_agent='SMART-TV Tizen MSX')
                select_startup_profile(page)
                page.clock.install()
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(device['token'])+');')
                def serve(route):
                    path=urlsplit(route.request.url).path
                    if not artworks:
                        route.fulfill(status=404)
                        return
                    w,h=(1280,720) if artworks is True and path.startswith('/wide-') else (340,500)
                    route.fulfill(content_type='image/svg+xml',body=f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"><rect width="100%" height="100%" fill="purple"/></svg>')
                page.route('https://hero.example.invalid/**',serve)
                page.goto(origin+'/tv?from=msx')
                expect(page.locator('#catalog')).not_to_have_attribute('inert','')
                expect(page.locator('.wvHomeLaunchFocus')).to_be_focused()
                return page

            page=open_page(True)
            hero=page.locator('.homeHero')
            expect(hero.locator('h1')).to_have_text('Primeiro Fundo')
            expect(hero.locator('.wvHeroBackdrop.wvHeroOn')).to_have_attribute('src',re.compile(r'wide-first\.svg$'))
            hero.evaluate("""h=>{window.heroTitles=[];new MutationObserver(()=>{
               const title=h.querySelector('h1');if(title)window.heroTitles.push(title.textContent);
            }).observe(h,{subtree:true,childList:true,characterData:true});}""")
            page.clock.fast_forward(8100)
            expect(hero.locator('h1')).to_have_text('Segundo Fundo')
            page.clock.fast_forward(8100)
            expect(hero.locator('h1')).to_have_text('Primeiro Fundo')
            self.assertNotIn('Retrato Apenas', page.evaluate("window.heroTitles"))
            page.close()

            page=open_page('poster')
            hero=page.locator('.homeHero')
            expect(hero.locator('h1')).to_have_text('Retrato Apenas')
            real=hero.locator('.wvHeroBackdrop.wvHeroOn').last
            expect(real).to_have_attribute('src',re.compile(r'poster\.svg$'))
            self.assertGreater(real.evaluate('image=>image.naturalWidth'),200)
            page.close()

            page=open_page(False)
            hero=page.locator('.homeHero')
            expect(hero.locator('.heroContent')).to_have_text('Explore seu catálogo de filmes e séries')
            page.clock.fast_forward(16000)
            expect(hero.locator('h1')).to_have_count(0)
            expect(hero.locator('.wvHeroBackdrop')).to_have_count(0)
            # The shelf already prunes failed covers independently. Any
            # remaining real item must still support an explicit preview.
            poster=page.locator('.homeRankings .tile').first
            expect(poster).to_be_visible()
            chosen=poster.get_attribute('aria-label')
            poster.focus()
            expect(hero.locator('h1')).to_have_text(chosen)
            page.close()

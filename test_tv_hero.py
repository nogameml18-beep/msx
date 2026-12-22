"""Verify Hero priority, real portrait fallback and rotation in Chromium."""
import contextlib
import io
import json
import os
import re
import tempfile
import threading
import time
from tv_browser_test_setup import browser_artwork_namespace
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
    art = 'https://art.example.org/fixtures/'
    if not action:
        result = {'user_info': {'auth': 1, 'status': 'Active'}}
    elif action.endswith('_categories'):
        result = [{'category_id': '1', 'category_name': 'Geral'}]
    elif action == 'get_vod_streams':
        result = [{'stream_id': i, 'category_id': '1', 'name': name,
                   'stream_icon': art+'poster.svg', 'rating': 11-i}
                  for i, name in enumerate(MOVIES, 1)]
    elif action == 'get_vod_info':
        result = {'info': {'plot': 'Uma sinopse da lista com espaço para o título e todos os botões. '*7, 'backdrop_path': [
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
            stack.enter_context(browser_artwork_namespace())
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

            def open_page(artworks, path='/tv?from=msx', viewport=(1280,720), aftm=False):
                ua='Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LVY48F; wv) Chrome/59.0 Mobile Safari/537.36' if aftm else 'SMART-TV Tizen MSX'
                page=browser.new_page(viewport={'width':viewport[0],'height':viewport[1]},user_agent=ua)
                if aftm:
                    page.context.new_cdp_session(page).send('Emulation.setCPUThrottlingRate',{'rate':6})
                select_startup_profile(page)
                page.clock.install()
                page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(device['token'])+');')
                def serve(route):
                    path=urlsplit(route.request.url).path
                    if not artworks:
                        route.fulfill(status=404)
                        return
                    w,h=(1280,720) if artworks is True and path.startswith('/fixtures/wide-') else (340,500)
                    route.fulfill(content_type='image/svg+xml',body=f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"><rect width="100%" height="100%" fill="purple"/></svg>')
                page.route('https://art.example.org/fixtures/**',serve)
                page.goto(origin+path)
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
            # Native focus on a Hero control blocks automatic rotation.
            hero.locator('.heroFavorite').focus()
            page.clock.fast_forward(16000)
            expect(hero.locator('h1')).to_have_text('Primeiro Fundo')
            # Moving focus away gives the current title a full new slide interval.
            page.locator('#topNav [data-nav=home]').focus()
            page.clock.fast_forward(7100)
            expect(hero.locator('h1')).to_have_text('Primeiro Fundo')
            page.clock.fast_forward(1100)
            expect(hero.locator('h1')).to_have_text('Segundo Fundo')
            layout=hero.evaluate("""h=>{
              const bounds=s=>h.querySelector(s).getBoundingClientRect(),
                    actions=bounds('.heroActions'), dots=bounds('.dots'),
                    plot=bounds('.heroSynopsis'), details=bounds('.heroInfoButton svg'),
                    marker=bounds('.dots button.active .wvHeroDot');
              return {dotsTop:dots.top, actionsBottom:actions.bottom,
                plotBottom:plot.bottom, actionsTop:actions.top,
                detailWidth:details.width, markerW:marker.width,markerH:marker.height};
            }""")
            self.assertGreater(layout['dotsTop'],layout['actionsBottom'])
            self.assertGreater(layout['actionsTop'],layout['plotBottom'])
            self.assertGreater(layout['detailWidth'],10)
            self.assertGreater(layout['markerW'],layout['markerH'])
            page.clock.fast_forward(8100)
            expect(hero.locator('h1')).to_have_text('Primeiro Fundo')
            self.assertNotIn('Retrato Apenas', page.evaluate("window.heroTitles"))
            # Rapid manual selection cannot leave text from the earlier slide.
            for index in (2,0,1,0):
                hero.locator('.dots button').nth(index).click()
            expect(hero.locator('h1')).to_have_text('Primeiro Fundo')
            page.clock.fast_forward(8200)
            expect(hero.locator('h1')).to_have_text('Primeiro Fundo')
            self.assertTrue(set(page.evaluate('window.heroTitles'))<=set(MOVIES))
            page.close()

            page=open_page(True, '/msx/cinema?from=msx', (960,540), True)
            hero=page.locator('.homeHero')
            expect(hero.locator('h1')).to_have_text('Primeiro Fundo')
            active=hero.locator('.dots button[aria-pressed=true] .wvHeroDot')
            dots=hero.locator('.dots').bounding_box()
            controls=hero.locator('.heroActions').bounding_box()
            marker=active.bounding_box()
            self.assertGreater(dots['y'],controls['y']+controls['height'])
            self.assertGreater(marker['width'],marker['height'])
            self.assertEqual(page.evaluate("document.scrollingElement.scrollTop"),0)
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
            page.clock.fast_forward(16000)
            expect(hero.locator('h1')).to_have_text('Retrato Apenas')
            expect(hero.locator('.wvHeroBackdrop')).to_have_count(0)
            expect(hero.get_by_role('button',name=re.compile('Assistir'))).to_be_visible()
            movie_shelf=page.locator('.homeRankings .homeSection').first
            expect(movie_shelf.locator('.tile')).to_have_count(len(MOVIES))
            poster=movie_shelf.get_by_role('button',name='Segundo Fundo')
            expect(poster).to_be_visible()
            chosen=poster.get_attribute('aria-label')
            poster.focus()
            expect(hero.locator('h1')).to_have_text(chosen)
            page.close()

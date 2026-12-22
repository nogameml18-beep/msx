"""Exercise Smart TV Home controls through the actual HTTP and Xtream routes."""
import contextlib
import io
import json
import os
import re
import subprocess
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
from test_tv_home import provider, fixture_artwork


@contextlib.contextmanager
def controls_provider(url):
    action = parse_qs(urlsplit(url).query).get('action', [''])[0]
    if action == 'get_live_categories':
        yield io.BytesIO(json.dumps([{'category_id': '1', 'category_name': 'Futebol'}]).encode())
    elif action == 'get_series_info':
        yield io.BytesIO(json.dumps({'info': {'duration': '00:16:00', 'plot': 'Conheça Horizonte.'},
            'episodes': {'1': [{'id': '81', 'title': 'Episódio piloto', 'episode_num': 1, 'container_extension': 'mp4'}],
                         '2': [{'id': '82', 'title': 'Temporada 2 estreia', 'episode_num': 1, 'container_extension': 'mp4'}]}}).encode())
    elif action == 'get_short_epg':
        yield io.BytesIO(b'{"epg_listings":[]}')
    else:
        with provider(url) as result:
            yield result


class HomeTvControlsTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(browser_artwork_namespace())
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.folder = folder
        jobs = CatalogJobs(folder/'catalog.db', opener=controls_provider)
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
        browser = pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,
                                     args=['--no-proxy-server'])
        stack.callback(browser.close)
        page = browser.new_page(viewport={'width': 1280, 'height': 720},
                                user_agent='SMART-TV Tizen MSX')
        select_startup_profile(page)
        self.page = page
        page.set_default_timeout(8000)
        self.errors = []
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        device = page.request.post(self.origin+'/api/device/register', data={}).json()
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time())+30*86400, device['code']))
        jobs.enqueue(device['code'], 'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
        self.assertTrue(jobs.process_one())
        revision,_=jobs.direct_source(device['code'])
        for kind in ('movie','series'):
            # Deterministic real-image validation for control tests, independent
            # of the timing of the background worker during Chromium startup.
            req={'token':device['token'],'version':revision,'kind':kind,
                 'home_fast':True,'artwork_thumbs':True,'parental_filter':True}
            for attempt in range(30):
                response=page.request.post(self.origin+'/api/device/catalog/home',data=req)
                self.assertEqual(response.status,200)
                if response.json().get('shelves',{}).get('hero_candidates'):break
                time.sleep(.1)
            else:self.fail('Fixture artwork was not verified: '+kind)
        page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(device['token'])+');')
        def artwork(route):
            name = urlsplit(route.request.url).path.rsplit('/', 1)[-1]
            if name == 'broken.jpg':
                route.fulfill(status=404)
                return
            width, height = (1280, 720) if name == 'landscape.jpg' else (340, 500)
            route.fulfill(content_type='image/svg+xml', body=(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">'
                '<rect width="100%" height="100%" fill="#5868a7"/></svg>'
            ))
        page.route('https://art.example.org/fixtures/**', artwork)
        page.goto(self.origin+'/tv?from=msx')
        expect(page.locator('.homeHero h1')).to_be_visible(timeout=15000)
        expect(page.locator('#wvHomePreload')).to_have_count(0)
        if page.locator('.homeHero h1').inner_text()!='Aurora':
            # Either validated film or series may finish the asynchronous warmup
            # first; these control fixtures deliberately exercise the movie.
            page.locator('.homeRankings .rankRail').first.get_by_role('button',name='Aurora',exact=True).focus()
            expect(page.locator('.homeHero h1')).to_have_text('Aurora',timeout=10000)
            page.locator('#topNav [data-nav=home]').focus()

    def remote(self, target):
        target.focus()
        self.page.keyboard.press('Enter')

    def assert_home(self):
        expect(self.page.locator('.homeHero h1')).to_have_text('Aurora')
        expect(self.page.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current', 'page')

    def test_hero_favorite_details_playback_and_personal_actions(self):
        page = self.page
        media = self.folder/'fixture.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=size=160x90:rate=15', '-t', '18', '-c:v', 'libx264',
                        '-g', '15', '-pix_fmt', 'yuv420p', '-movflags', 'faststart', str(media)], check=True)
        media_requests = []
        payload=media.read_bytes()
        def movie(route):
            media_requests.append(urlsplit(route.request.url).path)
            match=re.fullmatch(r'bytes=(\d+)-(\d*)',route.request.headers.get('range',''))
            headers={'Accept-Ranges':'bytes'}
            if match:
                low=int(match[1]); high=min(len(payload)-1,int(match[2])) if match[2] else len(payload)-1
                headers['Content-Range']=f'bytes {low}-{high}/{len(payload)}'
                route.fulfill(status=206,content_type='video/mp4',headers=headers,body=payload[low:high+1])
            else:
                route.fulfill(status=200,content_type='video/mp4',headers=headers,body=payload)
        page.route('http://example.invalid/movie/**', movie)
        page.route('http://example.invalid/series/**', movie)
        hero = page.locator('.homeHero')
        favorite = hero.locator('.heroFavorite')
        expect(favorite).to_have_attribute('aria-pressed', 'false')
        self.remote(favorite)
        expect(favorite).to_have_attribute('aria-pressed', 'true')
        favorites = page.locator('[data-personal=fav]')
        expect(favorites.locator('.personalPoster')).to_have_count(1)
        expect(favorites.locator('.personalPoster')).to_contain_text('Aurora')
        page.reload()
        self.assert_home()
        expect(favorite).to_have_attribute('aria-pressed','true')
        expect(favorites.locator('.personalPoster')).to_have_count(1)

        info = hero.get_by_role('button', name='Detalhes', exact=True)
        self.remote(info)
        expect(page.locator('#detailTitle')).to_have_text('Aurora')
        expect(page.locator('#detailSynopsis')).to_contain_text('Uma viagem sob o céu do norte.')
        expect(page.locator('#detailFacts')).to_contain_text('1h 42min')
        expect(page.locator('#play')).to_be_hidden()
        self.assertEqual(media_requests, [], 'opening information must not start playback')
        page.keyboard.press('Shift+Tab')
        self.assertTrue(page.locator('#detail').evaluate('d=>d.contains(document.activeElement)'))
        self.remote(page.locator('#detailFav'))
        expect(page.locator('#detailFav')).to_contain_text('Favoritar')
        self.remote(page.locator('#detailFav'))
        expect(page.locator('#detailFav')).to_contain_text('Favoritado')
        self.remote(page.locator('#detailLater'))
        page.keyboard.press('Escape')
        expect(page.locator('#detail')).to_be_hidden()
        expect(info).to_be_focused()

        self.remote(hero.locator('.heroActions .primary'))
        expect(page.locator('#play')).to_be_visible()
        page.wait_for_function("v=>v.videoWidth>0 && v.currentTime>0.1",
                               arg=page.locator('#video').element_handle(), timeout=10000)
        self.assertIn('/movie/test/fake/1.mp4', media_requests)
        page.evaluate("document.querySelector('#video').currentTime=11")
        page.wait_for_function("v=>!v.seeking && v.currentTime>=11",arg=page.locator('#video').element_handle())
        page.keyboard.press('Escape')
        expect(page.locator('#play')).to_be_hidden()
        self.assert_home()
        resume=page.locator('.continueTile')
        expect(resume).to_contain_text('Aurora')
        self.remote(resume)
        page.wait_for_function("v=>v.videoWidth>0 && v.currentTime>=10",
                               arg=page.locator('#video').element_handle())
        page.keyboard.press('Escape')
        expect(page.locator('#play')).to_be_hidden()

        horizon=page.get_by_role('button',name='Horizonte',exact=True).first
        self.remote(horizon)
        self.remote(page.locator('#detailPlay'))
        season=page.get_by_role('button',name='Temporada 2',exact=True)
        expect(season).to_be_visible()
        self.remote(season)
        episode=page.locator('.episodeButton').filter(has_text='Temporada 2 estreia')
        self.remote(episode)
        page.wait_for_function("v=>v.videoWidth>0 && v.currentTime>0.1",
                               arg=page.locator('#video').element_handle())
        self.assertIn('/series/test/fake/82.mp4',media_requests)
        page.keyboard.press('Escape')
        expect(episode).to_be_focused()
        page.keyboard.press('Escape')
        expect(horizon).to_be_focused()

        prior_hero=hero.element_handle()
        shown=hero.locator('h1').text_content()
        self.remote(page.locator('#wvLaterShortcut'))
        expect(page.get_by_role('heading', name='Assistir mais tarde')).to_be_visible()
        expect(page.locator('.laterCard')).to_have_count(1)
        expect(page.locator('.laterCard')).to_contain_text('Aurora')
        self.remote(page.locator('.laterCard').get_by_role('button', name=re.compile(r'^Remover .*Aurora.* de Assistir mais tarde$')))
        expect(page.get_by_text('Nenhum título salvo para assistir mais tarde.', exact=True)).to_be_visible()
        expect(page.get_by_role('heading',name='Favoritos do perfil')).to_be_visible()
        expect(page.locator('.laterCard')).to_contain_text('Aurora')
        self.remote(page.get_by_role('button', name='Voltar ao início', exact=True))
        expect(hero.locator('h1')).to_have_text(shown)
        self.assertTrue(hero.evaluate('(hero,previous)=>hero===previous',prior_hero))
        page.locator('.rankRail').first.get_by_role('button',name='Aurora',exact=True).focus()
        self.assert_home()
        # The compositor hides Hero controls when shelves are onscreen.
        # Return to the top as a remote user would, before activating Favorite.
        expect(hero).to_have_css('visibility', 'hidden')
        page.keyboard.press('Escape')
        expect(hero).to_be_visible()
        expect(favorite).to_have_attribute('aria-pressed', 'true')
        self.remote(favorite)
        expect(favorite).to_have_attribute('aria-pressed', 'false')
        expect(favorites).to_have_count(0)

        # No generic giant blocks on Premium Home. Playback, favorites,
        # series episodes and saved-list removal were exercised above.
        expect(page.locator('.homeUtilities')).to_have_count(0)
        expect(page.locator('#wvSurpriseShortcut')).to_have_count(0)
        expect(page.get_by_role('heading',name='Minha Lista')).to_have_count(0)  # Home só Top 10
        self.assertEqual(self.errors, [])

    def test_top_controls_navigate_refresh_search_and_return(self):
        page = self.page
        nav = page.locator('#topNav')
        self.remote(page.locator('#profileShortcut'))
        expect(page.get_by_role('heading', name='Quem vai assistir?')).to_be_visible()
        page.keyboard.press('Escape')
        self.assert_home()
        self.remote(page.locator('#settingsShortcut'))
        expect(page.get_by_role('heading', name='Configurações')).to_be_visible()
        page.keyboard.press('Escape')
        self.assert_home()

        expect(page.locator('#exitMsx')).to_have_count(0)
        home = nav.locator('[data-nav=home]')
        home.focus()
        page.keyboard.press('Escape')
        expect(page.get_by_role('dialog',name='Deseja sair?')).to_be_visible()
        self.remote(page.locator('#cinemaExitCancel'))
        expect(home).to_be_focused()

        with page.expect_response(lambda r: r.url.split('?',1)[0].endswith('/api/device/status')) as status:
            self.remote(page.locator('#refresh'))
        self.assertEqual(status.value.status, 200)
        self.assert_home()

        search = page.locator('#search')
        self.remote(page.locator('#searchShortcut'))
        expect(search).to_be_focused()
        search.fill('Aurora')
        page.keyboard.press('Enter')
        expect(page.get_by_role('heading', name='Pesquisar no catálogo')).to_be_visible()
        expect(page.locator('#content .tile').filter(has_text='Aurora').first).to_be_visible()
        page.keyboard.press('Escape')
        self.assert_home()

        for route in ('movie', 'series', 'sport', 'live'):
            with self.subTest(route=route):
                self.remote(nav.locator('[data-nav='+route+']'))
                expect(nav.locator('[data-nav='+route+']')).to_have_attribute('aria-current', 'page')
                if route in ('movie', 'series'):
                    expect(page.locator('.wvVodCard').first).to_be_visible()
                    page.keyboard.press('Escape')  # Reveal the catalog navigation before Back to Home.
                    expect(nav.locator('[data-nav='+route+']')).to_be_focused()
                else:
                    expect(page.locator('.liveCinema .channelButton').first).to_be_visible()
                if route == 'live':
                    page.keyboard.press('Escape')  # Reveal the navigation without replacing the Live guide.
                    expect(nav.locator('[data-nav=live]')).to_be_focused()
                    self.remote(nav.locator('[data-nav=home]'))
                else:
                    page.keyboard.press('Escape')
                self.assert_home()
        self.assertEqual(self.errors, [])

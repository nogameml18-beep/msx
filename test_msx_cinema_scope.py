"""The new MSX cinema is a separate HTML asset; Android's /tv is unchanged."""
import json
import re
import unittest
from urllib.request import Request, urlopen

import server
import test_catalog_api as fixture


TIZEN = 'Mozilla/5.0 (SMART-TV; Linux; Tizen 6.5) MSX'
LG = 'Mozilla/5.0 (Web0S; Linux) MSX'


class MsxCinemaScopeTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown

    def read(self, path, ua=TIZEN):
        origin = f'http://127.0.0.1:{self.http.server_port}'
        with urlopen(Request(origin+path, headers={'User-Agent': ua})) as response:
            return response.read().decode(), response.headers

    def test_msx_route_and_bootstrap_do_not_change_android(self):
        android = self.read('/tv', 'Mozilla/5.0 (Linux; Android 14) Chrome/138 Mobile')[0]
        self.assertEqual(android, server.ASSETS['msx-tv.html'])
        self.assertNotIn('wvMsxCinemaEnhancements', android)
        self.assertIn("r.package!=='validated'",android)  # shared, gated by wvWebVodEligible
        self.assertNotIn('wvMsxCinemaEnhancements', self.read('/tv?from=msx')[0])
        for ua in (TIZEN, LG, 'Linux Android AFTM Media Station X'):
            start = json.loads(self.read('/msx/start.json', ua)[0])
            # Schema oficial do start: sem tvUrl; o Cinema é a entrada
            # versionada que o plugin abre a partir do parameter.
            self.assertEqual(set(start), {'name', 'version', 'parameter'})
            self.assertRegex(server.MSX_CINEMA_ENTRY,
                             r'^/msx/cinema\?v=[a-f0-9]{10}&from=msx$')
            cinema, headers = self.read(server.MSX_CINEMA_ENTRY, ua)
            self.assertIn('wvMsxCinemaEnhancements', cinema)
            self.assertIn("r.package!=='validated'",cinema)
            self.assertIn('no-store', headers['Cache-Control'])
            self.assertIn('id="topNav"', cinema)

    def test_explicit_json_does_not_replace_modern_start_or_excluded_hosts(self):
        modern = json.loads(self.read('/msx/start.json')[0])
        native = json.loads(self.read('/msx/start.json?mode=json')[0])
        self.assertIn('interaction:launch@', modern['parameter'])
        self.assertIn('interaction:home@', native['parameter'])
        self.assertRegex(native['parameter'], r'/msx/plugin\.html\?v=[a-f0-9]{10}&mode=json$')
        self.assertNotIn('tvUrl', native)
        win = json.loads(self.read('/msx/start.json?mode=json', 'Windows NT 10.0 MSX')[0])
        self.assertNotIn('mode=json', win['parameter'])
        for ua in ('Roku MSX','VIDAA MSX'):
            excluded = json.loads(self.read('/msx/start.json?mode=json',ua)[0])
            self.assertNotIn('/msx/cinema', str(excluded))
            self.assertNotIn('mode=json', excluded['parameter'])


class MsxCinemaFilmTests(unittest.TestCase):
    # Use the standard fixture's local HTTP catalog and deterministic images.
    from test_tv_movie_details import MovieDetailBrowserTests as Film
    setUp = Film.setUp
    open_page = Film.open_page
    film_page = Film.film_page
    open_detail = Film.open_detail
    active = Film.active

    def test_msx_film_back_port_posters_and_retained_actor(self):
        from playwright.sync_api import expect

        for width,height in ((1280,720),(1920,1080)):
            page=self.film_page(size=(width,height),msx_entry=server.MSX_CINEMA_ENTRY,
                                ua='Mozilla/5.0 (Linux; Android 5.1.1; AFTM) MSX',
                                missing_title='4K UHD | 2025 — Lenda HDR')
            cdp=page.context.new_cdp_session(page)
            cdp.send('Emulation.setCPUThrottlingRate',{'rate':6})
            page.set_default_timeout(15000)
            detail=self.open_detail(page,False)
            self.assertEqual(page.locator('meta[name=wvMsxCinemaEnhancements]').count(),1)
            port=detail.locator('.wvmdPort')
            back=detail.locator('.wvmdBack')
            self.assertLessEqual(back.bounding_box()['y']+back.bounding_box()['height'],port.bounding_box()['y'])
            expect(detail.locator('.wvmdPoster img').first).to_be_visible()
            self.assertAlmostEqual(detail.locator('.wvmdPoster').first.evaluate('el=>el.clientHeight/el.clientWidth'),1.5,delta=.03)
            expect(detail.locator('.wvmdRelated').filter(has_text='Lenda HDR').first.locator('.wvmdPoster')).to_have_text('LE')
            actor=detail.locator('.wvmdActor').first
            actor.locator('img').wait_for(state='visible')
            actor.locator('img').evaluate("e=>{window.__firstAvatar=e}")
            actor.click()
            expect(page.get_by_role('heading',name='Buscar filmes por elenco')).to_have_count(0)
            expect(detail.locator('#wvMovieDetails')).to_be_visible()
            expect(actor.locator('img')).to_be_visible()
            self.assertTrue(actor.locator('img').evaluate('e=>window.__firstAvatar===e'))
            self.assertEqual(port.evaluate('e=>e.scrollTop'),0)
            page.close()

"""MSX-only virtual focus, artwork, and season-picker regression checks."""
import io
import time
import unittest
from unittest.mock import patch

from playwright.sync_api import expect

import server
import test_tv_vod_virtual_catalog as catalog_fixture
import test_catalog_api as api_fixture


class MsxSeriesTitleEndpointTests(unittest.TestCase):
    setUp = api_fixture.ApiTests.setUp
    tearDown = api_fixture.ApiTests.tearDown
    post = api_fixture.ApiTests.post

    def test_imported_series_title_uses_explicit_metadata_not_every_numeric_prefix(self):
        _, device, _ = self.post('/api/device/register', {})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time()) + 3600, device['code']))
        m3u = """#EXTM3U
#EXTINF:-1 group-title="Séries" series-title="Contra Todos",1 CONTRA TODOS S01E01 - A Justiça é Cega
https://example.invalid/series/1.mp4
#EXTINF:-1 group-title="Séries" series-title="3 Body Problem",3 Body Problem S01E01 - Countdown
https://example.invalid/series/2.mp4
#EXTINF:-1 group-title="Séries",24 Horas S01E01 - Midnight
https://example.invalid/series/3.mp4
""".encode()
        store = server.CATALOG_V3.store
        store.import_stream(device['code'], io.BytesIO(m3u))
        version = store.summary(device['code'])['version']
        rows = store.page(device['code'], kind='series', version=version)['items']
        expected = ('Contra Todos', '3 Body Problem', '24 Horas')
        self.assertEqual(len(rows), len(expected))
        with patch.object(server.MOVIE_METADATA, 'series', return_value=None):
            for row, title in zip(rows, expected):
                status, result, _ = self.post('/api/device/msx/series/details', {
                    'token': device['token'], 'version': version, 'seq': row['seq']})
                self.assertEqual(status, 200, result)
                self.assertEqual(result['title'], title)


class MsxSeriesControlsTests(unittest.TestCase):
    fixture = catalog_fixture.VodVirtualCatalogTests
    setUp = fixture.setUp
    page_at = fixture.page_at
    remote = staticmethod(fixture.remote)

    def test_bookmark_is_vector_and_busy_draw_does_not_reset_cast_or_spill_rail(self):
        cast = [{"id": n, "name": "Nome Comprido do Elenco %s" % n, "character": "Personagem da série",
                 "profile_path": "/person.jpg"} for n in range(1, 13)]
        metadata = {"id": 55, "name": "Série 2140", "first_air_date": "2024-01-01", "credits": {"cast": cast}}
        with patch.object(server.MOVIE_METADATA, "series", return_value=metadata):
            page, catalog, _, errors = self.page_at(1280, 720, "series", "/msx/cinema?from=msx")
            cdp = page.context.new_cdp_session(page)
            cdp.send("Emulation.setCPUThrottlingRate", {"rate": 6})
            page.route("https://image.tmdb.org/**", lambda route: route.fulfill(
                content_type="image/svg+xml",
                body='<svg xmlns="http://www.w3.org/2000/svg" width="185" height="185"/>'))
            self.remote(page, catalog.locator('.wvVodCard[data-vod-index="0"]'))
            panel = page.locator("#detail")
            later = panel.locator("#detailLater")
            expect(later.locator("svg path")).to_have_attribute("fill", "none")
            expect(later.locator("svg")).to_be_visible()
            later.click()
            expect(later).to_have_attribute("aria-pressed", "true")
            expect(later.locator("svg path")).to_have_attribute("fill", "currentColor")
            actor = panel.locator(".wvSeriesCast button").first
            expect(actor.locator(".wvSeriesMediaLoaded img")).to_be_visible()
            actor.locator("img").evaluate("img=>window.wvOriginalSeriesAvatar=img")
            match = panel.locator('.wvSeriesRelated[data-rail="category"]')
            expect(match.locator("img").first).to_be_visible()
            # Scroll the rail using cached geometry. The clipping region and its heading
            # stay aligned to the detail body's inner margin, including at the last card.
            page.keyboard.press("ArrowDown")
            page.keyboard.press("ArrowDown")
            expect(match.locator('[data-series-focus="true"]')).to_have_count(1)
            for _ in range(match.locator("button").count()):
                page.keyboard.press("ArrowRight")
            expect(match.locator("button").last).to_have_attribute("data-series-focus", "true")
            self.assertTrue(match.evaluate("""section=>{
                const rail=section.querySelector('.wvSeriesRail'), title=section.querySelector('h2');
                const r=rail.getBoundingClientRect(), t=title.getBoundingClientRect();
                const selected=rail.querySelector('[data-series-focus=true]').getBoundingClientRect();
                return r.left>=innerWidth*.05-1 && Math.abs(t.left-r.left)<1 &&
                    selected.left>=r.left+7 && selected.right<=r.right-7 && r.right<=innerWidth*.95+1 &&
                    getComputedStyle(rail).overflow==='hidden';
            }"""))
            actor.evaluate("button=>button.click()")
            page.keyboard.press("Escape")
            expect(actor).to_have_attribute("data-series-focus", "true")
            expect(panel.locator('[data-series-focus="true"]')).to_have_count(1)
            self.assertTrue(actor.locator("img").evaluate("img=>img===window.wvOriginalSeriesAvatar && img.naturalWidth>0"))
            self.assertTrue(actor.locator("img").evaluate("img=>getComputedStyle(img).objectFit==='cover' && getComputedStyle(img).objectPosition==='50% 20%'"))
            self.assertEqual(errors, [])

    def test_season_dpad_switch_and_back_use_single_virtual_focus(self):
        api = self.browser.new_context()
        self.addCleanup(api.close)
        device = api.request.post(self.origin + '/api/device/register', data={}).json()
        with server.connect() as conn:
            conn.execute('UPDATE devices SET expires=unixepoch()+2592000 WHERE code=?', (device['code'],))
        server.CATALOG_V3.store.import_stream(device['code'], io.BytesIO(b"""#EXTM3U
#EXTINF:-1 group-title="Aventura",Amelia S01E03
https://example.invalid/series/u/p/13.mp4
#EXTINF:-1 group-title="Aventura",Amelia T02E04
https://example.invalid/series/u/p/24.mp4
"""))
        self.token = device['token']
        # Stable initial tab selection during Home reveal; the episode
        # navigation and Back checks below still use the D-pad.
        with patch.object(self, 'remote', lambda page, tab: tab.click()):
            page, catalog, _, errors = self.page_at(960, 540, "series", "/msx/cinema?from=msx")
        cdp = page.context.new_cdp_session(page)
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 6})
        self.remote(page, catalog.get_by_role("button", name="Amelia S01E03", exact=True))
        panel = page.locator("#detail")
        opener = panel.get_by_role("button", name="Ver temporadas")
        opener.click()
        group = panel.get_by_role("group", name="Temporadas")
        season1 = group.get_by_role("button", name="Temporada 1")
        season2 = group.get_by_role("button", name="Temporada 2")
        expect(season1).to_have_attribute("aria-pressed", "true")
        expect(season2).to_have_attribute("aria-pressed", "false")
        expect(season1).to_have_css("border-top-color", "rgb(210, 167, 255)")
        expect(panel).to_have_attribute("aria-activedescendant", "wvSeriesEpisodeBack")
        page.keyboard.press("ArrowDown")
        expect(season1).to_have_attribute("data-series-focus", "true")
        page.keyboard.press("ArrowRight")
        expect(season2).to_have_attribute("data-series-focus", "true")
        page.keyboard.press("Enter")
        expect(season1).to_have_attribute("aria-pressed", "false")
        expect(season2).to_have_attribute("aria-pressed", "true")
        expect(panel.locator('[data-series-focus="true"]')).to_have_count(1)
        self.assertTrue(panel.evaluate("e=>document.activeElement===e && e.querySelector('.wvSeriesDetailPort').scrollTop===0"))
        page.keyboard.press("Escape")
        expect(opener).to_have_attribute("data-series-focus", "true")
        expect(panel.locator('[data-series-focus="true"]')).to_have_count(1)
        opener.click()
        expect(season2).to_have_attribute("aria-pressed", "true")
        panel.get_by_role("button", name="Voltar à ficha", exact=False).click()
        expect(opener).to_have_attribute("data-series-focus", "true")
        self.assertFalse(errors, errors)

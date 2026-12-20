"""Isolation and syntax checks on the delivered MSX-only bundle."""
import json
import subprocess
import unittest

import msx_series_cinema
import server
from test_tv_webos_legacy_js import InlineScripts


class MsxSeriesCinemaTests(unittest.TestCase):
    def test_isolated_presentation_and_es5(self):
        ordinary = server.ASSETS["msx-tv.html"]
        cinema = msx_series_cinema.apply(ordinary)
        self.assertNotIn("wvMsxSeriesStart", ordinary)
        self.assertIn("wvMsxHtmlOnly&&wvMovieEnabled()", cinema)
        self.assertIn("s.track.scrollHeight", cinema)
        self.assertIn("resumeItem(best)", cinema)
        html = InlineScripts()
        html.feed(cinema)
        result = subprocess.run(["node", "--expose-internals", "-e", """
          const {parse}=require('internal/deps/acorn/acorn/dist/acorn');
          JSON.parse(require('fs').readFileSync(0,'utf8')).forEach(s=>parse(s,{ecmaVersion:5}));
        """], input=json.dumps(html.scripts), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class MsxSeriesBrowserTests(unittest.TestCase):
    from test_tv_vod_virtual_catalog import VodVirtualCatalogTests as fixture
    setUp = fixture.setUp
    page_at = fixture.page_at
    remote = staticmethod(fixture.remote)

    def test_fullscreen_series_cast_uses_authorized_filmography_and_restores_focus(self):
        from unittest.mock import patch
        from playwright.sync_api import expect
        tmdb = {"id": 55, "name": "Série 2140", "first_air_date": "2023-01-01",
                "credits": {"cast": [{"id": 37, "name": "Ada Exemplo", "character": "Ada"}]}}
        films = {(server.movie_meta.actor_title("Filme 2140"), "2024"): ""}
        with patch.object(server.MOVIE_METADATA, "series", return_value=tmdb), \
                patch.object(server.MOVIE_METADATA, "actor", return_value=films):
            for width,height in ((1280,720),(1920,1080)):
                with self.subTest(width=width):
                    page, catalog, _, errors = self.page_at(width,height,"series","/msx/cinema?from=msx")
                    card=catalog.locator('.wvVodCard[data-vod-index="0"]')
                    key=card.get_attribute('data-item-key')
                    self.remote(page,card)
                    panel=page.locator('#detail.wvSeriesDetail')
                    expect(panel).to_have_attribute('aria-activedescendant','detailPlay')
                    page.keyboard.press('ArrowUp')
                    expect(panel).to_have_attribute('aria-activedescendant','detailClose')
                    expect(page.locator('#topNav')).to_be_hidden()
                    box=panel.bounding_box()
                    self.assertEqual((box['x'],box['y'],box['width'],box['height']),(0,0,width,height))
                    actor=panel.get_by_role('button',name='Ada Exemplo · Ada')
                    expect(actor).to_be_visible()
                    actor.click()
                    expect(panel.get_by_role('heading',name='Ada Exemplo · Filmes na lista')).to_be_visible()
                    expect(panel.get_by_role('button',name='Filme 2140',exact=True)).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(actor).to_have_attribute('data-series-focus','true')
                    page.keyboard.press('Escape')
                    expect(catalog.locator('[data-item-key="'+key+'"]')).to_have_attribute('data-tv-focus','true')
                    self.assertEqual(errors,[])
                    page.close()

    def test_m3u_series_groups_only_same_title_category_and_restores_focus(self):
        import io
        from playwright.sync_api import expect
        api=self.browser.new_context()
        self.addCleanup(api.close)
        device=api.request.post(self.origin+'/api/device/register',data={}).json()
        with server.connect() as conn:
            conn.execute('UPDATE devices SET expires=unixepoch()+2592000 WHERE code=?',(device['code'],))
        server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(b"""#EXTM3U
#EXTINF:-1 group-title="Aventura",Amelia S01E03
https://example.invalid/series/u/p/13.mp4
#EXTINF:-1 group-title="Aventura",Amelia T02E04
https://example.invalid/series/u/p/24.mp4
#EXTINF:-1 group-title="Aventura",Amelia 2 S01E07
https://example.invalid/series/u/p/27.mp4
#EXTINF:-1 group-title="Outra",Amelia S03E05
https://example.invalid/series/u/p/35.mp4
"""))
        self.token=device['token']
        page,catalog,_,errors=self.page_at(1280,720,"series","/msx/cinema?from=msx")
        card=catalog.get_by_role('button',name='Amelia S01E03',exact=True)
        self.remote(page,card)
        panel=page.locator("#detail")
        panel.get_by_role('button',name='Ver temporadas').click()
        section=panel.locator('.wvM3uSeriesSection')
        expect(section.get_by_role('button',name='Temporada 1',exact=True)).to_be_visible()
        expect(section.get_by_role('button',name='Temporada 3',exact=True)).to_have_count(0)
        expect(section.get_by_role('button',name='Episódio 3 · Amelia S01E03',exact=True)).to_be_visible()
        expect(section.get_by_role('button',name='Episódio 7 · Amelia 2 S01E07',exact=True)).to_have_count(0)
        section.get_by_role('button',name='Temporada 2',exact=True).click()
        expect(section.get_by_role('button',name='Episódio 4 · Amelia T02E04',exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        expect(panel.get_by_role('button',name='Ver temporadas')).to_have_attribute('data-series-focus','true')
        self.assertEqual(errors,[])

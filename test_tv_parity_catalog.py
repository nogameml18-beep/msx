import subprocess
import unittest
from unittest.mock import patch

from playwright.sync_api import expect
import server
import test_tv_mobile_catalog_polish as fixture
from tv_parity_catalog import apply
from test_tv_webos_legacy_js import InlineScripts


class CatalogParityTest(unittest.TestCase):
    setUp = fixture.MobileCatalogPolishTests.setUp
    phone = fixture.MobileCatalogPolishTests.phone
    open_page = fixture.MobileCatalogPolishTests.open_page

    def bundle(self):
        current=server.ASSETS['msx-tv.html']
        return current if 'function openParityCategories(' in current else apply(current)

    def test_mobile_category_dialog_and_poster_geometry(self):
        with patch.dict(server.ASSETS, {'msx-tv.html':self.bundle()}):
            for size in ((360,800),(390,844)):
                page=self.phone(size)
                page.goto(self.origin+'/tv')
                page.locator('#mobileNav [data-nav=movie]').tap()
                page.locator('.wvParityCategories:visible').tap()
                dialog=page.get_by_role('dialog',name='Categorias do catálogo')
                expect(dialog.locator('[aria-pressed=true]')).to_have_count(1)
                dialog.get_by_role('button',name='Fechar categorias').tap()
                expect(dialog).not_to_be_visible()
                card=page.locator('.vodGrid .poster').first
                expect(card).to_be_visible()
                box=card.bounding_box()
                self.assertAlmostEqual(box['height']/box['width'],1.5,delta=.05)
                page.close()

    def test_series_cast_related_and_back_use_the_active_catalog(self):
        import contextlib
        import io
        import json
        from urllib.parse import parse_qs, urlsplit
        from test_tv_home_profile_cache import public_art_provider

        @contextlib.contextmanager
        def provider(url):
            query=parse_qs(urlsplit(url).query)
            if query.get('action')==['get_series_info']:
                yield io.BytesIO(json.dumps({'info':{'cast':'Ana Luz, Bruno Serra','plot':'Sinopse da série',
                    'year':'2025','episode_run_time':'24','rating':'8.2'},
                    'episodes':{'1':[{'id':'81','title':'Piloto','episode_num':1,'container_extension':'mp4'}]}}).encode())
            else:
                with public_art_provider(url) as response:
                    yield response
        server.CATALOG_V3.direct.opener=provider
        for width,height in ((390,844),(1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.phone((width,height)) if width<500 else self.open_page(user_agent='SMART-TV Tizen MSX')
                if width>=500:
                    page.set_viewport_size({'width':width,'height':height})
                    page.add_init_script("localStorage.setItem('wv_device_token',"+json.dumps(self.device['token'])+")")
                page.goto(self.origin+'/tv')
                nav='#mobileNav' if width<500 else '#topNav'
                page.locator(nav+' [data-nav=series]').click()
                page.locator('#content .tile:visible,#content .wvVodCard:visible').first.click()
                detail=page.locator('#detail')
                expect(detail.locator('#wvParitySeriesCast')).to_contain_text('Ana Luz')
                poster=detail.locator('.wvParitySeriesPick img').first
                poster.evaluate("img=>img.decode()")
                self.assertGreater(poster.evaluate('e=>e.naturalWidth'),0)
                original=detail.locator('#detailTitle').inner_text()
                detail.locator('.wvParitySeriesPick').first.click()
                self.assertNotEqual(detail.locator('#detailTitle').inner_text(),original)
                detail.locator('#detailClose').click()
                expect(detail.locator('#detailTitle')).to_have_text(original)
                expect(detail.locator('#detailPlay')).to_have_text('Ver temporadas')
                page.close()

    def test_es5(self):
        import json
        parsed=InlineScripts()
        parsed.feed(self.bundle())
        js="const a=require('internal/deps/acorn/acorn/dist/acorn');JSON.parse(require('fs').readFileSync(0,'utf8')).forEach(s=>a.parse(s,{ecmaVersion:5}))"
        subprocess.run(['node','--expose-internals','-e',js],input=json.dumps(parsed.scripts),text=True,check=True)

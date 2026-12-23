import subprocess
import unittest
from unittest.mock import patch

from playwright.sync_api import expect
import server
import test_tv_mobile_catalog_polish as fixture
from test_tv_webos_legacy_js import InlineScripts


class CatalogParityTest(unittest.TestCase):
    setUp = fixture.MobileCatalogPolishTests.setUp
    phone = fixture.MobileCatalogPolishTests.phone
    open_page = fixture.MobileCatalogPolishTests.open_page

    def bundle(self):
        return server.ASSETS['msx-tv.html']

    def test_embedded_categories_and_poster_geometry(self):
        for size in ((360,800),(390,844),(844,390),(915,412),(768,1024),(1024,768)):
            with self.subTest(size=size):
                page=self.phone(size)
                page.goto(self.origin+'/tv')
                page.locator('[data-nav=movie]:visible').first.tap()
                panel=page.locator('.wvPremiumCategoryPanel:visible')
                expect(panel).to_be_visible()
                expect(panel.locator('[aria-pressed=true]')).to_have_count(1)
                expect(page.locator('select[aria-label="Categoria"]:visible')).to_have_count(0)
                expect(page.get_by_role('dialog',name='Categorias do catálogo')).to_have_count(0)
                card=page.locator('.vodGrid .poster').first
                expect(card).to_be_visible()
                box=card.bounding_box()
                self.assertAlmostEqual(box['height']/box['width'],1.5,delta=.05)
                self.assertLessEqual(panel.evaluate('e=>e.scrollWidth-e.clientWidth'),2)
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth-innerWidth'),2)
                page.close()

    def test_all_categories_render_without_manual_paging(self):
        page=self.phone((390,844))
        selected=[]
        rows=[{'id':str(n),'cat_key':'fixture-key-'+str(n),
               'name':('SERIES | Amazon Prime Video' if n==120 else 'FILMES | Categoria '+str(n)),
               'count':n} for n in range(1,121)]
        def fake_categories(route):
            if route.request.post_data_json['kind']=='movie':
                route.fulfill(json=rows)
            else:
                route.continue_()
        def fake_page(route):
            payload=route.request.post_data_json
            if payload.get('cat_key','').startswith('fixture-key-'):
                selected.append(payload)
                route.fulfill(json={'items':[], 'next':None, 'count':0,'version':self.revision})
            else:
                route.continue_()
        page.route('**/api/device/xtream/categories',fake_categories)
        page.route('**/api/device/xtream/page',fake_page)
        page.goto(self.origin+'/tv')
        page.locator('[data-nav=movie]:visible').first.tap()
        panel=page.locator('.wvPremiumCategoryPanel')
        expect(panel.locator('.wvPremiumCategoryButton')).to_have_count(120)
        expect(panel.get_by_text('Mais categorias',exact=False)).to_have_count(0)
        expect(panel.locator('.wvPremiumCategoryRows')).to_have_css('overflow-y','auto')
        last=panel.locator('[data-category="120"]')
        expect(last.locator('.wvPremiumCategoryName')).to_have_text('SERIES | Amazon Prime Video')
        expect(last.locator('.wvPremiumCategoryBadge')).to_have_text('120')
        last.scroll_into_view_if_needed()
        last.tap()
        expect(panel.locator('[data-category="120"][aria-pressed=true]')).to_have_count(1)
        page.wait_for_timeout(250)
        self.assertTrue(any(p.get('category')=='120' and p.get('cat_key')=='fixture-key-120' for p in selected))
        field=panel.get_by_role('textbox',name='Filtrar categorias')
        field.fill('Categoria 87')
        expect(panel.locator('.wvPremiumCategoryButton')).to_have_count(1)
        expect(panel.locator('.wvPremiumCategoryButton')).to_have_text('Categoria 8787')
        panel.get_by_role('button',name='Limpar filtro de categorias').tap()
        expect(panel.locator('.wvPremiumCategoryButton')).to_have_count(120)
        page.close()

    def test_m3u_categories_preserve_pipe_labels_and_filter(self):
        import io
        import json
        page=self.phone((390,844),stored=False)
        device=page.request.post(self.origin+'/api/device/register',data={}).json()
        with server.connect() as db:
            expiry=db.execute('SELECT expires FROM devices WHERE code=?',(self.device['code'],)).fetchone()[0]
            db.execute('UPDATE devices SET expires=? WHERE code=?',(expiry,device['code']))
        playlist=('#EXTM3U\n'
                  '#EXTINF:-1 group-title="FILMES | Drama",Filme A\nhttps://provider.example/movie/a/b/1.mp4\n'
                  '#EXTINF:-1 group-title="SERIES | Amazon Prime Video",Filme B\nhttps://provider.example/movie/a/b/2.mp4\n')
        server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(playlist.encode()))
        page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(device['token'])+
                             ");localStorage.setItem('wv_device_token',"+json.dumps(device['token'])+")")
        page.goto(self.origin+'/tv')
        page.locator('[data-nav=movie]:visible').first.tap()
        panel=page.locator('.wvPremiumCategoryPanel')
        row=panel.locator('[data-category="FILMES | Drama"]')
        expect(row).to_be_visible()
        expect(row.locator('.wvPremiumCategoryName')).to_have_text('Drama')
        expect(row.locator('.wvPremiumCategoryBadge')).to_have_text('1')
        row.tap()
        expect(page.locator('.vodGrid .tile')).to_have_count(1)
        expect(page.locator('.vodGrid .tile').first).to_contain_text('Filme A')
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

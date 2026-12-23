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
                trigger=page.locator('.wvCompactCategoryTrigger')
                expect(trigger).to_have_attribute('aria-expanded','false')
                expect(page.locator('.wvCompactGrid .tile').first).to_be_visible()
                grid_y=page.locator('.wvCompactGrid').bounding_box()['y']
                trigger.tap()
                panel=page.locator('.wvPremiumCategoryPanel:visible')
                expect(panel).to_be_visible()
                expect(panel.locator('[aria-pressed=true]')).to_have_count(1)
                expect(page.locator('select[aria-label="Categoria"]:visible')).to_have_count(0)
                dialog=page.get_by_role('dialog',name='Categorias do catálogo')
                expect(dialog).to_be_visible()
                self.assertAlmostEqual(page.locator('.wvCompactGrid').bounding_box()['y'],grid_y,delta=1)
                expect(dialog).to_have_attribute('aria-modal','true')
                expect(panel.locator('.wvPremiumCategoryRows')).to_have_css('display','block')
                sheet=panel.bounding_box()
                self.assertGreaterEqual(sheet['y'],0)
                self.assertLessEqual(sheet['y']+sheet['height'],size[1]+1)
                self.assertLessEqual(sheet['width'],size[0]+1)
                dialog.get_by_role('button',name='Fechar categorias').tap()
                expect(panel).to_have_count(0)
                card=page.locator('.vodGrid .poster').first
                expect(card).to_be_visible()
                box=card.bounding_box()
                self.assertAlmostEqual(box['height']/box['width'],1.5,delta=.05)
                self.assertLessEqual(page.locator('.wvCompactCatalog').evaluate('e=>e.scrollWidth-e.clientWidth'),2)
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth-innerWidth'),2)
                page.close()

    def test_sheet_outside_back_and_close_preserve_catalog(self):
        for size in ((320,568),(390,844),(844,390)):
            with self.subTest(size=size):
                page=self.phone(size);page.goto(self.origin+'/tv')
                for kind in ('movie','series'):
                    page.locator('[data-nav='+kind+']:visible').first.tap()
                    trigger=page.locator('.wvCompactCategoryTrigger')
                    tile=page.locator('.wvCompactGrid .tile').first
                    expect(tile).to_be_visible()
                    expect(tile.locator('.name')).to_be_visible()
                    self.assertTrue(tile.locator('.name').inner_text().strip())
                    self.assertTrue(tile.get_attribute('aria-label'))
                    trigger.tap()
                    dialog=page.get_by_role('dialog',name='Categorias do catálogo')
                    panel=dialog.locator('.wvPremiumCategoryPanel')
                    expect(panel).to_be_visible()
                    page.touchscreen.tap(size[0]/2,max(1,panel.bounding_box()['y']/2))
                    expect(dialog).to_be_hidden();expect(trigger).to_have_attribute('aria-expanded','false')
                    trigger.tap();expect(dialog).to_be_visible()
                    # Same bridge invoked by Android's onBackPressed().
                    self.assertEqual(page.evaluate('window.WhoVisionHandleBack()'),'handled')
                    expect(dialog).to_be_hidden()
                    expect(page.locator('.wvCompactCatalog')).to_have_attribute('data-kind',kind)
                    trigger.tap();expect(dialog).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(dialog).to_be_hidden()
                    expect(page.locator('.wvCompactCatalog')).to_have_attribute('data-kind',kind)
                page.close()

    def test_all_categories_render_without_manual_paging(self):
        page=self.phone((390,844))
        selected=[]
        rows=[{'id':str(n),'cat_key':'fixture-key-'+str(n),
               'name':('SERIES | Amazon Prime Video' if n==120 else 'FILMES | Categoria '+str(n)),
               'count':n} for n in range(1,121)]
        rows[118]['name']='FILMES | '+('CategoriaExtensaSemEspacos'*8)
        def fake_browse(route):
            payload=route.request.post_data_json
            if payload.get('kind')!='movie':
                route.continue_()
                return
            selected.append(payload)
            route.fulfill(json={'items':[], 'next':None, 'total':0,'catalog_total':sum(r['count'] for r in rows),
                                'categories':rows,'version':self.revision})
        page.route('**/api/device/catalog/vod-browse',fake_browse)
        page.goto(self.origin+'/tv')
        page.locator('[data-nav=movie]:visible').first.tap()
        trigger=page.locator('.wvCompactCategoryTrigger');expect(trigger).to_have_attribute('aria-expanded','false');trigger.tap()
        panel=page.locator('.wvPremiumCategoryPanel')
        expect(panel.locator('.wvPremiumCategoryButton')).to_have_count(121)
        expect(panel.get_by_text('Mais categorias',exact=False)).to_have_count(0)
        expect(panel.locator('.wvPremiumCategoryRows')).to_have_css('overflow-y','auto')
        self.assertLessEqual(panel.locator('.wvPremiumCategoryRows').evaluate('e=>e.scrollWidth-e.clientWidth'),1)
        last=panel.locator('[data-category="120"]')
        expect(last.locator('.wvPremiumCategoryName')).to_have_text('SERIES | Amazon Prime Video')
        expect(last.locator('.wvPremiumCategoryBadge')).to_have_text('120')
        last.scroll_into_view_if_needed()
        last.tap()
        expect(trigger).to_have_attribute('aria-expanded','false')
        expect(trigger).to_contain_text('SERIES | Amazon Prime Video')
        trigger.tap()
        expect(panel.locator('[data-category="120"][aria-pressed=true]')).to_have_count(1)
        page.wait_for_timeout(250)
        self.assertTrue(any(p.get('category')=='120' and p.get('cat_key')=='fixture-key-120' for p in selected))
        field=panel.get_by_role('textbox',name='Filtrar categorias')
        field.fill('Categoria 87')
        expect(panel.locator('.wvPremiumCategoryButton')).to_have_count(1)
        expect(panel.locator('.wvPremiumCategoryButton')).to_have_text('Categoria 8787')
        panel.get_by_role('button',name='Limpar filtro de categorias').tap()
        expect(panel.locator('.wvPremiumCategoryButton')).to_have_count(121)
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
        trigger=page.locator('.wvCompactCategoryTrigger');expect(trigger).to_have_attribute('aria-expanded','false');trigger.tap()
        panel=page.locator('.wvPremiumCategoryPanel')
        row=panel.locator('[data-category="FILMES | Drama"]')
        expect(row).to_be_visible()
        expect(row.locator('.wvPremiumCategoryName')).to_have_text('Drama')
        expect(row.locator('.wvPremiumCategoryBadge')).to_have_text('1')
        row.tap()
        expect(page.locator('.vodGrid .tile')).to_have_count(1)
        expect(page.locator('.vodGrid .tile').first).to_have_accessible_name('Filme A')
        expect(trigger).to_have_attribute('aria-expanded','false')
        page.close()

    def test_compact_header_real_count_sort_and_poster_badges(self):
        import io, json
        page=self.phone((390,844),stored=False)
        device=page.request.post(self.origin+'/api/device/register',data={}).json()
        with server.connect() as db:
            expiry=db.execute('SELECT expires FROM devices WHERE code=?',(self.device['code'],)).fetchone()[0]
            db.execute('UPDATE devices SET expires=? WHERE code=?',(expiry,device['code']))
        rows=['#EXTM3U']
        for n,title in enumerate(('Zeta (2020)','Alpha (2021)','Beta (2025)'),1):
            rows.extend(['#EXTINF:-1 group-title="FILMES | Drama" tvg-logo="https://image.tmdb.org/t/p/w500/movie.jpg",'+title,
                         'https://provider.example/movie/a/b/'+str(n)+'.mp4'])
        server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(('\n'.join(rows)+'\n').encode()))
        token=json.dumps(device['token'])
        page.add_init_script("localStorage.setItem('wv_native_token',"+token+");localStorage.setItem('wv_device_token',"+token+")")
        page.goto(self.origin+'/tv');page.locator('[data-nav=movie]:visible').first.tap()
        root=page.locator('.wvCompactCatalog'); trigger=root.locator('.wvCompactCategoryTrigger');grid=root.locator('.wvCompactGrid')
        expect(root.locator('.wvCompactTotal')).to_have_text('3 títulos')
        expect(trigger).to_have_attribute('aria-expanded','false')
        expect(root.locator('.wvCompactResultsName')).to_have_text('Todos')
        expect(grid.locator('.tile')).to_have_count(3)
        expect(grid.locator('.tile').first).to_have_accessible_name('Alpha (2021)')
        expect(grid.locator('.tile').first.locator('.wvCompactYear')).to_have_text('2021')
        expect(grid.locator('.tile .wvCompactNew')).to_have_count(0)
        expect(grid.locator('.tile>.name').first).to_be_visible()
        expect(grid.locator('.tile>.name').first).to_have_text('Alpha')
        self.assertEqual(len(grid.evaluate('el=>getComputedStyle(el).gridTemplateColumns').split()),3)
        sort=root.get_by_role('button',name='Ordenação: A–Z')
        sort.tap();root.get_by_role('button',name='Z–A',exact=True).tap()
        expect(grid.locator('.tile').first).to_have_accessible_name('Zeta (2020)')
        expect(root.get_by_role('button',name='Ordenação: Z–A')).to_be_visible()
        trigger.tap();root.locator('[data-category="FILMES | Drama"]').tap()
        expect(trigger).to_have_attribute('aria-expanded','false');expect(trigger).to_contain_text('Drama')
        expect(grid.locator('.tile')).to_have_count(3);expect(root.locator('.wvCompactResultsCount')).to_have_text('3 títulos')
        self.assertLess(trigger.bounding_box()['height'],90)
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth-innerWidth'),1)
        page.close()

    def test_compact_titles_use_real_name_aligned_below_each_poster(self):
        import io, json
        titles=(
            ('2001: Uma Odisseia no Espaço (1968)','2001: Uma Odisseia no Espaço'),
            ('Alpha (2021)','Alpha'),
            ('Beta (2025) [DUB]','Beta [DUB]'),
            ('Beta (2025) [LEG]','Beta [LEG]'),
            ('O Título Muito Longo Que Deve Quebrar e Mostrar Reticências (2024)','O Título Muito Longo Que Deve Quebrar e Mostrar Reticências'),
            ('Zeta 2025','Zeta 2025'),
            ('ZZ Outro (2022)','ZZ Outro'),
        )
        rows=['#EXTM3U']
        for n,(title,_) in enumerate(titles,1):
            rows.extend(['#EXTINF:-1 group-title="FILMES | Drama" tvg-logo="https://image.tmdb.org/t/p/w500/movie.jpg",'+title,
                         'https://provider.example/movie/a/b/'+str(n)+'.mp4'])
        rows.extend(['#EXTINF:-1 group-title="FILMES | Aventura",Outra categoria',
                     'https://provider.example/movie/a/b/99.mp4'])
        for size in ((320,640),(390,844),(412,915)):
            with self.subTest(size=size):
                page=self.phone(size,stored=False)
                device=page.request.post(self.origin+'/api/device/register',data={}).json()
                with server.connect() as db:
                    expiry=db.execute('SELECT expires FROM devices WHERE code=?',(self.device['code'],)).fetchone()[0]
                    db.execute('UPDATE devices SET expires=? WHERE code=?',(expiry,device['code']))
                server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(('\n'.join(rows)+'\n').encode()))
                token=json.dumps(device['token'])
                page.add_init_script("localStorage.setItem('wv_native_token',"+token+");localStorage.setItem('wv_device_token',"+token+")")
                page.route('**/api/device/movie/details',lambda r:r.fulfill(json={}))
                page.goto(self.origin+'/tv')
                page.locator('[data-nav=movie]:visible').first.tap()
                grid=page.locator('.wvCompactGrid')
                expect(grid.locator('.tile')).to_have_count(8)
                trigger=page.locator('.wvCompactCategoryTrigger')
                trigger.tap()
                page.locator('.wvPremiumCategoryPanel [data-category="FILMES | Drama"]').tap()
                expect(trigger).to_contain_text('Drama')
                expect(grid.locator('.tile')).to_have_count(len(titles))
                for full,label in titles:
                    card=grid.get_by_role('button',name=full,exact=True)
                    expect(card).to_have_count(1)
                    expect(card.locator('.name')).to_have_text(label)
                    expect(card.locator('.name')).to_be_visible()
                    expect(card.locator('.name')).to_have_css('-webkit-line-clamp','2')
                geometry=grid.locator('.tile').evaluate_all("""cards=>cards.map(c=>{
                    const p=c.querySelector('.poster'),n=c.querySelector('.name'),
                    pr=p.getBoundingClientRect(),nr=n.getBoundingClientRect(),cr=c.getBoundingClientRect();
                    return {top:cr.top,posterTop:pr.top,posterBottom:pr.bottom,posterW:pr.width,posterH:pr.height,
                          captionTop:nr.top,captionBottom:nr.bottom,captionH:nr.height,cardBottom:cr.bottom,
                          full:n.textContent,name:c.getAttribute('aria-label'),innerWidth:n.scrollWidth,outerWidth:n.clientWidth,
                          display:getComputedStyle(n).display};
                })""")
                print('VOD_CAPTIONS',size,geometry[:3],flush=True)
                for i,rect in enumerate(geometry):
                    self.assertAlmostEqual(rect['posterH']/rect['posterW'],1.5,delta=.025,msg=str(rect))
                    self.assertGreaterEqual(rect['captionTop'],rect['posterBottom']+4,rect)
                    self.assertGreaterEqual(rect['cardBottom'],rect['captionBottom'],rect)
                    self.assertAlmostEqual(rect['captionH'],32 if size[0]<=350 else 34,delta=1)
                    self.assertLessEqual(rect['innerWidth'],rect['outerWidth']+1)
                    if i%3:
                        self.assertAlmostEqual(rect['top'],geometry[i-i%3]['top'],delta=1)
                        self.assertAlmostEqual(rect['captionTop'],geometry[i-i%3]['captionTop'],delta=1)
                # A short and a long provider title stay distinct even when year
                # appears just once (on a real badge); tapping the caption opens
                # the original movie, not the shortened label as a new item.
                card=grid.get_by_role('button',name='Alpha (2021)',exact=True)
                caption=card.locator('.name')
                caption.scroll_into_view_if_needed()
                caption.tap()
                expect(page.locator('#detail')).to_be_visible()
                expect(page.locator('#detailTitle')).to_contain_text('Alpha')
                page.locator('#detailClose').tap()
                expect(page.locator('#detail')).to_be_hidden()
                expect(trigger).to_contain_text('Drama')
                last=grid.locator('.tile').last.locator('.name')
                last.evaluate("e=>e.scrollIntoView({block:'center',inline:'nearest'})")
                box=last.bounding_box()
                self.assertLessEqual(box['y']+box['height'],page.locator('#mobileNav').bounding_box()['y']+1)
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth-innerWidth'),1)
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

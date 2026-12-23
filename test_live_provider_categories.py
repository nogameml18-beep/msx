"""Real browser coverage of a playlist with reserved category punctuation."""
import contextlib
import io
import json
import re
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

import catalog_jobs
import server
import test_tv_live_controls as controls
import test_tv_mobile_catalog_polish as fixture
from tv_browser_test_setup import select_startup_profile


class LiveTransportTests(unittest.TestCase):
    def test_retryable_http_status_survives_provider_transport(self):
        for code in (429,503,403):
            with self.subTest(code=code), patch('catalog_jobs.socket.getaddrinfo',
                    return_value=[(None,None,None,None,('8.8.8.8',80))]), patch('catalog_jobs.http.client.HTTPConnection') as connection:
                response = connection.return_value.getresponse.return_value
                response.status = code
                response.getheader.return_value = '3'
                with self.assertRaises(ValueError) as caught:
                    with catalog_jobs.open_catalog('http://example.invalid/player_api.php?password=private'):
                        self.fail('invalid status accepted')
                self.assertNotIn('private',str(caught.exception))
                if code==403:
                    self.assertNotIsInstance(caught.exception,catalog_jobs.TemporaryCatalogError)
                else:
                    self.assertEqual((caught.exception.status,caught.exception.retry_after),(code,3))


class LiveProviderCategoriesTests(unittest.TestCase):
    setUp=fixture.MobileCatalogPolishTests.setUp
    phone=fixture.MobileCatalogPolishTests.phone
    open_page=fixture.MobileCatalogPolishTests.open_page

    def test_live_keeps_raw_category_key_and_previews_actual_channel(self):
        owner=self.device['code']
        store=server.CATALOG_V3.store
        with store.connect() as db:
            db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
        raw='| HBO / + &'
        secondary='| Filmes Legendados'
        playlist='''#EXTM3U
#EXTINF:-1 group-title="| HBO / + &",Aviso: Leia antes de assistir
https://example.invalid/live/source/1.m3u8
#EXTINF:-1 group-title="| HBO / + &",Canal Horizonte HD
https://example.invalid/live/source/2.m3u8
#EXTINF:-1 group-title="| HBO / + &",Canal Horizonte SD
https://example.invalid/live/source/3.m3u8
#EXTINF:-1 group-title="CANAIS | 4K UHD",Filmes e Séries sempre atualizado...
https://example.invalid/live/source/6.m3u8
#EXTINF:-1 group-title="CANAIS | 4K UHD",Canal Evento 4K UHD
https://example.invalid/live/source/4.m3u8
#EXTINF:-1 group-title="| Filmes Legendados",Canal Clássicos
https://example.invalid/live/source/5.m3u8
'''
        store.import_stream(owner,io.BytesIO(playlist.encode()))
        for width,height in ((360,800),(390,844)):
            with self.subTest(viewport=(width,height)):
                page=self.phone((width,height))
                requested=[]
                def record(request):
                    if request.url.endswith('/api/device/catalog/page') and request.method=='POST':
                        data=request.post_data_json or {}
                        if data.get('kind')=='live':requested.append(data.get('category'))
                page.on('request',record)
                # The selection test has no dependency on a commercial IPTV
                # provider or on external media from the CI browser.
                page.route('**/api/device/catalog/play',lambda route:route.fulfill(
                    status=502,json={'error':'Teste local: sem mídia externa'}))
                page.goto(self.origin+'/tv')
                page.locator('#mobileNav [data-nav=live]').tap()
                preview=page.locator('.wvPreviewIdentity h2')
                expect(preview).to_have_text('Canal Horizonte') # First real channel in playlist order.
                trigger=page.locator('.wvLivePhoneFilters button').first
                expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('Todos')
                expect(trigger.locator('.wvLiveCategoryTriggerCount')).to_have_text('5')
                trigger.tap()
                modal=page.get_by_role('dialog',name='Categorias de canais')
                hbo_before=modal.get_by_role('button',name='| HBO / + & 3',exact=True)
                expect(hbo_before).to_be_visible()
                labels = modal.locator('button').all_text_contents()
                provider_labels = [next(name for name in (raw, 'CANAIS | 4K UHD', secondary) if name in label)
                                   for label in labels if any(name in label for name in (raw,'CANAIS | 4K UHD',secondary))]
                self.assertEqual(provider_labels,[raw,'CANAIS | 4K UHD',secondary])

                hbo_identity=hbo_before.element_handle()
                self.assertEqual(requested,[None])
                expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('Todos')
                expect(trigger.locator('.wvLiveCategoryTriggerCount')).to_have_text('5')
                hbo=modal.get_by_role('button',name='| HBO / + & 3',exact=True)
                self.assertTrue(hbo.evaluate('(button, original)=>button===original',hbo_identity))
                event=modal.get_by_role('button',name='CANAIS | 4K UHD 2',exact=True)
                expect(hbo.locator('small')).to_have_text('3')
                expect(event.locator('small')).to_have_text('2')
                hbo.tap()
                expect(page.locator('.liveChannels .channelButton')).to_have_count(2)
                expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('| HBO / + &')
                expect(trigger.locator('.wvLiveCategoryTriggerCount')).to_have_text('2')
                trigger.tap()
                modal.get_by_role('button',name='| Filmes Legendados 1',exact=True).tap()
                expect(page.locator('.liveChannels .channelButton')).to_have_count(1)
                expect(page.locator('.liveChannels .channelButton')).to_have_text(
                    re.compile(r'Canal Clássicos'))
                self.assertIn('| Filmes Legendados',requested)
                self.assertIn(raw,requested)
                self.assertNotIn('CANAIS | 4K UHD',requested)
                self.assertNotIn('HBO / + &',requested)
                page.close()


    def test_marked_numbered_quality_variants_group_on_mobile_and_msx(self):
        owner=self.device['code']
        store=server.CATALOG_V3.store
        with store.connect() as db:
            db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
        rows=[('Z | Canais',name) for name in (
            'RedeTV SD *','RedeTV HD1 *','RedeTV HD2 *','RedeTV HD **',
            'RedeTV SP HD1 *','RedeTV RJ HD2 *','HBO 2 HD1 *')]
        rows.append(('A | Canais','HBO PLUS HD **'))
        playlist='#EXTM3U\n'+''.join(
            f'#EXTINF:-1 group-title="{group}",{name}\nhttps://example.invalid/live/source/{n}.m3u8\n'
            for n,(group,name) in enumerate(rows,1))
        store.import_stream(owner,io.BytesIO(playlist.encode()))
        for path in ('/tv','/msx/cinema'):
            with self.subTest(path=path):
                mobile=path=='/tv'
                page=self.phone((390,844)) if mobile else self.open_page(user_agent='SMART-TV Tizen MSX')
                if not mobile:page.add_init_script(f"localStorage.setItem('wv_native_token',{json.dumps(self.device['token'])})")
                page.route('**/api/device/catalog/play',lambda route:route.fulfill(
                    status=502,json={'error':'Teste local: sem mídia externa'}))
                page.goto(self.origin+path)
                nav='#mobileNav' if mobile else '#topNav'
                page.locator(nav+' [data-nav=live]').click()
                grid=page.locator('.liveChannels .channelButton')
                expect(grid).to_have_count(5)
                self.assertEqual(grid.evaluate_all("(buttons)=>buttons.map(b=>b.dataset.liveKey)"),
                                 ['REDETV','REDETV SP','REDETV RJ','HBO 2','HBO PLUS'])
                self.assertEqual(grid.first.evaluate("b=>b._wvGroup.variants.map(r=>r.name)"),
                                 ['RedeTV HD1 *','RedeTV HD2 *','RedeTV HD **','RedeTV SD *'])
                self.assertEqual(grid.first.evaluate("b=>b._wvGroup.quality"),'HD · Fonte 1')
                response=page.request.post(self.origin+'/api/device/catalog/summary',data={'token':self.device['token']})
                self.assertEqual(response.status,200)
                rows0=response.json()['groups']
                self.assertEqual([(r['category'],r['count']) for r in rows0 if r['kind']=='live'],
                                 [('Z | Canais',7),('A | Canais',1)])
                # The raw catalogue intentionally retains every distinct source.
                # The grid counts the five actual station groups, not eight streams.
                if mobile:
                    expect(page.locator('.wvLivePhoneFilters button').first.locator('.wvLiveCategoryTriggerName')).to_have_text('Todos')
                    expect(page.locator('.wvLivePhoneFilters button').first.locator('.wvLiveCategoryTriggerCount')).to_have_text('5')
                else:
                    expect(page.locator('.categoryButton[data-category="all"] small')).to_have_text('5')
                page.close()

    def test_raw_vod_labels_round_trip_in_json(self):
        owner = self.device['code']
        store = server.CATALOG_V3.store
        with store.connect() as db:
            db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
        name = '| Cinema / Ação + Sci-Fi & Drama | 4K'
        playlist = f"""#EXTM3U
#EXTINF:-1 group-title="{name}",Filme local
https://example.invalid/movie/user/pass/1.mp4
#EXTINF:-1 group-title="{name}",Episódio S01E01
https://example.invalid/series/user/pass/2.mp4
"""
        version = store.import_stream(owner,io.BytesIO(playlist.encode()))['version']
        page = self.phone((390,844))
        page.goto(self.origin+'/tv')
        for kind in ('movie','series'):
            response = page.request.post(self.origin+'/api/device/catalog/vod-browse',data={
                'token':self.device['token'],'version':version,'kind':kind,'category':name})
            self.assertEqual(response.status,200)
            result = response.json()
            self.assertEqual(result['total'],1)
            self.assertEqual(result['items'][0]['category'],name)

    def test_empty_live_category_shows_retry_and_all_remains_available(self):
        owner=self.device['code']
        store=server.CATALOG_V3.store
        with store.connect() as db:
            db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
        store.import_stream(owner,io.BytesIO(b'''#EXTM3U
#EXTINF:-1 group-title="CANAIS | 4K UHD",Canal Horizonte HD
https://example.invalid/live/source/7.m3u8
#EXTINF:-1 group-title="| HBO",HBO 2
https://example.invalid/live/source/8.m3u8
'''))
        page=self.phone((390,844))
        def stale_index(route):
            # A successful but empty category is different from a network error.
            request=route.request.post_data_json or {}
            if request.get('kind')=='live' and request.get('category')=='| HBO':
                route.fulfill(json={'version':request['version'],'items':[],'next':None,'live_index':True,'count':0,'source_count':0})
            else:
                route.continue_()
        page.route('**/api/device/catalog/page',stale_index)
        page.route('**/api/device/catalog/play',lambda route:route.fulfill(status=502,json={}))
        page.goto(self.origin+'/tv')
        page.locator('#mobileNav [data-nav=live]').tap()
        trigger=page.locator('.wvLivePhoneFilters button').first
        expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('Todos')
        expect(trigger.locator('.wvLiveCategoryTriggerCount')).to_have_text('2')
        trigger.tap()
        modal=page.get_by_role('dialog',name='Categorias de canais')
        modal.get_by_role('button',name='| HBO 1',exact=True).tap()
        expect(page.get_by_text('Nenhum canal nesta categoria.',exact=True)).to_be_visible()
        expect(page.get_by_role('button',name='Tentar novamente',exact=True)).to_be_visible()
        trigger.tap()
        modal.get_by_role('button',name='Todos 2',exact=True).tap()
        expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('Todos')
        expect(trigger.locator('.wvLiveCategoryTriggerCount')).to_have_text('2')
        expect(page.locator('.liveChannels .channelButton')).to_have_count(2)
        expect(page.get_by_text('Não foi possível carregar os canais.')).to_have_count(0)


class LiveXtreamPipeTests(unittest.TestCase):
    setUp = controls.LiveTvControlsTests.setUp
    start_http = controls.LiveTvControlsTests.start_http
    post = controls.LiveTvControlsTests.post
    exchange = controls.LiveTvControlsTests.exchange
    launch = controls.LiveTvControlsTests.launch
    decoded = controls.LiveTvControlsTests.decoded

    def test_duplicate_labels_and_aliases_use_ids_and_decode_real_channel(self):
        provider = self.jobs.direct.opener
        labels = {'7':'| HBO', '8':'| Filmes Legendados', '9':'CANAIS | 4K UHD', '10':'HBO'}
        calls = []
        attempts = []

        @contextlib.contextmanager
        def source(url):
            params = parse_qs(urlsplit(url).query)
            action = params.get('action',[''])[0]
            if action == 'get_live_categories':
                rows = [dict(category_id=' '+key+' ', category_name=name) for key,name in labels.items()]
            elif action == 'get_live_streams':
                calls.append(params.get('category_id',['all'])[0])
                if calls[-1]=='all':
                    attempts.append(time.monotonic())
                    if len(attempts)==1:
                        raise catalog_jobs.TemporaryCatalogError('private provider details',429,'1')
                # Some providers ignore category_id and return the entire collection.
                rows = [dict(category_id=7, name='Separador', stream_id='-'),
                        dict(category_id=7, name='⚠ Filmes & Séries sempre atualizados', stream_id=100),
                        dict(category_ids=[7,10], name='Cinema Um HD', stream_id=101),
                        dict(category_id=' 8 ', name='Cinema Dois', stream_id=102),
                        dict(category_ids=['9'], name='Evento 4K', stream_id=103),
                        dict(category_id=10, name='Outro HBO', stream_id=104),
                        dict(category_id=99, name='Fora da categoria', stream_id=105)]
            else:
                with provider(url) as stream:
                    yield stream
                return
            yield io.BytesIO(json.dumps(rows).encode())

        self.jobs.direct.opener = source
        controls.LiveTvControlsTests.configure_live(self)
        with sync_playwright() as pw:
            browser = self.launch(pw)
            page = browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                                    viewport={'width':1280,'height':720})
            select_startup_profile(page)
            page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
            page.goto(self.tv_origin+'/tv?from=msx')
            page.locator('#topNav [data-nav=live]').click()
            self.decoded(page,'#play.wvLiveDocked #video')
            expect(page.locator('.wvPreviewIdentity h2')).to_have_text('Cinema Um')
            self.assertNotIn('10',calls,'the fourth category must wait for user navigation')
            for key,count,title in [('7',2,'Cinema Um'),('8',1,'Cinema Dois'),
                                    ('9',1,'Evento'),('10',2,'Outro HBO')]:
                category = page.locator('.liveCategories [data-category="cat:'+key+'"]')
                expect(category.locator('.wvCategoryLabel')).to_have_text(labels[key].lstrip('| '))
                category.focus()
                page.keyboard.press('Enter')
                channels = page.locator('.liveChannels .channelButton')
                expect(channels).to_have_count(count)
                expect(channels.filter(has_text=title)).to_have_count(1)
                expect(category.locator('small')).to_have_text(str(count))
            self.assertIn('all',calls)
            self.assertEqual(len(attempts),2)
            self.assertGreaterEqual(attempts[1]-attempts[0],0.95)
            expect(page.locator('.liveCategories [data-category="all"] small')).to_have_text('5')
            paths = [path for path,_ in self.fixture_requests]
            self.assertIn('/live/user/fake/101.ts',paths)
            self.assertNotIn('/live/user/fake/100.ts',paths)
            browser.close()

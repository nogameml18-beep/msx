"""Real browser coverage of a playlist with reserved category punctuation."""
import io
import re
import unittest

from playwright.sync_api import expect

import server
import test_tv_mobile_catalog_polish as fixture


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
                pending=[]
                def wait_for_second_category(route):
                    body=route.request.post_data_json or {}
                    if body.get('kind')=='live' and body.get('category')==secondary:
                        pending.append(route)
                    else:
                        route.continue_()
                page.route('**/api/device/catalog/page',wait_for_second_category)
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
                expect(preview).to_have_text('Canal Evento')
                trigger=page.locator('.wvLivePhoneFilters button').first
                expect(trigger).to_have_text('Todos')
                trigger.tap()
                modal=page.get_by_role('dialog',name='Categorias de canais')
                hbo_before=modal.get_by_role('button',name='HBO / + &',exact=True)
                expect(hbo_before).to_be_visible()
                hbo_identity=hbo_before.element_handle()
                self.assertEqual(len(pending),1)
                pending.pop().continue_()
                expect(trigger).to_have_text('Todos 5')
                hbo=modal.get_by_role('button',name='HBO / + & 2',exact=True)
                self.assertTrue(hbo.evaluate('(button, original)=>button===original',hbo_identity))
                event=modal.get_by_role('button',name='CANAIS | 4K UHD 2',exact=True)
                expect(hbo.locator('small')).to_have_text('2')
                expect(event.locator('small')).to_have_text('2')
                hbo.tap()
                expect(page.locator('.liveChannels .channelButton')).to_have_count(2)
                expect(trigger).to_have_text('HBO / + & 2')
                trigger.tap()
                modal.get_by_role('button',name='Filmes Legendados 1',exact=True).tap()
                expect(page.locator('.liveChannels .channelButton')).to_have_count(1)
                expect(page.locator('.liveChannels .channelButton')).to_have_text(
                    re.compile(r'Canal Clássicos'))
                self.assertIn('| Filmes Legendados',requested)
                self.assertIn(raw,requested)
                self.assertIn('CANAIS | 4K UHD',requested)
                self.assertNotIn('HBO / + &',requested)
                page.close()


    def test_category_that_became_empty_goes_back_to_all(self):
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
                route.fulfill(json={'version':request['version'],'items':[],'next':None})
            else:
                route.continue_()
        page.route('**/api/device/catalog/page',stale_index)
        page.route('**/api/device/catalog/play',lambda route:route.fulfill(status=502,json={}))
        page.goto(self.origin+'/tv')
        page.locator('#mobileNav [data-nav=live]').tap()
        trigger=page.locator('.wvLivePhoneFilters button').first
        expect(trigger).to_have_text('Todos 1')
        trigger.tap()
        page.get_by_role('dialog',name='Categorias de canais').get_by_role('button',name='HBO 0',exact=True).tap()
        expect(trigger).to_have_text('Todos 1')
        expect(page.locator('.liveChannels .channelButton')).to_have_count(1)
        expect(page.get_by_text('Não foi possível carregar os canais.')).to_have_count(0)

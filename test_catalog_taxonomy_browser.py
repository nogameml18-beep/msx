"""Real browser coverage of a playlist with reserved category punctuation."""
import contextlib
import io
import json
from urllib.parse import parse_qs,urlsplit
import unittest

from playwright.sync_api import expect

import server
import test_tv_mobile_catalog_polish as fixture


class CategoryTaxonomyBrowserTests(unittest.TestCase):
    setUp=fixture.MobileCatalogPolishTests.setUp
    phone=fixture.MobileCatalogPolishTests.phone
    open_page=fixture.MobileCatalogPolishTests.open_page

    def test_live_keeps_raw_category_key_and_previews_actual_channel(self):
        owner=self.device['code']
        store=server.CATALOG_V3.store
        with store.connect() as db:
            db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
        raw='| HBO / + &'
        secondary='ÁREA | 4K UHD'
        playlist='''#EXTM3U
#EXTINF:-1 group-title="| HBO / + &",Aviso: Leia antes de assistir
https://example.invalid/live/source/1.m3u8
#EXTINF:-1 group-title="| HBO / + &",Canal Horizonte HD
https://example.invalid/live/source/2.m3u8
#EXTINF:-1 group-title="| HBO / + &",Canal Horizonte SD
https://example.invalid/live/source/3.m3u8
#EXTINF:-1 group-title="ÁREA | 4K UHD",Canal Evento 4K UHD
https://example.invalid/live/source/4.m3u8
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
                expect(preview).to_have_text('Canal Horizonte')
                trigger=page.locator('.wvLivePhoneFilters button').first
                expect(trigger).to_have_text('Todos')
                trigger.tap()
                modal=page.get_by_role('dialog',name='Categorias de canais')
                hbo_before=modal.get_by_role('button',name='HBO / + &',exact=True)
                expect(hbo_before).to_be_visible()
                hbo_identity=hbo_before.element_handle()
                self.assertEqual(len(pending),1)
                pending.pop().continue_()
                expect(trigger).to_have_text('Todos 3')
                hbo=modal.get_by_role('button',name='HBO / + & 2',exact=True)
                self.assertTrue(hbo.evaluate('(button, original)=>button===original',hbo_identity))
                event=modal.get_by_role('button',name='ÁREA | 4K UHD 1',exact=True)
                expect(hbo.locator('.wvTaxCount')).to_have_text('2')
                expect(event.locator('.wvTaxCount')).to_have_text('1')
                hbo.tap()
                expect(page.locator('.liveChannels .channelButton')).to_have_count(2)
                expect(trigger).to_have_text('HBO / + & 2')
                self.assertIn(raw,requested)
                self.assertIn(secondary,requested)
                self.assertNotIn('HBO / + &',requested)
                page.close()

    def test_tv_picker_is_bounded_and_restores_remote_focus(self):
        from test_tv_home_profile_cache import public_art_provider
        from tv_browser_test_setup import select_startup_profile
        names={str(n):'Categoria %02d'%n for n in range(1,84)}
        names['83']='| Clássicos / + &'
        @contextlib.contextmanager
        def provider(url):
            args=parse_qs(urlsplit(url).query)
            action=args.get('action',[''])[0]
            if action=='get_vod_categories':
                result=[{'category_id':key,'category_name':name} for key,name in names.items()]
            elif action=='get_vod_streams':
                category=args.get('category_id',[None])[0]
                result=[{'stream_id':key,'category_id':key,'name':'Filme '+key,
                         'container_extension':'mp4','stream_icon':'https://image.tmdb.org/t/p/w185/pic.jpg'}
                        for key in names if not category or category==key]
            else:
                with public_art_provider(url) as output:yield output
                return
            yield io.BytesIO(json.dumps(result).encode())
        server.CATALOG_V3.direct.opener=provider
        for width,height in ((1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.open_page(user_agent='SMART-TV Tizen MSX')
                page.set_viewport_size({'width':width,'height':height})
                select_startup_profile(page)
                device=json.dumps(self.device['token'])
                page.add_init_script(f'localStorage.setItem("wv_native_token",{device});localStorage.setItem("wv_device_token",{device});')
                page.goto(self.origin+'/msx/cinema?from=msx')
                expect(page.locator('#wvHomePreload')).to_have_count(0,timeout=5500)
                tab=page.locator('#topNav [data-nav=movie]')
                expect(tab).to_be_visible()
                tab.focus()
                page.keyboard.press('Enter')
                view=page.locator('.wvVodCatalog')
                expect(view.locator('.wvParityCatalogTotal')).to_have_text('Filmes · 83 títulos')
                chooser=view.locator('#wvVodCategoryChooser')
                chooser.focus()
                page.keyboard.press('Enter')
                modal=page.get_by_role('dialog',name='Categorias do catálogo')
                expect(modal.locator('.wvTaxRows .wvTaxChoice')).to_have_count(7)
                expect(modal.get_by_role('button',name='Todos 83')).to_have_attribute('aria-pressed','true')
                page.keyboard.press('ArrowRight')
                expect(modal.locator('.wvTaxNav span')).to_have_text('2 / 12')
                modal.get_by_role('searchbox').fill('Clássicos')
                expect(modal.locator('.wvTaxRows .wvTaxChoice')).to_have_count(1)
                expect(modal.get_by_role('button',name='Clássicos / + & 1',exact=True)).to_be_visible()
                page.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{keyCode:10009,bubbles:true}))")
                expect(modal).to_have_count(0)
                expect(chooser).to_be_focused()
                self.assertEqual(view.locator('.wvVodViewport').evaluate('e=>e.scrollTop'),0)
                page.close()

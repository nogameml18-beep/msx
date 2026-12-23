"""Exercise the shared Live UI with actually indexed M3U categories."""
import io
import re
import unittest
from unittest.mock import patch

from playwright.sync_api import expect

import server
import test_tv_mobile_portrait as portrait


class LiveCategoryLoadingTests(unittest.TestCase):
    setUp = portrait.MobilePortraitTests.setUp
    phone = portrait.MobilePortraitTests.phone
    open_page = portrait.MobilePortraitTests.open_page

    def publish(self, rows):
        store = server.CATALOG_V3.store
        owner = self.device['code']
        with store.connect() as db:
            db.execute('DELETE FROM direct_playlists WHERE owner=?',(owner,))
        m3u = ['#EXTM3U']
        for i, (group, channel) in enumerate(rows,1):
            m3u += ['#EXTINF:-1 group-title="%s" tvg-logo="http://art.example:8000/%d.webp?variant=green",%s' % (group,i,channel),
                    'https://example.invalid/live/player/%d.m3u8' % i]
        store.import_stream(owner,io.BytesIO(('\n'.join(m3u)+'\n').encode()))

    def block_external_play(self, page):
        page.route('**/api/device/catalog/play',lambda r:r.fulfill(status=502,json={}))

    def test_categories_well_beyond_initial_batch_work_in_both_entries(self):
        rows=[('Canal temático %02d'%n,'Canal Real %02d'%n) for n in range(1,54)]
        rows.extend([('Notícias','Canal Atualidade'),('Copa Nordeste/Verde','Canal da Copa')])
        self.publish(rows)
        # Catalog rows really pass through the scope-checked HTTP/JPEG endpoint.
        from artwork_thumbs import ArtworkThumbs
        from PIL import Image
        image=io.BytesIO()
        Image.new('RGB',(32,48),'green').save(image,'WEBP')
        fetched=[]
        def fetch_logo(target):
            fetched.append((target.port,target.query))
            return (image.getvalue(),'image/webp')
        patcher=patch.object(server,'ARTWORK_THUMBS',ArtworkThumbs(fetch=fetch_logo))
        patcher.start()
        self.addCleanup(patcher.stop)
        for mobile in (True,False):
            with self.subTest(mobile=mobile):
                if mobile:
                    page=self.phone((390,844))
                    address='/tv'
                else:
                    import json
                    page=self.open_page(user_agent='SMART-TV Tizen MSX')
                    token=json.dumps(self.device['token'])
                    page.add_init_script(f"localStorage.setItem('wv_native_token',{token});localStorage.setItem('wv_device_token',{token})")
                    address='/msx/cinema'
                self.block_external_play(page)
                requested=[]
                page.on('request',lambda r:requested.append(r.post_data_json) if
                        r.url.endswith('/api/device/catalog/page') and
                        (r.post_data_json or {}).get('kind')=='live' else None)
                page.goto(self.origin+address)
                if mobile:
                    page.locator('#mobileNav [data-nav=live]').tap()
                    trigger=page.locator('.wvLivePhoneFilters button').first
                    expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('Todos',timeout=15000)
                    expect(page.get_by_role('button',name='Canal Real 01')).to_be_visible()
                    self.assertLessEqual(len(requested),3,'startup must not drain all 55 categories')
                    trigger.tap()
                    picker=page.get_by_role('dialog',name='Categorias de canais')
                    picker.get_by_role('button',name='Notícias 1',exact=True).tap()
                else:
                    page.locator('#topNav [data-nav=live]').click()
                    group=page.locator('.liveCategories button').filter(has_text='Notícias')
                    expect(group).to_have_text(re.compile(r'Notícias\s*1'),timeout=15000)
                    group.focus()
                    page.keyboard.press('Enter')
                channel=page.get_by_role('button',name='Canal Atualidade')
                expect(channel).to_be_visible()
                logo=channel.locator('.channelArt img')
                # The persisted authorized JPEG may be displayed as a blob.
                expect(logo).to_have_attribute('src',re.compile(r'(?:/api/device/artwork-thumb/|^blob:)'))
                self.assertIn('/api/device/artwork-thumb/',logo.evaluate("img=>img._wvOriginalArtworkSrc||img.getAttribute('src')"))
                page.wait_for_function("(id)=>[...document.querySelectorAll('.channelButton')].some(b=>b.getAttribute('aria-label')===id&&b.querySelector('img')?.naturalWidth>0)",arg='Canal Atualidade')
                self.assertIn((8000,'variant=green'),fetched)
                if mobile:
                    trigger.tap()
                    picker.get_by_role('button',name='Copa Nordeste/Verde 1',exact=True).tap()
                else:
                    page.locator('.liveCategories button').filter(has_text='Copa Nordeste/Verde').click()
                expect(page.get_by_role('button',name='Canal da Copa')).to_be_visible()
                page.close()

    def test_total_counts_stations_and_pages_all_grouped_channels(self):
        rows=[('Pacote Grande','Canal %03d %s'%(i,q)) for i in range(1,42)
              for q in ('HD1 *','FHD','SD')]
        rows += [('Outros','Canal Independente HD'),('Outros','Canal Independente SD')]
        self.publish(rows)
        for mobile in (True,False):
            with self.subTest(mobile=mobile):
                if mobile:
                    page=self.phone((390,844));address='/tv'
                else:
                    import json
                    page=self.open_page(user_agent='SMART-TV Tizen MSX')
                    token=json.dumps(self.device['token'])
                    page.add_init_script(f"localStorage.setItem('wv_native_token',{token});localStorage.setItem('wv_device_token',{token})")
                    address='/msx/cinema'
                self.block_external_play(page)
                page.goto(self.origin+address)
                page.locator(('#mobileNav' if mobile else '#topNav')+' [data-nav=live]').click()
                expect(page.locator('.channelButton')).to_have_count(36)
                expect(page.locator('.liveCategories button[data-category=all]')).to_have_text(re.compile(r'Todos\s*42'))
                expect(page.get_by_role('button',name='Canal 001',exact=True)).to_have_count(1)
                if mobile:
                    trigger=page.locator('.wvLivePhoneFilters button').first
                    trigger.tap()
                    picker=page.get_by_role('dialog',name='Categorias de canais')
                    picker.get_by_role('button',name=re.compile('^Pacote Grande')).tap()
                else:
                    page.locator('.liveCategories button').filter(has_text='Pacote Grande').click()
                expect(page.locator('.channelButton')).to_have_count(36)
                expect(page.locator('.liveCategories .categoryButton').filter(has_text='Pacote Grande')).to_have_text(re.compile(r'Pacote Grande\s*41'))
                if mobile:
                    page.get_by_role('button',name='Mais canais',exact=True).tap()
                else:
                    page.get_by_role('button',name='Canal 036',exact=True).focus()
                    page.keyboard.press('ArrowDown')
                expect(page.locator('.channelButton')).to_have_count(5)
                expect(page.get_by_role('button',name='Canal 041',exact=True)).to_be_visible()
                expect(page.get_by_role('button',name='Mais canais',exact=True)).to_have_count(0)
                page.close()

    def test_rapid_switch_ignores_old_error_and_empty_is_retryable(self):
        self.publish([('0 Notícias','Canal Abertura'),('A | Notícias','Canal Antigo'),
                      ('B Copa Nordeste/Verde','Canal Atual')])
        page=self.phone((390,844))
        self.block_external_play(page)
        held=[]
        calls=[]
        def upstream(route):
            req=route.request.post_data_json or {}
            if req.get('kind')=='live' and req.get('category')=='A | Notícias':
                calls.append(req['category'])
                if len(calls)==1:
                    held.append(route)
                    return
                if len(calls)==2:
                    route.fulfill(json={'version':req['version'],'items':[],'next':None})
                    return
            route.continue_()
        page.route('**/api/device/catalog/page',upstream)
        page.goto(self.origin+'/tv')
        page.locator('#mobileNav [data-nav=live]').tap()
        expect(page.get_by_role('button',name='Canal Abertura')).to_be_visible()
        trigger=page.locator('.wvLivePhoneFilters button').first
        picker=page.get_by_role('dialog',name='Categorias de canais')
        trigger.tap()
        picker.get_by_role('button',name=re.compile(r'^A \| Notícias')).tap()
        trigger.tap()
        picker.get_by_role('button',name='B Copa Nordeste/Verde').tap()
        self.assertEqual(len(held),1)
        held.pop().fulfill(status=502,json={'error':'transient test'})
        expect(page.get_by_role('button',name='Canal Atual')).to_be_visible()
        expect(page.get_by_text('Não foi possível carregar os canais.',exact=True)).to_have_count(0)
        trigger.tap()
        picker.get_by_role('button',name=re.compile(r'^A \| Notícias')).tap()
        expect(page.get_by_text('Nenhum canal nesta categoria.',exact=True)).to_be_visible()
        retry=page.get_by_role('button',name='Tentar novamente')
        expect(retry).to_be_visible()
        retry.focus()
        page.keyboard.press('Enter')
        expect(page.get_by_role('button',name='Canal Antigo')).to_be_visible()
        expect(retry).to_be_hidden()
        page.close()

    def test_retry_keeps_pages_already_received(self):
        self.publish([('Pacote Grande','Canal %03d'%n) for n in range(1,111)])
        page=self.phone((390,844))
        self.block_external_play(page)
        cursors=[]
        def intercept(route):
            args=route.request.post_data_json or {}
            if args.get('kind')=='live' and args.get('category')=='Pacote Grande':
                cursors.append(args['after'])
                if args['after']>0 and cursors.count(args['after'])<=2:
                    return route.fulfill(status=502,json={'error':'transient test'})
            route.continue_()
        page.route('**/api/device/catalog/page',intercept)
        page.goto(self.origin+'/tv')
        page.locator('#mobileNav [data-nav=live]').tap()
        trigger=page.locator('.wvLivePhoneFilters button').first
        trigger.tap()
        page.get_by_role('dialog',name='Categorias de canais').get_by_role(
            'button',name=re.compile(r'^Pacote Grande')).tap()
        expect(page.get_by_role('button',name='Canal 001')).to_be_visible()
        self.assertEqual(cursors,[0])
        page.get_by_role('button',name='Mais canais',exact=True).tap()
        retry=page.get_by_role('button',name='Tentar novamente')
        expect(retry).to_be_visible()
        expect(page.get_by_role('button',name='Canal 001')).to_be_visible()
        retry.tap()
        expect(page.get_by_role('button',name='Canal 037')).to_be_visible()
        expect(trigger.locator('.wvLiveCategoryTriggerName')).to_have_text('Pacote Grande')
        self.assertEqual(cursors,[0,36,36,36])
        page.close()

    def test_xtream_live_page_propagates_provider_wait_as_safe_http(self):
        from catalog_jobs import TemporaryCatalogError
        with patch.object(server.CATALOG_V3.direct,'page',side_effect=TemporaryCatalogError('Falha transitória',429,12)) as provider:
            response=self.page.request.post(self.origin+'/api/device/xtream/page',data={
                'token':self.device['token'],'version':self.revision,'kind':'live','category':'42','live_index':True,
            })
            self.assertEqual(response.status,429)
            self.assertEqual(response.headers['retry-after'],'12')
            self.assertEqual(response.json()['retry_after_ms'],12000)
            self.assertEqual(provider.call_args.args[4],'42')
            self.assertNotIn(self.device['token'],response.text())

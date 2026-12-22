"""Chromium checks for the verified, read-only entry deadline."""
import json
import unittest

from playwright.sync_api import expect

import test_tv_home_profile_cache as fixture


class ServerFirstEntryTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def status(self):
        response = self.page.request.post(self.origin+'/api/device/status', data={
            'token':self.device['token'], 'catalog':False, 'supports_v3':True,
            'supports_xtream':True, 'entry_diagnostics':True,
        })
        self.assertEqual(response.status,200)
        return response.json()

    def prepare(self, viewport, status, sync=None):
        page = self.open_page(user_agent='Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36',has_touch=True) if viewport[0]<600 else self.open_page()
        page.set_viewport_size({'width':viewport[0],'height':viewport[1]})
        token = json.dumps(self.device['token'])
        page.add_init_script(f"""
            localStorage.setItem('wv_native_token',{token});
            localStorage.setItem('wv_device_token',{token});
            window.wvPreviewShownAt = 0;
            new MutationObserver(function(){{
              if(!window.wvPreviewShownAt&&document.getElementById('wvEntryPreview'))
                window.wvPreviewShownAt=performance.now()
            }}).observe(document,{{subtree:true,childList:true}})
        """)
        page.route('**/api/device/status*', lambda route: route.fulfill(json=status))
        if sync:
            page.route('**/api/device/sync/**',sync)
        else:
            page.add_init_script(r'''
                var tvFetch = window.fetch;
                window.fetch = function(input){
                  if(/\/api\/device\/sync\//.test(String(input)))return new Promise(function(){});
                  return tvFetch.apply(this,arguments)
                }
            ''')
        return page

    def test_authenticated_staging_hang_visibly_releases_home_within_seven_seconds(self):
        pending = dict(self.status(), catalog_v3=False,catalog_mode='',catalog_state='loading',
                       revision='', sync_supported=True,provider_login=True)
        pages = []
        for i, viewport in enumerate(((360,800),(1280,720),(1920,1080))):
            page = self.prepare(viewport,pending)
            page.goto(self.origin+('/tv' if i==0 else '/msx/cinema'),wait_until='domcontentloaded')
            pages.append(page)
        for page in pages:
            expect(page.locator('#wvEntryPreview')).to_be_visible(timeout=8000)
            expect(page.get_by_role('dialog',name='Sincronizando lista')).to_be_hidden()
            self.assertLessEqual(page.evaluate('window.wvPreviewShownAt'),7000)
            expect(page.locator('#providerLoginForm')).to_have_count(0)
            expect(page.locator('#wvEntryPreview .tile')).to_have_count(0)
            self.assertTrue(page.locator('#wvEntryPreview').evaluate(
                'el=>{const r=el.getBoundingClientRect();return r.width>0&&r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight}'))
            page.close()

    def test_published_fast_path_does_not_wait_for_held_sync_endpoint(self):
        ready = self.status()
        self.assertTrue(ready['catalog_v3'])
        ready.update(sync_supported=True,bootstrap_ready_revision=ready['revision'])
        page=self.prepare((1280,720),ready)
        page.goto(self.origin+'/msx/cinema',wait_until='domcontentloaded')
        expect(page.locator('#catalog')).to_be_visible(timeout=2000)
        expect(page.locator('#wvEntryPreview')).to_have_count(0)
        expect(page.get_by_role('dialog',name='Sincronizando lista')).to_be_hidden()
        page.close()

    def test_bootstrap_preview_fast_path_filters_unsafe_rows_then_clears_on_detach(self):
        initial = dict(self.status(),catalog_v3=False,catalog_mode='',catalog_state='loading',
                       revision='',sync_supported=True,provider_login=True,bootstrap_snapshot={
            'sync_id':'a'*32,'sync_revision':'b'*32,'counts':{'live':100},
            'categories':{},
            'items':{'movie':[{'kind':'movie','name':'Filme da lista','seq':9,'url':'https://private.invalid'}],
                     'series':[{'kind':'series','name':'Série da lista'},{'kind':'series','name':'https://secret.invalid'}],
                     'live':[{'kind':'live','name':'Canal não deve aparecer'}]}})
        page = self.prepare((1280,720),initial)
        page.goto(self.origin+'/msx/cinema',wait_until='domcontentloaded')
        preview = page.locator('#wvEntryPreview')
        expect(preview).to_contain_text('Filme da lista')
        expect(preview).to_contain_text('Série da lista')
        expect(preview).not_to_contain_text('Canal não deve aparecer')
        expect(preview).not_to_contain_text('secret.invalid')
        expect(preview.locator('a, [data-seq], img')).to_have_count(0)
        self.assertLess(page.evaluate('window.wvPreviewShownAt'),2200)
        page.route('**/api/device/status*',lambda route:route.fulfill(json=dict(initial,playlist_detached=True,bootstrap_snapshot=None)))
        page.locator('#wvEntryPreviewRetry').click()
        expect(preview).to_have_count(0)
        expect(page.get_by_text('Filme da lista')).to_have_count(0)
        page.close()

    def test_new_partial_preview_is_browsable_and_final_catalog_arrives_automatically(self):
        ready=dict(self.status(),sync_supported=True)
        ready.update(bootstrap_ready_revision=ready['revision'],playlist_rev=ready['revision'],playlist_status='ready_complete',items_count=10)
        pending=dict(ready,catalog_v3=False,catalog_state='loading',catalog_mode='',revision='',
                     bootstrap_ready_revision=None,playlist_status='ready_partial',playlist_rev='b'*32,items_count=3,
                     bootstrap_snapshot={'sync_id':'a'*32,'sync_revision':'b'*32,'items':{
                     'movie':[{'kind':'movie','name':'Filme real','category':'Cinema'}],
                     'series':[{'kind':'series','name':'Série real'}],
                     'live':[{'kind':'live','name':'Canal real'}]}})
        live={'value':pending}; requests=[]
        page=self.prepare((360,800),pending)
        page.route('**/api/device/status*',lambda route:route.fulfill(json=live['value']))
        def fast(route):
            requests.append(route.request.headers.get('authorization',''))
            d=live['value'];route.fulfill(json={'active':True,'status':d['playlist_status'],'playlist_rev':d['playlist_rev'],'items_count':d['items_count']})
        page.route('**/api/msx/status*',fast)
        page.goto(self.origin+'/tv',wait_until='domcontentloaded')
        preview=page.locator('#wvEntryPreview')
        expect(preview).to_contain_text('Filme real',timeout=2000)
        expect(preview).not_to_contain_text('Canal real')
        expect(preview.locator('.wvEntryPreviewNav')).to_have_count(0)
        expect(preview.locator('.wvPreviewHero')).to_be_visible()
        expect(preview.locator('.wvPreviewRail').first).to_be_visible()
        self.assertEqual(preview.evaluate("e=>getComputedStyle(e).borderTopWidth"),'0px')
        page.locator('#mobileNav [data-nav=live]').click()
        expect(preview).to_contain_text('Canal real')
        expect(preview).not_to_contain_text('Filme real')
        page.locator('#mobileNav [data-nav=movie]').click();expect(preview).to_contain_text('Filme real')
        page.evaluate("window.firstPreviewCard=document.querySelector('.wvPreviewRail li')")
        from copy import deepcopy
        more=deepcopy(pending);more['items_count']=4
        more['bootstrap_snapshot']['items']['movie'].append({'kind':'movie','name':'Outro filme real'})
        live['value']=more
        expect(preview).to_contain_text('Outro filme real',timeout=5000)
        self.assertTrue(page.evaluate("window.firstPreviewCard===document.querySelector('.wvPreviewRail li')"))
        # A real change in lightweight status causes existing authorized sync,
        # without a manual reload or any playback from an incomplete stage.
        live['value']=ready
        expect(preview).to_have_count(0,timeout=7000)
        self.assertTrue(requests and requests[0].startswith('Bearer '))
        page.close()

    def test_partial_cinema_uses_real_ticket_posters_and_no_duplicate_navigation(self):
        import io
        from PIL import Image
        picture=io.BytesIO()
        Image.new('RGB',(140,210),(50,30,80)).save(picture,format='JPEG')
        ref='/api/device/artwork-thumb/'+'a'*32
        pending=dict(self.status(),catalog_v3=False,catalog_mode='',catalog_state='loading',
            revision='',sync_supported=True,playlist_status='ready_partial',playlist_rev='b'*32,
            bootstrap_snapshot={'sync_id':'a'*32,'sync_revision':'b'*32,'items':{
            'movie':[{'kind':'movie','name':'Filme da lista','logo':ref}],
            'series':[{'kind':'series','name':'Série da lista','logo':ref}],
            'live':[{'kind':'live','name':'Canal fora da Home'}]}})
        for width,height in ((360,800),(1280,720),(1920,1080)):
            with self.subTest(viewport=(width,height)):
                page=self.prepare((width,height),pending)
                page.route('**'+ref,lambda route:route.fulfill(body=picture.getvalue(),content_type='image/jpeg'))
                page.goto(self.origin+('/tv' if width<600 else '/msx/cinema'),wait_until='domcontentloaded')
                preview=page.locator('#wvEntryPreview')
                expect(preview.locator('.wvPreviewHeroArt')).to_be_visible(timeout=2500)
                face=preview.locator('.wvPreviewPosterFace').first
                expect(face.locator('img')).to_be_visible(timeout=2500)
                page.wait_for_function("document.querySelector('.wvPreviewPosterFace img').naturalWidth>0")
                self.assertAlmostEqual(face.bounding_box()['width']/face.bounding_box()['height'],2/3,places=2)
                expect(preview).not_to_contain_text('Canal fora da Home')
                expect(preview.locator('.wvEntryPreviewNav')).to_have_count(0)
                expect(preview.locator('a,[data-seq],.tile')).to_have_count(0)
                page.close()

    def test_first_profile_picker_follows_real_publication_after_preview(self):
        ready=self.status()
        ready.update(sync_supported=True,bootstrap_ready_revision=ready['revision'])
        pending=dict(ready, catalog_v3=False,catalog_mode='',catalog_state='loading',
                     bootstrap_ready_revision=None, revision='', bootstrap_snapshot={
            'sync_id':'a'*32,'sync_revision':'b'*32,
            'items':{'movie':[{'kind':'movie','name':'Filme em preparação'}]}})
        self.auto_profile=False
        page=self.prepare((1280,720),pending)
        page.goto(self.origin+'/msx/cinema',wait_until='domcontentloaded')
        expect(page.locator('#wvEntryPreview')).to_be_visible()
        expect(page.locator('#wvEntryProfiles')).to_have_count(0)
        page.route('**/api/device/status*',lambda route:route.fulfill(json=ready))
        page.locator('#wvEntryPreviewRetry').click()
        picker=page.locator('#wvEntryProfiles button').first
        expect(picker).to_be_focused()
        picker.press('Enter')
        expect(page.locator('#catalog')).not_to_have_attribute('inert','')
        expect(page.locator('#wvEntryPreview')).to_have_count(0)
        page.close()

    def test_terminal_import_keeps_session_and_manual_retry_recovers_after_preview(self):
        base=self.status()
        ready=dict(base,sync_supported=True,bootstrap_ready_revision=base['revision'])
        failed=dict(base,catalog_v3=False,catalog_mode='',catalog_state='failed',revision='',
                    sync_supported=True,provider_login=True,
                    catalog_failure={'code':'timeout','message':'https://private.invalid/user/password'})
        pending=dict(failed,catalog_state='loading',catalog_failure=None,bootstrap_snapshot={
            'sync_id':'a'*32,'sync_revision':'b'*32,'items':{'movie':[{'kind':'movie','name':'Filme em preparação'}]}})
        state={'status':pending,'requests':[]}
        def update(route):
            request=route.request.post_data_json
            state['requests'].append(request)
            state['status']=ready
            route.fulfill(json={'state':'ready','sync_revision':ready['revision']})
        page=self.prepare((360,800),pending,update)
        page.route('**/api/device/status*',lambda route:route.fulfill(json=state['status']))
        page.goto(self.origin+'/tv',wait_until='domcontentloaded')
        expect(page.locator('#wvEntryPreview')).to_be_visible()
        state['status']=failed
        retry=page.locator('#wvLinkedRetry')
        expect(retry).to_be_visible(timeout=4500)
        expect(page.locator('#wvLinkedMessage')).to_contain_text('demorou para enviar')
        expect(page.locator('#wvLinkedMessage')).not_to_contain_text('private.invalid')
        expect(page.locator('#providerLoginForm')).to_have_count(0)
        expect(page.locator('#wvEntryPreview')).to_have_count(0)
        self.assertEqual(state['requests'],[])
        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),self.device['token'])
        retry.click()
        expect(page.locator('#catalog')).to_be_visible(timeout=4000)
        expect(retry).to_have_count(0)
        self.assertIs(state['requests'][0]['refresh'],True)
        page.close()

    def test_terminal_rate_limit_and_previous_catalog_across_viewports(self):
        base=self.status()
        failure=dict(base,catalog_v3=False,catalog_mode='',catalog_state='failed',revision='',
                     sync_supported=True,provider_login=True,catalog_failure={
                         'code':'http_429','retry_after_seconds':30})
        ready=dict(base, sync_supported=True,bootstrap_ready_revision=base['revision'],
                   bootstrap_previous_in_use=True)
        for i,viewport in enumerate(((360,800),(1280,720),(1920,1080))):
            with self.subTest(viewport=viewport):
                route='/tv' if i==0 else '/msx/cinema'
                page=self.prepare(viewport,failure)
                page.goto(self.origin+route,wait_until='domcontentloaded')
                retry=page.locator('#wvLinkedRetry')
                expect(retry).to_be_visible(timeout=2500)
                expect(retry).to_be_disabled()
                expect(page.locator('#wvLinkedMessage')).to_contain_text('429')
                expect(page.locator('#providerLoginForm')).to_have_count(0)
                page.close()
                page=self.prepare(viewport,ready)
                page.goto(self.origin+route,wait_until='domcontentloaded')
                expect(page.locator('#catalog')).to_be_visible(timeout=3000)
                expect(page.locator('#wvLinkedRecovery')).to_have_count(0)
                expect(page.get_by_text('Catálogo anterior em uso.',exact=False)).to_be_visible()
                page.close()

    def test_no_catalog_after_provider_limit_keeps_sanitized_retry_countdown(self):
        pending = dict(self.status(),catalog_v3=False,catalog_mode='',catalog_state='loading',
                       revision='',sync_supported=True,provider_login=True)
        page = self.prepare((360,800),pending, lambda route:route.fulfill(json={
            'state':'error','error_code':'http_429','error_message':'http://bad.invalid/credentials',
            'retry_after_seconds':30}))
        page.goto(self.origin+'/tv',wait_until='domcontentloaded')
        expect(page.locator('#wvLinkedRetry')).to_be_visible(timeout=8000)
        expect(page.locator('#wvLinkedRetry')).to_be_disabled()
        self.assertRegex(page.locator('#wvLinkedRetry').inner_text(),r'em [12]\d s')
        expect(page.locator('#wvLinkedMessage')).not_to_contain_text('bad.invalid')
        expect(page.locator('#providerLoginForm')).to_have_count(0)
        page.close()


if __name__ == '__main__':
    unittest.main()

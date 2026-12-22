"""Verified full-catalog admission for Android and HTML MSX."""
import json
import unittest
from playwright.sync_api import expect
import test_tv_home_profile_cache as fixture


class ServerFirstEntryTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def status(self):
        response = self.page.request.post(self.origin+'/api/device/status', data={
            'token': self.device['token'], 'catalog': False, 'supports_v3': True,
            'supports_xtream': True, 'entry_diagnostics': True,
        })
        self.assertEqual(response.status, 200)
        return response.json()

    def ready(self):
        ready = self.status()
        return dict(ready, sync_supported=True, bootstrap_ready_revision=ready['revision'],
                    playlist_rev=ready['revision'], playlist_status='ready_complete')

    def pending(self, **extra):
        pending = dict(self.ready(), catalog_v3=False, catalog_mode='', catalog_state='loading',
                       revision='', bootstrap_ready_revision=None, provider_login=True,
                       playlist_status='ready_partial', playlist_rev='b'*32, items_count=3,
                       bootstrap_snapshot={'sync_id':'a'*32,'sync_revision':'b'*32,'items':{
                           'movie':[{'kind':'movie','name':'Filme parcial','logo':'/api/device/artwork-thumb/'+'a'*32}],
                           'series':[{'kind':'series','name':'Série parcial'}],
                           'live':[{'kind':'live','name':'Canal parcial'}]}})
        pending.update(extra)
        return pending

    def prepare(self, viewport, state, worker=None):
        page = self.open_page(user_agent='Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36',has_touch=True) if viewport[0]<600 else self.open_page()
        page.set_viewport_size({'width':viewport[0],'height':viewport[1]})
        token = json.dumps(self.device['token'])
        page.add_init_script(f"""
            localStorage.setItem('wv_native_token',{token});
            localStorage.setItem('wv_device_token',{token});
            window.wvGateShownAt=0;
            new MutationObserver(function(){{
              if(!window.wvGateShownAt&&document.querySelector('.wvPremiumGate'))window.wvGateShownAt=performance.now()
            }}).observe(document,{{subtree:true,childList:true}})
        """)
        requests=[]
        def status(route):
            payload=route.request.post_data_json
            requests.append(payload)
            route.fulfill(json=state['value'])
        page.route('**/api/device/status*',status)
        if worker:
            page.route('**/api/device/sync/**',worker)
        else:
            page.route('**/api/device/sync/**',lambda route:route.fulfill(json={
                'managed':True,'sync_id':'a'*32,'state':'indexing_movies','progress':43,
                'counts':{'live':21,'movies':33,'series':5,'categories':4}}))
        return page,requests

    @staticmethod
    def gate(page):
        return page.locator('#wvLinkedRecovery.wvPremiumGate')

    def test_processing_keeps_single_premium_gate_across_device_sizes_and_old_deadline(self):
        state={'value':self.pending()}
        pages=[]
        for i, viewport in enumerate(((360,800),(1280,720),(1920,1080))):
            page,requests = self.prepare(viewport,state)
            page.goto(self.origin+('/tv' if i==0 else '/msx/cinema'),wait_until='domcontentloaded')
            pages.append((page,requests,viewport))
        pages[0][0].wait_for_timeout(7600)
        for page,requests,(width,height) in pages:
            gate=self.gate(page)
            expect(gate).to_be_visible()
            expect(gate.get_by_role('heading',name='Sincronizando lista')).to_be_visible()
            expect(gate.get_by_role('status')).to_contain_text('Organizando filmes')
            expect(gate.locator('#wvGateCount-movies')).to_have_text('33')
            expect(gate.get_by_role('progressbar')).to_have_attribute('aria-valuenow','43')
            expect(page.locator('#catalog')).to_be_hidden()
            expect(page.locator('#activation')).to_be_hidden()
            expect(page.locator('#wvEntryPreview, #providerLoginForm')).to_have_count(0)
            expect(gate.locator('img, .tile')).to_have_count(0)
            self.assertLess(page.evaluate('window.wvGateShownAt'),3000)
            self.assertEqual(gate.evaluate('e=>[e.offsetWidth,e.offsetHeight]'),[width,height])
            self.assertTrue(all(not x.get('bootstrap_preview') for x in requests))
            self.assertTrue(any(x.get('catalog_gate') for x in requests))
            page.evaluate("window.gateIdentity=document.querySelector('.wvPremiumGate')")
            page.wait_for_timeout(2500)
            self.assertTrue(page.evaluate("window.gateIdentity===document.querySelector('.wvPremiumGate')"))
            page.close()

    def test_published_fast_path_does_not_wait_for_sync_endpoint(self):
        page,_=self.prepare((1280,720),{'value':self.ready()},lambda r: r.abort())
        page.goto(self.origin+'/msx/cinema',wait_until='domcontentloaded')
        expect(page.locator('#catalog')).to_be_visible(timeout=3000)
        expect(self.gate(page)).to_have_count(0)
        page.close()

    def test_detachment_never_releases_partial_titles(self):
        state={'value':self.pending()}
        page,_=self.prepare((1280,720),state)
        page.goto(self.origin+'/msx/cinema',wait_until='domcontentloaded')
        gate=self.gate(page)
        expect(gate).to_be_visible()
        expect(gate).not_to_contain_text('Filme parcial')
        expect(gate).not_to_contain_text('Canal parcial')
        state['value']=dict(state['value'],playlist_detached=True,bootstrap_snapshot=None)
        expect(gate).to_have_count(0,timeout=6000)
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),self.device['token'])
        page.close()

    def test_worker_ready_is_not_admission_until_verified_revision(self):
        ready=self.ready()
        state={'value':self.pending()}
        workerstate={'state':'indexing_movies','progress':30,'counts':{'movies':10}}
        page,_=self.prepare((360,800),state,lambda r:r.fulfill(json=workerstate))
        page.goto(self.origin+'/tv',wait_until='domcontentloaded')
        gate=self.gate(page)
        expect(gate.locator('#wvGateCount-movies')).to_have_text('10')
        workerstate.update(state='ready',progress=100,sync_revision=ready['revision'],counts={'movies':99})
        expect(gate.locator('#wvGateCount-movies')).to_have_text('99',timeout=6500)
        expect(gate).to_be_visible()
        expect(page.locator('#catalog')).to_be_hidden()
        # Even a worker's 100% result still needs the next license status read.
        expect(gate.get_by_role('progressbar')).to_have_attribute('aria-valuenow','99')
        state['value']=ready
        expect(gate).to_have_count(0,timeout=6500)
        expect(page.locator('#catalog')).to_be_visible()
        page.close()

    def test_first_profile_picker_after_real_publication(self):
        state={'value':self.pending()}
        self.auto_profile=False
        page,_=self.prepare((1280,720),state)
        page.goto(self.origin+'/msx/cinema',wait_until='domcontentloaded')
        expect(self.gate(page)).to_be_visible()
        expect(page.locator('#wvEntryProfiles')).to_have_count(0)
        state['value']=self.ready()
        picker=page.locator('#wvEntryProfiles button').first
        expect(picker).to_be_focused(timeout=6500)
        picker.press('Enter')
        expect(page.locator('#catalog')).not_to_have_attribute('inert','')
        expect(self.gate(page)).to_have_count(0)
        page.close()

    def test_terminal_import_keeps_session_and_manual_retry_recovers(self):
        ready=self.ready(); state={'value':self.pending()}; requests=[]
        def update(route):
            request=route.request.post_data_json
            requests.append(request)
            if request.get('refresh'):
                state['value']=ready
                route.fulfill(json={'state':'ready','sync_revision':ready['revision']})
            else:
                route.fulfill(json={'state':'indexing_series','counts':{'series':12}})
        page,_=self.prepare((360,800),state,update)
        page.goto(self.origin+'/tv',wait_until='domcontentloaded')
        expect(self.gate(page)).to_be_visible()
        state['value']=dict(self.pending(),catalog_state='failed',catalog_failure={'code':'timeout','message':'https://private.invalid/user/password'})
        retry=page.locator('#wvLinkedRetry')
        expect(retry).to_be_visible(timeout=6500)
        expect(page.locator('#wvLinkedMessage')).to_contain_text('demorou para enviar')
        expect(page.locator('#wvLinkedMessage')).not_to_contain_text('private.invalid')
        expect(page.locator('#activation')).to_be_hidden()
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertFalse(any(x.get('refresh') for x in requests))
        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),self.device['token'])
        retry.click()
        expect(page.locator('#catalog')).to_be_visible(timeout=7500)
        expect(self.gate(page)).to_have_count(0)
        self.assertTrue(any(x.get('refresh') is True for x in requests))
        page.close()

    def test_terminal_rate_limit_and_background_previous_catalog(self):
        failure=dict(self.pending(),catalog_state='failed',catalog_failure={'code':'http_429','retry_after_seconds':30})
        ready=dict(self.ready(),bootstrap_previous_in_use=True)
        for i,viewport in enumerate(((360,800),(1280,720),(1920,1080))):
            route='/tv' if i==0 else '/msx/cinema'
            page,_=self.prepare(viewport,{'value':failure})
            page.goto(self.origin+route,wait_until='domcontentloaded')
            retry=page.locator('#wvLinkedRetry')
            expect(retry).to_be_visible(timeout=3000)
            expect(retry).to_be_disabled()
            expect(page.locator('#wvLinkedMessage')).to_contain_text('429')
            expect(page.locator('#catalog')).to_be_hidden()
            page.close()
            page,_=self.prepare(viewport,{'value':ready})
            page.goto(self.origin+route,wait_until='domcontentloaded')
            expect(page.locator('#catalog')).to_be_visible(timeout=3000)
            expect(self.gate(page)).to_have_count(0)
            page.close()

    def test_no_catalog_after_provider_limit_keeps_sanitized_retry_countdown(self):
        pending=self.pending()
        page,_=self.prepare((360,800),{'value':pending},lambda r:r.fulfill(json={
            'state':'error','error_code':'http_429','error_message':'http://bad.invalid/credentials',
            'retry_after_seconds':30}))
        page.goto(self.origin+'/tv',wait_until='domcontentloaded')
        retry=page.locator('#wvLinkedRetry')
        expect(retry).to_be_visible(timeout=4000)
        expect(retry).to_be_disabled()
        self.assertRegex(retry.inner_text(),r'em [123]\d s')
        expect(page.locator('#wvLinkedMessage')).not_to_contain_text('bad.invalid')
        expect(page.locator('#catalog')).to_be_hidden()
        page.close()

    def test_explicit_pending_replacement_does_not_show_previous_index(self):
        ready=self.ready(); state={'value':dict(ready,bootstrap_previous_in_use=True,bootstrap_pending_selection=True)}
        page,_=self.prepare((1280,720),state)
        page.goto(self.origin+'/msx/cinema',wait_until='domcontentloaded')
        expect(self.gate(page)).to_be_visible()
        expect(page.locator('#catalog')).to_be_hidden()
        # A failed/canceled pending apply leaves the previous authorized list
        # usable, but the app must not present it as the requested new list.
        state['value']=ready
        expect(page.locator('#catalog')).to_be_visible(timeout=6500)
        expect(page.locator('#wvPlaylistRefreshToast')).to_contain_text('Nova lista não concluída')
        expect(self.gate(page)).to_have_count(0)
        page.close()


if __name__ == '__main__':
    unittest.main()

"""MAC activation regressions on the shared Tizen /tv and MSX HTML entries."""
import io
import json
import re
import time
import unittest

from playwright.sync_api import expect

import server
import test_catalog_api as fixture
import test_tv_bootstrap as bootstrap


TIZEN = 'Mozilla/5.0 (SMART-TV; Linux; Tizen 4.0) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/2.1 Chrome/56.0.2924 Safari/537.36'
LEGACY = '''
window.AbortController=undefined; window.IntersectionObserver=undefined;
window.ResizeObserver=undefined; window.requestIdleCallback=undefined;
window.PerformanceObserver=undefined; window.structuredClone=undefined;
Promise.allSettled=undefined; Promise.any=undefined; Promise.prototype.finally=undefined;
Object.hasOwn=undefined; Array.prototype.at=undefined; String.prototype.replaceAll=undefined;
HTMLImageElement.prototype.decode=undefined;
if(window.crypto) window.crypto.randomUUID=undefined;
'''


class TizenActivationTests(unittest.TestCase):
    setUp = bootstrap.TvBootstrapTests.setUp
    tearDown = bootstrap.TvBootstrapTests.tearDown

    def prepare(self, msx=False, legacy=LEGACY, browser=None, ua=TIZEN):
        device = fixture.ApiTests.post(self, '/api/device/register', {})[1]
        page = (browser or self.browser).new_page(user_agent=ua, viewport={'width':1280,'height':720})
        self.addCleanup(page.close)
        page.set_default_timeout(9000)
        page.add_init_script('localStorage.setItem('+json.dumps('wv_native_token' if msx else 'wv_device_token')+
                             ','+json.dumps(device['token'])+');\n'+legacy)
        page.on('pageerror',lambda e:self.errors.append(str(e)))
        page.goto(self.origin+'/tv'+('?from=msx' if msx else ''))
        expect(page.locator('#code')).to_have_text(device['mac'])
        expect(page.locator('#pairing')).to_have_text(re.compile(r'\d{8}'))
        return page,device

    def activate(self, device):
        server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(fixture.M3U))
        with server.connect() as db:
            db.execute('UPDATE devices SET name=?, expires=? WHERE code=?',
                ('Tizen fixture',int(time.time())+30*86400,device['code']))

    def assert_home(self, page):
        expect(page.locator('#wvEntryProfiles button').first).to_be_focused()
        page.keyboard.press('Enter')
        expect(page.locator('#activation')).to_be_hidden()
        expect(page.locator('#catalog')).to_be_visible()
        expect(page.locator('.homeHero')).to_be_visible()
        expect(page.locator('#topNav [data-nav=home]')).to_be_visible()
        self.assertEqual(self.errors,[])

    def test_linked_device_without_recent_browser_apis(self):
        for msx in (False,True):
            with self.subTest(msx=msx):
                page,device=self.prepare(msx)
                self.activate(device)
                page.locator('#check').focus()
                page.keyboard.press('Enter')
                self.assert_home(page)
                page.close()

    def test_confirmed_link_explains_catalog_failure_then_recovers(self):
        page,device=self.prepare(True)
        self.activate(device)
        page.route(re.compile(r'/api/device/catalog/summary(?:\?|$)'),
                   lambda route:route.fulfill(status=503,content_type='text/html',body='temporary'))
        with page.expect_response(re.compile(r'/api/device/status(?:\?|$)')) as verified:
            page.locator('#check').click()
        result = verified.value.json()
        self.assertEqual((result['status'], result['mac']),('active',device['mac']))
        self.assertTrue(result['catalog_v3'])
        self.assertNotIn('pairing_pin',result)
        expect(page.locator('#activation')).to_be_hidden()
        expect(page.locator('#pairing')).not_to_have_text(re.compile(r'^[-—]?$'))
        expect(page.locator('#wvLinkedRecovery')).to_contain_text(re.compile(r'HTTP 503'))
        expect(page.locator('#wvLinkedRetry')).to_be_enabled()
        page.unroute(re.compile(r'/api/device/catalog/summary(?:\?|$)'))
        page.locator('#wvLinkedRetry').click()
        self.assert_home(page)

    def test_activation_with_quota_error_and_no_sessionstorage(self):
        legacy=LEGACY+'''
        Storage.prototype.setItem=function(){throw new DOMException('fixture','QuotaExceededError')};
        Object.defineProperty(window,'sessionStorage',{get:function(){throw new DOMException('fixture','SecurityError')}});
        '''
        page,device=self.prepare(False,legacy)
        self.activate(device)
        page.locator('#check').click()
        self.assert_home(page)
        self.assertEqual(page.locator('#code').text_content(),device['mac'])

    def test_status_and_bootstrap_are_fresh_during_automatic_activation(self):
        page,device=self.prepare(True)
        with server.connect() as db:
            db.execute('UPDATE devices SET name=?, expires=? WHERE code=?',
                       ('Importing',int(time.time())+30*86400,device['code']))
        jobs=server.CATALOG_V3
        jobs.enqueue(device['code'],'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
        with page.expect_response(re.compile(r'/api/device/status(?:\?|$)')) as status:
            page.locator('#check').click()
        self.assertEqual(status.value.json()['catalog_state'],'loading')
        self.assertEqual(status.value.request.headers.get('cache-control'),'no-cache')
        # The active session remains on the premium gate until publication.
        # No provisional playback or manual login is introduced.
        expect(page.locator('.wvPremiumGate')).to_be_visible()
        expect(page.locator('#catalog')).to_be_hidden()
        expect(page.get_by_role('heading',name='Sincronizando lista')).to_be_visible()
        expect(page.locator('#wvEntryPreview .tile')).to_have_count(0)
        self.assertTrue(jobs.process_one())
        self.assert_home(page)

        url=self.origin+'/api/device/bootstrap?mac='+device['mac']+'&platform=msx_samsung&_ts=100'
        responses=(status.value,
                   page.request.get(url,headers={'Authorization':'Bearer '+device['token']}),
                   page.request.get(url.replace('_ts=100','_ts=bad'),headers={'Authorization':'Bearer '+device['token']}),
                   page.request.get(url))
        self.assertEqual([r.status for r in responses],[200,200,400,401])
        self.assertTrue(responses[1].json()['playlists'][0]['selected'])
        for response in responses:
            self.assertEqual(response.headers['cache-control'],'no-store, no-cache, must-revalidate, max-age=0')
            self.assertEqual(response.headers['pragma'],'no-cache')
            self.assertEqual(response.headers['expires'],'0')
        page.wait_for_timeout(100)
        with page.expect_request(re.compile(r'/api/device/bootstrap\?.*&_ts=\d+')) as fresh:
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.assertEqual(fresh.value.headers.get('cache-control'),'no-cache')
        self.assertNotIn(device['token'],fresh.value.url)

    def test_revision_change_after_active_status_rechecks_automatically(self):
        page,device=self.prepare(True)
        self.activate(device)
        query=re.compile(r'/api/device/catalog/summary(?:\?|$)')
        calls=[]
        def rotate(route):
            calls.append(route.request.url)
            if len(calls)==1:
                route.fulfill(status=200,json={'version':'fixture-retired-version','groups':[]})
            else:
                route.continue_()
        page.route(query,rotate)
        page.locator('#check').click()
        self.assert_home(page)
        self.assertEqual(len(calls),2)
        self.assertTrue(page.url.endswith('/tv?from=msx'))

    def test_inline_tv_bootstrap_has_no_newer_syntax_or_requested_apis(self):
        markup=server.ASSETS['msx-tv.html']
        scripts=re.findall(r'<script[^>]*>(.*?)</script>',markup,re.S)
        self.assertGreaterEqual(len(scripts),3)
        for script in scripts:
            self.assertNotRegex(script,
                r'\?\.(?!\d)|\?\?|\(\?<([=!])|AbortSignal\.timeout\(|\bstructuredClone\('
                r'|Object\.hasOwn\(|\.(?:at|replaceAll|randomUUID)\(|Promise\.allSettled\(')

    def test_fresh_device_keeps_same_mac_in_document_when_writes_are_blocked(self):
        page=self.browser.new_page(user_agent=TIZEN,viewport={'width':960,'height':540})
        self.addCleanup(page.close)
        page.on('pageerror',lambda e:self.errors.append(str(e)))
        page.add_init_script(LEGACY+'''
        Storage.prototype.setItem=function(){throw new DOMException('fixture','QuotaExceededError')};
        ''')
        with page.expect_response(re.compile(r'/api/device/register(?:\?|$)')) as registered:
            page.goto(self.origin+'/tv')
        device=registered.value.json()
        expect(page.locator('#code')).to_have_text(device['mac'])
        self.activate(device)
        page.locator('#check').click()
        self.assert_home(page)
        self.assertEqual(page.locator('#code').text_content(),device['mac'])
        self.assertIsNone(page.evaluate("localStorage.getItem('wv_device_token')"))

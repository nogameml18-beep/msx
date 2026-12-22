"""Recovery from real activation/status/catalog ordering on the shared TV shell."""
import re
import unittest
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

from test_tv_tizen_activation import TizenActivationTests, LEGACY, TIZEN


def test_transient_status_and_catalog_failure_do_not_return_to_activation(self):
    for msx, ua, js in (
        (True, TIZEN, LEGACY),
        (True, 'Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 Chrome/53.0', LEGACY+'window.fetch=undefined;'),
        (True, 'Mozilla/5.0 (Linux; Android 5.1.1; AFTM) AppleWebKit/537.36 Chrome/59.0', LEGACY),
        (True, 'Mozilla/5.0 (Linux; Vewd 4.0; SmartTV) AppleWebKit/537.36 Chrome/56.0', LEGACY),
        (False, 'Mozilla/5.0 (Linux; Android 12; Android TV) Chrome/120.0', LEGACY),
    ):
        page, device = self.prepare(msx, js, ua=ua)
        self.activate(device)
        status = re.compile(r'/api/device/status(?:\?|$)')
        summary = re.compile(r'/api/device/catalog/summary(?:\?|$)')
        seen = []

        def outage(route):
            seen.append(route.request.url)
            self.assertEqual(route.request.headers.get('cache-control'),'no-cache')
            if len(seen) == 1:
                route.fulfill(status=503, content_type='text/plain', body='temporary')
            else:
                route.continue_()

        page.route(status, outage)
        page.route(summary, lambda route:route.fulfill(status=503, content_type='text/plain', body='temporary'))
        page.locator('#check').focus()
        page.keyboard.press('Enter')
        expect(page.locator('#wvEntryDiagnostic')).to_have_text(re.compile('503'))
        # The next automatic/focus-triggered check succeeds, without a second
        # manual activation and without sending a token in the query string.
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(page.locator('#activation')).to_be_hidden()
        expect(page.locator('#wvLinkedRecovery')).to_be_visible()
        expect(page.locator('#wvLinkedRecovery')).to_contain_text('HTTP 503')
        expect(page.locator('#wvLinkedRetry')).to_be_focused()
        self.assertGreaterEqual(len(seen), 2)
        seqs = []
        for url in seen:
            params = parse_qs(urlsplit(url).query)
            self.assertTrue(params['_ts'][0].isdigit())
            seqs.append(params['_n'][0])
            self.assertNotIn(device['token'], url)
        self.assertEqual(len(set(seqs)), len(seqs))
        page.unroute(summary)
        page.keyboard.press('Enter')
        self.assert_home(page)
        expect(page.locator('#wvLinkedRecovery')).to_be_hidden()
        page.close()


def test_catalog_timeout_keeps_premium_gate_until_verified_summary(self):
    page,device=self.prepare(True)
    self.activate(device)
    page.clock.install()
    matcher=re.compile(r'/api/device/catalog/summary(?:\?|$)')
    held=[]
    page.route(matcher,lambda route:held.append(route))
    with page.expect_request(matcher):
        page.locator('#check').click()
    expect(page.locator('.wvPremiumGate')).to_be_visible()
    expect(page.locator('#activation')).to_be_hidden()
    page.clock.run_for(6905)
    preview=page.locator('.wvPremiumGate')
    expect(preview).to_be_visible()
    expect(preview.get_by_role('button',name='Tentar novamente')).to_be_hidden()
    expect(page.locator('#catalog')).to_be_hidden()
    expect(page.locator('#activation')).to_be_hidden()
    self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),device['token'])
    self.assertEqual(len(held),1)
    held[0].fulfill(status=503,body="fixture timeout")
    page.unroute(matcher)
    preview.get_by_role('button',name='Tentar novamente').click()
    page.clock.run_for(1400)
    # On promotion a first-time profile may still need an explicit choice,
    # but a catalogue-loading layer must not block the now-ready Home.
    first=page.locator('#wvEntryProfiles button').first
    if first.is_visible():first.click()
    page.clock.run_for(1400)
    expect(page.locator('#catalog')).to_be_visible()
    expect(preview).to_be_hidden()
    expect(page.locator('.homeHero')).to_be_visible()
    self.assertEqual(self.errors,[])


def test_msx_uses_session_proof_after_localstorage_unavailable(self):
    import json
    import test_catalog_api as f
    device=f.ApiTests.post(self,'/api/device/register',{})[1]
    page=self.browser.new_page(user_agent=TIZEN,viewport={'width':1280,'height':720})
    self.addCleanup(page.close)
    page.on('pageerror',lambda e:self.errors.append(str(e)))
    page.add_init_script('sessionStorage.setItem("wv_native_token",'+json.dumps(device['token'])+');'+LEGACY+
        "Object.defineProperty(window,'localStorage',{get:function(){throw new DOMException('fixture','SecurityError')}})")
    url=self.origin+'/tv?from=msx&mac='+device['mac'].replace(':','%3A')
    page.goto(url)
    expect(page.locator('#code')).to_have_text(device['mac'])
    page.reload()
    expect(page.locator('#code')).to_have_text(device['mac'])
    expect(page.locator('#pairing')).to_have_text(re.compile(r'\d{8}'))
    self.activate(device)
    page.locator('#check').focus()
    page.keyboard.press('Enter')
    self.assert_home(page)


# Inherit setup/helpers only, not the tests themselves.
class GlobalActivationFlows(unittest.TestCase):
    setUp = TizenActivationTests.setUp
    tearDown = TizenActivationTests.tearDown
    prepare = TizenActivationTests.prepare
    activate = TizenActivationTests.activate
    assert_home = TizenActivationTests.assert_home
    test_transient_status_and_catalog_failure_do_not_return_to_activation = test_transient_status_and_catalog_failure_do_not_return_to_activation
    test_catalog_timeout_keeps_premium_gate_until_verified_summary = test_catalog_timeout_keeps_premium_gate_until_verified_summary
    test_msx_uses_session_proof_after_localstorage_unavailable = test_msx_uses_session_proof_after_localstorage_unavailable

del TizenActivationTests

"""Run the real /tv startup against an isolated installation approval router."""
import io
import http.client
import json
import ssl
import re
import unittest

from playwright.sync_api import expect

import test_android_cloud_ui as ui

MAC = ui.MAC


class AndroidInstallApprovalUiTests(unittest.TestCase):
    setUp = ui.AndroidCloudUiTests.setUp
    tearDown = ui.AndroidCloudUiTests.tearDown
    https = ui.AndroidCloudUiTests.https
    page = ui.AndroidCloudUiTests.page
    post = ui.AndroidCloudUiTests.post
    admin = ui.AndroidCloudUiTests.admin
    new_device = ui.AndroidCloudUiTests.new_device
    add_dns = ui.AndroidCloudUiTests.add_dns
    home = ui.AndroidCloudUiTests.home

    def test_identify_and_approved_session_with_same_secret_without_ui_controls(self):
        self.https()
        d = self.new_device(self.admin(), authorize=False)
        ui.server.CATALOG_V3.store.import_stream(d['code'], io.BytesIO(ui.fixture.M3U))
        page, url = self.page(390, 844)
        page.clock.install()
        seen = []
        marker = page.evaluate('Date.now()') + 30000

        def permission(route):
            data = route.request.post_data_json
            seen.append(data)
            if data['action'] == 'request':
                route.fulfill(json={'state': 'pending', 'request_id': 'private-request'})
            elif len(seen) == 2:
                route.fulfill(json={'state': 'pending', 'identify_until': marker, 'identify_for_ms': 16000, 'identified': True})
            elif len(seen) == 3:
                route.fulfill(json={'state': 'awaiting_license'})
            else:
                route.fulfill(json={'state': 'approved', 'token': d['token'],
                                    'code': d['code'], 'mac': MAC})

        page.route('**/api/android/device/approval', permission)
        with page.expect_response('**/api/android/device/approval'):
            page.goto(url)
        entry = page.locator('#wvAndroidEntry')
        expect(entry).not_to_have_class(re.compile('wv-android-identify'))
        with page.expect_response('**/api/android/device/approval'):
            page.clock.run_for(5500)
        expect(entry).to_have_class(re.compile('wv-android-identify'))
        expect(entry.locator(':scope > *')).to_have_count(3)
        expect(page.locator('#pairing, #check, #wvAndroidPanelPairing')).to_have_count(0)
        expect(entry.locator('form button')).to_have_count(2)
        expect(page.locator('#wvAndroidEntryMac')).to_have_text('MAC: '+MAC)
        self.assertEqual(seen[0]['native_mac'], MAC)
        secret = seen[0]['installation_key']
        self.assertRegex(secret, r'^[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]$')
        self.assertNotIn(secret, page.url)
        self.assertNotIn(secret, entry.inner_text())
        self.assertEqual(page.evaluate("localStorage.getItem('wv_android_installation_key_v1')"), secret)
        self.assertIsNone(page.evaluate("localStorage.getItem('wv_device_token')"))
        with page.expect_response('**/api/android/device/approval'):
            page.clock.run_for(5500)
        expect(entry).not_to_have_class(re.compile('wv-android-identify'))
        expect(page.locator('#catalog')).to_be_hidden()
        with page.expect_response('**/api/android/device/approval'):
            page.clock.run_for(5500)
        self.home(page)
        self.assertEqual(seen[1:], [{'action': 'poll', 'native_mac': MAC, 'installation_key': secret}]*3)
        page.clock.run_for(6000)
        self.assertEqual(len(seen), 4)
        page.close()

    def test_unverified_macs_cannot_open_catalog_or_interrupt_provider_edit(self):
        self.https()
        page, url = self.page(390, 844)
        page.clock.install()
        seen = []

        def pending(route):
            seen.append(route.request.post_data_json)
            route.fulfill(json={'state': 'approved', 'code': 'AABBCCDDEE',
                                'token': 'A'*43, 'mac': 'B2:10:20:30:40:50'})

        page.route('**/api/android/device/approval', pending)
        with page.expect_response('**/api/android/device/approval'):
            page.goto(url)
        expect(page.locator('#wvAndroidEntry')).to_be_visible()
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertIsNone(page.evaluate("localStorage.getItem('wv_device_token')"))
        # Set the value and dispatch the same input event emitted by the
        # OS keyboard; Playwright's virtual clock freezes its native fill steps.
        page.locator('#connect-provider').evaluate("input=>{input.value='http://example.invalid';input.dispatchEvent(new Event('input',{bubbles:true}))}")
        expect(page.locator('#connect-provider')).to_have_value('http://example.invalid')
        page.clock.run_for(15000)
        self.assertEqual(len(seen), 1)
        expect(page.locator('#connect-provider')).to_have_value('http://example.invalid')
        page.close()

    @unittest.skipUnless(hasattr(ui.server.Handler, 'android_installation_entry'),
                         'requires the installed approval backend')
    def test_real_panel_approval_gates_real_webview_and_only_selected_one_flashes(self):
        self.https()
        admin = self.admin().split(';', 1)[0]
        endpoint = '/api/admin/android-pairing'

        def panel(action, **data):
            connection = http.client.HTTPSConnection(
                self.origin.removeprefix('https://'), timeout=5, context=ssl._create_unverified_context())
            try:
                connection.request('POST', endpoint, json.dumps(dict(action=action, native_mac=MAC, **data)),
                                   {'Cookie': admin, 'Origin': self.origin, 'Content-Type': 'application/json'})
                reply = connection.getresponse()
                result = json.loads(reply.read())
                self.assertEqual(reply.status, 200, result)
                self.assertIn('no-store', reply.getheader('Cache-Control'))
                return result
            finally:
                connection.close()

        def cold(width, height):
            page, url = self.page(width, height)
            page.clock.install()
            with page.expect_response('**/api/android/device/approval') as proof:
                page.goto(url)
            data = proof.value.json()
            self.assertEqual(data['state'], 'pending')
            self.assertNotIn('token', data)
            return page, data['request_id']

        def step(page):
            with page.expect_response('**/api/android/device/approval') as proof:
                page.clock.run_for(5600)
            return proof.value.json()

        selected, one = cold(390, 844)
        other, two = cold(1280, 720)
        try:
            self.assertNotEqual(one, two)
            panel('identify', request_id=one)
            self.assertFalse(step(other)['identified'])
            expect(other.locator('#wvAndroidEntry')).not_to_have_class(re.compile('wv-android-identify'))
            self.assertTrue(step(selected)['identified'])
            expect(selected.locator('#wvAndroidEntry')).to_have_class(re.compile('wv-android-identify'))
            panel('approve', request_id=one, identified=True, reconnect=False)
            self.assertEqual(step(selected)['state'], 'awaiting_license')
            self.assertIsNone(selected.evaluate("localStorage.getItem('wv_device_token')"))
            status, result, _ = self.post('/api/admin/update',
                dict(action='activate', category='annual', days=365, name='Approved Android',
                     m3u_url='https://example.invalid/catalog', code=MAC), admin)
            self.assertEqual(status, 200, result)
            approved = step(selected)
            self.assertEqual(approved['state'], 'approved')
            self.assertEqual(approved['mac'], MAC)
            self.home(selected)
            expect(other.locator('#catalog')).to_be_hidden()
            self.assertIsNone(other.evaluate("localStorage.getItem('wv_device_token')"))
        finally:
            selected.close()
            other.close()

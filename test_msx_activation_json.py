"""Exercise the legacy MSX JSON entry with real HTTP and a simulated TVX host."""
import os
import re
import unittest

from playwright.sync_api import sync_playwright

import server
import test_catalog_api as fixture


class MsxActivationJsonTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def test_excluded_host_keeps_legacy_claim_and_recovers_from_transient_list_failure(self):
        origin = f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page = browser.new_page(user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) Media Station X')
            page.set_default_timeout(12000)
            errors = []
            status_urls = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: status_urls.append(r.url) if '/api/device/status?' in r.url else None)
            page.route('https://msx.benzac.de/js/tvx-plugin.min.js', lambda r: r.abort())
            page.add_init_script("""
                window.nativeActions=[];
                window.TVXPluginTools={onReady:function(f){f()}};
                window.TVXInteractionPlugin={setupHandler:function(h){window.handler=h},init:function(){},
                    executeAction:function(a){nativeActions.push(a);receive(a)}};
                window.receive=function(a){
                    var id=a.slice(a.indexOf(':interaction:')+13).split('@')[0];
                    return new Promise(function(done){handler.handleRequest(id,{},function(page){window.lastMenu=page;done(page)})})
                };
                """)
            boot = page.request.get(origin+'/msx/start.json').json()
            self.assertIn('content:request:interaction:home@', boot['parameter'])
            response = page.goto(boot['parameter'].split('@')[1])
            self.assertTrue(response.ok, response.status)
            page.wait_for_function('window.handler')
            pending = page.evaluate('a => receive(a)', boot['parameter'])
            self.assertFalse(pending['cache'])
            fields = {i['id']: i for i in pending['pages'][0]['items']}
            pin = fields['wv_activation_pin_value']['title']
            mac = fields['wv_activation_mac_value']['title']
            self.assertRegex(pin, r'^\d{8}$')
            self.assertRegex(mac, r'^02(?::[0-9A-F]{2}){5}$')
            check = fields['wv_activation_check']['action']
            self.assertIn('homeFresh', check)

            # Panel ownership is established through the actual 8-digit device code.
            status, _, cookie = self.post('/api/admin/login', {'email':'admin@example.invalid','password':server.PASSWORD})
            self.assertEqual(status, 200)
            admin = cookie.split(';')[0]
            status, body, _ = self.post('/api/admin/subresellers', {
                'name':'Legacy fixture reseller','email':'native-reseller@example.invalid',
                'password':'fixture-reseller-123','annual':True,'monthly':True}, admin)
            self.assertEqual(status, 201, body)
            status, body, seller_cookie = self.post('/api/admin/login', {
                'email':'native-reseller@example.invalid','password':'fixture-reseller-123'})
            self.assertEqual(status, 200, body)
            status, body, _ = self.post('/api/admin/clients', {
                'action':'claim', 'code':mac, 'pin':pin, 'name':'Legacy fixture','contact':'123'}, seller_cookie.split(';')[0])
            self.assertEqual(status, 200, body)
            status, body, _ = self.post('/api/admin/update', {
                'action':'activate','code':mac,'days':365,'m3u_url':'https://example.invalid/list'}, admin)
            self.assertEqual(status, 200, body)

            status_pattern = re.compile(r'/api/device/status(?:\?|$)')
            page.route(status_pattern, lambda r: r.fulfill(status=503, body='Unavailable'), times=1)
            pending_again = page.evaluate('a => receive(a)', check)
            fields = {i['id']: i for i in pending_again['pages'][0]['items']}
            self.assertEqual(fields['wv_activation_pin_value']['title'], pin)
            self.assertIn('503', fields['wv_activation_poll']['title'])

            summary_pattern = re.compile(r'/api/device/catalog/summary(?:\?|$)')
            page.route(summary_pattern, lambda r: r.fulfill(status=503, body='Unavailable'), times=1)
            recovering = page.evaluate('a => receive(a)', fields['wv_activation_check']['action'])
            self.assertEqual(recovering['headline'], 'WhoVision | Início')
            self.assertFalse(recovering['cache'])
            items = recovering['pages'][0]['items']
            self.assertTrue(any(i['title'].startswith('TV ativada') for i in items))
            self.assertTrue(any(i['title'] == 'Tentar novamente' for i in items))
            self.assertFalse(any(i['id'] == 'wv_activation_pin_value' for i in items))

            # With no second button press, the native auto-check reopens the real catalog.
            page.evaluate('handler.ready()')
            page.wait_for_function("""lastMenu.pages[0].items.some(i=>i.title==='Filmes')""")
            home = page.evaluate('lastMenu')
            self.assertEqual(home['headline'], 'WhoVision | Início')
            self.assertFalse(home['cache'])
            self.assertEqual(home['pages'][0]['items'][0]['title'], 'TV ao vivo')
            self.assertTrue(all(re.search(r'\?_ts=\d+&_n=\d+$', url) for url in status_urls))
            self.assertGreaterEqual(len(status_urls), 5)
            self.assertEqual(len(status_urls), len(set(status_urls)))
            self.assertEqual(errors, [])

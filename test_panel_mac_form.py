"""Exercise the genuine HTML pattern, normalizer and request bodies in Chromium."""
import os
import unittest
from playwright.sync_api import expect, sync_playwright
import server
import test_catalog_api as fixture

MAC = '06:D5:D4:BB:50:70'
VARIANTS = (MAC, '06:d5:d4:bb:50:70', ' 06-d5-d4-bb-50-70 ', '06d5d4bb5070', ' 06 d5 d4 bb 50 70 ')


class PanelMacFormTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def test_forms_accept_mac_patterns_and_submit_a_canonical_identifier(self):
        device = self.post('/api/device/register', {})[1]
        admin = self.post('/api/admin/login', {'email':'admin@example.test','password':server.PASSWORD})[2]
        base = f'http://127.0.0.1:{self.http.server_port}'
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            context = browser.new_context(viewport={'width':390,'height':844})
            cookie, value = admin.split(';',1)[0].split('=',1)
            context.add_cookies([{'name':cookie, 'value':value, 'url':base}])
            for url, field, submit, endpoint in (
                ('/admin','activationCode','#activateForm button[type=submit], #activateForm button.primary','/api/admin/update'),
                ('/admin/monthly','deviceMac','#activate','/api/admin/monthly'),
                ('/admin/trial','deviceMac','#activate','/api/admin/trial'),
            ):
                with self.subTest(url=url):
                    page=context.new_page()
                    page.on('dialog',lambda d:d.accept())
                    page.goto(base+url)
                    if field=='activationCode':
                        page.get_by_role('button',name='+ Ativar',exact=True).click()
                    ident=page.locator('#'+field)
                    expect(ident).to_be_visible()
                    for variant in VARIANTS+(device['code'].lower(),):
                        ident.fill(variant)
                        self.assertTrue(ident.evaluate('n=>!!n.pattern && n.checkValidity()'),(url,variant))
                    ident.fill('GG:D5:D4:BB:50:70')
                    self.assertFalse(ident.evaluate('n=>n.checkValidity()'))
                    ident.fill(VARIANTS[2])
                    page.locator('#customer' if field=='activationCode' else '#name').fill('TV de teste')
                    if 'trial' not in url:
                        page.locator('#m3uUrl').fill('https://example.invalid/catalog')
                    def submit_form(route):
                        if route.request.method != 'POST':
                            return route.continue_()
                        route.fulfill(status=404,json={'error':'Fixture de submissão'})
                    page.route('**'+endpoint,submit_form)
                    for raw, canonical in [(VARIANTS[2],MAC),(device['code'].lower(),device['code'])]:
                        ident.fill(raw)
                        page.locator('#customer' if field=='activationCode' else '#name').fill('TV de teste')
                        if 'trial' not in url:
                            page.locator('#m3uUrl').fill('https://example.invalid/catalog')
                        with page.expect_response(lambda r:r.url.endswith(endpoint) and r.request.method=='POST') as result:
                            page.locator(submit).first.click()
                        sent=result.value.request.post_data_json
                        self.assertEqual(sent['code'],canonical)
                        self.assertEqual('m3u_url' in sent, 'trial' not in url)
                    page.close()
            browser.close()

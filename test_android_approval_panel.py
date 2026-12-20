"""The operator must select and visually confirm one real request in the panel."""
import os
import re
import time
import unittest

from playwright.sync_api import expect, sync_playwright

import server
import test_catalog_api as fixture


class AndroidApprovalPanelTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown

    def test_entry_points_stay_panel_only_without_replacing_m3u_or_password(self):
        for html in (server.ASSETS['admin.html'], server.CREDIT_WHATSAPP_HTML,
                     server.MONTHLY_WHATSAPP_HTML, server.TRIAL_WHATSAPP_HTML):
            self.assertIn('data-wv-android-approval=', html)
            self.assertIn('wvMacPasswordFetch', html)
            self.assertIn('Senha do MAC (opcional)', html)
        self.assertIn('Aprovar / Reconectar aparelho', server.ASSETS['admin.html'])
        self.assertNotIn('data-wv-android-approval=', server.ASSETS['tv.html'])
        self.assertIn('id="m3uUrl"', server.MONTHLY_WHATSAPP_HTML)
        self.assertNotIn('id="m3uUrl"', server.TRIAL_WHATSAPP_HTML)

    def test_operator_selects_exact_request_and_confirms_the_seen_logo(self):
        origin=f'http://127.0.0.1:{self.http.server_port}'
        mac='06:D5:D4:BB:50:70'
        id1,id2='a'*24,'b'*24
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page=browser.new_page(viewport={'width':390,'height':844})
            page.goto(origin+'/admin')
            page.locator('#email').fill('admin@example.invalid')
            page.locator('#password').fill(server.PASSWORD)
            page.locator('#loginForm button').click()
            expect(page.locator('#app')).to_be_visible()
            page.goto(origin+'/admin/trial')
            mac_field=page.locator('#deviceMac')
            mac_field.fill('06-d5-d4-bb-50-70')

            calls=[]
            signal={}
            def approval(route):
                payload=route.request.post_data_json
                calls.append(payload)
                action=payload['action']
                self.assertEqual(payload['native_mac'],mac)
                if action=='list':
                    return route.fulfill(json={'existing':False,'requests':[
                        {'request_id':request_id,'created_at':1700000000+i,
                         'identify_until':signal.get(request_id,0),'identified':request_id in signal}
                        for i,request_id in enumerate((id1,id2))]})
                if action=='identify':
                    self.assertEqual(payload['request_id'],id2)
                    signal[id2]=int(time.time()*1000)+30000
                    return route.fulfill(json={'identify_until':signal[id2]})
                self.assertEqual(action,'approve')
                self.assertEqual(payload,{'action':'approve','native_mac':mac,'request_id':id2,
                                          'identified':True,'reconnect':False})
                return route.fulfill(json={'state':'awaiting_license','code':'01AB2345CD'})
            page.route('**/api/admin/android-pairing',approval)
            page.get_by_role('button',name='Aprovar aparelho Android').click()
            dialog=page.get_by_role('dialog',name='Aprovar / Reconectar aparelho')
            combo=dialog.get_by_role('combobox',name='Pedido da instalação')
            expect(combo.locator('option')).to_have_count(3)
            expect(combo).to_have_value('')
            approve=dialog.get_by_role('button',name='Aprovar aparelho',exact=True)
            verify=dialog.get_by_role('button',name='Identificar aparelho',exact=True)
            check=dialog.get_by_role('checkbox',name=re.compile('Vi a logomarca'))
            expect(approve).to_be_disabled()
            expect(verify).to_be_disabled()
            combo.select_option(id2)
            expect(check).to_be_disabled()
            verify.click()
            expect(check).to_be_enabled()
            expect(approve).to_be_disabled()
            check.check()
            expect(approve).to_be_enabled()
            approve.click()
            expect(dialog.get_by_role('status')).to_contain_text('Pedido aprovado')
            expect(mac_field).to_have_value(mac)
            self.assertEqual([x['request_id'] for x in calls if x['action']=='approve'],[id2])
            dialog.get_by_role('button',name='Fechar').click()
            expect(dialog).to_have_count(0)
            browser.close()

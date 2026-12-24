"""Real HTTP/HTTPS, Chromium and backend catalog lifecycle for the Android app."""
import json
import os
import re
import ssl
import subprocess
import threading
import unittest

from playwright.sync_api import expect, sync_playwright

import server
import test_catalog_api as fixture
from test_android_cloud_backend import sources
import test_android_provider_origin as provider_helpers


MAC = 'A2:1B:33:77:19:F0'
FIXED_MAC = '06:D5:D4:BB:50:70'


class AndroidCloudUiTests(unittest.TestCase):
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post
    admin = provider_helpers.AndroidProviderOriginTests.admin
    add_dns = provider_helpers.AndroidProviderOriginTests.add_dns
    new_device = provider_helpers.AndroidProviderOriginTests.new_device

    def setUp(self):
        fixture.ApiTests.setUp(self)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        self.browser = pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
        self.addCleanup(self.browser.close)
        self.origin = f'http://127.0.0.1:{self.http.server_port}'

    def https(self):
        cert, key = self.tmp.name+'/localhost.pem', self.tmp.name+'/localhost.key'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=127.0.0.1','-keyout',key,'-out',cert],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
        http=server.BoundedHTTPServer(('127.0.0.1',0),server.Handler)
        http.socket=ctx.wrap_socket(http.socket,server_side=True)
        t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
        self.addCleanup(t.join)
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        self.origin=server.PUBLIC=f'https://127.0.0.1:{http.server_port}'

    def page(self, width=390,height=844, device=None, msx=False, context=None, native_mac=MAC):
        touch=width<height
        ctx=context or self.browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':height},
              has_touch=touch,user_agent=('Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/120.0 Mobile Safari/537.36'
                                        if touch else 'WhoVision Android TV Chrome/120.0'))
        page=ctx.new_page()
        page.set_default_timeout(10000)
        page.add_init_script('window.WhoVisionNative={getDeviceMac:function(){return '+json.dumps(native_mac)+
            ';},getPlatform:function(){return '+json.dumps('android_mobile' if touch else 'android_tv')+';}}')
        if device:
            key='wv_native_token' if msx else 'wv_device_token'
            page.add_init_script(f'if(!sessionStorage.getItem("seeded")){{localStorage.setItem("{key}",{json.dumps(device["token"])});sessionStorage.setItem("seeded","1")}}')
        return page,self.origin+'/tv'+('?from=msx' if msx else '')

    def activate_fixed_mac(self,admin):
        server.CATALOG_V3.opener=sources
        status,data,_=self.post('/api/admin/monthly',{
            'action':'activate','plan':'monthly','days':30,'category':'monthly',
            'code':FIXED_MAC,'request_id':'direct-ui-activation-0001',
            'name':'Android MAC fixo','m3u_url':'https://example.invalid/catalog'},admin)
        self.assertEqual(status,200,data)
        return data

    def home(self,page):
        expect(page.locator('#catalog')).to_be_visible(timeout=12000)
        expect(page.locator('#wvEntryProfiles')).to_have_count(0)
        expect(page.locator('#activation')).to_be_hidden()

    def test_android_entry_three_blocks_all_sizes_clipboard_focus_and_msx_isolation(self):
        for width,height in [(360,800),(390,844),(1280,720),(1920,1080)]:
            with self.subTest(viewport=(width,height)):
                page,url=self.page(width,height)
                page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
                  writeText:function(s){window.wvCopied=s;return Promise.resolve()}
                }});""")
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(url)
                shell=page.locator('#wvAndroidEntry')
                expect(shell).to_be_visible()
                self.assertEqual(shell.locator(':scope > *').count(),3)
                self.assertEqual(shell.locator('input').count(),3)
                expect(shell.get_by_role('button',name='Entrar',exact=True)).to_be_visible()
                expect(page.locator('#activation > *')).to_have_count(1)
                expect(page.locator('#pairing, #check, .entrySteps')).to_have_count(0)
                expect(shell.locator('form button')).to_have_count(2)
                expect(shell.get_by_role('button',name='Mostrar senha')).to_be_visible()
                expect(page.get_by_text(re.compile('Verificar agora|Vincular pelo painel|Opções de vínculo'))).to_have_count(0)
                submit=shell.get_by_role('button',name='Entrar',exact=True)
                mac=page.locator('#wvAndroidEntryMac')
                expect(mac).to_have_text('MAC: '+MAC)
                button=submit.bounding_box()
                self.assertGreaterEqual(button['height'],48)
                self.assertLessEqual(button['y']+button['height'],height)
                self.assertEqual(page.evaluate('document.documentElement.scrollWidth'),width)
                expect(mac).to_have_attribute('tabindex','-1')
                if width<height:
                    baseline=mac.bounding_box()
                    mac.tap()
                    expect(mac).to_have_text('MAC copiado ✓')
                    self.assertEqual(page.evaluate('window.wvCopied'),MAC)
                    self.assertEqual(mac.bounding_box(),baseline)
                    expect(mac).to_have_text('MAC: '+MAC,timeout=3500)
                    # Simulate the OS reducing the usable height with its keyboard.
                    page.set_viewport_size({'width':width,'height':470})
                    submit.scroll_into_view_if_needed()
                    self.assertLessEqual(submit.bounding_box()['y']+submit.bounding_box()['height'],470)
                else:
                    expect(page.locator('#connect-provider')).to_be_focused()
                    page.keyboard.press('ArrowDown')
                    expect(page.locator('#connect-username')).to_be_focused()
                self.assertEqual(errors,[])
                page.close()
        pending=self.new_device(self.admin(),active=False,authorize=False)
        page,url=self.page(1280,720,pending,msx=True)
        page.goto(url)
        expect(page.locator('#pairing')).to_have_text(re.compile(r'\d{8}'))
        expect(page.locator('#wvAndroidEntry')).to_have_count(0)
        page.close()

    def test_direct_xtream_minimal_form_publishes_existing_authorized_device(self):
        admin=self.admin()
        self.add_dns(admin,'http://example.invalid:8080')
        d=self.new_device(admin)
        page,url=self.page(device=d)
        page.goto(url)
        form=page.locator('#wvAndroidEntryForm')
        form.get_by_label('Provedor',exact=True).fill('http://example.invalid:8080')
        form.get_by_label('Usuário',exact=True).fill('alice')
        pwd=form.get_by_label('Senha',exact=True)
        pwd.fill('fixture')
        form.get_by_role('button',name='Mostrar senha').click()
        expect(pwd).to_have_attribute('type','text')
        form.get_by_role('button',name='Ocultar senha').click()
        with page.expect_response('**/api/device/provider/connect') as connect:
            form.get_by_role('button',name='Entrar',exact=True).click()
        self.assertEqual(connect.value.status,202)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.home(page)
        status=self.post('/api/device/status',{'token':d['token']})[1]
        self.assertEqual(status['catalog_mode'],'xtream')
        self.assertEqual(status['code'],d['code'])
        self.assertNotIn('fixture',page.evaluate('JSON.stringify(localStorage)'))
        page.close()

    def test_newly_linked_list_detected_while_visible_and_panel_replacement_reloads(self):
        admin=self.admin()
        d=self.new_device(admin,active=False,authorize=False)
        server.CATALOG_V3.opener=sources
        page,url=self.page(device=d)
        page.clock.install()
        page.goto(url)
        expect(page.locator('#wvAndroidEntry')).to_be_visible()
        expect(page.locator('#catalog')).to_be_hidden()
        page.evaluate("Object.defineProperty(document,'hidden',{configurable:true,get:function(){return true}})")
        self.assertEqual(self.post('/api/admin/update',dict(action='activate',code=d['code'],
            name='Device',days=30,category='monthly',m3u_url='https://example.invalid/catalog'),admin)[0],200)
        page.clock.run_for(5200)
        expect(page.locator('#catalog')).to_be_hidden()
        page.evaluate("delete document.hidden")
        with page.expect_response('**/api/device/status?*') as auto:
            page.clock.run_for(5000)
        self.assertEqual(auto.value.json()['status'],'active')
        page.clock.run_for(3900)
        self.home(page)
        key='wv_bootstrap_v1:wv_device_token:'+d['code']
        page.wait_for_function("key=>JSON.parse(localStorage.getItem(key)||'{}').playlist_revision>=0",arg=key)
        old=page.evaluate("key=>JSON.parse(localStorage.getItem(key))",key)
        status,j,_=self.post('/api/admin/playlists',dict(code=d['code'],action='refresh',
            playlist=d['code'],url='https://example.invalid/new',apply_on_device=True),admin)
        self.assertEqual(status,202,j)
        self.assertTrue(server.CATALOG_V3.process_one())
        # A temporary summary failure must preserve the visible old catalog,
        # not advance the receipt or render the entry screen.
        page.route(re.compile(r'/api/device/catalog/summary(?:\?|$)'),lambda route:route.fulfill(status=503,json={'error':'offline'}),times=1)
        with page.expect_response(lambda r:'/api/device/catalog/summary' in r.url and r.status==503):
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(page.locator('#activation')).to_be_hidden()
        self.assertEqual(page.evaluate("key=>JSON.parse(localStorage.getItem(key)).playlist_revision",key),old['playlist_revision'])
        page.clock.run_for(16000)
        expect(page.locator('#wvPlaylistRefreshToast')).to_have_text('Lista atualizada automaticamente')
        newest=page.evaluate("key=>JSON.parse(localStorage.getItem(key))",key)
        self.assertGreater(newest['playlist_revision'],old['playlist_revision'])
        self.assertNotEqual(newest['catalog_revision'],old['catalog_revision'])
        self.assertFalse(page.locator('#activation').is_visible())
        page.close()

    def test_fixed_mac_enters_directly_after_first_open_and_clearing_app_data(self):
        self.https()
        admin=self.admin()
        self.activate_fixed_mac(admin)
        page,url=self.page(native_mac=FIXED_MAC)
        requests=[]
        page.on('request',lambda req:requests.append(req.url))
        with page.expect_response(lambda r:'/api/android/device/session' in r.url and
            r.request.post_data_json.get('action')=='open') as opened:
            page.goto(url)
        self.assertEqual(opened.value.status,200,opened.value.text())
        first=opened.value.json()
        self.home(page)
        self.assertFalse(any('/api/android/device/approval' in u or '/api/device/provider/connect' in u for u in requests))
        self.assertIsNotNone(page.evaluate('localStorage.getItem("wv_device_token")'))
        page.context.clear_cookies()
        page.evaluate('localStorage.clear();sessionStorage.clear()')
        with page.expect_response(lambda r:'/api/android/device/session' in r.url and
            r.request.post_data_json.get('action')=='open') as resumed:
            page.reload()
        self.assertEqual(resumed.value.status,200)
        second=resumed.value.json()
        self.assertEqual(second['mac'],FIXED_MAC)
        self.assertEqual(second['code'],first['code'])
        self.assertNotEqual(second['token'],first['token'])
        self.home(page)
        page.close()
        tv,url=self.page(1280,720,native_mac=FIXED_MAC)
        tv.goto(url)
        self.home(tv)
        tv.close()

    def test_android_uses_only_canonical_native_mac_on_transport_and_old_link_url(self):
        admin=self.admin()
        d=self.new_device(admin,active=False,authorize=False)
        page,url=self.page(1280,720,d,native_mac=MAC.lower().replace(':','-'))
        requests=[]
        page.on('request',lambda request:requests.append(request) if '/api/device/' in request.url else None)
        with page.expect_response('**/api/device/bootstrap?**'):
            page.goto(url+'?link=1')
        expect(page.locator('#wvAndroidEntryMac')).to_have_text('MAC: '+MAC)
        expect(page.locator('#pairing, #check, #wvAndroidPanelPairing')).to_have_count(0)
        expect(page.get_by_text(d['mac'],exact=False)).to_have_count(0)
        bootstrap=next(r for r in requests if '/api/device/bootstrap?' in r.url)
        self.assertIn('bootstrap?mac='+MAC.replace(':','%3A'),bootstrap.url)
        self.assertIn('native_mac='+MAC.replace(':','%3A'),bootstrap.url)
        self.assertIn('device_id='+d['code'],bootstrap.url)
        self.assertNotIn(d['mac'].replace(':','%3A'),bootstrap.url)
        status=next(r for r in requests if '/api/device/status?' in r.url)
        self.assertEqual(status.post_data_json['native_mac'],MAC)
        page.close()

    def test_unbound_android_mac_stays_on_clean_entry_without_approval_or_shadow_registration(self):
        self.https()
        page,url=self.page(390,844,native_mac=FIXED_MAC)
        forbidden=[]
        page.on('request',lambda req:forbidden.append(req.url)
                if '/api/device/register' in req.url or
                   '/api/android/device/approval' in req.url else None)
        with page.expect_response(lambda r:'/api/android/device/session' in r.url and
            r.request.post_data_json.get('action')=='open') as denied:
            page.goto(url)
        self.assertEqual(denied.value.status,404)
        self.assertEqual(forbidden,[])
        form=page.locator('#wvAndroidEntryForm')
        connects=[]
        page.on('request',lambda req:connects.append(req.url)
                if '/api/device/provider/connect' in req.url else None)
        form.get_by_label('Provedor',exact=True).fill('http://example.invalid:8080')
        form.get_by_label('Usuário',exact=True).fill('alice')
        # Senha vazia: mensagem clara, sem tooltip, preservando
        # provedor/usuário e focando a senha; nada é enviado.
        form.get_by_role('button',name='Entrar',exact=True).click()
        expect(form.get_by_role('status')).to_contain_text('Informe a senha da sua lista')
        expect(form.get_by_label('Provedor',exact=True)).to_have_value('http://example.invalid:8080')
        expect(form.get_by_label('Usuário',exact=True)).to_have_value('alice')
        expect(form.get_by_label('Senha',exact=True)).to_be_focused()
        self.assertEqual(connects,[])
        form.get_by_label('Senha',exact=True).fill('fixture')
        form.get_by_role('button',name='Entrar',exact=True).click()
        # Aparelho novo não exige pré-cadastro: DNS estranho é recusado
        # com a causa verdadeira (usar o código do provedor).
        expect(form.get_by_role('status')).to_contain_text('Informe o código do provedor')
        expect(form.get_by_label('Senha',exact=True)).to_have_value('')
        expect(form.get_by_label('Usuário',exact=True)).to_have_value('alice')
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertEqual(forbidden,[])
        self.assertIsNone(page.evaluate("localStorage.getItem('wv_device_token')"))
        expect(page.locator('#activation > *')).to_have_count(1)
        expect(page.locator('#pairing, #check')).to_have_count(0)
        expect(form.locator('button')).to_have_count(2)
        page.close()

    def test_explicit_recovery_still_available_after_an_unrelated_pending_registration(self):
        pending=self.new_device(self.admin(),active=False,authorize=False)
        page,url=self.page(1280,720,pending)
        with page.expect_response('**/api/device/status?**'):
            page.goto(url)
        expect(page.locator('#wvAndroidRecoveryCode')).to_have_count(0)
        provisional=page.evaluate("localStorage.getItem('wv_device_token')")
        self.assertEqual(provisional,pending['token'])
        with page.expect_response('**/api/device/status?**'):
            page.goto(url+'?recover=1')
        expect(page.locator('#wvAndroidRecoveryCode')).to_be_focused()
        self.assertEqual(page.evaluate("localStorage.getItem('wv_device_token')"),provisional)
        expect(page.locator('#pairing, #check')).to_have_count(0)
        page.close()

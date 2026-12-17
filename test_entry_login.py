"""Entry-only browser regression against real routes and a disposable DB.
Synthetic provider responses only. No live accounts, hosts, or screenshots of secrets.
"""
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect
from catalog_jobs import CatalogJobs
from test_catalog_api import fake_open
import server

class EntryTests(unittest.TestCase):
    def test_entry_lifecycle(self):
        baseline = os.getenv('WV_ENTRY_BASELINE') == '1'
        mode = 'before' if baseline else ('after-cinema' if os.getenv('WV_CINEMA_ONLY') == '1' else 'after-default')
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            server.DB = folder / 'devices.sqlite3'
            server.PASSWORD = 'entry-test-fixture-password'
            server.PUBLIC = ''; server.RAILWAY = False
            server.SESSIONS.clear(); server.ATTEMPTS.clear(); server.init()
            jobs = CatalogJobs(folder / 'catalog.sqlite3', opener=fake_open)
            server.CATALOG_V3 = jobs
            http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            base = f'http://127.0.0.1:{http.server_port}'
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch()
                    ctx = browser.new_context(viewport={'width': 1280, 'height': 720})
                    page = ctx.new_page()
                    errors = []
                    page.on('pageerror', lambda e: errors.append(type(e).__name__))
                    start = ctx.request.get(base + '/msx/start.json').json()
                    self.assertEqual(start['parameter'], 'content:request:interaction:home@' + base + '/msx/plugin.html')
                    self.assertTrue(ctx.request.get(base + '/msx/plugin.html').ok)
                    self.assertEqual(ctx.request.post(base + '/api/device/status', data={'token': 'invalid-fixture'}).status, 401)
                    # Register through the real native device endpoint and share its
                    # storage with the web entry, exactly as the native plugin does.
                    dev = ctx.request.post(base + '/api/device/register', data={}).json()
                    # Seed once on the same origin, not on every navigation.
                    registrations = []
                    msx_qr_requests = []
                    page.on('request', lambda r: registrations.append(1) if r.url.endswith('/api/device/register') else None)
                    page.on('request', lambda r: msx_qr_requests.append(r.url) if '/activation/qr/' in r.url else None)
                    page.goto(base + '/health')
                    page.evaluate("(token)=>localStorage.setItem('wv_native_token',token)", dev['token'])
                    page.goto(base + '/tv?from=msx')
                    expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
                    expect(page.locator('#activation')).to_be_visible()
                    out = Path(os.environ.get('WV_ENTRY_EVIDENCE_DIR', 'entry-evidence'))
                    out.mkdir(parents=True, exist_ok=True)
                    resolutions=((1280,720),(1920,1080)) if baseline else ((960,540),(1024,576),(1280,720),(1366,768),(1920,1080))
                    for width, height in resolutions:
                        page.set_viewport_size({'width': width, 'height': height})
                        if not baseline:
                            expect(page.get_by_role('heading', name='Já é cliente?')).to_be_visible()
                            expect(page.get_by_role('heading', name='Ative seu aparelho')).to_be_visible()
                            expect(page.locator('#entryLoginMount input:disabled')).to_have_count(3)
                            page.wait_for_function("/^[0-9]{8}$/.test(document.querySelector('#pairing').textContent)")
                            expect(page.locator('#entryQr')).to_have_count(0)
                            expect(page.locator('.entryRight')).not_to_contain_text('Escaneie')
                            expect(page.locator('.entryRight')).to_contain_text('Informe o MAC')
                            page.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                            layout=page.evaluate("""() => {
                                const box = s => document.querySelector(s).getBoundingClientRect();
                                const a=box('.entryLogin'), b=box('.entryRight'), m=box('#code'), p=box('#pairing'), c=box('#check');
                                const mac=document.querySelector('#code'), pin=document.querySelector('#pairing'), steps=box('.entrySteps'), foot=box('.entryFooter'), info=box('.entryInfo');
                                return {
                                    columns:a.right<=b.left,macKey:m.right<=p.left+1,
                                    macFits:mac.scrollWidth<=mac.clientWidth+1,checkFits:c.bottom<=innerHeight+2,
                                    pinFits:pin.scrollWidth<=pin.clientWidth+1,stepsAboveInfo:steps.bottom<=info.top+1,
                                    stepsWithinCard:steps.left>=b.left&&steps.right<=b.right,footerFits:foot.bottom<=innerHeight+2,
                                    viewportFits:document.documentElement.scrollWidth<=innerWidth+2,
                                    measures:{width:innerWidth,height:innerHeight,pin:[p.x,p.y,p.width,p.height],mac:[m.x,m.y,m.width,m.height],stepsLeft:steps.left,stepsBottom:steps.bottom,infoTop:info.top,checkBottom:c.bottom,footerBottom:foot.bottom,scrollWidth:document.documentElement.scrollWidth}
                                };
                            }""")
                            self.assertTrue(all(v for k,v in layout.items() if k!='measures'),f'{mode} {width}x{height}: {layout}')
                            page.locator('#check').focus()
                            expect(page.locator('#check')).to_be_focused()
                        page.screenshot(path=str(out / f'{mode}-{width}x{height}.png'), animations='disabled',
                                        mask=[page.locator('#code'),page.locator('#pairing'),page.locator('#device')])
                    if baseline:
                        browser.close()
                        return
                    page.set_viewport_size({'width':390,'height':844})
                    expect(page.locator('#entryQr')).to_have_count(0)
                    self.assertTrue(page.evaluate("""() => {
                        const a=document.querySelector('.entryLogin').getBoundingClientRect(),b=document.querySelector('.entryRight').getBoundingClientRect();
                        const steps=document.querySelector('.entrySteps').getBoundingClientRect(),info=document.querySelector('.entryInfo').getBoundingClientRect();
                        return a.bottom<=b.top+1 && steps.bottom<=info.top+1 && steps.left>=b.left && steps.right<=b.right && document.documentElement.scrollWidth<=innerWidth+2;
                    }"""))
                    page.locator('#check').scroll_into_view_if_needed()
                    expect(page.locator('#check')).to_be_in_viewport()
                    page.screenshot(path=str(out / f'{mode}-390x844.png'),full_page=True,animations='disabled',
                                    mask=[page.locator('#code'),page.locator('#pairing'),page.locator('#device')])
                    print('WV_ENTRY_COMPACT_AND_PORTRAIT_LAYOUT PASS')
                    page.set_viewport_size({'width':1280,'height':720})
                    page.keyboard.press('Escape')
                    expect(page.locator('#entryExitMsx')).to_be_focused()
                    page.locator('#entryExitMsx').click()
                    expect(page).to_have_url(base+'/health')
                    page.goto(base+'/tv?from=msx')
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
                    self.assertEqual(registrations, [])
                    # QR uses only the local panel URL and public device identifier.
                    import io
                    import qrcode
                    from qrcode.image.svg import SvgPathImage
                    target=base+'/admin#activate='+dev['code']
                    qr_path='/activation/qr/'+dev['code']+'.svg'
                    expect(page.locator('#entryQr')).to_have_count(0)
                    self.assertEqual(msx_qr_requests,[])
                    # Standalone web entry also uses MAC without requesting a QR.
                    desktop=browser.new_context(viewport={'width':1280,'height':720})
                    try:
                        standalone=desktop.new_page()
                        standalone.goto(base+'/health')
                        standalone.evaluate("(token)=>localStorage.setItem('wv_device_token',token)",dev['token'])
                        web_qr_requests=[]
                        standalone.on('request',lambda r: web_qr_requests.append(r.url) if '/activation/qr/' in r.url else None)
                        standalone.goto(base+'/tv')
                        expect(standalone.locator('#code')).to_have_text(dev['mac'])
                        expect(standalone.locator('#entryQr')).to_have_count(0)
                        self.assertEqual(web_qr_requests,[])
                    finally:
                        desktop.close()
                    print('WV_STANDALONE_AND_MSX_QR_FREE PASS')
                    img=ctx.request.get(base+qr_path)
                    self.assertEqual(img.status,200)
                    self.assertEqual(img.headers['content-type'],'image/svg+xml')
                    self.assertEqual(img.headers['cache-control'],'no-store')
                    expected=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=10,border=4)
                    expected.add_data(target)
                    data=io.BytesIO()
                    expected.make_image(image_factory=SvgPathImage).save(data)
                    self.assertEqual(img.body(),data.getvalue())
                    self.assertEqual(ctx.request.get(base+qr_path+'?token=fixture').status,404)
                    self.assertEqual(ctx.request.get(base+'/activation/qr/invalid.svg').status,404)
                    phone=browser.new_context(viewport={'width':390,'height':844})
                    try:
                        mobile=phone.new_page()
                        mobile.on('pageerror',lambda e:errors.append(type(e).__name__))
                        mobile.goto(target)
                        expect(mobile.locator('#login')).to_be_visible()
                        expect(mobile.locator('#app')).to_be_hidden()
                        mobile.locator('#email').fill('admin@example.invalid')
                        mobile.locator('#password').fill(server.PASSWORD)
                        mobile.locator('#loginForm button').click()
                        expect(mobile.locator('#editName')).to_be_visible()
                        expect(mobile.locator('#page')).to_contain_text(dev['mac'])
                        self.assertEqual(mobile.url,base+'/admin')
                        state=ctx.request.post(base+'/api/device/status',data={'token':dev['token']}).json()
                        self.assertEqual(state['status'],'pending')
                        self.assertFalse(state['catalog_ready'])
                    finally:
                        phone.close()
                    print('WV_ENTRY_QR_AUTHORIZED_PANEL_NO_AUTO_ACTIVATION PASS')
                    # Server must reject an unauthenticated activation.
                    unauth = ctx.request.post(base+'/api/admin/update', data={'action':'activate','code':dev['code'],'days':7})
                    self.assertIn(unauth.status, (401,403))
                    def api(path, payload):
                        r = ctx.request.post(base+path, data=payload)
                        self.assertIn(r.status, (200,202), path)
                        return r.json()
                    api('/api/admin/login', {'email':'admin@example.invalid','password':server.PASSWORD})
                    # Mobile QR claim with real reseller login and ownership.
                    # The QR is only an identifier; the PIN is still required.
                    reseller_password='synthetic-reseller-password'
                    for reseller in ('qrfirst','qrsecond'):
                        created=ctx.request.post(base+'/api/admin/subresellers',data={'name':reseller,'email':reseller+'@example.invalid','password':reseller_password})
                        self.assertEqual(created.status,201)
                    claim_device=api('/api/device/register',{})
                    claim_status=api('/api/device/status',{'token':claim_device['token']})
                    pin=claim_status['pairing_pin']
                    wrong=str((int(pin)+1)%100000000).zfill(8)
                    claim_url=base+'/admin#activate='+claim_device['code']
                    for reseller,first in (('qrfirst',True),('qrsecond',False)):
                        phone=browser.new_context(viewport={'width':390,'height':844})
                        try:
                            mobile=phone.new_page()
                            mobile.on('pageerror',lambda e:errors.append(type(e).__name__))
                            mobile.goto(claim_url)
                            expect(mobile.locator('#login')).to_be_visible()
                            mobile.locator('#email').fill(reseller+'@example.invalid')
                            mobile.locator('#password').fill(reseller_password)
                            mobile.locator('#loginForm button').click()
                            expect(mobile.locator('#claimMac')).to_have_value(claim_device['code'])
                            expect(mobile.locator('#claimPin')).to_have_value('')
                            expect(mobile.locator('#editName')).to_have_count(0)
                            self.assertEqual(mobile.url,base+'/admin')
                            mobile.locator('#claimName').fill('QR owner fixture')
                            mobile.locator('#claimPin').fill(wrong if first else pin)
                            with mobile.expect_response(lambda r:r.url.endswith('/api/admin/clients') and r.request.method=='POST') as denied:
                                mobile.locator('#claimForm button').click()
                            self.assertEqual(denied.value.status,403)
                            expect(mobile.locator('#message')).to_be_visible()
                            if first:
                                mobile.locator('#claimPin').fill(pin)
                                with mobile.expect_response(lambda r:r.url.endswith('/api/admin/clients') and r.request.method=='POST') as accepted:
                                    mobile.locator('#claimForm button').click()
                                self.assertEqual(accepted.value.status,200)
                                expect(mobile.locator('.clientIdentity')).to_contain_text('QR owner fixture')
                                mobile.goto(claim_url)
                                expect(mobile.locator('#editName')).to_have_value('QR owner fixture')
                            else:
                                visible=phone.request.get(base+'/api/admin/devices')
                                self.assertEqual(visible.status,200)
                                self.assertFalse(any(d['code']==claim_device['code'] for d in visible.json()))
                                expect(mobile.locator('#editName')).to_have_count(0)
                        finally:
                            phone.close()
                    claimed=api('/api/device/status',{'token':claim_device['token']})
                    self.assertEqual(claimed['status'],'pending')
                    self.assertNotIn('pairing_pin',claimed)
                    self.assertFalse(claimed['catalog_ready'])
                    print('WV_MOBILE_QR_RESELLER_PIN_AND_SCOPE PASS')
                    api('/api/admin/provider', {'action':'add','url':'https://example.invalid'})
                    api('/api/admin/update', {'action':'activate','code':dev['code'],'name':'Entry fixture','days':30})
                    # Activation alone must not expose an empty Home; the open TV
                    # discovers the panel action without pressing Verify.
                    expect(page.locator('#state')).to_contain_text('Licença ativa. Aguardando a lista',timeout=12000)
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#catalog')).to_be_hidden()
                    # Use the existing authorized-provider login permission.
                    admin=ctx.new_page()
                    admin.set_viewport_size({'width':390,'height':844})
                    admin.goto(base+'/admin')
                    expect(admin.locator('#app')).to_be_visible()
                    admin.locator('#bottomNav button[data-page="clients"]').click()
                    # The reseller claim fixture adds a second real TV. Select
                    # the original registered device, never a positional row.
                    original_client=admin.locator('.clientIdentity[data-code="'+dev['code']+'"]')
                    expect(original_client).to_have_count(1)
                    expect(original_client).to_contain_text('Entry fixture')
                    original_client.click()
                    admin.once('dialog',lambda d:d.accept())
                    admin.locator('[data-action="providerLogin"]').click()
                    expect(admin.locator('[data-action="providerLogin"]')).to_have_text('Revogar conexão por provedor')
                    admin.close()
                    expect(page.locator('#providerLoginForm')).to_be_visible(timeout=12000)
                    page.locator('#connect-provider').focus()
                    page.keyboard.press('ArrowDown')
                    expect(page.locator('#connect-username')).to_be_focused()
                    page.keyboard.press('ArrowDown')
                    expect(page.locator('#connect-password')).to_be_focused()
                    def login(user):
                        page.locator('#connect-provider').fill('whovision')
                        page.locator('#connect-username').fill(user)
                        page.locator('#connect-password').fill('synthetic-fixture')
                        with page.expect_response(lambda r:r.url.endswith('/api/device/provider/connect')) as response:
                            page.locator('#providerLoginForm button').click()
                        self.assertEqual(response.value.status,202)
                        self.assertTrue(jobs.process_one())
                    login('bad')
                    expect(page.locator('#providerLoginForm [role=status]')).to_contain_text('Nenhum servidor aceitou',timeout=15000)
                    expect(page.locator('#catalog')).to_be_hidden()
                    expect(page.locator('#connect-password')).to_have_value('')
                    login('alice')
                    expect(page.locator('#activation')).to_be_hidden(timeout=15000)
                    expect(page.locator('#entryQr')).to_have_count(0)
                    expect(page.locator('#catalog')).to_be_visible()
                    # Delay real status response to inspect the unresolved startup state.
                    def delayed_status(route):
                        time.sleep(1)
                        route.continue_()
                    page.route('**/api/device/status',delayed_status)
                    page.reload(wait_until='domcontentloaded')
                    expect(page.locator('#activation')).to_be_hidden()
                    expect(page.locator('#activation')).to_be_hidden(timeout=15000)
                    expect(page.locator('#catalog')).to_be_visible(timeout=15000)
                    expect(page.locator('#entryChecking')).to_be_hidden()
                    page.unroute('**/api/device/status',delayed_status)
                    self.assertTrue(page.evaluate("(token)=>localStorage.getItem('wv_native_token')===token",dev['token']))
                    self.assertEqual(registrations, [])
                    # A single transient background failure must not reopen login.
                    attempts=[]
                    def transient(route):
                        attempts.append(1)
                        if len(attempts)==1: route.abort()
                        else: route.continue_()
                    page.route('**/api/device/status',transient)
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    page.wait_for_function("document.querySelector('#activation').classList.contains('hidden')")
                    deadline=time.monotonic()+10
                    while len(attempts)<2 and time.monotonic()<deadline: page.wait_for_timeout(100)
                    self.assertGreaterEqual(len(attempts),2)
                    expect(page.locator('#activation')).to_be_hidden()
                    page.unroute('**/api/device/status',transient)
                    # Simulate only a network transport failure, not authorization.
                    page.route('**/api/device/status',lambda r:r.abort())
                    page.reload()
                    expect(page.locator('#state')).to_contain_text('Reconecte ou tente novamente')
                    expect(page.locator('#catalog')).to_be_hidden()
                    page.unroute('**/api/device/status')
                    page.locator('#check').click()
                    expect(page.locator('#activation')).to_be_hidden(timeout=15000)
                    with server.connect() as c:
                        c.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())-1,dev['code']))
                    page.reload()
                    expect(page.locator('#state')).to_contain_text('Licença vencida')
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#catalog')).to_be_hidden()
                    self.assertEqual(registrations, [])
                    # Unshared or revoked registration cannot silently create a
                    # second device. Returning with a valid token allows retry.
                    fresh=browser.new_context(viewport={'width':1280,'height':720})
                    fresh_page=fresh.new_page()
                    fresh_regs=[]
                    fresh_page.on('request',lambda r:fresh_regs.append(1) if r.url.endswith('/api/device/register') else None)
                    fresh.add_init_script("Object.defineProperty(Node.prototype,'isConnected',{configurable:true,get:function(){return undefined}}); Element.prototype.closest=undefined;")
                    fresh_page.goto(base+'/tv?from=msx')
                    expect(fresh_page.locator('#activation')).to_be_visible()
                    expect(fresh_page.locator('#state')).to_contain_text('Volte ao Media Station X e abra o WhoVision novamente.')
                    expect(fresh_page.locator('.entryLogin')).to_be_hidden()
                    expect(fresh_page.locator('.entryInfo')).to_be_hidden()
                    expect(fresh_page.locator('.entrySteps')).to_be_hidden()
                    expect(fresh_page.locator('.entryRight h1')).to_have_text('Retorne ao Media Station X')
                    fresh_page.locator('#check').focus()
                    for remote_key, code in [('Back', 4), ('ReturnBack', 461), ('Unidentified', 166), ('Escape', 27)]:
                        fresh_page.locator('#check').focus()
                        fresh_page.locator('#check').dispatch_event('keydown', {'key':remote_key,'keyCode':code,'bubbles':True,'cancelable':True})
                        expect(fresh_page.locator('#entryExitMsx')).to_be_focused()
                    fresh_page.evaluate("localStorage.setItem('wv_native_token','invalid-fixture')")
                    fresh_page.locator('#check').click()
                    expect(fresh_page.locator('#state')).to_contain_text('Registro nativo não encontrado')
                    expect(fresh_page.locator('.entryLogin')).to_be_hidden()
                    expect(fresh_page.locator('.entryInfo')).to_be_hidden()
                    fresh_page.evaluate("(token)=>localStorage.setItem('wv_native_token',token)",dev['token'])
                    fresh_page.locator('#check').click()
                    expect(fresh_page.locator('#state')).to_contain_text('Licença vencida')
                    expect(fresh_page.locator('.entryLogin')).to_be_visible()
                    expect(fresh_page.locator('.entryInfo')).to_be_visible()
                    expect(fresh_page.locator('.entryRight h1')).to_have_text('Renove sua licença')
                    self.assertEqual(fresh_regs,[])
                    print('WV_MSX_MISSING_CONTEXT_ENTRY_RECOVERY PASS')
                    fresh.close()
                    # Renew the same expired device through the authenticated
                    # panel; the TV must recover without clicking or registering.
                    expect(page.locator('#entryQr')).to_have_count(0)
                    expect(page.locator('.entryRight h1')).to_have_text('Renove sua licença')
                    api('/api/admin/update',{'action':'activate','code':dev['code'],'name':'Entry fixture','days':30})
                    expect(page.locator('#activation')).to_be_hidden(timeout=10000)
                    expect(page.locator('#catalog')).to_be_visible()
                    expect(page.locator('#entryQr')).to_have_count(0)
                    self.assertTrue(page.evaluate("(token)=>localStorage.getItem('wv_native_token')===token",dev['token']))
                    self.assertEqual(registrations,[])
                    print('WV_EXPIRED_LICENSE_AUTO_RENEW_SAME_SESSION PASS')
                    # Revocation and restoration must not recreate the device or expose the QR.
                    api('/api/admin/update',{'action':'block','code':dev['code']})
                    expect(page.locator('#state')).to_contain_text('Dispositivo bloqueado',timeout=25000)
                    expect(page.locator('#catalog')).to_be_hidden()
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#entryQr')).to_have_count(0)
                    self.assertEqual(registrations,[])
                    self.assertTrue(page.evaluate("(token)=>localStorage.getItem('wv_native_token')===token",dev['token']))
                    api('/api/admin/update',{'action':'unblock','code':dev['code']})
                    expect(page.locator('#activation')).to_be_hidden(timeout=25000)
                    expect(page.locator('#catalog')).to_be_visible()
                    self.assertEqual(registrations,[])
                    self.assertTrue(page.evaluate("(token)=>localStorage.getItem('wv_native_token')===token",dev['token']))
                    print('WV_ADMIN_BLOCK_UNBLOCK_SAME_SESSION PASS')
                    # Panel-only activation and list binding on an already open TV.
                    # Use real API/worker operations, not a simulated status reply.
                    for order, source in (
                        ('license-first','https://example.invalid/catalog'),
                        ('list-first','https://example.invalid/get.php?username=expirytest&password=fixture&type=m3u_plus&output=m3u8'),
                        ('back-to-back','https://example.invalid/catalog'),
                    ):
                        device=api('/api/device/register', {})
                        tv=browser.new_context(viewport={'width':1280,'height':720})
                        screen=tv.new_page()
                        screen.on('pageerror', lambda e: errors.append(type(e).__name__))
                        try:
                            screen.goto(base+'/health')
                            screen.evaluate("(token)=>localStorage.setItem('wv_native_token',token)",device['token'])
                            extra_regs=[]
                            screen.on('request',lambda r:extra_regs.append(1) if r.url.endswith('/api/device/register') else None)
                            screen.goto(base+'/tv?from=msx')
                            expect(screen.locator('#activation')).to_be_visible()
                            expect(screen.locator('#catalog')).to_be_hidden()
                            screen.wait_for_function("(code)=>{try{return JSON.parse(localStorage.getItem('wv_entry_web_alive_v1')).code===code}catch(e){return false}}",arg=device['code'])
                            def activate():
                                return api('/api/admin/update',{'action':'activate','code':device['code'],'name':'Panel '+order,'days':30})
                            def import_list():
                                return api('/api/admin/catalog/import',{'code':device['code'],'url':source})
                            if order=='list-first':
                                import_list()
                                self.assertTrue(jobs.process_one())
                                state=api('/api/device/status',{'token':device['token']})
                                self.assertEqual(state['status'],'pending')
                                self.assertFalse(state['catalog_ready'])
                                expect(screen.locator('#catalog')).to_be_hidden()
                                activate()
                            else:
                                activate()
                                if order=='license-first':
                                    expect(screen.locator('#state')).to_contain_text('Licença ativa. Aguardando a lista',timeout=12000)
                                    expect(screen.locator('#catalog')).to_be_hidden()
                                    # The first import can fail after the license is released.
                                    failed=api('/api/admin/catalog/import',{'code':device['code'],'url':'https://example.invalid/bad'})
                                    self.assertTrue(jobs.process_one())
                                    self.assertEqual(api('/api/admin/catalog/status',{'code':device['code'],'id':failed['id']})['state'],'failed')
                                    with screen.expect_response(lambda r:r.url.endswith('/api/device/status'),timeout=12000) as observed:
                                        pass
                                    self.assertEqual(observed.value.json()['status'],'active')
                                    self.assertFalse(observed.value.json()['catalog_ready'])
                                    expect(screen.locator('#activation')).to_be_visible()
                                    expect(screen.locator('#catalog')).to_be_hidden()
                                    expect(screen.locator('#entryQr')).to_have_count(0)
                                    self.assertEqual(extra_regs,[])
                                    self.assertTrue(screen.evaluate("(token)=>localStorage.getItem('wv_native_token')===token",device['token']))
                                    print('WV_FIRST_IMPORT_FAILURE_STAYS_IN_ENTRY PASS')
                                import_list()
                                state=api('/api/device/status',{'token':device['token']})
                                self.assertEqual(state['status'],'active')
                                self.assertFalse(state['catalog_ready'])
                                expect(screen.locator('#catalog')).to_be_hidden()
                                self.assertTrue(jobs.process_one())
                            state=api('/api/device/status',{'token':device['token']})
                            self.assertEqual(state['status'],'active')
                            self.assertTrue(state['catalog_ready'])
                            expect(screen.locator('#activation')).to_be_hidden(timeout=12000)
                            expect(screen.locator('#catalog')).to_be_visible(timeout=12000)
                            if order=='list-first':
                                self.assertGreater(state['expires'],state['playlist_expires'])
                                notice=screen.locator('#settingsModal')
                                expect(notice).to_be_visible()
                                expect(notice).to_contain_text('Lista do provedor (última consulta) — Vence em 1 dia')
                                expect(notice).not_to_contain_text('Licença WhoVision — Vence')
                                notice.get_by_role('button',name='Entendi',exact=True).click()
                                expect(notice).to_be_hidden()
                                with screen.expect_response(lambda r:r.url.endswith('/api/device/status')):
                                    screen.locator('#refresh').click()
                                expect(notice).to_be_hidden()
                                print('WV_INDEPENDENT_LIST_EXPIRY_NOTICE PASS')
                                # Reopening starts a new session; replace the list
                                # while the notice is open, through the actual admin API.
                                screen.reload()
                                expect(notice).to_be_visible(timeout=15000)
                                api('/api/admin/catalog/import',{'code':device['code'],'url':'https://example.invalid/get.php?username=alice&password=fixture&type=m3u_plus&output=m3u8'})
                                self.assertTrue(jobs.process_one())
                                renewed=api('/api/device/status',{'token':device['token']})
                                self.assertEqual(renewed['playlist_expires'],1893456000)
                                expect(notice).to_be_hidden(timeout=20000)
                                expect(screen.locator('#catalog')).to_be_visible()
                                print('WV_LIST_RENEWAL_DISMISSES_STALE_NOTICE PASS')
                            else:
                                self.assertIsNone(state['playlist_expires'])
                                expect(screen.locator('#settingsModal')).to_be_hidden()
                            self.assertEqual(extra_regs,[])
                            self.assertTrue(screen.evaluate("(token)=>localStorage.getItem('wv_native_token')===token",device['token']))
                            screen.wait_for_function("(code)=>{try{const x=JSON.parse(localStorage.getItem('wv_entry_web_alive_v1'));return x.code===code&&Date.now()-x.at<10000}catch(e){return false}}",arg=device['code'])
                            screen.goto(base+'/health')
                            self.assertIsNone(screen.evaluate("localStorage.getItem('wv_entry_web_alive_v1')"))
                            # Reopen the same TV session after leaving the app.
                            # Every activation/list ordering must retain the original
                            # token and enter the catalog without a new registration.
                            screen.goto(base+'/tv?from=msx')
                            expect(screen.locator('#catalog')).to_be_visible(timeout=12000)
                            expect(screen.locator('#activation')).to_be_hidden()
                            self.assertEqual(extra_regs,[])
                            self.assertTrue(screen.evaluate("(token)=>localStorage.getItem('wv_native_token')===token",device['token']))
                            print('WV_PANEL_AUTO_REENTRY '+order+' PASS')
                            print('WV_PANEL_AUTO_ENTRY '+order+' PASS')
                        finally:
                            tv.close()
                    self.assertEqual(msx_qr_requests,[])
                    self.assertFalse(errors,errors)
                    print('WV_MSX_ENTRY_NO_QR_NETWORK_REQUESTS PASS')
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()
                jobs.close();server.CATALOG_V3=None

if __name__ == '__main__':
    unittest.main()

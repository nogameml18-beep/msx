"""Exercise the shipped /tv scripts on the real MAC V3 HTTP endpoints."""
import io
import json
import os
import re
import time
import unittest
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright, expect

import server
import test_catalog_api as fixture


class TvBootstrapTests(unittest.TestCase):
    tearDown = fixture.ApiTests.tearDown

    def setUp(self):
        fixture.ApiTests.setUp(self)
        self.origin = f'http://127.0.0.1:{self.http.server_port}'
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        self.browser = pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
        self.addCleanup(self.browser.close)
        self.device = fixture.ApiTests.post(self, '/api/device/register', {})[1]
        self.code = self.device['code']
        server.CATALOG_V3.store.import_stream(self.code, io.BytesIO(fixture.M3U))
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=?,ui_mode=?,player_config=?',
                       (int(time.time())+720000,'performance',json.dumps(dict(
                           buffer_mode='high',android_player='web',https_relay=False))))
            db.execute("INSERT INTO app_notices(id,message,target,active,updated_at) VALUES(1,?,'all',1,?)",
                       ('Aviso <b>teste</b>',int(time.time())))
        self.errors = []

    def open_page(self, ua, msx=False, mobile=False, route=None):
        size = dict(width=390,height=844) if mobile else dict(width=1280,height=720)
        page = self.browser.new_page(user_agent=ua,viewport=size,has_touch=mobile)
        page.set_default_timeout(6500)
        page.on('pageerror',lambda e:self.errors.append(str(e)))
        key = 'wv_native_token' if msx else 'wv_device_token'
        page.add_init_script("if(!sessionStorage.seeded){localStorage.setItem('%s','%s');sessionStorage.seeded='1'}" %
                             (key,self.device['token']))
        if route:
            page.route('**/api/device/bootstrap?*',route)
        return page,self.origin+'/tv'+('?from=msx' if msx else '')

    def home(self,page):
        if not page.evaluate('matchMedia("(orientation: portrait)").matches'):
            page.locator('#wvEntryProfiles button').first.click()
        expect(page.locator('#catalog')).to_be_visible()
        expect(page.locator('#wvEntryProfiles')).not_to_be_visible()
        expect(page.locator('body')).to_have_class(re.compile(r'\bwvHome\b'))

    def test_platforms_and_authenticated_bootstrap(self):
        for ua,platform in [('Web0S SmartTV','msx_lg'),('Tizen 6.5','msx_samsung'),
                            ('Roku/DVP','msx_roku'),('MSX','msx_generic'),
                            ('Android TV Mobile','android_tv'),('Android Mobile','android_mobile')]:
            with self.subTest(platform=platform):
                page,url=self.open_page(ua,platform.startswith('msx'),platform=='android_mobile')
                with page.expect_response('**/api/device/bootstrap?*') as pending:
                    page.goto(url)
                r=pending.value
                self.assertEqual(r.status,200)
                params=parse_qs(urlsplit(r.url).query)
                self.assertEqual(params['platform'],[platform])
                self.assertEqual(params['mac'],[self.device['mac']])
                self.assertTrue(params['version'][0])
                self.assertNotIn(self.device['token'],r.url)
                with server.connect() as db:
                    row=db.execute('SELECT platform,app_version,last_seen_at FROM devices').fetchone()
                    self.assertEqual(tuple(row[:2]),(platform,params['version'][0]))
                    self.assertGreater(row[2],0)
                expect(page.locator('body')).to_have_class(re.compile('perf-lite'))
                if platform=='android_mobile':
                    self.home(page)
                    expect(page.locator('#wvPlatformNotice')).to_be_visible()
                page.close()
        self.assertFalse(self.errors)

    def test_notice_focus_remote_logout_and_reentry(self):
        page,url=self.open_page('Tizen',True)
        page.add_init_script('''if(!sessionStorage.profileSetup){
            localStorage.setItem('wv_profiles_v1:%s',JSON.stringify({
                profiles:[{id:'principal',name:'Principal',avatar:0}],selected:'principal'}));
            sessionStorage.profileSetup='1'
        }''' % self.code)
        page.goto(url)
        self.home(page)
        notice=page.locator('#wvPlatformNotice')
        expect(notice).to_be_visible()
        expect(notice).to_have_text('Aviso <b>teste</b>')
        self.assertEqual(notice.locator('b').count(),0)
        self.assertEqual(notice.evaluate('n=>getComputedStyle(n).pointerEvents'),'none')
        page.wait_for_function("document.activeElement.matches('button')")
        page.evaluate("window.tvLogical=()=>document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement; window.originalFocus=window.tvLogical()")
        page.keyboard.press('ArrowRight')
        page.wait_for_function('window.tvLogical()!==window.originalFocus')
        page.wait_for_function("(document.getElementById(document.activeElement.getAttribute('aria-activedescendant'))||document.activeElement).matches('.tv-focused,.tv-poster-focused')")
        self.assertTrue(page.evaluate("""(()=>{const n=window.tvLogical(),a=n.querySelector('.poster,.continueArt')||n;const styles=[getComputedStyle(a),getComputedStyle(a,'::after')];return styles.some(s=>(parseFloat(s.outlineWidth)>=3&&s.outlineColor==='rgb(255, 255, 255)')||(parseFloat(s.borderTopWidth)>=3&&s.borderTopColor==='rgb(255, 255, 255)'))})()"""))
        page.evaluate('window.beforeNotice=window.tvLogical()')
        with server.connect() as db:
            db.execute("UPDATE app_notices SET message='Atualizado'")
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(notice).to_have_text('Atualizado')
        self.assertTrue(page.evaluate('window.tvLogical()===window.beforeNotice'))
        # Server timestamps have one-second resolution. Exercise a real newer command.
        page.wait_for_timeout(1050)
        admin=page.request.post(self.origin+'/api/admin/login',data=dict(
            email='admin@example.invalid',password=server.PASSWORD))
        self.assertEqual(admin.status,200)
        action=page.request.post(self.origin+'/api/admin/devices/'+self.device['mac']+'/actions',
                                 data={'action':'force_logout'})
        self.assertEqual(action.status,200)
        stamp=action.json()['force_logout_at']
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(page.locator('#wvDetachedEntry')).to_contain_text('remotamente')
        self.assertIsNone(server.CATALOG_V3.selected_owner(self.code))
        self.assertEqual(page.evaluate("localStorage.wv_native_token"),self.device['token'])
        record=page.evaluate("k=>JSON.parse(localStorage.getItem(k))",'wv_bootstrap_v1:wv_native_token:'+self.code)
        self.assertEqual(record['last_force_logout_handled_at'],stamp)
        self.assertNotIn(self.device['token'],json.dumps(record))
        self.assertNotIn('selected',page.evaluate("k=>JSON.parse(localStorage.getItem(k)||'{}')",'wv_profiles_v1:'+self.code))
        page.locator('#wvEntryListChoices button').first.click()
        self.home(page)
        page.reload()
        self.home(page)
        self.assertEqual(server.CATALOG_V3.selected_owner(self.code),self.code)
        self.assertFalse(self.errors)

    def test_timeout_and_failed_bootstrap_keep_home_and_cache(self):
        held=[]
        page,url=self.open_page('Android Mobile',mobile=True)
        page.goto(url)
        self.home(page)
        expect(page.locator('#wvPlatformNotice')).to_be_visible()
        page.route('**/api/device/bootstrap?*',lambda route:held.append(route))
        page.reload()
        self.home(page)
        self.assertTrue(held)
        page.wait_for_timeout(1950)
        self.assertTrue(page.evaluate("document.body.classList.contains('perf-lite')"))
        expect(page.locator('#catalog')).to_be_visible()
        held[0].abort()
        page.unroute('**/api/device/bootstrap?*')
        page.route('**/api/device/bootstrap?*',lambda route:route.fulfill(status=503,body='offline'))
        page.reload()
        self.home(page)
        expect(page.locator('#wvPlatformNotice')).not_to_be_visible()
        self.assertFalse(self.errors)

    def test_block_unblock_expiry_and_notice_removal(self):
        page,url=self.open_page('Android Mobile',mobile=True)
        page.goto(url)
        self.home(page)
        expect(page.locator('#wvPlatformNotice')).to_be_visible()
        with server.connect() as db:
            db.execute("UPDATE app_notices SET target='msx'")
            db.execute("UPDATE devices SET ui_mode='animated'")
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(page.locator('#wvPlatformNotice')).not_to_be_visible()
        self.assertFalse(page.evaluate("document.body.classList.contains('perf-lite')"))
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1')
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(page.locator('#state')).to_contain_text('bloqueado')
        expect(page.locator('#catalog')).not_to_be_visible()
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=0')
        page.locator('#check').click()
        self.home(page)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=1')
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(page.locator('#activation')).to_be_visible()
        expect(page.locator('#catalog')).not_to_be_visible()
        self.assertFalse(self.errors)

    def test_player_preferences_and_relay(self):
        # Expose local functions only on this isolated test page. Use HTTPS
        # and intercept requests so no media URL leaves the fixture.
        page,_=self.open_page('Android TV')
        startup=("wvOptionalRuntime('focus',tvInit);window.WvTvLegacy.mainStarted();"
                 "if(androidNativeMac)androidEntryStart();else sync(true)")
        self.assertIn(startup,server.ASSETS['msx-tv.html'])
        html=server.ASSETS['msx-tv.html'].replace(startup,"""
            wvOptionalRuntime('focus',tvInit);window.WvTvLegacy.mainStarted();
            window.fixture={
              configure:bootApply,
              native:nativeTvPlayback,
              vod:(mode='normal')=>bufferProfile(bootVodBuffer(mode),false).target,
              live:()=>liveBufferProfile().id,
              relay:path=>boundedCheck(path,{},1000),
              isNew:bootNewExit
            };
        """)
        sent=[]
        def serve(route):
            if route.request.url.endswith('/tv'):
                route.fulfill(content_type='text/html; charset=utf-8',body=html)
            elif route.request.url.endswith('/play'):
                sent.append(route.request.post_data_json)
                route.fulfill(json={})
            else:
                route.abort()
        page.route('**/*',serve)
        page.goto('https://test.invalid/tv')
        page.evaluate("window.WhoVisionNative={playVideo:()=>true}")
        for mode,live,vod in [('low','rapido',8),('balanced','equilibrado',18),('high','estavel',30)]:
            for relay in (False,True):
                cfg=dict(buffer_mode=mode,https_relay=relay,android_player='exoplayer' if relay else 'web')
                page.evaluate("p=>fixture.configure({player_config:p,ui_mode:'auto'},false)",cfg)
                self.assertEqual(page.evaluate('[fixture.live(),fixture.vod()]'),[live,vod])
                self.assertEqual(page.evaluate("fixture.native('https://test.invalid/video')"),relay)
                for source in ('xtream','catalog'):
                    page.evaluate('s=>fixture.relay(s+"/play")',source)
                    self.assertEqual(sent[-1]['tv_relay'],relay)
                    self.assertIs(sent[-1]['tv_protected'],True)
        # Default 'balanced' no longer erases the validated advanced local VOD choice.
        page.evaluate("fixture.configure({player_config:{buffer_mode:'balanced'},ui_mode:'auto'},false)")
        self.assertEqual(page.evaluate("fixture.vod('stable')"),30)
        self.assertEqual(page.evaluate("fixture.vod('fast')"),8)
        self.assertFalse(page.evaluate('fixture.isNew(50,{session_started_at:55})'))
        self.assertFalse(page.evaluate('fixture.isNew(60,{last_force_logout_handled_at:60})'))
        self.assertTrue(page.evaluate('fixture.isNew(61,{last_force_logout_handled_at:60})'))
        self.assertFalse(self.errors)

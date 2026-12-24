"""Exercise the shared TV entry through the public routes for the target UAs.

These checks emulate capabilities in a current Chromium. They don't claim
that a device's browser, CSS compositor, codecs or key delivery are identical.
"""
import json
import re
import unittest
from urllib.request import Request, urlopen

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


MATRIX = (
    ('Fire TV AFTM', 'Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LVY48F; wv) Chrome/59.0 Mobile', 4),
    ('Fire TV 4K', 'Mozilla/5.0 (Linux; Android 9; AFTMM) Chrome/101.0', 4),
    ('Samsung Tizen 2.3', 'Mozilla/5.0 (SMART-TV; Linux; Tizen 2.3) AppleWebKit/538.2 SamsungBrowser/1.0', 10009),
    ('Samsung Tizen 6.5', 'Mozilla/5.0 (SMART-TV; Linux; Tizen 6.5) AppleWebKit/537.36 Chrome/85.0', 10009),
    ('LG webOS 2', 'Mozilla/5.0 (Web0S 2.0; Linux/SmartTV) AppleWebKit/538.2 WebAppManager', 461),
    ('LG webOS 6', 'Mozilla/5.0 (Web0S; Linux/SmartTV) Chrome/79.0 WebAppManager', 461),
    ('LG webOS 24', 'Mozilla/5.0 (Web0S; Linux/SmartTV) Chrome/108.0 WebAppManager', 461),
    ('LG webOS 26', 'Mozilla/5.0 (Web0S; Linux/SmartTV) Chrome/132.0 WebAppManager', 461),
    ('Android TV 4.4', 'Mozilla/5.0 (Linux; Android 4.4.4; BRAVIA TV) Chrome/38.0', 4),
    ('Android TV 5.1', 'Mozilla/5.0 (Linux; Android 5.1; Android TV) Chrome/53.0', 4),
    ('Google TV', 'Mozilla/5.0 (Linux; Android 12; Google TV) Chrome/120.0', 4),
    ('Vewd 4', 'Mozilla/5.0 (Linux; SmartTV) Vewd/4.0 Chrome/65.0', 166),
    ('TP Vision / STA', 'Mozilla/5.0 (Linux; TP Vision; Smart TV Alliance/3.0) Chrome/53.0', 166),
    ('Foxxum', 'Mozilla/5.0 (Linux; SmartTV; Foxxum) Chrome/53.0', 166),
    ('HbbTV recente', 'Mozilla/5.0 (HbbTV/2.0.3; SmartTV) Chrome/68.0', 166),
)
EXTREME = (
    'Mozilla/5.0 (Web0S 1.0; Linux/SmartTV) AppleWebKit/537.41 WebAppManager',
    'Mozilla/5.0 (NetCast 2.0; Linux/SmartTV) AppleWebKit/537.4',
    'Mozilla/5.0 (HbbTV/1.1.1; SmartTV) AppleWebKit/537.4',
)


class UniversalTvMatrixTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_unsupported_matrix_points_only_to_the_html_entry(self):
        for ua in EXTREME:
            with self.subTest(ua=ua):
                request=Request(self.origin+'/msx/start.json',headers={'User-Agent':ua})
                with urlopen(request) as response:
                    boot=json.load(response)
                self.assertIn('content:request:interaction:launch@',boot['parameter'])
                self.assertRegex(boot['parameter'],r'/msx/plugin\.html\?v=[a-f0-9]{10}$')
                self.assertEqual(set(boot),{'name','version','parameter'})
                self.assertRegex(server.MSX_CINEMA_ENTRY,r'^/msx/cinema\?v=[a-f0-9]{10}&from=msx$')
                with urlopen(Request(self.origin+server.MSX_CINEMA_ENTRY,headers={'User-Agent':ua})) as response:
                    body=response.read().decode()
                self.assertNotIn('id="catalog"',body)
                self.assertIn('href="/tv?from=msx"',body)
                self.assertNotIn('interaction:home',body)

    def test_html_catalog_remote_back_and_activation_sessions_for_each_target(self):
        token=json.dumps(self.device['token'])
        for name, ua, digit in MATRIX:
            with self.subTest(platform=name):
                page=self.open_page(user_agent=ua)
                try:
                    errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.add_init_script(f'localStorage.setItem("wv_native_token",{token});')
                    page.add_init_script('''
                       window.IntersectionObserver=undefined;window.ResizeObserver=undefined;
                       window.AbortController=undefined;delete HTMLImageElement.prototype.decode;
                       Object.hasOwn=undefined;Array.prototype.at=undefined;
                       String.prototype.replaceAll=undefined;Promise.allSettled=undefined;
                    ''')
                    page.goto(self.origin+'/tv?from=msx')
                    expect(page.locator('body')).to_have_class(re.compile(r'\blayout-modern\b'))
                    self.home(page)
                    expect(page.locator('.homeHero')).to_be_visible()
                    expect(page.locator('#topNav [data-nav=movie]')).to_be_visible()
                    page.locator('#settingsShortcut').click()
                    expect(page.get_by_text('Player e buffer',exact=True)).to_be_visible()
                    page.get_by_text('Player e buffer',exact=True).click()
                    expect(page.locator('#settingsModal')).to_be_visible()
                    page.evaluate('''code=>document.activeElement.dispatchEvent(new KeyboardEvent(
                      'keydown',{key:'Unidentified',keyCode:code,which:code,bubbles:true,cancelable:true}))''',digit)
                    expect(page.locator('#settingsModal')).not_to_be_visible()
                    self.assertEqual(errors,[])
                    self.assertTrue(page.url.endswith('/tv?from=msx'))
                finally:
                    page.close()

    def test_optional_hbbtv_keyset_preserves_other_requested_groups(self):
        import subprocess
        import server
        html=server.ASSETS['msx-tv.html']
        lo=html.index('function wvRequestHostMediaKeys('); hi=html.index('function normalizedRemoteKey(',lo)
        js='(function(){'+html[lo:hi]+"""
          var assert=require('node:assert/strict'), navigator={userAgent:'HbbTV/2.0.3'}, document={};
          var keys={value:2,setValue:function(mask){this.value=mask}},app={privateData:{keyset:keys}};
          var window={oipfObjectFactory:{createApplicationManagerObject:function(){
            return {getOwnerApplication:function(d){assert.equal(d,document);return app}};
          }}};
          wvRequestHostMediaKeys();assert.equal(keys.value,0x32);
          keys.value=2;navigator.userAgent='VIDAA HbbTV/2.0.3';wvRequestHostMediaKeys();assert.equal(keys.value,2);
          navigator.userAgent='HbbTV/2.0.3';delete keys.value;wvRequestHostMediaKeys();assert.equal(keys.value,undefined);
        })();"""
        run=subprocess.run(['node','-e',js],capture_output=True,text=True)
        self.assertEqual(run.returncode,0,run.stderr)

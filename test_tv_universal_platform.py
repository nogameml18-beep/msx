"""Capability floor, native routing and ES5/XHR startup on the real /tv asset."""
import json
import re
import subprocess
import unittest
from urllib.request import Request, urlopen

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


class UniversalTvPlatformTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def response(self, path, ua):
        with urlopen(Request(self.origin + path, headers={'User-Agent': ua})) as r:
            return r.read().decode()

    def test_modern_hosts_do_not_reenter_native_json(self):
        for ua, html in (
            ('LG NetCast/2.0; HbbTV/1.1.1', False),
            ('LG NetCast/3.0; Chrome/53.0', True),
            ('webOS 1.0 LG Smart TV', False),
            ('Web0S; Linux/SmartTV; Chrome/53.0', True),
            ('HbbTV/1.1.1 Bare TV', False),
            ('HbbTV/1.1.1 Tizen 2.3 SmartTV', True),
            ('HbbTV/1.5.1 Foxxum; Chrome/68.0', True),
            ('Vewd/4.0 Chrome/56.0', True),
            ('TP Vision Smart TV Alliance/3.0', True),
            ('Android 4.4; Android TV; Chrome/49.0', True),
            ('Android 5.1; AFTM; Chrome/53.0', True),
            ('Roku; HbbTV/1.1.1', True),
            ('VIDAA; HbbTV/1.1.1', True),
            ('Windows NT; HbbTV/1.1.1', True),
        ):
            with self.subTest(ua=ua):
                start = json.loads(self.response('/msx/start.json', ua))
                native = 'Windows' in ua
                if html and not server.msx_cinema_shell.excluded(ua):
                    self.assertEqual(start['parameter'], 'content:'+self.origin+'/msx/launch.json')
                else:
                    self.assertIn(':interaction:' + ('home' if native else 'launch') + '@', start['parameter'])
                page = self.response('/tv?from=msx', ua)
                if html:
                    self.assertIn('id="topNav"', page)
                    self.assertIn('id="activation"', page)
                else:
                    self.assertNotIn('id="topNav"', page)
                    self.assertIn('href="/tv?from=msx"', page)
                    self.assertNotIn('interaction:home', page)
                    self.assertNotIn('wv_native_token', page)

    def test_minimum_capability_failure_renders_html_help_without_credentials(self):
        page = self.open_page(user_agent='Mozilla/5.0 (Web0S; Linux/SmartTV) Chrome/38.0')
        self.addCleanup(page.close)
        errors, device_requests = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: device_requests.append(request.url)
                if '/api/device/' in request.url else None)
        page.add_init_script('var s=CSS.supports.bind(CSS);CSS.supports=function(k,v){return k==="--wv-tv-probe"?false:s(k,v)};')
        page.goto(self.origin + '/tv?from=msx')
        expect(page.locator('#wvTvLegacyHelp')).to_be_visible()
        expect(page.get_by_role('link',name='Tentar novamente')).to_be_focused()
        self.assertFalse(page.evaluate('window.WvTvLegacy.ready'))
        self.assertEqual(page.evaluate('window.WvTvLegacy.profile.kind'), 'webos')
        self.assertEqual(errors, [])
        self.assertEqual(device_requests, [])

    def test_unsupported_stamped_msx_launch_stays_on_html_without_a_history_loop(self):
        page = self.open_page(user_agent='Mozilla/5.0 (Web0S; Linux/SmartTV) Chrome/38.0')
        self.addCleanup(page.close)
        page.add_init_script('var s=CSS.supports.bind(CSS);CSS.supports=function(k,v){return k==="--wv-tv-probe"?false:s(k,v)};')
        page.goto(self.origin + '/health')
        tv = self.origin + '/tv?from=msx#wv-msx-launch=fixture123'
        page.goto(tv)
        expect(page.locator('#wvTvLegacyHelp')).to_be_visible()
        retry=page.get_by_role('link',name='Tentar novamente')
        expect(retry).to_be_focused()
        self.assertEqual(page.url,tv)
        self.assertIsNone(page.evaluate('sessionStorage.getItem("wv_tv_legacy_native_v1")'))
        expect(retry).to_have_attribute('href','/tv?from=msx#wv-msx-launch=fixture123')

    def test_startup_watchdog_recovers_a_broken_optional_engine(self):
        page = self.open_page(user_agent='Foxxum Chrome/53.0 SmartTV')
        self.addCleanup(page.close)
        path = self.origin + '/tv'
        def fault(route):
            response = route.fetch()
            script = "window.WvTvLegacy.mainStarted();"
            html = response.text()
            self.assertIn(script,html)
            route.fulfill(response=response,body=html.replace(script, "throw Error('fixture startup interruption');",1))
        page.route(path,fault)
        page.goto(path)
        expect(page.locator('#wvTvLegacyHelp')).to_be_visible(timeout=6500)
        expect(page.get_by_role('link',name='Tentar novamente')).to_be_focused()

    def test_polyfills_start_and_render_home_before_browser_specific_media(self):
        page = self.open_page(user_agent='Vewd/4.0 Chrome/53.0 Smart-TV')
        self.addCleanup(page.close)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        token = json.dumps(self.device['token'])
        page.add_init_script(f'localStorage.setItem("wv_native_token",{token});')
        page.add_init_script('''
          window.fetch=window.Promise=window.AbortController=window.CustomEvent=undefined;
          Object.assign=Object.entries=Array.from=undefined;
          Element.prototype.closest=undefined;
          delete Element.prototype.classList;
          Array.prototype.find=Array.prototype.findIndex=Array.prototype.includes=undefined;
          String.prototype.padStart=String.prototype.includes=undefined;
        ''')
        page.goto(self.origin + '/tv?from=msx')
        self.home(page)
        self.assertEqual(page.evaluate('window.WvTvLegacy.profile.kind'), 'vewd')
        self.assertTrue(page.evaluate('window.WvTvLegacy.ready'))
        self.assertTrue(page.evaluate('new CustomEvent("legacy",{detail:7}).detail===7'))
        self.assertTrue(page.evaluate('Array.from(new Map([[1,2]]).keys())[0]===1 && "2".padStart(2,"0")==="02"'))
        self.assertEqual(page.evaluate("fetch('https://example.invalid/external').then(()=>false,()=>true)"), True)
        self.assertEqual(errors, [])

    def test_es5_syntax_in_served_tv_and_native_html(self):
        parser = r"""
          const acorn=require('internal/deps/acorn/acorn/dist/acorn');
          const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
          for(const [asset,code] of rows) for(const m of code.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)) {
            try{acorn.parse(m[1],{ecmaVersion:5});}catch(e){throw Error(asset+': '+e.message)}
          }
        """
        html = [[name, server.ASSETS[name]] for name in ('msx-tv.html','plugin.html')]
        result = subprocess.run(['node','--expose-internals','-e',parser], input=json.dumps(html),
                                capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

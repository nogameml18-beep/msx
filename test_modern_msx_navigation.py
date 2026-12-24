"""MSX navigation keeps a modern host out of the legacy catalogue."""
import json
import re
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import expect

import test_tv_home_profile_cache as fixture


class ModernMsxNavigationTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def plugin(self, ua='Mozilla/5.0 (Linux; Android 9) Chrome/138.0 MSX', failed_probe=False):
        page = self.open_page(user_agent=ua)
        page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');')
        page.route('https://msx.benzac.de/js/tvx-plugin.min.js',lambda route:route.fulfill(
            content_type='application/javascript',body="""
            window.actions=[];
            window.TVXPluginTools={onReady:function(f){f()}};
            window.TVXInteractionPlugin={setupHandler:function(h){window.handler=h},
                init:function(){},executeAction:function(a){window.actions.push(a)}};
            window.requestMsx=function(id){return new Promise(function(done){handler.handleRequest(id,{},done)})};
            """))
        start=page.request.get(self.origin+'/msx/start.json?mode=plugin',headers={'User-Agent':ua}).json()['parameter']
        request, plugin=start.split('@')
        page.goto(plugin)
        if failed_probe:
            page.route(re.compile(r'/msx/cinema\?v=[a-f0-9]{10}&from=msx(?:&|$)'),lambda route:route.fulfill(status=503,body='Temporarily unavailable'))
        return page,request.rsplit(':',1)[-1]

    def test_modern_launch_and_failed_probe_never_return_a_gray_catalog(self):
        page, action=self.plugin(failed_probe=True)
        self.assertEqual(action,'launch')
        result=page.evaluate('requestMsx',action)
        self.assertFalse(result['restore'])
        titles=[item['title'] for item in result['items']]
        self.assertEqual(titles,['Abrir WhoVision'])
        for id in ('home','homeFresh123n1','surprisemovie','fav0'):
            fallback=page.evaluate('requestMsx',id)
            self.assertFalse(fallback['restore'])
            self.assertEqual([item['title'] for item in fallback['items']],titles)
        page.wait_for_load_state('networkidle')
        self.assertEqual(page.evaluate('actions'),[])
        page.unroute(re.compile(r'/msx/cinema\?v=[a-f0-9]{10}&from=msx(?:&|$)'))
        page.evaluate('requestMsx','launchRetry')
        page.wait_for_function("actions.some(a=>a.indexOf('link:')===0)")
        target=page.evaluate("actions.find(a=>a.indexOf('link:')===0).slice(5)")
        self.assertEqual(urlsplit(target).path,'/msx/cinema')
        self.assertRegex(target,r'\?v=[a-f0-9]{10}&from=msx')
        self.assertIn('#wv-msx-launch=',target)
        page.close()

    def test_modern_tv_missing_or_revoked_registration_stays_in_html(self):
        for revoked in (False,True):
            with self.subTest(revoked=revoked):
                page=self.open_page(user_agent='Mozilla/5.0 (Linux; Android 9) Chrome/138.0 MSX')
                page.goto(self.origin+'/health')
                if revoked:
                    page.evaluate("localStorage.setItem('wv_native_token','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA')")
                page.goto(self.origin+'/tv?from=msx')
                expect(page.locator('#activation')).to_be_visible()
                expect(page.locator('#wvEntryDiagnostic')).to_contain_text(re.compile('MSX|Media Station X'))
                self.assertEqual(urlsplit(page.url).path,'/tv')
                page.close()

    def test_explicit_windows_legacy_menu_is_unchanged(self):
        page, action=self.plugin('Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0 MSX')
        self.assertEqual(action,'home')
        result=page.evaluate('requestMsx',action)
        self.assertIn('Início',result['headline'])
        self.assertNotEqual([item.get('title') for item in result.get('items',[])],['Abrir WhoVision'])
        self.assertEqual(page.evaluate('actions'),[])
        page.close()

"""Exercise the actual start document, Cinema HTML, registration and local catalog."""
import json
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


class ClassicCinemaTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def launch(self, ua='Mozilla/5.0 (Linux; Android 9; AFTSS; wv) Chrome/138.0'):
        page = self.open_page(user_agent=ua)
        start = page.request.get(self.origin+'/msx/start.json').json()
        self.assertEqual(start['parameter'], 'content:'+self.origin+'/msx/launch.json')
        response = page.request.get(start['parameter'][len('content:'):])
        self.assertIn('no-store', response.headers['cache-control'])
        self.assertEqual(response.headers['access-control-allow-origin'], '*')
        content = response.json()
        self.assertEqual(content['action'], 'link:'+self.origin+server.MSX_CLASSIC_ENTRY)
        self.assertEqual(content['items'][0]['action'], content['action'])
        self.assertFalse(content['cache'])
        self.target = content['action'][len('link:'):]
        self.paths = []
        page.on('request', lambda r: self.paths.append(urlsplit(r.url).path))
        page.route('**/msx/plugin.html*', lambda r: r.abort())
        page.route('**/tvx-plugin*', lambda r: r.abort())
        return page

    def test_first_launch_registers_once_and_reopens_same_session(self):
        page = self.launch()
        for attempt in range(2):
            with page.expect_response('**/api/device/status*') as status:
                page.goto(self.target)
            self.assertEqual(status.value.status, 200)
            expect(page.locator('#activation')).to_be_visible()
            current = page.evaluate("localStorage.getItem('wv_native_token')")
            self.assertTrue(current)
            if not attempt:
                token = current
            self.assertEqual(current, token)
            self.assertEqual(self.paths.count('/api/device/register'), 1)
            self.assertNotIn('/msx/plugin.html', self.paths)
        self.assertFalse(any('tvx-plugin' in path for path in self.paths))

    def test_existing_device_opens_home_without_plugin_or_registration(self):
        page = self.launch()
        page.add_init_script("localStorage.setItem('wv_native_token',"+
                             json.dumps(self.device['token'])+");")
        page.goto(self.target)
        expect(page.locator('.homeHero h1')).to_be_visible(timeout=10000)
        expect(page.locator('#catalog')).to_be_visible()
        self.assertIn('/api/device/status', self.paths)
        self.assertNotIn('/api/device/register', self.paths)
        self.assertNotIn('/msx/plugin.html', self.paths)
        self.assertFalse(any('tvx-plugin' in path for path in self.paths))
        build = page.locator('meta[name="wv-build"]').get_attribute('content')
        self.assertEqual(build, page.request.get(self.origin+'/api/build?classic=1').json()['cinema'])
        self.assertEqual(server.MSX_CINEMA_BUILD, page.request.get(self.origin+'/api/build').json()['cinema'])
        self.assertNotEqual(build, server.MSX_CINEMA_BUILD)

    def test_blocked_session_never_enters_catalog_or_registers_again(self):
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?', (self.device['code'],))
        page = self.launch('SMART-TV Tizen MSX')
        page.add_init_script("sessionStorage.setItem('wv_native_token',"+
                             json.dumps(self.device['token'])+");")
        with page.expect_response('**/api/device/status*') as status:
            page.goto(self.target)
        self.assertEqual(status.value.json()['status'], 'blocked')
        expect(page.locator('#activation')).to_be_visible()
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertNotIn('/api/device/register', self.paths)

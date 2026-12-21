"""Run the real browser entry flow against a real queued local catalog job."""
import json
import unittest

from playwright.sync_api import expect

import server
import test_catalog_api
import test_tv_home_profile_cache as fixture


class SyncEntryIntegrationTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def test_old_catalog_stays_out_of_ui_while_new_revision_is_queued(self):
        catalog = server.CATALOG_V3
        catalog.complete_xtream = True  # match the production boot, including managed legacy Xtream upgrades
        catalog.opener = test_catalog_api.fake_open
        first_revision = self.revision
        device = self.device['code']
        catalog.enqueue(device, 'https://example.invalid/catalog-b.m3u')
        for route in ('/tv', '/msx/cinema'):
            with self.subTest(route=route):
                if route == '/msx/cinema':
                    # Start a second revision so both actual entry points have
                    # the opportunity to exercise the queued state.
                    first_revision = catalog.android_playlist_snapshot(device)[3]
                    catalog.enqueue(device, 'https://example.invalid/catalog-c.m3u')
                page = self.open_page()
                profile = 'wv_profiles_v1:' + device
                old_snapshot = 'wv_home_snapshot_v1:' + device + ':' + first_revision
                seed = {'wv_native_token': self.device['token'],
                        'wv_device_token': self.device['token'],
                        profile: json.dumps({'selected': 'principal', 'profiles': [
                            {'id': 'principal', 'name': 'Perfil preservado', 'avatar': 0}]}),
                        old_snapshot: '{}'}
                page.add_init_script('Object.entries('+json.dumps(seed)+
                                     ').forEach(function(p){localStorage.setItem(p[0],p[1])})')
                page.goto(self.origin + route)
                expect(page.get_by_role('heading', name='Sincronizando lista')).to_be_visible()
                expect(page.locator('.homeHero')).to_have_count(0)
                self.assertEqual(catalog.android_playlist_snapshot(device)[3], first_revision)
                self.assertTrue(catalog.process_one())
                expect(page.get_by_role('heading', name='Sincronizando lista')).to_be_hidden()
                expect(page.locator('#activation')).to_be_hidden()
                self.assertNotEqual(catalog.android_playlist_snapshot(device)[3], first_revision)
                self.assertIn('Perfil preservado', page.evaluate('(k)=>localStorage.getItem(k)', profile))
                page.close()

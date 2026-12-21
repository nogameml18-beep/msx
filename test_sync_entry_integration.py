"""Run the real browser entry flow against a real queued local catalog job."""
import json
import time
import unittest

from playwright.sync_api import expect

import server
import test_catalog_api
import test_tv_home_profile_cache as fixture


class SyncEntryIntegrationTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page

    def test_verified_catalog_opens_while_new_revision_is_queued(self):
        catalog = server.CATALOG_V3
        catalog.complete_xtream = True  # match the production boot, including managed legacy Xtream upgrades
        catalog.opener = test_catalog_api.fake_open
        device = self.device['code']
        catalog.enqueue(device, 'https://example.invalid/catalog-a.m3u')
        self.assertTrue(catalog.process_one())
        first_revision = catalog.android_playlist_snapshot(device)[3]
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
                expect(page.locator('#catalog')).to_be_visible()
                expect(page.locator('#wvPlaylistRefreshToast')).to_contain_text('Catálogo anterior em uso')
                expect(page.get_by_role('heading', name='Sincronizando lista')).to_be_hidden()
                expect(page.locator('#activation')).to_be_hidden()
                self.assertEqual(catalog.android_playlist_snapshot(device)[3], first_revision)
                self.assertTrue(catalog.process_one())
                page.reload()
                expect(page.locator('#catalog')).to_be_visible()
                self.assertNotEqual(catalog.android_playlist_snapshot(device)[3], first_revision)
                self.assertIn('Perfil preservado', page.evaluate('(k)=>localStorage.getItem(k)', profile))
                page.close()

    def test_cold_active_named_list_shows_429_then_enters_without_retry(self):
        catalog=server.CATALOG_V3
        catalog.complete_xtream=True
        catalog.opener=test_catalog_api.fake_open
        code=self.device['code']
        catalog.remove_playlist(code,code)
        job=catalog.add_playlist(code,'Lista após exclusão','https://example.invalid/new.m3u',apply=False)
        with catalog.store.connect() as db:
            db.execute("UPDATE import_jobs SET state='running' WHERE id=?",(job['id'],))
            db.execute('INSERT INTO catalog_import_wait VALUES (?,?)',(job['id'],time.time()+35))
        pages=[]
        for route,ua in (('/tv','Mozilla/5.0 Android Mobile Chrome/120.0'),
                         ('/msx/cinema','SMART-TV Tizen MSX')):
            page=self.open_page(user_agent=ua)
            seed={'wv_native_token':self.device['token'],'wv_device_token':self.device['token']}
            page.add_init_script('Object.entries('+json.dumps(seed)+
                                 ').forEach(function(p){localStorage.setItem(p[0],p[1])})')
            page.goto(self.origin+route)
            overlay=page.get_by_role('dialog',name='Sincronizando lista')
            expect(overlay.get_by_role('status')).to_contain_text('429')
            expect(overlay.get_by_role('status')).to_contain_text('s')
            expect(page.locator('#wvLinkedRecovery')).to_be_hidden()
            pages.append((page,overlay))
        with catalog.store.connect() as db:
            db.execute("UPDATE import_jobs SET state='queued' WHERE id=?",(job['id'],))
            db.execute('DELETE FROM catalog_import_wait WHERE job=?',(job['id'],))
        self.assertTrue(catalog.process_one())
        for page,overlay in pages:
            expect(overlay).to_be_hidden()
            expect(page.locator('#wvLinkedRecovery')).to_be_hidden()
            expect(page.locator('#catalog')).to_be_visible()
            expect(page.locator('#activation')).to_be_hidden()

    def seed_quota_page(self, route):
        device = self.device['code']
        android = route == '/tv'
        page = self.open_page(user_agent='Mozilla/5.0 Android Mobile Chrome/120.0' if android
                              else 'SMART-TV Tizen MSX')
        profile = 'wv_profiles_v1:' + device
        key = 'wv_device_token' if android else 'wv_native_token'
        active_snapshot = 'wv_home_snapshot_v1:' + device + ':' + self.revision
        old_snapshot = 'wv_home_snapshot_v1:' + device + ':stale'
        seed = {key: self.device['token'], old_snapshot: '{}', active_snapshot: '{}',
                profile: json.dumps({'selected': 'principal', 'profiles': [
                    {'id': 'principal', 'name': 'Perfil preservado', 'avatar': 0}]}),
                'wv_cloud_outbox:preserve': 'outbox', 'wv_android_mac_v1': '06:D5:D4:BB:50:70'}
        page.add_init_script('''
            Object.entries(''' + json.dumps(seed) + ''').forEach(([k,v])=>localStorage.setItem(k,v));
            const store = Storage.prototype.setItem;
            Storage.prototype.setItem = function(k,v) {
                if (this === localStorage && k === 'quota-test' &&
                    this.getItem(''' + json.dumps(old_snapshot) + ''') !== null)
                    throw new DOMException('Quota is full','QuotaExceededError');
                return store.call(this,k,v);
            };''' + ('''
            window.WhoVisionNative = {getDeviceMac(){return '06:D5:D4:BB:50:70'},
                                       getPlatform(){return 'android_mobile'}};
            ''' if android else ''))
        return page, key, profile, old_snapshot, active_snapshot

    def storage_status(self, page, revision, error_code='storage'):
        page.route('**/api/device/sync/start*',
                   lambda r: r.fulfill(json={'managed': True, 'state': 'error', 'error_code': error_code,
                                             'sync_id': 'failed-new-job', 'sync_revision': 'failed-revision',
                                             'fallback_revision': revision,
                                             'fallback_counts': {'live': 3, 'movies': 25,
                                                                 'series': 4, 'categories': 7},
                                             'retry_after_seconds': 30,
                                             'error_message': 'Servidor sem espaço'}))

    def test_storage_failure_back_restores_authorized_catalog_for_msx_and_android(self):
        server.CATALOG_V3.complete_xtream = True
        for route, code in (('/tv', 'storage'), ('/msx/cinema', 'catalog_capacity')):
            with self.subTest(route=route, code=code):
                page, key, profile, old_snapshot, active_snapshot = self.seed_quota_page(route)
                self.storage_status(page, self.revision, code)
                page.goto(self.origin + route)
                dialog = page.get_by_role('dialog', name='Sincronizando lista')
                expect(dialog.get_by_role('status')).to_contain_text('A lista anterior continua disponível')
                expect(dialog.get_by_role('status')).to_contain_text(
                    'Não houve espaço' if code == 'storage' else 'excedeu o limite de sincronização')
                expect(dialog.locator('.wvCatalogSyncCount strong').first).to_have_text('3')
                expect(dialog.get_by_role('button', name='Tentar novamente')).to_be_disabled()
                expect(page.locator('#activation')).to_be_hidden()
                dialog.get_by_role('button', name='Voltar').click()
                expect(dialog).to_be_hidden()
                expect(page.locator('#catalog')).to_be_visible()
                expect(page.locator('#activation')).to_be_hidden()
                self.assertEqual(page.evaluate('(k)=>localStorage.getItem(k)', key), self.device['token'])
                self.assertIn('Perfil preservado', page.evaluate('(k)=>localStorage.getItem(k)', profile))
                # A quota error only removes the allowlisted catalog snapshot.
                self.assertTrue(page.evaluate("wvStorageSave('local','quota-test','value')"))
                self.assertIsNone(page.evaluate('(k)=>localStorage.getItem(k)', old_snapshot))
                self.assertIsNotNone(page.evaluate('(k)=>localStorage.getItem(k)', active_snapshot))
                self.assertEqual(page.evaluate("localStorage.getItem('wv_cloud_outbox:preserve')"), 'outbox')
                self.assertEqual(page.evaluate("localStorage.getItem('wv_android_mac_v1')"), '06:D5:D4:BB:50:70')
                self.assertEqual(page.evaluate('(k)=>localStorage.getItem(k)', key), self.device['token'])
                self.assertIn('Perfil preservado', page.evaluate('(k)=>localStorage.getItem(k)', profile))
                page.close()

    def test_bad_fallback_does_not_release_catalog_or_open_provider_form(self):
        server.CATALOG_V3.complete_xtream = True
        page, key, _, _, _ = self.seed_quota_page('/tv')
        self.storage_status(page, 'different-revision')
        page.goto(self.origin + '/tv')
        dialog = page.get_by_role('dialog', name='Sincronizando lista')
        dialog.get_by_role('button', name='Voltar').click()
        expect(dialog).to_be_hidden()
        expect(page.locator('#wvLinkedRecovery')).to_be_visible()
        expect(page.locator('#activation')).to_be_hidden()
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertEqual(page.evaluate('(k)=>localStorage.getItem(k)', key), self.device['token'])

    def test_snapshot_does_not_bypass_license_denial_while_overlay_is_open(self):
        server.CATALOG_V3.complete_xtream = True
        for status in ('blocked', 'expired'):
            with self.subTest(status=status):
                with server.connect() as db:
                    db.execute('UPDATE devices SET blocked=0,expires=? WHERE code=?',
                               (int(time.time())+86400, self.device['code']))
                page, _, _, _, _ = self.seed_quota_page('/msx/cinema')
                self.storage_status(page, self.revision)
                page.goto(self.origin + '/msx/cinema')
                dialog = page.get_by_role('dialog', name='Sincronizando lista')
                expect(dialog).to_be_visible()
                with server.connect() as db:
                    if status == 'blocked':
                        db.execute('UPDATE devices SET blocked=1 WHERE code=?', (self.device['code'],))
                    else:
                        db.execute('UPDATE devices SET expires=0 WHERE code=?', (self.device['code'],))
                dialog.get_by_role('button', name='Voltar').click()
                expect(dialog).to_be_hidden()
                expect(page.locator('#catalog')).to_be_hidden()
                expect(page.locator('#activation')).to_be_visible()
                page.close()

"""Integration tests for server activation identity and published revisions."""
import unittest
from urllib.parse import quote

import server
import test_android_cloud_backend


class ActivationDataTests(unittest.TestCase):
    setUp = test_android_cloud_backend.AndroidCloudBackendTests.setUp
    tearDown = test_android_cloud_backend.AndroidCloudBackendTests.tearDown
    post = test_android_cloud_backend.AndroidCloudBackendTests.post
    get = test_android_cloud_backend.AndroidCloudBackendTests.get
    admin = test_android_cloud_backend.AndroidCloudBackendTests.admin
    register = test_android_cloud_backend.AndroidCloudBackendTests.register
    bootstrap = test_android_cloud_backend.AndroidCloudBackendTests.bootstrap
    activate = test_android_cloud_backend.AndroidCloudBackendTests.activate

    def status(self, device):
        status, body, _ = self.post('/api/device/status', {'token':device['token'],'entry_diagnostics':True})
        self.assertEqual(status, 200)
        return body

    def test_normalized_activation_and_revision(self):
        device = self.register()
        cookie = self.admin()
        waiting = self.status(device)
        self.assertEqual(waiting['pairing_state'], 'awaiting_claim')
        self.assertRegex(waiting['pairing_pin'], r'^\d{8}$')
        for style in (device['mac'].lower().replace(':','-'),
                      device['mac'].lower().replace(':',' '),
                      device['mac'].lower().replace(':','')):
            status, body, _ = self.post('/api/admin/update', dict(code=style, action='activate', days=30,
                category='monthly', name='Normalization',
                m3u_url='https://example.invalid/catalog'), cookie)
            self.assertEqual(status, 200, body)
            current = self.status(device)
            self.assertEqual(current['mac'], device['mac'])
            self.assertTrue(current['activation_ready'])
            self.assertEqual(current['catalog_state'], 'ready')
            self.assertGreater(current['device_revision'], waiting['device_revision'])
            waiting = current
        path = '/api/device/bootstrap?platform=msx_generic&_ts=12345&_n=17&mac='+quote(device['mac'].replace(':',' '))
        status, body, _ = self.get(path, {'Authorization':'Bearer '+device['token']})
        self.assertEqual(status, 200, body)
        self.assertEqual(body['device_revision'], waiting['device_revision'])

    def test_detached_status_is_not_an_automatic_login(self):
        device = self.register()
        cookie = self.admin()
        self.activate(device, cookie)
        active = self.status(device)
        self.assertTrue(active['activation_ready'])
        status, _, _ = self.post('/api/device/playlists/detach', {'token':device['token']})
        self.assertEqual(status, 200)
        current = self.status(device)
        self.assertFalse(current['activation_ready'])
        self.assertEqual(current['status'], 'active')
        self.assertEqual(current['catalog_state'], 'detached')
        self.assertEqual(current['mac'], device['mac'])
        self.assertRegex(current['pairing_pin'], r'^\d{8}$')
        self.assertGreater(current['device_revision'], active['device_revision'])

    def test_claimed_pending_trial_and_monthly_use_the_same_identity(self):
        device = self.register()
        admin = self.admin()
        code = device['mac'].lower().replace(':','-')
        previous = self.status(device)
        status, group, _ = self.post('/api/admin/subresellers', {
            'name':'Activation fixture','email':'activation@example.invalid',
            'password':'fixture-activation-pass','monthly':True}, admin)
        self.assertEqual(status,201)
        status, _, reseller = self.post('/api/admin/login', {
            'email':'activation@example.invalid','password':'fixture-activation-pass'})
        self.assertEqual(status,200)
        reseller = reseller.split(';')[0]
        self.assertEqual(self.post('/api/admin/reseller-provider', {
            'action':'add','group_id':group['group_id'],'url':'https://example.invalid'}, reseller)[0],200)
        status, _, _ = self.post('/api/admin/clients', {
            'action':'claim','code':code,'pin':previous['pairing_pin'],'name':'TV fixture'}, reseller)
        self.assertEqual(status,200)
        claimed = self.status(device)
        self.assertEqual(claimed['pairing_state'],'awaiting_activation')
        self.assertNotIn('pairing_pin',claimed)
        self.assertFalse(claimed['activation_ready'])
        self.assertGreater(claimed['device_revision'],previous['device_revision'])
        status, _, _ = self.post('/api/admin/trial', {
            'code':code,'name':'TV fixture','request_id':'global-activation-trial-1'}, reseller)
        self.assertEqual(status,200)
        trial = self.status(device)
        self.assertTrue(trial['activation_ready'])
        self.assertEqual(trial['catalog_state'],'waiting')
        self.assertGreater(trial['device_revision'],claimed['device_revision'])
        status, body, _ = self.post('/api/admin/monthly', {
            'action':'activate','code':code,'request_id':'global-activation-monthly-1',
            'm3u_url':'https://example.invalid/catalog'}, reseller)
        self.assertEqual(status,200,body)
        monthly = self.status(device)
        self.assertEqual(monthly['catalog_state'],'ready')
        self.assertTrue(monthly['activation_ready'])
        self.assertGreater(monthly['device_revision'],trial['device_revision'])
        self.assertEqual(monthly['mac'],device['mac'])

    def test_operator_can_address_an_existing_native_alias(self):
        device = self.register()
        cookie = self.admin()
        self.activate(device, cookie)
        alias = '6A:23:45:67:89:10'
        self.assertTrue(self.bootstrap(device, alias)[1]['native_mac_registered'])
        status, body, _ = self.post('/api/admin/devices/'+quote(alias.lower().replace(':','-'))+'/config',
                                   {'ui_mode':'performance'}, cookie)
        self.assertEqual(status, 200, body)
        self.assertEqual(body['code'],device['code'])
        self.assertEqual(self.bootstrap(device)[1]['ui_mode'],'performance')

    def test_failed_catalog_does_not_deactivate_a_trial(self):
        device = self.register()
        admin = self.admin()
        self.assertEqual(self.post('/api/admin/trial', {'code':device['mac'],
            'name':'Trial no initial catalog','request_id':'global-failed-catalog-1'}, admin)[0],200)
        self.assertEqual(self.status(device)['catalog_state'],'waiting')
        job = self.post('/api/admin/catalog/import', {
            'code':device['mac'],'url':'https://example.invalid/bad'}, admin)
        self.assertEqual(job[0],202)
        self.assertEqual(self.status(device)['catalog_state'],'loading')
        self.assertTrue(server.CATALOG_V3.process_one())
        failed = self.status(device)
        self.assertEqual(failed['catalog_state'],'failed')
        self.assertTrue(failed['activation_ready'])
        self.assertEqual(failed['status'],'active')

    def test_activation_status_during_catalog_write(self):
        """An import must not take a media write lock on the status path."""
        import time
        device=self.register()
        self.activate(device,self.admin())
        with server.CATALOG_V3.store.connect() as media:
            media.execute('BEGIN IMMEDIATE')
            try:
                start=time.monotonic()
                result=self.status(device)
            finally:
                media.rollback()
        self.assertLess(time.monotonic()-start,2)
        self.assertEqual((result['status'],result['catalog_state']),('active','ready'))

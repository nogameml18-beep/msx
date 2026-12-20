"""Android recovery is an opt-in bearer rotation, never MAC authentication."""
from concurrent.futures import ThreadPoolExecutor
import time
import unittest
from unittest.mock import patch

import server
import test_catalog_api as fixture

PATH = '/api/android/device/recovery'
NATIVE_MAC = '3e:05:d0:44:90:21'
OTHER_MAC = '06:bf:30:1a:b0:f2'


class AndroidRecoveryTests(unittest.TestCase):
    # Reuse isolated HTTP/SQLite/fixture setup, not the existing test cases.
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post

    def device(self, *, active=True):
        status, result, _ = self.post('/api/device/register', {})
        self.assertEqual(status, 200)
        if active:
            status, body, cookie = self.post('/api/admin/login',
                {'email': 'admin@example.invalid', 'password': server.PASSWORD})
            self.assertEqual(status, 200, body)
            status, body, _ = self.post('/api/admin/update',
                {'action': 'activate', 'code': result['code'], 'name': 'Fixture Android', 'days': 30,
                 'm3u_url': 'https://example.invalid/activation.m3u'}, cookie.split(';', 1)[0])
            self.assertEqual(status, 200, body)
        return result

    def prepare(self, device, mac=NATIVE_MAC):
        return self.post(PATH, {'action': 'prepare', 'token': device['token'], 'native_mac': mac})[:2]

    def restore(self, code, mac=NATIVE_MAC):
        return self.post(PATH, {'action': 'restore', 'native_mac': mac, 'recovery_code': code})[:2]

    def recovery(self, device):
        status, body = self.prepare(device)
        self.assertEqual(status, 200, body)
        self.assertEqual(set(body), {'recovery_code', 'expires_at'})
        self.assertRegex(body['recovery_code'], r'^(?:[A-Z2-7]{4}-){3}[A-Z2-7]{4}$')
        self.assertTrue(29 * 86400 < body['expires_at'] - time.time() <= 30 * 86400)
        return body['recovery_code']

    def test_single_use_same_device_catalog_and_license_no_rebilling(self):
        device = self.device()
        status, old, _ = self.post('/api/device/status', {'token': device['token']})
        self.assertEqual(status, 200)
        selected = server.CATALOG_V3.selected_owner(device['code'])
        with server.connect() as db:
            billing = [tuple(x) for x in db.execute('SELECT * FROM billing_device_usage')]
        code = self.recovery(device)
        # A restart/idempotent migration must preserve the outstanding code,
        # but neither secret nor device identifier is stored in plaintext.
        server.init()
        with server.connect() as db:
            verification = db.execute('SELECT recovery_hash FROM android_device_recovery').fetchone()[0]
        self.assertRegex(verification, r'^[0-9a-f]{64}$')
        self.assertNotIn(code.replace('-', '').lower(), verification)
        self.assertNotIn(NATIVE_MAC, verification)
        status, recovered = self.restore(code.lower().replace('-', ' '), NATIVE_MAC.upper())
        self.assertEqual(status, 200, recovered)
        self.assertEqual(set(recovered), {'token', 'mac', 'code'})
        self.assertEqual((recovered['mac'], recovered['code']), (NATIVE_MAC.upper(), device['code']))
        self.assertNotEqual(recovered['token'], device['token'])
        self.assertEqual(self.post('/api/device/status', {'token': device['token']})[0], 401)
        self.assertEqual(self.restore(code)[0], 401)
        data = {'token': recovered['token']}
        self.assertEqual(self.post('/api/device/status', data)[:2], (200, old))
        self.assertEqual(self.post('/api/device/catalog/summary', data)[0], 200)
        self.assertEqual(server.CATALOG_V3.selected_owner(device['code']), selected)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0], 1)
            self.assertEqual([tuple(x) for x in db.execute('SELECT * FROM billing_device_usage')], billing)

    def test_wrong_mac_wrong_code_no_token_and_unlicensed_device(self):
        device = self.device()
        pending = self.device(active=False)
        self.assertEqual(self.prepare(pending)[0], 401)
        self.assertEqual(self.post(PATH, {'action': 'prepare', 'native_mac': NATIVE_MAC})[0], 400)
        self.assertEqual(self.post(PATH, {'action': 'restore', 'native_mac': NATIVE_MAC})[0], 400)
        self.assertEqual(self.prepare(device, '01:11:aa:33:44:55')[0], 400)
        self.assertEqual(self.prepare(device, '00:11:aa:33:44:55')[0], 400)
        self.assertEqual(self.prepare(device, '02:00:00:00:00:00')[0], 400)
        valid = self.recovery(device)
        fake = ('A' if valid[0] != 'A' else 'B') + valid[1:]
        self.assertEqual(self.restore(valid, OTHER_MAC), self.restore(fake))
        self.assertEqual(self.restore(fake)[0], 401)
        self.assertEqual(self.restore(valid)[0], 200)

    def test_reissue_expiry_and_replay_race(self):
        device = self.device()
        first = self.recovery(device)
        latest = self.recovery(device)
        self.assertNotEqual(first, latest)
        self.assertEqual(self.restore(first)[0], 401)
        real_time = time.time()
        with patch.object(server.time, 'time', return_value=real_time + 31 * 86400):
            # Keep the service active so expiration alone decides this restore.
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',
                           (int(real_time) + 60*86400, device['code']))
            self.assertEqual(self.restore(latest)[0], 401)
        fresh = self.recovery(device)
        with ThreadPoolExecutor(max_workers=2) as workers:
            statuses = list(workers.map(lambda _: self.restore(fresh)[0], range(2)))
        self.assertCountEqual(statuses, [200, 401])

    def test_revocation_financial_or_admin_block_prevents_restore(self):
        device = self.device()
        for set_state, clear_state in (
            ('blocked=1', 'blocked=0'), ('force_logout_at=99', 'force_logout_at=NULL'),
            ('expires=0', 'expires=4070908800')
        ):
            good = self.recovery(device)
            with server.connect() as db:
                db.execute(f'UPDATE devices SET {set_state} WHERE code=?', (device['code'],))
            self.assertEqual(self.restore(good)[0], 401)
            with server.connect() as db:
                db.execute(f'UPDATE devices SET {clear_state} WHERE code=?', (device['code'],))
        good = self.recovery(device)
        with patch.object(server.credits, 'device_financial_blocked', return_value=True):
            self.assertEqual(self.restore(good)[0], 401)
            self.assertEqual(self.prepare(device)[0], 401)
        self.assertEqual(self.post('/api/device/status', {'token': device['token']})[0], 200)

    def test_restore_rate_limit_and_no_changes_to_standard_pairing(self):
        initial = self.device(active=False)
        response = self.post('/api/device/status', {'token': initial['token']})[1]
        self.assertRegex(response['pairing_pin'], r'^\d{8}$')
        self.assertEqual(response['status'], 'pending')
        self.assertEqual(self.post('/api/device/status', {'mac': initial['mac']})[0], 401)
        self.assertEqual(self.post('/api/device/status', {'native_mac': NATIVE_MAC})[0], 401)
        trusted = self.device()
        valid = self.recovery(trusted)
        fake = ('A' if valid[0] != 'A' else 'B') + valid[1:]
        statuses = [self.restore(fake)[0] for _ in range(12)]
        self.assertIn(429, statuses)
        self.assertEqual(self.restore(valid)[0], 429)
        self.assertEqual(self.post('/api/device/status', {'token': trusted['token']})[0], 200)

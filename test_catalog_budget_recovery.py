"""Volume-aware catalogue budgets and non-latching storage retries."""
import contextlib
import io
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from catalog_jobs import CatalogJobs, CatalogStoragePressure
from playlist_sync_http import catalog_sync
from test_catalog_storage_pressure import M3U

MB = 1_000_000


class CatalogBudgetTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        self.jobs = CatalogJobs(self.path / 'catalog-v3.sqlite3')

    def volume(self, total, free):
        return shutil._ntuple_diskusage(total * MB, (total - free) * MB, free * MB)

    def railway(self, **extra):
        return patch.dict(os.environ, {
            'RAILWAY_SERVICE_ID': 'fixture',
            'RAILWAY_VOLUME_MOUNT_PATH': str(self.path),
            **extra,
        }, clear=True)

    def test_hosted_default_scales_only_on_verified_catalog_mount(self):
        with self.railway():
            self.assertEqual(self.jobs._catalog_budget(self.volume(500, 100)), 400 * MB)
            self.assertEqual(self.jobs._catalog_budget(self.volume(5000, 4400)), 2000 * MB)
        with self.railway(RAILWAY_VOLUME_MOUNT_PATH=str(self.path / 'other')):
            self.assertEqual(self.jobs._catalog_budget(self.volume(5000, 4400)), 400 * MB)

    def test_config_is_validated_and_disk_reserve_cannot_be_bypassed(self):
        for raw in ('-1', 'bad', '0', '9999999999999'):
            with self.subTest(raw=raw), self.railway(WV_CATALOG_DISK_MB=raw):
                self.assertEqual(self.jobs._catalog_budget(self.volume(5000, 4400)), 2000 * MB)
        with self.railway(WV_CATALOG_DISK_MB='2500'), patch('catalog_jobs.shutil.disk_usage', return_value=self.volume(5000, 50)):
            self.assertEqual(self.jobs._catalog_budget(self.volume(5000, 50)), 2500 * MB)
            with self.assertRaises(CatalogStoragePressure) as error:
                self.jobs.check_space()
            self.assertEqual(error.exception.cause, 'volume_reserve')

    def test_preflight_reuses_sqlite_free_pages_under_explicit_budget(self):
        with self.jobs.store.connect() as db:
            db.execute('CREATE TABLE discarded_fixture(payload)')
            db.execute('INSERT INTO discarded_fixture VALUES (zeroblob(12000000))')
            db.commit()
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            db.execute('DROP TABLE discarded_fixture')
            db.commit()
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        self.assertGreater(Path(self.jobs.store.path).stat().st_size, 8 * MB)
        with self.railway(WV_CATALOG_DISK_MB='8'):
            self.jobs.check_space()
        # A real allocated payload, even inside an uncommitted publication,
        # is included; the guard must not count only the last on-disk size.
        with self.railway(WV_CATALOG_DISK_MB='8'), self.jobs.store.connect() as db:
            with self.assertRaises(CatalogStoragePressure):
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE candidate_fixture(payload)')
                db.execute('INSERT INTO candidate_fixture VALUES (zeroblob(9000000))')
                try:
                    self.jobs.check_space(db=db)
                finally:
                    db.rollback()

    def test_preflight_reclaims_only_unreachable_xtream_snapshots(self):
        with self.jobs.store.connect() as db:
            db.execute("INSERT INTO direct_playlists VALUES ('owner','active','sealed')")
            db.executemany('INSERT INTO xtream_sync_pages VALUES (?,?,?,?,?)',
                           [('owner','active','get_vod_streams','[]',b'[]'),
                            ('owner','old','get_vod_streams','[]',b'[]'),
                            ('deleted','old','get_vod_streams','[]',b'[]')])
        self.jobs.check_space_before_import()
        with self.jobs.store.connect() as db:
            self.assertEqual([tuple(r) for r in db.execute('SELECT owner,revision FROM xtream_sync_pages')],
                             [('owner','active')])

    def test_measured_resize_unlocks_exhausted_explicit_retry_not_provider_wait(self):
        active = self.jobs.store.import_stream('owner', io.BytesIO(M3U))['version']
        job = self.jobs.enqueue('owner', 'https://lists.example/library.m3u')['id']
        now = int(time.time())
        with self.jobs.store.connect() as db:
            db.execute("UPDATE import_jobs SET state='failed' WHERE id=?", (job,))
            db.execute('INSERT INTO catalog_import_errors(job,code) VALUES (?,?)', (job, 'storage'))
            db.execute("INSERT INTO catalog_import_retry(job,source,expected_revision,expires,not_before,mode) VALUES (?,?,?,?,?,?)",
                       (job, self.jobs.vault.seal('https://lists.example/library.m3u', 'retry:owner:' + job),
                        active, now + 1200, now + 900, 'm3u'))
            db.execute('INSERT INTO catalog_storage_backoff VALUES (?,?,?)', (job, 3, now + 900))
            db.execute('INSERT INTO catalog_storage_check VALUES (?,?,?,?,?)',
                       (job, 500 * MB, 400 * MB, 400 * MB, 50 * MB))
        with self.railway(), patch('catalog_jobs.shutil.disk_usage', return_value=self.volume(500, 50)):
            with self.jobs.store.connect() as db:
                self.assertIsNone(self.jobs._retry_target(db, 'owner', job, active))
        with self.railway(), patch('catalog_jobs.shutil.disk_usage', return_value=self.volume(5000, 4400)):
            with self.jobs.store.connect() as db:
                db.execute('INSERT INTO catalog_import_wait VALUES (?,?)', (job, now + 30))
                self.assertIsNone(self.jobs._retry_target(db, 'owner', job, active))
                db.execute('DELETE FROM catalog_import_wait WHERE job=?', (job,))
                self.assertIsNotNone(self.jobs._retry_target(db, 'owner', job, active))
            self.assertFalse(self.jobs.can_refresh_recovered_storage('owner',job,active))
            with self.jobs.store.connect() as db:
                db.execute('INSERT INTO catalog_import_refresh VALUES (?,?)',(job,active))
            self.assertTrue(self.jobs.can_refresh_recovered_storage('owner',job,active))
            self.assertFalse(self.jobs.can_refresh_recovered_storage('owner',job,'other-revision'))
            queued = self.jobs.retry_managed_import('owner', job)
            with self.jobs.store.connect() as db:
                self.assertEqual(db.execute('SELECT attempts FROM catalog_storage_backoff WHERE job=?',
                                            (queued['id'],)).fetchone()[0], 0)
            with self.assertRaises(ValueError):
                self.jobs.retry_managed_import('owner', job)

    def test_free_space_noise_does_not_release_a_catalog_budget_retry(self):
        job=self.jobs.enqueue('owner','https://lists.example/library.m3u')['id']
        with self.jobs.store.connect() as db:
            db.execute('INSERT INTO catalog_storage_check VALUES (?,?,?,?,?)',
                       (job,5000*MB,2000*MB,0,4100*MB))
            with self.railway(), patch('catalog_jobs.shutil.disk_usage',return_value=self.volume(5000,4200)):
                self.assertFalse(self.jobs.storage_recovered(db,job))

    def test_expired_retry_rebuilds_only_current_authorized_refresh(self):
        @contextlib.contextmanager
        def source(_url):
            yield io.BytesIO(M3U)
        self.jobs.opener=source
        self.jobs.enqueue('owner','https://lists.example/current.m3u')
        self.assertTrue(self.jobs.process_one())
        revision=self.jobs.store.summary('owner')['version']
        failed=self.jobs.refresh_selected('owner',expected_revision=revision)
        with self.railway(), patch('catalog_jobs.shutil.disk_usage',return_value=self.volume(500,50)):
            self.assertTrue(self.jobs.process_one())
        with self.jobs.store.connect() as db:
            db.execute('UPDATE catalog_import_retry SET expires=0 WHERE job=?',(failed['id'],))
            db.execute('UPDATE catalog_storage_backoff SET not_before=0 WHERE job=?',(failed['id'],))
        with self.railway(), patch('catalog_jobs.shutil.disk_usage',return_value=self.volume(5000,4400)):
            paused=catalog_sync(self.jobs,'owner')
            self.assertEqual(paused['state'],'error')
            result=catalog_sync(self.jobs,'owner',start=True,refresh=True)
            self.assertEqual(result['state'],'connecting')
            self.assertNotEqual(result['sync_id'],failed['id'])
            self.assertTrue(self.jobs.process_one())
            self.assertEqual(catalog_sync(self.jobs,'owner')['state'],'ready')


if __name__ == '__main__':
    unittest.main()

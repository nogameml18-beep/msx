"""Regression tests for storage fallback and atomic catalogue publication."""
import contextlib
import errno
import io
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from catalog_jobs import CatalogJobs, CatalogStoragePressure, STORAGE_RETRY_DELAYS, open_catalog
from catalog_store import catalog_storage_error
from playlist_sync_http import catalog_sync
from test_xtream_sync import Fixture
from xtream_sync import CatalogSyncError, queued_refresh_source


M3U = b'#EXTM3U\n#EXTINF:-1 group-title="Costa",Canal inicial\nhttps://lists.example/live/1.ts\n'


def sqlite_full(directory):
    path = Path(directory) / 'sqlite-full.sqlite'
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE real_full (data BLOB)')
        db.commit()
        pages=db.execute('PRAGMA page_count').fetchone()[0]
        db.execute(f'PRAGMA max_page_count={pages}')
        try:
            db.execute('INSERT INTO real_full VALUES (zeroblob(4000000))')
        except sqlite3.OperationalError as error:
            return error
    raise AssertionError('SQLite did not enforce maximum page count')


class StoragePressureTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root=Path(root.name)
        self.calls=[]
        self.jobs=CatalogJobs(self.root/'catalog.sqlite',opener=self.open)

    @contextlib.contextmanager
    def open(self,url):
        self.calls.append(url)
        yield io.BytesIO(M3U)

    def publish(self,owner='owner'):
        self.jobs.enqueue(owner,'https://lists.example/old.m3u')
        self.assertTrue(self.jobs.process_one())
        start=catalog_sync(self.jobs,owner,start=True)
        self.assertEqual(start['state'],'ready')
        return start['sync_revision']

    def expire_delay(self,job):
        with self.jobs.store.connect() as db:
            db.execute('UPDATE catalog_storage_backoff SET not_before=0 WHERE job=?',(job,))
            db.execute('UPDATE catalog_import_retry SET not_before=0 WHERE job=?',(job,))

    def test_hosted_shared_volume_reserve_stops_staging_before_exhaustion(self):
        revision=self.publish()
        total=5_000_000_000
        with patch.dict('os.environ',{'RAILWAY_SERVICE_ID':'fixture'}), \
             patch.object(self.jobs,'_catalog_storage_sample',return_value=(total,4_000_000_000,1_000_000_000,200_000_000)):
            with self.assertRaises(CatalogStoragePressure):self.jobs.check_space()
            job=self.jobs.enqueue('owner','https://lists.example/new.m3u')
            before=list(self.calls)
            self.assertTrue(self.jobs.process_one())
            self.assertEqual(self.calls,before)
        self.assertEqual(self.jobs.store.playback_url('owner',revision,1),'https://lists.example/live/1.ts')
        self.assertEqual(catalog_sync(self.jobs,'owner')['fallback_revision'],revision)

    def test_real_sqlite_full_during_publication_preserves_old_index(self):
        revision=self.publish()
        error=sqlite_full(self.root)
        self.assertEqual(error.sqlite_errorcode,sqlite3.SQLITE_FULL)
        self.assertTrue(catalog_storage_error(error))
        old=self.jobs.store._active
        job=self.jobs.enqueue('owner','https://lists.example/new.m3u?password=classified')
        with patch.object(self.jobs,'_apply_published_playlist',side_effect=error):
            self.assertTrue(self.jobs.process_one())
        result=catalog_sync(self.jobs,'owner')
        self.assertEqual((result['state'],result['error_code'],result['sync_id']),('error','storage',job['id']))
        self.assertEqual(result['fallback_revision'],revision)
        self.assertEqual(result['fallback_counts'],{'live':1,'movies':0,'series':0,'categories':1})
        self.assertNotIn('classified',repr(result))
        with self.jobs.store.connect() as db:
            self.assertEqual(old(db,'owner')['id'],revision)
        self.assertEqual(self.jobs.store.playback_url('owner',revision,1),'https://lists.example/live/1.ts')
        self.assertIsNone(self.jobs.store.playback_url('other-owner',revision,1))
        self.assertGreater(result['retry_after_seconds'],0)

    def test_backoff_bounds_retries_and_does_not_download_under_pressure(self):
        revision=self.publish()
        before=list(self.calls)
        job=self.jobs.enqueue('owner','https://lists.example/new.m3u')
        with patch.object(self.jobs,'check_space',side_effect=CatalogStoragePressure()):
            for index,delay in enumerate(STORAGE_RETRY_DELAYS):
                self.assertTrue(self.jobs.process_one())
                state=catalog_sync(self.jobs,'owner')
                self.assertEqual((state['error_code'],state['fallback_revision']),('storage',revision))
                self.assertGreaterEqual(state['retry_after_seconds'],delay-1)
                for _ in range(5):
                    self.assertEqual(catalog_sync(self.jobs,'owner',start=True,refresh=True)['sync_id'],job['id'])
                self.assertFalse(self.jobs.process_one())
                if index<len(STORAGE_RETRY_DELAYS)-1:
                    self.expire_delay(job['id'])
                    queued=catalog_sync(self.jobs,'owner',start=True,refresh=True)
                    self.assertEqual(queued['state'],'connecting')
                    job={'id':queued['sync_id']}
            self.expire_delay(job['id'])
            for _ in range(4):
                terminal=catalog_sync(self.jobs,'owner',start=True,refresh=True)
                self.assertEqual((terminal['state'],terminal['sync_id']),('error',job['id']))
                self.assertFalse(self.jobs.process_one())
        self.assertEqual(self.calls,before)

    def test_preflight_reclaims_before_open_and_records_sanitized_space_usage(self):
        revision=self.publish()
        job=self.jobs.enqueue('owner','https://lists.example/new.m3u?password=classified')
        failure=OSError(errno.ENOSPC,'failed for classified path')
        with patch.object(self.jobs.store,'reclaim_catalog_space',wraps=self.jobs.store.reclaim_catalog_space) as cleanup, \
             patch.object(self.jobs.store,'import_stream',side_effect=failure) as ingest, \
             self.assertLogs('catalog_jobs',level='WARNING') as logs:
            self.assertTrue(self.jobs.process_one())
            self.assertTrue(ingest.called)
            self.assertEqual(cleanup.call_args_list[0].kwargs,{})
        state=catalog_sync(self.jobs,'owner')
        self.assertEqual((state['sync_id'],state['error_code'],state['fallback_revision']),(job['id'],'storage',revision))
        self.assertIn('catalog_volume_free_bytes=',logs.output[0])
        self.assertIn('catalog_db_bytes=',logs.output[0])
        self.assertNotIn('classified',str(logs.output))

    def test_transport_keeps_storage_errno_raised_by_import_body(self):
        response=type('Response',(),{'status':200,'length':None,'getheader':lambda self,*args:'identity'})()
        with patch('catalog_jobs.socket.getaddrinfo',return_value=[(None,None,None,None,('8.8.8.8',443))]), \
             patch('catalog_jobs.http.client.HTTPSConnection') as connection:
            connection.return_value.getresponse.return_value=response
            with self.assertRaises(OSError) as ctx:
                with open_catalog('https://lists.example/new.m3u'):
                    raise OSError(errno.ENOSPC,'local disk exhausted')
        self.assertEqual(ctx.exception.errno,errno.ENOSPC)

    def test_large_stream_exhaustion_preserves_published_counts_and_owned_state(self):
        revision=self.publish()
        old_calls=len(self.calls)
        class LargeM3U:
            expected=None
            received=0
            def __init__(self):
                self.lines=self.generate()
            @staticmethod
            def generate():
                yield b'#EXTM3U\n'
                for i in range(31_000):
                    yield f'#EXTINF:-1 group-title="Costa",Canal {i}\n'.encode()
                    yield f'https://lists.example/live/{i}.ts\n'.encode()
            def readline(self,limit):
                line=next(self.lines,b'')
                self.received+=len(line)
                return line
        @contextlib.contextmanager
        def source(url):
            self.calls.append(url)
            yield LargeM3U()
        # Real writes through many batches, with quota exhaustion near the
        # end. No old catalogue, cloud table, or unrelated file is removed.
        with self.jobs.store.connect() as db:
            db.execute('CREATE TABLE profile_data_fixture(value)')
            db.execute("INSERT INTO profile_data_fixture VALUES ('retained')")
        marker_file=self.root/'other-worker.tmp'
        marker_file.write_bytes(b'untouched')
        def check_space(*,db=None):
            # New pre-write guard supplies transaction context; inject after
            # the equivalent number of staging batches, not at the first guard.
            if space_checks[0]>=16:
                raise OSError(errno.ENOSPC,'simulated full volume')
            space_checks[0]+=1
        space_checks=[0]
        job=self.jobs.enqueue('owner','https://lists.example/large.m3u')
        with patch.object(self.jobs,'opener',source),patch.object(self.jobs,'check_space',side_effect=check_space):
            self.assertTrue(self.jobs.process_one())
            self.assertFalse(self.jobs.process_one())
        stats=catalog_sync(self.jobs,'owner')
        self.assertEqual((stats['state'],stats['sync_id'],stats['fallback_revision']),('error',job['id'],revision))
        self.assertEqual(stats['fallback_counts']['live'],1)
        self.assertEqual(len(self.calls),old_calls+1)
        self.assertEqual(marker_file.read_bytes(),b'untouched')
        with self.jobs.store.connect() as db:
            self.assertEqual(db.execute('SELECT value FROM profile_data_fixture').fetchone()[0],'retained')

    def test_database_unable_to_record_failure_still_exposes_limited_fallback(self):
        revision=self.publish()
        job=self.jobs.enqueue('owner','https://lists.example/new.m3u')
        full=sqlite_full(self.root)
        with patch.object(self.jobs,'check_space',side_effect=CatalogStoragePressure()), \
             patch.object(self.jobs,'_write_storage_failure',side_effect=full):
            self.assertTrue(self.jobs.process_one())
            state=catalog_sync(self.jobs,'owner')
            self.assertEqual((state['state'],state['error_code'],state['fallback_revision']),('error','storage',revision))
            self.assertGreater(state['retry_after_seconds'],0)
            self.assertEqual(catalog_sync(self.jobs,'owner',start=True,refresh=True)['sync_id'],job['id'])
            self.assertFalse(self.jobs.process_one())

    def test_failed_pending_playlist_retains_selected_revision_without_cross_owner_fallback(self):
        prior=self.publish()
        pending=self.jobs.add_playlist('owner','Lista proposta','https://lists.example/new.m3u',apply=True)
        other=self.jobs.enqueue('different-device','https://lists.example/first.m3u')
        with patch.object(self.jobs,'check_space',side_effect=CatalogStoragePressure()):
            self.assertTrue(self.jobs.process_one())
            self.assertTrue(self.jobs.process_one())
        state=catalog_sync(self.jobs,'owner',start=True)
        self.assertEqual((state['sync_id'],state['fallback_revision']),(pending['id'],prior))
        self.assertEqual(self.jobs.selected_owner('owner'),'owner')
        denied=catalog_sync(self.jobs,'different-device')
        self.assertEqual((denied['sync_id'],denied['fallback_revision'],denied['fallback_counts']),(other['id'],None,{}))
        self.jobs.detach_playlist('owner')
        detached=catalog_sync(self.jobs,'owner')
        self.assertEqual((detached['state'],detached['fallback_revision']),('idle',None))

    def test_authorized_xtream_fallback_uses_its_verified_snapshot(self):
        provider=Fixture()
        jobs=CatalogJobs(self.root/'another.sqlite',opener=provider.open,complete_xtream=True)
        jobs.enqueue('owner',queued_refresh_source(provider.source))
        self.assertTrue(jobs.process_one())
        old=catalog_sync(jobs,'owner',start=True)
        count=len(provider.calls)
        refresh=catalog_sync(jobs,'owner',start=True,refresh=True)
        with patch.object(jobs,'check_space',side_effect=CatalogStoragePressure()):
            self.assertTrue(jobs.process_one())
        failed=catalog_sync(jobs,'owner')
        self.assertEqual((failed['sync_id'],failed['fallback_revision'],failed['fallback_counts']),
                         (refresh['sync_id'],old['sync_revision'],old['counts']))
        self.assertEqual(len(provider.calls),count)
        with jobs.store.connect() as db:
            db.execute('DELETE FROM xtream_sync_meta WHERE owner=?',('owner',))
        self.assertIsNone(catalog_sync(jobs,'owner')['fallback_revision'])

    def test_catalog_capacity_is_not_mislabeled_as_disk_pressure_or_reclaimed(self):
        old=self.publish()
        self.jobs.complete_xtream=True
        source=queued_refresh_source(Fixture().source)
        self.jobs.enqueue('owner',source)
        with patch.object(self.jobs.xtream_preparer,'prepare',side_effect=CatalogSyncError('capacity')), \
             patch.object(self.jobs.store,'reclaim_catalog_space') as reclamation:
            self.assertTrue(self.jobs.process_one())
        reclamation.assert_called_once_with()  # normal preflight only, no pressure recovery
        failed=catalog_sync(self.jobs,'owner')
        self.assertEqual((failed['error_code'],failed['fallback_revision']),('catalog_capacity',old))
        self.assertIn('limites',failed['error_message'])
        self.assertNotIn('espaço',failed['error_message'])

    def test_storage_prune_only_removes_retired_and_known_failed_stage(self):
        first=self.publish()
        self.publish()
        current=catalog_sync(self.jobs,'owner')['sync_revision']
        staged=self.jobs.store.import_stream('owner',io.BytesIO(M3U),stage_only=True)['version']
        held=self.jobs.store.import_stream('owner',io.BytesIO(M3U),stage_only=True)['version']
        self.jobs.store.reclaim_catalog_space(failed_stage=('owner',staged))
        with self.jobs.store.connect() as db:
            versions={r['id']:r['state'] for r in db.execute('SELECT id,state FROM catalog_versions')}
        self.assertNotIn(first,versions)
        self.assertNotIn(staged,versions)
        self.assertEqual(versions,{current:'ready',held:'loading'})

    def test_routes_recheck_license_and_keep_exact_pagination_for_fallback(self):
        import server
        from test_catalog_api import ApiTests
        api=ApiTests()
        api.setUp()
        self.addCleanup(api.tearDown)
        _,device,_=api.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        saved_jobs=self.jobs
        self.jobs=server.CATALOG_V3
        try:
            revision=self.publish(device['code'])
            server.CATALOG_V3.enqueue(device['code'],'https://lists.example/new.m3u')
            with patch.object(server.CATALOG_V3,'check_space',side_effect=CatalogStoragePressure()):
                self.assertTrue(server.CATALOG_V3.process_one())
        finally:
            self.jobs=saved_jobs
        token={'token':device['token']}
        code,state,_=api.post('/api/sync/status',token)
        self.assertEqual((code,state['fallback_revision']),(200,revision))
        # No token-provided fallback id or owner override is accepted.
        self.assertEqual(api.post('/api/sync/start',dict(token,fallback_revision='untrusted'))[0],400)
        page=dict(token,version=revision,kind='movie',limit=1)
        self.assertEqual(api.post('/api/device/catalog/page',page)[0],200)
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(device['code'],))
        denied=api.post('/api/sync/status',token)
        self.assertEqual(denied[0],403)
        self.assertNotIn('fallback_revision',denied[1])
        self.assertEqual(api.post('/api/device/catalog/page',page)[0],403)


if __name__ == '__main__':
    unittest.main()

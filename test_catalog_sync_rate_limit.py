"""Managed sync retries provider 429 without exposing credentials or redoing finished work."""

import contextlib
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import io
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlsplit

from catalog_jobs import CatalogJobs, TemporaryCatalogError
from playlist_sync_http import catalog_sync
from test_xtream_sync import Fixture
from xtream_sync import ProviderCatalogHTTP, queued_refresh_source


M3U = b'#EXTM3U\n#EXTINF:-1 group-title="Canal de teste",Canal de teste\nhttps://example.invalid/live/1.ts\n'


class SyncRateLimitJobsTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / 'catalog.sqlite'
        self.provider = Fixture()
        self.calls = []
        self.fail_action = None
        self.fail_count = 0
        self.retry_after = '1'
        self.fail_m3u = False

    @contextlib.contextmanager
    def open(self, url):
        parsed = urlsplit(url)
        action = parse_qs(parsed.query).get('action', [''])[0]
        self.calls.append((time.monotonic(), parsed.path, action))
        if parsed.path != '/player_api.php':
            if self.fail_m3u:
                raise TemporaryCatalogError('password=not-for-status', 429, self.retry_after)
            yield io.BytesIO(M3U)
            return
        if self.fail_action == action and self.fail_count:
            self.fail_count -= 1
            raise ProviderCatalogHTTP(429, self.retry_after)
        with self.provider.open(url) as stream:
            yield stream

    def make_jobs(self):
        return CatalogJobs(self.path, opener=self.open, complete_xtream=True)

    def run_job(self, jobs):
        drained = []
        worker = threading.Thread(target=lambda: drained.append(jobs.process_one()))
        worker.start()

        def join():
            worker.join(12)
            self.assertFalse(worker.is_alive(), 'sync did not resume')
            self.assertEqual(drained, [True])

        self.addCleanup(join)
        return join

    def wait_for_state(self, jobs, owner, expected):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            response = catalog_sync(jobs, owner)
            if response['state'] == expected:
                return response
            if response['state'] == 'error':
                self.fail('sync failed before expected state: '+str(response))
            time.sleep(.02)
        self.fail('sync did not reach '+expected)

    def test_xtream_429_on_explicit_playlist_waits_then_streams_m3u_once(self):
        jobs = self.make_jobs()
        self.fail_action = 'get_live_streams'
        self.fail_count = 1
        self.retry_after = format_datetime(datetime.now(timezone.utc)+timedelta(seconds=3), usegmt=True)
        source = queued_refresh_source(self.provider.source)
        job = jobs.enqueue('owner', source)
        join = self.run_job(jobs)
        waiting = self.wait_for_state(jobs, 'owner', 'waiting_rate_limit')
        self.assertEqual(waiting['sync_id'], job['id'])
        self.assertGreater(waiting['retry_after_seconds'], 0)
        self.assertIn('429', waiting['stage_label'])
        self.assertNotIn('secret', repr(waiting))
        for _ in range(5):
            retried = catalog_sync(jobs, 'owner', start=True, refresh=True)
            self.assertEqual(retried['sync_id'], job['id'])
        self.assertNotIn('/get.php', [path for _, path, _ in self.calls])
        join()
        ready = catalog_sync(jobs, 'owner', start=True)
        self.assertEqual((ready['state'], ready['counts']['live']), ('ready', 1))
        self.assertEqual(len([path for _, path, _ in self.calls if path=='/get.php']), 1)
        self.assertIsNone(jobs.direct_source('owner'))
        self.assertEqual([action for _, path, action in self.calls if path=='/player_api.php'],
                         ['', 'get_live_categories', 'get_live_streams'])
        before = list(self.calls)
        self.assertEqual(catalog_sync(jobs, 'owner', start=True)['sync_revision'], ready['sync_revision'])
        self.assertEqual(self.calls, before)

    def test_missing_retry_after_retries_xtream_instead_of_m3u_fallback(self):
        jobs = self.make_jobs()
        self.fail_action = 'get_live_streams'
        self.fail_count = 1
        self.retry_after = None
        jobs.enqueue('owner', queued_refresh_source(self.provider.source))
        join = self.run_job(jobs)
        waiting = self.wait_for_state(jobs, 'owner', 'waiting_rate_limit')
        self.assertGreaterEqual(waiting['retry_after_seconds'], 4)
        join()
        self.assertEqual(catalog_sync(jobs, 'owner', start=True)['state'], 'ready')
        self.assertIsNotNone(jobs.direct_source('owner'))
        self.assertNotIn('/get.php', [path for _, path, _ in self.calls])
        retries = [t for t, _, action in self.calls if action == self.fail_action]
        self.assertEqual(len(retries), 2)
        self.assertGreaterEqual(retries[1] - retries[0], 5)

    def test_existing_xtream_refresh_waits_without_losing_finished_live_rows(self):
        jobs = self.make_jobs()
        jobs.enqueue('owner', queued_refresh_source(self.provider.source))
        self.assertTrue(jobs.process_one())
        first = catalog_sync(jobs, 'owner', start=True)
        self.assertEqual(first['state'], 'ready')
        before = list(self.calls)
        self.assertEqual(catalog_sync(jobs, 'owner', start=True)['sync_revision'], first['sync_revision'])
        self.assertEqual(self.calls, before)

        self.calls.clear()
        self.fail_action = 'get_vod_categories'
        self.fail_count = 1
        refresh = catalog_sync(jobs, 'owner', start=True, refresh=True)
        join = self.run_job(jobs)
        waiting = self.wait_for_state(jobs, 'owner', 'waiting_rate_limit')
        self.assertEqual(waiting['sync_id'], refresh['sync_id'])
        self.assertEqual(waiting['counts'], {'live': 3, 'categories': 2})
        self.assertEqual(jobs.direct_source('owner')[0], first['sync_revision'])
        join()
        ready = catalog_sync(jobs, 'owner', start=True)
        self.assertEqual((ready['state'], ready['counts']['movies']), ('ready', 3))
        self.assertNotEqual(first['sync_revision'], ready['sync_revision'])
        self.assertNotIn('/get.php', [path for _, path, _ in self.calls])
        requested = [action for _, _, action in self.calls]
        self.assertEqual(requested.count('get_live_streams'), 1)
        self.assertEqual(requested.count('get_vod_categories'), 2)

    def test_excessive_retry_after_is_not_bypassed_by_refresh_spam(self):
        jobs = self.make_jobs()
        self.fail_m3u = True
        self.retry_after = '900'
        old = jobs.enqueue('owner', self.provider.source['base']+'/playlist.m3u')['id']
        self.assertTrue(jobs.process_one())
        error = catalog_sync(jobs, 'owner')
        self.assertEqual((error['state'], error['sync_id']), ('error', old))
        self.assertGreater(error['retry_after_seconds'], 880)
        self.assertIn('429', error['error_message'])
        self.assertNotIn('password', repr(error))
        for _ in range(5):
            self.assertEqual(catalog_sync(jobs, 'owner', start=True, refresh=True)['sync_id'], old)
        self.assertFalse(jobs.process_one())
        self.assertEqual(len(self.calls), 1)


    def test_boot_reuses_unchanged_snapshot_but_refresh_remains_blocked(self):
        jobs=self.make_jobs()
        jobs.enqueue('owner', queued_refresh_source(self.provider.source))
        self.assertTrue(jobs.process_one())
        first=catalog_sync(jobs, 'owner', start=True)
        self.fail_action='get_live_streams'
        self.fail_count=1
        self.retry_after='900'
        refresh=catalog_sync(jobs, 'owner', start=True, refresh=True)
        self.assertTrue(jobs.process_one())
        before=list(self.calls)
        error=catalog_sync(jobs, 'owner', start=True, refresh=True)
        self.assertEqual((error['state'],error['sync_id']), ('error',refresh['sync_id']))
        self.assertGreater(error['retry_after_seconds'],880)
        restored=catalog_sync(jobs, 'owner', start=True)
        self.assertEqual((restored['state'],restored['sync_revision'],restored['counts']),
                         ('ready', first['sync_revision'], first['counts']))
        self.assertEqual(catalog_sync(jobs, 'owner')['state'], 'error')
        self.assertEqual(self.calls, before)

    def expire_rate_limit(self, jobs, job):
        # Simulate elapsed provider time without sleeping through long cooldowns.
        # The process-wide pacing is still exercised by the resumed worker.
        with jobs.store.connect() as db:
            db.execute("UPDATE catalog_host_cooldown SET cooldown_until=0")
            db.execute("UPDATE catalog_import_wait SET cooldown_until=0 WHERE job=?", (job,))
            db.execute("UPDATE catalog_import_retry SET not_before=0 WHERE job=?", (job,))

    def test_registered_login_can_retry_only_the_limited_authorized_origin(self):
        jobs = self.make_jobs()
        original = self.provider.source['base']
        alternate = 'https://alternate.invalid'
        jobs.scoped_provider_urls = lambda owner, group: [original, alternate]
        self.fail_action = ''
        self.fail_count = 1
        self.retry_after = '900'
        initial = jobs.enqueue_scoped_provider('owner', 3, 'fixture', 'secret', 'm3u8')
        self.assertTrue(jobs.process_one())
        self.assertEqual([(path, action) for _, path, action in self.calls], [('/player_api.php', '')])
        stale = catalog_sync(jobs, 'owner', start=True, refresh=True)
        self.assertEqual((stale['state'], stale['sync_id']), ('error', initial['id']))
        with jobs.store.connect() as db:
            row=db.execute("SELECT source,mode FROM catalog_import_retry WHERE job=?", (initial['id'],)).fetchone()
        self.assertEqual(row['mode'], 'registered')
        self.assertNotIn('secret', row['source'])
        remembered=jobs.vault.open(row['source'], 'retry:owner:'+initial['id'])
        self.assertNotIn('alternate.invalid', remembered)
        self.expire_rate_limit(jobs, initial['id'])
        with self.assertRaises(ValueError):
            jobs.retry_m3u_import('owner', initial['id'])
        # The original host was revoked while waiting. The retry cannot
        # contact it or switch to the still-enabled alternative.
        jobs.scoped_provider_urls = lambda owner, group: [alternate]
        retried = catalog_sync(jobs, 'owner', start=True, refresh=True)
        self.assertEqual(retried['state'], 'connecting')
        self.assertNotEqual(retried['sync_id'], initial['id'])
        self.assertTrue(jobs.process_one())
        self.assertEqual(catalog_sync(jobs, 'owner')['state'], 'error')
        self.assertEqual(len(self.calls), 1)

    def test_pending_list_429_keeps_old_selection_and_preserves_retry_target(self):
        jobs = self.make_jobs()
        main_url=self.provider.source['base']+'/original.m3u'
        jobs.enqueue('owner', main_url)
        self.assertTrue(jobs.process_one())
        previous=catalog_sync(jobs, 'owner')['sync_revision']
        self.fail_m3u=True
        self.retry_after='900'
        pending=jobs.add_playlist('owner', 'Atualização remota', main_url+'?new=1', apply=True)
        self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.selected_owner('owner'), 'owner')
        self.assertEqual(catalog_sync(jobs, 'owner', start=True)['sync_id'], pending['id'])
        warm = catalog_sync(jobs,'owner',start=True,cache_first=True)
        self.assertEqual((warm['state'],warm['sync_revision']),('ready',previous))
        self.assertEqual(warm['counts'],{'live':1,'movies':0,'series':0,'categories':1})
        self.assertEqual(catalog_sync(jobs,'owner',cache_first=True)['state'],'error')
        with jobs.store.connect() as db:
            self.assertEqual(jobs._active(db, 'owner')['id'], previous)
        self.expire_rate_limit(jobs, pending['id'])
        self.fail_m3u=False
        retry=catalog_sync(jobs, 'owner', start=True, refresh=True)
        self.assertEqual(retry['state'], 'connecting')
        self.assertNotEqual(retry['sync_id'], pending['id'])
        self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.selected_owner('owner'), pending['playlist'])
        self.assertNotEqual(catalog_sync(jobs, 'owner')['sync_revision'], previous)

if __name__ == '__main__':
    unittest.main()

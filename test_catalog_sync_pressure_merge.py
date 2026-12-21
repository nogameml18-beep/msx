"""The provider's cooling window and a subsequent local quota error compose."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from catalog_jobs import CatalogJobs
from playlist_sync_http import catalog_sync
from test_catalog_storage_pressure import sqlite_full
from xtream_sync import ProviderCatalogHTTP


class CatalogSyncPressureMergeTests(unittest.TestCase):
    def test_sqlite_full_during_registered_cooldown_does_not_try_alternate_dns(self):
        with tempfile.TemporaryDirectory() as d:
            error=sqlite_full(d)
            hosts=[]
            first='https://merge-origin-a.invalid'
            second='https://merge-origin-b.invalid'
            @contextlib.contextmanager
            def open_fixture(url):
                hosts.append(urlsplit(url).hostname)
                raise error
                yield
            jobs=CatalogJobs(Path(d)/'catalog.sqlite',opener=open_fixture,complete_xtream=True)
            jobs.scoped_provider_urls=lambda owner,group:[first,second]
            pending=jobs.enqueue_scoped_provider('device',1,'fixture','private','m3u8')
            self.assertTrue(jobs.process_one())
            result=catalog_sync(jobs,'device')
            self.assertEqual((result['state'],result['error_code']),('error','storage'))
            self.assertEqual(hosts,['merge-origin-a.invalid'])
            with jobs.store.connect() as db:
                retry=db.execute('SELECT source,mode FROM catalog_import_retry WHERE job=?',(pending['id'],)).fetchone()
            self.assertEqual(retry['mode'],'registered')
            envelope=json.loads(jobs.vault.open(retry['source'],'retry:device:'+pending['id']))
            self.assertEqual(envelope['urls'],[first])

    def test_429_then_sqlite_full_keeps_playable_revision_and_distinct_retry_window(self):
        calls=[]
        old_url='https://merge-sync.invalid/catalog.m3u'
        new_url='https://merge-sync.invalid/get.php?username=client&password=private'
        @contextlib.contextmanager
        def open_fixture(url):
            calls.append((time.monotonic(),urlsplit(url).path))
            if urlsplit(url).path=='/player_api.php':
                raise ProviderCatalogHTTP(429,'1')
            yield io.BytesIO(b'#EXTM3U\n#EXTINF:-1 group-title="Live",Example channel\n'
                             b'https://merge-sync.invalid/live/1.ts\n')
        with tempfile.TemporaryDirectory() as d:
            jobs=CatalogJobs(Path(d)/'catalog.sqlite',opener=open_fixture,complete_xtream=True)
            jobs.enqueue('owner',old_url)
            self.assertTrue(jobs.process_one())
            old=catalog_sync(jobs,'owner',start=True)
            pending=jobs.add_playlist('owner','Nova lista',new_url,apply=True)
            error=sqlite_full(d)
            with patch.object(jobs,'_apply_published_playlist',side_effect=error):
                done=[]
                worker=threading.Thread(target=lambda:done.append(jobs.process_one()))
                worker.start()
                try:
                    limit=time.monotonic()+6
                    while time.monotonic()<limit:
                        waiting=catalog_sync(jobs,'owner')
                        if waiting['state']=='waiting_rate_limit':break
                        time.sleep(.02)
                    self.assertEqual((waiting['state'],waiting['sync_id']),('waiting_rate_limit',pending['id']))
                    self.assertGreaterEqual(waiting['retry_after_seconds'],1)
                    self.assertIsNone(waiting['fallback_revision'])
                    self.assertEqual(jobs.selected_owner('owner'),'owner')
                finally:
                    worker.join(8)
                self.assertEqual(done,[True])
            self.assertEqual([path for _,path in calls],['/catalog.m3u','/player_api.php','/get.php'])
            self.assertGreaterEqual(calls[-1][0]-calls[-2][0],.95)
            state=catalog_sync(jobs,'owner',start=True,refresh=True)
            self.assertEqual((state['state'],state['error_code'],state['sync_id']),('error','storage',pending['id']))
            self.assertEqual((state['fallback_revision'],state['fallback_counts']),(old['sync_revision'],old['counts']))
            self.assertGreaterEqual(state['retry_after_seconds'],59)
            self.assertNotIn('private',str(state))
            self.assertEqual(jobs.store.playback_url('owner',old['sync_revision'],1),
                             'https://merge-sync.invalid/live/1.ts')
            with self.assertRaises(ValueError):
                jobs.retry_managed_import(pending['playlist'],pending['id'])
            self.assertFalse(jobs.process_one())


if __name__=='__main__':
    unittest.main()

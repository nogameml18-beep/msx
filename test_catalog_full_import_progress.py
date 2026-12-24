"""The active catalogue never exposes a staging revision or partial counts."""
import contextlib
import io
import tempfile
import threading
import unittest
from pathlib import Path

from catalog_jobs import CatalogJobs
from catalog_store import BATCH, MAX_LINE


class GeneratedM3U:
    def __init__(self, count, entered, release, *, length=True):
        self.count = count
        self.entered, self.release = entered, release
        self.lines = self.records()
        self.readline_max = 0
        self.lines_read = 0
        self.expected = sum(map(len, self.records())) if length else None
        self.source_url = 'https://redirect.example:8080/final/folder/new.m3u?auth=private'

    def records(self):
        yield b'#EXTM3U\n'
        for n in range(self.count):
            kind, group = (('live', '| HBO / + &'),('movie', 'Cinema | 4K'),('series', '| Série'))[n % 3]
            yield (f"#EXTINF:-1 group-title='{group}' cover=posters/{n:05}.jpg,Item {n:05}\n").encode()
            yield f'/content/{kind}/private/{n:05}.mp4\n'.encode()

    def readline(self, n):
        self.readline_max = max(self.readline_max, n)
        self.lines_read += 1
        if self.lines_read == BATCH * 2 + 2:
            self.entered.set()
            if not self.release.wait(10):
                raise RuntimeError('Fixture test did not release stream')
        return next(self.lines, b'')


class CatalogFullImportProgressTests(unittest.TestCase):
    def test_large_stream_revision_switch_keeps_old_list_readable(self):
        entered, release = threading.Event(), threading.Event()
        generated = GeneratedM3U(20_004, entered, release)
        @contextlib.contextmanager
        def opener(url):
            self.assertEqual(url, 'https://origin.example:8080/new.m3u?auth=original')
            yield generated
        with tempfile.TemporaryDirectory() as root:
            jobs = CatalogJobs(Path(root) / 'catalog.sqlite', opener=opener)
            batch_sizes=[]
            original_batch=jobs.store._batch
            def measured_batch(db,batch,*args):
                batch_sizes.append(len(batch))
                return original_batch(db,batch,*args)
            jobs.store._batch=measured_batch
            old = jobs.store.import_stream('owner', io.BytesIO(
                b'#EXTM3U\n#EXTINF:-1 group-title="| HBO / + &",Old\nhttps://old.example/live/1.ts\n'))['version']
            original = jobs.store.summary('owner', category_keys=True)
            old_group = original['groups'][0]
            queued = jobs.enqueue('owner', 'https://origin.example:8080/new.m3u?auth=original')['id']
            self.assertEqual(jobs.status('owner', queued, progress_detail=True)['phase'], 'queued')
            worker = threading.Thread(target=jobs.process_one)
            worker.start()
            try:
                self.assertTrue(entered.wait(10))
                step = jobs.status('owner', queued, progress_detail=True)
                self.assertEqual(step['active_revision'], old)
                self.assertFalse(step['ready'])
                self.assertEqual(step['phase'], 'ingesting')
                self.assertEqual(step['processed_items'], BATCH)
                self.assertIsNone(step['counts'])
                self.assertEqual(step['processed_counts'],
                    {'live':(BATCH+2)//3,'movies':(BATCH+1)//3,'series':BATCH//3,'categories':3,'total':BATCH})
                self.assertGreater(step['bytes_received'], 0)
                self.assertEqual(step['bytes_total'], generated.expected)
                self.assertLess(step['progress_percent'], 100)
                self.assertEqual(jobs.store.summary('owner')['version'], old)
            finally:
                release.set()
                worker.join(12)
            self.assertFalse(worker.is_alive())
            end = jobs.status('owner', queued, progress_detail=True)
            self.assertTrue(end['ready'])
            self.assertEqual(end['phase'], 'ready')
            self.assertEqual(end['processed_items'], 20_004)
            self.assertEqual(end['progress_percent'], 100)
            self.assertEqual(end['counts'], {'live':6668,'movies':6668,'series':6668,'categories':3,'total':20_004})
            self.assertEqual(end['bytes_received'], generated.expected)
            self.assertNotEqual(end['active_revision'], old)
            self.assertNotIn('original', repr(end))
            self.assertLessEqual(generated.readline_max, MAX_LINE + 1)
            self.assertEqual(sum(batch_sizes[1:]),20_004)
            self.assertLessEqual(max(batch_sizes),BATCH)
            new = jobs.store.summary('owner', category_keys=True)
            live = next(row for row in new['groups'] if row['kind']=='live')
            self.assertEqual(live['category'], '| HBO / + &')
            self.assertNotEqual(live['cat_key'], old_group['cat_key'])
            self.assertNotEqual(new['playlist_revision_hash'], original['playlist_revision_hash'])
            with self.assertRaises(ValueError):
                jobs.store.page('owner',kind='live',cat_key=old_group['cat_key'],version=new['version'])
            with self.assertRaises(ValueError):
                jobs.store.page('owner',kind='live',cat_key=live['cat_key'],category='other',version=new['version'])
            page = jobs.store.page('owner',kind='live',cat_key=live['cat_key'],version=new['version'])
            self.assertEqual(page['items'][0]['category'], live['category'])
            self.assertEqual(page['items'][0]['logo'], 'https://redirect.example:8080/final/folder/posters/00000.jpg')
            vod = next(row for row in new['groups'] if row['kind']=='movie')
            self.assertEqual(jobs.store.vod_browse('owner',new['version'],'movie',cat_key=vod['cat_key'])['total'],6668)

    def test_failure_does_not_publish_or_report_100(self):
        @contextlib.contextmanager
        def opener(_url):
            yield io.BytesIO(b'#EXTM3U\n#EXTINF:-1,Missing URL\n')
        with tempfile.TemporaryDirectory() as root:
            jobs = CatalogJobs(Path(root) / 'catalog.sqlite', opener=opener)
            old = jobs.store.import_stream('owner',io.BytesIO(
                b'#EXTM3U\n#EXTINF:-1,Old\nhttps://origin.example/live/1.ts\n'))['version']
            job = jobs.enqueue('owner','https://origin.example/catalog')['id']
            self.assertTrue(jobs.process_one())
            failure=jobs.status('owner',job,progress_detail=True)
            self.assertEqual(failure['phase'],'failed')
            self.assertEqual(failure['error_code'],'incomplete')
            self.assertIsNone(failure['progress_percent'])
            self.assertFalse(failure['ready'])
            self.assertEqual(failure['active_revision'],old)
            self.assertEqual(jobs.store.summary('owner')['version'],old)


    def test_retry_of_latest_failed_m3u_is_sealed_and_keeps_source_policy(self):
        original_url='https://origin.example/catalog?password=not-in-public'
        fixture=[b'#EXTM3U\n#EXTINF:-1,Failed transfer\n',
                 b'#EXTM3U\n#EXTINF:-1,Recovered\nhttps://origin.example/live/9.ts\n']
        called=[]
        @contextlib.contextmanager
        def opener(url):
            called.append(url)
            yield io.BytesIO(fixture.pop(0))
        with tempfile.TemporaryDirectory() as root:
            jobs=CatalogJobs(Path(root)/'catalog.sqlite',opener=opener)
            first=jobs.enqueue('owner',original_url)['id']
            self.assertTrue(jobs.process_one())
            self.assertTrue(jobs.status('owner',first,progress_detail=True)['retry_available'])
            with jobs.store.connect() as db:
                source=db.execute("SELECT source FROM catalog_import_retry WHERE job=?",(first,)).fetchone()[0]
                self.assertNotIn('not-in-public',source)
                self.assertEqual(db.execute("SELECT source FROM import_jobs WHERE id=?",(first,)).fetchone()[0],'')
            with self.assertRaises(ValueError):jobs.retry_m3u_import('wrong-owner',first)
            def denied(_source):
                raise PermissionError
            with self.assertRaises(PermissionError):jobs.retry_m3u_import('owner',first,authorize_source=denied)
            checked=[]
            second=jobs.retry_m3u_import('owner',first,authorize_source=checked.append)['id']
            self.assertEqual(checked,[original_url])
            self.assertFalse(jobs.status('owner',first,progress_detail=True)['retry_available'])
            with self.assertRaises(ValueError):jobs.retry_m3u_import('owner',first)
            self.assertTrue(jobs.process_one())
            self.assertEqual(called,[original_url,original_url])
            self.assertTrue(jobs.status('owner',second,progress_detail=True)['ready'])

    def test_retry_cannot_replace_a_newer_active_revision(self):
        @contextlib.contextmanager
        def opener(_url):
            yield io.BytesIO(b'#EXTM3U\n#EXTINF:-1,Corrupt\n')
        with tempfile.TemporaryDirectory() as root:
            jobs=CatalogJobs(Path(root)/'catalog.sqlite',opener=opener)
            job=jobs.enqueue('owner','https://origin.example/replaced')['id']
            self.assertTrue(jobs.process_one())
            jobs.store.import_stream('owner',io.BytesIO(
                b'#EXTM3U\n#EXTINF:-1,New\nhttps://origin.example/live/1.ts\n'))
            self.assertFalse(jobs.status('owner',job,progress_detail=True)['retry_available'])
            with self.assertRaises(ValueError):jobs.retry_m3u_import('owner',job)


    def test_only_safe_upstream_code_reaches_status(self):
        class ProviderError(ValueError):
            status = 429
            retry_after = 30
        @contextlib.contextmanager
        def opener(_url):
            raise ProviderError('Never echo a provider exception with password=private')
            yield
        with tempfile.TemporaryDirectory() as root:
            jobs=CatalogJobs(Path(root)/'catalog.sqlite',opener=opener)
            job=jobs.enqueue('owner','https://origin.example/m3u')['id']
            self.assertTrue(jobs.process_one())
            state=jobs.status('owner',job,progress_detail=True)
            self.assertEqual(state['error_code'],'upstream_429')
            self.assertFalse(state['retry_available'])
            self.assertGreaterEqual(state['retry_after_seconds'],25)
            with self.assertRaises(ValueError):jobs.retry_m3u_import('owner',job)
            with jobs.store.connect() as db:
                db.execute("UPDATE catalog_import_retry SET not_before=0 WHERE job=?",(job,))
            self.assertTrue(jobs.status('owner',job,progress_detail=True)['retry_available'])
            self.assertNotIn('password',repr(state))
            plain=jobs.status('owner',job)
            self.assertEqual(plain['error_code'],'upstream_429')
            self.assertNotIn('failure_reason',plain)

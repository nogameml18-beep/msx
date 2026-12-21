"""Streaming smoke, exact-source coalescing and the deferred activation boundary."""
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from catalog_jobs import CatalogJobs, _BootstrapFold
from test_xtream_sync import Fixture


OWNER='ABCDEF1234'
OTHER='123456ABCD'
SOURCE='https://example.invalid/list.m3u?token=upstream-fixture-secret'
XTREAM='http://example.invalid/get.php?username=fixture&password=secret&type=m3u_plus&output=m3u8'
MOVIE=(b'#EXTM3U\n#EXTINF:-1 group-title="Cinema | Drama" tvg-logo="https://example.invalid/private.jpg",Filme real\n'
       b'https://example.invalid/movie/credentials/1.mp4\n')
SERIES='#EXTINF:-1 group-title="Temporadas",Série real S01E01\n'.encode()+b'https://example.invalid/series/private/2.mp4\n'


class ServerFirstIngestTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory=Path(tmp.name)
        self.path=self.directory/'catalog.db'
        self.calls=[]
        self.jobs=CatalogJobs(self.path,opener=self.open)
        self.addCleanup(self.jobs.close)

    @contextlib.contextmanager
    def open(self,url):
        self.calls.append(url)
        yield io.BytesIO(MOVIE+SERIES)

    def test_pre_profile_fold_hides_adult_titles_and_embedded_credentials(self):
        fold=_BootstrapFold(SOURCE)
        fold.add('movie','Não divulgar','Adultos +18')
        fold.add('movie','Título upstream-fixture-secret','Cinema')
        fold.add('series','Série válida','Temporadas')
        data=fold.payload()
        self.assertTrue(data['partial'])
        self.assertEqual(data['items']['movie'],[])
        self.assertEqual(data['items']['series'][0]['name'],'Série válida')
        self.assertNotIn('upstream-fixture-secret',json.dumps(data))

    def test_first_fold_is_available_before_eof_and_cannot_play(self):
        ready=threading.Event();release=threading.Event()
        class Stream(io.BytesIO):
            def readline(self,*a):
                if self.tell()==len(MOVIE):
                    ready.set()
                    if not release.wait(4):raise RuntimeError('fixture timeout')
                return super().readline(*a)
        @contextlib.contextmanager
        def open(_):
            yield Stream(MOVIE+SERIES)
        self.jobs.opener=open
        job=self.jobs.enqueue(OWNER,SOURCE)
        result=[]
        worker=threading.Thread(target=lambda:result.append(self.jobs.process_one()))
        worker.start()
        try:
            self.assertTrue(ready.wait(4))
            partial=self.jobs.bootstrap_snapshot(OWNER)
            self.assertEqual(partial['sync_id'],job['id'])
            self.assertEqual(partial['items']['movie'],[dict(kind='movie',name='Filme real',category='Cinema | Drama')])
            serialized=json.dumps(partial)
            self.assertNotIn('example.invalid',serialized)
            self.assertNotIn('upstream-fixture-secret',serialized)
            self.assertIsNone(self.jobs.bootstrap_snapshot(OTHER))
            self.assertIsNone(self.jobs.store.playback_url(OWNER,partial['sync_revision'],1))
            self.assertIsNone(self.jobs.store.summary(OWNER)['version'])
        finally:
            release.set();worker.join(5)
        self.assertEqual(result,[True])
        self.assertEqual(self.jobs.store.summary(OWNER)['count'],2)
        self.assertIsNone(self.jobs.bootstrap_snapshot(OWNER))

    def test_same_exact_overlapping_source_uses_one_stream_separate_revisions(self):
        first=self.jobs.add_playlist(OWNER,'Primeira',SOURCE)['playlist']
        second=self.jobs.add_playlist(OTHER,'Segunda',SOURCE)['playlist']
        self.assertTrue(self.jobs.process_one())
        self.assertTrue(self.jobs.process_one())
        self.assertEqual(self.calls,[SOURCE])
        previous=self.jobs.store.summary(first)['version']
        retained=self.jobs.store.summary(second)['version']
        self.assertNotEqual(previous,retained)
        self.assertIsNone(self.jobs.store.playback_url(first,retained,1))
        self.jobs.remove_playlist(OWNER,first)
        self.jobs.store.collect_inactive()
        self.assertEqual(self.jobs.store.playback_url(second,retained,1),'https://example.invalid/movie/credentials/1.mp4')

    def test_exact_source_rules_do_not_reuse_different_credentials_or_later_refresh(self):
        alternate=SOURCE.replace('upstream-fixture-secret','other-fixture-secret')
        self.jobs.enqueue(OWNER,SOURCE)
        self.jobs.enqueue(OTHER,alternate)
        self.assertTrue(self.jobs.process_one());self.assertTrue(self.jobs.process_one())
        self.assertCountEqual(self.calls,[SOURCE,alternate])
        self.jobs.enqueue(OTHER,SOURCE)
        self.assertTrue(self.jobs.process_one())
        self.assertEqual(self.calls[-1],SOURCE)
        self.assertEqual(len(self.calls),3)

    def test_complete_xtream_reuse_keeps_owner_context_and_never_probes_media(self):
        f=Fixture()
        jobs=CatalogJobs(self.directory/'xtream.db',opener=f.open,complete_xtream=True)
        self.addCleanup(jobs.close)
        first=jobs.add_playlist(OWNER,'Primeira',XTREAM)['playlist']
        second=jobs.add_playlist(OTHER,'Segunda',XTREAM)['playlist']
        self.assertTrue(jobs.process_one())
        before=list(f.calls)
        self.assertTrue(jobs.process_one())
        self.assertEqual(len(before),7)
        self.assertEqual(f.calls,before)
        a=jobs.direct_source(first)[0];b=jobs.direct_source(second)[0]
        self.assertNotEqual(a,b)
        self.assertIsNone(jobs.direct.snapshot_summary(first,b))
        self.assertEqual(jobs.direct.snapshot_summary(second,b)['total'],9)
        jobs.remove_playlist(OWNER,first)
        self.assertEqual(jobs.direct.snapshot_summary(second,b)['total'],9)

    def test_queued_activation_cannot_charge_or_publish_before_commit(self):
        license=self.directory/'lic.db'
        with contextlib.closing(sqlite3.connect(license)) as db:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('CREATE TABLE ledger(device PRIMARY KEY)')
            db.commit()
            db.execute('ATTACH DATABASE ? AS media',(self.jobs.store.path,))
            db.execute('BEGIN IMMEDIATE')
            job=self.jobs.queue_activation(db,OWNER,SOURCE)
            self.assertFalse(self.jobs.has_saved_playlist(db,OWNER))
            db.commit()
            self.assertIsNone(db.execute('SELECT device FROM ledger').fetchone())
        self.jobs.activation_db_path=license
        def commit_error(db,job):
            db.execute('INSERT INTO license.ledger VALUES (?)',(job['owner'],))
            raise ValueError('not authorized')
        self.jobs.activation_commit=commit_error
        self.assertTrue(self.jobs.process_one())
        self.assertEqual(self.jobs.status(OWNER,job['id'])['state'],'failed')
        self.assertIsNone(self.jobs.store.summary(OWNER)['version'])
        with contextlib.closing(sqlite3.connect(license)) as db:
            db.row_factory=sqlite3.Row
            self.assertIsNone(db.execute('SELECT device FROM ledger').fetchone())
            db.execute('ATTACH DATABASE ? AS media',(self.jobs.store.path,))
            db.execute('BEGIN IMMEDIATE')
            again=self.jobs.queue_activation(db,OWNER,SOURCE)
            db.commit()
        self.jobs.activation_commit=lambda db,job:db.execute('INSERT INTO license.ledger VALUES (?)',(job['owner'],))
        self.assertTrue(self.jobs.process_one())
        self.assertEqual(self.jobs.status(OWNER,again['id'])['state'],'ready')
        with contextlib.closing(sqlite3.connect(license)) as db:
            self.assertEqual(db.execute('SELECT device FROM ledger').fetchone()[0],OWNER)


if __name__=='__main__':unittest.main()

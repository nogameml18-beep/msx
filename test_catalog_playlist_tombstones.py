"""Deletion revokes a revision atomically; physical reclamation stays bounded."""
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from catalog_jobs import CatalogJobs
from home_snapshot import HomeCache
from playlist_sync_http import catalog_sync

OWNER='ABCDEF1234'
OTHER='123456ABCD'
URL='https://list.example.invalid/long.m3u'
TRANSIENT='https://list.example.invalid/slow.m3u'
ART='https://image.tmdb.org/t/p/w500/fixture.jpg'


def m3u(count=2):
    return b'#EXTM3U\n'+b''.join(
        (f'#EXTINF:-1 group-title="Canais",Canal {i}\nhttps://list.example.invalid/live/{i}.ts\n').encode()
        for i in range(count))


class PlaylistTombstoneTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'catalog.db'
        self.count=2
        self.calls=[]
        self.jobs=CatalogJobs(self.path,opener=self.open)
        self.addCleanup(self.jobs.close)

    @contextlib.contextmanager
    def open(self,url):
        self.calls.append(url)
        yield io.BytesIO(m3u(self.count))

    def publish(self,device,name,url=URL):
        job=self.jobs.add_playlist(device,name,url)
        self.assertTrue(self.jobs.process_one())
        return job['playlist']

    def test_owned_selected_deletion_tombstones_and_promotes_ready(self):
        first=self.publish(OWNER,'A antiga')
        second=self.publish(OWNER,'Reserva')
        foreign=self.publish(OTHER,'De outro cliente')
        self.jobs.select_playlist(OWNER,first)
        before=self.jobs.android_playlist_snapshot(OWNER)[1]
        old=self.jobs.store.summary(first)['version']
        with self.assertRaises(ValueError):
            self.jobs.remove_playlist(OTHER,first)
        old_job=self.jobs.enqueue(first,URL)
        rows=self.jobs.remove_playlist(OWNER,first)
        self.assertEqual([(row['id'],row['selected']) for row in rows],[(second,True)])
        self.assertGreater(self.jobs.android_playlist_snapshot(OWNER)[1],before)
        self.assertIsNone(self.jobs.status(first,old_job['id']))
        self.assertIsNone(self.jobs.store.playback_url(first,old,1))
        with self.assertRaises(ValueError):self.jobs.enqueue(first,URL)
        with self.assertRaises(ValueError):self.jobs.select_playlist(OWNER,first)
        with self.assertRaises(ValueError):self.jobs.refresh_selected(OWNER,expected_owner=first,expected_revision=old)
        self.assertEqual(catalog_sync(self.jobs,OWNER,start=True)['sync_revision'],
                         self.jobs.store.summary(second)['version'])
        self.assertFalse(self.jobs.process_one())
        self.assertEqual(self.jobs.store.collect_inactive(),2)
        with self.jobs.store.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT device,playlist_revision FROM catalog_playlist_tombstones WHERE owner=?',(first,)).fetchone()),
                             (OWNER,self.jobs.android_playlist_snapshot(OWNER)[1]))
            self.assertFalse(db.execute('SELECT 1 FROM catalog_versions WHERE owner=?',(first,)).fetchone())
            self.assertFalse(db.execute('SELECT 1 FROM m3u_refresh_sources WHERE owner=?',(first,)).fetchone())
            self.assertEqual(db.execute('SELECT count(*) FROM shared_metadata').fetchone()[0],2)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        self.assertEqual(self.jobs.store.summary(foreign)['count'],2)

    def test_in_flight_m3u_cannot_recreate_removed_owner(self):
        started=threading.Event(); release=threading.Event()
        @contextlib.contextmanager
        def paused(_url):
            started.set()
            if not release.wait(3):raise AssertionError('teste não liberou resposta')
            yield io.BytesIO(m3u())
        self.jobs.opener=paused
        pending=self.jobs.add_playlist(OWNER,'Removida durante download',TRANSIENT,apply=True)
        outcomes=[]
        thread=threading.Thread(target=lambda:outcomes.append(self.jobs.process_one()))
        thread.start()
        try:
            self.assertTrue(started.wait(3))
            self.assertEqual(self.jobs.remove_playlist(OWNER,pending['playlist']),[])
        finally:
            release.set();thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(outcomes,[True])
        with self.jobs.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM catalog_versions').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM android_pending_playlist_apply').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM import_jobs').fetchone()[0],0)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_in_flight_direct_cannot_publish_deleted_provider(self):
        started=threading.Event(); release=threading.Event()
        def paused_probe(_source):
            started.set()
            if not release.wait(3):raise AssertionError('teste não liberou resposta')
        self.jobs.direct.probe=paused_probe
        self.jobs.direct.categories=lambda *_: []
        pending=self.jobs.add_playlist(OWNER,'Xtream removido',
            'https://list.example.invalid/get.php?username=example&password=sample&type=m3u_plus')
        outcomes=[]
        thread=threading.Thread(target=lambda:outcomes.append(self.jobs.process_one()))
        thread.start()
        try:
            self.assertTrue(started.wait(3))
            self.assertEqual(self.jobs.remove_playlist(OWNER,pending['playlist']),[])
        finally:
            release.set();thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(outcomes,[True])
        self.assertIsNone(self.jobs.direct_source(pending['playlist']))
        with self.jobs.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM xtream_sync_meta').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM import_jobs').fetchone()[0],0)

    def test_primary_revocation_is_atomic_with_legacy_removal_and_prevents_old_stage(self):
        old=self.jobs.primary_deletion_revision(OWNER)
        with contextlib.closing(sqlite3.connect(Path(self.path.parent)/'license.db')) as db:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('CREATE TABLE devices(code TEXT PRIMARY KEY,playlist TEXT NOT NULL)')
            db.execute('INSERT INTO devices VALUES (?,?)',(OWNER,'["legacy"]'))
            db.commit()
            db.execute('ATTACH DATABASE ? AS media',(str(self.path),))
            db.execute('BEGIN IMMEDIATE')
            self.jobs.remove_playlist(OWNER,OWNER,allow_legacy=True,db=db)
            db.execute("UPDATE devices SET playlist='[]' WHERE code=?",(OWNER,))
            db.rollback()
            self.assertEqual(self.jobs.primary_deletion_revision(OWNER),old)
            self.assertEqual(db.execute('SELECT playlist FROM devices').fetchone()[0],'["legacy"]')
            db.execute('BEGIN IMMEDIATE')
            self.jobs.remove_playlist(OWNER,OWNER,allow_legacy=True,db=db)
            db.execute("UPDATE devices SET playlist='[]' WHERE code=?",(OWNER,))
            db.commit()
            self.jobs.finish_playlist_removal(OWNER,OWNER)
            self.assertTrue(self.jobs.primary_removed(OWNER))
            with self.assertRaises(ValueError):
                self.jobs.store.import_stream(OWNER,io.BytesIO(m3u()),stage_only=True,
                    stage_guard=lambda c:self.jobs.require_primary_deletion_revision(c,OWNER,old))
            # Readicionar do zero pelo painel enfileira (publicação reativa);
            # a revisão excluída continua revogada até lá.
            readd=self.jobs.enqueue(OWNER,URL)
            self.assertEqual(readd['state'],'queued')
            self.assertTrue(self.jobs.primary_removed(OWNER))
            with self.assertRaises(ValueError):
                self.jobs.direct._cached(OWNER,'old',{'source':'legacy'},'get_live_categories')
            self.assertEqual(db.execute('SELECT playlist FROM devices').fetchone()[0],'[]')

    def test_compaction_actually_shrinks_database_without_copying_others(self):
        self.count=6000
        owner=self.publish(OWNER,'Grande')
        self.count=2
        other=self.publish(OTHER,'Mantida')
        before=self.path.stat().st_size
        self.jobs.remove_playlist(OWNER,owner)
        self.assertEqual(self.jobs.store.collect_inactive(),6000)
        self.assertLess(self.path.stat().st_size,before)
        self.assertEqual(self.jobs.store.summary(other)['count'],2)

    def test_home_purge_clears_retired_disk_entries_and_inflight_work(self):
        cache=HomeCache(self.path.parent/'home')
        self.addCleanup(cache.workers.shutdown)
        item={'id':'2','name':'Filme','kind':'movie','logo':ART}
        owner_key=(OWNER,'retired','m3u','movie')
        legacy_key=(OWNER,'legacy-digest','legacy:family','movie')
        other_key=(OTHER,'other','m3u','movie')
        cache._save(owner_key,(cache.clock(),[item],60))
        cache._save(other_key,(cache.clock(),[item],60))
        # Unmarked v2 snapshots can still be unlinked by their exact legacy key.
        cache._file(legacy_key).write_text(json.dumps({'at':cache.clock(),'rows':[item]}))
        staged=(OWNER,'stage','m3u','movie')
        started=threading.Event(); release=threading.Event()
        def slow():
            started.set()
            if not release.wait(3):raise AssertionError('teste não liberou a capa')
            return [item],None
        cache.request(staged,slow)
        try:
            self.assertTrue(started.wait(3))
            cache.purge(OWNER,('legacy-digest',))
        finally:release.set();cache.workers.shutdown()
        self.assertFalse(cache._file(owner_key).exists())
        self.assertFalse(cache._file(legacy_key).exists())
        self.assertFalse(cache._file(staged).exists())
        self.assertNotIn(staged,cache.rows)
        self.assertTrue(cache._file(other_key).exists())


if __name__=='__main__':unittest.main()

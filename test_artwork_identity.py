"""Provider artwork identities must not leak from unrelated/adult entries."""
import io
import json
import time
from pathlib import Path
import tempfile
import unittest
from catalog_store import CatalogStore
from artwork_thumbs import playlist_candidates
from home_snapshot import HomeCache

OPAQUE='https://art.invalid/covers/x4a7f.jpg'
ANIME='https://art.invalid/covers/anime.jpg'
LIVE='https://art.invalid/covers/live-action.jpg'
GENERIC='https://art.invalid/covers/sex.jpg'

def fixture(rows):
    return io.BytesIO(('#EXTM3U\n'+''.join(
        f'#EXTINF:-1 group-title="{group}" tvg-logo="{art}" {attrs},{name}\nhttps://example.invalid/{kind}/{i}.mp4\n'
        for i,(kind,group,name,art,attrs) in enumerate(rows,1))).encode())

class Identity(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=CatalogStore(Path(tmp.name)/'db.sqlite')
        self.rows=[
            ('series','Animes','One Piece (1999) S01E01',OPAQUE,''),
            ('series','Animes','One Piece (1999) S01E02',OPAQUE,''),
            ('series','Animes','One Piece [L] (1999) S01E01',ANIME,''),
            ('series','Animes','One Piece [L] (1999) S01E02',ANIME,''),
            ('series','Live action','One Piece: A Série (2023) S01E01',LIVE,'series-poster="'+LIVE+'"'),
            ('series','Adultos','Adult programme S01E01',OPAQUE,''),
            ('series','Adultos','Adult programme S01E02',OPAQUE,''),
            ('movie','Filmes','Other film',OPAQUE,''),
            ('series','Séries','Other show S01E01',GENERIC,'series-poster="'+GENERIC+'"'),
        ]
        self.rev=self.store.import_stream('user',fixture(self.rows))['version']

    def test_grid_and_home_recover_only_verified_variant_and_preserve_playback(self):
        grid=self.store.vod_browse('user',self.rev,'series','Animes',parental_filter=True,relay_art=True)
        cards={r['seq']:r for r in grid['items']}
        self.assertEqual(set(cards),{1,3})
        self.assertEqual(cards[1]['_relay_logo'],ANIME)
        self.assertEqual(cards[3]['_relay_logo'],ANIME)
        page=self.store.page('user',kind='series',group_series=True,parental_filter=True,include_relay_art=True,home_metadata=True)['items']
        by_seq={r['seq']:r for r in page}
        self.assertEqual(by_seq[1]['_relay_logo'],ANIME)
        self.assertEqual(by_seq[5]['_relay_logo'],LIVE)
        self.assertEqual(self.store.item_metadata('user',self.rev,1,kind='series')['_relay_logo'],ANIME)
        self.assertEqual(self.store.playback_url('user',self.rev,1),'https://example.invalid/series/1.mp4')

    def test_same_revision_adult_art_cannot_leak_on_movies_or_metadata(self):
        card=self.store.vod_browse('user',self.rev,'movie','Filmes',relay_art=True)['items'][0]
        self.assertNotIn(OPAQUE,playlist_candidates(card))
        item=self.store.item_metadata('user',self.rev,8,kind='movie')
        self.assertNotIn(OPAQUE,playlist_candidates(item))
        selected,related=self.store.movie_metadata('user',self.rev,8)
        self.assertNotIn(OPAQUE,playlist_candidates(selected))
        self.assertFalse(any(OPAQUE in playlist_candidates(r) for r in related))

    def test_generic_adult_art_is_not_an_accepted_catalogue_candidate(self):
        self.assertEqual(playlist_candidates({'kind':'series','logo':GENERIC}),[])
        self.assertEqual(playlist_candidates({'kind':'series','logo':ANIME}),[ANIME])
        self.assertEqual(playlist_candidates({'kind':'series','logo':'https://art.invalid/covers/sexual-education-real-poster.jpg'}),['https://art.invalid/covers/sexual-education-real-poster.jpg'])

    def test_other_lists_and_unknown_year_do_not_borrow_art(self):
        rows=[
            ('series','Family','Other title S01E01',OPAQUE,''),
            ('series','Family','Other title S01E02',OPAQUE,''),
            ('series','Family','Unknown S01E01',GENERIC,''),
            ('series','Family','Unknown S01E02',GENERIC,''),
            ('series','Family','Unknown [L] S01E01',ANIME,''),
            ('series','Family','Unknown [L] S01E02',ANIME,'')]
        newer=self.store.import_stream('other',fixture(rows))['version']
        cards={r['seq']:r for r in self.store.vod_browse('other',newer,'series','Family',relay_art=True)['items']}
        self.assertEqual(cards[1]['_relay_logo'],OPAQUE)
        self.assertEqual(cards[3]['_relay_logo'],'')
        self.assertEqual(cards[5]['_relay_logo'],ANIME)


    def test_episode_art_and_pre_policy_home_snapshot_are_not_resurrected(self):
        episodes=self.store.series_episodes('user',self.rev,1,relay_art=True)
        self.assertTrue(episodes)
        self.assertFalse(any(OPAQUE in playlist_candidates(r) for r in episodes))
        with tempfile.TemporaryDirectory() as directory:
            cache=HomeCache(directory=directory)
            self.addCleanup(cache.workers.shutdown)
            key=('user',self.rev,'m3u:family','series')
            cache._file(key).write_text(json.dumps({'home_policy':3,'at':time.time(),
                'rows':[{'kind':'series','id':'1','name':'One Piece','category':'Animes','logo':OPAQUE}]}))
            self.assertIsNone(cache._load(key))

    def test_ambiguous_same_year_variants_are_not_guessed(self):
        rows=[
            ('series','Animes','Another (1999) S01E01',GENERIC,''),
            ('series','Animes','Another (1999) S01E02',GENERIC,''),
            ('series','Animes','Another [L] (1999) S01E01',ANIME,'series-poster="'+ANIME+'"'),
            ('series','Animes','Another [DUB.] (1999) S01E01',LIVE,'series-poster="'+LIVE+'"')]
        rev=self.store.import_stream('other',fixture(rows))['version']
        cards={r['seq']:r for r in self.store.vod_browse('other',rev,'series','Animes',relay_art=True)['items']}
        self.assertEqual(cards[1]['_relay_logo'],'')

    def test_existing_cards_repair_without_rebuilding_membership(self):
        from unittest.mock import patch
        with self.store.connect() as db:
            storage=self.store._active(db,'user')['storage_id']
            db.execute('DELETE FROM catalog_artwork_ready WHERE version=?',(storage,))
            db.execute('UPDATE catalog_series_cards SET poster=? WHERE version=? AND seq=1',(OPAQUE,storage))
            before=[tuple(row) for row in db.execute('SELECT seq,identity,category,title,year FROM catalog_series_cards WHERE version=? ORDER BY seq',(storage,))]
        with patch.object(self.store,'_build_series_cards',side_effect=AssertionError('must not rebuild episode grouping')):
            cards=self.store.vod_browse('user',self.rev,'series','Animes',relay_art=True)['items']
        self.assertEqual(cards[0]['_relay_logo'],ANIME)
        with self.store.connect() as db:
            after=[tuple(row) for row in db.execute('SELECT seq,identity,category,title,year FROM catalog_series_cards WHERE version=? ORDER BY seq',(storage,))]
            self.assertEqual(before,after)
        self.assertEqual(self.store.playback_url('user',self.rev,1),'https://example.invalid/series/1.mp4')

    def test_contended_repair_serves_content_without_old_art_and_retries(self):
        from threading import Event
        from unittest.mock import patch
        import catalog_store
        with self.store.connect() as db:
            storage=self.store._active(db,'user')['storage_id']
            db.execute('DELETE FROM catalog_artwork_ready WHERE version=?',(storage,))
            db.execute('UPDATE catalog_series_cards SET poster=? WHERE version=? AND seq=1',(OPAQUE,storage))
        release=Event()
        started=Event()
        real=self.store._build_artwork_guard
        def repair(db,version):
            started.set()
            if not release.wait(3):raise AssertionError('test did not release repair')
            return real(db,version)
        with patch.object(self.store,'_build_artwork_guard',side_effect=repair):
            with self.store.connect() as writer:
                writer.execute('BEGIN IMMEDIATE')
                before=time.monotonic()
                rows=self.store.vod_browse('user',self.rev,'series','Animes',relay_art=True)['items']
                self.assertLess(time.monotonic()-before,.75)
                self.assertTrue(rows[0]['_artwork_guard_pending'])
                self.assertNotIn(OPAQUE,playlist_candidates(rows[0]))
                self.assertEqual(rows[0]['seq'],1)
            self.assertTrue(started.wait(2))
            release.set()
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                with self.store.connect() as db:
                    if db.execute('SELECT 1 FROM catalog_artwork_ready WHERE version=?',(storage,)).fetchone():break
                time.sleep(.02)
            else:self.fail('background repair did not complete')
        rows=self.store.vod_browse('user',self.rev,'series','Animes',relay_art=True)['items']
        self.assertEqual(rows[0]['_relay_logo'],ANIME)
        self.assertNotIn('_artwork_guard_pending',rows[0])

    def test_pending_art_repair_never_writes_a_warm_disk_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            cache=HomeCache(directory=directory,retry=1)
            self.addCleanup(cache.workers.shutdown)
            key=('user',self.rev,'m3u:family','series')
            pending={'id':1,'name':'Series','kind':'series','category':'Animes','_artwork_guard_pending':True}
            rows,_,_=cache.request(key,lambda:([pending],None),wait=1)
            self.assertTrue(rows)
            cache.workers.shutdown()
            self.assertFalse(list(Path(directory).glob('*.json')))
            self.assertEqual(cache.rows[key][2],1)

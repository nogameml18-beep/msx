"""Real streaming-index regression: browse one series, play original episodes."""
import io
import tempfile
import unittest
from pathlib import Path
from catalog_store import CatalogStore
from movie_details import episode_metadata

def fixture(rows):
    return io.BytesIO(('#EXTM3U\n'+''.join(
        f'#EXTINF:-1 group-title="{group}" {attrs},{name}\nhttps://example.invalid/series/{n}.mp4\n'
        for n,(group,name,attrs) in enumerate(rows,1))).encode())

class Cards(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=CatalogStore(Path(self.tmp.name)/'db.sqlite')
        self.rows=[
            ('A','Bluey Fancy Restaurant','tvg-name="Bluey S02E17" tvg-logo="https://art.invalid/ep17.jpg" series-cover="https://art.invalid/bluey.jpg"'),
            ('A','Bluey S02E02','tvg-logo="https://art.invalid/ep2.jpg"'),
            ('B','Bluey S02E02 [FHD]','tvg-logo="https://art.invalid/ep2.jpg"'),
            ('A','Remake (2011) S01E01','tvg-logo="https://art.invalid/frame1.jpg"'),
            ('A','Remake (2021) S01E02','tvg-logo="https://art.invalid/frame2.jpg"'),
            ('A','Alias A S01E01','series-id="8" tvg-logo="https://art.invalid/p.jpg"'),
            ('A','Alias B S01E02','series-id="8" tvg-logo="https://art.invalid/p.jpg"'),
            ('A','Alias A S01E03','series-id="9" tvg-logo="https://art.invalid/other.jpg"'),
            ('A','Another show S01E01 [FHD]','tvg-logo="https://art.invalid/still.jpg"'),
            ('A','Another show S01E01 [4K]','tvg-logo="https://art.invalid/still.jpg"'),
            ('A','Ambiguous extra A','tvg-logo="https://art.invalid/a.jpg"'),
            ('A','Ambiguous extra B','tvg-logo="https://art.invalid/b.jpg"'),
        ]
        self.rev=self.store.import_stream('device',fixture(self.rows))['version']
    def cards(self,category='A'):
        return self.store.vod_browse('device',self.rev,'series',category,relay_art=True,limit=96)
    def test_grouping_coordinates_identity_and_art(self):
        result=self.cards()
        cards={r['seq']:r for r in result['items']}
        self.assertEqual(set(cards),{1,4,5,6,8,9,11,12})
        self.assertEqual(result['total'],8)
        self.assertEqual(cards[1]['name'],'Bluey')
        self.assertEqual(cards[1]['_relay_logo'],'https://art.invalid/bluey.jpg')
        self.assertEqual(cards[6]['_relay_logo'],'https://art.invalid/p.jpg')
        self.assertEqual(cards[9]['_relay_logo'],'') # repeated variant of SAME episode isn't poster evidence
        self.assertEqual((cards[4]['year'],cards[5]['year']),('2011','2021'))
        self.assertEqual([ep['seq'] for ep in self.store.series_episodes('device',self.rev,1)],[3,1])
        self.assertEqual([ep['seq'] for ep in self.store.series_episodes('device',self.rev,4)],[4])
        self.assertEqual([ep['seq'] for ep in self.store.series_episodes('device',self.rev,5)],[5])
        self.assertEqual([ep['seq'] for ep in self.store.series_episodes('device',self.rev,6)],[6,7])
        self.assertEqual([ep['seq'] for ep in self.store.series_episodes('device',self.rev,8)],[8])
        self.assertEqual(self.store.series_episodes('device',self.rev,1,relay_art=True)[1]['_relay_logo'],'https://art.invalid/ep17.jpg')
        self.assertEqual(self.store.item_metadata('device',self.rev,2,kind='series')['_relay_logo'],'https://art.invalid/bluey.jpg')
        self.assertEqual(self.store.playback_url('device',self.rev,2),'https://example.invalid/series/2.mp4')
        self.assertEqual(self.store.vod_browse('device',self.rev,'series','B')['total'],1)
        summary=self.store.summary('device',group_series=True)
        self.assertEqual(summary['count'],9)
        self.assertEqual(summary['raw_count'],12)
    def test_cursor_legacy_repair_and_deletion(self):
        page=self.store.page('device',kind='series',category='A',group_series=True,limit=2,include_relay_art=True)
        self.assertEqual([x['seq'] for x in page['items']],[1,4])
        next_page=self.store.page('device',kind='series',category='A',group_series=True,after=page['next'])
        self.assertEqual([x['seq'] for x in next_page['items']],[5,6,8,9,11,12])
        before=self.cards()
        with self.store.connect() as db:
            db.execute('DELETE FROM catalog_series_cards')
            db.execute('DELETE FROM catalog_series_ready')
        self.assertEqual(self.cards(),before)
        self.assertEqual(self.store.summary('device')['version'],self.rev)
        with self.store.connect() as db:
            db.execute('DELETE FROM catalog_active')
            db.execute('DELETE FROM catalog_versions')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM catalog_series_cards').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM catalog_series_ready').fetchone()[0],0)
    def test_recent_window_keeps_earlier_representatives_from_other_categories(self):
        rows=[('Z','Example S01E01','')]
        rows.extend(('A',f'Filler {n} S01E01','') for n in range(100))
        rows.append(('A','Example S01E02',''))
        revision=self.store.import_stream('device',fixture(rows))['version']
        data=self.store.vod_browse('device',revision,'series',recent_only=True,order='recent',limit=96)
        self.assertEqual(data['total'],96)
        self.assertEqual(len(data['items']),96)
        self.assertIn(1,[row['seq'] for row in data['items']])
        self.assertNotIn(102,[row['seq'] for row in data['items']])
        search=self.store.vod_browse('device',revision,'series',recent_only=True,query='Example')
        self.assertEqual([row['seq'] for row in search['items']],[1])

    def test_explicit_locator_parses_but_plain_tvg_name_is_not_invented(self):
        self.assertEqual(episode_metadata('Bluey Fancy Restaurant',{'tvg_name':'Bluey S02.E17'})[:3],('Bluey',2,17))
        self.assertEqual(episode_metadata('Show Temporada 2 Episódio 10')[:3],('Show',2,10))
        self.assertEqual(episode_metadata('Unknown',{'tvg_name':'Unrelated'})[:3],('',None,None))

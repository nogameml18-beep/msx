import io,json,tempfile,time,unittest
from catalog_store import CatalogStore
from vod_grouped_index import browse,variants,episodes,Pending
class GroupedVodTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=CatalogStore(self.tmp.name+'/catalog.db')
        with self.store.connect() as db:db.execute("INSERT INTO catalog_vod_group_optin VALUES ('owner')")
    def tearDown(self):self.tmp.cleanup()
    def load(self,rows,owner='owner'):
        data=['#EXTM3U']
        for i,(kind,cat,name,attrs) in enumerate(rows,1):
            data.extend((f'#EXTINF:-1 group-title="{cat}" {attrs},{name}',f'https://provider.invalid/{kind}/user/password/{i}.mp4'))
        return self.store.import_stream(owner,io.BytesIO(('\n'.join(data)+'\n').encode()))['version']
    def test_group_before_pagination_and_real_refs(self):
        rows=[('movie','Cinema','+ Velozes + Furiosos (2003) [HD]',''),('movie','Cinema','Amanhã (2022)',''),
              ('movie','Cinema','+ Velozes + Furiosos (2003) [FHD]',''),('movie','Legendados','+ Velozes + Furiosos (2003) [L] [4K]',''),
              ('movie','Cinema','+ Velozes + Furiosos (2010) [HD]',''),('movie','Cinema','#Natal [HD]',''),
              ('movie','Cinema','#Natal [L]',''),('movie','Cinema','+ Velozes + Furiosos (2003) Director Cut [4K]','')]
        rev=self.load(rows);whole=browse(self.store,'owner',rev,'movie',None,limit=100)
        self.assertEqual(whole['total'],6)
        pages=[browse(self.store,'owner',rev,'movie',None,limit=1,offset=i)['items'][0]['work_key'] for i in range(6)]
        self.assertEqual(pages,[row['work_key'] for row in whole['items']])
        picked=next(row for row in whole['items'] if row.get('year')=='2003' and row['name']=='+ Velozes + Furiosos')
        self.assertEqual(picked['variants_count'],3)
        self.assertEqual(browse(self.store,'owner',rev,'movie','Legendados')['total'],1)
        self.assertEqual(browse(self.store,'owner',rev,'movie',None,query='Velozes FHD')['total'],1)
        data=variants(self.store,'owner',rev,'movie',picked['seq']);sources=data['items']
        self.assertEqual([row['seq'] for row in sources],[1,3,4])
        self.assertEqual(sources[2]['variant_subtitles'],'legendado')
        self.assertEqual(data['anchor']['seq'],picked['seq'])
        self.assertEqual({row['alignment'] for row in sources},{'unknown'})
        self.assertNotIn('provider.invalid',json.dumps(data));self.assertNotIn('token',json.dumps(data))
        self.assertEqual(self.store.vod_browse('owner',rev,'movie')['total'],8)
    def test_distinct_ids_parental_and_episode_coordinates(self):
        rows=[('movie','Cinema','#Natal (2020) [FHD]','tmdb-id="123"'),('movie','Cinema','#Natal (2020) [L]','tmdb-id="456"'),
              ('movie','Cinema','#Natal (2020) [HD]',''),('movie','Adultos XXX','#Natal (2020) [4K]','tmdb-id="123"'),
              ('series','Anime','One Piece (1999) [HD] S01E01',''),('series','Anime','One Piece (1999) [L] S01E01',''),
              ('series','Anime','One Piece (1999) [L] S01E02',''),('series','Anime','One Piece (1999) [HD] S02E01',''),
              ('series','Séries','One Piece: A Série (2023) S01E01',''),('series','Séries','One Piece: A Série (2023) [L] S01E01','')]
        rev=self.load(rows)
        self.assertEqual(browse(self.store,'owner',rev,'movie',None,parental_filter=True)['total'],3)
        self.assertIsNone(variants(self.store,'owner',rev,'movie',4,parental_filter=True))
        self.assertEqual(len(variants(self.store,'owner',rev,'movie',1)['items']),1)
        self.assertEqual(browse(self.store,'owner',rev,'series',None)['total'],2)
        eps=episodes(self.store,'owner',rev,5)
        self.assertEqual([(e['season'],e['episode'],e['variants_count']) for e in eps],[('1','1',2),('1','2',1),('2','1',1)])
        same=variants(self.store,'owner',rev,'episode',6)
        self.assertEqual([r['seq'] for r in same['items']],[5,6]);self.assertEqual(same['episode_key'],eps[0]['episode_key'])
        with self.assertRaises(ValueError):variants(self.store,'foreign',rev,'episode',5)
        new=self.load(rows)
        with self.assertRaises(ValueError):variants(self.store,'owner',rev,'episode',5)
        self.assertEqual(episodes(self.store,'owner',new,5)[0]['work_key'],eps[0]['work_key'])
    def test_legacy_revision_retrofit_pending_then_ready(self):
        rev=self.load([('movie','Cinema','Filme (2020) [HD]',''),('movie','Cinema','Filme (2020) [4K]','')],owner='legacy')
        with self.assertRaises(Pending):browse(self.store,'legacy',rev,'movie',None)
        self.assertEqual(self.store.vod_browse('legacy',rev,'movie')['total'],2)
        for attempt in range(100):
            try:
                self.assertEqual(browse(self.store,'legacy',rev,'movie',None)['total'],1);break
            except Pending:time.sleep(.02)
        else:self.fail('background index did not publish')
        with self.store.connect() as db:self.assertTrue(db.execute("SELECT 1 FROM catalog_vod_group_optin WHERE owner='legacy'").fetchone())
if __name__=='__main__':unittest.main()

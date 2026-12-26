import io,json,tempfile,time,unittest
from catalog_store import CatalogStore
from vod_grouped_index import browse,variants,episodes,Pending
# The existing M3U runtime workflow exercises these VOD browse/Home regressions.
from test_premium_vod_artwork import PremiumArtTests,PremiumBrowseHTTPTests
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
    def test_long_episode_identity_and_old_revision_repair(self):
        rows=[('series','Anime','One Piece S01E999',''),
              ('series','Anime','One Piece S01E1027',''),
              ('series','Anime','One Piece S01E1028',''),
              ('series','Anime','One Piece S21E1000',''),
              ('series','Anime','One Piece T21E1001',''),
              ('series','Anime','One Piece 21x1002',''),
              ('series','Anime','One Piece S00E1003',''),
              ('series','Anime','One Piece: A Série S01E1001','')]
        rev=self.load(rows)
        self.assertEqual(browse(self.store,'owner',rev,'series',None)['total'],2)
        expected=[('0','1003'),('1','999'),('1','1027'),('1','1028'),('21','1000'),('21','1001'),('21','1002')]
        self.assertEqual([(r['season'],r['episode']) for r in episodes(self.store,'owner',rev,1)],expected)
        with self.store.connect() as db:
            db.execute("UPDATE catalog_versions SET kind_epoch=4")
            db.execute("DELETE FROM catalog_provider_metadata WHERE seq IN (2,3,4,5,6,7,8)")
        repaired=self.store.series_episodes('owner',rev,1)
        self.assertEqual([(r['season'],r['episode']) for r in repaired],expected)
        self.assertTrue(self.store.playback_item('owner',rev,2)['url'].endswith('/2.mp4'))
        for _ in range(100):
            try:
                self.assertEqual(browse(self.store,'owner',rev,'series',None)['total'],2)
                break
            except Pending:time.sleep(.025)
        else:self.fail('rebuild did not publish')
        self.assertEqual([(r['season'],r['episode']) for r in episodes(self.store,'owner',rev,1)],expected)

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

    def test_year_decorated_variant_and_ambiguity(self):
        rows=[
            ('movie','Aventura','007: Sem Tempo para Morrer','year="2021"'),
            ('movie','Filmes','007: Sem Tempo para Morrer (2021)',''),
            ('movie','Cinema','007: Sem Tempo para Morrer (2021) [4K]',''),
            ('movie','Cinema','007: Sem Tempo para Morrer (2021) [L]',''),
            ('movie','Cinema','007: Sem Tempo para Morrer (2021) [DUBLADO]',''),
            ('movie','Cinema','007: Sem Tempo para Morrer (2022)',''),
            ('movie','Cinema','007: Sem Tempo para Morrer (2021)','year="2023"'),
            ('movie','Adultos XXX','007: Sem Tempo para Morrer (2021) [HD]',''),
            ('movie','Cinema','Indefinido',''),
            ('movie','Cinema','Indefinido (2021)',''),
            ('movie','Cinema','Ambiguo (2021)',''),
            ('movie','Cinema','Ambiguo (2021)',''),
            ('movie','Cinema','Ambiguo','year="2021"'),
        ]
        rev=self.load(rows)
        sources=variants(self.store,'owner',rev,'movie',1)['items']
        self.assertEqual([r['seq'] for r in sources],[1,2,3,4,5])
        self.assertEqual(browse(self.store,'owner',rev,'movie','Filmes')['items'][0]['variants_count'],5)
        for seq in range(6,14):
            data=variants(self.store,'owner',rev,'movie',seq,parental_filter=False)
            self.assertEqual([r['seq'] for r in data['items']],[seq])
        raw=self.store.vod_browse('owner',rev,'movie')
        self.assertEqual(raw['total'],13)

    def test_explicit_category_variant_labels_and_unresolved_year(self):
        rows=[
            ('movie','FILMES','Obra','year="2021"'),
            ('movie','FILMES | LEGENDADOS','Obra','year="2021"'),
            ('movie','FILMES 4K','Obra','year="2021"'),
            ('movie','FILMES - DUBLADOS','Obra','year="2021"'),
            ('movie','FILMES | DUBLADOS','Obra',''),
            ('movie','FILMES | LEGENDADOS','Obra','year="2022"'),
            ('series','Séries','Exemplo (2021) S01E01',''),
            ('series','SÉRIES | LEGENDADAS','Exemplo (2021) S01E01',''),
            ('series','SÉRIES - DUBLADAS','Exemplo (2021) S01E02',''),
            ('series','SERIES FULL HD','Exemplo (2021) S01E02',''),
            ('series','SÉRIES | LEGENDADAS','Exemplo S01E01',''),
        ]
        rev=self.load(rows)
        sources=variants(self.store,'owner',rev,'movie',1)['items']
        self.assertEqual([r['seq'] for r in sources],[1,2,3,4])
        self.assertEqual(sources[1]['variant_subtitles'],'legendado')
        self.assertEqual(sources[2]['variant_quality'],'4K')
        self.assertEqual(sources[3]['variant_audio'],'dublado')
        self.assertEqual([r['seq'] for r in variants(self.store,'owner',rev,'movie',5)['items']],[5])
        self.assertEqual([r['seq'] for r in variants(self.store,'owner',rev,'movie',6)['items']],[6])
        eps=episodes(self.store,'owner',rev,7)
        self.assertEqual([(e['episode'],e['variants_count']) for e in eps],[('1',2),('2',2)])
        ep1=variants(self.store,'owner',rev,'episode',7)['items']
        ep2=variants(self.store,'owner',rev,'episode',9)['items']
        self.assertEqual(ep1[1]['variant_subtitles'],'legendado')
        self.assertEqual(ep2[0]['variant_audio'],'dublado')
        self.assertEqual(ep2[1]['variant_quality'],'Full HD')
        self.assertEqual([r['seq'] for r in variants(self.store,'owner',rev,'episode',11)['items']],[11])
        from vod_grouped_index import describe
        self.assertEqual(describe('movie','Obra','FILMES | Ação HD',{'year':'2021'},1)[10],'')
        self.assertEqual(describe('movie','Obra','FILMES | Não Legendados',{'year':'2021'},1)[12],'')

    def test_verified_id_or_exact_locator_bridges_missing_year_only(self):
        rows=[
            ('movie','Cinema','Família (1991)','tmdb-id="123"'),
            ('movie','Cinema','Família','tmdb-id="123"'),
            ('movie','Animação','Família (2019)','tmdb-id="456"'),
            ('movie','Cinema','Família',''),
            ('movie','Cinema','Conflito (1991)','tmdb-id="222"'),
            ('movie','Cinema','Conflito (2019)','tmdb-id="222"'),
            ('movie','Cinema','Conflito','tmdb-id="222"'),
            ('movie','Cinema','Fonte (1993)',''),
            ('movie','Cinema','Fonte',''),
            ('movie','Adultos XXX','Fonte',''),
            ('series','Séries','Exemplo (2021) S01E01','series-tmdb-id="555"'),
            ('series','Séries','Exemplo S01E01','series-tmdb-id="555"'),
            ('series','Séries','Exemplo S01E02','series-tmdb-id="555"'),
        ]
        data=['#EXTM3U']
        for i,(kind,cat,name,attrs) in enumerate(rows,1):
            locator=8 if i in (8,9,10) else 5 if i==7 else i
            if i<=4:attrs+=' tvg-logo="https://image.tmdb.org/t/p/w185/same.jpg"'
            data.extend((f'#EXTINF:-1 group-title="{cat}" {attrs},{name}',f'https://provider.invalid/{kind}/user/password/{locator}.mp4'))
        rev=self.store.import_stream('owner',io.BytesIO(('\n'.join(data)+'\n').encode()))['version']
        self.assertEqual([r['seq'] for r in variants(self.store,'owner',rev,'movie',1)['items']],[1,2])
        for seq in (3,4,5,6,7,10):
            self.assertEqual([r['seq'] for r in variants(self.store,'owner',rev,'movie',seq,parental_filter=False)['items']],[seq])
        self.assertEqual([r['seq'] for r in variants(self.store,'owner',rev,'movie',8)['items']],[8,9])
        self.assertEqual(variants(self.store,'owner',rev,'movie',8)['anchor']['variants_count'],2)
        from vod_grouped_index import annotate_home
        self.assertEqual(annotate_home(self.store,'owner',rev,[{'kind':'movie','seq':9}])[0]['variants_count'],2)
        row=next(r for r in browse(self.store,'owner',rev,'movie',None,parental_filter=True)['items'] if r['seq']==8)
        self.assertEqual(row['variants_count'],2)
        eps=episodes(self.store,'owner',rev,11)
        self.assertEqual([(e['episode'],e['variants_count']) for e in eps],[('1',2),('2',1)])
        ep=variants(self.store,'owner',rev,'episode',11,limit=1)
        self.assertEqual(ep['variants_count'],2)
        self.assertEqual(ep['items'][0]['variants_count'],2)
        self.assertEqual(ep['next'],1)
        self.assertEqual(self.store.vod_browse('owner',rev,'movie')['total'],10)

    def test_grouped_series_search_uses_verified_card_for_exact_work_not_selected_episode_still(self):
        rows=[
            ('series','Séries','Obra (2021) [HD] S01E01','series-id="123" series-poster="https://covers.example/series.jpg"'),
            ('series','Séries','Obra (2021) [4K] S01E01','series-id="123" tvg-logo="https://covers.example/episode-still.jpg"'),
            ('series','Séries','Outra (2021) [4K] S01E01','series-id="456" series-poster="https://covers.example/other.jpg"'),
            ('series','Adultos XXX','Obra (2021) [4K] S01E01','series-id="123" series-poster="https://covers.example/adult.jpg"'),
        ]
        rev=self.load(rows)
        result=browse(self.store,'owner',rev,'series','Séries',query='Obra 4K',parental_filter=True,relay_art=True)
        item=result['items'][0]
        self.assertEqual(item['seq'],2)
        self.assertEqual(item['_relay_logo'],'https://covers.example/series.jpg')
        self.assertNotIn('episode-still',json.dumps(item))
        self.assertNotIn('adult.jpg',json.dumps(item))
        from vod_grouped_index import annotate_home
        seed=[{'kind':'series','seq':2,'name':'Obra'}]
        self.assertNotIn('_relay_logo',annotate_home(self.store,'owner',rev,seed)[0])
        self.assertEqual(annotate_home(self.store,'owner',rev,seed,relay_art=True)[0]['_relay_logo'],'https://covers.example/series.jpg')

    def test_visited_provider_identity_joins_only_certified_exact_sources_and_rolls_back(self):
        from vod_grouped_index import certify_provider_identity,record_provider_identity
        rows=[
            ('movie','Cinema','Família (1991)',''),
            ('movie','Cinema','Família',''),
            ('movie','Cinema','Família (2019)',''),
            ('movie','Adultos XXX','Família',''),
        ]
        rev=self.load(rows)
        def proof(seq,year='1991',tmdb='123',declared=True):
            item=self.store.item_metadata('owner',rev,seq,kind='movie')
            doc={'name':'Família','releaseDate':year+'-01-01','tmdb_id':tmdb}
            return certify_provider_identity(item,doc,{'stream_id':seq} if declared else {},str(seq))
        first,bad=proof(2);self.assertFalse(bad);self.assertIsNotNone(first)
        self.assertTrue(record_provider_identity(self.store,'owner',rev,2,first))
        self.assertEqual(len(variants(self.store,'owner',rev,'movie',2)['items']),1)
        known,_=proof(1);self.assertTrue(record_provider_identity(self.store,'owner',rev,1,known))
        joined=variants(self.store,'owner',rev,'movie',1)
        self.assertEqual([r['seq'] for r in joined['items']],[1,2])
        self.assertEqual(joined['variants_count'],2)
        epoch=joined['vod_identity_epoch'];self.assertGreater(epoch,0)
        self.assertEqual([r['seq'] for r in variants(self.store,'owner',rev,'movie',3)['items']],[3])
        absent,_=proof(2,declared=False);self.assertIsNone(absent)
        adult,_=proof(4);self.assertIsNone(adult)
        self.assertFalse(record_provider_identity(self.store,'other',rev,2,first))
        self.assertFalse(record_provider_identity(self.store,'owner','old-revision',2,first))
        self.assertFalse(record_provider_identity(self.store,'owner',rev,2,first))
        self.assertEqual(variants(self.store,'owner',rev,'movie',1)['vod_identity_epoch'],epoch)
        # A later matching external ID may add an independent IMDb alias
        # without revoking the existing certified TMDB link.
        extended=dict(first,imdb='tt1234567')
        self.assertTrue(record_provider_identity(self.store,'owner',rev,2,extended))
        self.assertEqual(variants(self.store,'owner',rev,'movie',1)['variants_count'],2)
        # Even without a new date, an explicit changed ID invalidates a
        # previously certified physical source.
        changed,bad=certify_provider_identity(self.store.item_metadata('owner',rev,2,kind='movie'),
                    {'name':'Família','tmdb_id':'456'},{'stream_id':2},'2')
        self.assertFalse(bad);self.assertIsNotNone(changed)
        self.assertTrue(record_provider_identity(self.store,'owner',rev,2,changed))
        split=variants(self.store,'owner',rev,'movie',1)
        self.assertEqual([r['seq'] for r in split['items']],[1])
        self.assertEqual([r['seq'] for r in variants(self.store,'owner',rev,'movie',2)['items']],[2])
        self.assertGreater(split['vod_identity_epoch'],epoch)
        self.assertFalse(record_provider_identity(self.store,'owner',rev,2,first))
        # The stored row, not merely the caller's transformed title,
        # is authoritative even when the numeric locator happens to match.
        unrelated,_=certify_provider_identity({'kind':'movie','name':'Different'},
            {'name':'Different','year':'2019','tmdb_id':123},{'stream_id':3},'3')
        self.assertTrue(record_provider_identity(self.store,'owner',rev,3,unrelated))
        self.assertEqual(variants(self.store,'owner',rev,'movie',3)['variants_count'],1)
        self.assertEqual(self.store.vod_browse('owner',rev,'movie')['total'],4)

    def test_visited_identity_requires_physical_id_title_and_year_not_poster_fallback(self):
        from vod_grouped_index import certify_provider_identity
        item={'kind':'movie','name':'Obra (2021)','_provider_metadata':{}}
        info={'name':'Obra','releaseDate':'2021-01-01','tmdb_id':123}
        for changed,raw,expected,conflict in (
            (dict(info,name='Outra'),{'stream_id':9},'9',True),
            (dict(info,releaseDate='2022-01-01'),{'stream_id':9},'9',True),
            (dict(info),{'stream_id':10},'9',True),
            (dict(info),{},'9',False),
            ({'name':'Obra','releaseDate':'2021-01-01','poster':'https://image.tmdb.org/t/p/w185/foo.jpg'},{'stream_id':9},'9',False),
            (dict(info,name=''),{'stream_id':9},'9',False)):
            proof,bad=certify_provider_identity(item,changed,raw,expected)
            self.assertIsNone(proof);self.assertEqual(bad,conflict)
        series={'kind':'series','name':'Obra','_provider_metadata':{'series_id':'7'}}
        self.assertIsNone(certify_provider_identity(series,info,{},'7',episode_member=False)[0])
        self.assertIsNotNone(certify_provider_identity(series,info,{},'7',episode_member=True)[0])

    def test_visited_identity_survives_reopen_and_deferred_index_without_new_requests(self):
        from vod_grouped_index import certify_provider_identity,record_provider_identity
        rows=[('movie','Cinema','Fixture (2021)',''),('movie','Cinema','Fixture [4K]','')]
        rev=self.load(rows,owner='legacy')
        for seq in (1,2):
            item=self.store.item_metadata('legacy',rev,seq,kind='movie')
            proof,bad=certify_provider_identity(item,{'name':'Fixture','year':'2021','tmdb_id':123},{'stream_id':seq},str(seq))
            self.assertFalse(bad)
            self.assertTrue(record_provider_identity(self.store,'legacy',rev,seq,proof))
        reopened=CatalogStore(self.store.path)
        with self.assertRaises(Pending):browse(reopened,'legacy',rev,'movie',None)
        for _ in range(100):
            try:
                self.assertEqual(browse(reopened,'legacy',rev,'movie',None)['total'],1)
                self.assertEqual(variants(reopened,'legacy',rev,'movie',1)['variants_count'],2)
                break
            except Pending:time.sleep(.02)
        else:self.fail('background rebuild missed persisted proof')

    def test_visited_identity_concurrent_details_and_busy_budget_are_bounded(self):
        from vod_grouped_index import certify_provider_identity,record_provider_identity
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from unittest.mock import patch
        rev=self.load([('movie','Cinema','Obra (2021)',''),('movie','Cinema','Obra',''),('movie','Cinema','Obra [4K]','')])
        proofs=[]
        for seq in (1,2,3):
            item=self.store.item_metadata('owner',rev,seq,kind='movie')
            proofs.append(certify_provider_identity(item,{'name':'Obra','year':'2021','tmdb_id':123},{'stream_id':seq},str(seq))[0])
        with self.store.connect() as lock:
            lock.execute('BEGIN IMMEDIATE')
            start=time.monotonic()
            self.assertFalse(record_provider_identity(self.store,'owner',rev,1,proofs[0]))
            self.assertLess(time.monotonic()-start,1.0)
        gate=Barrier(2)
        def write(seq):
            gate.wait()
            return record_provider_identity(self.store,'owner',rev,seq,proofs[seq-1])
        with ThreadPoolExecutor(max_workers=2) as pool:self.assertTrue(all(pool.map(write,(1,2))))
        self.assertEqual(variants(self.store,'owner',rev,'movie',1)['variants_count'],2)
        with patch('vod_grouped_index.MAX_IDENTITY_PROOFS',2):
            self.assertFalse(record_provider_identity(self.store,'owner',rev,3,proofs[2]))
            self.assertEqual(variants(self.store,'owner',rev,'movie',1)['variants_count'],2)
            self.assertEqual(variants(self.store,'owner',rev,'movie',3)['variants_count'],1)

    def test_old_algorithm_marker_retrofit_keeps_raw_revision(self):
        rev=self.load([('movie','A','Filme','year="2021"'),('movie','B','Filme (2021)','')])
        with self.store.connect() as db:
            db.execute('UPDATE catalog_vod_group_ready SET algorithm=1')
        with self.assertRaises(Pending):browse(self.store,'owner',rev,'movie',None)
        self.assertEqual(self.store.vod_browse('owner',rev,'movie')['total'],2)
        for attempt in range(100):
            try:
                self.assertEqual(browse(self.store,'owner',rev,'movie',None)['total'],1);break
            except Pending:time.sleep(.02)
        else:self.fail('background index did not publish')

    def test_xtream_staged_index_and_bounded_episode_sources(self):
        import contextlib,sqlite3
        from test_xtream_sync import Fixture
        from xtream_sync import lookup_snapshot,lookup_summary,migrate_snapshot,save_snapshot
        from vod_grouped_index import xtream_indexed,xtream_work_sources,xtream_grouped_episodes,xtream_episode_variants
        f=Fixture()
        for action in ('get_vod_streams','get_series'):
            for row,label in zip(f.answers[(action,'')],('HD','FHD','L')):
                row['name']='Filme (2003) ['+label+']' if action=='get_vod_streams' else 'Série (2020) ['+label+']'
        movies=f.answers[('get_vod_streams','')]
        movies[0].update(name='Filme',tmdb_id=123)
        movies[1].update(name='Filme (2003)',tmdb_id=123)
        movies[2].update(name='Filme (2003)')
        f.answers[('get_vod_categories','')][1]['category_name']='FILMES | LEGENDADOS'
        f.answers[('get_series_categories','')][1]['category_name']='SÉRIES - DUBLADAS'
        f.answers[('get_series','')][2].update(name='Série (2020)')
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE direct_playlists(owner,revision,source)')
            db.execute('CREATE TABLE catalog_vod_group_optin(owner PRIMARY KEY)')
            db.execute("INSERT INTO catalog_vod_group_optin VALUES ('owner')")
            migrate_snapshot(db);db.commit()
            @contextlib.contextmanager
            def connect():
                with db:yield db
            staged=f.run(db=db,owner='owner',revision='r1')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM xtream_vod_group_ready').fetchone()[0],2)
            save_snapshot(db,'owner','r1',staged)
            db.execute("INSERT INTO direct_playlists VALUES ('owner','r1','protected')");db.commit()
            direct=f.adapter
            direct.snapshot_lookup=lambda owner,rev,action,params:lookup_snapshot(connect,owner,rev,action,params)
            direct.snapshot_summary=lambda owner,rev:lookup_summary(connect,owner,rev)
            before=list(f.calls)
            response=direct.vod_browse('owner','r1',f.source,'movie',vod_groups=True)
            self.assertEqual((response['total'],response['catalog_total'],response['vod_groups']),(1,1,True))
            self.assertEqual([c['count'] for c in response['categories']],[1,1])
            self.assertEqual(direct.vod_browse('owner','r1',f.source,'movie',vod_groups=True,query='legendado')['total'],1)
            self.assertEqual(direct.vod_browse('owner','r1',f.source,'movie')['total'],3)
            index=xtream_indexed(direct,'owner','r1','movie');names={'1':'One','2':'FILMES | LEGENDADOS'}
            page=xtream_work_sources(index,names,'1','1',limit=1)
            self.assertEqual(page['anchor']['id'],'1');self.assertEqual(page['next'],1)
            self.assertEqual(page['variants_count'],3);self.assertEqual(page['items'][0]['variants_count'],3)
            group_sources=xtream_work_sources(index,names,'2','3')['items']
            self.assertEqual({r['id'] for r in group_sources},{'1','2','3'})
            self.assertEqual(next(r for r in group_sources if r['id']=='3')['variant_subtitles'],'legendado')
            self.assertEqual(f.calls,before)
            from vod_grouped_index import xt_ready,xt_build,GROUP_ALGORITHM
            self.assertTrue(xt_ready(db,index.collection,'movie'))
            db.execute("UPDATE xtream_vod_group_ready SET algorithm=1 WHERE kind='movie'")
            db.commit()
            self.assertFalse(xt_ready(db,index.collection,'movie'))
            xt_build(db,index.collection,'movie',names,lambda conn:None)
            self.assertTrue(xt_ready(db,index.collection,'movie'))
            self.assertEqual(db.execute("SELECT algorithm FROM xtream_vod_group_ready WHERE kind='movie'").fetchone()[0],GROUP_ALGORITHM)
            self.assertEqual(direct.vod_browse('owner','r1',f.source,'movie',vod_groups=True)['total'],1)
            self.assertEqual(f.calls,before)
            real_cached=direct._cached;calls=[]
            def cached(owner,revision,source,action,**params):
                if action=='get_series_info':
                    ident=int(params['series_id']);calls.append(ident)
                    return {'info':{'name':'Série'},'episodes':{'1':[{'id':str(ident*10+1),'episode_num':1,'title':'Piloto [HD]'},{'id':str(ident*10+2),'episode_num':2,'title':'Segundo'}],
                        '2':[{'id':str(ident*10+3),'episode_num':1,'title':'Continuação'}]}}
                return real_cached(owner,revision,source,action,**params)
            direct._cached=cached
            eps=xtream_grouped_episodes(direct,'owner','r1',f.source,'1','1')
            self.assertEqual([(e['season'],e['episode'],e['variants_count']) for e in eps],[('1','1',3),('1','2',3),('2','1',3)])
            ep=xtream_episode_variants(direct,'owner','r1',f.source,'2','3','31')
            self.assertEqual(ep['anchor']['series_id'],'3');self.assertEqual({r['id'] for r in ep['items']},{'11','21','31'})
            self.assertEqual(ep['variants_count'],3);self.assertEqual(ep['anchor']['variants_count'],3)
            self.assertEqual(ep['episode_key'],eps[0]['episode_key'])
            self.assertNotIn('token',json.dumps(ep));self.assertNotIn('http',json.dumps(ep));self.assertEqual(set(calls),{1,2,3})
            db.execute("DELETE FROM direct_playlists WHERE owner='owner'")
            self.assertEqual(db.execute('SELECT COUNT(*) FROM xtream_vod_group_members').fetchone()[0],0)

if __name__=='__main__':unittest.main()

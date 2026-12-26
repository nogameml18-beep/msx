import unittest
from home_curator import rank, title_key


class HomeCuratorTests(unittest.TestCase):
    def test_rank_only_real_distinct_vod_with_https_art(self):
        def movie(n,title,**more):
            return dict(id=n,kind='movie',name=title,logo='https://images.example/p.jpg',**more)
        rows=[movie(1,'Duna [DUB] HD',rating=7),
              movie(2,'Duna [4K] [LEG]',rating=8),movie(3,'Duna 2 [HD]',rating=8),
              movie(4,'Drama',rating=9.2),movie(5,'Interstellar',year='2014'),
              {'id':6,'kind':'live','name':'Interestelar','logo':'https://images.example/p.jpg'},
              {'id':7,'kind':'movie','name':'Interestelar','logo':'http://images.example/p.jpg'}]
        result=rank(rows,'movie',{'duna':[(100,'')]},now=1_800_000_000)
        self.assertEqual([r['id'] for r in result[:2]],[2,5])
        self.assertEqual({r['id'] for r in result},{2,3,4,5})
        self.assertEqual(rows[1]['name'],'Duna [4K] [LEG]')
        self.assertEqual(title_key('Duna 2 [HD]'),'duna 2')

    def test_visible_missing_series_poster_advances_even_with_six_good_heroes_and_backdrop(self):
        from home_curator import HomeHeroWarmup
        from unittest.mock import patch,MagicMock
        from contextlib import ExitStack
        class Inline:
            def submit(self,work):work()
            def shutdown(self):pass
        now=[100.]
        warm=HomeHeroWarmup(clock=lambda:now[0])
        warm.workers.shutdown();warm.workers=Inline()
        self.addCleanup(warm.poster_workers.shutdown)
        rows=[dict(kind='series',id=i,name=f'Serie {i}',category='Series',logo=f'https://covers.example/good{i}.jpg') for i in range(6)]
        missing=dict(kind='series',id=6,name='Sem capa',category='Series',year='2021',backdrop='https://covers.example/good-wide.jpg')
        pending=dict(kind='series',id=7,name='Pendente',category='Series',logo='https://covers.example/pending.jpg')
        adult=dict(kind='series',id=8,name='Adulto',category='Adultos XXX')
        rows.extend((missing,pending,adult))
        scope=('device','owner','revision')
        cache=MagicMock()
        meta=MagicMock()
        meta.hero_art.return_value={'poster':'https://image.tmdb.org/t/p/w185/real.jpg','backdrop':'https://image.tmdb.org/t/p/w780/real.jpg'}
        def available(cache,sources,scope,**kw):return bool(sources and ('good' in sources[0] or 'image.tmdb.org' in sources[0]))
        def select(cache,sources,scope,**kw):
            if not sources:return '', 'none'
            if 'pending' in sources[0]:return sources[0], 'pending'
            return sources[0], 'playlist'
        with ExitStack() as st:
            st.enter_context(patch('media_delivery.thumbnail_enabled',return_value=True))
            st.enter_context(patch('media_delivery.EGRESS.allows',return_value=True))
            st.enter_context(patch('home_curator.hero_pool',return_value=rows))
            st.enter_context(patch('home_curator.top10',return_value=rows))
            st.enter_context(patch('artwork_thumbs.playlist_art_available',side_effect=available))
            st.enter_context(patch('artwork_thumbs.select_playlist_art',side_effect=select))
            self.assertTrue(warm.request(cache,scope,'series',rows,metadata=meta))
            meta.hero_art.assert_called_once_with('Sem capa','2021',series=True)
            response=dict(missing,poster_source='none',backdrop_source='playlist',backdrop_available=True)
            warm.apply_fallback(cache,scope,'series',response)
            self.assertEqual(response['poster_source'],'tmdb_fallback')
            self.assertEqual(response['logo'],'https://image.tmdb.org/t/p/w185/real.jpg')
            self.assertEqual(response['backdrop'],missing['backdrop'])
            foreign=dict(response,poster_source='none');foreign.pop('logo')
            warm.apply_fallback(cache,('device','owner','different'),'series',foreign)
            self.assertNotIn('logo',foreign)
            change=dict(missing,category='Different',poster_source='none',backdrop_source='playlist')
            warm.apply_fallback(cache,scope,'series',change)
            self.assertNotIn('logo',change)
            blocked=dict(missing,poster_source='none',poster_pending=True,artwork_pending=True,backdrop_source='playlist')
            warm.apply_fallback(cache,scope,'series',blocked)
            self.assertNotIn('logo',blocked)

    def test_missing_poster_never_queries_metadata_after_scope_is_invalid(self):
        from home_curator import HomeHeroWarmup
        from unittest.mock import patch,MagicMock
        from contextlib import ExitStack
        warm=HomeHeroWarmup()
        self.addCleanup(warm.workers.shutdown)
        self.addCleanup(warm.poster_workers.shutdown)
        meta=MagicMock()
        rows=[dict(kind='series',id=1,name='Obra',category='Series')]
        with ExitStack() as st:
            st.enter_context(patch('media_delivery.thumbnail_enabled',return_value=True))
            st.enter_context(patch('media_delivery.EGRESS.allows',return_value=True))
            self.assertFalse(warm.request(MagicMock(),('d','o','r'),'series',rows,metadata=meta,valid=lambda:False))
            meta.hero_art.assert_not_called()

    def test_missing_visible_rail_advances_three_per_round_without_reprobing_completed_items(self):
        from home_curator import HomeHeroWarmup
        from unittest.mock import patch,MagicMock
        from contextlib import ExitStack
        class Inline:
            def submit(self,work):work()
        now=[100.]
        warm=HomeHeroWarmup(clock=lambda:now[0])
        warm.workers.shutdown();warm.workers=Inline()
        self.addCleanup(warm.poster_workers.shutdown)
        rows=[dict(kind='series',id=i,name=f'Obra {i}',category='Series',year='2021') for i in range(10)]
        meta=MagicMock()
        meta.hero_art.return_value={'poster':'https://image.tmdb.org/t/p/w185/real.jpg'}
        def available(cache,sources,scope,**kw):return bool(sources)
        def select(cache,sources,scope,**kw):return (sources[0],'playlist') if sources else ('','none')
        with ExitStack() as st:
            st.enter_context(patch('media_delivery.thumbnail_enabled',return_value=True))
            st.enter_context(patch('media_delivery.EGRESS.allows',return_value=True))
            st.enter_context(patch('home_curator.hero_pool',return_value=rows))
            st.enter_context(patch('home_curator.top10',return_value=rows))
            st.enter_context(patch('artwork_thumbs.playlist_art_available',side_effect=available))
            st.enter_context(patch('artwork_thumbs.select_playlist_art',side_effect=select))
            for i,expected in enumerate((3,6,9,10)):
                self.assertTrue(warm.request(MagicMock(),('d','o','r'),'series',rows,metadata=meta))
                self.assertEqual(meta.hero_art.call_count,expected)
                if i<3:
                    self.assertTrue(warm.request(MagicMock(),('d','o','r'),'series',rows,metadata=meta))
                    self.assertEqual(meta.hero_art.call_count,expected)
                now[0]+=4
            self.assertFalse(warm.request(MagicMock(),('d','o','r'),'series',rows,metadata=meta))

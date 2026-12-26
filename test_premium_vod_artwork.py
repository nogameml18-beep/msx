import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image
from artwork_thumbs import ArtworkThumbs,ArtworkFailure,select_playlist_art,playlist_art_available
from premium_vod_artwork import PremiumVodArtwork, identity

def jpeg(size):
    out=io.BytesIO();Image.new('RGB',size,'#522783').save(out,'JPEG');return out.getvalue(),'image/jpeg'

class Inline:
    def submit(self,work):work()

class PremiumArtTests(unittest.TestCase):
    def setUp(self):
        self.warm=PremiumVodArtwork()
        self.warm.workers.shutdown();self.warm.workers=Inline()
        self.scope=('device','owner','revision')
        self.poster='https://image.tmdb.org/t/p/w185/poster.jpg'
        self.wide='https://image.tmdb.org/t/p/w780/wide.jpg'
        self.meta=MagicMock()
        self.meta.hero_art.return_value={'poster':self.poster,'backdrop':self.wide}
        self.calls=[]
        def fetch(target):
            self.calls.append(target.geturl())
            if 'rate' in target.path:raise ArtworkFailure(429,retry_after=120)
            if 'tiny' in target.path:return jpeg((100,150))
            if 'wide' in target.path:return jpeg((1280,720))
            return jpeg((500,750))
        self.cache=ArtworkThumbs(fetch=fetch)

    def test_real_dimensions_and_role_cache_are_distinct(self):
        tiny='https://covers.example.org/tiny.jpg'
        portrait='https://covers.example.org/poster.jpg'
        self.assertEqual(select_playlist_art(self.cache,[tiny],self.scope,verify=True,series_poster=True)[1],'playlist')
        self.assertEqual(select_playlist_art(self.cache,[tiny],self.scope,verify=True,premium=True)[1],'none')
        self.assertEqual(select_playlist_art(self.cache,[portrait],self.scope,verify=True,backdrop=True,premium=True)[1],'none')
        ref,state=select_playlist_art(self.cache,[self.wide],self.scope,verify=True,backdrop=True,premium=True)
        self.assertEqual(state,'playlist')
        self.assertIn('/w1280/',self.calls[-1])
        self.assertEqual(select_playlist_art(self.cache,[self.poster],self.scope,verify=True,premium=True)[1],'playlist')
        self.assertIn('/w500/',self.calls[-1])
        self.assertTrue(ref)

    def test_missing_and_bad_poster_persist_only_exact_scope_and_date(self):
        rows=[dict(kind='series',seq=1,name='Show (2021)',category='Séries',logo='https://covers.example.org/tiny.jpg',backdrop=self.wide),
              dict(kind='series',seq=2,name='Show (1990)',category='Séries',logo='https://covers.example.org/rate.jpg'),
              dict(kind='series',seq=3,name='Show',category='Séries'),
              dict(kind='series',seq=4,name='Other (2021)',category='Adultos XXX')]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'art.sqlite'
            self.assertTrue(self.warm.request(self.cache,self.scope,'series',rows,metadata=self.meta,path=path,wide=True))
            self.assertEqual([c.args[1] for c in self.meta.hero_art.call_args_list],['2021','1990'])
            pending=dict(rows[1],poster_source='none',poster_pending=True);pending.pop('logo')
            self.warm.apply(self.cache,self.scope,[pending],path=path,wide=True)
            self.assertNotIn('thumb',pending)
            row=dict(rows[0],poster_source='none',backdrop_source='playlist',backdrop_available=True)
            row.pop('logo')
            self.warm.apply(self.cache,self.scope,[row],path=path,wide=True)
            self.assertEqual(row['poster_source'],'tmdb_fallback')
            self.assertEqual(row['backdrop'],self.wide)
            replacement=PremiumVodArtwork();self.addCleanup(replacement.workers.shutdown)
            row2=dict(rows[0],poster_source='none');row2.pop('logo')
            replacement.apply(self.cache,self.scope,[row2],path=path,wide=True)
            self.assertEqual(row2['poster_source'],'tmdb_fallback')
            for scope in (('other','owner','revision'),('device','owner','new'),('device','different','revision')):
                foreign=dict(rows[0],poster_source='none');foreign.pop('logo')
                replacement.apply(self.cache,scope,[foreign],path=path,wide=True)
                self.assertNotIn('thumb',foreign)
            self.assertNotEqual(identity(self.scope,rows[0]),identity(self.scope,rows[1]))
            self.assertNotIn('https://image.tmdb.org/t/p/w500/poster.jpg',self.calls[:1])
            self.assertEqual(self.calls.count('https://covers.example.org/rate.jpg'),1)

    def test_330k_catalog_not_scanned_and_at_most_three_jobs(self):
        class Window:
            def __getitem__(self,key):
                self.assertion=key
                if key!=slice(None,24):raise AssertionError('unbounded read')
                return [dict(kind='series',seq=n,name=f'Serie {n} (2020)',category='Series') for n in range(24)]
        rows=Window()
        self.assertTrue(self.warm.request(self.cache,self.scope,'series',rows,metadata=self.meta))
        self.assertEqual(self.meta.hero_art.call_count,3)
        self.assertEqual(rows.assertion,slice(None,24))


class PremiumBrowseHTTPTests(unittest.TestCase):
    from test_catalog_api import ApiTests as fixture
    setUp=fixture.setUp
    tearDown=fixture.tearDown
    post=fixture.post

    def test_series_browse_warms_missing_poster_and_explicit_hero(self):
        import server
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device['code'],))
        manifest='#EXTM3U\n#EXTINF:-1 group-title="Séries",Show (2021) S01E01\nhttps://example.invalid/series/sample/user/100.mp4\n'
        version=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(manifest.encode()))['version']
        cache=ArtworkThumbs(fetch=lambda u:jpeg((1280,720) if 'wide' in u.path else (500,750)))
        warm=PremiumVodArtwork();warm.workers.shutdown();warm.workers=Inline()
        with patch.object(server,'ARTWORK_THUMBS',cache),patch('premium_vod_artwork.PREMIUM_VOD_ARTWORK',warm),patch.object(server.MOVIE_METADATA,'hero_art',return_value={'poster':'https://image.tmdb.org/t/p/w185/poster.jpg','backdrop':'https://image.tmdb.org/t/p/w780/wide.jpg'}):
            body=dict(token=device['token'],version=version,kind='series',premium_artwork=True,artwork_thumbs=True)
            status,first,_=self.post('/api/device/catalog/vod-browse',body)
            self.assertEqual(status,200,first)
            self.assertEqual(first['total'],1)
            status,second,_=self.post('/api/device/catalog/vod-browse',body)
            self.assertEqual(status,200,second)
            row=second['items'][0]
            self.assertEqual(row['poster_source'],'tmdb_fallback',row)
            self.assertTrue(row.get('poster_available'))
            self.assertEqual(row['seq'],first['items'][0]['seq'])
            status,detail,_=self.post('/api/device/msx/series/details',dict(token=device['token'],version=version,seq=row['seq'],artwork_only=True,hero_artwork=True,premium_artwork=True))
            self.assertEqual(status,200,detail)
            self.assertEqual(detail['backdrop_source'],'tmdb_fallback')
            self.assertTrue(detail['poster'].startswith('/api/device/artwork-thumb/'))

    def test_home_uses_real_wide_art_without_changing_membership(self):
        import server
        from home_snapshot import HomeCache
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device['code'],))
        manifest='#EXTM3U\n#EXTINF:-1 group-title="Filmes",Movie (2021)\nhttps://example.invalid/movie/sample/user/101.mp4\n'
        version=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(manifest.encode()))['version']
        cache=ArtworkThumbs(fetch=lambda u:jpeg((1280,720) if 'wide' in u.path else (500,750)))
        home=HomeCache();self.addCleanup(home.workers.shutdown)
        warm=PremiumVodArtwork();warm.workers.shutdown();warm.workers=Inline()
        with patch.object(server,'ARTWORK_THUMBS',cache),patch.object(server,'HOME_CACHE',home),patch('premium_vod_artwork.PREMIUM_VOD_ARTWORK',warm),patch.object(server.MOVIE_METADATA,'hero_art',return_value={'poster':'https://image.tmdb.org/t/p/w185/poster.jpg','backdrop':'https://image.tmdb.org/t/p/w780/wide.jpg'}):
            body=dict(token=device['token'],version=version,kind='movie',premium_artwork=True,artwork_thumbs=True,home_fast=True)
            for attempt in range(8):
                status,result,_=self.post('/api/device/catalog/home',body)
                self.assertEqual(status,200,result)
                if result['items'] and result['items'][0].get('backdrop_available'):break
                time.sleep(.05)
            self.assertEqual(len(result['items']),1)
            row=result['items'][0]
            self.assertTrue(row['backdrop_available'])
            self.assertEqual(row['backdrop_source'],'tmdb_fallback')
            self.assertTrue(row['backdrop_url'].startswith('/api/device/artwork-thumb/'))
            self.assertEqual(result['shelves']['hero_candidates'],[str(row['seq'])])

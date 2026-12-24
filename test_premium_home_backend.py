"""Backend Home rows come solely from the active playlist."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from catalog_store import CatalogStore
from home_curator import rank, home_selection, home_layout
from xtream_direct import XtreamDirect, source_from_m3u


def rows(kind, count, category='Lançamentos'):
    return [dict(id=str(i+1), kind=kind,name=f'Título {i+1}', category=category,
                 logo=f'https://images.example.org/p/{i+1}.jpg') for i in range(count)]


class PremiumHomeBackendTests(unittest.TestCase):
    def test_real_priority_distinct_series_and_verified_hero(self):
        items=rows('series',18)
        items.extend([
            dict(id='90',kind='series',name='Título 1 S01E01',category='Mini-Dramas',logo='https://images.example.org/d.jpg'),
            dict(id='91',kind='series',name='Título 1 S01E02',category='Mini-Dramas',logo='https://images.example.org/e.jpg'),
            dict(id='92',kind='series',name='Ruído',category='Mini-Dramas',logo='https://images.example.org/x.jpg'),
            dict(id='93',kind='live',name='Canal',category='Lançamentos',logo='https://images.example.org/f.jpg'),
        ])
        ranked=home_selection(items,'series',include_without_art=True)
        self.assertGreaterEqual(len(ranked),18)
        self.assertEqual(len({r['id'] for r in ranked}),len(ranked))
        self.assertTrue(all(r['kind']=='series' for r in ranked))
        self.assertTrue(all(r['category']!='Mini-Dramas' for r in ranked[:10]))
        # Only actual validated artwork may seed a Hero, never a placeholder.
        for row in ranked:
            row['poster_source']='playlist'
            row['poster_available']=row['id'] in ('1','92')
        layout=home_layout(ranked,'series',now=1_800_000_000)
        self.assertEqual(len(layout['top']),10)
        self.assertEqual(layout['releases'],[])  # Home só Top 10
        self.assertEqual(layout['categories'],[])
        self.assertEqual(layout['hero_candidates'],['1'])
        self.assertTrue(all(isinstance(key,str) for key in layout['top']))

    def test_m3u_scanning_duplicate_prefix_and_artless_fill(self):
        from server import home_candidates
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            store=CatalogStore(Path(tmp)/'cat.sqlite')
            text=['#EXTM3U']
            for i in range(1320):
                text.extend([f'#EXTINF:-1 group-title="Drama" tvg-logo="https://images.example.org/a.jpg",A série S01E01 HD',
                             f'https://provider.example/series/u/p/{i}.mp4'])
            for i in range(15):
                logo=f'https://images.example.org/b{i}.jpg' if i%2 else ''
                text.extend([f'#EXTINF:-1 group-title="Lançamentos" tvg-logo="{logo}",Série nova {i} S01E01',
                             f'https://provider.example/series/u/p/{1400+i}.mp4'])
            text.extend(['#EXTINF:-1 group-title="Ao vivo" tvg-logo="https://images.example.org/live.jpg",Canal fictício',
                         'https://provider.example/live/u/p/500.m3u8'])
            version=store.import_stream('device',io.BytesIO(('\n'.join(text)+'\n').encode()))['version']
            with patch('home_curator.popularity',side_effect=AssertionError('TMDB ranking must not be called')):
                candidates=home_candidates(SimpleNamespace(store=store),'device',version,'m3u','series',provider_artwork=True)
            self.assertGreaterEqual(len(candidates),15)
            self.assertTrue(all(r['kind']=='series' for r in candidates))
            self.assertEqual(len([r for r in candidates if r['category']=='Lançamentos']),15)
            self.assertFalse(any('Canal fictício' in r['name'] for r in candidates))

    def test_xtream_fills_from_categories_after_duplicate_global_rows(self):
        categories={'1':'Drama','2':'Lançamentos'}
        seen=[]
        @contextlib.contextmanager
        def provider(url):
            query=parse_qs(urlsplit(url).query)
            action=query['action'][0]; category=query.get('category_id',[None])[0]
            seen.append((action,category))
            if action.endswith('_categories'):
                data=[{'category_id':k,'category_name':v} for k,v in categories.items()]
            elif action=='get_vod_streams':
                data=([{'category_id':'1','stream_id':i+1,'name':'Duna HD','stream_icon':'https://images.example.org/a.jpg'} for i in range(130)]
                      if category!='2' else [{'category_id':'2','stream_id':500+i,'name':f'Filme novo {i}',
                          'stream_icon':f'https://images.example.org/b{i}.jpg'} for i in range(15)])
            else:
                raise AssertionError(action)
            yield io.BytesIO(json.dumps(data).encode())
        api=XtreamDirect(provider)
        source=source_from_m3u('https://provider.example/get.php?username=fixture&password=sample&type=m3u_plus')
        with patch('home_curator.popularity',side_effect=AssertionError('TMDB ranking must not be called')):
            actual=api.home_candidates('device','revision',source,'movie',provider_artwork=True)
        self.assertIn(('get_vod_streams','2'),seen)
        self.assertEqual(len(actual),16)
        self.assertEqual(len({r['name'] for r in actual}),16)
        self.assertEqual(len([r for r in actual if r['category']=='2']),15)


class PremiumHomeHttpTests(unittest.TestCase):
    """Actual authenticated Home contract. Only fixture artwork and TMDB are stubbed."""
    def setUp(self):
        import test_catalog_api as fixture
        import server
        from artwork_thumbs import ArtworkThumbs
        from home_curator import HomeHeroWarmup
        from home_snapshot import HomeCache
        from PIL import Image
        fixture.ApiTests.setUp(self)
        self.addCleanup(fixture.ApiTests.tearDown,self)
        self.stack=contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        jpeg=io.BytesIO()
        Image.new('RGB',(640,360),'#2a1366').save(jpeg,'JPEG')
        self.jpeg=jpeg.getvalue()
        # The valid-series-poster contract needs portrait artwork. Landscape
        # episode stills now have a separate explicit rejection regression.
        series_jpeg=io.BytesIO()
        Image.new('RGB',(400,600),'#2a1366').save(series_jpeg,'JPEG')
        self.series_jpeg=series_jpeg.getvalue()
        self.fetched=[]
        def fetch(target):
            self.fetched.append(target.geturl())
            if target.path.endswith('/gone-film-123.jpg'):
                from artwork_thumbs import ArtworkFailure
                raise ArtworkFailure(404)
            return (self.jpeg if '/backdrop/' in target.path else self.series_jpeg),'image/jpeg'
        self.cache=HomeCache()
        self.hero=HomeHeroWarmup(clock=lambda:time.monotonic()*100)
        self.stack.callback(self.hero.workers.shutdown)
        self.stack.callback(self.cache.workers.shutdown)
        self.stack.enter_context(patch.multiple(server,HOME_CACHE=self.cache,ARTWORK_THUMBS=ArtworkThumbs(fetch=fetch)))
        self.stack.enter_context(patch('home_curator.HOME_HERO_WARMUP',self.hero))

    def post(self,path,data=None,cookie=None):
        from test_catalog_api import ApiTests
        return ApiTests.post(self,path,data or {},cookie=cookie)

    def activate(self,manifest):
        import server
        code,device,_=self.post('/api/device/register')
        self.assertEqual(code,200)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        version=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(manifest.encode()))['version']
        return dict(token=device['token'],version=version,home_fast=True,artwork_thumbs=True)

    def get(self,path):
        import http.client
        client=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            client.request('GET',path)
            response=client.getresponse()
            return response.status,response.getheader('Content-Type'),response.read()
        finally:client.close()

    def home(self,params,kind):
        request=dict(params,kind=kind)
        until=time.monotonic()+3
        while True:
            status,body,_=self.post('/api/device/catalog/home',request)
            self.assertEqual(status,200,body)
            if body['shelves']['hero_candidates'] or time.monotonic()>=until:return body
            time.sleep(.08)

    def test_cold_m3u_home_serves_authorized_seed_while_full_ranking_is_busy(self):
        import threading
        import server
        manifest=['#EXTM3U']
        for kind,group in (('movie','Filmes Lançamentos'),('series','Séries Lançamentos')):
            for n in range(20):
                manifest.extend([f'#EXTINF:-1 group-title="{group}" tvg-logo="https://covers.example.org/{kind}/{n}.jpg",Fixture {kind} {n}',
                    f'https://provider.example/{kind}/fixture/sample/{n}.mp4'])
        manifest.extend(['#EXTINF:-1 group-title="Ao Vivo",Live fixture','https://provider.example/live/fixture/sample/100.ts',
                         '#EXTINF:-1 group-title="Adultos",Restricted fixture','https://provider.example/movie/fixture/sample/101.mp4'])
        params=self.activate('\n'.join(manifest)+'\n')
        release=threading.Event()
        original=server.home_background
        def blocked(*args,**kwargs):
            if not release.wait(5):raise AssertionError('full ranking did not release')
            return original(*args,**kwargs)
        try:
            with patch.object(server,'home_background',side_effect=blocked):
                for kind in ('movie','series'):
                    start=time.monotonic()
                    body={}
                    while time.monotonic()-start<1.5:
                        status,body,_=self.post('/api/device/catalog/home',dict(params,kind=kind))
                        self.assertEqual(status,200)
                        if body['shelves']['top']:break
                        time.sleep(.05)
                    self.assertEqual(len(body['shelves']['top']),10)
                    self.assertTrue(body['refreshing'])
                    self.assertTrue(all(item['kind']==kind and not item.get('adult') for item in body['items']))
                    self.assertNotIn('Restricted fixture',json.dumps(body))
                    self.assertNotIn('Live fixture',json.dumps(body))
        finally:
            release.set()

    def test_home_real_image_shelves_no_tmdb_or_live(self):
        import server
        manifest=['#EXTM3U']
        for kind,group in (('movie','Lançamentos Filmes'),('series','Lançamentos Séries')):
            for n in range(15):
                manifest.extend([f'#EXTINF:-1 group-title="{group}" tvg-logo="https://covers.example.org/{kind}/{n}.jpg",Título {kind} {n}',
                    f'https://provider.example/{kind}/u/p/{n}.mp4'])
        manifest.extend(['#EXTINF:-1 group-title="Mini-Dramas",Drama curto','https://provider.example/series/u/p/61.mp4',
                         '#EXTINF:-1 group-title="Ao Vivo" tvg-logo="https://covers.example.org/canal.jpg",Canal real',
                         'https://provider.example/live/u/p/62.ts'])
        params=self.activate('\n'.join(manifest)+'\n')
        with patch.object(server.MOVIE_METADATA,'hero_art',side_effect=AssertionError('valid playlist art must prevent TMDB')):
            for kind in ('movie','series'):
                body=self.home(params,kind)
                self.assertEqual(len(body['shelves']['top']),10)
                self.assertEqual(body['shelves']['releases'],[])  # Home só Top 10
                self.assertEqual(body['shelves']['categories'],[])
                self.assertTrue(body['shelves']['hero_candidates'])
                by_id={str(item.get('id',item.get('seq'))):item for item in body['items']}
                for ident in body['shelves']['hero_candidates']:
                    item=by_id[ident]
                    self.assertTrue(item['poster_available'])
                    self.assertEqual(item['poster_source'],'playlist')
                    status,mime,data=self.get(item['poster_url'])
                    self.assertEqual((status,mime),(200,'image/jpeg'))
                    self.assertTrue(data.startswith(b'\xff\xd8'))
                self.assertTrue(all(item['kind']==kind for item in body['items']))
                self.assertNotIn('Canal real',json.dumps(body))
                self.assertNotIn('Drama curto',json.dumps(body['shelves']['hero_candidates']))

    def test_home_fallback_only_when_list_absent_or_definite_failure(self):
        import server
        params=self.activate('#EXTM3U\n#EXTINF:-1 group-title="Lançamentos" tvg-logo="https://covers.example.org/gone-film-123.jpg",Filme sem capa\nhttps://provider.example/movie/u/p/1.mp4\n')
        def fallback(*args,**kwargs):
            # Probe of the original must precede the only permitted fallback.
            self.assertIn('https://covers.example.org/gone-film-123.jpg',self.fetched)
            return {'poster':'https://image.tmdb.org/t/p/w185/actual.jpg'}
        with patch.object(server.MOVIE_METADATA,'hero_art',side_effect=fallback) as tmdb:
            body=self.home(params,'movie')
            self.assertTrue(body['shelves']['hero_candidates'])
            item=body['items'][0]
            self.assertEqual(item['poster_source'],'tmdb_fallback')
            self.assertTrue(item['poster_available'])
            tmdb.assert_called_once()
            self.assertIn('https://image.tmdb.org/t/p/w185/actual.jpg',self.fetched)

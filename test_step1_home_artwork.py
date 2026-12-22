"""Authenticated Home and resume artwork regressions without a browser."""
import http.client
import io
import json
import time
import unittest
from unittest.mock import patch

from PIL import Image

import artwork_thumbs as thumbs
import movie_details
import server
import test_catalog_api as fixture

CAPA='http://cdn.example.org:8080/media/resume.webp?sig=opaque-test'
FUNDO='http://cdn.example.org:8080/media/wide.webp?sig=opaque-test'
QUEBRADA='http://cdn.example.org:8080/media/broken.webp'
TMDB_POSTER='https://image.tmdb.org/t/p/w185/film.jpg'
TMDB_WIDE='https://image.tmdb.org/t/p/w780/film-wide.jpg'


class StepOneBackendArtworkTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def setup_source(self,logo=CAPA,backdrop=FUNDO):
        code,device,_=self.post('/api/device/register',{})
        self.assertEqual(code,200)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        manifest=('''#EXTM3U
#EXTINF:-1 group-title="Lançamentos" tvg-logo="%s" backdrop="%s",[CINE LIB] Interesse (1995) [DV] [HDR] DUBLADO 4K
https://catalog.example.org/movie/f1.mp4
'''%(logo,backdrop))
        added=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(manifest.encode()))
        return {'token':device['token'],'version':added['version']}

    def get(self,path):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            c.request('GET',path)
            r=c.getresponse()
            return r.status,r.getheader('Content-Type'),r.read()
        finally:c.close()

    def test_home_cache_and_resume_keep_real_provider_grants_private(self):
        request=self.setup_source()
        fetched=[]
        def download(url):
            fetched.append(url.geturl())
            b=io.BytesIO()
            Image.new('RGB',(1080,608) if '/wide' in url.path else (300,450),'#35266d').save(b,'WEBP')
            return b.getvalue(),'image/webp'
        with patch.object(server,'ARTWORK_THUMBS',thumbs.ArtworkThumbs(fetch=download)),                 patch.object(server.MOVIE_METADATA,'hero_art',side_effect=AssertionError('provider already has art')),                 patch.object(server.MOVIE_METADATA,'poster',side_effect=AssertionError('provider already has cover')):
            code,home,_=self.post('/api/device/catalog/home',dict(request,kind='movie',home_fast=True,artwork_thumbs=True))
            self.assertEqual(code,200)
            until=time.monotonic()+3
            while not home['items'] and time.monotonic()<until:
                time.sleep(.02)
                _,home,_=self.post('/api/device/catalog/home',dict(request,kind='movie',home_fast=True,artwork_thumbs=True))
            self.assertEqual(len(home['items']),1)
            item=home['items'][0]
            self.assertNotIn('opaque-test',json.dumps(home))
            self.assertEqual(item['backdrop_url'],item['backdrop_thumb'])
            self.assertEqual(item['poster_url'],item['thumb'])
            self.assertEqual(item['poster_source'],'playlist')
            code,resume,_=self.post('/api/device/movie/details',dict(request,seq=item['seq'],artwork_only=True,provider_artwork=True))
            self.assertEqual(code,200)
            self.assertEqual(resume['poster'],item['poster_url'])
            for path,dimensions in ((item['backdrop_url'],(1080,608)),(resume['poster'],(300,450))):
                status,mime,body=self.get(path)
                self.assertEqual((status,mime),(200,'image/jpeg'))
                with Image.open(io.BytesIO(body)) as picture:
                    self.assertEqual(picture.format,'JPEG')
                    self.assertAlmostEqual(picture.width,dimensions[0],delta=2)
                    self.assertAlmostEqual(picture.height,dimensions[1],delta=2)
            self.assertEqual(fetched,[FUNDO,CAPA])
            _,old,_=self.post('/api/device/catalog/home',dict(request,kind='movie',home_fast=True))
            self.assertNotIn('opaque-test',json.dumps(old))
            self.assertNotIn('backdrop_url',old['items'][0])

    def test_after_origin_404_verified_tmdb_fallback_and_no_fake_fields(self):
        request=self.setup_source(QUEBRADA,QUEBRADA)
        # The same verified revision-scoped failure must be visible when
        # the fallback API runs; a browser flag alone cannot authorize TMDB.
        cache=thumbs.ArtworkThumbs(fetch=lambda _: (_ for _ in ()).throw(thumbs.ArtworkFailure(404)))
        with patch.object(server,'ARTWORK_THUMBS',cache):
            code,home,_=self.post('/api/device/catalog/home',dict(request,kind='movie',artwork_thumbs=True))
            self.assertEqual(code,200)
            item=home['items'][0]
            self.assertEqual(self.get(item['backdrop_url'])[0],404)
            self.assertEqual(self.get(item['poster_url'])[0],404)
            params=dict(request,seq=item['seq'],artwork_only=True)
            with patch.object(server.MOVIE_METADATA,'hero_art',return_value={'backdrop':TMDB_WIDE,'poster':TMDB_POSTER}) as hero, patch.object(server.MOVIE_METADATA,'poster',return_value=TMDB_POSTER) as poster:
                self.assertEqual(self.post('/api/device/movie/details',dict(params,hero_artwork=True))[1],
                                 {'backdrop':TMDB_WIDE,'backdrop_source':'tmdb_fallback','poster':TMDB_POSTER,'poster_source':'tmdb_fallback'})
                self.assertEqual(self.post('/api/device/movie/details',params)[1],{'poster':TMDB_POSTER,'poster_source':'tmdb_fallback'})
                hero.assert_called_once();poster.assert_called_once()
                self.assertEqual(self.post('/api/device/movie/details',dict(params,hero_artwork=True,version='antiga'))[0],409)
                self.assertEqual(self.post('/api/device/movie/details',dict(params,hero_artwork=True,provider_artwork=True))[0],400)
            with patch.object(server.MOVIE_METADATA,'hero_art',return_value=None):
                self.assertEqual(self.post('/api/device/movie/details',dict(params,hero_artwork=True))[1],{'poster_source':'none'})

    def test_explicit_hero_and_poster_requests_never_consult_tmdb_for_valid_list_art(self):
        request=self.setup_source()
        data=io.BytesIO();Image.new('RGB',(300,450),'#328acf').save(data,'AVIF')
        cache=thumbs.ArtworkThumbs(fetch=lambda _: (data.getvalue(),'image/avif'))
        with patch.object(server,'ARTWORK_THUMBS',cache), patch.object(server.MOVIE_METADATA,'hero_art',side_effect=AssertionError('valid list art')), patch.object(server.MOVIE_METADATA,'poster',side_effect=AssertionError('valid list art')), patch.object(server.MOVIE_METADATA,'movie',side_effect=AssertionError('valid list metadata')):
            params=dict(request,seq=1,artwork_only=True)
            response=self.post('/api/device/movie/details',dict(params,hero_artwork=True))[1]
            self.assertEqual(response['poster_source'],'playlist')
            self.assertEqual(response['backdrop_source'],'playlist')
            self.assertEqual(self.post('/api/device/movie/details',params)[1]['poster'],response['poster'])
            self.assertEqual(self.post('/api/device/movie/details',dict(request,seq=1))[1]['poster_source'],'playlist')
            self.assertEqual(self.post('/api/device/movie/details',dict(request,seq=1,actor_name='Ausente'))[0],404)
            status,mime,data=self.get(response['poster'])
            self.assertEqual((status,mime),(200,'image/jpeg'))
            self.assertEqual(Image.open(io.BytesIO(data)).format,'JPEG')

    def test_missing_generic_placeholder_fallback_only(self):
        request=self.setup_source('https://cdn.example.org/images/no-poster.png','')
        params=dict(request,seq=1,artwork_only=True)
        cache=thumbs.ArtworkThumbs(fetch=lambda _: self.fail('generic placeholder must not be fetched'))
        with patch.object(server,'ARTWORK_THUMBS',cache), patch.object(server.MOVIE_METADATA,'poster',return_value=TMDB_POSTER) as fallback:
            self.assertEqual(self.post('/api/device/movie/details',params)[1],{'poster':TMDB_POSTER,'poster_source':'tmdb_fallback'})
            fallback.assert_called_once()

    def test_rate_limit_and_transport_timeout_do_not_prove_bad_provider_art(self):
        request=self.setup_source()
        params=dict(request,seq=1,artwork_only=True)
        for error in (thumbs.ArtworkFailure(429),TimeoutError('network')):
            with self.subTest(error=type(error)), patch.object(server,'ARTWORK_THUMBS',thumbs.ArtworkThumbs(fetch=lambda _: (_ for _ in ()).throw(error))), patch.object(server.MOVIE_METADATA,'poster',side_effect=AssertionError('not definitive')):
                result=self.post('/api/device/movie/details',params)[1]
                self.assertTrue(result['artwork_pending'])
                self.assertEqual(result['poster_source'],'playlist')

    def test_exact_year_and_clean_tags_used_for_real_tmdb_result(self):
        meta=movie_details.Metadata()
        hit=dict(id=1,title='Interesse',original_title='Interesse',release_date='1995-06-05',
                 backdrop_path='/film-wide.jpg',poster_path='/film.jpg')
        wrong=dict(hit,id=2,release_date='1996-06-05',backdrop_path='/wrong.jpg')
        with patch.object(meta,'_request',return_value={'results':[wrong,hit]}) as lookup:
            self.assertEqual(meta.hero_art('[CINE LIB] Interesse (1995) [DV] [HDR] DUBLADO 4K','1995'),
                             {'backdrop':TMDB_WIDE,'poster':TMDB_POSTER})
            self.assertEqual(lookup.call_args.args[1]['year'],'1995')
            self.assertEqual(lookup.call_args.args[1]['query'],'interesse')

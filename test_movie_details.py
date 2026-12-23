"""Public-data normalization and authenticated movie details regressions."""
import http.client
import sqlite3
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import movie_details as md
import server
import test_catalog_api as fixture


class MovieMetadataTests(unittest.TestCase):
    def test_tmdb_requires_an_unambiguous_exact_title_and_year(self):
        service=md.Metadata()
        def request(endpoint,params,_deadline):
            if endpoint=='search/movie':
                return {'results':[{'id':1,'title':'Ação','release_date':'2020-01-01'},
                    {'id':2,'title':'Ação','release_date':'2010-01-01'},
                    {'id':3,'title':'Ação 2','release_date':'2020-01-01'}]}
            return {'id':1,'title':'Ação'}
        with patch.object(service,'_request',side_effect=request) as upstream:
            self.assertIsNone(service.movie('Ação',''))
            self.assertEqual(service.movie('Ação (2020) [4K]','2020')['id'],1)
            self.assertEqual(service.movie('Ação (2020) [4K]','2020')['id'],1)
            self.assertEqual(upstream.call_count,3)

    def test_metadata_search_removes_provider_decorations_not_title_numbers(self):
        service=md.Metadata()
        with patch.object(service,'_request',return_value={'results':[]}) as request:
            service.movie('✨ [L] 4K | Blade Runner 2049 (2017) [HDR10] [LEG]','2017')
            self.assertEqual(request.call_args.args[1]['query'],'blade runner 2049')
            service.movie('🎬 [DUB] 1917 (2019) UHD HDR','2019')
            self.assertEqual(request.call_args.args[1]['query'],'1917')

    def test_related_poster_search_is_exact_and_cached(self):
        service=md.Metadata()
        def request(endpoint,query,_deadline):
            self.assertEqual(endpoint,'search/movie')
            return {'results':[{'id':21,'title':'1917','release_date':'2019-04-16','poster_path':'/valid.jpg'},
                               {'id':22,'title':'1917','release_date':'1990-04-16','poster_path':'/wrong.jpg'}]}
        with patch.dict('os.environ',{'TMDB_API_KEY':'fixture'},clear=True), patch.object(service,'_request',side_effect=request) as up:
            rows=[{'name':'[L] 1917 (2019) [HDR]','year':'2019'}]
            for _ in range(2):
                self.assertEqual(service.related_posters(rows),
                    {('1917','2019'):'https://image.tmdb.org/t/p/w185/valid.jpg'})
            self.assertEqual(up.call_count,1)

    def test_disk_poster_lru_retains_a_recently_accessed_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'posters.sqlite3'
            def poster(title):
                result={'results':[{'id':1,'title':title,'poster_path':'/'+title.replace(' ','_')+'.jpg'}]}
                cache=md.Metadata()
                with patch.object(cache,'_request',return_value=result) as upstream:
                    image=cache.poster(title,'',cache_path=path)
                    return image,upstream.call_count
            with patch.object(md,'_POSTER_DISK_ENTRIES',2):
                self.assertEqual(poster('alpha')[1],1)
                self.assertEqual(poster('beta')[1],1)
                self.assertEqual(poster('alpha')[1],0)
                self.assertEqual(poster('gamma')[1],1)
                self.assertEqual(poster('alpha')[1],0)
                with sqlite3.connect(path) as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM tmdb_posters').fetchone()[0],2)
                self.assertLessEqual(path.stat().st_size,md._POSTER_DISK_BYTES)
                self.assertEqual(poster('beta')[1],1)

    def test_trusted_metadata_does_not_fabricate_missing_fields(self):
        m=md.normalize({'name':'Filme (2020)','category':'Filmes'},
            {'description':'https://private.example/key','director':'User42',
             'duration':'01:38:00','cast':'Um, Dois'},private=('User42',))
        self.assertEqual(m['year'],'2020')
        self.assertEqual(m['runtime_minutes'],98)
        self.assertIsNone(m['rating'])
        self.assertEqual(m['directors'],[])
        self.assertEqual(m['overview'],'')
        self.assertEqual(m['cast'],[{'name':'Um','character':'','photo':''},{'name':'Dois','character':'','photo':''}])


class MovieDetailsHttpTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_inline_legacy_movie_details_checked_by_token_and_revision(self):
        _,device,_=self.post('/api/device/register',{})
        content=[{'name':'Forbidden (2020)','group':'XXX','url':'https://example.invalid/movie/secret.mp4'},
                 {'name':'Current film (2020)','group':'Ação','url':'https://example.invalid/movie/secret2.mp4'},
                 {'name':'Another film (2020)','group':'Ação','url':'https://example.invalid/movie/secret3.mp4'},
                 {'name':'Another kind','group':'Ao Vivo','url':'https://example.invalid/live/secret4.ts'}]
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000,playlist=? WHERE code=?',
                       (server.json.dumps(content),device['code']))
        _,d,_=self.post('/api/device/status',{'token':device['token']})
        url='/api/device/movie/details'
        payload={'token':device['token'],'version':d['revision'],'legacy_index':1,'parental_filter':True}
        self.assertEqual(self.post(url,{**payload,'token':'bad'})[0],401)
        self.assertEqual(self.post(url,{**payload,'version':'older'})[0],409)
        self.assertEqual(self.post(url,{**payload,'legacy_index':0})[0],403)
        self.assertEqual(self.post(url,{**payload,'legacy_index':3})[0],404)
        with patch.object(md.Metadata,'movie',return_value=None):
            code,result,_=self.post(url,payload)
        self.assertEqual(code,200,result)
        self.assertEqual(result['year'],'2020')
        self.assertEqual([x['name'] for x in result['related_category']],['Another film (2020)'])
        self.assertNotIn('secret',str(result))

    def test_indexed_movies_related_are_authorized_only_and_return_playable_refs(self):
        import io
        import time

        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        m3u=b'''#EXTM3U
#EXTINF:-1 group-title="Action",First (2020)
https://example.invalid/movie/secret/1.mp4
#EXTINF:-1 group-title="Action" tvg-logo="http://posters.example.com/art/second.png",Second (2020)
https://example.invalid/movie/secret/2.mp4
#EXTINF:-1 group-title="XXX",Secret Adult (2020)
https://example.invalid/movie/secret/3.mp4
#EXTINF:-1 group-title="Drama",Drama Film (2020)
https://example.invalid/movie/secret/4.mp4
#EXTINF:-1 group-title="TV",Canal Ao Vivo (2020)
https://example.invalid/live/secret/5.ts
'''
        store=server.CATALOG_V3.store
        store.import_stream(device['code'],io.BytesIO(m3u))
        current=store.summary(device['code'])['version']
        targets=store.page(device['code'],kind='movie',version=current)['items']
        title=next(row for row in targets if row['name']=='First (2020)')
        payload={'token':device['token'],'version':current,'seq':title['seq'],'parental_filter':True}
        with patch.object(md.Metadata,'movie',return_value={'title':'First','credits':{
                'cast':[{'id':773,'name':'Actor','character':'Role','profile_path':'/head.jpg'}]}}), \
                patch.object(md.Metadata,'actor',return_value={('second','2020'),('secret adult','2020'),('drama film','2020')}):
            code,result,_=self.post('/api/device/movie/details',{**payload,'actor':773})
            self.assertEqual(code,200,result)
            self.assertEqual(result['cast'][0]['photo'],'https://image.tmdb.org/t/p/w185/head.jpg')
            self.assertEqual({row['name'] for row in result['actor_results']},{'Second (2020)','Drama Film (2020)'})
            self.assertEqual({row['name'] for row in result['related_year']},{'Second (2020)','Drama Film (2020)'})
            self.assertEqual([row['name'] for row in result['related_category']],['Second (2020)'])
            child=result['related_category'][0]
            self.assertEqual(child['version'],current)
            self.assertRegex(child['thumb'], r'^/api/device/artwork-thumb/[A-Za-z0-9_-]{32}$')
            self.assertNotIn('posters.example.com',str(child))
            from test_artwork_thumbs import artwork
            def get_thumb():
                with self.subTest(thumb=child['thumb']):
                    conn=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
                    try:
                        conn.request('GET',child['thumb'])
                        response=conn.getresponse()
                        return response.status,response.getheader('Content-Type'),response.read()
                    finally:conn.close()
            with patch.object(server.ARTWORK_THUMBS,'fetch',return_value=(artwork(),'image/png')):
                status,mime,data=get_thumb()
                self.assertEqual((status,mime),(200,'image/jpeg'))
                self.assertTrue(data.startswith(b'\xff\xd8\xff'))
            self.assertEqual(self.post('/api/device/catalog/play',{
                'token':device['token'],'version':current,'seq':child['seq']})[0],200)
            self.assertEqual(self.post('/api/device/movie/details',{**payload,'actor':882})[0],404)

    def test_xtream_metadata_is_bounded_and_redacts_provider_credentials(self):
        import io
        import json
        import time
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        service=server.CATALOG_V3
        owner=device['code']
        revision='xtream-fixture-01'
        config={'base':'https://example.invalid','auth':{'username':'secretUser','password':'secretPass'},'output':'m3u8'}
        with service.store.connect() as db:
            db.execute("INSERT INTO direct_playlists VALUES(?,?,?)",(owner,revision,
                       service.vault.seal(json.dumps(config),'direct:'+owner+':'+revision)))
        movies=[{'stream_id':'1','category_id':'1','name':'First Film (2020)','container_extension':'mkv'},
                {'stream_id':'2','category_id':'1','name':'Another Film (2020)','container_extension':'mp4'}]
        def upstream(_owner,_revision,_source,action,**params):
            if action=='get_vod_categories':return [{'category_id':'1','category_name':'Action'}]
            if action=='get_vod_streams':return movies
            if action=='get_vod_info':return {'info':{'name':'First Film','year':'2020',
                                          'rated':'A','duration':'02:05:00','plot':'Login secretPass',
                                          'cast':'Alice, Bob','country':'Brasil',
                                          'backdrop_path':['https://bad.invalid/poster.jpg?username=secretUser']}}
            raise AssertionError(action)
        with patch.object(service.direct,'_cached',side_effect=upstream) as provider, \
                patch.object(md.Metadata,'movie',return_value=None):
            code,result,_=self.post('/api/device/movie/details',{'token':device['token'],'version':revision,
                                     'id':'1','category':'1','parental_filter':True})
            self.assertEqual(code,200,result)
            self.assertEqual(result['category_name'],'Action')
            self.assertEqual(result['overview'],'')
            self.assertEqual(result['backdrop'],'')
            self.assertEqual(result['runtime_minutes'],125)
            self.assertEqual(result['countries'],['Brasil'])
            self.assertEqual([person['name'] for person in result['cast']],['Alice','Bob'])
            related=result['related_category'][0]
            self.assertEqual((related['id'],related['direct'],related['category']),('2',True,'1'))
            self.assertTrue(related['token'])
            self.assertNotIn('secretPass',str(result))
            self.assertEqual(provider.call_count,3)


class ActorFilmographyTests(unittest.TestCase):
    def test_tmdb_cast_id_and_actor_credits_are_cached_without_mixing_titles(self):
        service=md.Metadata()
        self.assertEqual(md.normalize({'name':'First'},tmdb={'credits':{
            'cast':[{'id':341,'name':'Átora'}]}})['cast'][0]['tmdb_person_id'],341)
        def request(endpoint,params,deadline):
            return {'id':341,'cast':[{'title':'Coração Perdido','original_title':'Lost Heart',
                'release_date':'2023-02-15'},{'title':'Adulto','adult':True}]}
        with patch.object(service,'_request',side_effect=request) as upstream:
            films=service.actor(341)
            self.assertEqual(set(films),{('coracao perdido','2023'),('lost heart','2023')})
            self.assertEqual(service.actor(341),films)
            upstream.assert_called_once()
        match=md.actor_matcher('Átora',films)
        self.assertTrue(match({'name':'Coração Perdido (2023) [4K] [DUB]'}))
        self.assertTrue(match({'name':'Lost Heart [LEG] FHD'}))
        self.assertFalse(match({'name':'Lost Heart (1985)'}))
        self.assertFalse(match({'name':'Adulto (2023)'}))
        self.assertFalse(match({'name':'Other','cast':'Distinta Átora'}))
        self.assertTrue(match({'name':'Metadata only','cast':['Atora','Outra']}))

    def test_name_fallback_resolves_exact_unique_actor_and_preserves_zero_vs_unavailable(self):
        clock=[0]
        service=md.Metadata(clock=lambda:clock[0])
        def request(endpoint,params,deadline):
            if endpoint=='search/person':
                return {'results':[{'id':341,'name':'Átora'},{'id':342,'name':'Átora B'}]}
            return {'id':341,'cast':[]}
        with patch.object(service,'_request',side_effect=request) as upstream:
            self.assertEqual(service.actor_by_name('Atora'),{})
            clock[0]=240
            self.assertEqual(service.actor_by_name('Átora'),{})
            self.assertEqual([x.args[0] for x in upstream.call_args_list],
                             ['search/person','person/341/movie_credits'])
        ambiguous=md.Metadata()
        with patch.object(ambiguous,'_request',return_value={'results':[
            {'id':1,'name':'Pessoa'},{'id':2,'name':'Pessoa'}]}) as upstream:
            self.assertIsNone(ambiguous.actor_by_name('Pessoa'))
            self.assertIsNone(ambiguous.actor_by_name('Pessoa'))
            upstream.assert_called_once()
        with patch.object(md.Metadata,'_request',return_value=None):
            self.assertIsNone(md.Metadata().actor(2))

    def test_actor_title_keeps_numbers_that_belong_to_the_title(self):
        self.assertEqual(md.actor_title('Blade Runner 2049 FHD'),'blade runner 2049')
        self.assertEqual(md.actor_title('1917 [4K]'),'1917')
        self.assertEqual(md.actor_title('Duna: Parte Dois (2024) 4K [DUB]'),'duna parte dois')


class ActorFilmographyHttpTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_actor_intersects_beyond_related_window_and_reports_typed_fallback(self):
        import io
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device['code'],))
        titles=[('Selected (2020)','Ação')]+[(f'Filler {index}','Drama') for index in range(690)]
        titles.extend([('Coração Perdido (2023) [4K] [DUB]','Romance'),
                       ('Long Lost Heart [LEG] HD','Romance'),('Coração Perdido (1985)','Romance'),
                       ('Filme adulto (2023)','XXX')])
        covers={titles[691][0]:'http://posters.example.com/art/catalog.png'}
        alternatives={titles[691][0]:'http://posters.example.com/art/alternate.webp'}
        server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(
            ('#EXTM3U\n'+''.join(f'#EXTINF:-1 group-title="{category}" tvg-logo="{covers.get(title,"")}" cover="{alternatives.get(title,"")}",{title}\n'
                f'https://example.invalid/movie/cred/{i}.mp4\n'
                for i,(title,category) in enumerate(titles))).encode()))
        version=server.CATALOG_V3.store.summary(device['code'])['version']
        payload={'token':device['token'],'version':version,'seq':1,'actor':341,'actor_name':'Átora'}
        def request(endpoint,params,deadline):
            self.assertEqual(endpoint,'person/341/movie_credits')
            return {'id':341,'cast':[{'title':'Coração Perdido','original_title':'Long Lost Heart',
                    'release_date':'2023-01-03','poster_path':'/lost-heart.jpg'},{'title':'Filme adulto','release_date':'2023-01-03'},
                    {'title':'Filme inexistente','release_date':'2023-01-03'}]}
        service=md.Metadata()
        with patch.object(server,'MOVIE_METADATA',service),patch.object(service,'movie',return_value={
                'credits':{'cast':[{'id':341,'name':'Átora'}]}}):
            with patch.object(service,'_request',side_effect=request):
                code,found,_=self.post('/api/device/movie/details',payload)
                self.assertEqual(code,200,found)
                self.assertEqual(found['cast'][0]['tmdb_person_id'],341)
                self.assertEqual(found['actor_search_state'],'complete')
                self.assertEqual({x['name'] for x in found['actor_results']},
                    {'Coração Perdido (2023) [4K] [DUB]','Long Lost Heart [LEG] HD'})
                art={x['name']:x for x in found['actor_results']}
                catalog_art=art['Coração Perdido (2023) [4K] [DUB]']
                self.assertRegex(catalog_art['thumb'],r'^/api/device/artwork-thumb/')
                self.assertEqual(len(catalog_art['poster_alternates']),1)
                self.assertRegex(catalog_art['poster_alternates'][0],r'^/api/device/artwork-thumb/')
                self.assertNotEqual(catalog_art['thumb'],catalog_art['poster_alternates'][0])
                self.assertEqual(art['Long Lost Heart [LEG] HD'].get('tmdb_poster'),
                                 'https://image.tmdb.org/t/p/w185/lost-heart.jpg')
                self.assertNotIn('http://posters.example.com',str(found))
                self.assertNotIn('cred/',str(found))
                self.assertEqual(self.post('/api/device/movie/details',{**payload,'actor':999})[0],404)
            with patch.object(service,'actor',return_value=None):
                code,missing,_=self.post('/api/device/movie/details',payload)
                self.assertEqual(code,200,missing)
                self.assertEqual((missing['actor_search_state'],missing['actor_results']),('unavailable',[]))
            with patch.object(service,'actor',return_value=set()):
                code,empty,_=self.post('/api/device/movie/details',payload)
                self.assertEqual(code,200,empty)
                self.assertEqual((empty['actor_search_state'],empty['actor_results']),('complete',[]))

    def test_xtream_local_cast_survives_tmdb_outage_across_authorized_categories(self):
        import json
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device['code'],))
        service=server.CATALOG_V3
        owner=device['code']
        revision='xtream-actor-fixture'
        config={'base':'https://example.invalid','auth':{'username':'privateFixture','password':'secretFixture'},'output':'m3u8'}
        with service.store.connect() as db:
            db.execute("INSERT INTO direct_playlists VALUES(?,?,?)",(owner,revision,
                service.vault.seal(json.dumps(config),'direct:'+owner+':'+revision)))
        categories=[{'category_id':'1','category_name':'Action'}, {'category_id':'2','category_name':'Drama'},
                    {'category_id':'3','category_name':'XXX'}]
        streams=[{'stream_id':'1','category_id':'1','name':'Selected (2020)'},
                 {'stream_id':'2','category_id':'2','name':'Visible (2021)','cast':'Átora, Other',
                  'stream_icon':'https://art.example.net/broken.png',
                  'poster':'http://art.example.net:8080/alternative.webp',
                  'cover':'https://art.example.net/secretFixture.png'},
                 {'stream_id':'3','category_id':'3','name':'Forbidden (2021)','cast':'Átora'},
                 {'stream_id':'4','category_id':'2','name':'Similar (2021)','cast':'Distinta Átora'}]
        def upstream(_owner,_revision,_source,action,**params):
            if action=='get_vod_categories':return categories
            if action=='get_vod_streams':return [r for r in streams if
                not params.get('category_id') or r['category_id']==params['category_id']]
            if action=='get_vod_info':return {'info':{'cast':'Átora'}}
            raise AssertionError(action)
        with patch.object(service.direct,'_cached',side_effect=upstream), \
                patch.object(md.Metadata,'movie',return_value=None), \
                patch.object(md.Metadata,'actor_by_name',return_value=None) as tmdb:
            url='/api/device/movie/details'
            payload={'token':device['token'],'version':revision,
                     'id':'1','category':'1','actor_name':'Atora'}
            code,result,_=self.post(url,payload)
            self.assertEqual(code,200,result)
            self.assertEqual(result['actor_search_state'],'partial')
            self.assertEqual([x['name'] for x in result['actor_results']],['Visible (2021)'])
            self.assertEqual(result['actor_results'][0]['category'],'2')
            self.assertNotIn('privateFixture',str(result))
            self.assertNotIn('secretFixture',str(result))
            row=result['actor_results'][0]
            self.assertTrue(row['thumb'].startswith('/api/device/artwork-thumb/'))
            self.assertEqual(len(row['poster_alternates']),1)
            self.assertNotEqual(row['thumb'],row['poster_alternates'][0])
            self.assertTrue(row['poster_alternates'][0].startswith('/api/device/artwork-thumb/'))
            self.assertNotIn('art.example.net',str(row))
            self.assertEqual(self.post(url,{**payload,'actor_name':'Stranger'})[0],404)
            tmdb.assert_called_once_with('Átora')


class SeriesMetadataWithArtworkHttpTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_provider_series_poster_does_not_suppress_missing_metadata(self):
        import io
        _, device, _ = self.post('/api/device/register', {})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device['code'],))
        source=b'''#EXTM3U
#EXTINF:-1 group-title="Series" series-cover="https://covers.example.org/show.jpg",Example Show (2024) S01E01
https://streams.example.org/series/1.mp4
'''
        revision=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(source))['version']
        request={'token':device['token'],'version':revision,'seq':1,'parental_filter':True}
        tmdb={'id':55,'name':'Example Show','first_air_date':'2024-01-01',
              'poster_path':'/different.jpg','backdrop_path':'/different-backdrop.jpg',
              'credits':{'cast':[{'id':37,'name':'Ada','character':'Lead'}]},
              'content_ratings':{'results':[{'iso_3166_1':'BR','rating':'16'}]}}
        with patch.object(server.MOVIE_METADATA,'series',return_value=tmdb) as lookup:
            status, result, _ = self.post('/api/device/msx/series/details',request)
            self.assertEqual(status,200,result)
            self.assertEqual(result['poster_source'],'playlist')
            self.assertEqual(result['certification'],'16')
            self.assertEqual(result['cast'][0]['tmdb_person_id'],37)
            self.assertEqual(result['backdrop_source'],'none')
            self.assertNotIn('different.jpg',str(result))
            lookup.assert_called_once()
            lookup.reset_mock()
            status, art, _ = self.post('/api/device/msx/series/details',dict(request,artwork_only=True,provider_artwork=True))
            self.assertEqual(status,200,art)
            self.assertEqual(art['poster_source'],'playlist')
            lookup.assert_not_called()

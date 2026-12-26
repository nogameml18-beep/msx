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
            # Published media_delivery.direct_artwork normalizes TMDB portraits to w500.
            self.assertEqual(result['cast'][0]['photo'],'https://image.tmdb.org/t/p/w500/head.jpg')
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


class DetailsWithProviderCoverTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_exact_metadata_enriches_a_real_provider_poster_without_replacing_it(self):
        import io
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device['code'],))
        manifest=b'''#EXTM3U
#EXTINF:-1 group-title="ROMANCE" tvg-logo="https://covers.example.org/images/one.jpg",Fixture Holiday (2023) [L]
https://provider.invalid/movie/1.mp4
#EXTINF:-1 group-title="ROMANCE" tvg-logo="https://covers.example.org/images/two.jpg",Fixture Holiday (2019)
https://provider.invalid/movie/2.mp4
#EXTINF:-1 group-title="ROMANCE" tvg-logo="https://covers.example.org/images/three.jpg",Fixture Holiday
https://provider.invalid/movie/3.mp4
'''
        revision=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(manifest))['version']
        meta=md.Metadata();seen=[]
        def request(path,query,deadline):
            seen.append(path)
            if path=='search/movie':
                return {'results':[{'id':23,'title':'Fixture Holiday','release_date':'2023-11-01'},
                                   {'id':19,'title':'Fixture Holiday','release_date':'2019-11-01'}]}
            if path=='movie/23':
                return {'id':23,'title':'Fixture Holiday','release_date':'2023-11-01',
                        'poster_path':'/public.jpg','overview':'Verified 2023 synopsis',
                        'credits':{'cast':[{'id':23,'name':'Verified Actor'}]}}
            if path=='movie/19':
                return {'id':19,'title':'Fixture Holiday','release_date':'2019-11-01',
                        'poster_path':'/different.jpg','overview':'Different production',
                        'credits':{'cast':[{'id':19,'name':'Other Actor'}]}}
            raise AssertionError(path)
        payload={'token':device['token'],'version':revision}
        with patch.object(server,'MOVIE_METADATA',meta),patch.object(meta,'_request',side_effect=request),patch.object(meta,'related_posters',return_value={}):
            code,details,_=self.post('/api/device/movie/details',{**payload,'seq':1})
            self.assertEqual(code,200,details)
            self.assertEqual(details['overview'],'Verified 2023 synopsis')
            self.assertEqual(details['cast'][0]['name'],'Verified Actor')
            self.assertEqual(details['poster_source'],'playlist')
            self.assertNotIn('/public.jpg',details['poster'])
            code,other,_=self.post('/api/device/movie/details',{**payload,'seq':2})
            self.assertEqual(code,200,other)
            self.assertEqual(other['overview'],'Different production')
            self.assertEqual(other['cast'][0]['name'],'Other Actor')
            code,ambiguous,_=self.post('/api/device/movie/details',{**payload,'seq':3})
            self.assertEqual(code,200,ambiguous)
            self.assertEqual(ambiguous['overview'],'')
            self.assertEqual(ambiguous['cast'],[])
            self.assertEqual(ambiguous['poster_source'],'playlist')
            before=seen.count('movie/23')
            with patch.object(server.ARTWORK_THUMBS,'source_status',return_value=200):
                self.post('/api/device/movie/details',{**payload,'seq':1,'artwork_only':True})
            self.assertEqual(seen.count('movie/23'),before)
            code,reopened,_=self.post('/api/device/movie/details',{**payload,'seq':1})
            self.assertEqual(code,200,reopened)
            self.assertEqual(reopened['overview'],details['overview'])
            self.assertEqual(seen.count('movie/23'),before)

    def test_encoded_empty_and_real_cast_never_produce_punctuation_cards(self):
        for value in ('[]','[ ]','{}','[','["[","]","---"]',[],None):
            self.assertEqual(md.normalize({'name':'Fixture','cast':value})['cast'],[])
        cast=md.normalize({'name':'Fixture','cast':'[{"name":"Real Name","character":"Role"},"Second Name"]'})['cast']
        self.assertEqual([p['name'] for p in cast],['Real Name','Second Name'])
        self.assertEqual(cast[0]['character'],'Role')


    def test_saved_m3u_exact_provider_metadata_cache_and_conflict(self):
        import io,time
        _,device,_=self.post('/api/device/register',{})
        owner=device['code']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(owner,))
        manifest=b'''#EXTM3U
#EXTINF:-1 group-title="ROMANCE" tvg-logo="https://covers.example.org/images/one.jpg",Fixture Holiday (2023)
https://provider.example.org:443/movie/fixtureUser/fixturePass/1868.mp4
#EXTINF:-1 group-title="ROMANCE" tvg-logo="https://covers.example.org/images/two.jpg",Fixture Movie (2020)
https://different.example.org/movie/fixtureUser/fixturePass/1869.mp4
'''
        catalog=server.CATALOG_V3
        revision=catalog.store.import_stream(owner,io.BytesIO(manifest))['version']
        saved='https://provider.example.org/get.php?username=fixtureUser&password=fixturePass&type=m3u_plus&output=ts'
        with catalog.store.connect() as db:
            db.execute('INSERT INTO m3u_refresh_sources VALUES (?,?,?)',(owner,revision,
                catalog.vault.seal(saved,'m3u:'+owner+':'+revision)))
        payload={'token':device['token'],'version':revision}
        def expire():
            with catalog._m3u_detail_lock:
                key=next(iter(catalog._m3u_detail_cache))
                _,stale,info=catalog._m3u_detail_cache[key]
                catalog._m3u_detail_cache[key]=(time.monotonic()-1,stale,info)
        seen=[]
        result={'info':{'name':'Fixture Holiday','releasedate':'2023-11-01','plot':'Real stored provider synopsis',
                        'cast':'Named Actor','cover_big':'https://invalid.example/foreign.jpg'},
                'movie_data':{'stream_id':1868,'name':'Fixture Holiday (2023)'}}
        def request(source,action,**params):
            seen.append((source['base'],action,params['vod_id']))
            self.assertEqual(params['max_bytes'],512*1024)
            self.assertFalse(params['retain_raw'])
            self.assertEqual(source['base'],'https://provider.example.org')
            return None,result
        with patch.object(catalog.direct,'_request',side_effect=request),patch.object(server.MOVIE_METADATA,'movie',return_value=None):
            code,first,_=self.post('/api/device/movie/details',{**payload,'seq':1})
            self.assertEqual(code,200,first)
            self.assertEqual(first['overview'],'Real stored provider synopsis')
            self.assertEqual(first['cast'][0]['name'],'Named Actor')
            self.assertEqual(first['poster_source'],'playlist')
            self.assertNotIn('foreign.jpg',str(first))
            self.assertNotIn('fixturePass',str(first))
            self.assertEqual(seen,[('https://provider.example.org','get_vod_info','1868')])
            self.post('/api/device/movie/details',{**payload,'seq':1})
            self.post('/api/device/movie/details',{**payload,'seq':2})
            self.assertEqual(len(seen),1)
            expire()
            with patch.object(catalog.direct,'_request',side_effect=OSError('temporary')):
                code,stale,_=self.post('/api/device/movie/details',{**payload,'seq':1})
                self.assertEqual(code,200,stale);self.assertEqual(stale['overview'],first['overview'])
                self.assertEqual(stale['cast'],first['cast'])
            expire()
            with patch.object(catalog.direct,'_request',return_value=(None,{'info':{'name':'Different title','plot':'Wrong synopsis','cast':'Wrong Actor'},'movie_data':{'stream_id':1868}})):
                code,conflict,_=self.post('/api/device/movie/details',{**payload,'seq':1})
                self.assertEqual(code,200,conflict);self.assertEqual(conflict['overview'],'')
                self.assertEqual(conflict['cast'],[])


    def test_visited_m3u_details_persist_verified_identity_and_incrementally_rollback(self):
        import io,time
        _,device,_=self.post('/api/device/register',{})
        owner=device['code']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(owner,))
        manifest=b"""#EXTM3U
#EXTINF:-1 group-title="Cinema",Family fixture (1991)
https://provider.example.org/movie/fixtureUser/fixturePass/1868.mp4
#EXTINF:-1 group-title="Legendados",Family fixture [L]
https://provider.example.org/movie/fixtureUser/fixturePass/1869.mp4
#EXTINF:-1 group-title="Cinema",Family fixture (2019)
https://provider.example.org/movie/fixtureUser/fixturePass/1870.mp4
"""
        catalog=server.CATALOG_V3
        with catalog.store.connect() as db:db.execute('INSERT INTO catalog_vod_group_optin VALUES (?)',(owner,))
        revision=catalog.store.import_stream(owner,io.BytesIO(manifest))['version']
        saved='https://provider.example.org/get.php?username=fixtureUser&password=fixturePass&type=m3u_plus&output=mpegts'
        with catalog.store.connect() as db:
            db.execute('INSERT INTO m3u_refresh_sources VALUES (?,?,?)',(owner,revision,catalog.vault.seal(saved,'m3u:'+owner+':'+revision)))
        payload={'token':device['token'],'version':revision}
        seen=[];identity={'1868':123,'1869':123}
        def request(source,action,**params):
            ident=params['vod_id'];seen.append(ident)
            self.assertEqual(action,'get_vod_info');self.assertEqual(params['max_bytes'],512*1024)
            return None,{'info':{'name':'Family fixture','releasedate':'1991-01-01','tmdb_id':identity[ident],
                'plot':'Real provider synopsis','cast':'Real Actor'},'movie_data':{'stream_id':int(ident)}}
        def variants(seq):
            status,response,_=self.post('/api/device/catalog/vod-variants',{**payload,'kind':'movie','seq':seq})
            self.assertEqual(status,200,response)
            return response
        with patch.object(catalog.direct,'_request',side_effect=request),patch.object(server.MOVIE_METADATA,'movie',return_value=None):
            self.assertEqual(self.post('/api/device/movie/details',{**payload,'seq':2})[0],200)
            self.assertEqual(variants(2)['variants_count'],1)
            status,details,_=self.post('/api/device/movie/details',{**payload,'seq':1})
            self.assertEqual(status,200)
            data=variants(1)
            self.assertEqual(details['vod_identity_epoch'],data['vod_identity_epoch'])
            self.assertEqual([r['seq'] for r in data['items']],[1,2])
            self.assertGreater(data['vod_identity_epoch'],0)
            self.assertEqual(variants(3)['variants_count'],1)
            self.assertEqual(seen,['1869','1868'])
            with catalog.store.connect() as db:
                proof=db.execute('SELECT tmdb,provider_id,year,blocked FROM catalog_vod_identity_proofs ORDER BY seq').fetchall()
                self.assertEqual([tuple(row) for row in proof],[('123','1868','1991',0),('123','1869','1991',0)])
            with catalog._m3u_detail_lock:
                key=next(k for k in catalog._m3u_detail_cache if k[2]==2)
                _,stale,info=catalog._m3u_detail_cache[key]
                catalog._m3u_detail_cache[key]=(time.monotonic()-1,stale,info)
            identity['1869']=456
            self.assertEqual(self.post('/api/device/movie/details',{**payload,'seq':2})[0],200)
            split=variants(1)
            self.assertEqual(split['variants_count'],1)
            self.assertEqual(variants(2)['variants_count'],1)
            self.assertGreater(split['vod_identity_epoch'],data['vod_identity_epoch'])
            self.assertEqual(seen,['1869','1868','1869'])

    def test_series_provider_id_and_episode_membership_or_public_exact_fallback(self):
        import io,time
        _,device,_=self.post('/api/device/register',{})
        owner=device['code']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(owner,))
        manifest=b'''#EXTM3U
#EXTINF:-1 group-title="Series" series-id="77" series-poster="https://covers.example.org/images/series.jpg",Fixture Series (2024) S01E01
https://provider.example.org/series/fixtureUser/fixturePass/8761.mp4
#EXTINF:-1 group-title="Series" series-poster="https://covers.example.org/images/other.jpg",Other Series (2022) S01E01
https://provider.example.org/series/fixtureUser/fixturePass/8762.mp4
'''
        catalog=server.CATALOG_V3
        revision=catalog.store.import_stream(owner,io.BytesIO(manifest))['version']
        saved='https://provider.example.org/get.php?username=fixtureUser&password=fixturePass&type=m3u_plus&output=mpegts'
        with catalog.store.connect() as db:
            db.execute('INSERT INTO m3u_refresh_sources VALUES (?,?,?)',(owner,revision,
                catalog.vault.seal(saved,'m3u:'+owner+':'+revision)))
        payload={'token':device['token'],'version':revision}
        seen=[]
        def request(source,action,**params):
            seen.append((source['base'],action,params['series_id']))
            self.assertEqual(params['max_bytes'],512*1024)
            return None,{'info':{'name':'Fixture Series','releaseDate':'2024-01-01','plot':'Verified series synopsis','cast':'Series Actor'},
                         'episodes':{'1':[{'id':'8761'}]}}
        def public(name,year):
            if md.lookup_title(name,year)=='other series':
                self.assertEqual(year,'2022')
                return {'id':52,'name':'Other Series','first_air_date':'2022-01-01','overview':'Exact public synopsis',
                        'credits':{'cast':[{'name':'Exact Public Actor'}]}}
            return None
        with patch.object(catalog.direct,'_request',side_effect=request),patch.object(server.MOVIE_METADATA,'series',side_effect=public):
            status,series,_=self.post('/api/device/msx/series/details',{**payload,'seq':1})
            self.assertEqual(status,200,series)
            self.assertEqual(series['overview'],'Verified series synopsis')
            self.assertEqual(series['cast'][0]['name'],'Series Actor')
            self.assertEqual(series['poster_source'],'playlist')
            self.assertEqual(seen,[('https://provider.example.org','get_series_info','77')])
            status,second,_=self.post('/api/device/msx/series/details',{**payload,'seq':2})
            self.assertEqual(status,200,second)
            self.assertEqual(second['overview'],'Exact public synopsis')
            self.assertEqual(second['cast'][0]['name'],'Exact Public Actor')
            self.assertEqual(second['poster_source'],'playlist')
            self.assertEqual(len(seen),1) # no guessing at episode ID 8762
            with catalog._m3u_detail_lock:
                key=next(iter(catalog._m3u_detail_cache));_,stale,info=catalog._m3u_detail_cache[key]
                catalog._m3u_detail_cache[key]=(time.monotonic()-1,stale,info)
            with patch.object(catalog.direct,'_request',return_value=(None,{'info':{'name':'Fixture Series','plot':'Wrong recording','cast':'Wrong Actor'},'episodes':{'1':[{'id':'9999'}]}})):
                status,conflict,_=self.post('/api/device/msx/series/details',{**payload,'seq':1})
                self.assertEqual(status,200,conflict)
                self.assertEqual(conflict['overview'],'')
                self.assertEqual(conflict['cast'],[])


    def test_concurrent_exact_public_metadata_joins_instead_of_false_absence(self):
        import threading,time
        service=md.Metadata()
        started=threading.Event();release=threading.Event()
        calls=[];results=[]
        def request(endpoint,query,deadline):
            calls.append(endpoint)
            if endpoint=='search/movie':
                started.set()
                if not release.wait(2):raise AssertionError('fixture release missing')
                return {'results':[{'id':42,'title':'Exact Movie','release_date':'2024-01-01'}]}
            return {'id':42,'title':'Exact Movie','overview':'Exact synopsis','credits':{'cast':[{'name':'Exact Actor'}]}}
        with patch.object(service,'_request',side_effect=request):
            def invoke():results.append(service.movie('Exact Movie','2024'))
            first=threading.Thread(target=invoke);second=threading.Thread(target=invoke)
            first.start();self.assertTrue(started.wait(1))
            second.start();time.sleep(.08);release.set();first.join(3);second.join(3)
        self.assertEqual(len(results),2)
        self.assertTrue(all(result and result['overview']=='Exact synopsis' for result in results))
        self.assertEqual(calls,['search/movie','movie/42'])

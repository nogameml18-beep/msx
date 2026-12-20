"""Public-data normalization and authenticated movie details regressions."""
import http.client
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

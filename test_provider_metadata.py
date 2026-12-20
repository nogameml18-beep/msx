"""Provider-first metadata and on-demand catalogue poster fallback."""
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import movie_details as md
import server
import test_catalog_api as fixture


class MetadataPriorityTests(unittest.TestCase):
    def test_primary_fields_win_while_missing_fields_are_filled(self):
        item={'name':'Provider title (2021)','year':'2021','_provider_metadata':{
            'plot':'Provider synopsis', 'duration':'103', 'vote_average':'7.6',
            'genres':'Drama', 'cast':[{'name':'Provider actor','character':'Lead'}],
            'backdrop':'http://images.example.net/art.png', 'director':'Provider director'}}
        provider={'country':'Brasil','releaseDate':'2021-07-01', 'original_title':'Original provider'}
        tmdb={'title':'Replacement title','original_title':'TMDB original','release_date':'2022-02-01',
              'runtime':71,'vote_average':6.2,'overview':'TMDB synopsis','genres':[{'name':'Action'}],
              'tagline':'TMDB tagline','backdrop_path':'/wrong.jpg',
              'credits':{'cast':[{'id':31,'name':'Provider actor','character':'Wrong','profile_path':'/actor.jpg'},
                                 {'id':32,'name':'Extra actor'}],
                         'crew':[{'job':'Director','name':'TMDB director'}]}}
        result=md.normalize(item,provider,tmdb)
        self.assertEqual(result['title'],'Provider title (2021)')
        self.assertEqual(result['original_title'],'Original provider')
        self.assertEqual(result['year'],'2021')
        self.assertEqual(result['runtime_minutes'],103)
        self.assertEqual(result['rating'],7.6)
        self.assertEqual(result['overview'],'Provider synopsis')
        self.assertEqual(result['genres'],['Drama'])
        self.assertEqual(result['countries'],['Brasil'])
        self.assertEqual(result['directors'],['Provider director'])
        self.assertEqual(result['tagline'],'TMDB tagline')
        self.assertEqual(result['backdrop_source'],'http://images.example.net/art.png')
        self.assertEqual([(row['name'],row['character']) for row in result['cast']],[('Provider actor','Lead')])
        self.assertEqual(result['cast'][0]['photo'],'https://image.tmdb.org/t/p/w185/actor.jpg')

    def test_invalid_provider_values_do_not_hide_real_fallback(self):
        result=md.normalize({'name':'Real','year':'not a year','genre':'n/a','description':'-' },
                            {'duration_minutes':'0','cast':'null','rating':'N/A'},
                            {'overview':'Real overview','genres':[{'name':'Drama'}],'runtime':91,
                             'release_date':'2020-01-01','vote_average':5.8})
        self.assertEqual((result['overview'],result['runtime_minutes'],result['rating'],result['year']),
                         ('Real overview',91,5.8,'2020'))
        self.assertEqual(result['genres'],['Drama'])
        self.assertEqual(result['cast'],[])
        self.assertEqual(md.normalize({})['title'],'')

    def test_poster_fallback_cache_persists_only_verified_public_artwork(self):
        with tempfile.TemporaryDirectory() as temp:
            db=Path(temp)/'poster-cache.sqlite3'
            result={'results':[{'id':46,'title':'Demo','release_date':'2021-01-01','poster_path':'/real.jpg'},
                               {'id':47,'title':'Demo','release_date':'1992-01-01','poster_path':'/wrong.jpg'}]}
            with patch.object(md.Metadata,'_request',return_value=result) as request:
                for _ in range(2):
                    self.assertEqual(md.Metadata().poster('Demo (2021) [4K]','2021',cache_path=db),
                                     'https://image.tmdb.org/t/p/w185/real.jpg')
                request.assert_called_once()
            with patch.object(md.Metadata,'_request',return_value=result):
                self.assertIsNone(md.Metadata().poster('Demo','',cache_path=db))


class MetadataArtworkAuthTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_artwork_lookup_is_active_catalog_scoped_and_never_uses_client_title(self):
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        store=server.CATALOG_V3.store
        store.import_stream(device['code'],io.BytesIO(
            b'#EXTM3U\n#EXTINF:-1 group-title="Movies",First (2021)\nhttps://demo.invalid/movie/1.mp4\n'
            b'#EXTINF:-1 group-title="XXX",Hidden\nhttps://demo.invalid/movie/2.mp4\n'))
        revision=store.summary(device['code'])['version']
        payload={'token':device['token'],'artwork_only':True,'version':revision,'seq':1}
        path='/api/device/movie/details'
        with patch.object(md.Metadata,'poster',return_value='https://image.tmdb.org/t/p/w185/public.jpg') as poster:
            self.assertEqual(self.post(path,{**payload,'token':'invalid'})[0],401)
            self.assertEqual(self.post(path,{**payload,'seq':2})[0],403)
            status,body,_=self.post(path,{**payload,'title':'Client-selected title'})
            self.assertEqual((status,body),(200,{'poster':'https://image.tmdb.org/t/p/w185/public.jpg'}))
            self.assertEqual(poster.call_args.args,('First (2021)','2021'))
            store.import_stream(device['code'],io.BytesIO(
                b'#EXTM3U\n#EXTINF:-1 group-title="Movies",Replacement\nhttps://second.invalid/movie/1.mp4\n'))
            self.assertEqual(self.post(path,payload)[0],409)
            poster.assert_called_once()

    def test_series_artwork_uses_active_series_ref(self):
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        store=server.CATALOG_V3.store
        store.import_stream(device['code'],io.BytesIO(
            b'#EXTM3U\n#EXTINF:-1 group-title="Series",Real Series (2023) S01E01\nhttps://demo.invalid/series/1.mp4\n'))
        revision=store.summary(device['code'])['version']
        path='/api/device/msx/series/details'
        with patch.object(md.Metadata,'poster',return_value=None) as poster:
            status,body,_=self.post(path,{'token':device['token'],'artwork_only':True,'version':revision,'seq':1})
            self.assertEqual((status,body),(200,{}))
            self.assertEqual(poster.call_args.args,('Real Series (2023)','2023'))
            self.assertIs(poster.call_args.kwargs['series'],True)

    def test_legacy_provider_artwork_mode_issues_only_opaque_active_grants(self):
        _,device,_=self.post('/api/device/register',{})
        rows=[{'name':'Film '+str(i),'group':'Cinema','url':'https://demo.invalid/movie/'+str(i)+'.mp4',
               'poster':'http://test.example.org/art/provider.png'} for i in range(63)]
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=?,playlist=? WHERE code=?',
                       (int(time.time())+3600,server.json.dumps(rows),device['code']))
        _,data,_=self.post('/api/device/status',{'token':device['token']})
        path='/api/device/movie/details'
        with patch.object(md.Metadata,'poster',side_effect=AssertionError('Provider attempt may not call TMDB')):
            status,art,_=self.post(path,{'token':device['token'],'version':data['revision'],
                                       'artwork_only':True,'provider_artwork':True,'legacy_index':62})
        self.assertEqual(status,200,art)
        self.assertRegex(art['poster'],r'^/api/device/artwork-thumb/[a-zA-Z0-9_-]{32}$')
        self.assertNotIn('provider.png',str(art))

    def test_m3u_browse_and_home_project_only_their_verified_metadata(self):
        from catalog_store import CatalogStore
        with tempfile.TemporaryDirectory() as tmp:
            store=CatalogStore(Path(tmp)/'catalog.sqlite3')
            store.import_stream('owner',io.BytesIO(
                b'#EXTM3U\n#EXTINF:5400 group-title=Movies plot="Real synopsis" year=2021 '
                b'genre=Drama rating=8.1 backdrop="http://demo.invalid/bg.png?sig=xyz",First\n'
                b'https://demo.invalid/movie/1.mp4\n'
                b'#EXTINF:-1 group-title=Movies plot="https://demo.invalid/private" rating=N/A,Other\n'
                b'https://demo.invalid/movie/2.mp4\n'))
            revision=store.summary('owner')['version']
            browse=store.vod_browse('owner',revision,'movie',relay_art=True)['items']
            first,other=browse
            self.assertEqual((first['year'],first['plot'],first['genre'],first['duration'],first['rating']),
                             ('2021','Real synopsis','Drama','90',8.1))
            self.assertNotIn('plot',other)
            self.assertNotIn('rating',other)
            self.assertNotIn('_art_metadata',first)
            self.assertEqual(first['_relay_backdrop'],'http://demo.invalid/bg.png?sig=xyz')
            self.assertEqual(store.page('owner',kind='movie',version=revision,include_relay_art=True)['items'][0]['plot'],
                             'Real synopsis')
            home=store.page('owner',kind='movie',version=revision,home_metadata=True)['items'][0]
            self.assertEqual(home['plot'],'Real synopsis')
            self.assertNotIn('xyz',str(home))
            self.assertNotIn('plot',store.page('owner',kind='movie',version=revision)['items'][0])

    def test_m3u_details_and_public_fallback_keep_provider_values(self):
        _,device,_=self.post('/api/device/register',{})
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+3600,device['code']))
        store=server.CATALOG_V3.store
        store.import_stream(device['code'],io.BytesIO(
            b'#EXTM3U\n#EXTINF:-1 group-title="Movies" plot="Provider overview" year=2021 genre=Drama rating=8.1,First\n'
            b'https://demo.invalid/movie/1.mp4\n'))
        revision=store.summary(device['code'])['version']
        path='/api/device/movie/details'
        payload={'token':device['token'],'version':revision,'seq':1}
        with patch.object(md.Metadata,'movie',return_value={'title':'Different','overview':'Public synopsis',
                          'vote_average':5.6,'genres':[{'name':'Crime'}],'runtime':92}) as upstream:
            status,body,_=self.post(path,payload)
        self.assertEqual(status,200,body)
        self.assertEqual((body['title'],body['overview'],body['year'],body['genres'],body['rating'],body['runtime_minutes']),
                         ('First','Provider overview','2021',['Drama'],8.1,92))
        upstream.assert_called_once_with('First','2021')


class XtreamProviderBrowseTests(unittest.TestCase):
    def test_signed_artwork_aliases_stay_internal_and_missing_rating_is_omitted(self):
        from xtream_direct import XtreamDirect
        service=XtreamDirect(None)
        source={'base':'http://example.net:8080','auth':{'username':'user','password':'privatePassword'}}
        def response(_owner,_revision,_source,action,**query):
            if action=='get_vod_categories':return [{'category_id':'1','category_name':'Movies'}]
            return [{'stream_id':'3','category_id':'1','name':'First','poster':'http://example.net:8080/cover.png?k=abc',
                     'backdrop':'http://example.net:8080/bg.png?sig=xyz','description':'Real overview'}]
        with patch.object(service,'_cached',side_effect=response):
            default=service.vod_browse('owner','revision',source,'movie')['items'][0]
            private=service.vod_browse('owner','revision',source,'movie',relay_art=True)['items'][0]
            page=service.page('owner','revision',source,'movie','1',relay_art=True)['items'][0]
            resolved=service.resolve_item('owner','revision',source,'movie','1','3',relay_art=True)
            found=service.search('owner','revision',source,'First',cursor={'kind':1},relay_art=True)['items'][0]
        self.assertNotIn('rating',default)
        self.assertNotIn('_relay_logo',default)
        self.assertNotIn('k=abc',str(default))
        self.assertEqual(private['_relay_logo'],'http://example.net:8080/cover.png?k=abc')
        self.assertEqual(private['_relay_backdrop'],'http://example.net:8080/bg.png?sig=xyz')
        self.assertEqual(private['plot'],'Real overview')
        for row in (page,resolved,found):
            self.assertEqual(row['logo'],'')
            self.assertEqual(row['_relay_logo'],private['_relay_logo'])
            self.assertEqual(row['_relay_backdrop'],private['_relay_backdrop'])

import contextlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from catalog_store import CatalogStore
from xtream_direct import XtreamDirect


class VodBrowseTests(unittest.TestCase):
    def test_provider_paging_orders_counts_search_and_no_tokens(self):
        now=int(time.time())
        calls=[]
        @contextlib.contextmanager
        def provider(url):
            args=parse_qs(urlsplit(url).query)
            action=args['action'][0];calls.append(action)
            if action.endswith('_categories'):
                payload=[{'category_id':'1','category_name':'Ação'},
                         {'category_id':'2','category_name':'Drama'}]
            else:
                payload=[{'stream_id':str(i),'category_id':'1' if i%2 else '2',
                          'name':('Último' if i==124 else f'Filme {i:04d}'),
                          'year':'2025' if i==125 else '2020','rating':9.8 if i==126 else 6.0,
                          'added':now-i if i<10 else now-40*86400,
                          'stream_icon':'https://image.tmdb.org/t/p/w500/test.jpg',
                          'backdrop_path':['https://site.example/secret/back.jpg']}
                         for i in range(1,2241)]
                if action=='get_series':
                    payload=[dict(r,series_id=r['stream_id'],seasons_count=3) for r in payload]
                payload.append({'stream_id':'995','series_id':'995','category_id':'90','name':'PROIBIDO'})
            yield io.BytesIO(json.dumps(payload).encode())
        direct=XtreamDirect(provider)
        source={'base':'https://tv.example','auth':{'username':'viewer','password':'secret'},'output':'mpegts'}
        first=direct.vod_browse('owner','r1',source,'movie',limit=200)
        self.assertEqual(first['total'],2240)
        self.assertEqual(len(first['items']),96)
        self.assertEqual(first['next'],96)
        self.assertEqual(first['catalog_total'],2240)
        self.assertEqual(first['recent_total'],9)
        self.assertEqual([g['count'] for g in first['categories']],[1120,1120])
        self.assertTrue(all('token' not in r and 'backdrop' not in r for r in first['items']))
        self.assertEqual(direct.vod_browse('owner','r1',source,'movie',order='year')['items'][0]['id'],'125')
        self.assertEqual(direct.vod_browse('owner','r1',source,'movie',order='rating')['items'][0]['id'],'126')
        self.assertEqual(direct.vod_browse('owner','r1',source,'movie','2',query='ultimo')['items'][0]['id'],'124')
        self.assertEqual(direct.vod_browse('owner','r1',source,'movie','1',query='último')['total'],0)
        self.assertEqual(direct.vod_browse('owner','r1',source,'movie',recent_only=True,order='recent')['total'],9)
        self.assertEqual(calls.count('get_vod_streams'),1)
        direct.invalidate('owner')
        direct.vod_browse('owner','r1',source,'movie',offset=2200)
        self.assertEqual(calls.count('get_vod_streams'),2)
        self.assertEqual(direct.vod_browse('owner','r1',source,'series')['items'][0]['seasons'],3)
        with self.assertRaises(ValueError):
            direct.vod_browse('owner','r1',source,'movie','90')

    def test_m3u_scope_keeps_metadata_only_and_no_schema_change(self):
        with tempfile.TemporaryDirectory() as directory:
            store=CatalogStore(Path(directory)/'vod.db')
            playlist=io.BytesIO(b"""#EXTM3U
#EXTINF:-1 group-title="Cinema",B filme (2025)
https://movies.example/movie/user/pass/2.mp4
#EXTINF:-1 group-title="Cinema",A filme (2020)
https://movies.example/movie/user/pass/1.mp4
#EXTINF:-1 group-title="Series",S01E01
https://movies.example/series/user/pass/1.mp4
""")
            version=store.import_stream('tenant',playlist)['version']
            result=store.vod_browse('tenant',version,'movie',order='year')
            self.assertEqual([i['name'] for i in result['items']],['B filme (2025)','A filme (2020)'])
            self.assertEqual([i['year'] for i in result['items']],['2025','2020'])
            self.assertEqual(result['total'],2)
            self.assertEqual(result['categories'],[dict(id='Cinema',name='Cinema',count=2)])
            self.assertNotIn('movies.example',json.dumps(result))
            with self.assertRaises(ValueError):
                store.vod_browse('other',version,'movie')

    def test_category_aliases_and_cached_order_keep_restricted_rows_out(self):
        source={'base':'https://tv.example','auth':{'username':'viewer','password':'secret'},'output':'mpegts'}
        @contextlib.contextmanager
        def provider(url):
            args=parse_qs(urlsplit(url).query)
            if args['action'][0].endswith('_categories'):
                data=[{'category_id':'1','category_name':'Infantil'},
                      {'category_id':'2','category_name':'Adultos XXX'}]
            else:
                data=[{'stream_id':'1','name':'Aurora','category_ids':[1]},
                      {'stream_id':'2','name':'Título restrito','category_id':'2'},
                      {'stream_id':'3','name':'Inconsistente','category_id':'1','category_ids':[1,2]}]
            yield io.BytesIO(json.dumps(data).encode())
        direct=XtreamDirect(provider)
        args=('owner','r1',source,'movie')
        self.assertEqual([i['id'] for i in direct.vod_browse(*args,parental_filter=True)['items']],['1'])
        self.assertEqual(direct.resolve_item(*args,'1','1')['id'],'1')
        matched=direct.vod_browse(*args,'2',parental_filter=True,adult_category_open=True)
        self.assertEqual([i['id'] for i in matched['items']],['2'])
        searched=direct.vod_browse(*args,'2',parental_filter=True,adult_category_open=True,query='...')
        self.assertEqual(searched['items'],[])
        direct.vod_browse(*args,parental_filter=True,offset=1)
        compiled=next(iter(direct.vod_indexes.values()))[-1]
        self.assertEqual(len(compiled['orders']),2)

    def test_category_only_provider_skips_empty_first_group_without_faking_total(self):
        requests=[]
        source={'base':'https://tv.example','auth':{'username':'viewer','password':'secret'},'output':'mpegts'}
        @contextlib.contextmanager
        def provider(url):
            args=parse_qs(urlsplit(url).query)
            if args['action'][0].endswith('_categories'):
                data=[{'category_id':'9','category_name':'Adultos XXX'},
                      {'category_id':'1','category_name':'Sem títulos'},
                      {'category_id':'2','category_name':'Drama'}]
            else:
                category=args.get('category_id',[None])[0]
                requests.append(category)
                data=[{'stream_id':'10','name':'Aurora','category_id':'2'}] if category=='2' else []
            yield io.BytesIO(json.dumps(data).encode())
        direct=XtreamDirect(provider)
        result=direct.vod_browse('owner','r1',source,'movie',parental_filter=True)
        self.assertEqual(requests,[None,'1','2'])
        self.assertIsNone(result['catalog_total'])
        self.assertTrue(result['partial_all'])
        self.assertEqual([i['name'] for i in result['items']],['Aurora'])

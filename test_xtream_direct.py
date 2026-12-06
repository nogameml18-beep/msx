import contextlib
import io
import json
import unittest
from urllib.parse import parse_qs,urlsplit
from xtream_direct import XtreamDirect,source_from_m3u

class DirectTests(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        @contextlib.contextmanager
        def opener(url):
            q=parse_qs(urlsplit(url).query);user=q['username'][0]
            action=q.get('action',['auth'])[0]
            self.calls.append((user,action,q.get('category_id',[''])[0]))
            category='1' if user=='alice' else '2'
            if action=='auth':result={'user_info':{'auth':1,'status':'Active'}}
            elif action.endswith('_categories'):result=[{'category_id':category,'category_name':'Categoria'}]
            elif action=='get_series':result=[{'series_id':5,'category_id':category,'name':'Série'}]
            elif action=='get_short_epg':result={'epg_listings':[{'title':'Tm90w61jaWFz','description':'VGVzdGU=','start_timestamp':'1700000000','stop_timestamp':'1700003600','secret':'private'}]}
            elif action=='get_vod_info':result={'info':{'plot':'História de ação','genre':'Ação','cast':'João Silva','rating':'8.5','secret':'do not expose'}}
            elif action=='get_series_info':result={'episodes':{'1':[{'id':'99','title':'Piloto','episode_num':1,'container_extension':'mkv'}]}}
            else:result=[{'stream_id':i,'category_id':category,'name':'Filme '+str(i),'container_extension':'mp4','genre':'Ação','plot':'Aventura espacial','cast':'João Silva'} for i in range(1,124)]
            yield io.BytesIO(json.dumps(result).encode())
        self.direct=XtreamDirect(opener,cache_bytes=50000)
        self.a=source_from_m3u('http://origin.example/get.php?username=alice&password=secret&type=m3u_plus&output=mpegts')
        self.b=source_from_m3u('http://origin.example/get.php?username=bob&password=other&type=m3u_plus&output=mpegts')
    def test_recognize(self):
        self.assertIsNone(source_from_m3u('https://example.invalid/list.m3u'))
        self.assertTrue(self.direct.probe(self.a))
        self.assertEqual(self.calls,[('alice','auth','')])
    def test_pagination_and_isolation(self):
        d=self.direct
        p=d.page('a','v1',self.a,'movie','1')
        self.assertEqual((len(p['items']),p['count'],p['next']),(60,123,60))
        q=d.page('a','v1',self.a,'movie','1',offset=p['next'])
        r=d.page('a','v1',self.a,'movie','1',offset=q['next'])
        self.assertEqual((len(r['items']),r['next']),(3,None))
        self.assertEqual(len([c for c in self.calls if c[1]=='get_vod_streams']),1)
        token=p['items'][0]['token']
        self.assertEqual(d.playback('a','v1',self.a,token),'http://origin.example/movie/alice/secret/1.mp4')
        with self.assertRaises(ValueError):d.playback('b','v1',self.b,token)
        with self.assertRaises(ValueError):d.playback('a','v2',self.a,token)
        with self.assertRaises(ValueError):d.page('b','v1',self.b,'movie','1')
        b=d.page('b','v1',self.b,'movie','2')
        self.assertIn('/bob/other/',d.playback('b','v1',self.b,b['items'][0]['token']))
        self.assertLessEqual(d.used,d.cache_bytes)
        d.invalidate('a')
        self.assertFalse(any(k[0]=='a' for k in d.cache))
    def test_search_and_favorite_revalidation(self):
        d=self.direct
        cursor=None;results=[];calls=0
        while True:
            p=d.search('a','v1',self.a,'Filme 1',cursor,limit=5)
            results.extend(p['items']);cursor=p['next'];calls+=1
            self.assertLess(calls,100)
            if cursor is None:break
        self.assertEqual(sum(i['kind']=='movie' for i in results),sum('1' in str(n) for n in range(1,124)))
        favorite=next(i for i in results if i['kind']=='movie')
        renewed=d.resolve_item('a','v1',self.a,favorite['kind'],favorite['category'],favorite['id'])
        self.assertEqual(renewed['id'],favorite['id'])
        self.assertIn('/alice/secret/',d.playback('a','v1',self.a,renewed['token']))
        with self.assertRaises(ValueError):d.resolve_item('b','v1',self.b,favorite['kind'],favorite['category'],favorite['id'])
        with self.assertRaises(ValueError):d.resolve_item('a','v1',self.a,'movie','1','999999')
        self.assertIsNotNone(d.search('a','v1',self.a,'x')['next'])
        with self.assertRaises(ValueError):d.search('a','v1',self.a,'!')
    def test_live_search_normalized_fragments(self):
        from xtream_direct import search_terms,matches_title
        for q in ('acao','heroi','herói ação','CAO RÓI','çã'):
            self.assertTrue(matches_title('Ação do Herói',search_terms(q)),q)
        self.assertFalse(matches_title('Ação do Herói',search_terms('herói espaço')))
        self.assertTrue(matches_title('João-Paulo',search_terms('paulo joao')))
        p=self.direct.page('a','v1',self.a,'movie','1',query='1 filme',limit=100)
        self.assertEqual(p['count'],sum('1' in str(n) for n in range(1,124)))
    def test_metadata_keywords(self):
        for q in ('acao espacial','silva categoria','aventura joao','categoria filme 123'):
            p=self.direct.page('a','v1',self.a,'movie','1',query=q,limit=100)
            self.assertGreater(p['count'],0,q)
        self.assertEqual(self.direct.page('a','v1',self.a,'movie','1',query='espacial romance')['count'],0)
    def test_epg_authorized(self):
        guide=self.direct.epg('a','v1',self.a,'1','123')
        self.assertEqual(guide[0]['title'],'Notícias')
        self.assertEqual(guide[0]['description'],'Teste')
        self.assertEqual(guide[0]['start'],1700000000)
        self.assertNotIn('secret',guide[0])
        with self.assertRaises(ValueError):self.direct.epg('b','v1',self.b,'1','123')
        with self.assertRaises(ValueError):self.direct.epg('a','v1',self.a,'1','999999')
    def test_details_authorized(self):
        info=self.direct.details('a','v1',self.a,'movie','1','123')
        self.assertEqual(info['plot'],'História de ação')
        self.assertEqual(info['rating'],'8.5')
        self.assertNotIn('secret',info)
        with self.assertRaises(ValueError):self.direct.details('b','v1',self.b,'movie','1','123')
        with self.assertRaises(ValueError):self.direct.details('a','v1',self.a,'movie','1','999999')
    def test_category_order_and_real_recent(self):
        import time
        from unittest.mock import patch
        now=int(time.time())
        rows=[{'stream_id':1,'category_id':'1','name':'Zulu','added':str(now-10)},
              {'stream_id':2,'category_id':'1','name':'Álfa','added':str(now-20)},
              {'stream_id':3,'category_id':'1','name':'Beta','added':str(now-31*86400)},
              {'stream_id':4,'category_id':'1','name':'Gama','added':str(now+1000)},
              {'stream_id':5,'category_id':'1','name':'Delta','last_modified':str(now-1)},
              {'stream_id':6,'category_id':'2','name':'Unauthorized','added':str(now-1)}]
        def cached(owner,revision,source,action,**params):
            return [{'category_id':'1','category_name':'Test'}] if action.endswith('_categories') else rows
        with patch.object(self.direct,'_cached',side_effect=cached):
            def page(order,**kw):return self.direct.page('a','v1',self.a,'movie','1',order=order,**kw)
            self.assertEqual([r['id'] for r in page('provider')['items']],['1','2','3','4','5'])
            self.assertEqual([r['id'] for r in page('az',limit=2)['items']],['2','3'])
            self.assertEqual([r['id'] for r in page('az',offset=2,limit=2)['items']],['5','4'])
            self.assertEqual([r['id'] for r in page('za')['items']],['1','4','5','3','2'])
            recent=page('recent');self.assertEqual([r['id'] for r in recent['items']],['1','2'])
            self.assertEqual(recent['count'],2);self.assertEqual(recent['items'][0]['added_at'],now-10)
            self.assertIsNone(page('provider')['items'][3]['added_at'])
            with self.assertRaises(ValueError):page('invalid')
    def test_episodes(self):
        d=self.direct
        item=d.page('a','v1',self.a,'series','1')['items'][0]
        with self.assertRaises(ValueError):d.playback('a','v1',self.a,item['token'])
        ep=d.episodes('a','v1',self.a,item['token'])[0]
        self.assertEqual(ep['season'],'1')
        self.assertEqual(d.playback('a','v1',self.a,ep['token']),'http://origin.example/series/alice/secret/99.mkv')
        with self.assertRaises(ValueError):d.episodes('b','v1',self.b,item['token'])
if __name__=='__main__':unittest.main()

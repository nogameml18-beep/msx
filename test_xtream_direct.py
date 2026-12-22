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
    def test_daily_epg_decodes_bounds_day_and_preserves_short_fallback(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from unittest.mock import patch
        now=int(datetime(2026,12,18,22,45,tzinfo=ZoneInfo('America/Bahia')).timestamp())
        entries=[{'title':'Tm90w61jaWFz','start':'2026-12-18 22:30:00','end':'2026-12-18 23:00:00'},
                 {'title':'Later','start':'2026-12-18T23:00:00-03:00','end':'2026-12-19T00:30:00-03:00'},
                 {'title':'Tomorrow','start':'2026-12-19 00:30:00','end':'2026-12-19 01:00:00'}]
        full={'server_info':{'timezone':'UTC-03:00'},'epg_listings':entries}
        old=self.direct._cached
        def fake(owner,revision,source,action,**params):
            if action=='get_simple_data_table':return full
            return old(owner,revision,source,action,**params)
        with patch.object(self.direct,'_cached',side_effect=fake):
            result=self.direct.day_epg('a','v1',self.a,'1','123',timezone_name='America/Bahia',now=now)
            self.assertEqual((result['status'],result['date']),('available','2026-12-18'))
            self.assertEqual([(p['title'],p['start_label']) for p in result['programs']],[('Notícias','22:30'),('Later','23:00')])
            with self.assertRaises(ValueError):self.direct.day_epg('a','v1',self.a,'2','123',now=now)
        def fallback(owner,revision,source,action,**params):
            if action=='get_simple_data_table':raise OSError('unavailable')
            if action=='get_short_epg':return {'epg_listings':[{'title':'Now','start_timestamp':now-30,'stop_timestamp':str((now+100)*1000)}]}
            return old(owner,revision,source,action,**params)
        with patch.object(self.direct,'_cached',side_effect=fallback):
            result=self.direct.day_epg('a','v1',self.a,'1','123',offset_minutes=-180,now=now)
            self.assertEqual((result['status'],result['source']),('unavailable','short'))
            self.assertFalse(result['future_available'])
            self.assertEqual(result['programs'][0]['end'],now+100)

    def test_scoped_search_starts_in_requested_kind_without_live_calls(self):
        movie=self.direct.search('a','v1',self.a,'Filme',limit=24,kind='movie')
        self.assertEqual(len(movie['items']),24)
        self.assertTrue(all(row['kind']=='movie' for row in movie['items']))
        self.assertIsNotNone(movie['next'])
        self.assertFalse(any(action.startswith('get_live') for _,action,_ in self.calls))
        with self.assertRaises(ValueError):
            self.direct.search('a','v1',self.a,'Série',cursor=movie['next'],kind='series')
        series=self.direct.search('a','v1',self.a,'Série',kind='series')
        self.assertEqual([row['kind'] for row in series['items']],['series'])
        self.assertIsNone(series['next'])
        default=self.direct.search('a','v1',self.a,'Filme',limit=24)
        self.assertTrue(all(row['kind']=='live' for row in default['items']))

    def test_two_day_epg_only_returns_real_days_without_refetching(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from unittest.mock import patch
        zone=ZoneInfo('America/New_York')
        # Midnight-to-midnight may be 23 hours; no assumed 86400-second day.
        now=int(datetime(2026,3,7,21,0,tzinfo=zone).timestamp())
        rows=[{'title':'Tm90w61jaWFz','description':'VGVzdGU=','start':'2026-03-07 20:30:00','end':'2026-03-07 21:15:00'},
              {'title':'Tomorrow','start':'2026-03-08 06:00:00','end':'2026-03-08 06:30:00'},
              {'title':'Not in requested range','start':'2026-03-09 08:00:00','end':'2026-03-09 09:00:00'}]
        old=self.direct._cached
        calls=[]
        def fake(owner,revision,source,action,**params):
            if action=='get_simple_data_table':
                calls.append(action)
                return {'server_info':{'timezone':'America/New_York'},'epg_listings':rows}
            return old(owner,revision,source,action,**params)
        with patch.object(self.direct,'_cached',side_effect=fake):
            result=self.direct.day_epg('a','v1',self.a,'1','123',timezone_name='America/New_York',now=now,day_count=2)
            self.assertEqual(calls,['get_simple_data_table'])
            self.assertEqual([d['offset'] for d in result['days']],[0,1])
            self.assertEqual([d['date'] for d in result['days']],['2026-03-07','2026-03-08'])
            self.assertEqual(result['days'][1]['day_end']-result['days'][1]['day_start'],23*3600)
            self.assertEqual([p['title'] for p in result['days'][0]['programs']],['Notícias'])
            self.assertEqual(result['days'][0]['programs'][0]['description'],'Teste')
            self.assertEqual([p['title'] for p in result['days'][1]['programs']],['Tomorrow'])
            rows.pop(1)
            result=self.direct.day_epg('a','v1',self.a,'1','123',timezone_name='America/New_York',now=now,day_count=2)
            self.assertEqual([d['offset'] for d in result['days']],[0])

    def test_resolved_artwork_marker_excludes_provider_credentials(self):
        from unittest.mock import patch
        images=[
            'https://image.tmdb.org/t/p/w500/a.jpg',
            'https://image.tmdb.org/t/p/w500/a.jpg?token=hidden',
            'https://origin.example/covers/a.jpg',
            'https://img.example/covers/alice/secret/a.jpg',
            'https://img.example/covers/a.jpg',
        ]
        def response(*args,**kw):
            return {'auth': [{'category_id':'1','category_name':'Movies'}]}.get(
                args[3],[{'category_id':'1','name':str(n),'stream_id':n+1,'stream_icon':url}
                         for n,url in enumerate(images)])
        with patch.object(self.direct,'categories',return_value=[{'id':'1'}]),patch.object(self.direct,'_cached',side_effect=response):
            marked=[self.direct.resolve_item('a','v1',self.a,'movie','1',str(n+1),artwork=True)
                    .get('snapshot_logo') for n in range(len(images))]
        self.assertEqual(marked,[images[0],None,None,None,images[4]])

    def test_extended_epg_handles_provider_shapes_text_midnight_and_ttl(self):
        from datetime import datetime, timezone
        from unittest.mock import patch

        now=int(datetime(2026,12,18,23,45,tzinfo=timezone.utc).timestamp())
        rows={
            'timezone':'UTC',
            'listings':{
                '2026-12-18':{
                    '0':{'title':'UHJvZ3JhbWHDp8Ojbw','description':'Descrição normal',
                         'start_ts':(now-1800)*1000,'end_ts':(now+1800)*1000},
                    '1':{'title':'Próximo','begin':'2026-12-18T23:50:00+00:00','stop_time':'2026-12-19T01:00:00+00:00'},
                },
                '2026-12-20':[{'name':'Domingo','start':'2026-12-20 08:00:00','end':'2026-12-20 09:00:00'}],
                '2026-12-25':[{'name':'Fora do limite','start':'2026-12-25 08:00:00','end':'2026-12-25 09:00:00'}],
            },
        }
        calls=[]
        original=self.direct._request
        def provider(source,action=None,**params):
            if action=='get_simple_data_table':
                calls.append((action,params['stream_id']))
                return json.dumps(rows).encode(),rows
            return original(source,action,**params)

        with patch.object(self.direct,'_request',side_effect=provider):
            with patch('xtream_direct.time.monotonic',return_value=1000):
                first=self.direct.day_epg('a','v1',self.a,'1','123',timezone_name='UTC',now=now,day_count=999)
            with patch('xtream_direct.time.monotonic',return_value=1650):
                again=self.direct.day_epg('a','v1',self.a,'1','123',timezone_name='UTC',now=now,day_count=7)
            self.assertEqual(first,again)
            self.assertEqual(calls,[('get_simple_data_table','123')])
            self.assertEqual([d['offset'] for d in first['days']],[0,1,2])
            self.assertEqual(first['programs'][0]['title'],'Programação')
            self.assertEqual(first['programs'][0]['description'],'Descrição normal')
            self.assertEqual(first['days'][1]['programs'][0]['title'],'Programação')
            self.assertEqual(first['days'][2]['programs'][0]['title'],'Domingo')
            with patch('xtream_direct.time.monotonic',return_value=1721):
                self.direct.day_epg('a','v1',self.a,'1','123',timezone_name='UTC',now=now,day_count=7)
            self.assertEqual(calls,[('get_simple_data_table','123'),('get_simple_data_table','123')])

    def test_concurrent_cache_miss_shares_request_and_isolates_results(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        d=self.direct;entered=threading.Event();release=threading.Event();joined=threading.Event()
        original=d._request;wait=d._wait_flight
        def slow(*args,**kwargs):
            entered.set()
            if not release.wait(5):raise AssertionError('fixture timeout')
            return original(*args,**kwargs)
        def follower(flight):
            joined.set();return wait(flight)
        with patch.object(d,'_request',side_effect=slow),patch.object(d,'_wait_flight',side_effect=follower),ThreadPoolExecutor(max_workers=2) as pool:
            first=pool.submit(d._cached,'a','v1',self.a,'get_vod_categories')
            try:
                self.assertTrue(entered.wait(5))
                second=pool.submit(d._cached,'a','v1',self.a,'get_vod_categories')
                self.assertTrue(joined.wait(5))
            finally:release.set()
            one,two=first.result(5),second.result(5)
        self.assertEqual(self.calls,[('alice','get_vod_categories','')])
        self.assertEqual(one,two);one[0]['category_name']='mutated'
        self.assertNotEqual(one,two)
        self.assertEqual(d._cached('a','v1',self.a,'get_vod_categories'),two)
        self.assertEqual(d.flights,{})
        self.assertEqual(d.diagnostics()['joined'],1)
        self.assertLessEqual(d.used,d.cache_bytes)

    def test_invalidation_and_failure_release_waiters_without_stale_cache(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        d=self.direct;original=d._request;wait=d._wait_flight
        for invalidate in (True,False):
            entered=threading.Event();release=threading.Event();joined=threading.Event()
            def slow(*args,**kwargs):
                entered.set()
                if not release.wait(5):raise AssertionError('fixture timeout')
                if not invalidate:raise ValueError('fixture unavailable')
                return original(*args,**kwargs)
            def follower(flight):
                joined.set();return wait(flight)
            with patch.object(d,'_request',side_effect=slow),patch.object(d,'_wait_flight',side_effect=follower),ThreadPoolExecutor(max_workers=2) as pool:
                first=pool.submit(d._cached,'a','v1',self.a,'get_vod_categories')
                try:
                    self.assertTrue(entered.wait(5))
                    second=pool.submit(d._cached,'a','v1',self.a,'get_vod_categories')
                    self.assertTrue(joined.wait(5))
                    if invalidate:d.invalidate('a')
                finally:release.set()
                for future in (first,second):
                    with self.assertRaises(ValueError):future.result(5)
            self.assertEqual(d.flights,{})
            self.assertFalse(d.cache);self.assertEqual(d.used,0)
        self.assertEqual(d.categories('a','v1',self.a,'movie')[0]['id'],'1')

    def test_cache_concurrency_limit_preserves_existing_hits(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        d=self.direct;original=d._request
        self.assertEqual(d.categories('cached','v1',self.a,'movie')[0]['id'],'1')
        entered=threading.Event();release=threading.Event()
        def slow(*args,**kwargs):
            entered.set()
            if not release.wait(5):raise AssertionError('fixture timeout')
            return original(*args,**kwargs)
        with patch('xtream_direct.MAX_CACHE_FLIGHTS',1),patch.object(d,'_request',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            first=pool.submit(d.categories,'a','v1',self.a,'movie')
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(d.categories('cached','v1',self.a,'movie')[0]['id'],'1')
                with self.assertRaisesRegex(ValueError,'ocupado'):d.categories('b','v1',self.b,'movie')
            finally:release.set()
            self.assertEqual(first.result(5)[0]['id'],'1')
        self.assertEqual(d.categories('b','v1',self.b,'movie')[0]['id'],'2')

    def test_refresh_cannot_repopulate_invalidated_owner(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        d=self.direct;entered=threading.Event();release=threading.Event()
        original=d._request
        d.categories('a','v1',self.a,'movie')
        def slow(source,action=None,**params):
            if action=='get_live_categories':
                entered.set()
                if not release.wait(5):raise AssertionError('fixture timeout')
            return original(source,action,**params)
        with patch.object(d,'_request',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(d.refresh,'a','v1',self.a)
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaisesRegex(ValueError,'andamento'):d.refresh('a','v1',self.a)
                d.invalidate('a')
                self.assertFalse(any(k[0]=='a' for k in d.cache))
            finally:release.set()
            with self.assertRaisesRegex(ValueError,'Lista alterada'):pending.result(5)
        self.assertFalse(any(k[0]=='a' for k in d.cache))
        self.assertEqual(d.refreshes,{})
        self.assertTrue(d.refresh('a','v2',self.a))
        self.assertEqual({k[1] for k in d.cache if k[0]=='a'},{'v2'})

    def test_failed_refresh_preserves_working_cache_and_releases_slot(self):
        from unittest.mock import patch
        d=self.direct;original=d._request
        d.categories('a','v1',self.a,'movie')
        before=list(d.cache.items());used=d.used
        def invalid(source,action=None,**params):
            if action=='get_series_categories':return b'[null]',[None]
            return original(source,action,**params)
        with patch.object(d,'_request',side_effect=invalid):
            with self.assertRaisesRegex(ValueError,'inválidas'):d.refresh('a','v1',self.a)
        self.assertEqual(list(d.cache.items()),before)
        self.assertEqual(d.used,used);self.assertEqual(d.refreshes,{})
        self.assertTrue(d.refresh('a','v1',self.a))

    def test_refresh_concurrency_limit(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        import threading
        d=self.direct;original=d.probe
        entered=threading.Event();release=threading.Event()
        def slow(source):
            entered.set()
            if not release.wait(5):raise AssertionError('fixture timeout')
            return original(source)
        with patch('xtream_direct.MAX_REFRESH_FLIGHTS',1),patch.object(d,'probe',side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            first=pool.submit(d.refresh,'a','v1',self.a)
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaisesRegex(ValueError,'ocupadas'):d.refresh('b','v1',self.b)
                self.assertEqual(d.categories('b','v1',self.b,'movie')[0]['id'],'2')
            finally:release.set()
            self.assertTrue(first.result(5))
        self.assertTrue(d.refresh('b','v1',self.b))
        self.assertEqual(d.refreshes,{})

    def test_diagnostics_counts_and_no_secrets(self):
        from unittest.mock import patch
        d=self.direct
        empty=d.diagnostics()
        self.assertIsNone(empty['hit_percent']);self.assertIsNone(empty['fetch_mean_ms'])
        d.categories('private-owner','private-revision',self.a,'movie')
        d.categories('private-owner','private-revision',self.a,'movie')
        first=d.diagnostics()
        self.assertEqual((first['hits'],first['misses'],first['fetch_ok'],first['hit_percent']),(1,1,1,50.0))
        self.assertEqual(first['cache_bytes'],d.used)
        self.assertGreaterEqual(first['fetch_mean_ms'],0)
        with patch.object(d,'_request',side_effect=ValueError('private-secret')):
            with self.assertRaises(ValueError):d.categories('b','v1',self.b,'movie')
            with self.assertRaises(ValueError):d.refresh('b','v1',self.b)
        self.assertTrue(d.refresh('private-owner','private-revision',self.a))
        d.invalidate('private-owner')
        final=d.diagnostics()
        self.assertEqual(final['fetch_error'],1)
        self.assertEqual(final['refresh_error'],1);self.assertEqual(final['refresh_ok'],1)
        self.assertEqual(final['active_fetches'],0);self.assertEqual(final['active_refreshes'],0)
        self.assertGreater(final['invalidations'],0)
        self.assertEqual(final['cache_bytes'],0)
        self.assertNotIn('private',json.dumps(final));self.assertNotIn('alice',json.dumps(final))
        self.assertNotIn('secret',json.dumps(final))

    def test_burst_of_32_requests_bounds_waiters_and_preserves_cache_hits(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        d=self.direct;original=d._request;wait=d._wait_flight
        d.categories('warm','v1',self.b,'movie')
        release=threading.Event();entered=threading.Event();joined=threading.Event()
        lock=threading.Lock();counts={'joined':0}
        def slow(*args,**kwargs):
            entered.set()
            if not release.wait(10):raise AssertionError('fixture timeout')
            return original(*args,**kwargs)
        def follower(flight):
            with lock:
                counts['joined']+=1
                if counts['joined']==12:joined.set()
            return wait(flight)
        with patch.object(d,'_request',side_effect=slow),patch.object(d,'_wait_flight',side_effect=follower),ThreadPoolExecutor(max_workers=32) as pool:
            lead=pool.submit(d.categories,'a','v1',self.a,'movie')
            try:
                self.assertTrue(entered.wait(5))
                followers=[pool.submit(d.categories,'a','v1',self.a,'movie') for _ in range(12)]
                self.assertTrue(joined.wait(5))
                excess=[pool.submit(d.categories,'a','v1',self.a,'movie') for _ in range(19)]
                for f in excess:
                    with self.assertRaisesRegex(ValueError,'espera'):f.result(5)
                m=d.diagnostics()
                self.assertEqual((m['active_waiters'],m['waiter_busy'],m['active_fetches']),(12,19,1))
                self.assertEqual(d.categories('warm','v1',self.b,'movie')[0]['id'],'2')
            finally:release.set()
            for f in [lead]+followers:self.assertEqual(f.result(5)[0]['id'],'1')
        self.assertEqual(d.diagnostics()['active_waiters'],0)
        self.assertEqual(self.calls.count(('alice','get_vod_categories','')),1)
        self.assertEqual(d.flights,{})
        self.assertLessEqual(d.used,d.cache_bytes)

    def test_global_waiter_limit_and_timeout_release(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        d=self.direct;original=d._request;wait=d._wait_flight
        release=threading.Event();both=threading.Barrier(3);waiting=threading.Event()
        def slow(*args,**kwargs):
            both.wait(5)
            if not release.wait(10):raise AssertionError('fixture timeout')
            return original(*args,**kwargs)
        def follower(flight):
            waiting.set();return wait(flight)
        with patch('xtream_direct.MAX_CACHE_WAITERS',1),patch('xtream_direct.CACHE_WAIT_SECONDS',1),patch.object(d,'_request',side_effect=slow),patch.object(d,'_wait_flight',side_effect=follower),ThreadPoolExecutor(max_workers=4) as pool:
            a=pool.submit(d.categories,'a','v1',self.a,'movie')
            b=pool.submit(d.categories,'b','v1',self.b,'movie')
            try:
                both.wait(5)
                f=pool.submit(d.categories,'a','v1',self.a,'movie')
                self.assertTrue(waiting.wait(5))
                with self.assertRaisesRegex(ValueError,'espera'):d.categories('b','v1',self.b,'movie')
                with self.assertRaisesRegex(ValueError,'andamento'):f.result(5)
                self.assertEqual(d.diagnostics()['active_waiters'],0)
                self.assertEqual(d.diagnostics()['timeouts'],1)
            finally:release.set()
            self.assertEqual(a.result(5)[0]['id'],'1')
            self.assertEqual(b.result(5)[0]['id'],'2')
        self.assertEqual(d.diagnostics()['active_waiters'],0)
        self.assertEqual(d.diagnostics()['waiter_busy'],1)
        self.assertEqual(d.flights,{})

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
        guide=self.direct.epg('a','v1',self.a,'1','123',now=1700000001)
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

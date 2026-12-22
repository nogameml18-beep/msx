"""Rate limiting is catalog-only and verified with deterministic provider stubs."""
from contextlib import contextmanager
from email.utils import formatdate
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlsplit

from xtream_direct import XtreamDirect
from xtream_sync import ProviderCatalogHTTP, SyncRateLimit, SyncTransport, XtreamPreparer


class Clock:
    def __init__(self):
        self.t = 50

    def mono(self):
        return self.t

    def wall(self):
        return 1_800_000_000 + self.t

    def sleep(self, delta):
        self.t += delta


class SyncOriginTests(unittest.TestCase):
    def setUp(self):
        self.storage = tempfile.TemporaryDirectory()
        self.addCleanup(self.storage.cleanup)
        self.database = Path(self.storage.name) / 'limits.sqlite3'

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def transport(self, opener, clock, **options):
        return SyncTransport(self.connect, opener, clock=clock.mono, wall_time=clock.wall,
                             sleep=clock.sleep, jitter=lambda _a, _b: 0, **options)

    def test_serializes_entire_body_by_normalized_hostname_not_account_or_port(self):
        active = []
        first_open = threading.Event()
        first_release = threading.Event()
        second_started = threading.Event()
        records = []
        failures = []

        @contextmanager
        def provider(url):
            label = urlsplit(url).path
            records.append(('open', label, time.monotonic()))
            active.append(label)
            try:
                self.assertEqual(len(active), 1)
                if label == '/first':
                    first_open.set()
                    self.assertTrue(first_release.wait(3))
                yield io.BytesIO(b'body')
            finally:
                active.remove(label)
                records.append(('close', label, time.monotonic()))

        first = SyncTransport(self.connect, provider, interval=.04)
        second = SyncTransport(self.connect, provider, interval=.04)

        def request(transport, url, ready=None):
            try:
                if ready:
                    ready.set()
                with transport.open(url) as stream:
                    self.assertEqual(stream.read(), b'body')
            except Exception as error:
                failures.append(error)

        a = threading.Thread(target=request,args=(first,'http://FIFO.example.test:80/first?account=A'))
        b = threading.Thread(target=request,args=(second,'https://fifo.example.test.:8443/second?account=B',second_started))
        a.start()
        try:
            self.assertTrue(first_open.wait(3))
            b.start()
            self.assertTrue(second_started.wait(3))
            self.assertEqual([entry[:2] for entry in records],[('open','/first')])
        finally:
            first_release.set()
            a.join(4)
            if b.ident:
                b.join(4)
        self.assertFalse(failures)
        self.assertEqual([entry[:2] for entry in records],
                         [('open','/first'),('close','/first'),('open','/second'),('close','/second')])
        self.assertGreaterEqual(records[2][2]-records[1][2],.039)

    def test_http_date_and_persisted_cooldown_before_m3u_fallback(self):
        clock = Clock()
        url = 'https://switch.example.test/player_api.php?password=not-in-logs'
        requests, waiting = [], []

        @contextmanager
        def provider(target):
            requests.append((urlsplit(target).path, clock.wall()))
            if urlsplit(target).path == '/player_api.php':
                raise ProviderCatalogHTTP(429,formatdate(clock.wall()+7,usegmt=True))
            yield io.BytesIO(b'#EXTM3U')

        first = self.transport(provider,clock,interval=0)
        with self.assertLogs('whovision.catalog',level='WARNING') as logs:
            with self.assertRaises(SyncRateLimit):
                with first.open(url,fallback=True,route='xtream_auth'):
                    self.fail('429 must not expose a body')
        self.assertIn('host=switch.example.test route=xtream_auth status=429', logs.output[0])
        self.assertIn('strategy=m3u_after_cooldown', logs.output[0])
        self.assertNotIn('password',logs.output[0])
        second = self.transport(provider,clock,interval=0,on_wait=waiting.append)
        target='https://SWITCH.example.test:8443/get.php?other=credentials'
        self.assertEqual(second.cooldown(target),7)
        with second.open(target,route='m3u_fallback') as stream:
            self.assertEqual(stream.read(),b'#EXTM3U')
        self.assertEqual(waiting,[requests[0][1]+7,None])
        self.assertEqual(requests,[('/player_api.php',requests[0][1]),('/get.php',requests[0][1]+7)])

    def test_repeated_headerless_scoped_429_can_use_m3u_only_after_backoff(self):
        clock=Clock();calls=[]
        @contextmanager
        def provider(target):
            calls.append((urlsplit(target).path,clock.mono()))
            if urlsplit(target).path=='/player_api.php':raise ProviderCatalogHTTP(429)
            yield io.BytesIO(b'#EXTM3U')
        transport=self.transport(provider,clock,interval=0)
        with self.assertLogs('whovision.catalog',level='WARNING'):
            with self.assertRaises(SyncRateLimit) as error:
                with transport.open('https://scoped.example.test/player_api.php',fallback=True,route='xtream_category'):pass
        self.assertTrue(error.exception.allow_m3u)
        self.assertEqual(calls,[('/player_api.php',50),('/player_api.php',55)])
        self.assertEqual(transport.cooldown('https://scoped.example.test/get.php'),15)
        with transport.open('https://scoped.example.test/get.php',route='m3u_fallback') as response:
            self.assertEqual(response.read(),b'#EXTM3U')
        self.assertEqual(calls[-1],('/get.php',70))

    def test_exponential_budget_when_header_missing_and_long_header_never_bypassed(self):
        clock=Clock()
        times=[]
        @contextmanager
        def always_limited(_):
            times.append(clock.mono())
            raise ProviderCatalogHTTP(429)
            yield  # pragma: no cover
        transport=self.transport(always_limited,clock,interval=0)
        with self.assertLogs('whovision.catalog',level='WARNING'):
            with self.assertRaises(SyncRateLimit) as raised:
                with transport.open('https://busy.example.test/player_api.php',fallback=True,route='xtream_bulk'):
                    self.fail('429 must not open a stream')
        self.assertEqual(times,[50,55,70,100])
        self.assertEqual(raised.exception.retry_after,60)
        self.assertFalse(raised.exception.allow_m3u)
        self.assertEqual(transport.cooldown('https://busy.example.test/player_api.php'),60)

        @contextmanager
        def very_long(_):
            raise ProviderCatalogHTTP(429,'3600')
            yield  # pragma: no cover
        with self.assertLogs('whovision.catalog',level='WARNING'):
            with self.assertRaises(SyncRateLimit) as long:
                with self.transport(very_long,clock).open('https://long.example.test/get.php'):
                    self.fail('no stream')
        self.assertEqual(long.exception.retry_after,3600)
        self.assertEqual(clock.mono(),100)

    def test_foreground_catalog_miss_shares_cooldown_and_does_not_wait(self):
        clock=Clock()
        calls=[]
        @contextmanager
        def provider(url):
            calls.append(urlsplit(url).path)
            raise ProviderCatalogHTTP(429)
            yield
        url='https://foreground.example.test/player_api.php'
        with self.assertLogs('whovision.catalog',level='WARNING'):
            for expected in (5,15,30):
                attempt=self.transport(provider,clock,interval=0,max_wait=0)
                with self.assertRaises(SyncRateLimit) as raised:
                    with attempt.open(url,route='xtream_category',background=False):
                        self.fail('429 must not open a stream')
                self.assertEqual(raised.exception.retry_after,expected)
                before=len(calls)
                with self.assertRaises(SyncRateLimit) as guarded:
                    with self.transport(provider,clock,interval=0,max_wait=0).open(
                            'http://FOREGROUND.example.test:8080/get.php',route='m3u_fallback'):
                        self.fail('host cooldown must block fallback for another route')
                self.assertFalse(guarded.exception.allow_m3u)
                self.assertEqual(len(calls),before)
                clock.sleep(expected)
        self.assertEqual(calls,['/player_api.php']*3)

    def test_staged_xtream_resume_does_not_fetch_previous_kinds_again(self):
        clock=Clock()
        calls, waiting, detail=[],[],[]
        source={'base':'https://resume.example.test','auth':{'username':'keep','password':'hidden'},'output':'ts'}
        @contextmanager
        def provider(url):
            action=parse_qs(urlsplit(url).query).get('action',['auth'])[0]
            calls.append(action)
            if action=='get_vod_categories' and calls.count(action)==1:
                raise ProviderCatalogHTTP(429,'6')
            table={
                'auth':{'user_info':{'auth':1,'status':'Active'}},
                'get_live_categories':[{'category_id':'1','category_name':'Notícias','stream_count':1}],
                'get_live_streams':[{'stream_id':11,'category_id':'1','name':'Canal'}],
                'get_vod_categories':[], 'get_vod_streams':[],
                'get_series_categories':[], 'get_series':[],
            }
            yield io.BytesIO(json.dumps(table[action]).encode())
        transport=self.transport(provider,clock,interval=0,
                                 on_wait=lambda until:waiting.append((until, list(detail))))
        with self.assertLogs('whovision.catalog',level='WARNING'):
            snapshot=XtreamPreparer(clock=clock.mono,sleep=clock.sleep,wall_time=clock.wall).prepare(
                XtreamDirect(provider),source,transport=transport,detail_progress=detail.append)
        self.assertEqual(snapshot.counts,{'live':1,'movie':0,'series':0})
        self.assertEqual(calls.count('auth'),1)
        self.assertEqual(calls.count('get_live_streams'),1)
        self.assertEqual(calls.count('get_vod_categories'),2)
        self.assertEqual(waiting[0][1],[{'live':1,'categories':1,'total':1}])
        self.assertIsNone(waiting[-1][0])


if __name__=='__main__':
    unittest.main()

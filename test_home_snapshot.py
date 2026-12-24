import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import home_curator
from home_snapshot import HomeCache, public_art


def fixture(name='Filme'):
    return {'name':name,'kind':'movie','id':'101','category':'4',
            'logo':'https://covers.example.org/images/filme.png','_extension':'mp4',
            'token':'never-on-disk','url':'http://provider/live/user/pass/101.mp4'}


class HomeSnapshotTest(unittest.TestCase):
    key=('owner','revision','xtream','movie')

    def cache(self,**kwargs):
        c=HomeCache(**kwargs)
        self.addCleanup(c.workers.shutdown)
        return c

    def test_cold_nonblocking_and_single_flight(self):
        c=self.cache()
        started,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        calls=[]
        def calculate():
            calls.append(1);started.set()
            if not release.wait(3):raise AssertionError('test did not release provider')
            return [fixture()],None
        before=time.monotonic()
        self.assertEqual(c.request(self.key,calculate,wait=.085),([], 'cold', True))
        self.assertLess(time.monotonic()-before,.35)
        self.assertTrue(started.is_set())
        for _ in range(16):
            self.assertEqual(c.request(self.key,calculate),([], 'cold', True))
        release.set()
        items,status,_=c.request(self.key,calculate,wait=2)
        self.assertEqual((items[0]['name'],status,calls),('Filme','warm',[1]))
        self.assertNotIn('token',items[0])
        self.assertNotIn('url',items[0])

    def test_initial_slice_is_transient_and_full_result_replaces_it(self):
        with tempfile.TemporaryDirectory() as directory:
            c=self.cache(directory=directory)
            release=threading.Event()
            self.addCleanup(release.set)
            def full():
                if not release.wait(3):raise AssertionError('release missing')
                return [fixture('Final ranking')],None
            initial,state,refreshing=c.request(self.key,full,wait=1,seed=lambda:[fixture('First slice')])
            self.assertEqual((initial[0]['name'],state,refreshing),('First slice','stale',True))
            self.assertEqual(list(Path(directory).glob('*.json')),[])
            # Other owner/revision cannot consume the seed.
            other=('different',*self.key[1:])
            self.assertEqual(c.request(other,lambda:([],None),wait=1)[0],[])
            release.set()
            c.workers.shutdown()
            rows,state,refreshing=c.request(self.key,full)
            self.assertEqual((rows[0]['name'],state,refreshing),('Final ranking','warm',False))
            self.assertEqual(len(list(Path(directory).glob('*.json'))),1)

    def test_stale_keeps_display_and_ignores_another_owner_or_revision(self):
        now=[10]
        c=self.cache(fresh=5,stale=100,clock=lambda:now[0])
        self.assertEqual(c.request(self.key,lambda:([fixture()],None),wait=2)[1],'warm')
        now[0]=16
        release=threading.Event()
        self.addCleanup(release.set)
        def fail():
            release.wait(2)
            raise OSError('upstream inaccessible')
        previous,state,refreshing=c.request(self.key,fail)
        self.assertEqual((previous[0]['name'],state,refreshing),('Filme','stale',True))
        for key in (('other',*self.key[1:]),(self.key[0],'new',*self.key[2:])):
            self.assertEqual(c.request(key,fail),([], 'cold', True))
        release.set()
        c.workers.shutdown()
        self.assertEqual(c.request(self.key,fail)[0],previous)

    def test_disk_survives_reopen_without_tokens_or_signed_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            c=self.cache(directory=directory)
            secret=fixture('Outro')
            secret.update(id='102',logo='https://covers.example.org/images/private.png',
                          _public_logo=False,plot='real-secret-value',_private_fields=('plot',))
            c.request(self.key,lambda:([fixture(),secret],None),wait=2)
            c.workers.shutdown()
            path=next(Path(directory).glob('*.json'))
            raw=path.read_text()
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            for forbidden in ('never-on-disk','provider/live','private.png','real-secret-value','owner','revision'):
                self.assertNotIn(forbidden,raw)
            self.assertEqual(json.loads(raw)['rows'][0]['logo'],fixture()['logo'])
            newer=self.cache(directory=directory)
            release=threading.Event()
            self.addCleanup(release.set)
            op=lambda: (release.wait(2) and [fixture()] or [],None)
            restored,state,_=newer.request(self.key,op,wait=1)
            self.assertEqual(state,'stale')
            self.assertEqual(restored[0]['logo'],fixture()['logo'])
            release.set()
            newer.workers.shutdown()

    def test_public_art_rejects_private_signed_and_dynamic_paths(self):
        self.assertTrue(public_art(fixture()['logo']))
        self.assertTrue(public_art('https://image.tmdb.org/t/p/w780/a.jpg'))
        for value in ('https://localhost/images/a.jpg',
                      'https://192.168.0.2/images/a.jpg',
                      'https://127.1/images/a.jpg',
                      'https://provider.example/images/a.jpg?password=p',
                      'https://n:p@provider.example/images/a.jpg',
                      'https://provider.example/live/user/pass/images/a.jpg',
                      'https://provider.example/images/../a.jpg'):
            self.assertFalse(public_art(value),value)

    def test_cold_tmdb_never_blocks_local_ranking(self):
        release=threading.Event()
        started=threading.Event()
        def slow(*args):
            started.set();release.wait(3)
        with patch.dict(home_curator._cache,{},clear=True), patch.dict('os.environ',{'TMDB_API_KEY':'fake'}), patch.object(home_curator,'_refresh',side_effect=slow):
            try:
                before=time.monotonic()
                ranking=home_curator.rank([fixture()], 'movie',home_curator.popularity('movie'))
                self.assertLess(time.monotonic()-before,.25)
                self.assertTrue(started.wait(1))
                self.assertTrue(home_curator.popularity_pending('movie'))
                self.assertEqual(ranking[0]['name'],'Filme')
            finally:
                release.set()


class HomeSnapshotRefreshTests(unittest.TestCase):
    def test_force_refresh_discards_older_flight_and_preserves_other_owner(self):
        cache=HomeCache()
        self.addCleanup(cache.workers.shutdown)
        key=('alice','revision','xtream','movie')
        other=('bob','revision','xtream','movie')
        entered=threading.Event()
        release=threading.Event()
        def row(title):
            return [{'kind':'movie','id':'1','name':title}],None
        def original():
            entered.set()
            release.wait(5)
            return row('Antigo')
        try:
            cache.request(other,lambda:row('Outro catálogo'),wait=1)
            cache.request(key,original)
            self.assertTrue(entered.wait(1))
            cache.invalidate(*key[:3])
            result,state,_=cache.request(key,lambda:row('Atualizado'),wait=1)
            self.assertEqual((result[0]['name'],state),('Atualizado','warm'))
            self.assertEqual(cache.request(other,lambda:row('Não buscar'))[0][0]['name'],'Outro catálogo')
        finally:
            release.set()
        cache.workers.shutdown(wait=True)
        self.assertEqual(cache.request(key,lambda:row('Não buscar'))[0][0]['name'],'Atualizado')


class HomeSnapshotHttpTests(unittest.TestCase):
    def test_warmup_scoped_and_mints_fresh_item_token(self):
        import contextlib
        from http.client import HTTPConnection
        import io
        from http.server import ThreadingHTTPServer
        from urllib.parse import parse_qs,urlsplit

        from catalog_jobs import CatalogJobs
        import server

        calls=[]
        @contextlib.contextmanager
        def provider(url):
            query=parse_qs(urlsplit(url).query)
            action=query.get('action',[''])[0]
            calls.append(action)
            if action.endswith('_categories'):
                result=[{'category_id':'4','category_name':'Filmes'}]
            elif action in ('get_vod_streams','get_series'):
                result=[{'stream_id':101,'series_id':201,'category_id':'4','name':'Filme',
                         'stream_icon':fixture()['logo'],'cover':fixture()['logo']}]
                if action=='get_vod_streams':
                    result.append({'stream_id':102,'category_id':'4','name':'Outro',
                                   'stream_icon':'https://covers.example.org/images/testuser/outro.jpg',
                                   'plot':'testuser secret'})
            else:
                result={'user_info':{'auth':1,'status':'Active'}}
            yield io.BytesIO(json.dumps(result).encode())

        with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
            root=Path(directory)
            cache=HomeCache(root/'snapshot')
            jobs=CatalogJobs(root/'catalog.sqlite3',opener=provider)
            stack.callback(jobs.close)
            stack.callback(cache.workers.shutdown)
            stack.enter_context(patch.multiple(server,DB=root/'db.sqlite3',CATALOG_V3=jobs,
                                HOME_CACHE=cache,SESSIONS={},ATTEMPTS={},PUBLIC='',RAILWAY=False))
            server.init()
            http=stack.enter_context(ThreadingHTTPServer(('127.0.0.1',0),server.Handler))
            threading.Thread(target=http.serve_forever,daemon=True).start()
            stack.callback(http.shutdown)

            def post(route,**data):
                client=HTTPConnection('127.0.0.1',http.server_port,timeout=3)
                try:
                    client.request('POST','/api/device/'+route,json.dumps(data),{'Content-Type':'application/json'})
                    response=client.getresponse()
                    return response.status,json.loads(response.read())
                finally:client.close()

            _,device=post('register')
            _,other=post('register')
            warm={'home_warmup':True,'supports_v3':True,'supports_xtream':True}
            self.assertEqual(post('status',token=device['token'],**warm)[1]['status'],'pending')
            self.assertEqual(calls,[])
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=?',(int(time.time())+600,))
            jobs.enqueue(device['code'],'https://provider.example/get.php?username=testuser&password=secret&type=m3u_plus')
            self.assertTrue(jobs.process_one())
            _,status=post('status',token=device['token'],**warm)
            self.assertEqual(status['status'],'active')
            revision=status['revision']
            home={'home_fast':True,'version':revision,'kind':'movie'}
            self.assertEqual(post('catalog/home',token=other['token'],**home)[0],409)
            for _ in range(8):
                code,payload=post('catalog/home',token=device['token'],**home)
                if code==200 and payload['items']:break
                time.sleep(.05)
            self.assertEqual(code,200)
            row=payload['items'][0]
            self.assertEqual(row['snapshot_logo'],fixture()['logo'])
            self.assertEqual(row['snapshot']['logo'],fixture()['logo'])
            self.assertNotIn('token',row['snapshot'])
            self.assertNotIn('_extension',row['snapshot'])
            private=next(item for item in payload['items'] if item['id']=='102')
            self.assertNotIn('logo',private['snapshot'])
            self.assertNotIn('plot',private['snapshot'])
            self.assertEqual(jobs.direct._verify(device['code'],revision,row['token']),('movie','101','mp4'))
            # Both media kinds are warmed even though only the movie route was requested.
            cache.workers.shutdown()
            self.assertIn('get_series',calls)
            self.assertNotIn(row['token'],''.join(path.read_text() for path in (root/'snapshot').glob('*.json')))
            with server.connect() as db:db.execute('UPDATE devices SET blocked=1 WHERE code=?',(device['code'],))
            self.assertEqual(post('catalog/home',token=device['token'],**home)[0],403)

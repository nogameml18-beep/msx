import contextlib
import http.client
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
import server
from urllib.parse import parse_qs,urlsplit
from catalog_jobs import CatalogJobs

M3U=b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Example film\nhttps://example.invalid/movie/1.mp4\n#EXTINF:-1 group-title="TV",Example channel\nhttps://example.invalid/live/2.m3u8\n'
@contextlib.contextmanager
def fake_open(url):
    u=urlsplit(url);q=parse_qs(u.query)
    if u.path=='/player_api.php':
        user=q['username'][0];action=q.get('action',[''])[0]
        category='1' if user=='alice' else '2'
        if not action:result={'user_info':{'auth':0 if user=='bad' else 1,'status':'Active'}}
        elif action.endswith('_categories'):result=[{'category_id':category,'category_name':'Categoria'}]
        elif action=='get_series':result=[{'series_id':8,'category_id':category,'name':'Series'}]
        elif action=='get_series_info':result={'episodes':{'1':[{'id':'9','title':'Pilot','episode_num':1,'container_extension':'mp4'}]}}
        else:result=[{'stream_id':i,'category_id':category,'name':'Item '+str(i),'container_extension':'mp4'} for i in range(1,63)]
        yield io.BytesIO(json.dumps(result).encode())
    else:yield io.BytesIO(M3U if 'bad' not in url else b'invalid\n')

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        server.DB=Path(self.tmp.name)/'legacy.sqlite3'
        server.PASSWORD='test-password-12345'
        server.PUBLIC=''
        server.RAILWAY=False
        server.SESSIONS.clear();server.ATTEMPTS.clear()
        server.init()
        server.CATALOG_V3=CatalogJobs(Path(self.tmp.name)/'catalog.sqlite3',opener=fake_open)
        self.http=server.BoundedHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        server.CATALOG_V3.close();server.CATALOG_V3=None
        self.tmp.cleanup()
    def post(self,path,data,cookie=None):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        headers={'Content-Type':'application/json'}
        if cookie:headers['Cookie']=cookie
        try:
            c.request('POST',path,body=json.dumps(data),headers=headers)
            r=c.getresponse();return r.status,json.loads(r.read()),r.getheader('Set-Cookie')
        finally:c.close()
    def legacy_playlist(self,*devices):
        # Legacy accounts predate V3. Keep the primary V3 slot empty for catalog tests.
        with server.connect() as db:
            db.executemany('UPDATE devices SET playlist=? WHERE code=?',
                           [(json.dumps(server.parse_m3u(M3U.decode())),d['code']) for d in devices])
    def test_bounded_http_connections_overload_and_recovery(self):
        import socket,time
        from http.server import BaseHTTPRequestHandler
        entered=threading.Event()
        release=threading.Event()
        class Fixture(BaseHTTPRequestHandler):
            timeout=0.2
            def do_GET(self):
                if self.path=='/hold':
                    entered.set()
                    release.wait(3)
                if self.path=='/fail':raise RuntimeError('synthetic handler failure')
                self.send_response(200);self.send_header('Content-Length','0');self.end_headers()
        class QuietServer(server.BoundedHTTPServer):
            def handle_error(self,request,client_address):pass
        fixture_server=QuietServer(('127.0.0.1',0),Fixture,max_connections=1)
        thread=threading.Thread(target=fixture_server.serve_forever,daemon=True);thread.start()
        def get(path):
            c=http.client.HTTPConnection('127.0.0.1',fixture_server.server_port,timeout=3)
            try:
                c.request('GET',path);r=c.getresponse();r.read();return r.status,r.getheader('Retry-After')
            finally:c.close()
        def idle():
            deadline=time.monotonic()+3
            while fixture_server.connection_stats()['active'] and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(fixture_server.connection_stats()['active'],0)
        first=socket.create_connection(('127.0.0.1',fixture_server.server_port),timeout=3)
        try:
            first.sendall(b'GET /hold HTTP/1.0\r\nHost: localhost\r\n\r\n')
            self.assertTrue(entered.wait(2))
            self.assertEqual(get('/health'),(503,'2'))
            self.assertEqual(fixture_server.connection_stats(),{'limit':1,'active':1,'peak':1,'rejected':1})
            release.set()
            self.assertIn(b' 200 ',first.recv(4096).split(b'\r\n',1)[0])
            idle()
            with self.assertRaises(http.client.RemoteDisconnected):get('/fail')
            idle()
            self.assertEqual(get('/health')[0],200);idle()
            with socket.create_connection(('127.0.0.1',fixture_server.server_port),timeout=3) as stalled:
                stalled.sendall(b'GET / HTTP/1.0\r\n')
                deadline=time.monotonic()+2
                while not fixture_server.connection_stats()['active'] and time.monotonic()<deadline:time.sleep(.005)
                self.assertEqual(fixture_server.connection_stats()['active'],1)
                idle()
            self.assertEqual(get('/health')[0],200);idle()
        finally:
            release.set();first.close();fixture_server.shutdown();fixture_server.server_close();thread.join()

    def test_http_body_budget_and_device_limit(self):
        import socket,time
        fixture_server=server.BoundedHTTPServer(('127.0.0.1',0),server.Handler,body_budget=256)
        thread=threading.Thread(target=fixture_server.serve_forever,daemon=True);thread.start()
        def post(body,path='/api/device/register'):
            c=http.client.HTTPConnection('127.0.0.1',fixture_server.server_port,timeout=3)
            try:
                c.request('POST',path,body=body,headers={'Content-Type':'application/json'})
                r=c.getresponse();r.read();return r.status,r.getheader('Retry-After')
            finally:c.close()
        def reserved(value):
            deadline=time.monotonic()+3
            while fixture_server.body_stats()['reserved_bytes']!=value and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(fixture_server.body_stats()['reserved_bytes'],value)
        try:
            with socket.create_connection(('127.0.0.1',fixture_server.server_port),timeout=3) as first:
                first.sendall(b'POST /api/device/register HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: 200\r\n\r\n{')
                reserved(200)
                self.assertEqual(post(b'{}'+b' '*98),(503,'2'))
                self.assertEqual(fixture_server.body_stats()['rejected'],1)
                self.assertEqual(post(b'{}')[0],200)
                reserved(200)
            reserved(0)
            self.assertEqual(post(b'{invalid')[0],400);reserved(0)
            self.assertEqual(post(b'{}'+b' '*98)[0],200);reserved(0)
            self.assertGreaterEqual(fixture_server.body_stats()['peak_bytes'],202)
        finally:fixture_server.shutdown();fixture_server.server_close();thread.join()
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=3)
        try:
            c.request('POST','/api/device/register',body=b'{}'+b' '*65535,headers={'Content-Type':'application/json'})
            r=c.getresponse();self.assertEqual(r.status,400);r.read()
        finally:c.close()
        self.assertEqual(self.http.body_stats()['reserved_bytes'],0)
        self.assertEqual(self.post('/api/device/register',{})[0],200)

    def test_episode_wire_cap_uses_utf8_and_preserves_both_shapes(self):
        from unittest.mock import patch
        rows=[{'name':'Ação · edição 漢字','id':1},{'name':'Episódio 2','id':2}]
        version='a'*32
        for key in (None,version):
            exact=server.encode_episode_response(rows,key)
            self.assertGreater(len(exact),len(exact.decode()))
            with patch.object(server,'EPISODE_RESPONSE_LIMIT',len(exact)):
                self.assertEqual(server.encode_episode_response(rows,key),exact)
                self.assertEqual(json.loads(exact),rows if key is None else {'version':version,'items':rows})
            with patch.object(server,'EPISODE_RESPONSE_LIMIT',len(exact)-1):
                self.assertIsNone(server.encode_episode_response(rows,key))

    def test_m3u_episode_api_is_scoped_and_omits_duplicate_variants_and_playback_urls(self):
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        _,device,_=self.post('/api/device/register',{})
        self.legacy_playlist(device)
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':'Episodes','days':30},cookie)[0],200)
        rows=['#EXTM3U']
        for group,name,stream in [('A','1 Contra Todos - S01E01 - Piloto [4K]','4k.mkv'),
                                  ('B','1 Contra Todos - S01E01 - Piloto [FHD]','fhd.mp4'),
                                  ('B','1 Contra Todos - S01E02 - Segundo','second.mp4')]:
            rows.extend([f'#EXTINF:-1 group-title="{group}",{name}',f'https://example.invalid/series/{stream}'])
        revision=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(('\n'.join(rows)+'\n').encode()))['version']
        request={'token':device['token'],'version':revision,'seq':1}
        path='/api/device/catalog/episodes'
        status,result,_=self.post(path,request)
        self.assertEqual(status,200)
        self.assertEqual([(e['seq'],e['name']) for e in result['items']],[(2,'Piloto'),(3,'Segundo')])
        self.assertNotIn('https://example.invalid',json.dumps(result))
        from unittest.mock import patch
        with patch.object(server,'EPISODE_RESPONSE_LIMIT',120):
            oversized,payload,_=self.post(path,request)
            self.assertEqual((oversized,payload['error_code']),(413,'episode_payload_limit'))
            self.assertNotIn('items',payload)
            self.assertEqual(self.post(path,dict(request,token='bad'))[0],401)
        self.assertEqual(self.post(path,dict(request,version='0'*32))[0],404)
        self.assertEqual(self.post(path,dict(request,token='bad'))[0],401)
        self.assertEqual(self.post('/api/admin/update',{'action':'block','code':device['code']},cookie)[0],200)
        self.assertEqual(self.post(path,request)[0],403)

    def test_grouped_vod_native_opt_in_and_variant_route_authorization(self):
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        _,device,_=self.post('/api/device/register',{})
        self.legacy_playlist(device)
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':'VOD','days':30},cookie)[0],200)
        with server.CATALOG_V3.store.connect() as db:db.execute('INSERT OR IGNORE INTO catalog_vod_group_optin VALUES (?)',(device['code'],))
        rows=['#EXTM3U']
        for i,(kind,name) in enumerate((('movie','Filme (2003) [HD]'),('movie','Filme (2003) [L]'),
                ('series','Série (2021) [HD] S01E01'),('series','Série (2021) [L] S01E01')),1):
            rows.extend((f'#EXTINF:-1 group-title="Cinema",{name}',f'https://example.invalid/{kind}/user/password/{i}.mp4'))
        revision=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(('\n'.join(rows)+'\n').encode()))['version']
        request={'token':device['token'],'version':revision,'kind':'movie'}
        browse='/api/device/catalog/vod-browse';variant='/api/device/catalog/vod-variants'
        self.assertEqual(self.post(browse,request)[1]['total'],2)
        status,data,_=self.post(browse,dict(request,vod_groups=True))
        self.assertEqual((status,data['total'],data['vod_groups']),(200,1,True))
        status,sources,_=self.post(variant,dict(request,seq=data['items'][0]['seq']))
        self.assertEqual(status,200)
        self.assertEqual([r['seq'] for r in sources['items']],[1,2]);self.assertEqual(sources['anchor']['seq'],1)
        self.assertNotIn('https://example.invalid',json.dumps(sources))
        self.assertEqual(self.post(variant,dict(request,seq=1,version='0'*32))[0],409)
        self.assertEqual(self.post(variant,dict(request,seq=1,token='bad'))[0],401)
        path='/api/device/catalog/episodes'
        status,data,_=self.post(path,dict(request,seq=3,vod_groups=True))
        self.assertEqual((status,data['vod_groups'],len(data['items']),data['items'][0]['variants_count']),(200,True,1,2))
        from unittest.mock import patch
        with patch.object(server,'EPISODE_RESPONSE_LIMIT',100):
            self.assertEqual(self.post(path,dict(request,seq=3,vod_groups=True))[0],413)
        self.assertEqual(self.post('/api/admin/update',{'action':'block','code':device['code']},cookie)[0],200)
        self.assertEqual(self.post(variant,dict(request,seq=1))[0],403)

    def test_grouped_xtream_native_route_managed_retrofit(self):
        import time
        _,device,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        self.legacy_playlist(device);jobs=server.CATALOG_V3
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':'Test','days':30},cookie)[0],200)
        status,job,_=self.post('/api/admin/playlists',{'action':'add','code':device['code'],'name':'Direct','url':'http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts'},cookie)
        self.assertEqual(status,202);jobs.process_one()
        owner=jobs.selected_owner(device['code']);revision=jobs.direct_source(owner)[0]
        from test_xtream_sync import Fixture
        from xtream_sync import save_snapshot
        fixture=Fixture()
        with jobs.store.connect() as db:save_snapshot(db,owner,revision,fixture.run())
        jobs.direct.invalidate(owner)
        base={'token':device['token'],'version':revision,'vod_groups':True}
        def pending(path,request):
            for _ in range(80):
                status,result,_=self.post(path,request)
                if status!=503:return status,result
                self.assertEqual(result.get('state'),'vod_groups_pending')
                time.sleep(.025)
            self.fail('group index remained pending')
        path='/api/device/catalog/vod-browse'
        status,page=pending(path,dict(base,kind='movie'))
        self.assertEqual(status,200);self.assertTrue(page['vod_groups'])
        self.assertEqual(page['catalog_total'],3)
        item=page['items'][0]
        status,variants=pending('/api/device/catalog/vod-variants',dict(base,kind='movie',category=item['category'],id=item['id']))
        self.assertEqual(status,200)
        self.assertEqual(variants['anchor']['id'],item['id']);self.assertNotIn('token',json.dumps(variants))
        self.assertEqual(self.post('/api/device/catalog/vod-variants',dict(base,kind='movie',category='999',id=item['id']))[0],404)
        status,page=pending(path,dict(base,kind='series'))
        self.assertEqual(status,200);self.assertTrue(page['vod_groups'])
        show=page['items'][0]
        status,resolved,_=self.post('/api/device/xtream/resolve',dict(base,kind='series',category=show['category'],id=show['id']))
        self.assertEqual(status,200)
        status,episodes=pending('/api/device/xtream/episodes',dict(base,item_token=resolved['token'],category=show['category']))
        self.assertEqual(status,200);self.assertTrue(episodes['vod_groups'])
        episode=episodes['items'][0]
        status,variants=pending('/api/device/catalog/vod-variants',dict(base,kind='episode',category=episode['category'],id=episode['id'],series_id=episode['series_id']))
        self.assertEqual(status,200);self.assertEqual(variants['anchor']['episode_key'],episode['episode_key'])
        self.assertNotIn('token',json.dumps(variants))
        status,granted,_=self.post('/api/device/xtream/episodes',dict(base,item_token=resolved['token'],category=show['category'],episode_id=episode['id']))
        self.assertEqual(status,200);self.assertTrue(granted[0]['token'])

    def test_concurrent_device_catalog_isolation_and_license(self):
        from concurrent.futures import ThreadPoolExecutor
        import time
        import math
        workers=12
        st,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        self.assertEqual(st,200);cookie=cookie.split(';')[0]
        devices=[]
        for n in range(workers):
            st,device,_=self.post('/api/device/register',{})
            self.assertEqual(st,200)
            self.legacy_playlist(device)
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':'Load fixture','days':30},cookie)[0],200)
            rows=['#EXTM3U']
            for item in range(125):
                rows.extend([f'#EXTINF:-1 group-title="Filmes",Cliente {n:02d} Filme {item:03d}',f'https://example.invalid/movie/{n}/{item}.mp4'])
            imported=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(('\n'.join(rows)+'\n').encode()))
            devices.append((device,imported['version']))
        barrier=threading.Barrier(workers,timeout=10)
        def simulate(n):
            device,version=devices[n]
            token=device['token']
            elapsed=[]
            def call(endpoint,data,status=200):
                started=time.monotonic()
                result,body,_=self.post('/api/device/'+endpoint,{'token':token,**data})
                elapsed.append((time.monotonic()-started)*1000)
                self.assertEqual(result,status,(n,endpoint,result))
                return body
            barrier.wait()
            self.assertEqual(call('status',{'supports_v3':True})['status'],'active')
            self.assertEqual(call('catalog/summary',{})['version'],version)
            page=call('catalog/page',{'version':version,'kind':'movie','limit':60})
            self.assertEqual(len(page['items']),60)
            self.assertTrue(all(row['name'].startswith(f'Cliente {n:02d} ') for row in page['items']))
            second=call('catalog/page',{'version':version,'kind':'movie','limit':60,'after':page['next']})
            self.assertEqual(len(second['items']),60)
            self.assertEqual(second['items'][0]['seq'],61)
            result=call('catalog/play',{'version':version,'seq':1})
            self.assertEqual(result['url'],f'https://example.invalid/movie/{n}/0.mp4')
            foreign=devices[(n+1)%workers][1]
            denied=call('catalog/play',{'version':foreign,'seq':1},404)
            self.assertNotIn('url',denied)
            return elapsed
        with ThreadPoolExecutor(max_workers=workers) as pool:
            measurements=[ms for batch in pool.map(simulate,range(workers)) for ms in batch]
        self.assertEqual(len(measurements),72)
        self.assertEqual(self.post('/api/admin/update',{'action':'block','code':devices[0][0]['code']},cookie)[0],200)
        denied,body,_=self.post('/api/device/catalog/play',{'token':devices[0][0]['token'],'version':devices[0][1],'seq':1})
        self.assertEqual(denied,403);self.assertNotIn('url',body)
        self.assertEqual(self.post('/api/device/catalog/play',{'token':devices[1][0]['token'],'version':devices[1][1],'seq':1})[0],200)
        deadline=time.monotonic()+3
        while self.http.connection_stats()['active'] and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(self.http.connection_stats()['active'],0)
        self.assertEqual(self.http.connection_stats()['rejected'],0)
        self.assertEqual(self.http.body_stats()['reserved_bytes'],0)
        ordered=sorted(measurements)
        print(f'HTTP catalog concurrency: {workers} synthetic devices, {len(ordered)} requests, p50={ordered[math.ceil(len(ordered)*.50)-1]:.1f} ms, p95={ordered[math.ceil(len(ordered)*.95)-1]:.1f} ms, max={ordered[-1]:.1f} ms, peak connections={self.http.connection_stats()["peak"]}',flush=True)

    def test_explicit_https_domains_and_same_origin_requests(self):
        from unittest.mock import patch
        app='app.example.invalid';panel='painel.example.invalid'
        allowed=server.public_origins('https://'+app+', https://'+panel+'/')
        for invalid in ('http://app.example.invalid','https://*.example.invalid','https://app.example.invalid/path','https://app.example.invalid:443','https://app.example.invalid@evil.invalid'):
            with self.assertRaises(ValueError):server.public_origins(invalid)
        def request(method,path,host,origin=None,body=None,forwarded=None):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            headers={'Host':host}
            if origin:headers['Origin']=origin
            if forwarded:headers['X-Forwarded-Host']=forwarded
            if body is not None:headers['Content-Type']='application/json'
            try:
                c.request(method,path,body=json.dumps(body) if body is not None else None,headers=headers)
                r=c.getresponse();return r.status,r.read(),r.getheader('Set-Cookie')
            finally:c.close()
        with patch.object(server,'PUBLIC_ORIGINS',allowed),patch.object(server,'PUBLIC','https://old.example.invalid'):
            for host in (app,panel):
                status,raw,_=request('GET','/msx/start.json',host)
                self.assertEqual(status,200)
                self.assertEqual(json.loads(raw)['parameter'],'content:https://'+host+'/msx/launch.json')
            self.assertEqual(request('GET','/tv',app)[0],200)
            self.assertEqual(request('GET','/admin',panel)[0],200)
            self.assertEqual(request('GET','/msx/start.json','evil.invalid',forwarded=app)[0],403)
            self.assertEqual(request('GET','/health','health.internal')[0],200)
            login={'email':'admin@example.invalid','password':server.PASSWORD}
            self.assertEqual(request('POST','/api/admin/login',panel,'https://'+app,login)[0],403)
            self.assertEqual(request('POST','/api/admin/login','evil.invalid','https://'+panel,login,forwarded=panel)[0],403)
            status,_,cookie=request('POST','/api/admin/login',panel,'https://'+panel,login)
            self.assertEqual(status,200);self.assertIn('; Secure',cookie);self.assertNotIn('Domain=',cookie)
            self.assertEqual(request('POST','/api/device/register',app,'https://'+app,{})[0],200)
            self.assertEqual(request('POST','/api/admin/backup','evil.invalid')[0],403)

    def test_http_body_framing_rejects_truncated_and_ambiguous_requests(self):
        import socket
        def raw(headers,body):
            with socket.create_connection(('127.0.0.1',self.http.server_port),timeout=5) as sock:
                sock.sendall(b'POST /api/device/register HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n'+headers+b'\r\n'+body)
                sock.shutdown(socket.SHUT_WR)
                out=b''
                while True:
                    chunk=sock.recv(4096)
                    if not chunk:break
                    out+=chunk
                return out
        for headers,body in [(b'Content-Length: 2\r\nContent-Length: 2\r\n',b'{}'),
                             (b'Content-Length: 2\r\nTransfer-Encoding: chunked\r\n',b'{}'),
                             (b'Content-Length: 8\r\n',b'{}'),
                             (b'Content-Length: +2\r\n',b'{}')]:
            self.assertIn(b' 400 ',raw(headers,body).split(b'\r\n',1)[0])
        with server.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM devices').fetchone()[0],0)
        self.assertEqual(self.post('/api/device/register',{})[0],200)

    def test_rate_registry_capacity_expiry_and_existing_keys(self):
        from unittest.mock import patch
        server.ATTEMPTS.clear()
        handler=object.__new__(server.Handler)
        with patch.object(server,'RATE_KEY_LIMIT',2),patch.object(server,'RATE_LAST_SWEEP',0),patch('server.time.time',return_value=10000) as clock:
            self.assertTrue(handler.rate('first',2,3600))
            self.assertTrue(handler.rate('second',1,600))
            self.assertFalse(handler.rate('third',1,600))
            self.assertTrue(handler.rate('first',2,3600))
            self.assertFalse(handler.rate('first',2,3600))
            self.assertEqual(len(server.ATTEMPTS),2)
            clock.return_value=10061
            self.assertFalse(handler.rate('first',2,3600))
            self.assertFalse(handler.rate('third',1,600))
            clock.return_value=13661
            self.assertTrue(handler.rate('third',1,600))
            self.assertEqual(set(server.ATTEMPTS),{'third'})

    def test_session_cleanup_capacity_rotation_and_expired_delegation(self):
        import time
        from unittest.mock import patch
        login={'email':'admin@example.invalid','password':server.PASSWORD}
        _,_,cookie=self.post('/api/admin/login',login)
        admin=cookie.split(';')[0];old=admin.split('=',1)[1]
        st,group,_=self.post('/api/admin/subresellers',{'name':'Session reseller','email':'session@example.invalid','password':'fixture-password-123'},admin)
        self.assertEqual(st,201)
        now=time.time()
        with server.LOCK:
            server.SESSIONS['expired']={'role':'admin','expires':now-1}
        with patch.object(server,'SESSION_LIMIT',1):
            # A new login cannot evict a valid session belonging to another browser.
            self.assertEqual(self.post('/api/admin/login',login)[0],503)
            self.assertNotIn('expired',server.SESSIONS)
            self.assertIn(old,server.SESSIONS)
            st,_,cookie=self.post('/api/admin/login',login,admin)
            self.assertEqual(st,200)
            admin=cookie.split(';')[0];new=admin.split('=',1)[1]
            self.assertNotEqual(old,new);self.assertNotIn(old,server.SESSIONS)
            st,_,cookie=self.post('/api/admin/delegation/start',{'group_id':group['group_id']},admin)
            self.assertEqual(st,200)
            delegated=cookie.split(';')[0];sid=delegated.split('=',1)[1]
            with server.LOCK:
                server.SESSIONS[sid]['expires']=now-1
                server.Handler.prune_sessions_locked(now,force=True)
                self.assertIn(sid,server.SESSIONS)
            self.assertEqual(self.post('/api/admin/pix-settings',{},delegated)[0],401)
            st,_,cookie=self.post('/api/admin/delegation/return',{},delegated)
            self.assertEqual(st,200);self.assertNotIn(sid,server.SESSIONS)
            admin=cookie.split(';')[0];sid=admin.split('=',1)[1]
            self.assertEqual(self.post('/api/admin/delegation/start',{'group_id':group['group_id']},admin)[0],200)
            with server.LOCK:
                current=next(iter(server.SESSIONS))
                server.SESSIONS[current]['expires']=now-1
                server.SESSIONS[current]['original_expires']=now-1
                server.Handler.prune_sessions_locked(now,force=True)
                self.assertFalse(server.SESSIONS)
            self.assertEqual(self.post('/api/admin/delegation/return',{},'wv_session='+current)[0],403)
            self.assertEqual(self.post('/api/admin/login',login)[0],200)

    def test_process_memory_parser_and_unavailable(self):
        from operational_diagnostics import process_memory
        path=Path(self.tmp.name)/'proc-status'
        path.write_text('Name:\tsecret-fixture\nVmRSS:\t12345 kB\nVmHWM:\t23456 kB\nThreads:\t7\n',encoding='ascii')
        self.assertEqual(process_memory(path),{'rss_bytes':12345*1024,'peak_rss_bytes':23456*1024,'threads':7})
        path.write_text('VmRSS: 123 MB\nVmHWM: -1 kB\nThreads: not-a-number\n',encoding='ascii')
        self.assertEqual(process_memory(path),{'rss_bytes':None,'peak_rss_bytes':None,'threads':None})
        path.unlink()
        self.assertEqual(process_memory(path),{'rss_bytes':None,'peak_rss_bytes':None,'threads':None})

    def test_operational_diagnostics_access_and_degraded_state(self):
        def get(path,cookie=None):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path,headers={'Cookie':cookie} if cookie else {})
                r=c.getresponse();return r.status,r.read(),r.getheader('Cache-Control')
            finally:c.close()
        path='/api/admin/diagnostics'
        self.assertEqual(get(path)[0],401)
        self.assertEqual(get('/admin/diagnostics')[0],401)
        st,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        self.assertEqual(st,200);admin=cookie.split(';')[0]
        st,group,_=self.post('/api/admin/subresellers',{'name':'Diagnostics reseller','email':'diag@example.invalid','password':'fixture-password-123'},admin)
        self.assertEqual(st,201)
        st,_,cookie=self.post('/api/admin/login',{'email':'diag@example.invalid','password':'fixture-password-123'})
        self.assertEqual(st,200);reseller=cookie.split(';')[0]
        self.assertEqual(get(path,reseller)[0],403)
        self.assertEqual(get('/admin/diagnostics',reseller)[0],403)
        job=server.CATALOG_V3.enqueue('AABBCCDDEE','https://example.invalid/catalog')
        st,body,cache=get(path,admin)
        self.assertEqual(st,200);self.assertEqual(cache,'private, no-store')
        data=json.loads(body)
        self.assertTrue(data['database']);self.assertTrue(data['catalog'])
        self.assertEqual(data['queued'],1);self.assertEqual(data['running'],0)
        self.assertEqual(data['import_worker'],'not_running')
        self.assertEqual(data['xtream_cache']['hits'],0)
        self.assertEqual(data['http_connections']['limit'],64)
        self.assertEqual(data['http_bodies']['limit_bytes'],32*1024*1024)
        self.assertEqual(set(data['process_memory']),{'rss_bytes','peak_rss_bytes','threads'})
        if Path('/proc/self/status').is_file():
            self.assertGreater(data['process_memory']['rss_bytes'],0)
            self.assertGreaterEqual(data['process_memory']['peak_rss_bytes'],data['process_memory']['rss_bytes'])
            self.assertGreater(data['process_memory']['threads'],0)
        self.assertIn('Memória do processo'.encode(),get('/admin/diagnostics',admin)[1])
        self.assertIn(b'Corpos HTTP',get('/admin/diagnostics',admin)[1])
        self.assertGreaterEqual(data['http_connections']['active'],1)
        self.assertIn(b'Conex\xc3\xb5es HTTP',get('/admin/diagnostics',admin)[1])
        self.assertIsNone(data['xtream_cache']['hit_percent'])
        self.assertIsNone(data['xtream_cache']['fetch_mean_ms'])
        self.assertNotIn(b'example.invalid',body);self.assertNotIn(b'AABBCCDDEE',body)
        self.assertNotIn(str(server.DB).encode(),body);self.assertNotIn(server.PASSWORD.encode(),body)
        self.assertIn(b'Cache Xtream',get('/admin/diagnostics',admin)[1])
        self.assertTrue(server.BACKUP_GATE.begin())
        try:self.assertTrue(json.loads(get(path,admin)[1])['backup_in_progress'])
        finally:server.BACKUP_GATE.end()
        original=server.CATALOG_V3
        try:
            server.CATALOG_V3=None
            data=json.loads(get(path,admin)[1])
            self.assertFalse(data['catalog']);self.assertIsNone(data['queued']);self.assertIsNone(data['xtream_cache'])
            self.assertEqual(get('/health')[0],200)
        finally:server.CATALOG_V3=original

    def test_consolidated_monthly_pix_manual_lifecycle(self):
        import time
        from datetime import datetime,timedelta
        from urllib.parse import urlsplit,parse_qs
        now=int(time.time())
        def login(email,password):
            status,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(status,200);return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        def create(name,parent):
            email=name.lower()+'@example.invalid'
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':email,'password':'fixture-password-123','annual':True,'monthly':True},parent)
            self.assertEqual(st,201)
            return g['group_id'],login(email,'fixture-password-123')
        parent,creditor=create('LifecycleParent',admin)
        child,payer=create('LifecycleChild',creditor)
        self.assertEqual(self.post('/api/admin/pix-settings',{'enabled':True,'key':'lifecycle@example.invalid','name':'Lifecycle Credor','city':'Salvador','whatsapp':'(71) 99999-0001'},creditor)[0],200)
        def claim(label):
            st,d,_=self.post('/api/device/register',{})
            self.assertEqual(st,200)
            st,state,_=self.post('/api/device/status',{'token':d['token']})
            self.assertEqual(st,200)
            self.assertEqual(self.post('/api/admin/clients',{'action':'claim','code':d['mac'],'pin':state['pairing_pin'],'name':label,'contact':'123'},payer)[0],200)
            return d
        monthly=claim('Lifecycle monthly')
        annual=claim('Lifecycle annual')
        trial=claim('Lifecycle trial')
        for device,key in ((monthly,'monthly'),(trial,'trial')):
            self.assertEqual(self.post('/api/admin/trial',{'code':device['code'],'name':'Lifecycle '+key,'request_id':'lifecycle-trial-'+key+'-0001'},payer)[0],200)
        self.legacy_playlist(monthly,annual)
        self.assertEqual(self.post('/api/admin/monthly',{'action':'activate','code':monthly['code'],'request_id':'lifecycle-monthly-0001'},payer)[0],200)
        for group,cookie,req in ((parent,admin,'lifecycle-transfer-01'),(child,creditor,'lifecycle-transfer-02')):
            self.assertEqual(self.post('/api/admin/credits',{'action':'transfer','group_id':group,'quantity':1,'reason':'Lifecycle fixture','request_id':req},cookie)[0],200)
        # Simulate a client issued before the monthly-only cutover.
        with server.connect() as db:
            server.credits.operation(db,{'action':'annual','group_id':child,'code':annual['code'],
                'reason':'Lifecycle annual','request_id':'lifecycle-annual-0001'},'historical-fixture',now,child)
        for d in (monthly,annual,trial):
            self.assertEqual(self.post('/api/device/status',{'token':d['token']})[1]['status'],'active')
        path='/api/admin/billing'
        self.assertEqual(self.post(path,{'action':'terms','group_id':child,'unit_cents':200,'basis':'active_network','due_day':10},admin)[0],200)
        self.assertEqual(self.post(path,{'action':'automation','group_id':child,'enabled':True},admin)[0],200)
        # Synthetic closing instant; no waiting for the actual month to roll over.
        local=datetime.fromtimestamp(now,server.credits.BILLING_TZ)
        cutoff=int(local.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
        due=(local.date()-timedelta(days=1)).isoformat()
        with server.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE billing_device_usage SET registered_at=?,first_used_at=? WHERE code=?',(cutoff-86400,cutoff-43200,monthly['code']))
            db.execute('UPDATE billing_automation SET next_due=? WHERE group_id=?',(due,child))
            self.assertEqual(server.credits.billing_tick(db,cutoff+10),1)
            row=db.execute('SELECT * FROM monthly_invoices WHERE group_id=?',(child,)).fetchone()
            self.assertEqual((row['quantity'],row['total_cents']),(1,200))
            ident=row['id']
        self.assertEqual(self.post('/api/device/status',{'token':monthly['token']})[1]['status'],'blocked')
        for d in (annual,trial):
            self.assertEqual(self.post('/api/device/status',{'token':d['token']})[1]['status'],'active')
        body={'group_id':child,'invoice_id':ident}
        st,pix,_=self.post('/api/admin/billing/pix',body,payer)
        self.assertEqual(st,200)
        self.assertEqual(pix['amount_cents'],200)
        self.assertIn('lifecycle@example.invalid',pix['payload'])
        self.assertEqual(urlsplit(pix['confirmation_url']).path,'/5571999990001')
        self.assertIn('R$ 2,00',parse_qs(urlsplit(pix['confirmation_url']).query)['text'][0])
        self.assertEqual(self.post('/api/admin/billing/pix-message',{**body,'txid':pix['txid']},payer)[0],200)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM invoice_payments').fetchone()[0],0)
        self.assertEqual(self.post('/api/device/status',{'token':monthly['token']})[1]['status'],'blocked')
        payment={**body,'action':'payment','amount_cents':100,'method':'pix','reference':'Conferido no banco','request_id':'lifecycle-payment-001'}
        self.assertEqual(self.post(path,payment,payer)[0],403)
        self.assertEqual(self.post(path,payment,admin)[0],403)
        self.assertEqual(self.post(path,payment,creditor)[0],200)
        self.assertTrue(self.post(path,payment,creditor)[1]['replayed'])
        self.assertEqual(self.post('/api/device/status',{'token':monthly['token']})[1]['status'],'blocked')
        detail='/api/admin/reseller-detail'
        block={'action':'financial_block','group_id':child,'enabled':True,'reason':'Conferência manual'}
        self.assertEqual(self.post(detail,block,payer)[0],403)
        self.assertEqual(self.post(detail,block,creditor)[0],200)
        self.assertEqual(self.post(detail,block,creditor)[0],200) # idempotent state
        self.assertEqual(self.post(path,{**payment,'request_id':'lifecycle-payment-002'},creditor)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':monthly['token']})[1]['status'],'blocked')
        for d in (annual,trial):
            self.assertEqual(self.post('/api/device/status',{'token':d['token']})[1]['status'],'active')
        self.assertEqual(self.post('/api/admin/login',{'email':'lifecyclechild@example.invalid','password':'fixture-password-123'})[0],200)
        self.assertEqual(self.post(detail,{**block,'group_id':parent,'reason':'Bloqueio da rede superior'},admin)[0],200)
        self.assertEqual(self.post(detail,{**block,'enabled':False,'reason':'Liberado pelo credor'},creditor)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':monthly['token']})[1]['status'],'blocked')
        self.assertEqual(self.post(detail,{**block,'group_id':parent,'enabled':False,'reason':'Rede liberada'},admin)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':monthly['token']})[1]['status'],'active')
        with server.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM reseller_audit WHERE group_id=? AND action LIKE 'Bloqueio financeiro manual%'",(child,)).fetchone()[0],2)
            self.assertFalse(server.credits.manual_financial_block(db,child))
        # A superior administrator may take control of an existing manual block.
        self.assertEqual(self.post(detail,block,creditor)[0],200)
        self.assertEqual(self.post(detail,{**block,'reason':'Bloqueio administrativo'},admin)[0],200)
        self.assertEqual(self.post(detail,{**block,'enabled':False},creditor)[0],403)
        self.assertEqual(self.post(detail,block,creditor)[0],403)
        self.assertEqual(self.post('/api/device/status',{'token':monthly['token']})[1]['status'],'blocked')
        self.assertEqual(self.post(detail,{**block,'enabled':False,'reason':'Liberação administrativa'},admin)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':monthly['token']})[1]['status'],'active')
        self.assertEqual(self.post('/api/admin/billing/pix',body,payer)[0],400)
        with server.connect() as db:
            invoice=server.credits.billing_snapshot(db,child,child,int(time.time()))['invoices'][0]
            self.assertEqual(invoice['status'],'paid')
            self.assertEqual(invoice['paid_cents'],200)
            self.assertEqual(len(invoice['payments']),2)
            self.assertTrue(all(p['recorded_by']=='LifecycleParent' for p in invoice['payments']))
            self.assertEqual(server.credits.balance(db,child),0)
            self.assertEqual(db.execute('SELECT count(*) FROM pix_code_issuances').fetchone()[0],1)

    def test_pix_issuance_audit_key_rotation_and_privacy(self):
        import time
        from datetime import datetime
        now=int(time.time());period=datetime.fromtimestamp(now,server.credits.BILLING_TZ).strftime('%Y-%m')
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Pix Audit Payer','email':'pix-audit-payer@example.invalid','password':'fixture-password-123','monthly':True},admin)
        self.assertEqual(st,201);group=g['group_id']
        _,_,r=self.post('/api/admin/login',{'email':'pix-audit-payer@example.invalid','password':'fixture-password-123'})
        r=r.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Pix Audit Other','email':'pix-audit-other@example.invalid','password':'fixture-password-123','monthly':True},admin)
        self.assertEqual(st,201)
        _,_,other=self.post('/api/admin/login',{'email':'pix-audit-other@example.invalid','password':'fixture-password-123'})
        other=other.split(';')[0]
        def config(cookie,key):
            return self.post('/api/admin/pix-settings',{'enabled':True,'key':key,'name':'Recebedor Teste','city':'Salvador'},cookie)
        self.assertEqual(config(admin,'old-recipient@example.invalid')[0],200)
        with server.connect() as db:
            ident=db.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(group,period,'active_network',5,200,1000,period+'-26',now)).lastrowid
        body={'group_id':group,'invoice_id':ident}
        path='/api/admin/billing/pix'
        st,first,_=self.post(path,body,r)
        self.assertEqual(st,200)
        self.assertIn('old-recipient@example.invalid',first['payload'])
        self.assertEqual(config(admin,'new-recipient@example.invalid')[0],200)
        st,second,_=self.post(path,body,r)
        self.assertEqual(st,200)
        self.assertIn('new-recipient@example.invalid',second['payload'])
        self.assertNotEqual(first['txid'],second['txid'])
        self.assertEqual(self.post(path,body,other)[0],403)
        self.assertEqual(self.post('/api/admin/pix-settings',{'enabled':False},admin)[0],200)
        self.assertEqual(self.post(path,body,r)[0],503)
        with server.connect() as db:
            history=server.pix_payload.configuration_history(db,None)
            self.assertEqual([x['action'] for x in history],['disabled','updated','enabled'])
            self.assertNotIn('old-recipient@example.invalid',str(history))
            self.assertNotIn('new-recipient@example.invalid',str(history))
            self.assertEqual(server.pix_payload.configuration_history(db,group),[])
            invoice=server.credits.billing_snapshot(db,group,group,now)['invoices'][0]
            self.assertEqual(invoice['balance_cents'],1000)
            self.assertEqual(invoice['payments'],[])
            self.assertEqual({x['txid'] for x in invoice['pix_issuances']},{first['txid'],second['txid']})
            self.assertNotIn('old-recipient@example.invalid',str(invoice))
            self.assertEqual(db.execute('SELECT count(*) FROM pix_code_issuances').fetchone()[0],2)

    def test_receivables_separate_direct_creditors_from_network(self):
        import time
        from datetime import datetime
        now=int(time.time());period=datetime.fromtimestamp(now,server.credits.BILLING_TZ).strftime('%Y-%m')
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200);return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        def create(name,parent):
            email=name.lower()+'@example.invalid'
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':email,'password':'fixture-password-123','monthly':True},parent)
            self.assertEqual(st,201);return g['group_id'],login(email,'fixture-password-123')
        a,ca=create('ReceivablesParent',admin)
        b,cb=create('ReceivablesChild',ca)
        c,cc=create('ReceivablesGrandchild',cb)
        with server.connect() as db:
            for group,amount in ((a,1000),(b,2000),(c,3000)):
                db.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(group,period,'active_network',1,amount,amount,period+'-26',now))
            network=server.credits.billing_overview(db,None,period,now)
            self.assertEqual(network['balance_cents'],6000)
            self.assertEqual(network['direct_outstanding_cents'],1000)
            direct=server.credits.billing_overview(db,None,period,now,'receivables')
            self.assertEqual(direct['balance_cents'],1000)
            self.assertEqual([g['group_id'] for g in direct['groups']],[a])
            for viewer,child,amount,name in ((a,b,2000,'ReceivablesParent'),(b,c,3000,'ReceivablesChild')):
                result=server.credits.billing_overview(db,viewer,period,now,'receivables')
                self.assertEqual(result['balance_cents'],amount)
                self.assertEqual([g['group_id'] for g in result['groups']],[child])
                self.assertEqual(result['groups'][0]['creditor_name'],name)
                self.assertTrue(result['groups'][0]['can_receive'])
            delegated=server.credits.billing_overview(db,a,period,now,'receivables',True)
            self.assertFalse(delegated['groups'][0]['can_receive'])
            self.assertEqual(delegated['direct_outstanding_cents'],0)
        def get(cookie,view):
            conn=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                conn.request('GET','/api/admin/billing-overview?period='+period+'&view='+view,headers={'Cookie':cookie})
                r=conn.getresponse();return r.status,json.loads(r.read())
            finally:conn.close()
        self.assertEqual(get(admin,'receivables')[1]['balance_cents'],1000)
        self.assertEqual(get(ca,'receivables')[1]['balance_cents'],2000)
        self.assertEqual(get(ca,'invalid')[0],400)

    def test_pix_confirmation_message_targets_direct_creditor(self):
        import time
        from datetime import datetime
        from urllib.parse import urlsplit,parse_qs
        now=int(time.time());period=datetime.fromtimestamp(now,server.credits.BILLING_TZ).strftime('%Y-%m')
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200);return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        def create(name,parent):
            email=name.lower()+'@example.invalid'
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':email,'password':'fixture-password-123','monthly':True},parent)
            self.assertEqual(st,201);return g['group_id'],login(email,'fixture-password-123')
        a,ca=create('MessageParent',admin)
        b,cb=create('MessageChild',ca)
        settings='/api/admin/pix-settings'
        def config(cookie,key,phone):
            return self.post(settings,{'enabled':True,'key':key,'name':'Recebedor Teste','city':'Salvador','whatsapp':phone},cookie)[0]
        self.assertEqual(config(admin,'root@example.invalid','(71) 99999-0001'),200)
        self.assertEqual(config(ca,'parent@example.invalid','+55 71 99999-0002'),200)
        self.assertEqual(config(ca,'parent@example.invalid','https://example.invalid'),400)
        ids={}
        with server.connect() as db:
            for g in (a,b):
                ids[g]=db.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(g,period,'active_network',5,200,1000,period+'-26',now)).lastrowid
        path='/api/admin/billing/pix'
        def pix(g,cookie):
            st,result,_=self.post(path,{'group_id':g,'invoice_id':ids[g]},cookie)
            self.assertEqual(st,200);return result
        for group,cookie,phone,name in ((a,ca,'5571999990001','WhoVision'),(b,cb,'5571999990002','MessageParent')):
            result=pix(group,cookie)
            u=urlsplit(result['confirmation_url'])
            self.assertEqual((u.scheme,u.netloc,u.path),('https','wa.me','/'+phone))
            self.assertEqual(parse_qs(u.query)['text'][0],result['confirmation_message'])
            self.assertIn(name,result['confirmation_message'])
            self.assertIn('R$ 10,00',result['confirmation_message'])
            self.assertIn(result['txid'],result['confirmation_message'])
        self.assertEqual(self.post(path,{'group_id':b,'invoice_id':ids[b]},ca)[0],403)
        original=result
        msgpath='/api/admin/billing/pix-message'
        request={'group_id':b,'invoice_id':ids[b],'txid':original['txid']}
        self.assertEqual(self.post(msgpath,request)[0],401)
        self.assertEqual(self.post(msgpath,request,ca)[0],403)
        self.assertEqual(self.post(msgpath,request,admin)[0],403)
        self.assertEqual(self.post(msgpath,{**request,'txid':'WV'+'A'*20},cb)[0],400)
        self.assertEqual(config(ca,'parent@example.invalid','(71) 99999-0003'),200)
        st,reopened,_=self.post(msgpath,request,cb)
        self.assertEqual(st,200)
        self.assertEqual(reopened['txid'],original['txid'])
        self.assertIn('/5571999990003?',reopened['confirmation_url'])
        self.assertEqual(reopened['amount_cents'],1000)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM pix_code_issuances').fetchone()[0],2)
        self.assertEqual(config(ca,'parent@example.invalid',''),200)
        self.assertIsNone(self.post(msgpath,request,cb)[1]['confirmation_url'])
        result=pix(b,cb);self.assertIsNone(result['confirmation_url'])
        self.assertIn('MessageParent',result['confirmation_message'])
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM invoice_payments').fetchone()[0],0)
            self.assertEqual(server.credits.billing_snapshot(db,b,b,now)['invoices'][0]['balance_cents'],1000)
        payment={'action':'payment','group_id':b,'invoice_id':ids[b],'amount_cents':1000,'method':'pix','reference':'Recebido e conferido','request_id':'message-test-payment-001'}
        self.assertEqual(self.post('/api/admin/billing',payment,cb)[0],403)
        self.assertEqual(self.post('/api/admin/billing',payment,ca)[0],200)
        self.assertEqual(self.post(msgpath,request,cb)[0],400)

    def test_hierarchical_pix_recipient_and_reconciliation(self):
        import time
        from datetime import datetime
        now=int(time.time());period=datetime.fromtimestamp(now,server.credits.BILLING_TZ).strftime('%Y-%m')
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200);return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        def create(name,parent):
            email=name.lower()+'@example.invalid'
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':email,'password':'fixture-password-123','monthly':True},parent)
            self.assertEqual(st,201)
            return g['group_id'],login(email,'fixture-password-123')
        a,ca=create('PixParent',admin)
        b,cb=create('PixChild',ca)
        c,cc=create('PixGrandchild',cb)
        settings='/api/admin/pix-settings'
        def config(cookie,key):
            return self.post(settings,{'enabled':True,'key':key,'name':'Recebedor Teste','city':'Salvador'},cookie)[0]
        self.assertEqual(config(admin,'root@example.invalid'),200)
        self.assertEqual(config(ca,'parent@example.invalid'),200)
        self.assertEqual(self.post(settings,{'enabled':True,'group_id':b,'key':'wrong@example.invalid','name':'Teste','city':'Salvador'},ca)[0],400)
        ids={}
        with server.connect() as db:
            for g in (a,b,c):
                ids[g]=db.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(g,period,'active_network',5,200,1000,period+'-26',now)).lastrowid
        path='/api/admin/billing/pix'
        def pix(g,cookie):return self.post(path,{'group_id':g,'invoice_id':ids[g]},cookie)
        self.assertIn('root@example.invalid',pix(a,ca)[1]['payload'])
        parent_pix=pix(b,cb)[1]
        self.assertIn('parent@example.invalid',parent_pix['payload'])
        self.assertEqual(parent_pix['qr_svg_base64'],server.pix_payload.qr_svg_base64(parent_pix['payload']))
        self.assertNotEqual(pix(a,ca)[1]['qr_svg_base64'],parent_pix['qr_svg_base64'])
        self.assertEqual(pix(c,cc)[0],503)
        self.assertEqual(config(cb,'child@example.invalid'),200)
        self.assertIn('child@example.invalid',pix(c,cc)[1]['payload'])
        self.assertEqual(pix(c,ca)[0],403)
        self.assertEqual(self.post(settings,{'enabled':False},ca)[0],200)
        self.assertEqual(pix(b,cb)[0],503)
        self.assertIn('root@example.invalid',pix(a,ca)[1]['payload'])
        path='/api/admin/billing'
        body={'action':'pix_reconcile','group_id':b,'invoice_id':ids[b],'amount_cents':300,'bank_id':'E'+'1'*31,'confirmed':True}
        self.assertEqual(self.post(path,body,cb)[0],403)
        self.assertEqual(self.post(path,body,admin)[0],403)
        self.assertEqual(self.post(path,{**body,'group_id':c,'invoice_id':ids[c]},admin)[0],403)
        with server.connect() as db:
            self.assertFalse(server.credits.billing_snapshot(db,None,b,now)['can_receive'])
            self.assertTrue(server.credits.billing_snapshot(db,None,a,now)['can_receive'])
            self.assertTrue(server.credits.billing_snapshot(db,a,b,now)['can_receive'])
            self.assertFalse(server.credits.billing_snapshot(db,b,b,now)['can_receive'])
        manual={'action':'payment','group_id':b,'invoice_id':ids[b],'amount_cents':100,'method':'cash','reference':'Recebido','request_id':'pix-direct-creditor-test-001'}
        self.assertEqual(self.post(path,manual,admin)[0],403)
        self.assertEqual(self.post(path,manual,cb)[0],403)
        self.assertEqual(self.post(path,{**body,'confirmed':False},ca)[0],400)
        self.assertEqual(self.post(path,body,ca)[0],200)
        self.assertTrue(self.post(path,body,ca)[1]['replayed'])
        self.assertEqual(self.post(path,{**body,'group_id':c,'invoice_id':ids[c]},ca)[0],403)
        self.assertEqual(self.post(path,{**body,'group_id':c,'invoice_id':ids[c]},cb)[0],400)
        duplicate_manual={**manual,'method':'pix','reference':'Comprovante '+body['bank_id']}
        self.assertEqual(self.post(path,duplicate_manual,ca)[0],400)
        self.assertEqual(self.post(path,{**body,'amount_cents':700,'bank_id':'E'+'2'*31},ca)[0],200)
        with server.connect() as db:
            self.assertEqual(server.credits.billing_snapshot(db,b,b,now)['invoices'][0]['status'],'paid')
            self.assertEqual(db.execute('SELECT count(*) FROM pix_reconciliations').fetchone()[0],2)
            snap=server.credits.billing_snapshot(db,b,b,now)
            self.assertEqual(snap['creditor_name'],'PixParent')
            self.assertFalse(snap['can_receive'])
            self.assertFalse(server.credits.billing_snapshot(db,None,b,now)['can_receive'])
            self.assertTrue(server.credits.billing_snapshot(db,a,b,now)['can_receive'])
            for receipt in snap['invoices'][0]['payments']:
                self.assertEqual(receipt['recorded_by'],'PixParent')
                self.assertEqual(receipt['confirmation_mode'],'manual_endtoend')
                self.assertTrue(receipt['bank_id'].startswith('E'))
            self.assertEqual(db.execute('SELECT count(*) FROM invoice_receipt_audit WHERE receiver_group=?',(a,)).fetchone()[0],2)
        st,_,cookie=self.post('/api/admin/delegation/start',{'group_id':a},admin)
        self.assertEqual(st,200);delegated=cookie.split(';')[0]
        self.assertEqual(config(delegated,'redirect@example.invalid'),403)
        self.assertEqual(self.post(path,body,delegated)[0],403)

    def test_static_pix_invoice_scope_and_manual_confirmation(self):
        import os,time,binascii
        from unittest.mock import patch
        from datetime import datetime
        import pix_payload
        now=int(time.time());period=datetime.fromtimestamp(now,server.credits.BILLING_TZ).strftime('%Y-%m')
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Pix fixture','email':'pix-fixture@example.invalid','password':'fixture-password-123','monthly':True},admin)
        self.assertEqual(st,201);group=g['group_id']
        _,_,r=self.post('/api/admin/login',{'email':'pix-fixture@example.invalid','password':'fixture-password-123'})
        r=r.split(';')[0]
        with server.connect() as db:
            ident=db.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(group,period,'active_network',5,200,1000,period+'-26',now)).lastrowid
        path='/api/admin/billing/pix';data={'group_id':group,'invoice_id':ident}
        with patch.dict(os.environ,{'WV_PIX_MANUAL_ENABLED':'0'}):
            self.assertEqual(self.post(path,data,r)[0],503)
        with patch.dict(os.environ,{'WV_PIX_MANUAL_ENABLED':'1','WV_PIX_KEY':'fixture@example.invalid','WV_PIX_NAME':'WhoVision Teste','WV_PIX_CITY':'Salvador'}):
            self.assertEqual(self.post(path,data)[0],401)
            self.assertEqual(self.post(path,{**data,'group_id':group+999},r)[0],403)
            st,p,_=self.post(path,{**data,'amount_cents':1},r)
            self.assertEqual(st,200);self.assertEqual(p['amount_cents'],1000);self.assertEqual(p['mode'],'manual')
            self.assertIn('540510.00',p['payload'])
            import base64
            from xml.etree import ElementTree
            svg=ElementTree.fromstring(base64.b64decode(p['qr_svg_base64'],validate=True))
            self.assertTrue(svg.tag.endswith('svg'))
            self.assertIsNotNone(svg.find('{http://www.w3.org/2000/svg}path'))
            self.assertEqual(p['qr_svg_base64'],pix_payload.qr_svg_base64(p['payload']))
            self.assertEqual(p['payload'][-4:],format(binascii.crc_hqx(p['payload'][:-4].encode('ascii'),0xffff),'04X'))
            with server.connect() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM invoice_payments').fetchone()[0],0)
            payment={'action':'payment','group_id':group,'invoice_id':ident,'amount_cents':300,'method':'pix','reference':'Conferido no banco','request_id':'pix-fixture-pay-0001'}
            self.assertEqual(self.post('/api/admin/billing',payment,admin)[0],200)
            updated=self.post(path,data,r)[1]
            self.assertEqual(updated['amount_cents'],700)
            self.assertNotEqual(updated['qr_svg_base64'],p['qr_svg_base64'])
            self.assertEqual(updated['qr_svg_base64'],pix_payload.qr_svg_base64(updated['payload']))
            self.assertEqual(self.post('/api/admin/billing',{**payment,'amount_cents':700,'request_id':'pix-fixture-pay-0002'},admin)[0],200)
            self.assertEqual(self.post(path,data,r)[0],400)
        with self.assertRaises(ValueError):
            pix_payload.build_payload({'key':'invalid','name':'Teste','city':'Salvador'},100,'WV1')

    def test_unified_financial_statement_scope_and_totals(self):
        import time
        from datetime import datetime
        now=int(time.time());period=datetime.fromtimestamp(now,server.credits.BILLING_TZ).strftime('%Y-%m')
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        groups=[]
        for name in ('StatementA','StatementB'):
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'fixture-password-123','annual':True,'monthly':True},admin)
            self.assertEqual(st,201);groups.append(g['group_id'])
        _,_,r=self.post('/api/admin/login',{'email':'statementa@example.invalid','password':'fixture-password-123'})
        r=r.split(';')[0]
        group=groups[0]
        with server.connect() as db:
            server.credits.operation(db,{'action':'transfer','group_id':group,'quantity':10,'reason':'Transferência inicial','request_id':'statement-transfer-01'},'admin:fixture',now)
            server.credits.operation(db,{'action':'collect','group_id':group,'quantity':2,'reason':'Recolhimento','request_id':'statement-collect-01'},'admin:fixture',now)
            server.credits.operation(db,{'action':'transfer','group_id':groups[1],'quantity':99,'reason':'Outra rede','request_id':'statement-transfer-02'},'admin:fixture',now)
            ident=db.execute("INSERT INTO monthly_invoices(group_id,period,basis,quantity,unit_cents,total_cents,due_date,created_at) VALUES (?,?,?,?,?,?,?,?)",(group,period,'active_network',5,200,1000,period+'-26',now)).lastrowid
            db.execute("INSERT INTO invoice_payments(invoice_id,request_id,amount_cents,method,reference,created_at) VALUES (?,?,?,?,?,?)",(ident,'statement-payment-01',300,'pix','Conferido',now))
            db.execute("INSERT INTO monthly_operations(request_id,fingerprint,group_id,code,actor,previous_expires,expires,created_at) VALUES (?,?,?,?,?,?,?,?)",('statement-monthly-01','fixture',group,'AABBCCDDEE','admin',0,now+30*86400,now))
            db.execute("INSERT INTO admin_annual_events(group_id,code,created_at) VALUES (NULL,'AABBCCDDEF',?)",(now,))
        def get(cookie,scope='all',kind='all',export=0):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET','/api/admin/statement?period='+period+'&scope='+scope+'&kind='+kind+'&export='+str(export),headers={'Cookie':cookie})
                response=c.getresponse();return response.status,json.loads(response.read())
            finally:c.close()
        self.assertEqual(get(r,str(groups[1]))[0],403)
        self.assertEqual(get(r,'owner')[0],403)
        st,d=get(r)
        self.assertEqual(st,200)
        self.assertEqual(d['totals'],{'count':5,'invoiced_cents':1000,'received_cents':300,'credit_in':10,'credit_out':2})
        self.assertEqual({x['group_id'] for x in d['rows']},{group})
        self.assertEqual(get(r,'all','payments',1)[1]['rows'][0]['cents'],300)
        self.assertEqual(get(admin,'owner')[1]['rows'][0]['description'],'Ativação anual pelo administrador')
        self.assertEqual(get(admin)[1]['totals']['credit_in'],109)

    def test_monthly_archive_grace_and_billing_due_after_payment(self):
        import time
        from datetime import datetime,timedelta
        now=int(time.time());tz=server.credits.BILLING_TZ
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Cycle reseller','email':'cycle@example.invalid','password':'fixture-password-123','monthly':True},admin)
        self.assertEqual(st,201);group=g['group_id']
        _,_,cookie=self.post('/api/admin/login',{'email':'cycle@example.invalid','password':'fixture-password-123'})
        cookie=cookie.split(';')[0]
        _,d,_=self.post('/api/device/register',{})
        code=d['code']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(now+60*86400,code))
            db.execute("INSERT INTO client_meta(code,group_id,category) VALUES (?,?,'monthly')",(code,group))
            db.execute('UPDATE billing_device_usage SET registered_at=?,first_used_at=? WHERE code=?',(now-86400,now-43200,code))
        path='/api/admin/clients'
        self.assertEqual(self.post(path,{'action':'archive','codes':[code]},cookie)[0],200)
        with server.connect() as db:
            self.assertEqual(server.credits.billable_network(db,group,now)['billable'],0)
        self.assertEqual(self.post(path,{'action':'restore','codes':[code]},cookie)[0],403)
        self.assertEqual(self.post(path,{'action':'restore','codes':[code]},admin)[0],200)
        with server.connect() as db:
            self.assertEqual(server.credits.billable_network(db,group,now)['billable'],1)
        self.assertEqual(self.post(path,{'action':'archive','codes':[code]},cookie)[0],200)
        with server.connect() as db:
            db.execute('UPDATE billing_archive_history SET archived_at=? WHERE code=?',(now-31*86400,code))
        self.assertEqual(self.post(path,{'action':'restore','codes':[code]},admin)[0],200)
        with server.connect() as db:
            self.assertIsNone(db.execute('SELECT first_used_at FROM billing_device_usage WHERE code=?',(code,)).fetchone()[0])
            self.assertEqual(server.credits.billable_network(db,group,now)['billable'],0)
            db.execute('UPDATE billing_device_usage SET registered_at=?,first_used_at=? WHERE code=?',(now-86400,now-43200,code))
        path='/api/admin/billing'
        self.assertEqual(self.post(path,{'action':'terms','group_id':group,'unit_cents':200,'basis':'active_network','due_day':26},admin)[0],200)
        self.assertEqual(self.post(path,{'action':'automation','group_id':group,'enabled':True},admin)[0],200)
        with server.connect() as db:
            due=db.execute('SELECT next_due FROM billing_automation WHERE group_id=?',(group,)).fetchone()[0]
            preview=server.credits.billing_preview(db,group,due[:7],now)
            self.assertEqual(preview['quantity'],1)
            self.assertEqual(preview['due_date'],due)
            result=server.credits.billing_change(db,None,{'action':'issue','group_id':group,'period':due[:7],'expected':preview},now)
            ident=result['invoice_id']
            self.assertEqual(db.execute('SELECT state FROM billing_closures WHERE invoice_id=?',(ident,)).fetchone()[0],'closed')
            payment={'action':'payment','group_id':group,'invoice_id':ident,'amount_cents':100,'method':'pix','reference':'Conferido','request_id':'cycle-payment-000001'}
            late=int((datetime.fromisoformat(due).replace(tzinfo=tz)+timedelta(days=40)).timestamp())
            server.credits.billing_change(db,None,payment,late)
            self.assertEqual(db.execute('SELECT next_due FROM billing_automation WHERE group_id=?',(group,)).fetchone()[0],due)
            server.credits.billing_change(db,None,{**payment,'request_id':'cycle-payment-000002'},late)
            expected=server.credits.advance_billing_due(datetime.fromtimestamp(late,tz).strftime('%Y-%m'),26)
            self.assertEqual(db.execute('SELECT next_due FROM billing_automation WHERE group_id=?',(group,)).fetchone()[0],expected)
            self.assertFalse(server.credits.financial_blocked(db,group,late))

    def test_scheduled_billing_and_hierarchical_financial_block(self):
        import time
        from datetime import datetime,timedelta
        now=int(time.time());tz=server.credits.BILLING_TZ
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Auto billing parent','email':'auto-bill@example.invalid','password':'fixture-password-123','annual':True,'monthly':True},admin)
        self.assertEqual(st,201);parent=g['group_id']
        _,_,cookie=self.post('/api/admin/login',{'email':'auto-bill@example.invalid','password':'fixture-password-123'})
        cookie=cookie.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Auto billing child','email':'auto-child@example.invalid','password':'fixture-password-123','annual':True,'monthly':True},cookie)
        self.assertEqual(st,201);child=g['group_id']
        path='/api/admin/billing'
        self.assertEqual(self.post(path,{'action':'terms','group_id':parent,'unit_cents':200,'basis':'active_network','due_day':10},admin)[0],200)
        self.assertEqual(self.post(path,{'action':'automation','group_id':parent,'enabled':True},cookie)[0],403)
        self.assertEqual(self.post(path,{'action':'automation','group_id':parent,'enabled':True},admin)[0],200)
        local=datetime.fromtimestamp(now,tz)
        cutoff=int(local.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
        due=(local.date()-timedelta(days=1)).isoformat()
        devices={}
        for category in ('monthly','annual','trial'):
            _,d,_=self.post('/api/device/register',{})
            devices[category]=d
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',(now+30*86400,d['code']))
                db.execute('INSERT INTO client_meta(code,group_id,category) VALUES (?,?,?)',(d['code'],child,category))
                db.execute('UPDATE billing_device_usage SET registered_at=?,first_used_at=? WHERE code=?',(cutoff-86400,cutoff-43200,d['code']))
        with server.connect() as db:
            db.execute('UPDATE billing_automation SET next_due=? WHERE group_id=?',(due,parent))
            self.assertEqual(server.credits.billing_tick(db,cutoff+10),1)
            self.assertEqual(server.credits.billing_tick(db,cutoff+20),0)
            invoice=db.execute('SELECT * FROM monthly_invoices WHERE group_id=?',(parent,)).fetchone()
            ident=invoice['id'];self.assertEqual(invoice['total_cents'],200)
            self.assertTrue(server.credits.financial_blocked(db,child,now))
            self.assertFalse(server.credits.financial_blocked(db,child,cutoff-1))
        for category,d in devices.items():
            st,result,_=self.post('/api/device/status',{'token':d['token']})
            self.assertEqual(st,200)
            self.assertEqual(result['status'],'blocked' if category=='monthly' else 'active')
        d=devices['monthly']
        self.assertEqual(self.post('/api/device/playlists',{'token':d['token']})[0],403)
        self.legacy_playlist(d)
        self.assertEqual(self.post('/api/admin/monthly',{'action':'activate','code':d['code'],'request_id':'blocked-monthly-12345'},admin)[0],403)
        payment={'action':'payment','group_id':parent,'invoice_id':ident,'amount_cents':100,'method':'pix','reference':'Recebido','request_id':'auto-pay-test-00001'}
        self.assertEqual(self.post(path,payment,admin)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':d['token']})[1]['status'],'blocked')
        self.assertEqual(self.post(path,{**payment,'request_id':'auto-pay-test-00002'},admin)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':d['token']})[1]['status'],'active')
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(d['code'],))
            self.assertFalse(server.credits.financial_blocked(db,child,now))
            self.assertEqual(db.execute('SELECT blocked FROM devices WHERE code=?',(d['code'],)).fetchone()[0],1)
            # Missed cutoff must not invent a past invoice or block an innocent network.
            previous=(local.date().replace(day=1)-timedelta(days=1)).replace(day=10).isoformat()
            if previous[:7]==due[:7]:previous=(datetime.fromisoformat(previous).date().replace(day=1)-timedelta(days=1)).replace(day=10).isoformat()
            db.execute('UPDATE billing_automation SET next_due=? WHERE group_id=?',(previous,parent))
            self.assertEqual(server.credits.billing_tick(db,now),1)
            self.assertEqual(db.execute('SELECT state FROM billing_closures WHERE group_id=? AND period=?',(parent,previous[:7])).fetchone()[0],'review')
            self.assertEqual(db.execute('SELECT count(*) FROM monthly_invoices WHERE group_id=?',(parent,)).fetchone()[0],1)

    def test_billing_active_network_counts_and_snapshot(self):
        import time
        from datetime import datetime,timezone,timedelta
        now=int(time.time())
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,p,_=self.post('/api/admin/subresellers',{'name':'Billing network','email':'billing-network@example.invalid','password':'fixture-password-123','monthly':True},admin)
        self.assertEqual(st,201);parent=p['group_id']
        _,_,cookie=self.post('/api/admin/login',{'email':'billing-network@example.invalid','password':'fixture-password-123'})
        cookie=cookie.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Billing descendant','email':'billing-descendant@example.invalid','password':'fixture-password-123','monthly':True},cookie)
        self.assertEqual(st,201);child=g['group_id']
        for n,(group,category,blocked,archived,age,used,expired) in enumerate([
            (parent,'monthly',0,0,13,True,False),
            (child,'monthly',1,0,13,True,True),
            (child,'monthly',0,0,11,True,False),
            (parent,'monthly',0,0,13,False,False),
            (child,'annual',0,0,13,True,False),
            (child,'trial',0,0,13,True,False),
            (parent,'monthly',1,1,13,True,False)]):
            _,d,_=self.post('/api/device/register',{})
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=?,blocked=? WHERE code=?',(now-10 if expired else now+30*86400,blocked,d['code']))
                db.execute('INSERT INTO client_meta(code,group_id,category,archived) VALUES (?,?,?,?)',(d['code'],group,category,archived))
                db.execute('UPDATE billing_device_usage SET registered_at=?,first_used_at=? WHERE code=?',(now-age*3600,now-60 if used else None,d['code']))
        with server.connect() as db:
            self.assertEqual(server.credits.billable_network(db,parent,now),{'registered':4,'billable':2,'direct':1,'excluded':2,'subordinate':1})
        path='/api/admin/billing'
        self.assertEqual(self.post(path,{'action':'terms','group_id':parent,'unit_cents':200,'basis':'active_network','due_day':26},admin)[0],200)
        period=datetime.fromtimestamp(now,timezone(timedelta(hours=-3))).strftime('%Y-%m')
        body={'action':'preview','group_id':parent,'period':period}
        st,preview,_=self.post(path,body,admin)
        self.assertEqual(st,200);self.assertEqual(preview['total_cents'],400);self.assertEqual(preview['quantity'],2)
        self.assertEqual(preview['due_date'],period+'-26')
        self.assertEqual(self.post(path,{**body,'action':'issue','expected':preview},admin)[0],200)
        with server.connect() as db:
            db.execute("UPDATE client_meta SET archived=1 WHERE group_id=?",(child,))
            invoice=server.credits.billing_snapshot(db,parent,parent,now)['invoices'][0]
            self.assertEqual(invoice['total_cents'],400)
            self.assertEqual(server.credits.billable_network(db,parent,now)['billable'],1)
            report=server.credits.billing_overview(db,None,period,now)
            self.assertEqual(report['balance_cents'],400)
            self.assertEqual(server.credits.billing_overview(db,parent,period,now)['balance_cents'],0)

    def test_monthly_billing_immutable_invoice_and_payments(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        groups=[]
        for name in ('BillingA','BillingB'):
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'fixture-password-123','monthly':True},admin)
            self.assertEqual(st,201);groups.append(g['group_id'])
        _,_,reseller=self.post('/api/admin/login',{'email':'billinga@example.invalid','password':'fixture-password-123'})
        reseller=reseller.split(';')[0]
        group=groups[0]
        path='/api/admin/billing'
        terms={'action':'terms','group_id':group,'unit_cents':1250,'basis':'operations','due_day':10}
        self.assertEqual(self.post(path,terms,reseller)[0],403)
        self.assertEqual(self.post(path,{**terms,'unit_cents':True},admin)[0],400)
        self.assertEqual(self.post(path,terms,admin)[0],200)
        from datetime import datetime,timezone,timedelta
        tz=timezone(timedelta(hours=-3))
        now=datetime.now(tz);last=now.replace(day=1)-timedelta(days=1)
        period=last.strftime('%Y-%m')
        at=int(last.replace(hour=12,minute=0,second=0,microsecond=0).timestamp())
        with server.connect() as db:
            for n,code in enumerate(('AABBCCDDEE','AABBCCDDEE','AABBCCDDEF')):
                db.execute('INSERT INTO monthly_operations(request_id,fingerprint,group_id,code,actor,previous_expires,expires,created_at) VALUES (?,?,?,?,?,?,?,?)',('bill-fixture-'+str(n),'fixture',group,code,'admin',0,at+30*86400,at))
            db.execute('INSERT INTO monthly_operations(request_id,fingerprint,group_id,code,actor,previous_expires,expires,created_at) VALUES (?,?,?,?,?,?,?,?)',('bill-fixture-other','fixture',groups[1],'AABBCCDDEE','admin',0,at+30*86400,at))
        preview={'action':'preview','group_id':group,'period':period}
        st,p,_=self.post(path,preview,admin)
        self.assertEqual(st,200);self.assertEqual(p['quantity'],3);self.assertEqual(p['devices'],2);self.assertEqual(p['total_cents'],3750)
        self.assertEqual(self.post(path,{**preview,'period':now.strftime('%Y-%m')},admin)[0],400)
        self.assertEqual(self.post(path,{**preview,'action':'issue','expected':{**p,'total_cents':1}},admin)[0],400)
        st,invoice,_=self.post(path,{**preview,'action':'issue','expected':p},admin)
        self.assertEqual(st,200);ident=invoice['invoice_id']
        self.assertEqual(self.post(path,{**preview,'action':'issue','expected':p},admin)[0],400)
        self.assertEqual(self.post(path,{**terms,'unit_cents':2000,'basis':'devices'},admin)[0],200)
        payment={'action':'payment','group_id':group,'invoice_id':ident,'amount_cents':1000,'method':'pix','reference':'Recebimento conferido','request_id':'billing-payment-0001'}
        self.assertEqual(self.post(path,payment,reseller)[0],403)
        self.assertEqual(self.post(path,{**payment,'group_id':groups[1]},admin)[0],403)
        self.assertEqual(self.post(path,payment,admin)[0],200)
        self.assertTrue(self.post(path,payment,admin)[1]['replayed'])
        self.assertEqual(self.post(path,{**payment,'amount_cents':2751,'request_id':'billing-payment-0002'},admin)[0],400)
        self.assertEqual(self.post(path,{**payment,'amount_cents':2750,'request_id':'billing-payment-0003'},admin)[0],200)
        def get(cookie,group):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path+'?group_id='+str(group),headers={'Cookie':cookie})
                response=c.getresponse();return response.status,json.loads(response.read())
            finally:c.close()
        st,result=get(reseller,group)
        self.assertEqual(st,200);self.assertFalse(result['can_write'])
        f=result['invoices'][0]
        self.assertEqual((f['total_cents'],f['unit_cents'],f['paid_cents'],f['balance_cents'],f['status']),(3750,1250,3750,0,'paid'))
        self.assertEqual(len(f['payments']),2)
        self.assertEqual(get(reseller,groups[1])[0],403)

    def test_reseller_requests_invitation_approval_and_scope(self):
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200);return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        groups=[]
        for name in ('RequestParent','RequestOther'):
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'fixture-password-123','annual':True},admin)
            self.assertEqual(st,201);groups.append(g['group_id'])
        p=login('requestparent@example.invalid','fixture-password-123')
        other=login('requestother@example.invalid','fixture-password-123')
        path='/api/admin/reseller-requests'
        self.assertEqual(self.post(path,{'action':'invite'})[0],401)
        st,invite,_=self.post(path,{'action':'invite'},p)
        self.assertEqual(st,200)
        data={'token':invite['token'],'name':'Requested child','email':'requested@example.invalid','phone':'71999999999','password':'fixture-password-123','annual':True,'monthly':True}
        self.assertEqual(self.post('/api/reseller/signup',{**data,'token':'x'*43})[0],400)
        self.assertEqual(self.post('/api/reseller/signup',data)[0],202)
        self.assertEqual(self.post('/api/reseller/signup',data)[0],202)
        self.assertEqual(self.post('/api/admin/login',{'email':data['email'],'password':data['password']})[0],401)
        with server.connect() as db:
            r=db.execute('SELECT * FROM reseller_requests').fetchone()
            ident=r['id'];self.assertEqual(r['parent_id'],groups[0]);self.assertNotEqual(r['password_hash'],data['password'])
            self.assertEqual(db.execute('SELECT count(*) FROM reseller_requests').fetchone()[0],1)
        def get(cookie):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path,headers={'Cookie':cookie})
                response=c.getresponse();return response.status,json.loads(response.read())
            finally:c.close()
        self.assertEqual(get(other)[1]['requests'],[])
        self.assertEqual(get(p)[1]['pending'],1)
        self.assertNotIn('password_hash',json.dumps(get(admin)[1]))
        decision={'action':'approve','id':ident,'annual':True,'monthly':True}
        self.assertEqual(self.post(path,decision,other)[0],403)
        self.assertEqual(self.post(path,decision,p)[0],403)
        st,approved,_=self.post(path,decision,admin)
        self.assertEqual(st,200);group=approved['group_id']
        self.assertRegex(approved['provider_identity']['code'],r'^[1-9][0-9]{5}$')
        self.assertEqual(self.post(path,decision,admin)[0],400)
        with server.connect() as db:
            self.assertEqual(server.credits.parent_of(db,group),groups[0])
            self.assertTrue(server.credits.monthly_enabled(db,group))
            self.assertTrue(server.credits.annual_enabled(db,group))
            self.assertEqual(server.credits.balance(db,group),0)
            self.assertEqual(db.execute('SELECT password_hash FROM reseller_requests WHERE id=?',(ident,)).fetchone()[0],'')
        login(data['email'],data['password'])
        self.assertEqual(self.post('/api/reseller/signup',{**data,'email':'reject@example.invalid','name':'Rejected child'})[0],202)
        rejected=next(r for r in get(p)[1]['requests'] if r['state']=='pending')
        self.assertEqual(self.post(path,{'action':'reject','id':rejected['id']},p)[0],200)
        self.assertEqual(self.post(path,{'action':'revoke'},p)[0],200)
        self.assertEqual(self.post('/api/reseller/signup',{**data,'email':'after@example.invalid'})[0],400)
        self.assertEqual(get(p)[1]['pending'],0)

    def test_admin_delegation_scope_rotation_and_return(self):
        def login(email,password):
            status,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(status,200);return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        groups=[]
        for name in ('DelegateA','DelegateB'):
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'fixture-password-123'},admin)
            self.assertEqual(st,201);groups.append(g['group_id'])
        a=login('delegatea@example.invalid','fixture-password-123')
        path='/api/admin/delegation/start'
        self.assertEqual(self.post(path,{'group_id':groups[1]},a)[0],403)
        _,device,_=self.post('/api/device/register',{})
        _,other,_=self.post('/api/device/register',{})
        for g,d in zip(groups,(device,other)):
            self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':d['code'],'group_id':g,'name':'Fixture','category':'monthly'},admin)[0],200)
        st,_,cookie=self.post(path,{'group_id':groups[0]},admin)
        self.assertEqual(st,200);delegate=cookie.split(';')[0]
        self.assertNotEqual(admin,delegate)
        def get(path,cookie):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path,headers={'Cookie':cookie})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        self.assertEqual(get('/api/admin/account',admin)[0],401)
        self.assertTrue(get('/api/admin/account',delegate)[1]['delegated'])
        self.assertEqual([d['code'] for d in get('/api/admin/devices',delegate)[1]],[device['code']])
        self.assertEqual(self.post(path,{'group_id':groups[1]},delegate)[0],403)
        self.assertEqual(self.post('/api/admin/clients',{'action':'block','code':other['code']},delegate)[0],403)
        self.assertEqual(self.post('/api/admin/clients',{'action':'block','code':device['code']},delegate)[0],200)
        self.assertEqual(self.post('/api/admin/reseller-modalities',{'group_id':groups[1],'annual':True,'monthly':True},delegate)[0],403)
        st,_,cookie=self.post('/api/admin/delegation/return',{},delegate)
        self.assertEqual(st,200);restored=cookie.split(';')[0]
        self.assertEqual(get('/api/admin/account',restored)[1]['role'],'admin')
        self.assertEqual(get('/api/admin/account',delegate)[0],401)
        self.assertEqual(len(get('/api/admin/devices',restored)[1]),2)
        with server.connect() as db:
            events=[r[0] for r in db.execute('SELECT action FROM reseller_audit WHERE group_id=?',(groups[0],))]
            self.assertIn('Acesso delegado iniciado',events)
            self.assertIn('Solicitação delegada: clients / block',events)
            self.assertIn('Acesso delegado encerrado',events)

    def test_reseller_account_isolation_and_revocation(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        def get(path,cookie=None):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path,headers={'Cookie':cookie} if cookie else {})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        for name in ('Group A','Group B'):
            self.assertEqual(self.post('/api/admin/client-groups',{'action':'add','name':name},cookie)[0],200)
        groups=get('/api/admin/client-groups',cookie)[1]
        ga,gb=groups[0]['id'],groups[1]['id']
        for device,group in ((a,ga),(b,gb)):
            self.legacy_playlist(device)
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':'Fixture','days':30},cookie)[0],200)
            self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':device['code'],'name':'Fixture','group_id':group,'category':'monthly'},cookie)[0],200)
        credentials={'email':'revenda@example.invalid','password':'test-only-passphrase'}
        self.assertEqual(self.post('/api/admin/reseller-accounts',{'action':'save','group_id':ga,**credentials},cookie)[0],200)
        st,_,reseller=self.post('/api/admin/login',credentials)
        self.assertEqual(st,200);reseller=reseller.split(';')[0]
        self.assertEqual(get('/api/admin/account',reseller)[1]['role'],'reseller')
        self.assertEqual([d['code'] for d in get('/api/admin/devices',reseller)[1]],[a['code']])
        self.assertEqual([g['id'] for g in get('/api/admin/client-groups',reseller)[1]],[ga])
        self.assertEqual(get('/api/admin/reseller-accounts',reseller)[0],401)
        self.assertEqual(get('/api/admin/provider',reseller)[0],401)
        for endpoint,payload in (('update',{'action':'activate','code':a['code'],'days':30}),('client-groups',{'action':'add','name':'Unauthorized'}),('reseller-accounts',{'action':'disable','group_id':gb})):
            self.assertEqual(self.post('/api/admin/'+endpoint,payload,reseller)[0],401)
        edit={'action':'edit','code':a['code'],'name':'Allowed','category':'monthly','group_id':ga}
        self.assertEqual(self.post('/api/admin/clients',edit,reseller)[0],200)
        self.assertEqual(self.post('/api/admin/clients',{**edit,'group_id':gb},reseller)[0],403)
        self.assertEqual(self.post('/api/admin/clients',{**edit,'code':b['code']},reseller)[0],403)
        self.assertEqual(self.post('/api/admin/clients',{'action':'archive','codes':[a['code'],b['code']]},reseller)[0],403)
        self.assertEqual(self.post('/api/device/status',{'token':a['token']})[1]['status'],'active')
        with server.connect() as db:
            row=db.execute('SELECT salt,password_hash FROM reseller_accounts WHERE group_id=?',(ga,)).fetchone()
            self.assertNotEqual(row['password_hash'],credentials['password'])
            self.assertEqual(len(row['salt']),32)
        self.assertEqual(self.post('/api/admin/reseller-accounts',{'action':'disable','group_id':ga},cookie)[0],200)
        self.assertEqual(get('/api/admin/devices',reseller)[0],401)
        self.assertEqual(self.post('/api/admin/login',credentials)[0],401)
        self.assertEqual(self.post('/api/admin/reseller-accounts',{'action':'enable','group_id':ga},cookie)[0],200)
        self.assertEqual(get('/api/admin/devices',reseller)[0],401)
        self.assertEqual(self.post('/api/admin/login',credentials)[0],200)
        print('Reseller scope, cross-group write denial, admin-only operations, password hashing and session revocation verified')

    def test_credit_wallet_permissions_and_idempotency(self):
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        def get(path,cookie=None):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path,headers={'Cookie':cookie} if cookie else {})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        self.assertEqual(get('/api/admin/credits')[0],401)
        self.assertEqual(self.post('/api/admin/credits',{})[0],401)
        for name in ('A','B'):
            self.assertEqual(self.post('/api/admin/client-groups',{'action':'add','name':name},cookie)[0],200)
        groups=get('/api/admin/client-groups',cookie)[1]
        for i,g in enumerate(groups):
            credentials={'email':f'reseller{i}@example.invalid','password':'test-only-password'}
            self.assertEqual(self.post('/api/admin/reseller-accounts',{'action':'save','group_id':g['id'],**credentials},cookie)[0],200)
            self.assertEqual(self.post('/api/admin/reseller-modalities',{'group_id':g['id'],'annual':True,'monthly':False},cookie)[0],200)
            payload={'action':'transfer','group_id':g['id'],'quantity':10+i,'request_id':f'credit-test-0000{i}','reason':'Initial transfer'}
            self.assertEqual(self.post('/api/admin/credits',payload,cookie)[0],200)
            self.assertTrue(self.post('/api/admin/credits',payload,cookie)[1]['replayed'])
        _,_,reseller=self.post('/api/admin/login',{'email':'reseller0@example.invalid','password':'test-only-password'})
        reseller=reseller.split(';')[0]
        st,result=get('/api/admin/credits?group_id='+str(groups[1]['id']),reseller)
        self.assertEqual(st,200)
        self.assertEqual([w['group_id'] for w in result['wallets']],[groups[0]['id']])
        self.assertEqual(len(result['entries']),1)
        self.assertEqual(result['wallets'][0]['balance'],10)
        self.assertEqual(self.post('/api/admin/credits',payload,reseller)[0],403)
        self.assertTrue(get('/api/admin/credits',cookie)[1]['unlimited'])
        self.assertNotIn('root_balance',result)
        self.assertEqual(self.post('/api/admin/credits',{**payload,'action':'collect','quantity':999,'request_id':'credit-test-debit'},cookie)[0],400)
        collect={**payload,'action':'collect','quantity':2,'request_id':'credit-collect-01'}
        self.assertTrue(self.post('/api/admin/credits',collect,cookie)[1]['unlimited'])
        _,device,_=self.post('/api/device/register',{})
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':device['code'],'name':'Test TV','category':'monthly','group_id':groups[0]['id']},cookie)[0],200)
        self.legacy_playlist(device)
        annual={'action':'annual','group_id':groups[0]['id'],'code':device['code'],'reason':'Annual license','request_id':'annual-test-00001'}
        self.assertEqual(self.post('/api/admin/credits',annual,reseller)[0],400)
        self.assertEqual(get('/api/admin/credits',reseller)[1]['wallets'][0]['balance'],10)
        # Preserve the historical ledger entries and hierarchy balance checks.
        with server.connect() as db:
            now=int(__import__('time').time())
            group=groups[0]['id']
            receipt=server.credits.operation(db,annual,'historical-fixture',now,group)
            self.assertEqual(receipt['balance'],9)
            self.assertNotIn('root_balance',receipt)
            self.assertTrue(server.credits.operation(db,annual,'historical-fixture',now,group)['replayed'])
            renewed=server.credits.operation(db,dict(annual,request_id='annual-test-00002'),'historical-fixture',now,group)
        self.assertEqual(renewed['expires']-receipt['expires'],365*86400)
        self.assertEqual(renewed['balance'],8)
        self.assertTrue(get('/api/admin/credits',cookie)[1]['unlimited'])
        status,child,_=self.post('/api/admin/subresellers',{'name':'Child','email':'child@example.invalid','password':'child-password-123'},reseller)
        self.assertEqual(status,201)
        self.assertEqual(self.post('/api/admin/reseller-modalities',{'group_id':child['group_id'],'annual':True,'monthly':True},reseller)[0],403)
        self.assertEqual(self.post('/api/admin/reseller-modalities',{'group_id':child['group_id'],'annual':True,'monthly':False},cookie)[0],200)
        move={'action':'transfer','group_id':child['group_id'],'quantity':5,'request_id':'nested-transfer-01','reason':'Child purchase'}
        status,movement,_=self.post('/api/admin/credits',move,reseller)
        self.assertEqual(status,200)
        self.assertEqual(movement['own_balance'],3)
        self.assertTrue(self.post('/api/admin/credits',move,reseller)[1]['replayed'])
        self.assertEqual(self.post('/api/admin/credits',{**move,'quantity':4,'request_id':'nested-transfer-02'},reseller)[0],400)
        _,_,child_cookie=self.post('/api/admin/login',{'email':'child@example.invalid','password':'child-password-123'})
        child_cookie=child_cookie.split(';')[0]
        status,grandchild,_=self.post('/api/admin/subresellers',{'name':'Grandchild','email':'grandchild@example.invalid','password':'grand-password-123'},child_cookie)
        self.assertEqual(status,201)
        self.assertEqual(self.post('/api/admin/reseller-modalities',{'group_id':grandchild['group_id'],'annual':True,'monthly':False},cookie)[0],200)
        gm={**move,'group_id':grandchild['group_id'],'quantity':2,'request_id':'nested-transfer-03'}
        self.assertEqual(self.post('/api/admin/credits',gm,child_cookie)[1]['own_balance'],3)
        self.assertEqual(self.post('/api/admin/credits',gm,reseller)[0],403)
        self.assertEqual(self.post('/api/admin/credits',{**move,'action':'collect','quantity':2,'request_id':'nested-collect-001'},reseller)[1]['own_balance'],5)
        self.assertEqual(self.post('/api/admin/credits',{**move,'action':'collect','quantity':2,'request_id':'nested-collect-002'},reseller)[0],400)
        data=get('/api/admin/credits',reseller)[1]
        self.assertEqual({x['group_id'] for x in data['network']},{child['group_id'],grandchild['group_id']})
        self.assertEqual(data['wallets'][0]['balance'],5)
        self.assertEqual({x['group_id'] for x in get('/api/admin/credits',child_cookie)[1]['network']},{grandchild['group_id']})
        self.assertEqual(self.post('/api/admin/reseller-accounts',{'action':'disable','group_id':groups[0]['id']},cookie)[0],200)
        self.assertEqual(get('/api/admin/credits',reseller)[0],401)

    def test_authorized_provider_login_preserves_license_and_catalog(self):
        _,device,_=self.post('/api/device/register',{})
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        provider=server.CATALOG_V3.provider.config()['code']
        self.assertEqual(self.post('/api/admin/provider',{'action':'add','url':'https://example.invalid'},admin)[0],200)
        auth={'action':'enable','code':device['code']}
        payload={'token':device['token'],'provider':provider,'username':'alice','password':'fixture'}
        self.assertEqual(self.post('/api/admin/provider-login',auth,admin)[0],400)
        # Aparelho novo/pendente ativa pelo login válido, sem painel.
        self.assertTrue(self.post('/api/device/status',{'token':device['token']})[1]['provider_login'])
        self.assertEqual(self.post('/api/device/provider/connect',{**payload,'provider':'invalid'})[0],403)
        st,job,_=self.post('/api/device/provider/connect',payload)
        self.assertEqual(st,202)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.post('/api/device/provider/status',{'token':device['token'],'id':job['id']})[1]['state'],'ready')
        state=self.post('/api/device/status',{'token':device['token']})[1]
        self.assertEqual(state['status'],'active')
        self.assertGreater(state['expires'],int(server.time.time()))
        self.assertEqual(state['catalog_mode'],'xtream')
        self.assertNotIn('provider_login',state)
        # Reconexão da mesma conta: ready sem trocar a lista; outra
        # conta não toma aparelho já vinculado.
        self.assertEqual(self.post('/api/device/provider/connect',payload)[0],200)
        self.assertEqual(self.post('/api/device/provider/connect',{**payload,'username':'bob'})[0],403)
        self.assertEqual(self.post('/api/admin/provider-login',auth,admin)[0],400)

    def test_dns_removal_guard_and_unknown_sources(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Guard reseller','email':'guard@example.invalid','password':'fixture-password-123','annual':True},admin)
        self.assertEqual(st,201);group=g['group_id']
        path='/api/admin/reseller-provider'
        for url in ('https://old.example.invalid','https://new.example.invalid'):
            st,cfg,_=self.post(path,{'group_id':group,'action':'add','url':url},admin)
            self.assertEqual(st,200)
        old,new=[r['id'] for r in cfg['servers']]
        _,d,_=self.post('/api/device/register',{})
        code=d['code']
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':code,'group_id':group,'name':'Fixture','category':'unclassified'},admin)[0],200)
        source='https://old.example.invalid/get.php?username=alice&password=fixture&type=m3u_plus&output=m3u8'
        server.CATALOG_V3.enqueue(code,source)
        remove={'group_id':group,'action':'remove','id':old}
        self.assertEqual(self.post(path,remove,admin)[0],400)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.post(path,remove,admin)[0],400)
        edit={'group_id':group,'action':'edit','id':old,'url':'https://other.example.invalid','label':'Rename'}
        self.assertEqual(self.post(path,edit,admin)[0],400)
        st,result,_=self.post(path,{**edit,'url':'https://old.example.invalid'},admin)
        self.assertEqual(st,200);self.assertEqual(result['usage']['counts'][str(old)],1)
        self.assertEqual(self.post(path,{'group_id':group,'action':'toggle','id':old},admin)[0],200)
        self.assertEqual(self.post(path,remove,admin)[0],400)
        server.CATALOG_V3.enqueue(code,source.replace('old.example','new.example'))
        self.assertTrue(server.CATALOG_V3.process_one())
        st,result,_=self.post(path,remove,admin)
        self.assertEqual(st,200);self.assertEqual(len(result['servers']),1)
        with server.connect() as db:
            db.execute("UPDATE devices SET playlist=? WHERE code=?",('[{"name":"legacy"}]',code))
        self.assertEqual(self.post(path,{'group_id':group,'action':'remove','id':new},admin)[0],400)
        # Global legacy route must apply the same protection.
        st,cfg,_=self.post('/api/admin/provider',{'action':'add','url':'https://new.example.invalid'},admin)
        self.assertEqual(st,200)
        gid=next(r['id'] for r in cfg['servers'] if r['url']=='https://new.example.invalid')
        self.assertEqual(self.post('/api/admin/provider',{'action':'remove','id':gid},admin)[0],400)

    def test_dns_migration_preview_and_preservation(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        def create(name):
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'fixture-password-123','annual':True},admin)
            self.assertEqual(st,201)
            return g['group_id']
        group=create('MigrationA');other=create('MigrationB')
        _,_,r=self.post('/api/admin/login',{'email':'migrationa@example.invalid','password':'fixture-password-123'})
        r=r.split(';')[0]
        for url in ('https://old.example.invalid','https://new.example.invalid','https://bad.example.invalid'):
            st,config,_=self.post('/api/admin/reseller-provider',{'group_id':group,'action':'add','url':url},r)
            self.assertEqual(st,200)
        old,new,bad=[x['id'] for x in config['servers']]
        devices=[]
        for g in (group,other):
            _,d,_=self.post('/api/device/register',{})
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','m3u_url':'https://example.invalid/catalog','code':d['code'],'name':'Migration fixture','days':30,'category':'monthly'},admin)[0],200)
            self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':d['code'],'group_id':g,'name':'Migration fixture','category':'monthly'},admin)[0],200)
            server.CATALOG_V3.enqueue(d['code'],'https://old.example.invalid/get.php?username=alice&password=fixture&type=m3u_plus&output=m3u8')
            self.assertTrue(server.CATALOG_V3.process_one())
            devices.append(d)
        code=devices[0]['code']
        path='/api/admin/dns-migration'
        selection={'group_id':group,'old_id':old,'new_id':new}
        st,preview,_=self.post(path,{'action':'preview',**selection},r)
        self.assertEqual(st,200);self.assertEqual(preview['total'],1)
        self.assertEqual(preview['eligible'],1)
        self.assertNotIn('password',json.dumps(preview))
        self.assertNotIn('alice',json.dumps(preview))
        self.assertEqual(self.post(path,{'action':'preview',**selection,'group_id':other},r)[0],403)
        row=preview['rows'][0]
        selected=[{'owner':row['owner'],'revision':row['revision']}]
        with server.connect() as db:
            expires=db.execute('SELECT expires FROM devices WHERE code=?',(code,)).fetchone()[0]
        st,batch,_=self.post(path,{'action':'enqueue',**selection,'selected':selected},r)
        self.assertEqual(st,202)
        self.assertTrue(server.CATALOG_V3.process_one())
        status=self.post(path,{'action':'status','group_id':group,'jobs':batch['jobs']},r)[1]
        self.assertEqual(status['jobs'][0]['state'],'ready')
        self.assertEqual(server.CATALOG_V3.direct_source(code)[1]['base'],'https://new.example.invalid')
        self.assertEqual(server.CATALOG_V3.direct_source(devices[1]['code'])[1]['base'],'https://old.example.invalid')
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT expires FROM devices WHERE code=?',(code,)).fetchone()[0],expires)
            self.assertEqual(server.credits.balance(db,group),0)
        current=server.CATALOG_V3.direct_source(code)
        @contextlib.contextmanager
        def failing(url):
            if urlsplit(url).hostname=='bad.example.invalid':raise ValueError('Fixture rejected')
            with fake_open(url) as stream:yield stream
        server.CATALOG_V3.opener=failing
        server.CATALOG_V3.direct.opener=failing
        selection={'group_id':group,'old_id':new,'new_id':bad}
        st,p,_=self.post(path,{'action':'preview',**selection},r)
        self.assertEqual(st,200)
        selected=[{k:p['rows'][0][k] for k in ('owner','revision')}]
        # Validação antes de enfileirar: destino que recusa o mesmo
        # usuário/senha nem entra na fila e a lista atual não muda.
        st,batch,_=self.post(path,{'action':'enqueue',**selection,'selected':selected},r)
        self.assertEqual(st,400,batch)
        self.assertFalse(batch['validated'])
        self.assertNotIn('password',json.dumps(batch))
        self.assertFalse(server.CATALOG_V3.process_one())
        self.assertEqual(server.CATALOG_V3.direct_source(code),current)

    def test_dns_connection_probe_is_scoped_and_read_only(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Probe reseller','email':'probe@example.invalid','password':'fixture-password-123'},admin)
        self.assertEqual(st,201);group=g['group_id']
        _,_,reseller=self.post('/api/admin/login',{'email':'probe@example.invalid','password':'fixture-password-123'})
        reseller=reseller.split(';')[0]
        st,config,_=self.post('/api/admin/reseller-provider',{'group_id':group,'action':'add','url':'https://example.invalid'},reseller)
        self.assertEqual(st,200);ident=config['servers'][0]['id']
        payload={'group_id':group,'id':ident,'username':'alice','password':'fixture'}
        path='/api/admin/provider-test'
        self.assertEqual(self.post(path,payload)[0],401)
        self.assertEqual(self.post(path,{**payload,'group_id':0},reseller)[0],403)
        self.assertEqual(self.post(path,{**payload,'id':999999},reseller)[0],404)
        st,result,_=self.post(path,payload,reseller)
        self.assertEqual(st,200);self.assertTrue(result['accepted'])
        self.assertNotIn('fixture',json.dumps(result))
        self.assertFalse(self.post(path,{**payload,'username':'bad'},reseller)[1]['accepted'])
        self.assertEqual(self.post(path,{**payload,'password':''},reseller)[0],400)
        with server.CATALOG_V3.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM import_jobs').fetchone()[0],0)
        with server.connect() as db:
            self.assertEqual(server.credits.balance(db,group),0)
            self.assertEqual(server.credits.provider_config(db,group)['servers'],config['servers'])

    def test_individual_provider_codes_at_creation(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,parent,_=self.post('/api/admin/subresellers',{'name':'ProviderParent','email':'providerparent@example.invalid','password':'fixture-password-123','annual':True},admin)
        self.assertEqual(st,201)
        _,_,reseller=self.post('/api/admin/login',{'email':'providerparent@example.invalid','password':'fixture-password-123'})
        reseller=reseller.split(';')[0]
        st,child,_=self.post('/api/admin/subresellers',{'name':'ProviderChild','email':'providerchild@example.invalid','password':'fixture-password-123','annual':True},reseller)
        self.assertEqual(st,201)
        p=parent['provider_identity']['code'];q=child['provider_identity']['code']
        root=server.CATALOG_V3.provider.config()['code']
        self.assertRegex(p,r'^[1-9][0-9]{5}$')
        self.assertRegex(q,r'^[1-9][0-9]{5}$')
        self.assertEqual(len({p,q,root}),3)
        self.assertEqual(server.CATALOG_V3.provider.find_identity(p),parent['group_id'])
        self.assertEqual(server.CATALOG_V3.provider.find_identity(q),child['group_id'])
        server.provision_provider_identities()
        self.assertEqual(server.CATALOG_V3.provider.identity(child['group_id'])['code'],q)
        self.assertEqual(self.post('/api/admin/reseller-provider',{'group_id':parent['group_id'],'action':'code','code':q},admin)[0],400)
        _,device,_=self.post('/api/device/register',{})
        # Pre-existing license without a list, eligible for provider login.
        with server.connect() as db:db.execute('UPDATE devices SET expires=? WHERE code=?',(int(server.time.time())+86400,device['code']))
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':device['code'],'name':'Fixture','group_id':parent['group_id'],'category':'monthly'},admin)[0],200)
        self.assertEqual(self.post('/api/admin/provider-login',{'action':'enable','code':device['code']},reseller)[0],200)
        self.assertEqual(self.post('/api/admin/reseller-provider',{'group_id':parent['group_id'],'action':'add','url':'https://example.invalid'},reseller)[0],200)
        payload={'token':device['token'],'provider':q,'username':'alice','password':'fixture'}
        self.assertEqual(self.post('/api/device/provider/connect',payload)[0],403)
        self.assertEqual(self.post('/api/device/provider/connect',{**payload,'provider':root})[0],403)
        self.assertEqual(self.post('/api/device/provider/connect',{**payload,'provider':p})[0],202)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.post('/api/device/status',{'token':device['token']})[1]['catalog_mode'],'xtream')

    def test_reseller_provider_dns_isolation(self):
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200)
            return cookie.split(';')[0]
        def get(path,cookie):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path,headers={'Cookie':cookie})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        admin=login('admin@example.invalid',server.PASSWORD)
        groups=[]
        for name in ('DnsA','DnsB'):
            st,row,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'test-password-123'},admin)
            self.assertEqual(st,201);groups.append(row['group_id'])
        a=login('dnsa@example.invalid','test-password-123')
        b=login('dnsb@example.invalid','test-password-123')
        path='/api/admin/reseller-provider'
        glob=get('/api/admin/provider',admin)[1]
        def change(cookie,group,**data):return self.post(path,{'group_id':group,**data},cookie)
        self.assertEqual(change(a,groups[1],action='alias',alias='Wrong')[0],403)
        self.assertEqual(get(path+'?group_id='+str(groups[0]),b)[0],403)
        st,first,_=change(a,groups[0],action='alias',alias='providera')
        self.assertEqual(st,200)
        self.assertEqual(len(first['code']),6)
        self.assertEqual(change(b,groups[1],action='alias',alias='providera')[0],400)
        self.assertEqual(change(a,groups[0],action='alias',alias='whovision')[0],400)
        self.assertEqual(change(a,groups[0],action='alias',alias='secondname')[0],200)
        self.assertEqual(change(a,groups[0],action='alias',alias='thirdname')[0],200)
        self.assertEqual(change(a,groups[0],action='alias',alias='fourthname')[0],400)
        self.assertEqual(change(a,groups[0],action='code',code='123456')[0],403)
        detail=get(path+'?group_id='+str(groups[0]),a)[1]
        self.assertEqual(detail['code'],first['code'])
        self.assertEqual(set(detail['aliases']),{'providera','secondname','thirdname'})
        self.assertEqual(server.CATALOG_V3.provider.find_identity('providera'),groups[0])
        self.assertEqual(server.CATALOG_V3.provider.find_identity(first['code']),groups[0])
        self.assertEqual(change(a,groups[0],action='add',url='http://127.0.0.1')[0],400)
        self.assertEqual(change(a,groups[0],action='add',url='http://localhost')[0],400)
        st,row,_=change(a,groups[0],action='add',url='https://a.example.invalid',label='Principal')
        self.assertEqual(st,200);ident=row['servers'][0]['id']
        self.assertEqual(change(b,groups[1],action='remove',id=ident)[0],403)
        self.assertEqual(change(a,groups[0],action='add',url='https://b.example.invalid')[0],200)
        self.assertEqual(change(a,groups[0],action='move',id=ident,direction='down')[1]['servers'][1]['id'],ident)
        self.assertEqual(change(a,groups[0],action='toggle',id=ident)[1]['servers'][1]['enabled'],0)
        self.assertEqual(get(path+'?group_id='+str(groups[1]),b)[1]['servers'],[])
        self.assertEqual(get('/api/admin/provider',admin)[1],glob)
        self.assertEqual(change(admin,groups[0],action='remove',id=ident)[0],200)
        self.assertEqual(len(get(path+'?group_id='+str(groups[0]),a)[1]['servers']),1)

    def test_reseller_self_service_claim_and_annual(self):
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200)
            return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        groups=[]
        for name in ('SelfA','SelfB'):
            st,row,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'test-password-123'},admin)
            self.assertEqual(st,201);groups.append(row['group_id'])
        a=login('selfa@example.invalid','test-password-123')
        b=login('selfb@example.invalid','test-password-123')
        _,device,_=self.post('/api/device/register',{})
        _,state,_=self.post('/api/device/status',{'token':device['token']})
        self.assertRegex(state['pairing_pin'],r'^[0-9]{8}$')
        payload={'action':'claim','code':device['mac'],'pin':state['pairing_pin'],'name':'New client','contact':'123'}
        wrong=str((int(state['pairing_pin'])+1)%100000000).zfill(8)
        self.assertEqual(self.post('/api/admin/clients',{**payload,'pin':wrong},b)[0],403)
        self.assertEqual(self.post('/api/admin/clients',payload,a)[0],200)
        self.assertEqual(self.post('/api/admin/clients',payload,b)[0],403)
        self.assertNotIn('pairing_pin',self.post('/api/device/status',{'token':device['token']})[1])
        self.legacy_playlist(device)
        monthly={'action':'activate','code':device['code'],'request_id':'self-monthly-00001'}
        self.assertEqual(self.post('/api/admin/monthly',monthly,a)[0],403)
        self.assertEqual(self.post('/api/admin/reseller-modalities',{'group_id':groups[0],'annual':False,'monthly':True},admin)[0],200)
        self.assertEqual(self.post('/api/admin/credits',{'action':'transfer','group_id':groups[0],'quantity':1,'reason':'Purchase','request_id':'self-transfer-001'},admin)[0],200)
        self.assertEqual(self.post('/api/admin/monthly',monthly,a)[0],200)
        self.assertTrue(self.post('/api/admin/monthly',monthly,a)[1]['replayed'])
        with server.connect() as db:self.assertEqual(server.credits.balance(db,groups[0]),1)
        self.assertEqual(self.post('/api/admin/clients',{'action':'block','code':device['code']},b)[0],403)
        self.assertEqual(self.post('/api/admin/clients',{'action':'block','code':device['code']},a)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':device['token']})[1]['status'],'blocked')
        self.assertEqual(self.post('/api/admin/clients',{'action':'unblock','code':device['code']},a)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':device['token']})[1]['status'],'active')
        _,reserved,_=self.post('/api/device/register',{})
        _,reserved_state,_=self.post('/api/device/status',{'token':reserved['token']})
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':reserved['code'],'name':'Admin client','group_id':None,'category':'monthly'},admin)[0],200)
        self.assertEqual(self.post('/api/admin/clients',{**payload,'code':reserved['code'],'pin':reserved_state['pairing_pin']},a)[0],403)

    def test_reseller_details_and_management_scope(self):
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200)
            return cookie.split(';')[0]
        def detail(group,cookie):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET','/api/admin/reseller-detail?group_id='+str(group),headers={'Cookie':cookie})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        def create(name,cookie):
            st,d,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'test-password-123'},cookie)
            self.assertEqual(st,201);return d['group_id']
        admin=login('admin@example.invalid',server.PASSWORD)
        a=create('Parent',admin);b=create('Other',admin)
        parent=login('parent@example.invalid','test-password-123')
        child=create('Child',parent)
        child_cookie=login('child@example.invalid','test-password-123')
        grand=create('Grand',child_cookie)
        self.assertEqual(detail(b,parent)[0],403)
        self.assertEqual(detail(child,parent)[1]['can_manage'],True)
        self.assertEqual(detail(grand,parent)[1]['can_manage'],False)
        self.assertEqual(detail(grand,admin)[1]['can_manage'],True)
        payload={'action':'edit','group_id':child,'name':'Child edited','phone':'5571999999999'}
        self.assertEqual(self.post('/api/admin/reseller-detail',payload,parent)[0],200)
        self.assertEqual(detail(child,parent)[1]['phone'],'5571999999999')
        self.assertEqual(self.post('/api/admin/reseller-detail',{**payload,'group_id':grand},parent)[0],403)
        self.assertEqual(self.post('/api/admin/reseller-detail',{'action':'reset','group_id':child,'password':'new-password-123'},parent)[0],200)
        self.assertEqual(detail(grand,child_cookie)[0],401)
        child_cookie=login('child@example.invalid','new-password-123')
        self.assertEqual(self.post('/api/admin/reseller-detail',{'action':'disable','group_id':child},parent)[0],200)
        self.assertEqual(detail(grand,child_cookie)[0],401)
        self.assertEqual(detail(child,parent)[1]['enabled'],0)
        self.assertIn('Senha redefinida',[x['action'] for x in detail(child,parent)[1]['history']])
        self.assertEqual(self.post('/api/admin/reseller-detail',{'action':'enable','group_id':child},parent)[0],200)

    def test_email_identity_and_client_management(self):
        from unittest.mock import patch
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        self.assertEqual(self.post('/api/admin/login',{'password':server.PASSWORD})[0],401)
        self.assertEqual(self.post('/api/admin/login',{'email':'invalid','password':server.PASSWORD})[0],401)
        self.assertEqual(self.post('/api/admin/login',{'email':'attacker@example.invalid','password':'wrong'})[0],401)
        status,_,cookie=self.post('/api/admin/login',{'email':'Admin@Example.invalid','password':server.PASSWORD})
        self.assertEqual(status,200);cookie=cookie.split(';')[0]
        self.assertEqual(self.post('/api/admin/login',{'email':'wrong@example.invalid','password':server.PASSWORD})[0],401)
        def get(path,cookie=None):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET',path,headers={'Cookie':cookie} if cookie else {})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        self.assertEqual(get('/api/admin/account')[0],401)
        self.assertEqual(get('/api/admin/account',cookie),(200,{'email':'admin@example.invalid','role':'admin'}))
        self.assertEqual(self.post('/api/admin/client-groups',{'action':'add','name':'Revenda A'})[0],401)
        self.assertEqual(self.post('/api/admin/client-groups',{'action':'add','name':'Revenda A'},cookie)[0],200)
        group=get('/api/admin/client-groups',cookie)[1][0]
        for d in (a,b):
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','m3u_url':'https://example.invalid/catalog','code':d['code'],'name':'Original','days':30},cookie)[0],200)
        before={d['code']:d for d in get('/api/admin/devices',cookie)[1]}
        edit={'action':'edit','code':a['code'],'name':'Cliente atualizado','group_id':group['id'],'category':'monthly','contact':'Contato teste','notes':'Nota teste'}
        self.assertEqual(self.post('/api/admin/clients',edit)[0],401)
        self.assertEqual(self.post('/api/admin/clients',edit,cookie)[0],200)
        result={d['code']:d for d in get('/api/admin/devices',cookie)[1]}[a['code']]
        self.assertEqual((result['name'],result['reseller'],result['category'],result['expires']),('Cliente atualizado','Revenda A','monthly',before[a['code']]['expires']))
        self.assertEqual(self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog'},cookie)[0],202)
        jobs=server.CATALOG_V3;self.assertTrue(jobs.process_one())
        version=jobs.store.summary(a['code'])
        self.assertEqual(self.post('/api/admin/clients',{'action':'archive','codes':[a['code']]},cookie)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':a['token']})[1]['status'],'blocked')
        self.assertEqual(jobs.store.summary(a['code']),version)
        self.assertEqual(self.post('/api/admin/update',{'action':'unblock','code':a['code']},cookie)[0],400)
        self.assertEqual(self.post('/api/admin/clients',{'action':'restore','codes':[a['code']]},cookie)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':a['token']})[1]['status'],'active')
        self.assertEqual(jobs.store.summary(a['code']),version)
        with server.connect() as db:db.execute('UPDATE devices SET expires=1 WHERE code=?',(b['code'],))
        self.assertEqual(self.post('/api/admin/clients',{'action':'archive_expired'},cookie)[1]['changed'],1)
        rows={d['code']:d for d in get('/api/admin/devices',cookie)[1]}
        self.assertFalse(rows[a['code']]['archived']);self.assertTrue(rows[b['code']]['archived'])
        server.init()
        self.assertEqual(get('/api/admin/account',cookie)[1]['email'],'admin@example.invalid')
        self.assertEqual(get('/api/admin/client-groups',cookie)[1][0]['name'],'Revenda A')
        print('Email login, customer metadata, groups, reversible archive, expired-only batch and catalog preservation verified')

    def test_mac_and_pending_provider(self):
        _,a,_=self.post('/api/device/register',{})
        self.assertRegex(a['mac'],r'^02(?::[0-9A-F]{2}){5}$')
        self.assertEqual(server.device_code(a['mac']),a['code'])
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        self.assertEqual(self.post('/api/admin/provider',{'action':'add','url':'http://example.invalid'},cookie)[0],200)
        p=server.CATALOG_V3.provider.config()
        # Pendente ativa pelo login válido; credencial recusada não ativa.
        self.assertEqual(self.post('/api/device/provider/connect',{'token':a['token'],'provider':p['code'],'username':'bad','password':'fake'})[0],401)
        self.assertEqual(self.post('/api/device/provider/status',{'token':a['token'],'id':'unknown'})[0],403)
        self.assertEqual(server.CATALOG_V3.playlist_rows(a['code']),[])
        self.assertEqual(self.post('/api/device/catalog/page',{'token':a['token']})[0],403)
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','m3u_url':'https://example.invalid/catalog','code':a['mac'],'name':'test','days':30},cookie)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':a['token']})[1]['status'],'active')
        self.post('/api/admin/update',{'action':'block','code':a['mac']},cookie)
        self.assertEqual(self.post('/api/device/provider/connect',{'token':a['token'],'provider':p['code'],'username':'fake','password':'fake'})[0],403)
    def test_monthly_report_period_scope_and_pagination(self):
        from datetime import datetime, timezone, timedelta
        tz=timezone(timedelta(hours=-3))
        start=int(datetime(2026,12,1,tzinfo=tz).timestamp())
        end=int(datetime(2027,1,1,tzinfo=tz).timestamp())
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        def create(name,cookie):
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'fixture-password-123'},cookie)
            self.assertEqual(st,201);return g['group_id']
        parent=create('FinanceParent',admin)
        other=create('FinanceOther',admin)
        _,_,p=self.post('/api/admin/login',{'email':'financeparent@example.invalid','password':'fixture-password-123'})
        p=p.split(';')[0]
        child=create('FinanceChild',p)
        with server.connect() as db:
            for group,code,category in ((parent,'ABCDEF0001','annual'),(child,'ABCDEF0002','monthly'),(other,'ABCDEF0003','monthly')):
                db.execute('INSERT INTO devices(code,tokenhash,expires,seen) VALUES (?,?,?,?)',(code,code,4102444800,start))
                db.execute('INSERT INTO client_meta(code,group_id,category) VALUES (?,?,?)',(code,group,category))
            entries=[(parent,'ABCDEF0001',start-1,0),(parent,'ABCDEF0001',start,0),(child,'ABCDEF0002',start+1,start+100),(other,'ABCDEF0003',end-1,0),(other,'ABCDEF0003',end,0)]
            entries += [(parent,'ABCDEF0001',start+10+i,0) for i in range(50)]
            for i,(group,code,at,prev) in enumerate(entries):
                db.execute('INSERT INTO monthly_operations(request_id,fingerprint,group_id,code,actor,previous_expires,expires,created_at) VALUES (?,?,?,?,?,?,?,?)',(str(i),'fixture',group,code,'fixture',prev,max(at,prev)+30*86400,at))
        def get(query,cookie):
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET','/api/admin/monthly-report?'+query,headers={'Cookie':cookie} if cookie else {})
                r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        self.assertEqual(get('period=2026-12',None)[0],401)
        self.assertEqual(get('period=2026-13',admin)[0],400)
        self.assertEqual(get('period=2026-12&page=0',admin)[0],400)
        st,report=get('period=2026-12',admin)
        self.assertEqual(st,200)
        self.assertEqual(report['totals'],{'operations':53,'devices':3,'activations':52,'renewals':1})
        self.assertEqual(len(report['history']),50)
        self.assertEqual(report['pages'],2)
        self.assertEqual(len(get('period=2026-12&page=2',admin)[1]['history']),3)
        self.assertEqual(report['active'],{'total':3,'annual':1,'monthly':2,'trial':0})
        self.assertEqual(get('period=2026-12',p)[1]['totals']['operations'],51)
        self.assertEqual(get('period=2026-12&scope='+str(child),p)[1]['totals']['renewals'],1)
        self.assertEqual(get('period=2026-12&scope='+str(other),p)[0],403)
        self.assertEqual(get('period=2026-12&scope=all',p)[0],403)

    def test_delegated_modalities_only_within_authorized_subtree(self):
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200);return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        def create(name,cookie,annual=False,monthly=False):
            return self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'fixture-password-123','annual':annual,'monthly':monthly},cookie)
        def grant(group,cookie,annual,monthly):
            return self.post('/api/admin/reseller-modalities',{'group_id':group,'annual':annual,'monthly':monthly},cookie)[0]
        st,root,_=create('BothParent',admin,True,True)
        self.assertEqual(st,201);root=root['group_id']
        superior=login('bothparent@example.invalid','fixture-password-123')
        st,child,_=create('AnnualChild',superior,True,False)
        self.assertEqual(st,201);child=child['group_id']
        annual=login('annualchild@example.invalid','fixture-password-123')
        self.assertEqual(create('DeniedMonthly',annual,False,True)[0],403)
        st,grand,_=create('PendingGrand',annual)
        self.assertEqual(st,201);grand=grand['group_id']
        self.assertEqual(grant(grand,annual,True,True),403)
        self.assertEqual(grant(grand,annual,True,False),200)
        self.assertEqual(grant(grand,superior,True,True),200)
        self.assertEqual(grant(grand,annual,True,False),403)
        self.assertEqual(grant(grand,annual,False,True),200)
        self.assertEqual(grant(child,annual,True,True),403)
        self.assertEqual(grant(root,annual,True,True),403)
        st,unrelated,_=create('Unrelated',admin)
        self.assertEqual(st,201)
        self.assertEqual(grant(unrelated['group_id'],superior,True,True),403)
        with server.connect() as db:
            self.assertTrue(server.credits.monthly_enabled(db,grand))
            self.assertFalse(server.credits.annual_enabled(db,grand))
            self.assertFalse(server.credits.monthly_enabled(db,child))
            detail=server.credits.detail(db,grand,child,int(__import__('time').time()))
            self.assertTrue(detail['can_grant_annual'])
            self.assertFalse(detail['can_grant_monthly'])
            self.assertEqual(db.execute("SELECT count(*) FROM client_groups WHERE name='DeniedMonthly'").fetchone()[0],0)

    def test_commercial_modalities_and_active_counts(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Both plans','email':'both@example.invalid','password':'fixture-password-123'},admin)
        self.assertEqual(st,201);group=g['group_id']
        _,_,r=self.post('/api/admin/login',{'email':'both@example.invalid','password':'fixture-password-123'})
        r=r.split(';')[0]
        grant={'group_id':group,'annual':True,'monthly':True}
        self.assertEqual(self.post('/api/admin/reseller-modalities',grant,r)[0],403)
        self.assertEqual(self.post('/api/admin/reseller-modalities',grant,admin)[0],200)
        st,child,_=self.post('/api/admin/subresellers',{'name':'No inherited plans','email':'none@example.invalid','password':'fixture-password-123'},r)
        self.assertEqual(st,201)
        with server.connect() as db:
            self.assertFalse(server.credits.annual_enabled(db,child['group_id']))
            self.assertFalse(server.credits.monthly_enabled(db,child['group_id']))
        devices=[]
        for category in ('unclassified','monthly','unclassified'):
            _,d,_=self.post('/api/device/register',{})
            self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':d['code'],'name':'Fixture','group_id':group,'category':category},admin)[0],200)
            devices.append(d)
        self.assertEqual(self.post('/api/admin/credits',{'action':'transfer','group_id':group,'quantity':2,'reason':'Purchase','request_id':'modalities-credit-001'},admin)[0],200)
        self.legacy_playlist(*devices)
        annual={'action':'annual','group_id':group,'code':devices[0]['code'],'reason':'Annual license','request_id':'modalities-annual-001'}
        monthly={'action':'activate','code':devices[1]['code'],'request_id':'modalities-monthly-001'}
        with server.connect() as db:
            server.credits.operation(db,annual,'historical-fixture',int(__import__('time').time()),group)
        self.assertEqual(self.post('/api/admin/monthly',monthly,r)[0],200)
        with server.connect() as db:
            detail=server.credits.detail(db,group,None,int(__import__('time').time()))
            self.assertEqual((detail['counts']['annual'],detail['counts']['monthly'],detail['counts']['active']),(1,1,2))
            self.assertEqual(len(detail['monthly_history']),1)
            self.assertEqual(detail['monthly_history'][0]['code'],devices[1]['code'])
            self.assertEqual(detail['monthly_history'][0]['expires']-detail['monthly_history'][0]['created_at'],30*86400)
            self.assertEqual(detail['balance'],1)
            self.assertEqual((detail['annual_enabled'],detail['monthly_enabled']),(1,1))
        self.assertEqual(self.post('/api/admin/reseller-modalities',{**grant,'annual':False},admin)[0],200)
        self.assertEqual(self.post('/api/admin/credits',{**annual,'request_id':'modalities-annual-002'},r)[0],400)
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':devices[0]['code'],'name':'Fixture','group_id':group,'category':'monthly'},r)[0],403)
        self.assertEqual(self.post('/api/admin/reseller-modalities',{**grant,'monthly':False},admin)[0],200)
        self.assertEqual(self.post('/api/admin/monthly',{**monthly,'request_id':'modalities-monthly-002'},r)[0],403)
        self.assertEqual(self.post('/api/device/status',{'token':devices[1]['token']})[1]['status'],'active')

    def test_monthly_capacity_hierarchy_and_reactivation(self):
        def login(email,password):
            st,_,cookie=self.post('/api/admin/login',{'email':email,'password':password})
            self.assertEqual(st,200);return cookie.split(';')[0]
        admin=login('admin@example.invalid',server.PASSWORD)
        def create(name,cookie):
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'fixture-password-123','monthly':True},cookie)
            self.assertEqual(st,201);return g['group_id']
        parent=create('CapacityParent',admin)
        p=login('capacityparent@example.invalid','fixture-password-123')
        child=create('CapacityChild',p)
        r=login('capacitychild@example.invalid','fixture-password-123')
        path='/api/admin/monthly'
        limit={'action':'limit','group_id':parent,'limit':1}
        self.assertEqual(self.post(path,limit,p)[0],403)
        self.assertEqual(self.post(path,{**limit,'limit':True},admin)[0],400)
        self.assertEqual(self.post(path,limit,admin)[0],200)
        devices=[]
        for g in (child,parent):
            _,d,_=self.post('/api/device/register',{})
            self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':d['code'],'group_id':g,'name':'Fixture','category':'unclassified'},admin)[0],200)
            devices.append(d)
        self.legacy_playlist(*devices)
        def activate(d,cookie,n):
            return self.post(path,{'action':'activate','code':d['code'],'request_id':'capacity-test-000'+str(n)},cookie)
        self.assertEqual(activate(devices[0],r,1)[0],200)
        self.assertEqual(activate(devices[0],r,2)[0],200)
        self.assertEqual(activate(devices[1],p,3)[0],400)
        self.assertEqual(activate(devices[1],admin,4)[0],400)
        self.assertEqual(self.post('/api/admin/clients',{'action':'block','code':devices[0]['code']},r)[0],200)
        self.assertEqual(activate(devices[1],p,5)[0],200)
        self.assertEqual(self.post('/api/admin/clients',{'action':'unblock','code':devices[0]['code']},r)[0],400)
        self.assertEqual(self.post('/api/admin/update',{'action':'unblock','code':devices[0]['code']},admin)[0],400)
        self.assertEqual(self.post(path,{**limit,'limit':0},admin)[0],200)
        self.assertEqual(activate(devices[1],p,6)[0],200)
        with server.connect() as db:
            usage=server.credits.monthly_usage(db,parent,int(__import__('time').time()))
            self.assertEqual(usage,{'limit':0,'direct':1,'network':1})
            self.assertEqual(server.credits.balance(db,parent),0)
        self.assertEqual(self.post(path,{**limit,'limit':None},admin)[0],200)
        self.assertEqual(self.post('/api/admin/clients',{'action':'unblock','code':devices[0]['code']},r)[0],200)
        with server.connect() as db:
            usage=server.credits.monthly_usage(db,parent,int(__import__('time').time()))
            self.assertEqual(usage,{'limit':None,'direct':1,'network':2})

    def test_seven_day_trial_and_paid_conversion(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Trial reseller','email':'trial@example.invalid','password':'fixture-password-123','monthly':True},admin)
        self.assertEqual(st,201);group=g['group_id']
        _,_,r=self.post('/api/admin/login',{'email':'trial@example.invalid','password':'fixture-password-123'})
        r=r.split(';')[0]
        _,d,_=self.post('/api/device/register',{})
        _,foreign,_=self.post('/api/device/register',{})
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':d['code'],'group_id':group,'name':'Fixture','category':'unclassified'},admin)[0],200)
        path='/api/admin/trial'
        payload={'code':d['code'],'name':'Fixture','request_id':'trial-fixture-000001'}
        self.assertEqual(self.post(path,{**payload,'code':foreign['code']},r)[0],403)
        st,trial,_=self.post(path,payload,r)
        self.assertEqual(st,200)
        self.assertTrue(self.post(path,payload,r)[1]['replayed'])
        self.assertEqual(self.post(path,{**payload,'request_id':'trial-fixture-000002'},r)[0],400)
        with server.connect() as db:
            row=db.execute('SELECT * FROM trial_operations WHERE code=?',(d['code'],)).fetchone()
            self.assertEqual(row['expires']-row['created_at'],7*86400)
            self.assertEqual(server.credits.balance(db,group),0)
            self.assertEqual(server.credits.monthly_snapshot(db,group)['total'],0)
            self.assertEqual(server.credits.detail(db,group,None,row['created_at'])['counts']['trial'],1)
            self.assertEqual(server.credits.monthly_usage(db,group,row['created_at'])['network'],0)
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':d['code'],'group_id':group,'name':'Fixture','category':'monthly'},admin)[0],400)
        self.legacy_playlist(d)
        st,paid,_=self.post('/api/admin/monthly',{'action':'activate','code':d['code'],'request_id':'trial-convert-000001'},r)
        self.assertEqual(st,200)
        with server.connect() as db:
            row=db.execute('SELECT * FROM monthly_operations WHERE code=?',(d['code'],)).fetchone()
            self.assertEqual(paid['expires']-row['created_at'],30*86400)
            self.assertEqual(row['previous_expires'],0)
            self.assertEqual(server.credits.detail(db,group,None,row['created_at'])['counts']['trial'],0)
            self.assertEqual(server.credits.balance(db,group),0)
        self.assertEqual(self.post(path,{**payload,'request_id':'trial-fixture-000003'},r)[0],400)
        # A new request cannot convert a trial into a discontinued annual license.
        _,annual_device,_=self.post('/api/device/register',{})
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':annual_device['code'],'group_id':group,'name':'Annual fixture','category':'unclassified'},admin)[0],200)
        self.assertEqual(self.post(path,{'code':annual_device['code'],'name':'Annual fixture','request_id':'trial-annual-000001'},r)[0],200)
        self.assertEqual(self.post('/api/admin/reseller-modalities',{'group_id':group,'annual':True,'monthly':True},admin)[0],200)
        self.assertEqual(self.post('/api/admin/credits',{'action':'transfer','group_id':group,'quantity':1,'reason':'Purchase','request_id':'trial-credit-000001'},admin)[0],200)
        self.legacy_playlist(annual_device)
        st,annual,_=self.post('/api/admin/credits',{'action':'annual','group_id':group,'code':annual_device['code'],'reason':'Trial conversion','request_id':'trial-annual-000002'},r)
        self.assertEqual(st,400)
        self.assertIn('mensal',annual['error'])
        with server.connect() as db:
            self.assertFalse(db.execute("SELECT 1 FROM annual_credit_operations WHERE request_id='trial-annual-000002'").fetchone())
            self.assertEqual(server.credits.balance(db,group),1)
            self.assertEqual(db.execute("SELECT category FROM client_meta WHERE code=?",(annual_device['code'],)).fetchone()[0],'trial')
        self.assertEqual(self.post(path,{'code':annual_device['code'],'name':'Annual fixture','request_id':'trial-annual-000003'},r)[0],400)


    def test_monthly_is_separate_from_annual_credits(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        st,g,_=self.post('/api/admin/subresellers',{'name':'Monthly reseller','email':'monthly@example.invalid','password':'fixture-password-123'},admin)
        self.assertEqual(st,201)
        group=g['group_id']
        _,_,reseller=self.post('/api/admin/login',{'email':'monthly@example.invalid','password':'fixture-password-123'})
        reseller=reseller.split(';')[0]
        _,device,_=self.post('/api/device/register',{})
        _,other,_=self.post('/api/device/register',{})
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':device['code'],'name':'Monthly client','group_id':group,'category':'monthly'},admin)[0],200)
        path='/api/admin/monthly'
        self.legacy_playlist(device)
        payload={'action':'activate','code':device['code'],'request_id':'monthly-operation-001','name':'Monthly client'}
        perm={'action':'permission','group_id':group,'enabled':True}
        self.assertEqual(self.post(path,payload,reseller)[0],403)
        self.assertEqual(self.post(path,perm,reseller)[0],403)
        self.assertEqual(self.post(path,perm,admin)[0],200)
        self.assertEqual(self.post(path,{**payload,'code':other['code']},reseller)[0],403)
        st,first,_=self.post(path,payload,reseller)
        self.assertEqual(st,200)
        self.assertTrue(self.post(path,payload,reseller)[1]['replayed'])
        st,second,_=self.post(path,{**payload,'request_id':'monthly-operation-002'},reseller)
        self.assertEqual(st,200)
        self.assertEqual(second['expires']-first['expires'],30*86400)
        with server.connect() as db:
            self.assertEqual(server.credits.balance(db,group),0)
            self.assertEqual(server.credits.monthly_snapshot(db,group)['total'],2)
            self.assertEqual(db.execute('SELECT category FROM client_meta WHERE code=?',(device['code'],)).fetchone()[0],'monthly')
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':device['code'],'name':'Monthly client','group_id':group,'category':'provider'},admin)[0],400)
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'category':'monthly','days':365},admin)[0],400)
        self.assertEqual(self.post(path,{**perm,'enabled':False},admin)[0],200)
        self.assertEqual(self.post(path,{**payload,'request_id':'monthly-operation-003'},reseller)[0],403)

    def test_admin_permanent_remove_legacy_playlist_preserves_active_license(self):
        _,device,_=self.post('/api/device/register',{})
        self.legacy_playlist(device)
        code=device['code'];token=device['token']
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':code,'name':'Legacy','days':30},cookie)[0],200)
        check={'token':token,'catalog':True,'entry_diagnostics':True}
        before=self.post('/api/device/status',check)[1]
        self.assertTrue(before['items'])
        path='/api/admin/playlists'
        status,rows,_=self.post(path,{'action':'list','code':code},cookie)
        self.assertEqual(status,200)
        self.assertEqual([(row['id'],row['name']) for row in rows],[(code,'Lista principal')])
        self.assertNotIn('example.invalid',json.dumps(rows))
        status,group,_=self.post('/api/admin/subresellers',{'name':'Playlist owner','email':'owner@example.invalid',
            'password':'test-password-123'},cookie)
        self.assertEqual(status,201)
        self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':code,'name':'Legacy',
            'group_id':group['group_id'],'category':'monthly'},cookie)[0],200)
        status,_,owner=self.post('/api/admin/login',{'email':'owner@example.invalid','password':'test-password-123'})
        self.assertEqual(status,200)
        secret='Fixture MAC secret'
        self.assertEqual(self.post('/api/admin/clients',{'action':'mac_password','code':code,'new_mac_password':secret},owner.split(';')[0])[0],200)
        before=self.post('/api/device/status',check)[1]
        remove={'action':'remove','code':code,'playlist':code}
        self.assertEqual(self.post(path,remove)[0],401)
        self.assertEqual(self.post(path,remove,cookie)[1]['error_code'],'mac_password_required')
        self.assertEqual(self.post(path,dict(remove,mac_password=secret),cookie)[:2],(200,[]))
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT playlist FROM devices WHERE code=?',(code,)).fetchone()[0],'[]')
        self.assertTrue(server.CATALOG_V3.primary_removed(code))
        self.assertEqual(self.post(path,{'action':'list','code':code},cookie)[:2],(200,[]))
        self.assertEqual(self.post('/api/admin/update',dict(action='playlist',code=code,m3u=M3U.decode(),
            mac_password=secret),cookie)[0],400)
        after=self.post('/api/device/status',check)[1]
        self.assertEqual(after['status'],'active')
        self.assertEqual(after['expires'],before['expires'])
        self.assertFalse(after.get('items'))
        self.assertGreater(after['device_revision'],before['device_revision'])

    def test_reseller_catalog_permissions_and_preservation(self):
        _,_,admin=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        admin=admin.split(';')[0]
        accounts=[]
        for name in ('ListA','ListB'):
            st,g,_=self.post('/api/admin/subresellers',{'name':name,'email':name.lower()+'@example.invalid','password':'test-password-123'},admin)
            self.assertEqual(st,201)
            _,_,cookie=self.post('/api/admin/login',{'email':name.lower()+'@example.invalid','password':'test-password-123'})
            cookie=cookie.split(';')[0]
            _,device,_=self.post('/api/device/register',{})
            self.legacy_playlist(device)
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':name,'days':30},admin)[0],200)
            self.assertEqual(self.post('/api/admin/clients',{'action':'edit','code':device['code'],'name':name,'group_id':g['group_id'],'category':'monthly'},admin)[0],200)
            self.assertEqual(self.post('/api/admin/reseller-provider',{'action':'add','group_id':g['group_id'],'url':'https://example.invalid'},cookie)[0],200)
            accounts.append((g['group_id'],cookie,device))
        ga,a,one=accounts[0];gb,b,two=accounts[1]
        path='/api/admin/playlists'
        payload={'action':'add','code':one['code'],'name':'Principal','url':'https://example.invalid/catalog'}
        before=self.post('/api/device/status',{'token':one['token']})[1]['expires']
        self.assertEqual(self.post(path,payload,b)[0],403)
        self.assertEqual(self.post(path,{**payload,'url':'https://other.invalid/catalog'},a)[0],403)
        st,job,_=self.post(path,payload,a)
        self.assertEqual(st,202)
        ident=job['playlist']
        transfer={'action':'edit','code':one['code'],'name':'Moved','group_id':gb,'category':'monthly'}
        self.assertEqual(self.post('/api/admin/clients',transfer,admin)[0],400)
        self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(self.post('/api/admin/catalog/status',{'code':one['code'],'playlist':ident,'id':job['id']},a)[1]['state'],'ready')
        self.assertEqual(self.post('/api/admin/catalog/status',{'code':one['code'],'playlist':ident,'id':job['id']},b)[0],403)
        self.assertEqual(self.post(path,{'action':'list','code':one['code']},b)[0],403)
        self.assertEqual(self.post(path,{'action':'remove','code':two['code'],'playlist':ident},b)[0],400)
        self.assertEqual(self.post(path,{'action':'rename','code':one['code'],'playlist':ident,'name':'Reserva'},a)[0],200)
        old=server.CATALOG_V3.store.summary(ident)['version']
        st,job,_=self.post(path,{'action':'refresh','code':one['code'],'playlist':ident,'url':'https://example.invalid/bad'},a)
        self.assertEqual(st,202);self.assertTrue(server.CATALOG_V3.process_one())
        self.assertEqual(server.CATALOG_V3.status(ident,job['id'])['state'],'failed')
        self.assertEqual(server.CATALOG_V3.store.summary(ident)['version'],old)
        self.assertEqual(self.post('/api/admin/clients',{'action':'archive','codes':[one['code']]},a)[0],200)
        self.assertEqual(self.post(path,payload,a)[0],400)
        self.assertEqual(self.post('/api/admin/clients',{'action':'restore','codes':[one['code']]},a)[0],403)
        self.assertEqual(self.post('/api/admin/clients',{'action':'restore','codes':[one['code']]},admin)[0],200)
        self.assertEqual(self.post(path,{'action':'remove','code':one['code'],'playlist':ident},a)[0],200)
        self.assertEqual(self.post('/api/device/status',{'token':one['token']})[1]['expires'],before)
        with server.connect() as db:
            self.assertEqual(server.credits.balance(db,ga),0)
            self.assertEqual(server.credits.balance(db,gb),0)
        self.assertEqual(self.post('/api/admin/clients',transfer,admin)[0],200)
        self.assertEqual(self.post(path,payload,a)[0],403)
        self.assertEqual(self.post(path,payload,b)[0],202)

    def test_catalog_reads_survive_full_heartbeat_without_bypassing_license(self):
        from unittest.mock import patch
        import sqlite3
        _,device,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        self.legacy_playlist(device)
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':'Storage fixture','days':30},cookie)[0],200)
        owner=device['code'];token=device['token']
        revision=server.CATALOG_V3.store.import_stream(owner,io.BytesIO(M3U))['version']
        self.assertEqual(self.post('/api/device/status',{'token':token})[0],200)
        body={'token':token,'version':revision,'kind':'live','live_index':True,'artwork_thumbs':True,'limit':36}
        with server.connect() as db:
            db.execute('UPDATE devices SET seen=0 WHERE code=?',(owner,))
            db.execute('CREATE TABLE pressure_fixture(payload BLOB)')
            db.execute('CREATE TRIGGER pressure_seen BEFORE UPDATE OF seen ON devices BEGIN INSERT INTO pressure_fixture VALUES(zeroblob(1048576)); END')
        original=server.connect
        for failure in ('readonly','full'):
            @contextlib.contextmanager
            def exhausted():
                # Real SQLite errors; catalog contents and authorization run
                # unmocked. Limit pages only on the fixture auth DB connection.
                with original() as db:
                    if failure=='readonly':db.execute('PRAGMA query_only=ON')
                    else:
                        pages=db.execute('PRAGMA page_count').fetchone()[0]
                        db.execute('PRAGMA max_page_count='+str(pages))
                    yield db
            with patch.object(server,'connect',exhausted):
                status,page,_=self.post('/api/device/catalog/page',body)
                self.assertEqual(status,200,failure)
                self.assertEqual([i['name'] for i in page['items']],['Example channel'])
                self.assertEqual(self.post('/api/device/catalog/play',dict(body,seq=2))[0],200)
                self.assertEqual(self.post('/api/device/status',{'token':token})[0],200)
                status,home,_=self.post('/api/device/catalog/home',dict(body,kind='movie',home_fast=True,premium_artwork=True,vod_groups=True))
                self.assertEqual(status,200,failure)
                self.assertEqual(self.post('/api/device/catalog/page',dict(body,token='invalid'))[0],401)
                self.assertEqual(self.post('/api/device/catalog/page',dict(body,version='0'*32))[0],400)
            with original() as db:
                self.assertEqual(db.execute('SELECT seen FROM devices WHERE code=?',(owner,)).fetchone()[0],0)
        # First-use accounting is not telemetry. Under SQLITE_FULL the
        # status must not return active on an uncommitted billing record.
        with original() as db:
            db.execute('UPDATE billing_device_usage SET first_used_at=NULL WHERE code=?',(owner,))
            db.execute('CREATE TRIGGER pressure_first_use BEFORE UPDATE OF first_used_at ON billing_device_usage BEGIN INSERT INTO pressure_fixture VALUES(zeroblob(1048576)); END')
        with patch.object(server,'connect',exhausted):
            status,error,_=self.post('/api/device/status',{'token':token})
            self.assertEqual(status,503)
            self.assertEqual(error['state'],'storage')
        with original() as db:
            self.assertIsNone(db.execute('SELECT first_used_at FROM billing_device_usage WHERE code=?',(owner,)).fetchone()[0])
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(owner,))

        with patch.object(server,'connect',exhausted):
            self.assertEqual(self.post('/api/device/catalog/page',body)[0],403)
            self.assertEqual(self.post('/api/device/catalog/play',dict(body,seq=2))[0],403)

    def test_changed_m3u_revision_is_not_a_missing_title_or_a_reused_seq(self):
        from unittest.mock import patch
        _,device,_=self.post('/api/device/register',{})
        _,other,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        for d in (device,other):
            self.legacy_playlist(d)
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'Revision fixture','days':30},cookie)[0],200)
        jobs=server.CATALOG_V3;owner=device['code'];path='/api/device/catalog/play'
        def import_rows(owner,rows):
            lines=['#EXTM3U']
            for name,number in rows:
                lines.extend([f'#EXTINF:-1 group-title="TV",Canal {name}',f'https://example.invalid/live/{number}.ts'])
            return jobs.store.import_stream(owner,io.BytesIO(('\n'.join(lines)+'\n').encode()))['version']
        old=import_rows(owner,[('A',1),('B',2)])
        foreign=import_rows(other['code'],[('C',3)])
        body={'token':device['token'],'version':old,'seq':1}
        self.assertEqual(self.post(path,body)[0],200)
        new=import_rows(owner,[('B',2),('A',1)])
        status,error,_=self.post(path,body)
        self.assertEqual(status,409);self.assertNotIn('url',error)
        self.assertIn('Lista alterada',error['error'])
        native=dict(body,msx_native=True)
        self.assertEqual(self.post(path,native)[0],409)
        # A foreign grant or genuinely absent row must not become a valid URL.
        self.assertEqual(self.post(path,dict(body,version=foreign))[0],404)
        self.assertEqual(self.post(path,dict(body,version=new,seq=999))[0],404)
        status,play,_=self.post(path,dict(body,version=new,seq=2))
        self.assertEqual(status,200);self.assertEqual(play['url'],'https://example.invalid/live/1.ts')
        # Race: publication happens between guard and lookup. Old seq must
        # never resolve to the different channel at the same numeric position.
        original=jobs.store.playback_url
        def change_during_lookup(*args,**kwargs):
            import_rows(owner,[('C',3),('B',2),('A',1)])
            return original(*args,**kwargs)
        with patch.object(jobs.store,'playback_url',side_effect=change_during_lookup):
            status,error,_=self.post(path,dict(body,version=new,seq=2))
            self.assertEqual(status,409);self.assertNotIn('url',error)
        self.assertEqual(self.post('/api/admin/update',{'action':'block','code':owner},cookie)[0],200)
        self.assertEqual(self.post(path,body)[0],403)

    def test_recheck_after_catalog_query_and_playback(self):
        from unittest.mock import patch
        _,device,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        code=device['code'];token=device['token'];jobs=server.CATALOG_V3
        self.legacy_playlist(device)
        self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':code,'name':'Race fixture','days':30},cookie)[0],200)
        ids=[]
        for name,url in [('Local A','https://example.invalid/catalog'),('Local B','https://example.invalid/catalog'),('Direct','http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts')]:
            st,job,_=self.post('/api/admin/playlists',{'action':'add','code':code,'name':name,'url':url},cookie)
            self.assertEqual(st,202);self.assertTrue(jobs.process_one());ids.append(job['playlist'])
        first,second,direct=ids
        def select(owner):jobs.select_playlist(code,owner)
        def block(value):
            with server.connect() as db:db.execute('UPDATE devices SET blocked=? WHERE code=?',(int(value),code))
        select(first);version=jobs.store.summary(first)['version']
        body={'token':token,'version':version,'seq':1}
        play='/api/device/catalog/play'
        original=jobs.store.playback_url
        def changed(*args,**kwargs):
            url=original(*args,**kwargs);select(second);return url
        with patch.object(jobs.store,'playback_url',side_effect=changed):
            status,data,_=self.post(play,body)
            self.assertEqual(status,409);self.assertNotIn('url',data)
        select(first)
        def revoked(*args,**kwargs):
            url=original(*args,**kwargs);block(True);return url
        with patch.object(jobs.store,'playback_url',side_effect=revoked):
            status,data,_=self.post(play,body)
            self.assertEqual(status,403);self.assertNotIn('url',data)
        block(False);self.assertEqual(self.post(play,body)[0],200)
        original_page=jobs.store.page
        def changed_page(*args,**kwargs):
            page=original_page(*args,**kwargs);select(second);return page
        with patch.object(jobs.store,'page',side_effect=changed_page):
            status,data,_=self.post('/api/device/catalog/page',{'token':token,'version':version})
            self.assertEqual(status,409);self.assertNotIn('items',data)
        select(direct);version=jobs.direct_source(direct)[0]
        _,item,_=self.post('/api/device/xtream/resolve',{'token':token,'version':version,'kind':'movie','category':'1','id':'1'})
        body={'token':token,'version':version,'item_token':item['token']}
        original_direct=jobs.direct.playback
        def revoked_direct(*args,**kwargs):
            url=original_direct(*args,**kwargs);block(True);return url
        with patch.object(jobs.direct,'playback',side_effect=revoked_direct):
            status,data,_=self.post('/api/device/xtream/play',body)
            self.assertEqual(status,403);self.assertNotIn('url',data)
        block(False);self.assertEqual(self.post('/api/device/xtream/play',body)[0],200)

    def test_selected_owner_fast_path_matches_playlist_rows(self):
        from unittest.mock import patch
        jobs=server.CATALOG_V3
        device='FASTDEVICE';foreign='OTHERDEVICE'
        def expected():
            return next((r['id'] for r in jobs.playlist_rows(device) if r['selected']),device)
        def compare():
            want=expected()
            queries=[]
            original=jobs.store.connect
            @contextlib.contextmanager
            def traced():
                with original() as db:
                    db.set_trace_callback(queries.append)
                    yield db
            with patch.object(jobs.store,'connect',side_effect=traced),patch.object(jobs,'playlist_rows',side_effect=AssertionError('slow path')):
                self.assertEqual(jobs.selected_owner(device),want)
            reads=[q for q in queries if q.lstrip().upper().startswith(('SELECT','WITH'))]
            self.assertEqual(len(reads),1,queries)
            self.assertNotIn('import_jobs',reads[0])
        compare()
        pending=jobs.add_playlist(device,'Pending','https://example.invalid/catalog')['playlist']
        compare() # pending is not eligible
        self.assertTrue(jobs.process_one());compare()
        direct=jobs.add_playlist(device,'Direct','http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts')['playlist']
        self.assertTrue(jobs.process_one());compare()
        jobs.enqueue(device,'https://example.invalid/catalog');self.assertTrue(jobs.process_one());compare()
        jobs.select_playlist(device,direct);compare()
        self.assertEqual(jobs.selected_owner(device),direct)
        jobs.remove_playlist(device,direct);compare()
        self.assertEqual(jobs.selected_owner(device),device)
        jobs.remove_playlist(device,device);compare()
        self.assertEqual(jobs.selected_owner(device),pending)
        other=jobs.add_playlist(foreign,'Foreign','https://example.invalid/catalog')['playlist']
        self.assertTrue(jobs.process_one())
        # Even a stale or foreign choice cannot select an unrelated list.
        with jobs.store.connect() as db:
            db.execute('INSERT INTO device_playlist_choice(device,playlist) VALUES (?,?) ON CONFLICT(device) DO UPDATE SET playlist=excluded.playlist',(device,other))
        compare();self.assertEqual(jobs.selected_owner(device),pending)
        jobs.remove_playlist(device,pending);compare()
        self.assertEqual(jobs.selected_owner(device),device)

    def test_multiple_playlists(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        for d in (a,b):
            self.legacy_playlist(d)
            self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'test','days':30},cookie)
        def add(name):
            st,j,_=self.post('/api/admin/playlists',{'action':'add','code':a['code'],'name':name,'url':'https://example.invalid/catalog'},cookie)
            self.assertEqual(st,202)
            self.assertTrue(server.CATALOG_V3.process_one())
            return j['playlist']
        first=add('Principal')
        second=add('Reserva')
        token=a['token']
        st,rows,_=self.post('/api/device/playlists',{'token':token})
        self.assertEqual(st,200);self.assertEqual(len(rows),2)
        self.assertEqual(sum(bool(x['selected']) for x in rows),1)
        self.assertEqual(self.post('/api/device/playlists/select',{'token':b['token'],'playlist':first})[0],400)
        self.assertEqual(self.post('/api/device/playlists/select',{'token':token,'playlist':first})[0],200)
        _,one,_=self.post('/api/device/catalog/summary',{'token':token})
        self.assertEqual(self.post('/api/device/playlists/select',{'token':token,'playlist':second})[0],200)
        _,two,_=self.post('/api/device/catalog/summary',{'token':token})
        self.assertNotEqual(one['version'],two['version'])
        self.assertEqual(self.post('/api/device/catalog/play',{'token':token,'version':one['version'],'seq':1})[0],404)
        self.assertEqual(self.post('/api/admin/playlists',{'action':'remove','code':b['code'],'playlist':second},cookie)[0],400)
        self.assertEqual(self.post('/api/admin/playlists',{'action':'rename','code':a['code'],'playlist':first,'name':'Esportes'},cookie)[0],200)
        self.assertEqual(self.post('/api/admin/playlists',{'action':'remove','code':a['code'],'playlist':second},cookie)[0],200)
        _,fallback,_=self.post('/api/device/catalog/summary',{'token':token})
        self.assertEqual(fallback['version'],one['version'])
        self.assertEqual(self.post('/api/device/status',{'token':token})[1]['status'],'active')
    def test_explicit_removal_and_replacement(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        jobs=server.CATALOG_V3
        for d in (a,b):
            self.legacy_playlist(d)
            self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'test','days':30},cookie)
            self.assertEqual(self.post('/api/admin/catalog/import',{'code':d['code'],'url':'https://example.invalid/catalog'},cookie)[0],202)
            self.assertTrue(jobs.process_one())
        first=jobs.store.summary(a['code'])['version']
        other=jobs.store.summary(b['code'])['version']
        with jobs.store.connect() as db:
            db.execute("UPDATE catalog_versions SET created=1")
        self.assertEqual(jobs.store.collect_inactive(),0)
        self.assertEqual(jobs.store.summary(a['code'])['version'],first)
        self.assertEqual(jobs.store.summary(b['code'])['version'],other)
        self.post('/api/admin/provider',{'action':'add','url':'http://example.invalid'},cookie)
        provider=jobs.provider.config()['code']
        self.assertEqual(self.post('/api/device/provider/connect',{'token':a['token'],'provider':provider,'username':'u','password':'p'})[0],403)
        self.assertEqual(jobs.store.summary(a['code'])['version'],first)
        self.assertEqual(self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog'},cookie)[0],202)
        self.assertTrue(jobs.process_one())
        new=jobs.store.summary(a['code'])['version']
        self.assertNotEqual(first,new)
        with jobs.store.connect() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM catalog_versions WHERE id=?',(first,)).fetchone())
        self.assertEqual(self.post('/api/admin/playlists',{'code':a['code'],'action':'remove','playlist':a['code']},cookie)[0],200)
        self.assertTrue(jobs.primary_removed(a['code']))
        self.assertEqual(self.post('/api/device/provider/connect',{'token':a['token'],'provider':provider,'username':'u','password':'p'})[0],403)
        self.assertEqual(jobs.store.collect_inactive(),2)
        self.assertEqual(jobs.store.summary(a['code'])['count'],0)
        self.assertEqual(jobs.store.summary(b['code'])['version'],other)
        with jobs.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM shared_metadata').fetchone()[0],2)
        self.assertEqual(self.post('/api/device/status',{'token':a['token'],'catalog':True})[1]['items'],[])
        self.assertEqual(self.post('/api/device/status',{'token':a['token']})[1]['status'],'active')
    def test_refresh_selected_playlist(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        jobs=server.CATALOG_V3
        self.assertEqual(self.post('/api/device/playlists/refresh',{'token':a['token']})[0],403)
        self.legacy_playlist(a)
        self.post('/api/admin/update',{'action':'activate','code':a['code'],'name':'Refresh','days':30},cookie)
        for name,url in [('Direct','http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts'),('Local','https://example.invalid/catalog')]:
            st,job,_=self.post('/api/admin/playlists',{'action':'add','code':a['code'],'name':name,'url':url},cookie)
            self.assertEqual(st,202);self.assertTrue(jobs.process_one())
            self.assertEqual(jobs.status(job['playlist'],job['id'])['state'],'ready')
            self.assertEqual(self.post('/api/device/playlists/select',{'token':a['token'],'playlist':job['playlist']})[0],200)
            if name=='Direct':
                direct=job['playlist'];revision=jobs.direct_source(direct)[0]
                self.assertEqual(self.post('/api/device/playlists/refresh',{'token':a['token']})[:2],(200,{'state':'ready','mode':'xtream'}))
                self.assertEqual(jobs.direct_source(direct)[0],revision)
            else:
                local=job['playlist'];old=jobs.store.summary(local)['version']
                st,refresh,_=self.post('/api/device/playlists/refresh',{'token':a['token']})
                self.assertEqual(st,200);self.assertEqual(refresh['state'],'queued')
                self.assertEqual(jobs.store.summary(local)['version'],old)
                self.assertTrue(jobs.process_one())
                st,info,_=self.post('/api/device/playlists/refresh-status',{'token':a['token'],'playlist':local,'id':refresh['id']})
                self.assertEqual((st,info['state'],info['count']),(200,'ready',2))
                self.assertNotEqual(jobs.store.summary(local)['version'],old)
                self.assertEqual(jobs.direct_source(direct)[0],revision)
                with jobs.store.connect() as db:
                    row=db.execute('SELECT source FROM m3u_refresh_sources WHERE owner=?',(local,)).fetchone()
                    self.assertTrue(row['source'].startswith('enc:v1:'))
        self.assertEqual(self.post('/api/device/playlists/refresh-status',{'token':b['token'],'playlist':local,'id':refresh['id']})[0],403)
        self.assertEqual(self.post('/api/device/playlists/refresh',{'token':a['token']})[0],429)
        server.ATTEMPTS.clear()
        previous=jobs.store.summary(local)
        old_opener=jobs.opener
        @contextlib.contextmanager
        def broken(url):
            yield io.BytesIO(b'invalid catalog')
        jobs.opener=broken
        try:
            st,failed,_=self.post('/api/device/playlists/refresh',{'token':a['token']})
            self.assertEqual(st,200);self.assertTrue(jobs.process_one())
            self.assertEqual(self.post('/api/device/playlists/refresh-status',{'token':a['token'],'playlist':local,'id':failed['id']})[1]['state'],'failed')
            self.assertEqual(jobs.store.summary(local),previous)
            self.assertEqual(jobs.selected_owner(a['code']),local)
            self.assertEqual(self.post('/api/device/catalog/play',{'token':a['token'],'version':previous['version'],'seq':1})[0],200)
        finally:jobs.opener=old_opener
        self.assertEqual(self.post('/api/device/playlists/select',{'token':a['token'],'playlist':direct})[0],200)
        self.assertEqual(jobs.selected_owner(a['code']),direct)
        before=jobs.direct_source(direct)
        from unittest.mock import patch
        with patch.object(jobs.direct,'_request',side_effect=ValueError('Synthetic provider failure')):
            self.assertEqual(self.post('/api/device/playlists/refresh',{'token':a['token']})[0],400)
        self.assertEqual(jobs.direct_source(direct),before)
        self.assertEqual(jobs.selected_owner(a['code']),direct)
        for action in ('add','refresh','rename','remove'):
            self.assertEqual(self.post('/api/admin/playlists',{'token':a['token'],'code':a['code'],'action':action,'playlist':local,'url':'http://example.invalid/catalog'})[0],401)
        self.assertEqual(self.post('/api/device/provider/connect',{'token':a['token'],'provider':'any','username':'fake','password':'fake'})[0],403)


    def test_hybrid_lists(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        jobs=server.CATALOG_V3
        self.legacy_playlist(a,b)
        for d in (a,b):self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'Test','days':30},cookie)
        def add(d,name,url):
            st,j,_=self.post('/api/admin/playlists',{'action':'add','code':d['code'],'name':name,'url':url},cookie)
            self.assertEqual(st,202);self.assertTrue(jobs.process_one())
            self.assertEqual(jobs.status(j['playlist'],j['id'])['state'],'ready')
            return j['playlist']
        def xtream(user):return 'http://example.invalid/get.php?username='+user+'&password=fake&type=m3u_plus&output=mpegts'
        local=add(a,'Local','https://example.invalid/catalog')
        direct=add(a,'Direct',xtream('alice'))
        other=add(b,'Other',xtream('bob'))
        def admin_devices():
            c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                c.request('GET','/api/admin/devices',headers={'Cookie':cookie})
                response=c.getresponse()
                self.assertEqual(response.status,200)
                return {row['code']:row for row in json.loads(response.read())}
            finally:c.close()
        devices=admin_devices()
        self.assertEqual((devices[a['code']]['count'],devices[a['code']]['direct_lists'],devices[a['code']]['has_catalog']),(2,1,True))
        self.assertEqual((devices[b['code']]['count'],devices[b['code']]['direct_lists'],devices[b['code']]['has_catalog']),(0,1,True))
        self.assertEqual(jobs.store.summary(direct)['count'],0)
        self.assertEqual(jobs.store.summary(local)['count'],2)
        self.assertEqual(self.post('/api/device/playlists/select',{'token':a['token'],'playlist':direct})[0],200)
        st,info,_=self.post('/api/device/status',{'token':a['token'],'supports_xtream':True,'supports_v3':True})
        self.assertEqual((st,info['catalog_mode'],info['count']),(200,'xtream',None))
        args={'token':a['token'],'version':info['revision']}
        st,cats,_=self.post('/api/device/xtream/categories',dict(args,kind='movie'))
        self.assertEqual((st,cats[0]['id']),(200,'1'))
        st,page,_=self.post('/api/device/xtream/page',dict(args,kind='movie',category='1'))
        self.assertEqual((st,page['count'],len(page['items']),page['next']),(200,62,60,60))
        st,tail,_=self.post('/api/device/xtream/page',dict(args,kind='movie',category='1',after=60))
        self.assertEqual((st,len(tail['items']),tail['next']),(200,2,None))
        tok=page['items'][0]['token']
        self.assertEqual(self.post('/api/device/xtream/play',dict(args,item_token=tok))[1]['url'],'http://example.invalid/movie/alice/fake/1.mp4')
        other_revision=jobs.direct_source(other)[0]
        self.assertEqual(self.post('/api/device/xtream/play',{'token':b['token'],'version':other_revision,'item_token':tok})[0],400)
        st,j,_=self.post('/api/admin/playlists',{'action':'refresh','code':a['code'],'playlist':direct,'url':xtream('bad')},cookie)
        self.assertEqual(st,202);jobs.process_one()
        self.assertEqual(jobs.status(direct,j['id'])['state'],'failed')
        self.assertEqual(jobs.direct_source(direct)[0],info['revision'])
        self.assertEqual(self.post('/api/admin/playlists',{'action':'remove','code':a['code'],'playlist':direct},cookie)[0],200)
        self.assertIsNone(jobs.direct_source(direct))
        self.assertEqual(jobs.selected_owner(a['code']),local)
        self.assertEqual(jobs.store.summary(local)['count'],2)
        self.assertIsNotNone(jobs.direct_source(other))
        devices=admin_devices()
        self.assertEqual((devices[a['code']]['count'],devices[a['code']]['direct_lists'],devices[a['code']]['has_catalog']),(2,0,True))
        self.assertTrue(devices[b['code']]['has_catalog'])
    def test_direct_publish_survives_maintenance_failure(self):
        _,device,_=self.post('/api/device/register',{})
        jobs=server.CATALOG_V3
        job=jobs.enqueue(device['code'],'http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts')
        cleanup=jobs.store.collect_inactive
        calls=[]
        def fail_after_publish(**bounds):
            if jobs.direct_source(device['code']) is not None:
                calls.append('after_publish')
                raise OSError('Synthetic maintenance failure')
            self.assertGreater(bounds.get('max_batches', 0), 0)
            calls.append('bounded_preflight')
            return cleanup(**bounds)
        jobs.store.collect_inactive=fail_after_publish
        try:self.assertTrue(jobs.process_one())
        finally:jobs.store.collect_inactive=cleanup
        self.assertEqual(jobs.status(device['code'],job['id'])['state'],'ready')
        self.assertIsNotNone(jobs.direct_source(device['code']))
        self.assertEqual(calls,['bounded_preflight','after_publish'])

    def test_rankings_and_receipts(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0];jobs=server.CATALOG_V3
        for d in (a,b):
            self.legacy_playlist(d)
            self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'Test','days':30},cookie)
            st,j,_=self.post('/api/admin/playlists',{'action':'add','code':d['code'],'name':'Direct','url':'http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts'},cookie)
            self.assertEqual(st,202);jobs.process_one()
        owner=jobs.selected_owner(a['code']);revision=jobs.direct_source(owner)[0]
        args={'token':a['token'],'version':revision}
        self.assertEqual(self.post('/api/device/xtream/top',dict(args,kind='movie'))[1],[])
        page=self.post('/api/device/xtream/page',dict(args,kind='movie',category='1'))[1]
        for item in [page['items'][1],page['items'][0],page['items'][1]]:
            st,p,_=self.post('/api/device/xtream/play',dict(args,item_token=item['token'],category='1'))
            self.assertEqual(st,200);ticket=p['view_ticket']
            self.assertTrue(self.post('/api/device/xtream/view',dict(args,ticket=ticket))[1]['recorded'])
            self.assertFalse(self.post('/api/device/xtream/view',dict(args,ticket=ticket))[1]['recorded'])
        top=self.post('/api/device/xtream/top',dict(args,kind='movie'))[1]
        self.assertEqual([(x['id'],x['views']) for x in top],[('2',2),('1',1)])
        series=self.post('/api/device/xtream/page',dict(args,kind='series',category='1'))[1]['items'][0]
        ep=self.post('/api/device/xtream/episodes',dict(args,item_token=series['token']))[1][0]
        st,p,_=self.post('/api/device/xtream/play',dict(args,item_token=ep['token'],category='1'))
        self.assertEqual(st,200)
        self.assertTrue(self.post('/api/device/xtream/view',dict(args,ticket=p['view_ticket']))[1]['recorded'])
        self.assertEqual(self.post('/api/device/xtream/top',dict(args,kind='series'))[1][0]['id'],series['id'])
        other=jobs.selected_owner(b['code']);other_rev=jobs.direct_source(other)[0]
        self.assertEqual(self.post('/api/device/xtream/view',{'token':b['token'],'version':other_rev,'ticket':ticket})[0],400)
        self.assertEqual(self.post('/api/device/xtream/top',{'token':b['token'],'version':other_rev,'kind':'movie'})[1],[])
        self.assertEqual(self.post('/api/admin/playlists',{'action':'remove','code':a['code'],'playlist':owner},cookie)[0],200)
        with jobs.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM direct_views WHERE owner=?',(owner,)).fetchone()[0],0)
    def test_parallel_device_catalog_and_license_isolation(self):
        from concurrent.futures import ThreadPoolExecutor
        import time
        status,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        self.assertEqual(status,200);cookie=cookie.split(';')[0]
        jobs=server.CATALOG_V3
        devices=[]
        # 16 synthetic devices, six per active catalog mode and four blocked.
        # Provider and DB are local fixtures: no traffic to real IPTV providers.
        for n in range(16):
            status,device,_=self.post('/api/device/register',{})
            self.assertEqual(status,200)
            direct=n%2==1
            user='alice' if n%4==1 else 'bob'
            blocked=n>=12
            self.legacy_playlist(device)
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':device['code'],'name':'Load fixture '+str(n),'days':30},cookie)[0],200)
            url='http://example.invalid/get.php?username='+user+'&password=fake&type=m3u_plus&output=mpegts' if direct else 'https://example.invalid/catalog'
            status,job,_=self.post('/api/admin/playlists',{'action':'add','code':device['code'],'name':'Synthetic list','url':url},cookie)
            self.assertEqual(status,202)
            self.assertTrue(jobs.process_one())
            self.assertEqual(jobs.status(job['playlist'],job['id'])['state'],'ready')
            status,info,_=self.post('/api/device/status',{'token':device['token'],'supports_v3':True,'supports_xtream':True})
            self.assertEqual((status,info['status'],info['playlist_id']),(200,'active',job['playlist']))
            if blocked:self.assertEqual(self.post('/api/admin/update',{'action':'block','code':device['code']},cookie)[0],200)
            devices.append((device,info,direct,user,blocked))
        barrier=threading.Barrier(len(devices),timeout=15)
        def visit(entry):
            device,info,direct,user,blocked=entry
            args={'token':device['token'],'version':info['revision']}
            barrier.wait()
            status,state,_=self.post('/api/device/status',{'token':device['token'],'supports_v3':True,'supports_xtream':True})
            self.assertEqual((status,state['code'],state['status']),(200,device['code'],'blocked' if blocked else 'active'))
            mode='/api/device/xtream/' if direct else '/api/device/catalog/'
            category='1' if user=='alice' else '2'
            page_args=dict(args,kind='movie',category=category) if direct else dict(args,kind='movie')
            status,page,_=self.post(mode+'page',page_args)
            if blocked:
                self.assertEqual(status,403);self.assertNotIn('items',page)
                status,denial,_=self.post(mode+'play',dict(args,item_token='invalid') if direct else dict(args,seq=1))
                self.assertEqual(status,403);self.assertNotIn('url',denial)
                return
            self.assertEqual(status,200)
            self.assertEqual(state['playlist_id'],info['playlist_id'])
            self.assertEqual(page['version'],info['revision'])
            self.assertTrue(page['items'])
            self.assertTrue(all('url' not in item for item in page['items']))
            if direct:
                self.assertEqual((page['count'],len(page['items']),page['next']),(62,60,60))
                item=page['items'][0]
                self.assertEqual(str(item['category']),category)
                status,play,_=self.post(mode+'play',dict(args,item_token=item['token'],category=category))
                self.assertEqual((status,play['url']),(200,'http://example.invalid/movie/'+user+'/fake/1.mp4'))
            else:
                self.assertEqual(page['items'][0]['name'],'Example film')
                status,play,_=self.post(mode+'play',dict(args,seq=page['items'][0]['seq']))
                self.assertEqual((status,play['url']),(200,'https://example.invalid/movie/1.mp4'))
        with ThreadPoolExecutor(max_workers=len(devices)) as pool:
            futures=[pool.submit(visit,entry) for entry in devices]
            for future in futures:future.result(timeout=30)
        deadline=time.monotonic()+3
        while self.http.connection_stats()['active'] and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(self.http.connection_stats()['active'],0)
        self.assertEqual(self.http.body_stats()['reserved_bytes'],0)
        self.assertEqual(self.http.connection_stats()['rejected'],0)
        self.assertEqual(self.http.body_stats()['rejected'],0)
        # A fresh request must work after the concurrent burst.
        device,info,_,_,_=devices[0]
        self.assertEqual(self.post('/api/device/catalog/page',{'token':device['token'],'version':info['revision']})[0],200)

    def test_end_to_end(self):
        _,a,_=self.post('/api/device/register',{})
        _,b,_=self.post('/api/device/register',{})
        self.assertEqual(self.post('/api/device/catalog/summary',{'token':a['token']})[0],403)
        self.assertEqual(self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog'})[0],401)
        status,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        self.assertEqual(status,200);cookie=cookie.split(';')[0]
        for d in (a,b):
            self.legacy_playlist(d)
            self.assertEqual(self.post('/api/admin/update',{'action':'activate','code':d['code'],'name':'test','days':30},cookie)[0],200)
        status,j,_=self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog?password=fake'},cookie)
        self.assertEqual(status,202)
        self.assertEqual(self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/catalog'},cookie)[0],400)
        self.assertTrue(server.CATALOG_V3.process_one())
        status,job,_=self.post('/api/admin/catalog/status',{'code':a['code'],'id':j['id']},cookie)
        self.assertEqual((status,job['state'],job['count']),(200,'ready',2))
        self.assertNotIn('source',job)
        self.assertEqual(self.post('/api/admin/catalog/status',{'code':a['code'],'id':''},cookie)[1]['id'],j['id'])
        status,info,_=self.post('/api/device/status',{'token':a['token'],'catalog':False,'supports_v3':True})
        self.assertEqual((status,info['catalog_v3'],info['count']),(200,True,2))
        self.assertNotIn('items',info)
        self.assertEqual(self.post('/api/device/status',{'token':a['token'],'catalog':True})[0],409)
        status,info,_=self.post('/api/device/status',{'token':a['token'],'catalog':True,'supports_v3':True})
        self.assertEqual(status,200);self.assertNotIn('items',info)
        status,p,_=self.post('/api/device/catalog/page',{'token':a['token'],'limit':1})
        self.assertEqual(status,200);self.assertEqual(len(p['items']),1);self.assertNotIn('url',p['items'][0])
        status,q,_=self.post('/api/device/catalog/page',{'token':a['token'],'after':p['next'],'version':p['version'],'limit':1})
        self.assertEqual((status,q['items'][0]['seq']),(200,2))
        play={'version':p['version'],'seq':p['items'][0]['seq']}
        self.assertEqual(self.post('/api/device/catalog/play',dict(play,token=b['token']))[0],404)
        self.assertEqual(self.post('/api/device/catalog/play',dict(play,token=a['token']))[0],200)
        _,bad,_=self.post('/api/admin/catalog/import',{'code':a['code'],'url':'https://example.invalid/bad'},cookie)
        server.CATALOG_V3.process_one()
        self.assertEqual(self.post('/api/admin/catalog/status',{'code':a['code'],'id':bad['id']},cookie)[1]['state'],'failed')
        self.assertEqual(self.post('/api/device/catalog/summary',{'token':a['token']})[1]['version'],p['version'])
        self.post('/api/admin/update',{'action':'block','code':a['code']},cookie)
        self.assertEqual(self.post('/api/device/catalog/play',dict(play,token=a['token']))[0],403)
if __name__=='__main__':unittest.main()

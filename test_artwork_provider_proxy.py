"""Regression fixtures for catalog-issued image references."""
import io
import http.client
import threading
import unittest
from email.message import Message
from unittest.mock import MagicMock, patch

from PIL import Image
import artwork_thumbs as thumbs
import test_catalog_api as fixture
import server


def image_bytes(fmt='WEBP'):
    buf = io.BytesIO()
    Image.new('RGB', (240, 360), '#693aa7').save(buf, fmt)
    return buf.getvalue()


def response(status, *, location=None, content_type='image/webp', chunks=None):
    resp = MagicMock()
    resp.status = status
    resp.headers = Message()
    resp.headers['Content-Type'] = content_type
    if location:
        resp.headers['Location'] = location
    resp.getheader.side_effect = resp.headers.get
    resp.__enter__.return_value = resp
    resp.read1.side_effect = chunks or (b'',)
    return resp


class ProviderArtworkProxyTests(unittest.TestCase):
    def test_custom_port_relative_redirect_query_and_webp_to_jpeg(self):
        cache = thumbs.ArtworkThumbs()
        url = 'http://covers.example.org:8080/logo.webp?size=2&sig=abc'
        ticket = cache.issue(url, ('d', 'o', 'rev'))
        self.assertTrue(ticket.startswith(thumbs.PREFIX))
        self.assertNotIn('sig', ticket)
        self.assertIsNone(thumbs.static_url(url), 'browser/disk policy must remain strict')
        conn1, conn2 = MagicMock(), MagicMock()
        conn1.getresponse.return_value = response(303, location='https://cdn.example.org:8443/p.webp?key=2')
        conn2.getresponse.return_value = response(200, chunks=(image_bytes(), b''))
        for conn, port in ((conn1, 8080), (conn2, 8443)):
            conn.request.side_effect = lambda *_, port=port, conn=conn, **__: conn._create_connection(('never-used',port))
        with patch.object(thumbs, 'public_addresses', side_effect=['93.184.216.34', '1.1.1.1']) as dns, \
                patch.object(thumbs.http.client, 'HTTPConnection', return_value=conn1) as http, \
                patch.object(thumbs.http.client, 'HTTPSConnection', return_value=conn2) as tls, \
                patch.object(thumbs.socket, 'create_connection') as dial:
            status, data = cache.render_status(cache.grant(ticket.removeprefix(thumbs.PREFIX)))
        self.assertEqual(status, 200)
        with Image.open(io.BytesIO(data)) as img:
            self.assertEqual((img.format, img.size), ('JPEG', (185, 278)))
        self.assertEqual([x.args for x in dns.call_args_list],
                         [('covers.example.org', 8080), ('cdn.example.org', 8443)])
        self.assertEqual([x.args[0] for x in dial.call_args_list], [('93.184.216.34', 8080), ('1.1.1.1', 8443)])
        self.assertEqual(http.call_args.args, ('covers.example.org', 8080))
        self.assertTrue(tls.call_args.kwargs['context'].check_hostname)
        self.assertEqual(conn1.request.call_args.args, ('GET', '/logo.webp?size=2&sig=abc'))
        self.assertEqual(conn2.request.call_args.args, ('GET', '/p.webp?key=2'))
        headers = conn2.request.call_args.kwargs['headers']
        self.assertIn('image/*', headers['Accept'])
        self.assertTrue(headers['User-Agent'])
        self.assertNotIn('Authorization', headers)
        self.assertNotIn('Cookie', headers)

    def test_redirect_statuses_and_relative_location_are_supported(self):
        for status in (301,302,303,307,308):
            with self.subTest(status=status):
                conn=MagicMock()
                conn.getresponse.side_effect=[response(status,location='../poster.webp?size=2'),
                    response(200,content_type='application/octet-stream',chunks=(image_bytes(),b''))]
                url=thumbs.provider_url('https://covers.example.org:8443/a/old.webp')
                with patch.object(thumbs,'public_addresses',return_value='93.184.216.34') as dns, \
                        patch.object(thumbs.http.client,'HTTPSConnection',return_value=conn):
                    data,mime=thumbs.download(url)
                self.assertEqual(mime,'application/octet-stream')
                self.assertTrue(thumbs.resize(data,mime,(185,278)))
                self.assertEqual(conn.request.call_args.args, ('GET','/poster.webp?size=2'))
                self.assertEqual(dns.call_count,2)

    def test_simultaneous_requests_use_one_download(self):
        started,release=threading.Event(),threading.Event()
        def fetch(_url):
            started.set()
            self.assertTrue(release.wait(2))
            return image_bytes(),'image/webp'
        download=MagicMock(side_effect=fetch)
        cache=thumbs.ArtworkThumbs(fetch=download)
        path=cache.issue('https://covers.example.org/i/p.webp',('d','o','r'))
        grant=cache.grant(path.removeprefix(thumbs.PREFIX))
        results=[]
        threads=[threading.Thread(target=lambda:results.append(cache.render_status(grant))) for _ in range(2)]
        threads[0].start()
        self.assertTrue(started.wait(2))
        threads[1].start()
        release.set()
        for t in threads:t.join(2)
        self.assertEqual(len(results),2)
        self.assertEqual(results[0][0],200)
        self.assertEqual(results[0],results[1])
        download.assert_called_once()

    def test_real_origin_failure_status_and_no_old_revision_cache(self):
        now=[5]
        cache = thumbs.ArtworkThumbs(clock=lambda:now[0])
        conn = MagicMock()
        conn.getresponse.side_effect = [response(404), response(200, chunks=(image_bytes(), b'')), response(500)]
        url = 'https://covers.example.org:8443/images/c.webp'
        def get(revision):
            ticket = cache.issue(url, ('d', 'o', revision))
            return cache.render_status(cache.grant(ticket.removeprefix(thumbs.PREFIX)))
        with patch.object(thumbs, 'public_addresses', return_value='93.184.216.34'), \
                patch.object(thumbs.http.client, 'HTTPSConnection', return_value=conn):
            self.assertEqual(get('r1'), (404, None))
            self.assertEqual(get('r1'), (404, None))
            self.assertEqual(conn.getresponse.call_count,1)
            now[0]+=thumbs.FAILURE_AGE[404]+1
            self.assertEqual(get('r1')[0], 200)
            self.assertEqual(get('r2'), (502, None))

    def test_transient_artwork_retries_once_without_retrying_an_upstream_429(self):
        url = thumbs.provider_url('https://covers.example.org/image.webp')
        for status, expected in ((503,2),(429,1),(404,1)):
            with self.subTest(status=status):
                conn=MagicMock()
                conn.getresponse.side_effect=[response(status),response(200,chunks=(image_bytes(),b''))]
                with patch.object(thumbs,'public_addresses',return_value='93.184.216.34'), \
                        patch.object(thumbs.http.client,'HTTPSConnection',return_value=conn), \
                        patch.object(thumbs.time,'sleep') as delay:
                    if status==503:self.assertEqual(thumbs.download(url)[1],'image/webp')
                    else:
                        with self.assertRaises(thumbs.ArtworkFailure):thumbs.download(url)
                self.assertEqual(conn.request.call_count,expected)
                self.assertEqual(delay.call_count,expected-1)

    def test_redirect_rejected_when_next_host_resolves_nonpublic(self):
        cache = thumbs.ArtworkThumbs()
        url = 'https://covers.example.org:8443/images/logo.webp'
        ticket = cache.issue(url, ('d','o','r'))
        conn = MagicMock()
        conn.getresponse.return_value = response(308, location='https://outside.example.org:4443/poster.webp')
        with patch.object(thumbs.socket, 'getaddrinfo',
                          side_effect=[[(2,1,6,'',('93.184.216.34',8443))], [(2,1,6,'',('10.0.0.1',4443))]]), \
                patch.object(thumbs.http.client, 'HTTPSConnection', return_value=conn) as tls:
            self.assertEqual(cache.render_status(cache.grant(ticket.removeprefix(thumbs.PREFIX))), (502, None))
            tls.assert_called_once()


class ProviderArtworkHttpTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_legacy_status_prepublishes_bounded_safe_tickets_when_opted_in(self):
        _, selected, _ = self.post('/api/device/register',{})
        original={'name':'One','group':'Ação','url':'https://streams.example.org/movie/1.mp4',
                  'logo':'http://covers.example.org:8080/logo.png?signature=private'}
        contents=[dict(original,name=str(i)) for i in range(61)]
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000,playlist=? WHERE code=?',
                       (server.json.dumps(contents),selected['code']))
        params={'token':selected['token'],'catalog':True}
        self.assertEqual(self.post('/api/device/status',params)[1]['items'][0]['logo'],original['logo'])
        status,body,_=self.post('/api/device/status',{**params,'artwork_thumbs':True})
        self.assertEqual(status,200)
        self.assertEqual(body['items'][0]['url'],original['url'])
        self.assertTrue(body['items'][0]['thumb'].startswith(thumbs.PREFIX))
        self.assertNotIn('signature=private',str(body))
        self.assertNotIn('thumb',body['items'][60])

    def test_home_reads_provider_cover_with_custom_port_before_emitting_opaque_ref(self):
        _, selected, _ = self.post('/api/device/register',{})
        device=selected['code']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device,))
        playlist=b'''#EXTM3U
#EXTINF:-1 group-title="Filmes" tvg-logo="http://covers.example.org:8080/poster.webp?size=2",Provider movie
https://streams.example.org/movie/1.mp4
'''
        catalog=server.CATALOG_V3.store
        revision=catalog.import_stream(device,io.BytesIO(playlist))['version']
        status,result,_=self.post('/api/device/catalog/home',{'token':selected['token'],
            'version':revision,'kind':'movie','artwork_thumbs':True})
        self.assertEqual(status,200,result)
        item,=result['items']
        self.assertEqual(item['name'],'Provider movie')
        self.assertTrue(item['thumb'].startswith(thumbs.PREFIX))
        self.assertNotIn('covers.example.org',str(result))

    def test_catalog_ticket_returns_jpeg_or_empty_error_then_expires_on_list_switch(self):
        _, selected, _ = self.post('/api/device/register',{})
        device=selected['code']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device,))
        catalog=server.CATALOG_V3.store
        source=b'''#EXTM3U
#EXTINF:-1 group-title="Action",First film
https://streams.example.org/movie/1.mp4
'''
        catalog.import_stream(device,io.BytesIO(source))
        revision=catalog.summary(device)['version']
        url='https://cover.example.org:8443/poster.webp?signature=private'
        ticket=server.ARTWORK_THUMBS.issue(url,(device,device,revision))
        self.assertTrue(ticket.startswith(thumbs.PREFIX))
        def request():
            conn=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
            try:
                conn.request('GET',ticket)
                resp=conn.getresponse()
                return resp.status,resp.getheader('Content-Type'),resp.read()
            finally:conn.close()
        now=[server.ARTWORK_THUMBS.clock()]
        with patch.object(server.ARTWORK_THUMBS,'clock',side_effect=lambda:now[0]):
            with patch.object(server.ARTWORK_THUMBS,'fetch',side_effect=thumbs.ArtworkFailure(404)) as fetch:
                self.assertEqual(request(),(404,'text/plain',b''))
                self.assertEqual(request(),(404,'text/plain',b''))
                fetch.assert_called_once()
            now[0]+=thumbs.FAILURE_AGE[404]+1
            with patch.object(server.ARTWORK_THUMBS,'fetch',return_value=(image_bytes(),'image/webp')) as fetch:
                status,mime,data=request()
                self.assertEqual((status,mime),(200,'image/jpeg'))
                self.assertTrue(data.startswith(b'\xff\xd8\xff'))
                catalog.import_stream(device,io.BytesIO(source.replace(b'First film',b'New film')))
                self.assertNotEqual(catalog.summary(device)['version'],revision)
                self.assertEqual(request(),(404,'text/plain',b''))
                fetch.assert_called_once()

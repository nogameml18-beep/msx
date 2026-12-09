import io
import unittest
from unittest.mock import patch
import cinema_http_transport as media

class TransportTests(unittest.TestCase):
    def test_ranges(self):
        self.assertEqual(media.range_bounds('bytes=0-4095'),(0,4095))
        for v in ('bytes=0-', 'bytes=-50','bytes=0-1,3-4','bytes=9-2',
                  'bytes=0-'+str(media.MAX_RANGE), 'bytes=00-1','bytes=0-9\n'):
            with self.subTest(v=v),self.assertRaises(ValueError):
                media.range_bounds(v)

    def test_public_dns(self):
        def resolve(*ips):
            return lambda *a,**k:[(0,0,0,'',(ip,80)) for ip in ips]
        self.assertEqual(media.public_addresses('fixture.invalid',80,resolve('93.184.216.34')),'93.184.216.34')
        for ip in ('127.0.0.1','10.0.0.1','169.254.169.254','::1','fc00::1','::ffff:93.184.216.34','224.0.0.1'):
            with self.subTest(ip=ip),self.assertRaises(ValueError):
                media.public_addresses('fixture.invalid',80,resolve('93.184.216.34',ip))
        with self.assertRaises(ValueError):
            media.public_addresses('fixture.invalid',80,resolve())

    def test_exact_range_and_eof(self):
        headers={'Content-Range':'bytes 10-19/20','Content-Length':'10'}
        self.assertEqual(media.response_range(206,headers,10,29),(10,19,20))
        for status,h in ((200,headers),(302,headers),(206,{**headers,'Content-Length':'9'}),
                         (206,{**headers,'Content-Range':'bytes 11-19/20'}),
                         (206,{**headers,'Content-Encoding':'gzip'}),
                         (206,{**headers,'Transfer-Encoding':'chunked'}),
                         (206,{**headers,'Content-Range':'bytes 10-18/20'})):
            with self.subTest(status=status,h=h),self.assertRaises(ValueError):
                media.response_range(status,h,10,29)

    def test_bounded_stream_and_truncation(self):
        data=b'a'*(media.CHUNK+1)
        chunks=list(media.read_chunks(io.BytesIO(data),len(data)))
        self.assertEqual([len(c) for c in chunks],[media.CHUNK,1])
        self.assertEqual(b''.join(chunks),data)
        with self.assertRaises(ValueError):
            list(media.read_chunks(io.BytesIO(b'a'),2))
        with self.assertRaises(ValueError):
            list(media.read_chunks(io.BytesIO(b''),media.MAX_RANGE+1))

    def test_pinned_request_and_cleanup(self):
        class Reply(io.BytesIO):
            status=206
            headers={'Content-Range':'bytes 0-3/4','Content-Length':'4'}
            def getheaders(self):return list(self.headers.items())
            def getheader(self,k,default):return self.headers.get(k,default)
        with patch.object(media,'public_addresses',return_value='93.184.216.34'),patch.object(media.http.client,'HTTPConnection') as cls:
            conn=cls.return_value;conn.getresponse.return_value=Reply(b'test')
            with media.open_range('http://fixture.invalid/movie/user/secret/1.ts','bytes=0-3') as (response,bounds):
                self.assertEqual(bounds,(0,3,4))
                self.assertEqual(b''.join(media.read_chunks(response,4)),b'test')
                with patch.object(media.socket,'create_connection') as create:
                    conn._create_connection(('fixture.invalid',80),12,None)
                    create.assert_called_once_with(('93.184.216.34',80),12,None)
            cls.assert_called_once_with('fixture.invalid',80,timeout=12)
            self.assertEqual(conn.request.call_args.kwargs['headers']['Range'],'bytes=0-3')
            conn.close.assert_called_once()
        for url in ('http://fixture.invalid/movie/1.m3u8','http://fixture.invalid/movie/1xts','http://user:secret@fixture.invalid/1.ts'):
            with self.subTest(url=url),patch.object(media,'public_addresses') as resolve:
                with self.assertRaises(ValueError):
                    with media.open_range(url,'bytes=0-3'):pass
                resolve.assert_not_called()

class PilotGrantTests(unittest.TestCase):
    def setUp(self):
        self.now=100.0
        self.store=media.PilotGrants(clock=lambda:self.now)
        self.url='http://fixture.invalid/movie/user/fake/1.ts'

    def issue(self,code='a'):
        return self.store.issue(code,'hash','owner','revision',self.url)

    def test_no_url_or_token_storage_key(self):
        ticket=self.issue()
        self.assertEqual(len(ticket),43)
        self.assertNotIn(ticket,self.store.rows)
        with self.store.lease(ticket,'bytes=0-127',lambda row:row.code=='a' and row.revision=='revision') as row:
            self.assertEqual(row.url,self.url)
            self.assertNotIn(self.url,repr(row))
            with self.assertRaises(RuntimeError):
                with self.store.lease(ticket,'bytes=0-127',lambda row:True):pass
        self.assertEqual(self.store.inflight,0)

    def test_revocation_rotation_and_expiration(self):
        first=self.issue()
        with self.assertRaises(PermissionError):
            with self.store.lease(first,'bytes=0-127',lambda row:False):pass
        second=self.issue()
        with self.assertRaises(PermissionError):
            with self.store.lease(first,'bytes=0-127',lambda row:True):pass
        self.now+=media.PILOT_SECONDS
        with self.assertRaises(PermissionError):
            with self.store.lease(second,'bytes=0-127',lambda row:True):pass
        self.assertEqual(self.store.inflight,0)

    def test_budget_and_non_vod(self):
        ticket=self.issue()
        with patch.object(media,'PILOT_BYTES',128):
            with self.store.lease(ticket,'bytes=0-127',lambda row:True):pass
            with self.assertRaises(RuntimeError):
                with self.store.lease(ticket,'bytes=0-0',lambda row:True):pass
        for url in ('http://fixture.invalid/live/user/fake/1.ts',
                    'http://fixture.invalid/movie/user/fake/1.mp4',
                    'https://fixture.invalid/movie/user/fake/1.ts',
                    'http://fixture.invalid/movie/user/fake/1.m3u8'):
            with self.subTest(url=url),self.assertRaises(ValueError):
                self.store.issue('b','hash','owner','revision',url)

    def test_response_identity_pinned_and_revoked(self):
        ticket=self.issue()
        with self.store.lease(ticket,'bytes=0-127',lambda row:True) as row:
            validator=self.store.check_response(ticket,row,1024,'"source-private"')
            self.assertRegex(validator,r'^"[a-f0-9]{64}"$')
            self.assertNotIn('source-private',validator)
        with self.store.lease(ticket,'bytes=128-255',lambda row:True) as row:
            self.assertEqual(self.store.check_response(ticket,row,1024,'"source-private"'),validator)
            for total,tag in ((2048,'"source-private"'),(1024,'"changed"'),(1024,None)):
                with self.subTest(total=total,tag=tag),self.assertRaises(ValueError):
                    self.store.check_response(ticket,row,total,tag)
            replacement=self.issue()
            with self.assertRaises(PermissionError):self.store.check_response(ticket,row,1024,'"source-private"')
        self.assertEqual(self.store.identity,{})
        with self.store.lease(replacement,'bytes=0-127',lambda row:True) as row:
            self.assertIsNone(self.store.check_response(replacement,row,1024,'W/"weak"'))
            self.assertIsNotNone(self.store.check_response(replacement,row,1024,'"new"'))

    def test_global_concurrency(self):
        import contextlib
        tickets=[self.issue(str(i)) for i in range(5)]
        with contextlib.ExitStack() as stack:
            for ticket in tickets[:4]:
                stack.enter_context(self.store.lease(ticket,'bytes=0-0',lambda row:True))
            with self.assertRaises(RuntimeError):
                with self.store.lease(tickets[4],'bytes=0-0',lambda row:True):pass
        self.assertEqual(self.store.inflight,0)

if __name__=='__main__':unittest.main()

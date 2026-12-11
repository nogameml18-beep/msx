import contextlib
import io
import unittest
from unittest.mock import Mock,patch
import catalog_jobs
import cinema_http_transport as ts
import hls_http_transport as hls

class HlsTransportTests(unittest.TestCase):
    def test_rewrite_master_and_media(self):
        calls=[]
        def register(url,manifest):
            calls.append((url,manifest))
            return '/opaque/'+str(len(calls))
        master=b'#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",URI="audio/index"\n#EXT-X-STREAM-INF:BANDWIDTH=900000,AUDIO="a"\nhttp://media.example.invalid/playlist\n'
        out=hls.rewrite_manifest(master,'https://origin.example.invalid/v/master.m3u8',register)
        self.assertEqual(calls,[('https://origin.example.invalid/v/audio/index',True),('http://media.example.invalid/playlist',True)])
        self.assertNotIn(b'example.invalid',out)
        self.assertIn(b'URI="/opaque/1"',out)
        calls.clear()
        media=b'#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="key"\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:6,\n../1.ts?token=private\n#EXT-X-ENDLIST\n'
        out=hls.rewrite_manifest(media,'http://origin.example.invalid/v/media.m3u8',register)
        self.assertEqual(calls,[('http://origin.example.invalid/v/key',False),('http://origin.example.invalid/v/init.mp4',False),('http://origin.example.invalid/1.ts?token=private',False)])
        self.assertNotIn(b'private',out)
        self.assertIn(b'#EXT-X-ENDLIST',out)

    def test_invalid_manifests(self):
        for payload in (b'<html>',b'#EXTM3U\nfile:///etc/passwd',b'#EXTM3U\n#EXT-X-DEFINE:NAME="x",VALUE="a"',b'#EXTM3U\n#EXT-X-KEY:METHOD=SAMPLE-AES,URI="a",KEYFORMAT="com.example.drm"'):
            with self.subTest(payload=payload),self.assertRaises(ValueError):
                hls.rewrite_manifest(payload,'http://example.invalid/a.m3u8',lambda u,m:'/opaque')

    def test_grants_revision_rotation_and_quota(self):
        now=[1.]
        sessions=hls.HlsSessions(lambda:now[0])
        first=sessions.issue('dev','hash','owner','revision','m3u','http://example.invalid/a.m3u8')
        ticket,resource=first.split('/')[-2:]
        self.assertNotIn('example.invalid',first)
        with sessions.lease(ticket,resource,lambda r:r.revision=='revision') as (row,url,manifest):
            self.assertTrue(manifest)
            self.assertEqual(url,'http://example.invalid/a.m3u8')
            child=sessions.reference(row,ticket,'http://example.invalid/1.ts',False)
            self.assertEqual(child,sessions.reference(row,ticket,'http://example.invalid/1.ts',False))
            with patch.object(hls,'SESSION_BYTES',4):
                sessions.charge(row,4)
                with self.assertRaises(RuntimeError):sessions.charge(row,1)
        with self.assertRaises(PermissionError):
            with sessions.lease(ticket,resource,lambda r:False):pass
        second=sessions.issue('dev','hash','owner','revision','m3u','https://example.invalid/a.m3u8')
        with self.assertRaises(PermissionError):
            with sessions.lease(ticket,resource,lambda r:True):pass
        now[0]+=hls.SESSION_SECONDS
        with self.assertRaises(PermissionError):
            with sessions.lease(*second.split('/')[-2:],lambda r:True):pass

    def test_formats_and_progressive_ranges(self):
        base='http://provider.invalid/'
        for suffix,expected in [('get.php?output=mpegts',None),('live/u/p/1.ts','ts'),('channel?output=mpegts','ts'),('channel?output=hls','hls'),('a.m3u8','hls'),('a.mp4','mp4'),('a.mkv','mkv')]:
            self.assertEqual(hls.source_format(base+suffix),expected)
        reply=Mock(status=206)
        reply.getheader.side_effect=lambda key,default=None:{'Content-Range':'bytes 10-99/100','Content-Length':'90'}.get(key,default)
        self.assertEqual(hls.progressive_range(reply,'bytes=10-'),(10,99,100))
        self.assertEqual(hls.progressive_range(reply,'bytes=10-999'),(10,99,100))
        for header in ('bytes=0-','bytes=10-20','bytes=-10','bytes=10-20,30-40'):
            with self.assertRaises(ValueError):hls.progressive_range(reply,header)
        sessions=hls.HlsSessions()
        first=sessions.issue('device','hash','owner','revision','m3u',base+'a.mp4',kind='mp4')
        with sessions.lease(*first.split('/')[-2:],lambda r:True) as (row,url,manifest):
            self.assertFalse(manifest)
            self.assertTrue(first.endswith('.mp4'))
            sessions.issue('device','hash','owner','revision','m3u',base+'a.mkv',kind='mkv')
            with self.assertRaises(PermissionError):sessions.charge(row,1)
    def test_large_progressive_offsets_without_large_transfer(self):
        # A synthetic 12 GiB file: simulate a small read near its end.
        # The byte budget counts transferred bytes, not the file size or offset.
        total=12*1024**3
        start=total-65536
        payload=b'x'*65536
        class Reply(io.BytesIO):
            status=206
            def getheader(self,name,default=None):
                return {'Content-Range':f'bytes {start}-{total-1}/{total}',
                        'Content-Length':str(len(payload))}.get(name,default)
        sessions=hls.HlsSessions()
        for ext in ('mp4','mkv'):
            ticket,ident=sessions.issue('device','hash','owner','revision','m3u','http://example.invalid/a.'+ext,kind=ext).split('/')[-2:]
            with sessions.lease(ticket,ident,lambda row:True) as (row,url,manifest):
                response=Reply(payload)
                self.assertEqual(hls.progressive_range(response,f'bytes={start}-'),(start,total-1,total))
                self.assertEqual(b''.join(hls.stream_media(response,lambda n:sessions.charge(row,n),lambda:True)),payload)
                self.assertEqual(row.used,len(payload))
        self.assertEqual(sessions.used,2*len(payload))
        print('WV_LARGE_PROGRESSIVE_RANGE PASS',flush=True)
    def test_stream_reader(self):
        class Reply(io.BytesIO):
            def getheader(self,name):return '6' if name=='Content-Length' else None
        charged=[]
        self.assertEqual(b''.join(hls.stream_media(Reply(b'abcdef'),charged.append,lambda:True)),b'abcdef')
        self.assertEqual(sum(charged),6)
        with self.assertRaises(ValueError):list(hls.stream_media(Reply(b'abc'),lambda n:None,lambda:True))
    def test_progressive_failure_reasons_and_unchanged_budgets(self):
        self.assertEqual(hls.SESSION_BYTES,1024**3)
        self.assertEqual(hls.HOURLY_BYTES,2*1024**3)
        sessions=hls.HlsSessions()
        ticket,ident=sessions.issue('device','hash','owner','revision','m3u','http://example.invalid/a.mp4',kind='mp4').split('/')[-2:]
        with sessions.lease(ticket,ident,lambda row:True) as (row,url,manifest):
            with patch.object(hls,'SESSION_BYTES',4),patch.object(hls,'HOURLY_BYTES',6):
                sessions.charge(row,4)
                with self.assertRaises(hls.MediaLimit) as err:sessions.charge(row,1)
                self.assertEqual(hls.stream_failure_reason(err.exception),'SESSION_BYTE_LIMIT')
                self.assertEqual((row.used,sessions.used),(4,4))
            with patch.object(hls,'SESSION_BYTES',100),patch.object(hls,'HOURLY_BYTES',6):
                with self.assertRaises(hls.MediaLimit) as err:sessions.charge(row,3)
                self.assertEqual(hls.stream_failure_reason(err.exception),'HOURLY_BYTE_LIMIT')
        class Reply(io.BytesIO):
            def getheader(self,name):return '6' if name=='Content-Length' else None
        with self.assertRaises(hls.OriginFailure) as err:list(hls.stream_media(Reply(b'abc'),lambda n:None,lambda:True))
        self.assertEqual(hls.stream_failure_reason(err.exception),'INCOMPLETE_MEDIA')
        self.assertIsNone(hls.stream_failure_reason(BrokenPipeError('private url')))
        self.assertIsNone(hls.stream_failure_reason(ConnectionResetError('private url')))
        self.assertEqual(hls.stream_failure_reason(hls.OriginFailure('private url')),'INVALID_MEDIA_RESPONSE')
        self.assertEqual(hls.stream_failure_reason(PermissionError('private url')),'AUTHORIZATION_ENDED')
        print('WV_PROGRESSIVE_STREAM_DIAGNOSTICS PASS',flush=True)
    def test_bounded_reader(self):
        class Reply(io.BytesIO):
            def getheader(self,name):return None
        charged=[]
        self.assertEqual(b''.join(hls.bounded_read(Reply(b'abc'),3,charged.append)),b'abc')
        self.assertEqual(sum(charged),3)
        with self.assertRaises(ValueError):list(hls.bounded_read(Reply(b'abcd'),3,lambda n:None))

class RedirectTests(unittest.TestCase):
    def response(self,status,headers,body=b''):
        reply=Mock()
        reply.status=status
        reply.getheaders.return_value=list(headers.items())
        reply.getheader.side_effect=lambda k,default=None:headers.get(k,default)
        reply.length=len(body)
        reply.readline.side_effect=io.BytesIO(body).readline
        reply.read.side_effect=io.BytesIO(body).read
        return reply

    def test_catalog_http_https(self):
        first=self.response(302,{'Location':'https://provider.invalid/list.m3u'})
        second=self.response(200,{},b'#EXTM3U\n')
        with patch.object(catalog_jobs.socket,'getaddrinfo',return_value=[(0,0,0,'',('93.184.216.34',80))]),patch.object(catalog_jobs.http.client,'HTTPConnection') as http,patch.object(catalog_jobs.http.client,'HTTPSConnection') as https:
            http.return_value.getresponse.return_value=first
            https.return_value.getresponse.return_value=second
            with catalog_jobs.open_catalog('http://provider.invalid/list.m3u') as response:
                self.assertEqual(response.readline(100),b'#EXTM3U\n')
            http.return_value.close.assert_called_once()
            https.return_value.close.assert_called_once()

    def test_catalog_tls_downgrade_cross_host(self):
        for location in ('http://provider.invalid/list.m3u','https://other.invalid/list.m3u'):
            with patch.object(catalog_jobs.socket,'getaddrinfo',return_value=[(0,0,0,'',('93.184.216.34',443))]),patch.object(catalog_jobs.http.client,'HTTPSConnection') as https,patch.object(catalog_jobs.http.client,'HTTPConnection') as http:
                https.return_value.getresponse.return_value=self.response(302,{'Location':location})
                with self.assertRaises(ValueError):
                    with catalog_jobs.open_catalog('https://provider.invalid/list.m3u'):pass
                self.assertEqual(https.call_count,1)
                http.assert_not_called()

    def test_gateway_public_cdn_redirect_preserves_range(self):
        first=self.response(302,{'Location':'https://cdn.invalid/media/file.mp4?ticket=fixture'})
        second=self.response(206,{'Content-Range':'bytes 0-3/4','Content-Length':'4'},b'test')
        with patch.object(hls,'public_addresses',return_value='93.184.216.34') as dns,patch.object(hls.http.client,'HTTPConnection') as http,patch.object(hls.http.client,'HTTPSConnection') as https:
            http.return_value.getresponse.return_value=first
            https.return_value.getresponse.return_value=second
            with hls.upstream('http://provider.invalid/movie/user/password/1.mp4','bytes=0-',progressive=True) as (response,target):
                self.assertEqual(response.status,206)
                self.assertEqual(target,'https://cdn.invalid/media/file.mp4?ticket=fixture')
            self.assertEqual([call.args[0] for call in dns.call_args_list],['provider.invalid','cdn.invalid'])
            call=https.return_value.request.call_args
            self.assertEqual(call.args[1],'/media/file.mp4?ticket=fixture')
            self.assertEqual(call.kwargs['headers']['Range'],'bytes=0-')
            self.assertNotIn('Authorization',call.kwargs['headers'])
            self.assertNotIn('Cookie',call.kwargs['headers'])
    def test_gateway_redirect_security_and_origin_status(self):
        for target,reason in [('http://cdn.invalid/file.ts','TLS_DOWNGRADE'),('https://127.0.0.1/file.ts','DNS_OR_NONPUBLIC'),('https://user:password@cdn.invalid/file.ts','REDIRECT_TARGET_INVALID')]:
            with self.subTest(target=target),patch.object(hls,'public_addresses',side_effect=lambda host,port: '93.184.216.34' if host=='provider.invalid' else (_ for _ in ()).throw(ValueError('blocked'))),patch.object(hls.http.client,'HTTPSConnection') as https:
                https.return_value.getresponse.return_value=self.response(302,{'Location':target})
                with self.assertRaises(hls.OriginFailure) as err:
                    with hls.upstream('https://provider.invalid/live/u/p/1.ts'):pass
                self.assertEqual(err.exception.code,reason)
                self.assertEqual(https.call_count,1)
        with patch.object(hls,'public_addresses',return_value='93.184.216.34'),patch.object(hls.http.client,'HTTPConnection') as http:
            http.return_value.getresponse.return_value=self.response(403,{})
            with self.assertRaises(hls.OriginFailure) as err:
                with hls.upstream('http://provider.invalid/live/u/p/1.ts'):pass
            self.assertEqual((err.exception.code,err.exception.status),('UPSTREAM_STATUS',403))

    def test_ts_https_redirect_preserves_range(self):
        first=self.response(302,{'Location':'https://provider.invalid/movie/u/p/1.ts'})
        second=self.response(206,{'Content-Range':'bytes 0-3/4','Content-Length':'4'},b'test')
        with patch.object(ts,'public_addresses',return_value='93.184.216.34'),patch.object(ts.http.client,'HTTPConnection') as http,patch.object(ts.http.client,'HTTPSConnection') as https:
            http.return_value.getresponse.return_value=first
            https.return_value.getresponse.return_value=second
            with ts.open_range('http://provider.invalid/movie/u/p/1.ts','bytes=0-3') as (response,bounds):
                self.assertEqual(bounds,(0,3,4))
                self.assertEqual(b''.join(ts.read_chunks(response,4)),b'test')
            self.assertEqual(https.return_value.request.call_args.kwargs['headers']['Range'],'bytes=0-3')

    def test_ts_m3u_and_https_opt_in(self):
        grants=ts.PilotGrants()
        for mode,url in (('m3u','http://provider.invalid/vod/1.ts'),('xtream','https://provider.invalid/movie/u/p/1.ts')):
            ticket=grants.issue('device','hash','owner','revision',url,mode=mode,allow_https=True)
            with grants.lease(ticket,'bytes=0-3',lambda row:row.mode==mode) as row:
                self.assertEqual(row.url,url)
        with self.assertRaises(ValueError):grants.issue('device','hash','owner','revision','http://provider.invalid/live/u/p/1.ts',allow_https=True)

if __name__=='__main__':unittest.main()

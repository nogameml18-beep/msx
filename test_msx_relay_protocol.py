"""Native file relay protocol and safe stage diagnostics."""
from unittest.mock import patch
import unittest
import test_tv_native_vod_relay as fixture


class RelayProtocolTests(unittest.TestCase):
    setUp=fixture.NativeVodTests.setUp
    start_http=fixture.NativeVodTests.start_http
    exchange=fixture.NativeVodTests.exchange
    post=fixture.NativeVodTests.post
    native_fixture=fixture.NativeVodTests.native_fixture
    m3u_items=fixture.NativeVodTests.m3u_items
    play=fixture.NativeVodTests.play
    capability=fixture.NativeVodTests.capability

    def issued(self, resource='movie/fixture/video.mp4'):
        origin, payload, calls=self.native_fixture()
        version,rows=self.m3u_items(origin,[(resource,'UHD','Filmes')])
        return self.capability(self.play('catalog',version,seq=rows['UHD']['seq']),resource.rsplit('.',1)[-1]),payload,calls

    def test_official_preflight_head_and_range_are_logged_without_ticket(self):
        path,payload,calls=self.issued()
        with self.assertLogs('whovision',level='INFO') as log:
            headers={'Origin':'https://msx.benzac.de','Sec-Fetch-Site':'cross-site'}
            status,body,res=self.exchange('OPTIONS',path,extra={**headers,
                'Access-Control-Request-Method':'GET','Access-Control-Request-Headers':'range'})
            self.assertEqual((status,body),(204,b''))
            self.assertEqual(res['Access-Control-Allow-Origin'],headers['Origin'])
            self.assertIn('Range',res['Access-Control-Allow-Headers'])
            self.assertEqual(res['Access-Control-Max-Age'],'86400')
            self.assertFalse(calls)
            status,body,res=self.exchange('HEAD',path,extra={**headers,'Range':'bytes=10-25'})
            self.assertEqual((status,body),(206,b''))
            self.assertEqual((int(res['Content-Length']),res['Content-Range']),(16,'bytes 10-25/4096'))
            self.assertEqual(res['Content-Type'],'video/mp4')
            self.assertEqual(self.exchange('GET',path,extra={**headers,'Range':'bytes=10-25'})[:2],(206,payload[10:26]))
        printed=' '.join(log.output)
        self.assertIn('HEAD',printed)
        self.assertIn('OPTIONS',printed)
        self.assertIn('GET',printed)
        self.assertNotIn(path,printed)
        self.assertNotIn('native-fixture.invalid',printed)

    def test_provider_without_head_uses_one_byte_range_for_metadata(self):
        from contextlib import contextmanager
        import tv_media_relay
        path,payload,calls=self.issued()
        original=tv_media_relay.upstream

        @contextmanager
        def no_head(url,*args,method='GET',**kwargs):
            if method=='HEAD':
                raise tv_media_relay.OriginFailure('UPSTREAM_STATUS',405)
            with original(url,*args,method=method,**kwargs) as reply:yield reply

        with patch.object(tv_media_relay,'upstream',no_head):
            status,body,res=self.exchange('HEAD',path)
            self.assertEqual((status,body,int(res['Content-Length'])),(200,b'',len(payload)))
            self.assertEqual(calls[-1][2],'bytes=0-0')
            status,body,res=self.exchange('HEAD',path,extra={'Range':'bytes=10-25'})
            self.assertEqual((status,body,res['Content-Range']),(206,b'','bytes 10-25/4096'))
            self.assertEqual(calls[-1][2],'bytes=10-25')

    def test_cross_origin_and_bad_range_fail_with_stage_not_silence(self):
        path,_,calls=self.issued()
        with self.assertLogs('whovision',level='INFO') as log:
            self.assertEqual(self.exchange('OPTIONS',path,extra={'Origin':'https://outside.invalid',
                'Sec-Fetch-Site':'cross-site','Access-Control-Request-Method':'GET'})[0],403)
            self.assertEqual(self.exchange('GET',path,extra={'Range':'bytes=bad'})[0],416)
        self.assertFalse(calls)
        printed=' '.join(log.output)
        self.assertIn('CORS_REJECTED',printed)
        self.assertIn('RANGE_REJECTED',printed)
        self.assertNotIn(path,printed)


if __name__=='__main__':unittest.main()

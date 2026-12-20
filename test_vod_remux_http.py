"""The secure browser-facing remux package, using real FFmpeg and test video."""
import shutil
import subprocess
import unittest
from urllib.parse import urlsplit
import test_tv_native_vod_relay as fixture
from test_tv_https_relay import TV_ORIGIN


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg fixture')
class RemuxHttpTests(unittest.TestCase):
    setUp=fixture.NativeVodTests.setUp
    start_http=fixture.NativeVodTests.start_http
    exchange=fixture.NativeVodTests.exchange
    post=fixture.NativeVodTests.post
    native_fixture=fixture.NativeVodTests.native_fixture
    m3u_items=fixture.NativeVodTests.m3u_items
    play=fixture.NativeVodTests.play

    def sample(self):
        output=self.folder/'sample.mkv'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-f','lavfi','-i',
            'testsrc2=size=96x64:rate=8','-f','lavfi','-i','sine=sample_rate=48000',
            '-t','4','-threads','1','-c:v','libx264','-g','8','-pix_fmt','yuv420p','-c:a','ac3',str(output)],check=True)
        origin,_,calls=self.native_fixture(output.read_bytes())
        rev,rows=self.m3u_items(origin,[('movie/fixture/sample.mkv','Fixture 4K','Filmes')])
        result=self.play('catalog',rev,seq=rows['Fixture 4K']['seq'])
        return result['native_video_url'],calls

    def test_session_is_owned_and_ffmpeg_remux_playlists_are_served_with_range(self):
        source,calls=self.sample()
        self.addCleanup(lambda: getattr(self.http,'wv_remux',None) and self.http.wv_remux.close())
        args={'token':self.token,'native_video_url':source}
        self.assertEqual(self.post('vod/remux/probe',{**args,'token':'Q'*43})[0],403)
        self.assertEqual(self.post('vod/remux/start',{**args,'native_video_url':'http://example.invalid/movie.mkv'})[0],400)
        self.assertEqual(self.exchange('POST','/api/device/vod/remux/probe',args,
            extra={'Origin':'https://outside.invalid','Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(calls,[])
        status,probe=self.post('vod/remux/probe',args)
        self.assertEqual(status,200,probe)
        self.assertEqual((probe['video_codec'],probe['audio_codec'],probe['needs_remux']),('h264','ac3',True))
        status,ready=self.post('vod/remux/start',{**args,'offset':1})
        self.assertEqual(status,200,ready)
        self.assertEqual(ready['offset'],1)
        sid=ready['session'];playlist=urlsplit(ready['url']).path
        self.assertTrue(ready['url'].startswith(TV_ORIGIN+'/api/device/vod/remux/'+sid))
        self.assertEqual(self.exchange('GET',playlist,extra={'Origin':'https://outside.invalid',
            'Sec-Fetch-Site':'cross-site'})[0],403)
        status,body,_=self.exchange('GET',playlist)
        self.assertEqual(status,200,body)
        self.assertIn(b'init.mp4',body)
        self.assertNotIn(source.encode(),body)
        first=next(x for x in body.decode().splitlines() if x.endswith('.m4s') and not x.startswith('#'))
        asset=playlist.rsplit('/',1)[0]+'/'+first
        status,body,headers=self.exchange('GET',asset,extra={'Range':'bytes=0-11'})
        self.assertEqual((status,len(body),headers['Content-Type']),(206,12,'video/iso.segment'))
        self.assertEqual(self.exchange('HEAD',asset)[:2],(200,b''))
        self.assertEqual(self.post('vod/remux/stop',{'token':'Q'*43,'session':sid})[0],200)
        self.assertEqual(self.exchange('GET',asset)[0],200)
        self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'session':sid})[0],200)
        self.assertEqual(self.exchange('GET',asset)[0],404)

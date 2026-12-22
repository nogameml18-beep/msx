"""The secure browser-facing remux package, using real FFmpeg and test video."""
import shutil
import socket
import subprocess
import sys
import time
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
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

    def sample(self,provider_limit=None):
        output=self.folder/'sample.mkv'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-f','lavfi','-i',
            'testsrc2=size=96x64:rate=8','-f','lavfi','-i','sine=sample_rate=48000',
            '-t','4','-threads','1','-c:v','libx264','-g','8','-pix_fmt','yuv420p','-c:a','ac3',str(output)],check=True)
        origin,_,calls=self.native_fixture(output.read_bytes(),provider_limit)
        rev,rows=self.m3u_items(origin,[('movie/fixture/sample.mkv','Fixture 4K','Filmes'),
                                          ('movie/fixture/other.mkv','Other 4K','Filmes')])
        self.alt_source=self.play('catalog',rev,seq=rows['Fixture 4K']['seq'])['native_video_url']
        result=self.play('catalog',rev,seq=rows['Fixture 4K']['seq'])
        return result['native_video_url'],calls

    def test_upstream_429_is_shared_across_progressive_probe_start_and_compat(self):
        origin,_,calls=self.native_fixture()
        rev,rows=self.m3u_items(origin,[('movie/account/provider-busy.mkv','4K Busy','Filmes'),
                                      ('movie/account/alternative.mkv','Outra edição','Filmes')])
        busy=self.play('catalog',rev,seq=rows['4K Busy']['seq'])['native_video_url']
        other=self.play('catalog',rev,seq=rows['Outra edição']['seq'])['native_video_url']
        status,body,headers=self.exchange('GET',urlsplit(busy).path,extra={'Range':'bytes=0-'})
        self.assertEqual(status,429)
        self.assertIn(b'upstream_rate_limited',body)
        self.assertGreaterEqual(int(headers['Retry-After']),27)
        self.addCleanup(lambda: getattr(self.http,'wv_remux',None) and self.http.wv_remux.close())
        for action in ('provider-status','probe','start','compat'):
            with self.subTest(action=action):
                status,r=self.post('vod/remux/'+action,{'token':self.token,'native_video_url':other})
                self.assertEqual((status,r['diagnostic'],r['upstream_status']),
                                 (429,'upstream_rate_limited',429))
                self.assertGreater(r['retry_after_ms'],25000)
        self.assertEqual(self.post('vod/remux/provider-status',{'token':'Q'*43,'native_video_url':other})[0],403)
        self.assertEqual(self.exchange('GET',urlsplit(other).path)[0],429)
        self.assertEqual(len(calls),1)
        self.assertFalse(self.http.wv_remux.sessions)

    def test_probe_loopback_reports_provider_limit_without_retrying_origin(self):
        origin,_,calls=self.native_fixture()
        rev,rows=self.m3u_items(origin,[('movie/account/provider-busy.mkv','4K Busy','Filmes')])
        url=self.play('catalog',rev,seq=rows['4K Busy']['seq'])['native_video_url']
        self.addCleanup(lambda: getattr(self.http,'wv_remux',None) and self.http.wv_remux.close())
        args={'token':self.token,'native_video_url':url}
        self.assertEqual(self.post('vod/remux/provider-status',args),(200,{'state':'available'}))
        self.assertEqual(calls,[])
        status,data=self.post('vod/remux/probe',args)
        self.assertEqual((status,data.get('diagnostic'),data.get('upstream_status')),
                         (429,'upstream_rate_limited',429))
        self.assertEqual(len(calls),1)

    def test_native_hls_vod_reports_rate_limit_without_attempting_probe(self):
        origin,_,calls=self.native_fixture()
        rev,rows=self.m3u_items(origin,[('movie/account/provider-busy.m3u8','4K HDR Busy','Filmes')])
        url=self.play('catalog',rev,seq=rows['4K HDR Busy']['seq'])['native_video_url']
        self.addCleanup(lambda: getattr(self.http,'wv_remux',None) and self.http.wv_remux.close())
        args={'token':self.token,'native_video_url':url}
        self.assertEqual(self.exchange('GET',urlsplit(url).path)[0],429)
        status,result=self.post('vod/remux/provider-status',args)
        self.assertEqual((status,result['diagnostic']),(429,'upstream_rate_limited'))
        self.assertEqual(self.post('vod/remux/probe',args)[0],400)
        self.assertEqual(len(calls),1)

    def test_ffmpeg_429_stops_job_and_does_not_allocate_compat_slot_again(self):
        provider_limit=threading.Event()
        url,calls=self.sample(provider_limit)
        args={'token':self.token,'native_video_url':url}
        self.assertEqual(self.post('vod/remux/probe',args)[0],200)
        service=self.http.wv_remux
        self.addCleanup(service.close)
        provider_limit.set()
        prior=len(calls)
        status,job=self.post('vod/remux/start',args)
        self.assertEqual(status,200,job)
        started=time.monotonic()
        while time.monotonic()-started<4:
            status,result=self.post('vod/remux/status',{'token':self.token,'session':job['session']})
            self.assertEqual(status,200,result)
            if result.get('state')=='failed':break
            time.sleep(.05)
        self.assertEqual((result.get('diagnostic'),result.get('upstream_status')),
                         ('upstream_rate_limited',429))
        self.assertNotIn(job['session'],service.engine._sessions)
        with patch.object(service.engine,'start',wraps=service.engine.start) as start:
            self.assertEqual(self.post('vod/remux/compat',args)[0],429)
            start.assert_not_called()
        self.assertEqual(len(calls)-prior,1)

    def test_retry_after_uses_http_date_and_never_shortens_long_delay(self):
        from tv_media_relay import OriginFailure, retry_after_seconds
        from vod_remux_http import ProviderLimited, RelayAccess
        self.assertEqual(retry_after_seconds([
            ('Retry-After','Thu, 01 Jan 1970 00:02:30 GMT'),
            ('retry-after','33'),('Retry-After','source withheld')],now=100),50)
        self.assertEqual(retry_after_seconds([('Retry-After','-42')],now=100),0)
        gate=RelayAccess()
        key='scope'
        with patch('vod_remux_http.time.monotonic',return_value=100):
            with self.assertRaises(ProviderLimited) as why:
                with gate.provider(key,None):raise OriginFailure('UPSTREAM_STATUS',429,86400)
            self.assertEqual(why.exception.ms,86400000)
        with patch('vod_remux_http.time.monotonic',return_value=101):
            with self.assertRaises(ProviderLimited):
                with gate.provider(key,None):self.fail('provider reopened early')
        with patch('vod_remux_http.time.monotonic',return_value=86500):
            with gate.provider(key,None):pass

    def test_provider_scope_is_shared_only_for_the_same_authorized_catalogue(self):
        from vod_remux_http import RelayAccess
        first=SimpleNamespace(device='device1',owner='playlist1')
        second=SimpleNamespace(device='device2',owner='playlist1')
        unrelated=SimpleNamespace(device='device2',owner='playlist2')
        scope=RelayAccess.provider_key(first,'https://provider.invalid/first.mkv')
        self.assertEqual(scope,RelayAccess.provider_key(second,'https://provider.invalid/second.mkv'))
        self.assertNotEqual(scope,RelayAccess.provider_key(unrelated,'https://provider.invalid/second.mkv'))
        self.assertNotEqual(scope,RelayAccess.provider_key(second,'https://other.invalid/second.mkv'))

    def test_origin_gate_has_one_live_reader_across_routes(self):
        from vod_remux_http import RelayAccess
        gate=RelayAccess()
        first_entered,second_entered,release=threading.Event(),threading.Event(),threading.Event()
        def run(entered,hold=False):
            with gate.provider('same authorized scope',None):
                entered.set()
                if hold:self.assertTrue(release.wait(2))
        with ThreadPoolExecutor(max_workers=2) as pool:
            first=pool.submit(run,first_entered,True)
            self.assertTrue(first_entered.wait(1))
            second=pool.submit(run,second_entered)
            try:self.assertFalse(second_entered.wait(.12))
            finally:release.set()
            first.result(timeout=1)
            second.result(timeout=1)
        self.assertTrue(second_entered.is_set())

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
        cancelled='a'*32
        self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'attempt':cancelled})[0],200)
        status,failed=self.post('vod/remux/start',{**args,'attempt':cancelled})
        self.assertEqual((status,failed.get('diagnostic')),(409,'attempt_cancelled'))
        attempt='b'*32
        self.assertEqual(self.post('vod/remux/stop',{'token':'Q'*43,'attempt':attempt})[0],200)
        status,ready=self.post('vod/remux/start',{**args,'offset':1,'attempt':attempt})
        self.assertEqual(status,200,ready)
        self.assertEqual(ready['offset'],1)
        sid=ready['session'];playlist=urlsplit(ready['url']).path
        self.assertTrue(ready['url'].startswith(TV_ORIGIN+'/api/device/vod/remux/'+sid))
        self.assertEqual(self.exchange('GET',playlist,extra={'Origin':'https://outside.invalid',
            'Sec-Fetch-Site':'cross-site'})[0],403)
        status,body,_=self.exchange('GET',playlist)
        self.assertEqual(status,200,body)
        result={'token':self.token,'session':sid}
        self.assertEqual(self.post('vod/remux/status',result),(200,{'state':'ready'}))
        before=len(calls)
        status,repeated=self.post('vod/remux/start',{**args,'offset':1,'attempt':attempt})
        self.assertEqual((status,repeated['session'],repeated.get('state'),repeated.get('package')),
                         (200,sid,'ready','validated'))
        self.assertEqual(len(calls),before)

        self.assertEqual(self.post('vod/remux/status',{**result,'token':'Q'*43}),(200,{'state':'missing'}))
        self.assertIn(b'init.mp4',body)
        status,chunk,headers=self.exchange('GET',playlist,extra={'Range':'bytes=0-6'})
        self.assertEqual((status,chunk,headers['Content-Type']),(206,b'#EXTM3U','application/vnd.apple.mpegurl'))
        init=playlist.rsplit('/',1)[0]+'/init.mp4'
        status,chunk,headers=self.exchange('HEAD',init,extra={'Range':'bytes=0-11'})
        self.assertEqual((status,chunk,headers['Content-Type']),(206,b'','video/mp4'))
        self.assertEqual(headers['Content-Length'],'12')
        self.assertNotIn(source.encode(),body)
        first=next(x for x in body.decode().splitlines() if x.endswith('.m4s') and not x.startswith('#'))
        asset=playlist.rsplit('/',1)[0]+'/'+first
        status,body,headers=self.exchange('GET',asset,extra={'Range':'bytes=0-11'})
        self.assertEqual((status,len(body),headers['Content-Type']),(206,12,'video/iso.segment'))
        self.assertEqual(self.exchange('HEAD',asset)[:2],(200,b''))
        self.assertEqual(self.post('vod/remux/stop',{'token':'Q'*43,'session':sid})[0],200)
        self.assertEqual(self.exchange('GET',asset)[0],200)
        self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'attempt':attempt})[0],200)
        self.assertEqual(self.exchange('GET',asset)[0],404)

    def test_compat_requires_prior_authorized_play_and_uses_catalog_first(self):
        from dataclasses import replace
        source,_=self.sample()
        path=urlsplit(source).path
        args={'token':self.token,'native_video_url':source}
        self.addCleanup(lambda: getattr(self.http,'wv_remux',None) and self.http.wv_remux.close())
        self.assertEqual(self.post('vod/remux/compat',args)[0],409)
        self.assertEqual(self.post('vod/remux/compat',{**args,'token':'Q'*43})[0],403)
        self.assertEqual(self.exchange('GET',path,extra={'Range':'bytes=0-31'})[0],206)
        output=self.folder/'sample.mkv'
        origin,_,_=self.native_fixture(output.read_bytes())
        revision,rows=self.m3u_items(origin,[('movie/fixture/sample.mkv','Fixture 4K','Filmes'),
                                             ('movie/fixture/fhd.mkv','Fixture Full HD','Filmes')])
        source=self.play('catalog',revision,seq=rows['Fixture 4K']['seq'])['native_video_url']
        self.assertEqual(self.exchange('GET',urlsplit(source).path,extra={'Range':'bytes=0-31'})[0],206)
        engine=self.http.wv_remux.engine
        probe=engine.probe
        with patch.object(engine,'probe',side_effect=lambda *a,**kw:replace(probe(*a,**kw),width=3824,height=1584)), \
             patch.object(engine,'start') as start:
            status,result=self.post('vod/remux/compat',{**args,'native_video_url':source})
            self.assertEqual(status,200,result)
            self.assertEqual(result['quality'],'Full HD')
            self.assertIn('/api/device/tv-media/native/',result['alternative_url'])
            self.assertNotIn('/movie/fixture/',result['alternative_url'])
            start.assert_not_called()

    def test_catalog_alias_never_reissues_original_under_a_new_ticket(self):
        from dataclasses import replace
        self.sample()
        origin,_,_=self.native_fixture((self.folder/'sample.mkv').read_bytes())
        revision,rows=self.m3u_items(origin,[('movie/fixture/sample.mkv','Fixture 4K','Filmes'),
                                             ('movie/fixture/alias.mkv','Fixture Full HD','Filmes'),
                                             ('movie/fixture/hd.mkv','Fixture HD','Filmes')])
        original=rows['Fixture 4K']['seq']
        alias=rows['Fixture Full HD']['seq']
        source=self.play('catalog',revision,seq=original)['native_video_url']
        self.assertEqual(self.post("vod/remux/probe",{"token":self.token,"native_video_url":source})[0],200)
        self.assertEqual(self.exchange('GET',urlsplit(source).path,extra={'Range':'bytes=0-31'})[0],206)
        self.addCleanup(self.http.wv_remux.close)
        engine=self.http.wv_remux.engine
        probe=engine.probe
        store=self.jobs.store
        playback=store.playback_url
        with patch.object(engine,'probe',side_effect=lambda *a,**kw:replace(probe(*a,**kw),width=3824,height=1584)), \
             patch.object(store,'playback_url',side_effect=lambda owner,version,seq:playback(owner,version,original if seq==alias else seq)), \
             patch.object(engine,'start') as start:
            status,result=self.post('vod/remux/compat',{'token':self.token,'native_video_url':source})
            self.assertEqual(status,200,result)
            self.assertEqual(result.get('quality'),'HD')
            self.assertNotEqual(result['alternative_url'],source)
            start.assert_not_called()

    def test_startup_timeout_stops_ffmpeg_but_leaves_original_range_available(self):
        source,_=self.sample()
        args={'token':self.token,'native_video_url':source}
        self.assertEqual(self.post('vod/remux/probe',args)[0],200)
        service=self.http.wv_remux
        self.addCleanup(service.close)
        service.engine.startup_timeout=.25
        tool=self.folder/'fake_ffmpeg'
        tool.write_text(f'#!{sys.executable}\nimport time; time.sleep(20)\n')
        tool.chmod(0o700)
        service.engine.ffmpeg=str(tool)
        status,opened=self.post('vod/remux/start',{**args,'attempt':'c'*32})
        self.assertEqual(status,200,opened)
        session=opened['session']
        original_record=service.engine._sessions[session]
        started=time.monotonic()
        while time.monotonic()-started<2:
            status,report=self.post('vod/remux/status',{'token':self.token,'session':session})
            self.assertEqual(status,200)
            if report['state']=='failed':break
            time.sleep(.03)
        self.assertEqual(report,{'state':'failed','diagnostic':'remux_startup_timeout'})
        self.assertIsNotNone(original_record.process.poll())
        self.assertFalse(original_record.path.exists())
        status,body,headers=self.exchange('GET',urlsplit(opened['url']).path)
        self.assertEqual((status,body,headers['X-WV-Remux-Diagnostic']),(502,b'','remux_startup_timeout'))
        status,body,headers=self.exchange('GET',urlsplit(source).path,extra={'Range':'bytes=0-11'})
        self.assertEqual((status,len(body)),(206,12))
        self.assertIn('bytes 0-11/',headers['Content-Range'])


    def test_compat_startup_timeout_holds_slot_even_after_stop_without_blocking_original(self):
        from dataclasses import replace
        source,calls=self.sample()
        args={'token':self.token,'native_video_url':source}
        self.assertEqual(self.exchange('GET',urlsplit(source).path,extra={'Range':'bytes=0-11'})[0],206)
        self.assertEqual(self.post('vod/remux/probe',args)[0],200)
        service=self.http.wv_remux
        self.addCleanup(service.close)
        engine=service.engine
        probe=engine.probe
        engine.startup_timeout=.25
        tool=self.folder/'slow_ffmpeg'
        tool.write_text(f'#!{sys.executable}\nimport time; time.sleep(20)\n')
        tool.chmod(0o700)
        engine.ffmpeg=str(tool)
        with patch.object(engine,'probe',side_effect=lambda *a,**kw:replace(probe(*a,**kw),width=3824,height=1584)):
            status,job=self.post('vod/remux/compat',args)
        self.assertEqual(status,200,job)
        sid=job['session']
        until=time.monotonic()+3
        while time.monotonic()<until:
            result=self.post('vod/remux/status',{'token':self.token,'session':sid})[1]
            if result.get('state')=='failed':break
            time.sleep(.03)
        self.assertEqual(result['diagnostic'],'remux_startup_timeout')
        self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'session':sid})[0],200)
        before=len(calls)
        with patch.object(engine,'probe',wraps=probe) as reprobe, patch.object(engine,'start',wraps=engine.start) as restart:
            status,report=self.post('vod/remux/compat',{**args,'native_video_url':self.alt_source})
            self.assertEqual((status,report.get('diagnostic')),(429,'compat_start_cooldown'))
            self.assertGreater(report['retry_after_ms'],0)
            self.assertNotIn('upstream_status',report)
            reprobe.assert_not_called()
            restart.assert_not_called()
        self.assertEqual(len(calls),before)
        self.assertEqual(self.exchange('GET',urlsplit(source).path,extra={'Range':'bytes=0-11'})[0],206)

    def test_busy_authenticated_input_does_not_allocate_compat_slot(self):
        from dataclasses import replace
        source,calls=self.sample()
        args={'token':self.token,'native_video_url':source}
        self.assertEqual(self.exchange('GET',urlsplit(source).path,extra={'Range':'bytes=0-11'})[0],206)
        self.assertEqual(self.post('vod/remux/probe',args)[0],200)
        service=self.http.wv_remux
        self.addCleanup(service.close)
        probe=service.engine.probe
        with patch.object(service.access,'provider_key',return_value='held'),service.access.provider('held',None):
            with patch.object(service.engine,'probe',side_effect=lambda *a,**kw:replace(probe(*a,**kw),width=3824,height=1584)), \
                 patch.object(service.engine,'start',wraps=service.engine.start) as spawn:
                before=len(calls)
                status,report=self.post('vod/remux/compat',args)
                self.assertEqual((status,report.get('diagnostic')),(503,'compat_input_busy'))
                self.assertEqual(report['retry_after_ms'],1000)
                self.assertEqual(len(calls),before)
                spawn.assert_not_called()

    def test_late_probe_reuses_ready_package_during_provider_cooldown(self):
        from tv_media_relay import OriginFailure
        source,calls=self.sample()
        args={'token':self.token,'native_video_url':source}
        self.assertEqual(self.post('vod/remux/probe',args)[0],200)
        service=self.http.wv_remux
        self.addCleanup(service.close)
        status,job=self.post('vod/remux/start',args)
        self.assertEqual(status,200,job)
        path=urlsplit(job['url']).path
        self.assertEqual(self.exchange('GET',path)[0],200)
        sid=job['session']
        self.assertEqual(self.exchange('GET',urlsplit(source).path,
                                      extra={'X-WV-Remux-Job':sid})[0],403)
        record=service.sessions[sid]
        with service.access.condition:
            service.access._rate_limited(record.provider, OriginFailure('UPSTREAM_STATUS',429,4))
        before=len(calls)
        with patch.object(service.engine,'probe',side_effect=AssertionError('late probe contacted origin')):
            self.assertEqual(self.post('vod/remux/probe',args)[0],200)
        self.assertEqual(self.post('vod/remux/status',{'token':self.token,'session':sid})[1]['state'],'ready')
        self.assertEqual(self.exchange('GET',path)[0],200)
        self.assertEqual(len(calls),before)

    def test_parallel_starts_share_session_and_original_waits_without_connecting(self):
        source,calls=self.sample()
        self.assertNotEqual(source,self.alt_source)
        args={'token':self.token,'native_video_url':source}
        self.assertEqual(self.post('vod/remux/probe',args)[0],200)
        service=self.http.wv_remux
        self.addCleanup(service.close)
        tool=self.folder/'slow_ffmpeg'
        tool.write_text(f'#!{sys.executable}\nimport time; time.sleep(20)\n')
        tool.chmod(0o700)
        service.engine.ffmpeg=str(tool)
        inside=threading.Barrier(3)
        finish=threading.Event()
        real_probe=service.engine.probe
        def probe(*argv,**kwargs):
            inside.wait(timeout=3)
            if not finish.wait(5):raise AssertionError("test wait timed out")
            return real_probe(*argv,**kwargs)
        with patch.object(service.engine,'probe',side_effect=probe), ThreadPoolExecutor(max_workers=2) as pool:
            request1=pool.submit(self.post,'vod/remux/start',{**args,'attempt':'d'*32})
            request2=pool.submit(self.post,'vod/remux/start',
                                 {**args,'attempt':'e'*32,'native_video_url':self.alt_source})
            inside.wait(timeout=3)
            try:
                seen=len(calls)
                self.assertEqual(self.exchange('HEAD',urlsplit(source).path)[0],503)
                self.assertEqual(self.exchange('GET',urlsplit(self.alt_source).path,
                                               extra={'Range':'bytes=0-11'})[0],503)
                self.assertEqual(len(calls),seen)
            finally:finish.set()
            status,first=request1.result(timeout=5)
            self.assertEqual(status,200,first)
            self.assertEqual(request2.result(timeout=5),(200,first))
        sid=first['session']
        self.assertEqual(set(service.engine._sessions),{sid})
        self.assertEqual(self.exchange('GET',urlsplit(self.alt_source).path,
                                       extra={'Range':'bytes=0-11'})[0],503)
        self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'attempt':'d'*32})[0],200)
        self.assertEqual(self.post('vod/remux/status',{'token':self.token,'session':sid})[1]['state'],'starting')
        status,seek=self.post('vod/remux/start',{**args,'offset':1,'attempt':'f'*32})
        self.assertEqual(status,200,seek)
        self.assertNotEqual(seek['session'],sid)
        self.assertEqual(set(service.engine._sessions),{seek['session']})
        self.assertEqual(self.post('vod/remux/stop',{'token':self.token,'session':seek['session']})[0],200)
        self.assertEqual(self.exchange('GET',urlsplit(self.alt_source).path,
                                       extra={'Range':'bytes=0-11'})[0],206)


    def test_owned_start_waits_for_stale_reader_without_opening_second_upstream(self):
        from vod_remux_http import RemuxHttp
        service=RemuxHttp(55443)
        self.addCleanup(service.close)
        row=SimpleNamespace(device='fixture',owner='owner',revision='revision',tokenhash='ticket-owner')
        upstream='http://fixture.invalid/studio.mp4'
        source=service.source_key(row,upstream)
        first_peer,first=socket.socketpair()
        next_peer,next_conn=socket.socketpair()
        for sock in (first_peer,first,next_peer,next_conn):self.addCleanup(sock.close)
        acquired=threading.Event()
        with service.prepare(source,row.tokenhash,0,None,'compat'):
            with patch.object(service,'input_wait_seconds',.12,create=True),patch.object(
                    service,'startup_input_wait_seconds',.5,create=True):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    def pending():
                        with service.internal_input(row,upstream,next_conn) as entry:
                            if entry is not None:acquired.set()
                    with service.internal_input(row,upstream,first) as old:
                        self.assertIsNotNone(old)
                        waiter=pool.submit(pending)
                        time.sleep(.23)
                        self.assertIs(service.inputs[source],old)
                        self.assertFalse(acquired.is_set())
                    waiter.result(timeout=1)
                    self.assertTrue(acquired.is_set())

    def test_startup_grace_does_not_apply_to_another_owner(self):
        from vod_remux_http import RemuxHttp
        service=RemuxHttp(55443)
        self.addCleanup(service.close)
        row=SimpleNamespace(device='fixture',owner='owner',revision='revision',tokenhash='ticket-owner')
        upstream='http://fixture.invalid/studio.mp4'
        source=service.source_key(row,upstream)
        peer,held=socket.socketpair()
        standby,waiter=socket.socketpair()
        for sock in (peer,held,standby,waiter):self.addCleanup(sock.close)
        with patch.object(service,'input_wait_seconds',.05),patch.object(service,'startup_input_wait_seconds',2.0):
            with service.prepare(source,'different-owner',0,None,'compat'),service.internal_input(row,upstream,held):
                begin=time.monotonic()
                with service.internal_input(row,upstream,waiter) as denied:
                    self.assertIsNone(denied)
                self.assertLess(time.monotonic()-begin,.8)

    def test_abandoned_waiter_never_admits_origin_even_after_holder_leaves(self):
        from vod_remux_http import RemuxHttp
        service=RemuxHttp(55443)
        self.addCleanup(service.close)
        row=SimpleNamespace(device='fixture',owner='owner',revision='revision',tokenhash='ticket-owner')
        upstream='http://fixture.invalid/studio.mp4'
        peer,held=socket.socketpair()
        departed,waiter=socket.socketpair()
        for sock in (peer,held,departed,waiter):self.addCleanup(sock.close)
        departed.close()
        with service.internal_input(row,upstream,held):
            with self.assertRaises(ConnectionAbortedError):
                with service.internal_input(row,upstream,waiter):
                    self.fail('disconnected FFmpeg request was admitted')

    def test_loopback_releases_abandoned_probe_before_second_upstream(self):
        source,_=self.sample()
        args={'token':self.token,'native_video_url':source}
        self.assertEqual(self.post('vod/remux/probe',args)[0],200)
        service=self.http.wv_remux
        self.addCleanup(service.close)
        row=SimpleNamespace(device='fixture',owner='fixture',revision='revision',tokenhash='owner')
        upstream='http://fixture.invalid/video.mkv'
        ready=threading.Event()

        def matched_pair():
            with socket.create_server(('127.0.0.1',0)) as listener:
                peer=socket.create_connection(listener.getsockname(),timeout=2)
                self.addCleanup(peer.close)
                connection,_=listener.accept()
                connection.settimeout(2)
                self.addCleanup(connection.close)
                return peer,connection

        child_first,relay_first=matched_pair()
        _,relay_second=matched_pair()
        _,provider=matched_pair()  # no response bytes until reader is cancelled
        def read_probe():
            with service.internal_input(row,upstream,relay_first) as entry:
                self.assertIsNotNone(entry)
                entry.track(provider)
                ready.set()
                self.assertEqual(provider.recv(1),b'')  # interrupted blocked upstream read
        with ThreadPoolExecutor(max_workers=1) as pool:
            old=pool.submit(read_probe)
            self.assertTrue(ready.wait(2))
            child_first.close()
            with service.internal_input(row,upstream,relay_second) as entry:
                self.assertIsNotNone(entry)
                old.result(timeout=1)


    def test_preparation_cancels_stale_progressive_reader_and_waits_for_release(self):
        from vod_remux_http import RelayAccess, RemuxHttp
        import socket
        row=SimpleNamespace(device='fixture',owner='fixture',revision='revision',tokenhash='owner')
        upstream='http://fixture.invalid/title.mkv'
        access=RelayAccess()
        service=RemuxHttp(55443,access=access)
        self.addCleanup(service.close)
        server=SimpleNamespace(wv_remux=service)
        browser,server_port=socket.socketpair()
        provider,upstream_port=socket.socketpair()
        child,internal_port=socket.socketpair()
        for sock in (browser,server_port,provider,upstream_port,child,internal_port):
            self.addCleanup(sock.close)
            sock.settimeout(3)
        ready=threading.Event()
        def stale():
            with access.allow(server,row,upstream,server_port) as lease:
                self.assertIsNotNone(lease)
                lease.track(upstream_port);ready.set()
                self.assertEqual(provider.recv(1),b'')
                time.sleep(.9)
        with ThreadPoolExecutor(max_workers=1) as pool:
            reader=pool.submit(stale)
            self.assertTrue(ready.wait(2))
            source=service.source_key(row,upstream)
            with service.prepare(source,'owner',0,None,'probe'):
                with service.internal_input(row,upstream,internal_port) as replacement:
                    self.assertIsNotNone(replacement)
                    self.assertEqual(browser.recv(1),b'')
                    self.assertEqual(access.original[source],0)
            reader.result(timeout=2)

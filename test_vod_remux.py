"""Exercise the decoupled FFmpeg engine with generated, loopback-only VOD."""
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from vod_remux import MediaInfo, RemuxEngine, RemuxError, _media_info


MOVIE = '/api/device/tv-media/native/' + 'A' * 43 + '/' + 'b' * 32 + '.mkv'
SECRET = 's3cReT-url-safe-header' * 2


class RemuxPolicyTests(unittest.TestCase):
    def test_compat_startup_expires_on_no_progress_and_has_a_hard_cap(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        engine=RemuxEngine('http://127.0.0.1:55321',startup_timeout=10)
        self.addCleanup(engine.close)
        with tempfile.TemporaryDirectory() as path:
            row=SimpleNamespace(opened=100,last_progress=100,compat_device='device',
                                output_bytes=0,output_segments=0,path=Path(path))
            step=Path(path)/'seg-000000.ts.tmp'
            step.write_bytes(b'first bytes')
            with patch('vod_remux.time.monotonic',return_value=109):
                self.assertFalse(engine._startup_expired(row))
            with patch('vod_remux.time.monotonic',return_value=116):
                self.assertFalse(engine._startup_expired(row))
            with patch('vod_remux.time.monotonic',return_value=119):
                self.assertTrue(engine._startup_expired(row))
            step.write_bytes(b'new bytes that exceed the previous high water mark')
            with patch('vod_remux.time.monotonic',return_value=145):
                self.assertTrue(engine._startup_expired(row))

    def test_only_owned_compatibility_input_can_extend_startup_without_escaping_hard_limit(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        engine=RemuxEngine('http://127.0.0.1:55321',startup_timeout=10)
        with tempfile.TemporaryDirectory() as path:
            sid='s'*32
            job=SimpleNamespace(owner='owner',opened=100,last_progress=100,compat_device='device',
                                ready=False,input_bytes=0,output_bytes=0,output_segments=0,path=Path(path))
            engine._sessions[sid]=job
            try:
                with patch('vod_remux.time.monotonic',return_value=108):
                    engine.confirm_input(sid,'other',700)
                    self.assertEqual(job.input_bytes,0)
                    engine.confirm_input(sid,'owner',500)
                self.assertEqual(engine.progress(sid,owner='owner')['input_bytes'],500)
                with patch('vod_remux.time.monotonic',return_value=112):
                    self.assertFalse(engine._startup_expired(job))
                with patch('vod_remux.time.monotonic',return_value=119):
                    self.assertTrue(engine._startup_expired(job))
                with patch('vod_remux.time.monotonic',return_value=145):
                    engine.confirm_input(sid,'owner',500)
                    self.assertTrue(engine._startup_expired(job))
                job.ready=True
                engine.confirm_input(sid,'owner',1000)
                self.assertEqual(job.input_bytes,1000)
            finally:
                engine._sessions.pop(sid)
                engine.close()

    def test_url_must_be_an_exact_ticket_on_owned_loopback_origin(self):
        engine = RemuxEngine('http://127.0.0.1:55321')
        self.addCleanup(engine.close)
        for url in ('https://other.invalid' + MOVIE, 'http://127.0.0.2:55321' + MOVIE,
                    'http://127.0.0.1:55322' + MOVIE, 'http://u@127.0.0.1:55321' + MOVIE,
                    'http://127.0.0.1:55321/catalog.m3u', 'http://127.0.0.1:55321' + MOVIE + '?q=1',
                    'http://127.0.0.1:55321' + MOVIE + '#section'):
            with self.subTest(url=url), self.assertRaises(RemuxError) as denied:
                engine.probe(url)
            self.assertEqual(denied.exception.code, 'invalid_input')
        with self.assertRaises(ValueError):
            RemuxEngine('http://localhost:55321')


    def test_manifest_with_empty_first_segment_is_not_ready_and_cleans_process(self):
        with tempfile.TemporaryDirectory() as work:
            tool = Path(work)/'fake_ffmpeg'
            tool.write_text(f'#!{sys.executable}\n'+"""
from pathlib import Path
import time
Path('index.m3u8').write_bytes(b'#EXTM3U\\n#EXT-X-MAP:URI="init.mp4"\\n#EXTINF:3,\\nseg-000000.m4s\\n')
Path('init.mp4').write_bytes(b'init')
Path('seg-000000.m4s').touch()
time.sleep(20)
""")
            tool.chmod(0o700)
            engine = RemuxEngine('http://127.0.0.1:55321',ffmpeg=str(tool),startup_timeout=3,max_sessions=1)
            self.addCleanup(engine.close)
            sid=engine.start(engine.origin+MOVIE,MediaInfo('h264','ac3','matroska',12),owner='one')
            record=engine._sessions[sid]
            now=time.monotonic()
            while time.monotonic()-now<2:
                if (record.path/'seg-000000.m4s').exists(): break
                time.sleep(.01)
            self.assertEqual(engine.result(sid,owner='one'),('starting',None))
            self.assertIsNone(engine.open(sid,'index.m3u8',owner='one'))
            record.opened-=engine.startup_timeout
            while time.monotonic()-now<2 and engine.status(sid,owner='one')!='failed':
                time.sleep(.02)
            self.assertEqual(engine.result(sid,owner='one'),('failed','first_segment_empty'))
            self.assertEqual(engine.result(sid,owner='other'),('missing',None))
            self.assertIsNotNone(record.process.poll())
            self.assertFalse(record.path.exists())
            self.assertNotIn(sid,engine._sessions)
            self.assertTrue(engine.stop(sid,owner='one'))
            self.assertEqual(engine.result(sid,owner='one'),('missing',None))

    def test_compat_hls_package_rejects_mismatched_or_truncated_transport(self):
        from types import SimpleNamespace
        engine=RemuxEngine('http://127.0.0.1:55321')
        self.addCleanup(engine.close)
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)
            row=SimpleNamespace(path=path,legacy_transport=True,compat_device='device')
            manifest=path/'index.m3u8'
            segment=path/'seg-000000.ts'
            prefix=b'#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n'
            manifest.write_bytes(prefix+b'seg-000000.m4s\n')
            (path/'seg-000000.m4s').write_bytes(b'not a TS segment')
            self.assertEqual(engine._initial_package(row),'manifest_invalid')
            manifest.write_bytes(prefix+b'seg-000000.ts\n')
            segment.write_bytes(b'\x47'+bytes(187)+b'\x47')
            self.assertEqual(engine._initial_package(row),'first_segment_invalid')
            segment.write_bytes((b'\x47'+bytes(187))*4)
            self.assertIsNone(engine._initial_package(row))

    def test_compat_sigkill_is_reported_without_assuming_oom(self):
        with tempfile.TemporaryDirectory() as work:
            tool=Path(work)/'fake_ffmpeg'
            tool.write_text(f'#!{sys.executable}\nimport os,signal;os.kill(os.getpid(),signal.SIGKILL)\n')
            tool.chmod(0o700)
            engine=RemuxEngine('http://127.0.0.1:55321',ffmpeg=str(tool))
            self.addCleanup(engine.close)
            log=io.StringIO()
            with contextlib.redirect_stdout(log):
                sid=engine.start(engine.origin+MOVIE,MediaInfo('hevc','aac','matroska',12,width=3840,height=2160),
                                 owner='one',compat=True,device='fixture')
                until=time.monotonic()+2
                while time.monotonic()<until and engine.result(sid,owner='one')[0]!='failed':
                    time.sleep(.02)
            self.assertEqual(engine.result(sid,owner='one'),('failed','ffmpeg_killed'))
            report=next(json.loads(line.split(' remux ',1)[1]) for line in log.getvalue().splitlines()
                        if '"state":"failed"' in line)
            self.assertEqual((report['exit_code'],report['stderr_summary'],report['layer']),
                             (-9,'process_sigkill','3_server_h264_compat'))

    def test_process_failure_diagnostic_never_logs_raw_ffmpeg_input(self):
        with tempfile.TemporaryDirectory() as work:
            tool=Path(work)/'fake_ffmpeg'
            tool.write_text(f'#!{sys.executable}\n'+"""
import sys
sys.stderr.write('codec not currently supported in container: https://private.test/token123/video.mkv')
sys.exit(1)
""")
            tool.chmod(0o700)
            engine=RemuxEngine('http://127.0.0.1:55321',ffmpeg=str(tool))
            self.addCleanup(engine.close)
            log=io.StringIO()
            with contextlib.redirect_stdout(log):
                sid=engine.start(engine.origin+MOVIE,MediaInfo('hevc','aac','matroska',12),owner='one')
                until=time.monotonic()+2
                while time.monotonic()<until and engine.status(sid,owner='one')!='failed':
                    time.sleep(.02)
            self.assertEqual(engine.result(sid,owner='one'),('failed','container_unsupported'))
            self.assertIn('"diagnostic":"container_unsupported"',log.getvalue())
            report = json.loads(log.getvalue().split(' remux ',1)[1])
            self.assertEqual((report['vcodec'],report['acodec'],report['container']),('hevc','aac','matroska'))
            self.assertEqual((report['exit_code'],report['bytes'],report['segments']),(1,0,0))
            self.assertEqual(report['stderr_summary'],'container_unsupported')
            self.assertGreaterEqual(report['elapsed_ms'],0)
            self.assertNotIn('private.test',log.getvalue())
            self.assertNotIn('token123',log.getvalue())
            self.assertNotIn(sid,log.getvalue())

    def test_dolby_vision_requires_observed_compatible_base_layer(self):
        def probe(profile, compat, base=1):
            return _media_info({'streams':[{'codec_type':'video','codec_name':'hevc',
              'side_data_list':[{'side_data_type':'DOVI configuration record','dv_profile':profile,
                                 'dv_bl_signal_compatibility_id':compat,'bl_present_flag':base}]}]})
        dv=probe(5,0)
        self.assertEqual((dv.dolby_vision_profile,dv.dolby_vision_compatibility_id),(5,0))
        self.assertTrue(dv.dolby_vision_requires_decoder)
        self.assertTrue(probe(8,1,0).dolby_vision_requires_decoder)
        self.assertFalse(probe(8,1).dolby_vision_requires_decoder)
        engine=RemuxEngine('http://127.0.0.1:55321')
        self.addCleanup(engine.close)
        with self.assertRaises(RemuxError) as error:
            engine.start(engine.origin+MOVIE,dv)
        self.assertEqual(error.exception.code,'dolby_vision_requires_decoder')

    def test_concurrent_probe_success_and_failure_share_one_process(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as work:
            tool = Path(work)/'fake_ffprobe'
            count = Path(work)/'invocations'
            engine = RemuxEngine('http://127.0.0.1:55321',ffprobe=str(tool),
                                 probe_timeout=1,probe_cache_size=0)
            self.addCleanup(engine.close)
            for fail in (False, True):
                with self.subTest(fail=fail):
                    count.unlink(missing_ok=True)
                    body = ('import sys; sys.stderr.write("HTTP error 503 https://secret.test/private"); sys.exit(1)'
                            if fail else "print(" + repr(json.dumps({"streams":[{"codec_type":"video","codec_name":"hevc"}]})) + ")")
                    tool.write_text(f'#!{sys.executable}\nimport time\n'
                                    f'with open({str(count)!r}, "a") as out: out.write("1")\n'
                                    'time.sleep(.3)\n'+body+'\n')
                    tool.chmod(0o700)
                    barrier = threading.Barrier(6)

                    def caller(i):
                        barrier.wait(timeout=2)
                        try:
                            url = engine.origin+MOVIE.replace('A'*43, str(i)*43)
                            return engine.probe(url,cache_key='same movie').video_codec
                        except RemuxError as error:
                            return error.code

                    capture = io.StringIO()
                    with contextlib.redirect_stdout(capture), ThreadPoolExecutor(max_workers=6) as pool:
                        self.assertEqual(list(pool.map(caller,range(6))), ['probe_failed' if fail else 'hevc']*6)
                    self.assertEqual(count.read_text(), '1')
                    rows = [json.loads(line.split(' remux ',1)[1]) for line in capture.getvalue().splitlines()]
                    terminal = [row for row in rows if row['state'] != 'shared']
                    self.assertEqual(len(terminal), 1)
                    self.assertEqual(terminal[0]['exit_code'], 1 if fail else 0)
                    self.assertEqual(terminal[0]['stderr_summary'], 'input_http_rejected' if fail else 'none')
                    self.assertNotIn('secret.test', capture.getvalue())

    def test_probe_deadline_and_output_limit(self):
        with tempfile.TemporaryDirectory() as work:
            tool = Path(work)/'fake_ffprobe'
            for source, budget, error in (
                ('import time; time.sleep(5)', .2, 'probe_timeout'),
                ('import sys; sys.stdout.buffer.write(bytes(3*1024*1024))', 2, 'probe_failed'),
            ):
                with self.subTest(error=error):
                    tool.write_text(f'#!{sys.executable}\n{source}\n')
                    tool.chmod(0o700)
                    engine = RemuxEngine('http://127.0.0.1:55321',ffprobe=str(tool),probe_timeout=budget)
                    began = time.monotonic()
                    try:
                        with self.assertRaises(RemuxError) as failed:
                            engine.probe(engine.origin+MOVIE)
                        self.assertEqual(failed.exception.code,error)
                        self.assertLess(time.monotonic()-began,budget+1)
                    finally:
                        engine.close()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg/FFprobe required')
class RemuxIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.files.cleanup)
        movie = Path(cls.files.name)/'synthetic.mkv'
        # A tiny locally generated stream: capture codecs on both ends, without user media.
        subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error',
                        '-f','lavfi','-i','testsrc2=size=96x64:rate=8',
                        '-f','lavfi','-i','sine=frequency=660:sample_rate=48000',
                        '-t','6','-c:v','libx264','-threads','1','-g','8','-sc_threshold','0',
                        '-c:a','ac3',str(movie)], check=True, timeout=20)
        cls.movie = movie.read_bytes()
        hdr = Path(cls.files.name)/'synthetic-hdr.mkv'
        try:
            subprocess.run(['ffmpeg','-nostdin','-loglevel','error',
                            '-f','lavfi','-i','color=c=blue:s=3840x2160:r=2,format=yuv420p10le',
                            '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','5',
                            '-c:v','libx265','-preset','ultrafast','-threads','1',
                            '-x265-params','frame-threads=1:pools=1:log-level=error:keyint=2:min-keyint=2:scenecut=0:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc',
                            '-color_trc','smpte2084','-color_primaries','bt2020','-colorspace','bt2020nc',
                            '-c:a','eac3',str(hdr)],check=True,timeout=20,stderr=subprocess.DEVNULL)
            cls.hdr = hdr.read_bytes()
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            cls.hdr = None

    def setUp(self):
        self.requests = []
        movies, seen = {MOVIE:self.movie, MOVIE.replace('.mkv','.mp4'):self.hdr}, self.requests
        secret = SECRET
        class Fixture(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                seen.append((self.path,self.headers.get('X-WV-Remux-Input')))
                if self.path == MOVIE.replace('.mkv','.avi'):
                    self.send_response(302)
                    self.send_header('Location', MOVIE)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                movie = movies.get(self.path)
                if not movie or self.headers.get('X-WV-Remux-Input') != secret:
                    self.send_error(403)
                    return
                off = re.fullmatch(r'bytes=(\d+)-', self.headers.get('Range',''))
                pos = int(off[1]) if off else 0
                if pos >= len(movie):
                    self.send_error(416)
                    return
                self.send_response(206 if off else 200)
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Content-Type', 'video/x-matroska')
                self.send_header('Content-Length', str(len(movie)-pos))
                if off:
                    self.send_header('Content-Range', f'bytes {pos}-{len(movie)-1}/{len(movie)}')
                self.end_headers()
                try:
                    self.wfile.write(movie[pos:])
                except (BrokenPipeError, ConnectionResetError):
                    pass
        self.server = ThreadingHTTPServer(('127.0.0.1',0), Fixture)
        worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.origin = 'http://127.0.0.1:%s' % self.server.server_port
        self.url = self.origin + MOVIE
        self.engine = RemuxEngine(self.origin, request_secret=SECRET, max_sessions=1, idle_timeout=20)
        self.addCleanup(self.engine.close)

    def test_probe_uses_internal_header_cache_and_refuses_http_redirect(self):
        info = self.engine.probe(self.url, cache_key='same-video')
        before = len(self.requests)
        self.assertIs(self.engine.probe(self.url, cache_key='same-video'),info)
        self.assertEqual(before,len(self.requests))
        self.assertGreater(before,0)
        self.assertTrue(all(secret == SECRET for _,secret in self.requests))
        self.assertEqual((info.video_codec,info.audio_codec),('h264','ac3'))
        self.assertTrue(info.needs_remux)
        self.assertRegex(info.video_codec_string,r'^avc1\.[0-9A-F]{6}$')
        with self.assertRaises(RemuxError):
            self.engine.probe(self.url.replace('.mkv','.avi'))
        self.assertEqual(self.requests[-1][0],MOVIE.replace('.mkv','.avi'))

    def test_remux_keeps_video_converts_only_audio_and_serves_scoped_assets(self):
        info = self.engine.probe(self.url)
        session = self.engine.start(self.url,info,owner='device-a')
        self.assertIsNone(self.engine.read(session,'index.m3u8',owner='device-b'))
        self.assertIsNone(self.engine.open(session,'../index.m3u8',owner='device-a'))
        with self.assertRaises(RemuxError) as busy:
            self.engine.start(self.url,info,owner='device-b')
        self.assertEqual(busy.exception.code,'busy')
        clip = self.wait_fragment(session)
        probe = subprocess.run(['ffprobe','-v','error','-show_entries','stream=codec_name,codec_type,channels',
                                '-of','compact=p=0:nk=0','-i','-'],input=clip,
                               capture_output=True,check=True,timeout=5).stdout.decode()
        self.assertIn('codec_name=h264|codec_type=video',probe)
        self.assertIn('codec_name=aac|codec_type=audio|channels=2',probe)
        self.assertFalse(self.engine.stop(session,owner='device-b'))
        self.assertTrue(self.engine.stop(session,owner='device-a'))
        self.assertIsNone(self.engine.open(session,'init.mp4',owner='device-a'))


    def wait_fragment(self,session):
        deadline = time.monotonic()+10
        while time.monotonic() < deadline:
            manifest = self.engine.read(session,'index.m3u8',owner='device-a')
            if manifest or self.engine.status(session,owner='device-a') == 'failed':
                break
            time.sleep(.04)
        self.assertIsNotNone(manifest,self.engine.status(session,owner='device-a'))
        self.assertIn(b'#EXT-X-MAP:URI="init.mp4"',manifest)
        fragment = re.search(rb'^seg-\d{6}\.m4s$',manifest,re.M)
        self.assertIsNotNone(fragment,manifest)
        with self.engine.open(session,'init.mp4',owner='device-a') as init:
            with self.engine.open(session,fragment[0].decode(),owner='device-a') as part:
                return init.read() + part.read()

    def test_hevc_main10_4k_hdr_video_bits_unchanged_eac3_to_aac(self):
        if self.hdr is None:
            self.skipTest('synthetic x265 HDR fixture unavailable')
        url = self.url.replace('.mkv','.mp4')
        info = self.engine.probe(url)
        self.assertEqual((info.video_codec,info.audio_codec),('hevc','eac3'))
        self.assertEqual((info.width,info.height),(3840,2160))
        self.assertTrue(info.is_hdr)
        self.assertTrue(info.needs_remux)
        self.assertRegex(info.remux_video_codec_string,r'^hvc1\.2\.')
        session = self.engine.start(url,info,owner='device-a')
        converted = self.wait_fragment(session)
        def probe(payload):
            return json.loads(subprocess.run([
                'ffprobe','-v','error','-show_packets','-show_data_hash','sha256','-show_entries',
                'stream=index,codec_name,codec_tag_string,width,height,pix_fmt,color_transfer,color_primaries,channels:'
                'packet=stream_index,data_hash','-of','json','-i','-'],input=payload,capture_output=True,check=True,
                timeout=8).stdout)
        result = probe(converted)
        old = probe(self.hdr)
        video, audio = result['streams']
        self.assertEqual((video['codec_name'],video['codec_tag_string']),('hevc','hvc1'))
        self.assertEqual((video['width'],video['height'],video['pix_fmt']),(3840,2160,'yuv420p10le'))
        self.assertEqual((video['color_transfer'],video['color_primaries']),('smpte2084','bt2020'))
        self.assertEqual((audio['codec_name'],audio['channels']),('aac',2))
        hashes = lambda meta:[p['data_hash'] for p in meta['packets'] if p['stream_index']==0]
        after = hashes(result)
        self.assertGreater(len(after),1)
        self.assertEqual(hashes(old)[:len(after)],after)

    def test_compat_transcodes_hdr_scopes_slots_and_cleans_up(self):
        if self.hdr is None:
            self.skipTest('synthetic x265 HDR fixture unavailable')
        url = self.url.replace('.mkv','.mp4')
        info = self.engine.probe(url)
        session = self.engine.start(url,info,owner='device-a',compat=True,device='A')
        record = self.engine._sessions[session]
        with self.assertRaisesRegex(RemuxError,'compat_busy'):
            self.engine.start(url,info,owner='device-b',compat=True,device='B')
        self.assertIsNone(self.engine.open(session,'index.m3u8',owner='device-b'))
        converted = self.wait_fragment(session)
        video,audio=json.loads(subprocess.run(['ffprobe','-v','error','-show_streams',
            '-of','json','-i','-'],input=converted,capture_output=True,check=True,timeout=8).stdout)['streams']
        self.assertEqual((video['codec_name'],video['width'],video['height'],video['pix_fmt']),
                         ('h264',1280,720,'yuv420p'))
        self.assertEqual((video['color_transfer'],video['color_primaries']),('bt709','bt709'))
        self.assertEqual((audio['codec_name'],audio['channels']),('aac',2))
        self.assertTrue(self.engine.stop(session,owner='device-a'))
        self.assertFalse(record.path.exists())
        self.assertIsNotNone(record.process.poll())
        # Status/manifest polling alone must not keep a compatibility slot alive.
        self.engine.idle_timeout=.3
        again = self.engine.start(url,info,owner='device-b',compat=True,device='B')
        record = self.engine._sessions[again]
        deadline=time.monotonic()+3
        while self.engine.result(again,owner='device-b')[0]!='missing' and time.monotonic()<deadline:
            time.sleep(.05)
        self.assertEqual(self.engine.result(again,owner='device-b')[0],'missing')
        self.assertFalse(record.path.exists())
        self.assertIsNotNone(record.process.poll())

    def wait_manifest(self,sid):
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            data=self.engine.read(sid,'index.m3u8',owner='device-a')
            if data:return data
            state,reason=self.engine.result(sid,owner='device-a')
            self.assertNotEqual(state,'failed',reason)
            time.sleep(.05)
        self.fail('first segment not ready')

    def test_container_failure_recovers_via_bounded_ffmpeg_stream_copy(self):
        tool=Path(self.files.name)/'recover_probe'
        probe=shutil.which('ffprobe')
        tool.write_text(f"""#!{sys.executable}
import os,sys
if any(value.startswith('http://') for value in sys.argv[1:]):
    sys.stderr.write('moov atom not found /private-reference')
    sys.exit(1)
os.execv({probe!r},[{probe!r}]+sys.argv[1:])
""")
        tool.chmod(0o700)
        self.engine.ffprobe=str(tool)
        logs=io.StringIO()
        with contextlib.redirect_stdout(logs):
            info=self.engine.probe(self.url)
        self.assertTrue(info.recovered_input)
        self.assertEqual((info.video_codec,info.audio_codec,info.demuxer_hint),('h264','ac3','matroska'))
        self.assertGreater(info.duration,5)
        self.assertNotIn('private-reference',logs.getvalue())
        self.assertIn('container_unsupported',logs.getvalue())
        sid=self.engine.start(self.url,info,owner='device-a')
        self.assertIn(b'init.mp4', self.wait_manifest(sid))

    def test_aftm_receives_decodable_ts_baseline_and_status_progress(self):
        if self.hdr is None:self.skipTest('synthetic x265 HDR fixture unavailable')
        url=self.url.replace('.mkv','.mp4')
        info=self.engine.probe(url)
        sid=self.engine.start(url,info,owner='device-a',compat=True,device='A',legacy=True)
        manifest=self.wait_manifest(sid)
        self.assertNotIn(b'init.mp4',manifest)
        segment=re.search(rb'^seg-[0-9]{6}\.ts$',manifest,re.M)[0].decode()
        data=self.engine.read(sid,segment,owner='device-a')
        self.assertEqual(data[0],0x47)
        self.assertEqual(self.engine.progress(sid,owner='wrong'),{})
        self.assertGreaterEqual(self.engine.progress(sid,owner='device-a')['segments'],1)
        streams=json.loads(subprocess.run(['ffprobe','-v','error','-show_streams','-of','json','-i','-'],
            input=data,capture_output=True,check=True,timeout=8).stdout)['streams']
        v,a=streams[:2]
        self.assertEqual((v['codec_name'],v['pix_fmt'],v['level'],a['codec_name']),('h264','yuv420p',31,'aac'))
        self.assertIn('Baseline',v['profile'])
        self.assertLessEqual(v['height'],720)

    def test_idle_reaping_stops_process_and_removes_session(self):
        # The detached viewer cannot hold a worker or temp files forever.
        self.engine.idle_timeout = .2
        info = self.engine.probe(self.url)
        session = self.engine.start(self.url,info,owner='device-a')
        record = self.engine._sessions[session]
        time.sleep(.75)
        self.assertEqual(self.engine.status(session,owner='device-a'),'missing')
        self.assertIsNotNone(record.process.poll())
        self.assertFalse(record.path.exists())

"""Independent native-engine MPEG-TS seek test (Linux LibVLC 3).
Not a test of Android VLC, MSX, the WhoVision overlay or user profiles.
Only synthetic media and a temporary loopback HTTP server are used.
"""
import ctypes as C
import ctypes.util
import json
import re
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def wait_for(predicate, timeout=15):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if predicate():
            return
        time.sleep(.05)
    raise AssertionError("Native player condition timed out")


class NativeTS(unittest.TestCase):
    def test_direct_ts_seek_pause_reopen(self):
        libname=ctypes.util.find_library('vlc')
        self.assertTrue(libname,'LibVLC must be installed in this test runner')
        lib=C.CDLL(libname)
        ptr=C.c_void_p
        def bind(name,types,result):
            fn=getattr(lib,'libvlc_'+name)
            fn.argtypes=types
            fn.restype=result
            return fn
        version=bind('get_version',[],C.c_char_p)().decode()
        self.assertTrue(version.startswith('3.'),'Test uses LibVLC 3 ABI: '+version)
        new=bind('new',[C.c_int,C.POINTER(C.c_char_p)],ptr)
        release=bind('release',[ptr],None)
        media_new=bind('media_new_location',[ptr,C.c_char_p],ptr)
        media_release=bind('media_release',[ptr],None)
        player_new=bind('media_player_new_from_media',[ptr],ptr)
        player_release=bind('media_player_release',[ptr],None)
        play=bind('media_player_play',[ptr],C.c_int)
        stop=bind('media_player_stop',[ptr],None)
        pause=bind('media_player_set_pause',[ptr,C.c_int],None)
        get_time=bind('media_player_get_time',[ptr],C.c_int64)
        get_length=bind('media_player_get_length',[ptr],C.c_int64)
        set_time=bind('media_player_set_time',[ptr,C.c_int64],None)
        seekable=bind('media_player_is_seekable',[ptr],C.c_int)
        can_pause=bind('media_player_can_pause',[ptr],C.c_int)
        playing=bind('media_player_is_playing',[ptr],C.c_int)
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'direct.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=15',
                            '-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','75',
                            '-c:v','libx264','-preset','ultrafast','-g','30','-sc_threshold','0',
                            '-pix_fmt','yuv420p','-c:a','aac','-muxrate','1200k',
                            '-f','mpegts',str(file)],check=True)
            data=file.read_bytes()
            requests=[]
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*args):pass
                def do_HEAD(self):self.serve_media(False)
                def do_GET(self):self.serve_media(True)
                def serve_media(self,body):
                    if self.path!='/direct.ts':
                        self.send_error(404);return
                    r=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
                    start=int(r[1]) if r else 0
                    end=min(len(data)-1,int(r[2])) if r and r[2] else len(data)-1
                    if start>end:
                        self.send_response(416);self.send_header('Content-Range',f'bytes */{len(data)}');self.end_headers();return
                    requests.append((start,end))
                    self.send_response(206 if r else 200)
                    self.send_header('Content-Type','video/mp2t')
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Content-Length',str(end-start+1))
                    if r:self.send_header('Content-Range',f'bytes {start}-{end}/{len(data)}')
                    self.end_headers()
                    if body:
                        try:self.wfile.write(data[start:end+1])
                        except (BrokenPipeError,ConnectionResetError):pass
            http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            args=[b'--intf=dummy',b'--vout=dummy',b'--aout=dummy',b'--no-video-title-show',b'--network-caching=500',b'--no-media-library']
            instance=new(len(args),(C.c_char_p*len(args))(*args))
            player=None
            def open_player(location):
                media=media_new(instance,location.encode())
                self.assertTrue(media)
                p=player_new(media);media_release(media);self.assertTrue(p)
                self.assertEqual(play(p),0)
                return p
            def jump(p,target):
                self.assertTrue(seekable(p))
                set_time(p,target)
                wait_for(lambda:abs(get_time(p)-target)<2200)
                return get_time(p)
            try:
                self.assertTrue(instance)
                for source,location in [('local-file',file.as_uri()),('HTTP-range',f'http://127.0.0.1:{http.server_port}/direct.ts')]:
                    with self.subTest(source=source):
                        try:
                            started=time.monotonic();player=open_player(location)
                            wait_for(lambda:playing(player) and get_time(player)>300)
                            opening=round((time.monotonic()-started)*1000)
                            print('WV_NATIVE_TS_STATE '+json.dumps({'source':source,'engine':version,'openUntilProgressMs':opening,'lengthMs':get_length(player),'timeMs':get_time(player),'seekable':bool(seekable(player)),'pausable':bool(can_pause(player))}),flush=True)
                            wait_for(lambda:get_length(player)>50000 and seekable(player))
                            self.assertTrue(can_pause(player))
                            forward=jump(player,20000)
                            backward=jump(player,10000)
                            bar=jump(player,45000)
                            pause(player,1);wait_for(lambda:not playing(player))
                            saved=get_time(player);time.sleep(.35)
                            self.assertLess(abs(get_time(player)-saved),500)
                            stop(player);player_release(player);player=None
                            player=open_player(location)
                            wait_for(lambda:playing(player) and get_length(player)>50000 and seekable(player))
                            resumed=jump(player,saved)
                            wait_for(lambda:get_time(player)>resumed+300)
                            if source=='HTTP-range':
                                self.assertTrue(any(start>0 for start,end in requests),'HTTP byte-range seek must reach the server')
                            print('WV_NATIVE_TS '+json.dumps({'source':source,'engine':version,'openUntilProgressMs':opening,
                                  'forwardMs':forward,'backwardMs':backward,'barMs':bar,'savedMs':saved,
                                  'resumedMs':resumed,'rangeRequests':sum(start>0 for start,end in requests)}),flush=True)
                        except Exception:
                            if player:
                                print('WV_NATIVE_TS_FAILURE '+json.dumps({'source':source,'lengthMs':get_length(player),'timeMs':get_time(player),'seekable':bool(seekable(player)),'playing':bool(playing(player)),'rangeRequests':sum(start>0 for start,end in requests)}),flush=True)
                            raise
                        finally:
                            if player:stop(player);player_release(player);player=None
            finally:
                if player:stop(player);player_release(player)
                if instance:release(instance)
                http.shutdown();http.server_close();thread.join()


if __name__=='__main__':
    unittest.main(verbosity=2)

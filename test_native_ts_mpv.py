"""Test actual mpv playback of original MPEG-TS over HTTP Range, no remux.
Uses only synthetic media, loopback and a disposable Unix socket.
Native Linux capability test, not an Android/MSX or WhoVision UI test.
"""
import json
import re
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MPV:
    def __init__(self, path):
        self.process=subprocess.Popen(['mpv','--no-config','--idle=yes','--vo=null','--ao=null',
            '--cache=no','--hr-seek=yes','--hr-seek-demuxer-offset=3','--input-ipc-server='+str(path),'--no-terminal'],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        try:
            for _ in range(100):
                try:self.sock.connect(str(path));break
                except (FileNotFoundError,ConnectionRefusedError):time.sleep(.05)
            else:raise RuntimeError('mpv IPC unavailable')
            self.sock.settimeout(5)
            self.reader=self.sock.makefile('rb')
            self.serial=0
        except BaseException:
            self.sock.close();self.process.terminate();self.process.wait(timeout=5);raise
    def command(self,*command):
        self.serial+=1
        self.sock.sendall((json.dumps({'command':command,'request_id':self.serial})+'\n').encode())
        while True:
            line=self.reader.readline()
            if not line:raise RuntimeError('mpv IPC closed')
            event=json.loads(line)
            if event.get('request_id')!=self.serial:continue
            if event.get('error')!='success':raise RuntimeError(str(event.get('error')))
            return event.get('data')
    def get(self,name):
        try:return self.command('get_property',name)
        except RuntimeError:return None
    def wait(self,predicate,timeout=20):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if predicate():return
            time.sleep(.08)
        raise AssertionError('mpv condition timed out: '+json.dumps({k:self.get(k) for k in ('time-pos','duration','seekable','seeking','pause','demuxer')}))
    def close(self):
        self.reader.close();self.sock.close();self.process.terminate()
        try:self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:self.process.kill();self.process.wait()


class MPVTS(unittest.TestCase):
    def test_original_ts_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);file=root/'direct.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=15',
              '-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','75','-c:v','libx264',
              '-preset','ultrafast','-g','30','-sc_threshold','0','-pix_fmt','yuv420p','-c:a','aac',
              '-muxrate','1200k','-f','mpegts',str(file)],check=True)
            data=file.read_bytes();ranges=[];outage=threading.Event();blocked=[]
            class Handler(BaseHTTPRequestHandler):
                protocol_version='HTTP/1.1'
                def log_message(self,*args):pass
                def do_HEAD(self):self.serve(False)
                def do_GET(self):self.serve(True)
                def serve(self,body):
                    if self.path!='/direct.ts':self.send_error(404);return
                    if outage.is_set():
                        blocked.append(time.monotonic())
                        self.close_connection=True
                        try:self.connection.shutdown(socket.SHUT_RDWR)
                        except OSError:pass
                        return
                    header=self.headers.get('Range')
                    match=re.fullmatch(r'bytes=(\d+)-(\d*)',header or '')
                    if header and not match:self.send_error(416);return
                    start=int(match[1]) if match else 0
                    end=min(len(data)-1,int(match[2])) if match and match[2] else len(data)-1
                    if start>end:
                        self.send_response(416);self.send_header('Content-Range',f'bytes */{len(data)}');self.send_header('Content-Length','0');self.end_headers();return
                    if body:ranges.append(start)
                    self.send_response(206 if match else 200)
                    self.send_header('Content-Type','video/mp2t')
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Content-Length',str(end-start+1))
                    if match:self.send_header('Content-Range',f'bytes {start}-{end}/{len(data)}')
                    self.end_headers()
                    if body:
                        try:self.wfile.write(data[start:end+1])
                        except (BrokenPipeError,ConnectionResetError):pass
            http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url=f'http://127.0.0.1:{http.server_port}/direct.ts'
            p=None
            def seek(target):
                p.command('seek',target,'absolute+exact')
                p.wait(lambda: p.get('seeking') is False and abs((p.get('time-pos') or 0)-target)<1)
                actual=p.get('time-pos')
                print('WV_MPV_SEEK '+json.dumps({'target':target,'actual':actual,'absoluteError':abs(actual-target)}),flush=True)
                return actual
            try:
                p=MPV(root/'mpv.sock')
                started=time.monotonic();p.command('loadfile',url,'replace')
                p.wait(lambda:(p.get('time-pos') or 0)>.3 and (p.get('duration') or 0)>50)
                opening=round((time.monotonic()-started)*1000)
                duration=p.get('duration');self.assertTrue(p.get('seekable'))
                p.command('set_property','pause',True)
                forward=seek(20);backward=seek(10);bar=seek(45)
                saved=p.get('time-pos');time.sleep(.35)
                self.assertLess(abs(p.get('time-pos')-saved),.4)
                p.close();p=None
                p=MPV(root/'mpv-reopen.sock')
                p.command('loadfile',url,'replace')
                p.wait(lambda:(p.get('duration') or 0)>50 and (p.get('time-pos') or 0)>.1)
                resumed=seek(saved)
                p.wait(lambda:(p.get('time-pos') or 0)>resumed+.3)
                self.assertTrue(any(x>0 for x in ranges))
                print('WV_MPV_TS '+json.dumps({'version':p.get('mpv-version'),'durationSeconds':duration,
                    'openUntilProgressMs':opening,'forwardSeconds':forward,'backwardSeconds':backward,
                    'barSeconds':bar,'resumedSeconds':resumed,'nonzeroRangeRequests':sum(x>0 for x in ranges)}),flush=True)
                # Independent recovery exercise: after real playback, remember the
                # current point and simulate an unavailable transport on reopen.
                # This tests controlled restart, not mpv automatic reconnection.
                checkpoint=p.get('time-pos');self.assertGreater(checkpoint,40)
                p.close();p=None
                outage.set();p=MPV(root/'mpv-offline.sock')
                p.command('loadfile',url,'replace')
                p.wait(lambda:bool(blocked))
                self.assertFalse((p.get('time-pos') or 0)>checkpoint)
                p.close();p=None;outage.clear()
                restored=time.monotonic();p=MPV(root/'mpv-restored.sock')
                p.command('loadfile',url,'replace')
                p.wait(lambda:(p.get('duration') or 0)>50 and (p.get('time-pos') or 0)>.1)
                recovered=seek(checkpoint)
                p.wait(lambda:(p.get('time-pos') or 0)>recovered+.3)
                print('WV_MPV_RECONNECT '+json.dumps({'checkpoint':checkpoint,'recovered':recovered,
                     'blockedRequests':len(blocked),'elapsedMs':round((time.monotonic()-restored)*1000),
                     'mode':'controlled-reopen-after-transport-loss'}),flush=True)
            finally:
                if p:p.close()
                http.shutdown();http.server_close();thread.join()


if __name__=='__main__':unittest.main(verbosity=2)

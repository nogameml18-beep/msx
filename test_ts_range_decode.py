"""Verify original HTTP MPEG-TS frame identity after real FFmpeg seeking.
No remux, proxy, external provider or user data. This is a demux/decode test,
not a playback UI, pause, session resume, or device compatibility test.
"""
import json
import re
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class TSRangeDecode(unittest.TestCase):
    def test_http_seek_matches_original_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'direct.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=10',
                '-t','40','-c:v','libx264','-preset','ultrafast','-g','20','-sc_threshold','0',
                '-muxrate','600k','-f','mpegts',str(file)],check=True,timeout=30)
            data=file.read_bytes();offsets=[]
            class Handler(BaseHTTPRequestHandler):
                protocol_version='HTTP/1.1'
                def log_message(self,*args):pass
                def do_GET(self):
                    if self.path!='/direct.ts':self.send_error(404);return
                    header=self.headers.get('Range')
                    match=re.fullmatch(r'bytes=(\d+)-(\d*)',header or '')
                    if header and not match:self.send_error(416);return
                    start=int(match[1]) if match else 0
                    end=min(len(data)-1,int(match[2])) if match and match[2] else len(data)-1
                    if start>end:
                        self.send_response(416);self.send_header('Content-Range',f'bytes */{len(data)}');self.send_header('Content-Length','0');self.end_headers();return
                    offsets.append(start)
                    self.send_response(206 if match else 200)
                    self.send_header('Content-Type','video/mp2t')
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Content-Length',str(end-start+1))
                    if match:self.send_header('Content-Range',f'bytes {start}-{end}/{len(data)}')
                    self.end_headers()
                    try:self.wfile.write(data[start:end+1])
                    except (BrokenPipeError,ConnectionResetError):pass
            http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            url=f'http://127.0.0.1:{http.server_port}/direct.ts'
            try:
                probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
                    'format=format_name,duration','-of','json',url],timeout=15))
                self.assertEqual(probe['format']['format_name'],'mpegts')
                self.assertAlmostEqual(float(probe['format']['duration']),40,delta=.5)
                def frame(source,seconds):
                    return subprocess.check_output(['ffmpeg','-v','error','-ss',str(seconds),'-i',source,
                        '-frames:v','1','-an','-f','md5','-'],timeout=15).decode().strip()
                hashes=[]
                for seconds in (20,10,30):
                    original=frame(str(file),seconds);remote=frame(url,seconds)
                    self.assertEqual(original,remote)
                    hashes.append(remote)
                    print('WV_TS_FRAME '+json.dumps({'seconds':seconds,'matches':True}),flush=True)
                self.assertEqual(len(set(hashes)),3,'different seek times must decode different frames')
                self.assertTrue(any(x>0 for x in offsets))
                print('WV_TS_RANGE '+json.dumps({'duration':float(probe['format']['duration']),
                      'nonzeroRangeRequests':sum(x>0 for x in offsets)}),flush=True)
            finally:
                http.shutdown();http.server_close();thread.join()


if __name__=='__main__':unittest.main(verbosity=2)

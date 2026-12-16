"""Isolated real decoder qualification for the experimental MSX adapter.
No MSX host, credentials, public endpoint, or production database is used.
"""
import os
import re
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
HTML = """<!doctype html><meta charset="utf-8"><canvas id="screen"></canvas>
<script src="/adapter.js"></script><script type="module">
import * as lib from '/mediabunny.mjs';
import {TsTransport} from '/ts_transport.mjs';
import {createTsRangeSource} from '/ts_range_source.mjs';
window.boot = async () => {
    const audio = new AudioContext(), gain = audio.createGain();
    gain.connect(audio.destination);
    const canvas = document.querySelector('canvas');
    const engine = new TsTransport(lib,canvas,audio,gain,createTsRangeSource);
    const events = [];
    let player;
    const host = {
      startPlayback(){events.push(['start']);player.play()},
      setPosition(p,commit){events.push(['seek',p,commit,engine.drawn])},
      error(){events.push(['error'])},
      setEnded(value,commit){events.push(['ended',value,commit])}
    };
    player = createMsxCinemaTsPlayer(engine,host,location.origin+'/fixture.ts',gain);
    window.lab = {engine,player,events,gain,audio};
    await player.ready();
};
</script>"""

class AdapterReal(unittest.TestCase):
    def test_real_ts(self):
        bundle = Path(os.environ['WV_MEDIABUNNY_BUNDLE'])
        self.assertTrue(bundle.is_file())
        with tempfile.TemporaryDirectory() as temp:
            media = Path(temp)/'fixture.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',
                'testsrc2=size=160x90:rate=10','-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                '-t','36','-c:v','libx264','-profile:v','baseline','-pix_fmt','yuv420p',
                '-g','20','-sc_threshold','0','-preset','ultrafast','-c:a','aac',
                '-b:a','64k','-f','mpegts',str(media)],check=True,timeout=45)
            data = media.read_bytes()
            ranges = []
            assets = {'/adapter.js':ROOT/'msx_cinema_ts_adapter.cjs',
                      '/mediabunny.mjs':bundle,
                      '/ts_transport.mjs':ROOT/'ts_transport.mjs',
                      '/ts_range_source.mjs':ROOT/'ts_range_source.mjs',
                      '/ts_languages.mjs':ROOT/'ts_languages.mjs'}
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*args): pass
                def do_HEAD(self): self.serve(False)
                def do_GET(self): self.serve(True)
                def serve(self,body):
                    if self.path=='/':
                        payload,ctype=HTML.encode(),'text/html; charset=utf-8'
                    elif self.path in assets:
                        payload,ctype=assets[self.path].read_bytes(),'application/javascript; charset=utf-8'
                    elif self.path=='/fixture.ts':
                        payload,ctype=data,'video/mp2t'
                    else:
                        self.send_error(404);return
                    start,end=0,len(payload)-1
                    match=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
                    if match:
                        start=int(match[1]);end=min(end,int(match[2]) if match[2] else end)
                        if start>end:
                            self.send_response(416);self.send_header('Content-Range',f'bytes */{len(payload)}');self.end_headers();return
                        if self.path=='/fixture.ts':ranges.append((start,end))
                    self.send_response(206 if match else 200)
                    self.send_header('Content-Type',ctype)
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Content-Length',str(end-start+1))
                    self.send_header('Cache-Control','no-store')
                    if match:self.send_header('Content-Range',f'bytes {start}-{end}/{len(payload)}')
                    self.end_headers()
                    if body:
                        try:self.wfile.write(payload[start:end+1])
                        except (BrokenPipeError,ConnectionResetError):pass
            http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(channel='chromium',args=['--autoplay-policy=no-user-gesture-required'])
                    page=browser.new_page()
                    page.set_default_timeout(20000)
                    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(f'http://127.0.0.1:{http.server_port}/')
                    page.wait_for_function('typeof window.boot==="function"')
                    page.evaluate('() => Promise.race([boot(),new Promise((_,reject)=>setTimeout(()=>reject(Error("open deadline")),20000))])')
                    page.wait_for_function('lab.engine.drawn>0 && lab.player.getPosition()>0.2')
                    page.evaluate('() => lab.player.pause()')
                    paused=page.evaluate('() => ({pos:lab.engine.currentTime,paused:lab.engine.paused,drawn:lab.engine.drawn})')
                    self.assertTrue(paused['paused'])
                    page.wait_for_timeout(300)
                    self.assertAlmostEqual(page.evaluate('lab.engine.currentTime'),paused['pos'],delta=0.1)
                    for target in (15,25,5):
                        before=page.evaluate('lab.engine.drawn')
                        self.assertTrue(page.evaluate('target => Promise.race([lab.player.setPosition(target),new Promise((_,reject)=>setTimeout(()=>reject(Error("seek deadline")),15000))])',target))
                        result=page.evaluate('() => ({pos:lab.player.getPosition(),drawn:lab.engine.drawn,last:lab.events.at(-1),paused:lab.engine.paused,pixel: Array.from(document.querySelector("canvas").getContext("2d").getImageData(0,0,160,90).data).some((x,i)=>i%4!==3&&x!==0)})')
                        self.assertAlmostEqual(result['pos'],target,delta=1)
                        self.assertGreater(result['drawn'],before)
                        self.assertTrue(result['pixel'] and result['paused'])
                        self.assertEqual(result['last'][0],'seek')
                        self.assertTrue(result['last'][2])
                        self.assertAlmostEqual(result['last'][1],target,delta=1)
                    self.assertAlmostEqual(page.evaluate('() => {lab.player.setVolume(40);return lab.gain.gain.value}'),0.4,places=5)
                    self.assertEqual(page.evaluate('() => {lab.player.setMuted(true);return lab.gain.gain.value}'),0)
                    page.evaluate('() => {lab.player.setMuted(false);return lab.player.play()}')
                    page.wait_for_function('lab.engine.currentTime>5.5 && lab.player.getPosition()>5.2')
                    # Seek close to EOF while paused; this must not complete the video.
                    page.evaluate('() => lab.player.pause()')
                    self.assertTrue(page.evaluate('() => lab.player.setPosition(lab.engine.duration-2)'))
                    page.evaluate('lab.player.getUpdateData()')
                    self.assertEqual(page.evaluate('lab.events.filter(e=>e[0]==="ended").length'),0)
                    page.evaluate('() => lab.player.play()')
                    page.wait_for_function('lab.engine.paused && lab.engine.session===null && lab.engine.position===lab.engine.duration',timeout=12000)
                    self.assertTrue(page.evaluate('lab.engine.confirmedPosition>=lab.engine.duration-1'))
                    page.evaluate('() => {lab.player.getUpdateData();lab.player.getUpdateData()}')
                    self.assertEqual(page.evaluate('lab.events.filter(e=>e[0]==="ended")'),[['ended',True,True]])
                    print('WV_MSX_ADAPTER_REAL_EOF PASS: decoded last frame, one completion, no early EOF',flush=True)
                    page.evaluate('() => lab.player.stop()')
                    self.assertTrue(page.evaluate('lab.engine.closed && lab.audio.state==="closed"'))
                    self.assertEqual(page.evaluate('lab.events.filter(e=>e[0]==="start").length'),1)
                    self.assertEqual(page.evaluate('lab.events.filter(e=>e[0]==="error").length'),0)
                    self.assertEqual(errors,[])
                    self.assertTrue(ranges)
                    browser.close()
                print('WV_MSX_ADAPTER_REAL_TS PASS: decoded frames, 3 seeks, pause, resume, gain, close, HTTP ranges',flush=True)
            finally:
                http.shutdown();http.server_close();thread.join(timeout=5)

if __name__=='__main__':
    unittest.main()

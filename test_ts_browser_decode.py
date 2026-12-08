"""Experimental browser TS random-access capability test.

Only generated media, loopback HTTP, a pinned test-only library, and Chromium.
The original TS is read and decoded directly. This does not implement continuous
playback, A/V sync, the Cinema overlay, or a release approval.
"""
import json
import os
import re
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright


SCRIPT = """
async () => {
    const {Input, MPEG_TS, BlobSource, UrlSource, VideoSampleSink} = await import('/mediabunny.mjs');
    const reference = await (await fetch('/reference.ts')).blob();
    const local = new Input({formats:[MPEG_TS],source:new BlobSource(reference)});
    const remote = new Input({formats:[MPEG_TS],source:new UrlSource(location.origin+'/original.ts',{
        maxCacheSize:4*1024*1024, maxParallelRequests:2,
        requestInit:{credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer'},
        getRetryDelay:()=>null
    })});
    const started=performance.now();
    try {
        const video=await remote.getPrimaryVideoTrack();
        const localVideo=await local.getPrimaryVideoTrack();
        if(!video||!localVideo||!(await video.canDecode()))throw Error('No supported video decoder');
        const first=await video.getFirstTimestamp(), localFirst=await localVideo.getFirstTimestamp();
        const duration=await video.computeDuration()-first;
        const tracks=await remote.getAudioTracks();
        const sink=new VideoSampleSink(video), localSink=new VideoSampleSink(localVideo);
        async function frame(reader,t,origin){
            const sample=await reader.getSample(origin+t);
            if(!sample)throw Error('No decoded frame');
            let f;
            try{
                f=sample.toVideoFrame();
                const canvas=document.createElement('canvas');
                canvas.width=160;canvas.height=90;
                const ctx=canvas.getContext('2d',{willReadFrequently:true});
                ctx.drawImage(f,0,0,160,90);
                const hash=await crypto.subtle.digest('SHA-256',ctx.getImageData(0,0,160,90).data);
                return {time:sample.timestamp-origin,hash:Array.from(new Uint8Array(hash)).map(x=>x.toString(16).padStart(2,'0')).join('')};
            }finally{if(f)f.close();sample.close()}
        }
        const results=[];
        for(const target of [65,15,45]){
            const before=performance.now(), actual=await frame(sink,target,first);
            const expected=await frame(localSink,target,localFirst);
            results.push({target,actual:actual.time,match:actual.hash===expected.hash,hash:actual.hash,
                         elapsedMs:Math.round(performance.now()-before)});
        }
        return {duration,first,tracks:tracks.length,metadataAndSeekMs:Math.round(performance.now()-started),results};
    }finally{remote.dispose();local.dispose()}
}
"""


class BrowserTSRandomAccess(unittest.TestCase):
    def test_original_ts_random_access(self):
        bundle=Path(os.environ['WV_MEDIABUNNY_BUNDLE'])
        self.assertTrue(bundle.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'original.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=10',
              '-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
              '-f','lavfi','-i','sine=frequency=880:sample_rate=44100',
              '-map','0:v','-map','1:a','-map','2:a','-metadata:s:a:0','language=por',
              '-metadata:s:a:1','language=eng','-t','90','-c:v','libx264','-profile:v','baseline',
              '-preset','ultrafast','-g','20','-sc_threshold','0','-pix_fmt','yuv420p',
              '-c:a','aac','-muxrate','1200k','-f','mpegts',str(path)],check=True,timeout=45)
            data=path.read_bytes()
            requests=[]
            lock=threading.Lock()
            class Handler(BaseHTTPRequestHandler):
                protocol_version='HTTP/1.1'
                def log_message(self,*args):pass
                def do_HEAD(self):self.serve(False)
                def do_GET(self):self.serve(True)
                def serve(self,body):
                    route=urlsplit(self.path).path
                    if route=='/':
                        content=b'<!doctype html><html><title>TS capability fixture</title></html>'
                        mime='text/html'
                    elif route=='/mediabunny.mjs':
                        content=bundle.read_bytes();mime='text/javascript'
                    elif route in ('/original.ts','/reference.ts'):
                        content=data;mime='video/mp2t'
                    else:self.send_error(404);return
                    header=self.headers.get('Range')
                    match=re.fullmatch(r'bytes=(\d+)-(\d*)',header or '')
                    if header and not match:self.send_error(416);return
                    start=int(match[1]) if match else 0
                    end=min(len(content)-1,int(match[2])) if match and match[2] else len(content)-1
                    if start>end:
                        self.send_response(416);self.send_header('Content-Range',f'bytes */{len(content)}');self.send_header('Content-Length','0');self.end_headers();return
                    if body and route=='/original.ts':
                        with lock:requests.append((start,end))
                    self.send_response(206 if match else 200)
                    self.send_header('Content-Type',mime)
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Content-Length',str(end-start+1))
                    if match:self.send_header('Content-Range',f'bytes {start}-{end}/{len(content)}')
                    self.end_headers()
                    if body:
                        try:self.wfile.write(content[start:end+1])
                        except (BrokenPipeError,ConnectionResetError):pass
            http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(channel='chromium')
                    page=browser.new_page()
                    page.goto(f'http://127.0.0.1:{http.server_port}/')
                    result=page.evaluate("(script)=>Promise.race([("+ "eval(script)" +")(),new Promise((_,reject)=>setTimeout(()=>reject(Error('TS browser probe timeout')),60000))])",SCRIPT)
                    self.assertAlmostEqual(result['duration'],90,delta=.5)
                    self.assertEqual(result['tracks'],2)
                    self.assertEqual(len(result['results']),3)
                    self.assertEqual(len({r['hash'] for r in result['results']}),3)
                    for row in result['results']:
                        self.assertTrue(row['match'])
                        self.assertLessEqual(abs(row['actual']-row['target']),.15)
                    self.assertTrue(any(start>0 for start,end in requests))
                    result['nonzeroRangeRequests']=sum(start>0 for start,end in requests)
                    result['requestedBytes']=sum(end-start+1 for start,end in requests)
                    result['sourceBytes']=len(data)
                    for row in result['results']:del row['hash']
                    print('WV_TS_BROWSER_DECODE '+json.dumps(result),flush=True)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()


if __name__=='__main__':unittest.main(verbosity=2)

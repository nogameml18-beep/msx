"""Official MSX web-host qualification of an isolated Cinema video plugin.
The app and SDK are real; only the test namespace is intercepted. No account,
customer data, production service, or Windows-native claim.
"""
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
ORIGIN = 'https://msx.benzac.de'
PREFIX = '/__wv_adapter_lab__/'
PLUGIN = ORIGIN + PREFIX + 'player.html'

class OfficialMsxAdapter(unittest.TestCase):
    def test_official_host(self):
        bundle=Path(os.environ['WV_MEDIABUNNY_BUNDLE'])
        with tempfile.TemporaryDirectory() as tmp:
            media=Path(tmp)/'fixture.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=10',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                '-t','36','-c:v','libx264','-profile:v','baseline','-pix_fmt','yuv420p',
                '-g','20','-sc_threshold','0','-preset','ultrafast','-c:a','aac',
                '-b:a','64k','-f','mpegts',str(media)],check=True,timeout=45)
            assets={'player.html':(ROOT/'msx_cinema_ts_host_lab.html','text/html; charset=utf-8'),
                    'adapter.js':(ROOT/'msx_cinema_ts_adapter.cjs','application/javascript'),
                    'mediabunny.mjs':(bundle,'application/javascript'),
                    'ts_transport.mjs':(ROOT/'ts_transport.mjs','application/javascript'),
                    'ts_range_source.mjs':(ROOT/'ts_range_source.mjs','application/javascript'),
                    'ts_languages.mjs':(ROOT/'ts_languages.mjs','application/javascript'),
                    'fixture.ts':(media,'video/mp2t')}
            # Explicit content item; never issue a global start action or external link.
            content={'type':'pages','headline':'Cinema — laboratório','cache':False,
                     'pages':[{'items':[{'type':'default','title':'Reproduzir teste Cinema',
                      'layout':'2,3,12,2','focus':True,'action':'video:plugin:'+PLUGIN}]}]}
            requests=[];ranges=[]
            def fixture(route):
                name=urlsplit(route.request.url).path.removeprefix(PREFIX)
                requests.append(name)
                if name=='start.json':
                    data,ctype=json.dumps(content).encode(),'application/json'
                elif name in assets:
                    file,ctype=assets[name];data=file.read_bytes()
                else:
                    route.fulfill(status=404,body='Not found');return
                headers={'Content-Type':ctype,'Accept-Ranges':'bytes','Cache-Control':'no-store'}
                start,end=0,len(data)-1
                match=re.fullmatch(r'bytes=(\d+)-(\d*)',route.request.headers.get('range',''))
                if match:
                    start=int(match[1]);end=min(end,int(match[2]) if match[2] else end)
                    if start>end:
                        route.fulfill(status=416,headers={'Content-Range':f'bytes */{len(data)}'},body=b'');return
                    headers['Content-Range']=f'bytes {start}-{end}/{len(data)}'
                    if name=='fixture.ts':ranges.append((start,end))
                headers['Content-Length']=str(end-start+1)
                route.fulfill(status=206 if match else 200,headers=headers,
                              body=b'' if route.request.method=='HEAD' else data[start:end+1])
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='chromium',args=['--autoplay-policy=no-user-gesture-required'])
                context=browser.new_context(viewport={'width':1280,'height':720})
                page=context.new_page();page.set_default_timeout(25000)
                sdk=[];errors=[]
                page.on('response',lambda r:sdk.append(r.status) if urlsplit(r.url).path=='/js/tvx-plugin.min.js' else None)
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.route(ORIGIN+PREFIX+'**',fixture)
                page.goto(ORIGIN+'/?'+urlencode({'start':'content:'+ORIGIN+PREFIX+'start.json'}),wait_until='domcontentloaded',timeout=30000)
                page.get_by_text('Reproduzir teste Cinema',exact=True).first.click()
                frame=None
                for _ in range(100):
                    frame=next((f for f in page.frames if f.url.split('?')[0]==PLUGIN),None)
                    if frame:break
                    page.wait_for_timeout(200)
                self.assertIsNotNone(frame,'MSX did not load the video plugin iframe')
                frame.wait_for_function('window.lab && (lab.failure || (lab.engine && lab.engine.drawn>0 && lab.player.getPosition()>0.2))',timeout=30000)
                self.assertIsNone(frame.evaluate('lab.failure'))
                frame.wait_for_function('lab.calls.some(c=>c[0]==="getUpdateData")')
                lifecycle=frame.evaluate('lab.calls.map(c=>c[0])')
                for name in ('init','ready','play','getUpdateData'):self.assertIn(name,lifecycle)
                self.assertIn('player.html',requests)
                self.assertIn('fixture.ts',requests)
                self.assertTrue(ranges)
                self.assertTrue(any(s==200 for s in sdk),sdk)
                self.assertTrue(frame.evaluate('Array.from(document.querySelector("canvas").getContext("2d").getImageData(0,0,160,90).data).some((x,i)=>i%4!==3&&x!==0)'))
                print('WV_MSX_OFFICIAL_HOST_REAL_FRAME PASS',flush=True)
                # Exercise the documented SDK dispatch methods, not direct player calls.
                # This is not a physical-remote or Windows UWP test.
                frame.evaluate('() => { TVXVideoPlugin.setState(TVXVideoState.PAUSED,true); TVXVideoPlugin.applyState(); }')
                frame.wait_for_function('lab.engine.paused && lab.calls.some(c=>c[0]==="pause")')
                for target in (15,5):
                    before=frame.evaluate('lab.engine.drawn')
                    frame.evaluate('target => {TVXVideoPlugin.setPosition(target,false); TVXVideoPlugin.applyPosition()}',target)
                    frame.wait_for_function('({target,before})=>lab.engine.drawn>before && Math.abs(lab.player.getPosition()-target)<=1 && lab.calls.some(c=>c[0]==="setPosition" && c[1]===target)',arg={'target':target,'before':before})
                frame.evaluate('() => {TVXVideoPlugin.setState(TVXVideoState.PLAYING,true); TVXVideoPlugin.applyState()}')
                frame.wait_for_function('!lab.engine.paused && lab.player.getPosition()>5.2')
                print('WV_MSX_OFFICIAL_SDK_DISPATCH_REAL_TS PASS',flush=True)
                frame.evaluate('() => TVXVideoPlugin.stopPlayback()')
                page.wait_for_function('(url)=>!Array.from(document.querySelectorAll("iframe")).some(f=>f.src.split("?")[0]===url)',arg=PLUGIN,timeout=15000)
                print('WV_MSX_OFFICIAL_HOST_UNLOAD PASS',flush=True)
                self.assertEqual(errors,[])
                context.close();browser.close()

if __name__=='__main__':
    unittest.main()

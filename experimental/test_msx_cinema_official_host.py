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
START = ORIGIN + '/__wv_visual_fixture__.json'
EVIDENCE = Path('msx-adapter-evidence')
PLAY = ORIGIN + '/api/device/catalog/play'
RANGE = ORIGIN + '/api/device/cinema-range.ts'
LAB_TOKEN = 'synthetic-native-session-only'
LAB_LAUNCH = 'a'*32
LAB_GRANT = 'A'*43
LAB_SELECTION = {'mode':'m3u','kind':'movie','version':'lab-revision','seq':7}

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
                    'session.js':(ROOT/'msx_cinema_ts_session.cjs','application/javascript'),
                    'launch.js':(ROOT/'msx_cinema_native_launch.cjs','application/javascript'),
                    'mediabunny.mjs':(bundle,'application/javascript'),
                    'ts_transport.mjs':(ROOT/'ts_transport.mjs','application/javascript'),
                    'ts_range_source.mjs':(ROOT/'ts_range_source.mjs','application/javascript'),
                    'ts_languages.mjs':(ROOT/'ts_languages.mjs','application/javascript'),
                    }
            # Explicit content item; never issue a global start action or external link.
            content={'type':'pages','headline':'Cinema — laboratório','cache':False,
                     'pages':[{'items':[{'type':'default','title':'Reproduzir teste Cinema',
                      'layout':'2,2,8,2','focus':True,'action':'video:plugin:'+PLUGIN+'?launch='+LAB_LAUNCH}]}]}
            # MSX default content grid is 12x6; compressed content is 16x8.
            cols,rows=(16,8) if content.get('compress',False) else (12,6)
            for page_data in content['pages']:
                for item in page_data['items']:
                    x,y,w,h=map(int,item['layout'].split(','))
                    self.assertTrue(x>=0 and y>=0 and w>0 and h>0 and x+w<=cols and y+h<=rows,
                                    'Fixture item exceeds MSX content grid: '+item['layout'])
            print('WV_MSX_ADAPTER_ENTRY_GRID PASS',flush=True)
            requests=[];ranges=[];authorizations=[];denials=[];authorized=False
            def api(route):
                nonlocal authorized
                req=route.request
                if req.url==PLAY:
                    payload=req.post_data_json if req.method=='POST' else None
                    expected={'token':LAB_TOKEN,'version':LAB_SELECTION['version'],'seq':LAB_SELECTION['seq'],'relay_ts':True}
                    authorizations.append(payload==expected)
                    if payload!=expected:
                        denials.append('selection');route.fulfill(status=403,body='Denied');return
                    authorized=True
                    route.fulfill(status=200,content_type='application/json',body=json.dumps({'url':RANGE,'relay_ticket':LAB_GRANT}));return
                if req.url!=RANGE or not authorized or req.headers.get('x-wv-media-grant')!=LAB_GRANT:
                    denials.append('grant');route.fulfill(status=403,body='Denied');return
                data=media.read_bytes()
                match=re.fullmatch(r'bytes=(\d+)-(\d+)',req.headers.get('range',''))
                if not match:
                    denials.append('range');route.fulfill(status=416,body='Invalid range');return
                start,end=map(int,match.groups())
                if not 0<=start<=end<len(data):
                    denials.append('range');route.fulfill(status=416,headers={'Content-Range':f'bytes */{len(data)}'},body=b'');return
                ranges.append((start,end))
                route.fulfill(status=206,headers={'Content-Type':'video/mp2t','Content-Range':f'bytes {start}-{end}/{len(data)}','Content-Length':str(end-start+1),'Accept-Ranges':'bytes','Cache-Control':'no-store'},body=data[start:end+1])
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

                headers['Content-Length']=str(end-start+1)
                route.fulfill(status=206 if match else 200,headers=headers,
                              body=b'' if route.request.method=='HEAD' else data[start:end+1])
            EVIDENCE.mkdir(exist_ok=True)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='chromium',args=['--autoplay-policy=no-user-gesture-required'])
                context=browser.new_context(viewport={'width':1280,'height':720})
                # Seed only the top-level test host before rendering. A video iframe must
                # consume the same one-shot context, never receive a fresh copy.
                launch_module=(ROOT/'msx_cinema_native_launch.cjs').read_text()
                seed=json.dumps({'token':LAB_TOKEN,'id':LAB_LAUNCH,'selection':LAB_SELECTION})
                context.add_init_script(script='if(window===window.top && location.origin==='+json.dumps(ORIGIN)+'){'+launch_module+';const args='+seed+';localStorage.setItem("wv_native_token",args.token);WvNativeCinemaLaunch.prepare(localStorage,args.id,args.selection);}')
                page=context.new_page();page.set_default_timeout(25000)
                sdk=[];errors=[]
                page.on('response',lambda r:sdk.append(r.status) if urlsplit(r.url).path=='/js/tvx-plugin.min.js' else None)
                page.on('pageerror',lambda e:errors.append(str(e)))
                # All synthetic API calls are intercepted. Never forward to the public host.
                page.route(ORIGIN+'/api/device/**',api)
                page.route(ORIGIN+PREFIX+'**',fixture)
                # Reuse the entry fixture route already qualified by test_msx_visual.py.
                def start_fixture(route):
                    requests.append('start.json')
                    route.fulfill(status=200,content_type='application/json',body=json.dumps(content),headers={'Access-Control-Allow-Origin':'*','Cache-Control':'no-store'})
                page.route('**/__wv_visual_fixture__*',start_fixture)
                try:
                    page.goto(ORIGIN+'/?'+urlencode({'start':'content:'+START}),wait_until='domcontentloaded',timeout=30000)
                    page.wait_for_function("() => document.body && document.body.innerText.toLowerCase().includes('reproduzir teste cinema')",timeout=25000)
                    self.assertIn('start.json',requests,'MSX did not request the start fixture')
                    page.screenshot(path=str(EVIDENCE/'entry.png'))
                    print('WV_MSX_OFFICIAL_ENTRY_RENDERED PASS',flush=True)
                    self.assertTrue(page.evaluate('(id)=>JSON.parse(localStorage.getItem("wv_native_cinema_launch_v1")||"null")?.id===id',LAB_LAUNCH),'Launch must exist before item selection')
                    # Select the actual visible item; body text alone does not prove focus.
                    item=page.get_by_text(re.compile(r'^reproduzir\s+teste\s+cinema).filter(visible=True)
                    item.wait_for(state='visible',timeout=15000)
                    self.assertEqual(item.count(),1,'Expected one visible playable item')
                    item.click(timeout=10000)
                    print('WV_MSX_OFFICIAL_ITEM_CLICKED PASS',flush=True)
                except Exception:
                    page.screenshot(path=str(EVIDENCE/'entry-failed.png'))
                    print('WV_MSX_OFFICIAL_ENTRY_DIAGNOSTIC',json.dumps({'requests':requests,'body':page.locator('body').inner_text(timeout=3000)[:1200],'errors':errors[:10]},ensure_ascii=False),flush=True)
                    raise
                frame=None
                for _ in range(100):
                    frame=next((f for f in page.frames if f.url.split('?')[0]==PLUGIN),None)
                    if frame:break
                    page.wait_for_timeout(200)
                if frame is None:
                    page.screenshot(path=str(EVIDENCE/'plugin-not-loaded.png'))
                    print('WV_MSX_OFFICIAL_PLUGIN_DIAGNOSTIC',json.dumps({'requests':requests,'frames':[urlsplit(f.url).path for f in page.frames],'errors':errors[:10]},ensure_ascii=False),flush=True)
                self.assertIsNotNone(frame,'MSX did not load the video plugin iframe')
                frame.wait_for_function('window.lab && (lab.failure || (lab.engine && lab.engine.drawn>0 && lab.player.getPosition()>0.2))',timeout=30000)
                self.assertIsNone(frame.evaluate('lab.failure'))
                frame.wait_for_function('lab.calls.some(c=>c[0]==="getUpdateData")')
                lifecycle=frame.evaluate('lab.calls.map(c=>c[0])')
                for name in ('init','ready','play','getUpdateData'):self.assertIn(name,lifecycle)
                self.assertIn('player.html',requests)
                self.assertEqual(authorizations,[True])
                self.assertEqual(denials,[])
                self.assertTrue(ranges)
                self.assertNotIn(LAB_TOKEN,frame.url)
                self.assertNotIn(LAB_GRANT,frame.url)
                self.assertIsNone(page.evaluate('localStorage.getItem("wv_native_cinema_launch_v1")'))
                self.assertEqual(page.evaluate('localStorage.getItem("wv_native_token")'),LAB_TOKEN)
                print('WV_MSX_OFFICIAL_SINGLE_LAUNCH_CONTEXT PASS',flush=True)
                print('WV_MSX_OFFICIAL_AUTHORIZED_RANGE PASS: one synthetic session, grant on every media request',flush=True)
                self.assertTrue(any(s==200 for s in sdk),sdk)
                self.assertTrue(frame.evaluate('Array.from(document.querySelector("canvas").getContext("2d").getImageData(0,0,160,90).data).some((x,i)=>i%4!==3&&x!==0)'))
                page.screenshot(path=str(EVIDENCE/'real-frame.png'))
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
                self.assertEqual(authorizations,[True])
                self.assertEqual(denials,[])
                context.close();browser.close()

if __name__=='__main__':
    unittest.main()
,re.I)).filter(visible=True)
                    item.wait_for(state='visible',timeout=15000)
                    self.assertEqual(item.count(),1,'Expected one visible playable item')
                    item.click(timeout=10000)
                    print('WV_MSX_OFFICIAL_ITEM_CLICKED PASS',flush=True)
                except Exception:
                    page.screenshot(path=str(EVIDENCE/'entry-failed.png'))
                    print('WV_MSX_OFFICIAL_ENTRY_DIAGNOSTIC',json.dumps({'requests':requests,'body':page.locator('body').inner_text(timeout=3000)[:1200],'errors':errors[:10]},ensure_ascii=False),flush=True)
                    raise
                frame=None
                for _ in range(100):
                    frame=next((f for f in page.frames if f.url.split('?')[0]==PLUGIN),None)
                    if frame:break
                    page.wait_for_timeout(200)
                if frame is None:
                    page.screenshot(path=str(EVIDENCE/'plugin-not-loaded.png'))
                    print('WV_MSX_OFFICIAL_PLUGIN_DIAGNOSTIC',json.dumps({'requests':requests,'frames':[urlsplit(f.url).path for f in page.frames],'errors':errors[:10]},ensure_ascii=False),flush=True)
                self.assertIsNotNone(frame,'MSX did not load the video plugin iframe')
                frame.wait_for_function('window.lab && (lab.failure || (lab.engine && lab.engine.drawn>0 && lab.player.getPosition()>0.2))',timeout=30000)
                self.assertIsNone(frame.evaluate('lab.failure'))
                frame.wait_for_function('lab.calls.some(c=>c[0]==="getUpdateData")')
                lifecycle=frame.evaluate('lab.calls.map(c=>c[0])')
                for name in ('init','ready','play','getUpdateData'):self.assertIn(name,lifecycle)
                self.assertIn('player.html',requests)
                self.assertEqual(authorizations,[True])
                self.assertEqual(denials,[])
                self.assertTrue(ranges)
                self.assertNotIn(LAB_TOKEN,frame.url)
                self.assertNotIn(LAB_GRANT,frame.url)
                self.assertIsNone(page.evaluate('localStorage.getItem("wv_native_cinema_launch_v1")'))
                self.assertEqual(page.evaluate('localStorage.getItem("wv_native_token")'),LAB_TOKEN)
                print('WV_MSX_OFFICIAL_SINGLE_LAUNCH_CONTEXT PASS',flush=True)
                print('WV_MSX_OFFICIAL_AUTHORIZED_RANGE PASS: one synthetic session, grant on every media request',flush=True)
                self.assertTrue(any(s==200 for s in sdk),sdk)
                self.assertTrue(frame.evaluate('Array.from(document.querySelector("canvas").getContext("2d").getImageData(0,0,160,90).data).some((x,i)=>i%4!==3&&x!==0)'))
                page.screenshot(path=str(EVIDENCE/'real-frame.png'))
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
                self.assertEqual(authorizations,[True])
                self.assertEqual(denials,[])
                context.close();browser.close()

if __name__=='__main__':
    unittest.main()

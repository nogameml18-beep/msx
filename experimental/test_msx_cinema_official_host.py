"""Official MSX web-host qualification of an isolated Cinema video plugin.
The app and SDK are real; only the test namespace is intercepted. No account,
customer data, production service, or Windows-native claim.
"""
import base64
import contextlib
import http.client
import io
import json
import threading
import time
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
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
        self.qualify_host(auto_launch=False)

    def test_official_host_documented_item_execution(self):
        self.qualify_host(auto_launch=True)

    def test_official_host_real_handler(self):
        self.qualify_host(auto_launch=False, real_backend=True)

    def test_official_host_real_handler_resume(self):
        self.qualify_host(auto_launch=False, real_backend=True, resume_position=20)

    def test_official_host_rejects_profile_change(self):
        self.qualify_host(auto_launch=False, real_backend=True, resume_position=20, switch_profile=True)

    def test_official_host_missing_decoder(self):
        self.qualify_host(auto_launch=False, real_backend=True, missing_decoder=True)

    def qualify_host(self, auto_launch, real_backend=False, resume_position=None, switch_profile=False, missing_decoder=False):
        evidence_suffix='missing-decoder' if missing_decoder else ('profile-change' if switch_profile else ('real-handler-resume' if resume_position is not None else ('real-handler' if real_backend else ('auto' if auto_launch else 'manual'))))
        selection=dict(LAB_SELECTION)
        bundle=Path(os.environ['WV_MEDIABUNNY_BUNDLE'])
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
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
            real_grants=[]
            if real_backend:
                import cinema_homologation as h
                import cinema_http_transport as transport
                import server
                grants=transport.PilotGrants()
                from catalog_jobs import CatalogJobs
                source='http://fixture.invalid/movie/user/fake/1.ts'
                catalog_url='https://fixture.invalid/catalog'
                @contextlib.contextmanager
                def synthetic_catalog(url):
                    self.assertEqual(url,catalog_url)
                    # Real importer and SQLite index; only the provider response is synthetic.
                    payload='#EXTM3U\n'+''.join('#EXTINF:-1 group-title="Filmes",Outro filme '+str(i)+'\nhttp://fixture.invalid/movie/user/fake/other'+str(i)+'.ts\n' for i in range(1,7))
                    payload+='#EXTINF:-1 group-title="Filmes",Filme teste\n'+source+'\n'
                    yield io.BytesIO(payload.encode())
                env={**h._EXPECTED,'WV_SHORT_TEST_HOST':'1','WV_CINEMA_TS_HOMOLOGATION':'1','WV_HTTP_TS_PILOT':'1','RAILWAY_PUBLIC_DOMAIN':h.HOST}
                # SourceVault requires a key under the simulated Railway identity.
                # Generate a fresh 32-byte key exclusively for this disposable fixture.
                env['WV_SOURCE_KEY']=base64.urlsafe_b64encode(os.urandom(32)).decode('ascii')
                stack.enter_context(patch.dict(os.environ,env))
                catalog=CatalogJobs(Path(tmp)/'catalog.sqlite3',opener=synthetic_catalog)
                stack.callback(catalog.close)
                imported=catalog.enqueue('FIXTURE',catalog_url)
                self.assertTrue(catalog.process_one())
                self.assertEqual(catalog.status('FIXTURE',imported['id'])['state'],'ready')
                self.assertEqual(catalog.selected_owner('FIXTURE'),'FIXTURE')
                result=catalog.store.page('FIXTURE',kind='movie',query='Filme teste')
                self.assertEqual(len(result['items']),1)
                item=result['items'][0]
                self.assertEqual(item['seq'],7)
                selection={'mode':'m3u','kind':item['kind'],'version':result['version'],'seq':item['seq']}
                self.assertEqual(catalog.store.playback_url('FIXTURE',selection['version'],selection['seq']),source)
                print('WV_MSX_REAL_IMPORTED_CATALOG_SELECTION PASS',flush=True)
                panel_password=base64.urlsafe_b64encode(os.urandom(24)).decode('ascii')
                stack.enter_context(patch.multiple(server,DB=Path(tmp)/'official-fixture.sqlite3',RAILWAY=True,PUBLIC='',PUBLIC_ORIGINS={h.SHORT_HOST:h.SHORT_ORIGIN},TS_PILOT=grants,CATALOG_V3=catalog,PASSWORD=panel_password,SESSIONS={},ATTEMPTS={}))
                server.init()
                with server.connect() as db:
                    now=int(time.time())
                    db.execute('INSERT INTO devices(code,tokenhash,expires,seen) VALUES(?,?,?,?)',('FIXTURE',server.digest(LAB_TOKEN),now+3600,now))
                @contextlib.contextmanager
                def upstream(url,range_header):
                    self.assertEqual(url,source)
                    match=re.fullmatch(r'bytes=(\d+)-(\d+)',range_header)
                    self.assertIsNotNone(match)
                    data=media.read_bytes()
                    start,end=map(int,match.groups())
                    end=min(end,len(data)-1)
                    self.assertTrue(0<=start<=end<len(data))
                    class Reply(io.BytesIO):
                        def getheaders(self):return [('ETag','"official-fixture-validator"')]
                    yield Reply(data[start:end+1]),(start,end,len(data))
                stack.enter_context(patch.object(transport,'open_range',side_effect=upstream))
                listener=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
                thread=threading.Thread(target=listener.serve_forever,daemon=True);thread.start()
                stack.callback(listener.server_close);stack.callback(thread.join,2);stack.callback(listener.shutdown)
                def loopback(path,payload=None,extra_headers=None):
                    # Real API calls against this test's disposable server only.
                    headers={'Host':h.SHORT_HOST,'Origin':h.SHORT_ORIGIN}
                    headers.update(extra_headers or {})
                    body=None
                    if payload is not None:
                        headers['Content-Type']='application/json';body=json.dumps(payload)
                    conn=http.client.HTTPConnection('127.0.0.1',listener.server_port,timeout=10)
                    try:
                        conn.request('GET' if payload is None else 'POST',path,body=body,headers=headers)
                        reply=conn.getresponse()
                        return reply.status,reply.getheader('Set-Cookie',''),reply.read()
                    finally:conn.close()
                status,_,data=loopback('/api/device/status',{'token':LAB_TOKEN})
                self.assertEqual(status,200)
                fixture_status=json.loads(data)
                self.assertEqual(fixture_status['status'],'active')
                self.assertTrue(fixture_status['catalog_ready'])
                self.assertEqual(fixture_status['revision'],selection['version'])
                self.assertEqual(fixture_status['catalog_mode'],selection['mode'])
                self.assertEqual(fixture_status['playlist_id'],catalog.selected_owner('FIXTURE'))
                def forward_real(route):
                    # Test-only origin bridge: browser stays on the official web host;
                    # only the two exact API paths are forwarded to loopback.
                    req=route.request
                    target=urlsplit(req.url)
                    if req.url not in (PLAY,RANGE) or (req.url==PLAY and req.method!='POST') or (req.url==RANGE and req.method!='GET'):
                        denials.append('unexpected request');route.fulfill(status=403,body='Denied');return
                    headers={'Host':h.SHORT_HOST,'Origin':h.SHORT_ORIGIN}
                    body=None
                    if req.url==PLAY:
                        expected={'token':LAB_TOKEN,'version':selection['version'],'seq':selection['seq'],'relay_ts':True}
                        authorizations.append(req.post_data_json==expected)
                        self.assertEqual(req.post_data_json,expected)
                        headers['Content-Type']='application/json';body=json.dumps(req.post_data_json)
                    else:
                        supplied=req.headers.get('x-wv-media-grant','')
                        self.assertEqual(len(real_grants),len(authorizations))
                        self.assertTrue(supplied==real_grants[-1],'Range must carry the current server-issued grant')
                        headers.update({'Range':req.headers.get('range',''),'X-WV-Media-Grant':supplied})
                    conn=http.client.HTTPConnection('127.0.0.1',listener.server_port,timeout=10)
                    try:
                        conn.request(req.method,target.path,body=body,headers=headers)
                        response=conn.getresponse();status=response.status;data=response.read()
                        result_headers={k:v for k,v in response.getheaders() if k.lower() in ('content-type','content-range','accept-ranges','cache-control','etag')}
                    finally:conn.close()
                    if req.url==PLAY:
                        self.assertEqual(status,200,'Real handler rejected the fixture selection')
                        result=json.loads(data)
                        self.assertEqual(result['url'],h.SHORT_ORIGIN+'/api/device/cinema-range.ts')
                        self.assertRegex(result['relay_ticket'],r'^[A-Za-z0-9_-]{43}$')
                        real_grants.append(result['relay_ticket'])
                        # Translate only the known origin for this isolated web fixture.
                        result['url']=RANGE;data=json.dumps(result).encode()
                    else:
                        self.assertEqual(status,206,'Real handler rejected authorized Range')
                        ranges.append(headers['Range'])
                    route.fulfill(status=status,headers=result_headers,body=data)
            def api(route):
                nonlocal authorized
                req=route.request
                if req.url==PLAY:
                    payload=req.post_data_json if req.method=='POST' else None
                    expected={'token':LAB_TOKEN,'version':selection['version'],'seq':selection['seq'],'relay_ts':True}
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
                seed=json.dumps({'token':LAB_TOKEN,'id':LAB_LAUNCH,'selection':selection})
                preparation='WvNativeCinemaLaunch.prepare(localStorage,args.id,args.selection);'
                if resume_position is not None:
                    fixture_context={'device':fixture_status['code'],'list':fixture_status['playlist_id'],'version':fixture_status['revision'],'mode':fixture_status['catalog_mode']}
                    profile_scope=json.dumps([fixture_context['device'],fixture_context['list'],fixture_context['version'],fixture_context['mode'],'profile-a'],separators=(',',':'))
                    other_scope=json.dumps([fixture_context['device'],fixture_context['list'],fixture_context['version'],fixture_context['mode'],'profile-b'],separators=(',',':'))
                    profiles={'selected':'profile-a','profiles':[{'id':'principal','name':'Principal'},{'id':'profile-a','name':'Perfil A'},{'id':'profile-b','name':'Perfil B'}]}
                    history=[{'scope':profile_scope,'rows':[{'key':'m|7','kind':'movie','position':resume_position,'duration':36}]},{'scope':other_scope,'rows':[{'key':'m|7','kind':'movie','position':11,'duration':36}]}]
                    preparation=('const ctx='+json.dumps(fixture_context)+';const scope='+json.dumps(profile_scope)+';'
                        +'localStorage.setItem("__wv_lab_catalog_context_v1",JSON.stringify(ctx));'
                        +'localStorage.setItem("wv_native_profiles_v1:"+ctx.device,'+json.dumps(json.dumps(profiles))+');'
                        +'localStorage.setItem("wv_native_history_v1",'+json.dumps(json.dumps(history))+');'
                        +'WvNativeCinemaLaunch.prepareCatalog({storage:localStorage,id:args.id,item:{kind:"movie",seq:args.selection.seq,name:"Filme teste"},'
                        +'getContext:()=>({active:true,scope,mode:ctx.mode,version:ctx.version}),request:()=>{throw Error("unexpected catalogue call")}})'
                        +'.catch(e=>{window.__wvLabPrepareFailure=e.message});')
                context.add_init_script(script='if(window===window.top && location.origin==='+json.dumps(ORIGIN)+' && !sessionStorage.getItem("__wv_lab_seeded")){sessionStorage.setItem("__wv_lab_seeded","1");'+launch_module+';const args='+seed+';localStorage.setItem("wv_native_token",args.token);'+preparation+'}')
                if missing_decoder:
                    context.add_init_script(script='if(window!==window.top && location.pathname==='+json.dumps(urlsplit(PLUGIN).path)+'){Object.defineProperty(window,"VideoDecoder",{value:undefined,configurable:true});}')
                page=context.new_page();page.set_default_timeout(25000)
                sdk=[];errors=[]
                page.on('response',lambda r:sdk.append(r.status) if urlsplit(r.url).path=='/js/tvx-plugin.min.js' else None)
                page.on('pageerror',lambda e:errors.append(str(e)))
                # All synthetic API calls are intercepted. Never forward to the public host.
                page.route(ORIGIN+'/api/device/**',forward_real if real_backend else api)
                page.route(ORIGIN+PREFIX+'**',fixture)
                # Reuse the entry fixture route already qualified by test_msx_visual.py.
                def start_fixture(route):
                    requests.append('start.json')
                    route.fulfill(status=200,content_type='application/json',body=json.dumps(content),headers={'Access-Control-Allow-Origin':'*','Cache-Control':'no-store'})
                page.route('**/__wv_visual_fixture__*',start_fixture)
                try:
                    start='content:'+START
                    if auto_launch:
                        # Documented MSX focus separator, only in this isolated fixture.
                        # This is not a user input or physical remote qualification.
                        page.goto(ORIGIN+'/?'+urlencode({'start':start+'>index:0>execute'}),wait_until='domcontentloaded',timeout=30000)
                        page.wait_for_function("() => document.body && document.body.innerText.toLowerCase().includes('reproduzir teste cinema') || document.querySelector('iframe')",timeout=25000)
                        self.assertIn('start.json',requests)
                        print('WV_MSX_DOCUMENTED_ITEM_EXECUTION_REQUESTED',flush=True)
                    else:
                        # Focus the item without executing it; then send actual
                        # keyboard input in the documented remote-only mode.
                        page.goto(ORIGIN+'/?'+urlencode({'start':start+'>index:0','remote':0,'pointer':0,'input':1,'animate':0}),wait_until='domcontentloaded',timeout=30000)
                        item=page.get_by_text('Reproduzir teste Cinema',exact=True).filter(visible=True)
                        item.wait_for(state='visible',timeout=25000)
                        self.assertEqual(item.count(),1)
                        self.assertIn('start.json',requests)
                        self.assertTrue(page.evaluate('(id)=>JSON.parse(localStorage.getItem("wv_native_cinema_launch_v1")||"null")?.id===id',LAB_LAUNCH))
                        self.assertEqual(authorizations,[],'Focus alone must not authorize playback')
                        self.assertFalse(any(f.url.split('?')[0]==PLUGIN for f in page.frames),'Focus alone must not open the player')
                        page.screenshot(path=str(EVIDENCE/f'entry-{evidence_suffix}.png'))
                        print('WV_MSX_OFFICIAL_ENTRY_FOCUSED_NO_PLAYBACK PASS',flush=True)
                        if switch_profile:
                            page.evaluate('()=>{const k="wv_native_profiles_v1:FIXTURE";const p=JSON.parse(localStorage.getItem(k));p.selected="profile-b";localStorage.setItem(k,JSON.stringify(p))}')
                        page.keyboard.press('Enter')
                        print('WV_MSX_OFFICIAL_KEY_SENT',flush=True)
                except Exception:
                    page.screenshot(path=str(EVIDENCE/f'entry-failed-{evidence_suffix}.png'))
                    print('WV_MSX_OFFICIAL_ENTRY_DIAGNOSTIC',json.dumps({'requests':requests,'body':page.locator('body').inner_text(timeout=3000)[:1200],'errors':errors[:10]},ensure_ascii=False),flush=True)
                    raise
                frame=None
                for _ in range(100):
                    frame=next((f for f in page.frames if f.url.split('?')[0]==PLUGIN),None)
                    if frame:break
                    page.wait_for_timeout(200)
                if frame is None:
                    page.screenshot(path=str(EVIDENCE/f'plugin-not-loaded-{evidence_suffix}.png'))
                    print('WV_MSX_OFFICIAL_PLUGIN_DIAGNOSTIC',json.dumps({'requests':requests,'frames':[urlsplit(f.url).path for f in page.frames],'errors':errors[:10]},ensure_ascii=False),flush=True)
                self.assertIsNotNone(frame,'MSX did not load the video plugin iframe')
                if missing_decoder:
                    frame.wait_for_function('window.lab && lab.failure',timeout=15000)
                    self.assertEqual(frame.evaluate('lab.failure'),'Error: CINEMA_CAPABILITY_UNAVAILABLE')
                    self.assertEqual(authorizations,[])
                    self.assertEqual(ranges,[])
                    self.assertEqual(real_grants,[])
                    self.assertIsNone(page.evaluate('localStorage.getItem("wv_native_cinema_launch_v1")'))
                    self.assertEqual(page.evaluate('localStorage.getItem("wv_native_token")'),LAB_TOKEN)
                    notice=frame.locator('#cinema-unavailable')
                    notice.wait_for(state='visible')
                    self.assertIn('Nenhum outro motor será usado',notice.inner_text())
                    page.screenshot(path=str(EVIDENCE/'missing-decoder.png'))
                    print('WV_MSX_OFFICIAL_MISSING_DECODER_NO_AUTHORIZATION PASS',flush=True)
                    context.close();browser.close()
                    return
                if switch_profile:
                    frame.wait_for_function('window.lab && lab.failure',timeout=15000)
                    self.assertEqual(frame.evaluate('lab.failure'),'Error: CATALOG_CHANGED')
                    self.assertEqual(authorizations,[])
                    self.assertEqual(ranges,[])
                    self.assertIsNone(page.evaluate('localStorage.getItem("wv_native_cinema_launch_v1")'))
                    print('WV_MSX_OFFICIAL_PROFILE_CHANGE_NO_AUTHORIZATION PASS',flush=True)
                    context.close();browser.close()
                    return
                frame.wait_for_function('window.lab && (lab.failure || (lab.engine && lab.engine.drawn>0 && lab.player.getPosition()>0.2))',timeout=30000)
                self.assertIsNone(frame.evaluate('lab.failure'))
                if resume_position is not None:
                    frame.wait_for_function('p=>lab.player.getPosition()>=p-1 && lab.engine.drawn>0',arg=resume_position)
                    self.assertAlmostEqual(frame.evaluate('lab.player.getPosition()'),resume_position,delta=2)
                    self.assertTrue(frame.evaluate('lab.calls.filter(c=>c[0]==="ready").length===1'))
                    self.assertIsNone(page.evaluate('window.__wvLabPrepareFailure||null'))
                    self.assertEqual(json.loads(page.evaluate('localStorage.getItem("wv_native_history_v1")')),history)
                    print('WV_MSX_OFFICIAL_NATIVE_PROFILE_HISTORY_RESUME PASS',flush=True)
                frame.wait_for_function('lab.calls.some(c=>c[0]==="getUpdateData")')
                lifecycle=frame.evaluate('lab.calls.map(c=>c[0])')
                for name in ('init','ready','play','getUpdateData'):self.assertIn(name,lifecycle)
                self.assertIn('player.html',requests)
                self.assertEqual(authorizations,[True])
                self.assertEqual(denials,[])
                self.assertTrue(ranges)
                self.assertNotIn(LAB_TOKEN,frame.url)
                self.assertNotIn(LAB_GRANT,frame.url)
                if real_backend:
                    self.assertEqual(len(real_grants),1)
                    self.assertFalse(real_grants[0] in frame.url,'Grant must not appear in iframe URL')
                    with server.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
                    print('WV_MSX_OFFICIAL_REAL_HANDLER_AUTHORIZED_MEDIA PASS',flush=True)
                self.assertIsNone(page.evaluate('localStorage.getItem("wv_native_cinema_launch_v1")'))
                self.assertEqual(page.evaluate('localStorage.getItem("wv_native_token")'),LAB_TOKEN)
                print('WV_MSX_OFFICIAL_SINGLE_LAUNCH_CONTEXT PASS',flush=True)
                print('WV_MSX_OFFICIAL_AUTHORIZED_RANGE PASS: one synthetic session, grant on every media request',flush=True)
                self.assertTrue(any(s==200 for s in sdk),sdk)
                self.assertTrue(frame.evaluate('Array.from(document.querySelector("canvas").getContext("2d").getImageData(0,0,160,90).data).some((x,i)=>i%4!==3&&x!==0)'))
                page.screenshot(path=str(EVIDENCE/f'real-frame-{evidence_suffix}.png'))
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
                if resume_position is not None:
                    # Pause and save a real frame, then seek to another position.
                    # Confirmed seek must persist before the host can remove the iframe.
                    # The history assertion remains after actual SDK stop/unload.
                    frame.evaluate('() => { TVXVideoPlugin.setState(TVXVideoState.PAUSED,true); TVXVideoPlugin.applyState(); }')
                    frame.wait_for_function('lab.engine.paused')
                    frame.evaluate('() => {TVXVideoPlugin.setPosition(24,false); TVXVideoPlugin.applyPosition()}')
                    frame.wait_for_function('Math.abs(lab.player.getPosition()-24)<=1 && lab.calls.some(c=>c[0]==="setPosition" && c[1]===24)')
                    expected_position=frame.evaluate('Math.floor(lab.engine.confirmedPosition)')
                    page.wait_for_function('({scope,p})=>JSON.parse(localStorage.getItem("wv_native_history_v1")||"[]").some(b=>b.scope===scope&&b.rows.some(r=>r.key==="m|7"&&r.position===p))',arg={'scope':profile_scope,'p':expected_position},timeout=5000)
                    print('WV_MSX_OFFICIAL_CONFIRMED_SEEK_DURABLE PASS',flush=True)
                frame.evaluate('() => TVXVideoPlugin.stopPlayback()')
                page.wait_for_function('(url)=>!Array.from(document.querySelectorAll("iframe")).some(f=>f.src.split("?")[0]===url)',arg=PLUGIN,timeout=15000)
                if resume_position is not None:
                    saved=json.loads(page.evaluate('localStorage.getItem("wv_native_history_v1")'))
                    saved_rows=next(b['rows'] for b in saved if b['scope']==profile_scope)
                    self.assertEqual(len(saved_rows),1)
                    self.assertEqual(saved_rows[0]['position'],expected_position)
                    self.assertEqual(saved_rows[0]['key'],'m|7')
                    self.assertEqual(saved_rows[0]['name'],'Filme teste')
                    self.assertEqual(next(b for b in saved if b['scope']==other_scope),history[1])
                    recent=json.loads(page.evaluate('localStorage.getItem("wv_native_recent_v1")'))
                    self.assertEqual(recent[0]['rows'][0]['position'],expected_position)
                    self.assertFalse(recent[0]['rows'][0]['completed'])
                    print('WV_MSX_OFFICIAL_STOP_HISTORY_CHECKPOINT PASS',flush=True)
                    # While the video is closed, revoke the existing device via the
                    # authenticated panel, not a DB update or a simulated status.
                    status,cookie,data=loopback('/api/admin/login',{'email':'panel-fixture@example.invalid','password':panel_password})
                    self.assertEqual(status,200)
                    self.assertTrue(json.loads(data)['ok'])
                    self.assertTrue(cookie.startswith('wv_session='))
                    admin={'Cookie':cookie.split(';',1)[0]}
                    status,_,data=loopback('/api/admin/update',{'action':'block','code':fixture_status['code']},admin)
                    self.assertEqual(status,200)
                    self.assertTrue(json.loads(data)['ok'])
                    status,_,data=loopback('/api/device/status',{'token':LAB_TOKEN})
                    self.assertEqual(status,200)
                    blocked=json.loads(data)
                    self.assertEqual(blocked['code'],fixture_status['code'])
                    self.assertEqual(blocked['status'],'blocked')
                    self.assertFalse(blocked['catalog_ready'])
                    payload={'token':LAB_TOKEN,'version':selection['version'],'seq':selection['seq'],'relay_ts':True}
                    self.assertEqual(loopback('/api/device/catalog/play',payload)[0],403,'Blocked session must not acquire media')
                    self.assertEqual(loopback('/api/device/cinema-range.ts',extra_headers={'Range':'bytes=0-99','X-WV-Media-Grant':real_grants[0]})[0],403,'Existing media grant must not work while blocked')
                    self.assertEqual(page.evaluate('localStorage.getItem("wv_native_token")'),LAB_TOKEN)
                    self.assertEqual(json.loads(page.evaluate('localStorage.getItem("wv_native_history_v1")')),saved)
                    self.assertEqual(json.loads(page.evaluate('localStorage.getItem("wv_native_recent_v1")')),recent)
                    print('WV_MSX_OFFICIAL_PANEL_BLOCK_DENIES_CINEMA_PASS',flush=True)
                    status,_,data=loopback('/api/admin/update',{'action':'unblock','code':fixture_status['code']},admin)
                    self.assertEqual(status,200)
                    self.assertTrue(json.loads(data)['ok'])
                    status,_,data=loopback('/api/device/status',{'token':LAB_TOKEN})
                    self.assertEqual(status,200)
                    restored=json.loads(data)
                    self.assertEqual(restored['status'],'active')
                    self.assertTrue(restored['catalog_ready'])
                    for key in ('code','revision','playlist_id','catalog_mode','expires'):
                        self.assertEqual(restored[key],fixture_status[key],key)
                    with server.connect() as db:
                        devices=db.execute('SELECT code,tokenhash FROM devices').fetchall()
                        self.assertEqual([(r['code'],r['tokenhash']) for r in devices],[(fixture_status['code'],server.digest(LAB_TOKEN))])
                    print('WV_MSX_OFFICIAL_PANEL_UNBLOCK_SAME_CATALOG_SESSION_PASS',flush=True)
                    # Re-open using the actual history written above, not a new fixture.
                    # Keep the same origin, browser session, token, profile and catalogue.
                    second_launch='b'*32
                    self.assertIsNone(page.evaluate('localStorage.getItem("wv_native_cinema_launch_v1")'))
                    self.assertEqual(page.evaluate('localStorage.getItem("wv_native_token")'),LAB_TOKEN)
                    prepared=page.evaluate("""async ({id,seq})=>{
                        const getContext=()=>{
                            const ctx=JSON.parse(localStorage.getItem("__wv_lab_catalog_context_v1"));
                            const profiles=JSON.parse(localStorage.getItem("wv_native_profiles_v1:"+ctx.device));
                            return {active:true,scope:JSON.stringify([ctx.device,ctx.list,ctx.version,ctx.mode,profiles.selected]),mode:ctx.mode,version:ctx.version};
                        };
                        await WvNativeCinemaLaunch.prepareCatalog({storage:localStorage,id,item:{kind:"movie",seq,name:"Filme teste"},getContext,request:()=>{throw Error("unexpected catalogue call")}});
                        return JSON.parse(localStorage.getItem("wv_native_cinema_launch_v1"));
                    }""",{'id':second_launch,'seq':selection['seq']})
                    self.assertEqual(prepared['scope'],profile_scope)
                    self.assertEqual(prepared['resumePosition'],expected_position)
                    content['pages'][0]['items'][0]['action']='video:plugin:'+PLUGIN+'?launch='+second_launch
                    page.reload(wait_until='domcontentloaded',timeout=30000)
                    page.get_by_text('Reproduzir teste Cinema',exact=True).filter(visible=True).wait_for(state='visible',timeout=25000)
                    self.assertEqual(authorizations,[True],'Reload/focus must not authorize a second playback')
                    self.assertEqual(json.loads(page.evaluate('localStorage.getItem("wv_native_history_v1")')),saved)
                    self.assertEqual(page.evaluate('localStorage.getItem("wv_native_token")'),LAB_TOKEN)
                    self.assertEqual(page.evaluate('JSON.parse(localStorage.getItem("wv_native_cinema_launch_v1")).id'),second_launch)
                    page.keyboard.press('Enter')
                    second=None
                    for _ in range(125):
                        second=next((f for f in page.frames if f.url.split('?')[0]==PLUGIN and parse_qs(urlsplit(f.url).query).get('launch')==[second_launch]),None)
                        if second:break
                        page.wait_for_timeout(200)
                    self.assertIsNotNone(second,'MSX did not reopen the new one-shot launch')
                    second.wait_for_function('p=>window.lab && (lab.failure || (lab.engine && lab.engine.drawn>0 && lab.engine.confirmedPosition>=p-1))',arg=expected_position,timeout=30000)
                    self.assertIsNone(second.evaluate('lab.failure'))
                    self.assertAlmostEqual(second.evaluate('lab.engine.confirmedPosition'),expected_position,delta=2)
                    self.assertEqual(authorizations,[True,True])
                    self.assertEqual(len(real_grants),2)
                    self.assertNotEqual(real_grants[0],real_grants[1])
                    self.assertIsNone(page.evaluate('localStorage.getItem("wv_native_cinema_launch_v1")'))
                    with server.connect() as db:
                        self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
                    page.screenshot(path=str(EVIDENCE/'reopened-saved-checkpoint.png'))
                    second.evaluate('() => TVXVideoPlugin.stopPlayback()')
                    page.wait_for_function('(url)=>!Array.from(document.querySelectorAll("iframe")).some(f=>f.src.split("?")[0]===url)',arg=PLUGIN,timeout=15000)
                    self.assertEqual(page.evaluate('localStorage.getItem("wv_native_token")'),LAB_TOKEN)
                    self.assertEqual(next(b for b in json.loads(page.evaluate('localStorage.getItem("wv_native_history_v1")')) if b['scope']==other_scope),history[1])
                    print('WV_MSX_OFFICIAL_REOPEN_SAVED_CHECKPOINT_SAME_SESSION PASS',flush=True)
                print('WV_MSX_OFFICIAL_HOST_UNLOAD PASS',flush=True)
                self.assertEqual(errors,[])
                self.assertEqual(authorizations,[True,True] if resume_position is not None else [True])
                self.assertEqual(denials,[])
                context.close();browser.close()

if __name__=='__main__':
    unittest.main()

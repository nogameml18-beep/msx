"""Isolated browser qualification for the actual Cinema HTTPS gateway.
Real generated video, real HTTP/TLS origin and TLS frontend. Only DNS/socket routing
to the local fixture is substituted; no external providers or customer credentials.
"""
import contextlib
import http.server
import io
import json
import os
import re
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
import server
import cinema_candidate
import cinema_http_transport as ts
import hls_http_transport as hls
from catalog_jobs import CatalogJobs
from test_browser_player import provider
from test_vod_formats import generate

class GatewayBrowser(unittest.TestCase):
    def test_epg_cache_and_inflight_reuse(self):
        html=server.ASSETS['tv.html']
        code=html[html.index('var liveEpgCache='):html.index('function openLiveEpg()')]
        harness=r"""
const assert=require('node:assert/strict');
let now=100000,liveZapScope={token:'fixture'},requests=[],draws=[];
Date.now=()=>now;
function liveZapValid(){return true}
function normalizeLiveInfo(rows){return rows}
function boundedCheck(path,data){return new Promise(resolve=>requests.push({data,resolve}))}
function job(key,label,scope=liveZapScope,valid=()=>true){return {key,scope,item:{version:'v',category:'c',id:key},valid,draw:rows=>draws.push([label,rows])}}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 queueLiveEpg(job('a','old'));queueLiveEpg(job('b','b'));queueLiveEpg(job('c','c'));pumpLiveEpg();
 assert.equal(requests.length,2);
 queueLiveEpg(job('a','new'));pumpLiveEpg();
 assert.equal(requests.length,2);
 requests[0].resolve([{title:'News'}]);await flush();
 assert.deepEqual(draws,[['new',[{title:'News'}]]]);
 assert.equal(requests.length,3);
 assert.ok(cachedLiveEpg('a'));
 requests[1].resolve([]);requests[2].resolve([]);await flush();
 assert.equal(liveEpgInFlight,0);
 queueLiveEpg(job('d','oldscope'));pumpLiveEpg();
 liveZapScope={token:'new'};liveEpgCache=Object.create(null);liveEpgPending=Object.create(null);
 queueLiveEpg(job('d','newscope'));pumpLiveEpg();
 requests[3].resolve([{title:'Old scope'}]);await flush();
 assert.equal(cachedLiveEpg('d'),undefined);
 assert.ok(liveEpgPending.d);
 requests[4].resolve([{title:'New scope'}]);await flush();
 assert.deepEqual(cachedLiveEpg('d').rows,[{title:'New scope'}]);
 assert.equal(liveEpgInFlight,0);
 for(let i=0;i<60;i++){now++;storeLiveEpg('k'+i,[])}
 assert.equal(Object.keys(liveEpgCache).length,48);
 assert.equal(cachedLiveEpg('k0'),undefined);
 assert.ok(cachedLiveEpg('k59'));
 now+=60000;assert.equal(cachedLiveEpg('k59'),undefined);
 assert.equal(Object.keys(liveEpgCache).length,0);
 console.log('WV_EPG_BOUNDED_CACHE_AND_REUSE PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        # The scheduler and helpers are extracted from the actual embedded app.
        result=subprocess.run(['node','-e',code+'\n'+harness],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('WV_EPG_BOUNDED_CACHE_AND_REUSE PASS',result.stdout)
        print(result.stdout.strip(),flush=True)

    def test_four_transports(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            folder=Path(tmp)
            homologation=os.environ.get('WV_HOMOLOGATION_IMAGE_E2E')=='1'
            if homologation:
                from cinema_homologation import SHORT_HOST, SHORT_ORIGIN, eligible
                self.assertEqual(Path(server.__file__).resolve(),Path('/app/server.py'))
                self.assertTrue(server.RAILWAY and server.TS_PILOT is not None and server.HLS_PILOT is not None)
                self.assertTrue(eligible(os.environ,server.PUBLIC_ORIGINS,[SHORT_HOST]))
                self.assertEqual(os.environ.get('WV_CINEMA_TS_CANDIDATE'),'0')
            generate(folder)
            cert,key=folder/'cert.pem',folder/'key.pem'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=provider.invalid','-addext','subjectAltName=DNS:provider.invalid,IP:127.0.0.1','-keyout',str(key),'-out',str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            tls_context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls_context.load_cert_chain(cert,key)
            trusted=ssl.create_default_context(cafile=str(cert))
            origin_events=[]
            class Origin(http.server.BaseHTTPRequestHandler):
                def log_message(self,*args):pass
                def do_GET(self):
                    path=urlsplit(self.path).path
                    name=path.rsplit('/',1)[-1]
                    if name=='2.ts' or name=='4.ts':name='direct.ts'
                    if name=='5.mp4':name='high.mp4'
                    if path.startswith('/live/') and name.endswith('.m3u8'):name='live.m3u8'
                    if path.startswith('/live/') and re.fullmatch(r'[234]\.ts',name):name='direct.ts'
                    if name=='1.m3u8' or name=='3.m3u8':name='master.m3u8'
                    if not re.fullmatch(r'(?:master|low|high|direct|live)(?:-\d{3})?\.(?:m3u8|ts|mp4)',name):
                        self.send_error(404);return
                    data=(folder/name).read_bytes()
                    start,end=0,len(data)-1
                    header=self.headers.get('Range','')
                    if header:
                        match=re.fullmatch(r'bytes=(\d+)-(\d*)',header)
                        if not match:self.send_error(416);return
                        start,end=int(match[1]),min(end,int(match[2])) if match[2] else end
                        if start>end:self.send_error(416);return
                    origin_events.append(('https' if isinstance(self.connection,ssl.SSLSocket) else 'http',name,bool(header)))
                    self.send_response(206 if header else 200)
                    self.send_header('Content-Type','application/vnd.apple.mpegurl' if name.endswith('.m3u8') else 'video/mp4' if name.endswith('.mp4') else 'video/mp2t')
                    self.send_header('Content-Length',str(end-start+1))
                    if header:self.send_header('Content-Range',f'bytes {start}-{end}/{len(data)}')
                    self.end_headers()
                    try:self.wfile.write(data[start:end+1])
                    except (BrokenPipeError,ConnectionResetError):pass
            def listener(handler,tls=False,port=0):
                cls=server.BoundedHTTPServer if homologation and handler is server.Handler else http.server.ThreadingHTTPServer
                srv=cls(('127.0.0.1',port),handler)
                if tls:srv.socket=tls_context.wrap_socket(srv.socket,server_side=True)
                thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
                stack.callback(srv.server_close);stack.callback(thread.join,2);stack.callback(srv.shutdown)
                return srv
            plain=listener(Origin);secure=listener(Origin,True)
            original_connect=socket.create_connection
            def routed(address,*args,**kwargs):
                if address[0]=='93.184.216.34':
                    return original_connect(('127.0.0.1',plain.server_port if address[1]==80 else secure.server_port),*args,**kwargs)
                return original_connect(address,*args,**kwargs)
            # Only the known fixture host can be resolved in the mocked upstream resolver.
            def addresses(host,port):
                if host!='provider.invalid' or port not in (80,443):raise ValueError('Unexpected origin')
                return '93.184.216.34'
            stack.enter_context(patch.object(ts,'public_addresses',addresses))
            stack.enter_context(patch.object(hls,'public_addresses',addresses))
            stack.enter_context(patch.object(socket,'create_connection',routed))
            stack.enter_context(patch.object(ssl,'create_default_context',return_value=trusted))
            fixture_state=dict(DB=folder/'legacy.sqlite3',PASSWORD='fixture-test-password',ADMIN_EMAIL='admin@example.invalid')
            if not homologation:fixture_state.update(RAILWAY=False,PUBLIC='',PUBLIC_ORIGINS={},TS_PILOT=ts.PilotGrants(),HLS_PILOT=hls.HlsSessions())
            stack.enter_context(patch.multiple(server,**fixture_state))
            server.SESSIONS.clear();server.ATTEMPTS.clear();server.init()
            @contextlib.contextmanager
            def catalog(url):
                with provider(url) as source: rows=json.load(source)
                action=parse_qs(urlsplit(url).query).get('action')
                if action==['get_live_categories']:
                    rows.append({'category_id':'2','category_name':'ZZ Laboratorio'})
                elif action==['get_live_streams']:
                    # Distinct Xtream category, returned by the synthetic provider API.
                    # Keep the original three channels in category 1 unchanged.
                    rows.extend({'stream_id':100+n,'category_id':'2','name':f'Canal Lab {n:03d}'} for n in range(1,66))
                if action==['get_vod_streams']:
                    for row in rows:
                        if row['stream_id'] in (1,2,3,4):
                            row['container_extension']='m3u8' if row['stream_id'] in (1,3) else 'ts'
                        if row['stream_id']==5:row['container_extension']='mp4'
                yield io.BytesIO(json.dumps(rows).encode())
            jobs=CatalogJobs(folder/'catalog.sqlite3',opener=catalog)
            stack.callback(jobs.close)
            stack.enter_context(patch.object(server,'CATALOG_V3',jobs))
            original=jobs.direct.playback
            def playback(owner,revision,source,token):
                original(owner,revision,source,token)
                kind,ident,ext=jobs.direct._verify(owner,revision,token)
                if kind=='live':return 'http://provider.invalid/live/test/fake/'+ident+('.m3u8' if ident=='3' else '.ts')
                return ('https' if ident in ('3','4') else 'http')+'://provider.invalid/movie/test/fake/'+ident+'.'+ext
            jobs.direct.playback=playback
            bundle=Path(os.environ['WV_MEDIABUNNY_BUNDLE'])
            class Front(server.Handler):
                def origin(self):return 'https://127.0.0.1:'+str(self.server.server_port)
                def ts_pilot_enabled(self):return True
                def hls_pilot_enabled(self):return True
                def do_GET(self):
                    path=urlsplit(self.path).path
                    if path=='/tv' or path.startswith('/lab-ts/'):
                        html=server.ASSETS['tv.html'].replace('var cinemaOnly=false;','var cinemaOnly=true;',1)
                        result=cinema_candidate.response(path,html,Path(server.__file__).parent,verified_bundle=bundle)
                        if result:return self.send(*result)
                    return super().do_GET()
            # In the deployment-image gate use the original handler, not the
            # laboratory renderer or forced pilot methods. TLS is local only.
            front=listener(server.Handler if homologation else Front,True,443 if homologation else 0)
            base=SHORT_ORIGIN if homologation else 'https://127.0.0.1:'+str(front.server_port)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='chromium')
                ctx=browser.new_context(viewport={'width':1280,'height':720},ignore_https_errors=True)
                page=ctx.new_page()
                errors=[];media_requests=[];direct_requests=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                def record(r):
                    p=urlsplit(r.url)
                    if p.path.startswith(('/api/device/hls/','/api/device/cinema-range.ts')):
                        media_requests.append((p.scheme,'mp4' if p.path.endswith('.mp4') else 'ts' if p.path.endswith('.ts') else 'hls',r.status))
                    if p.hostname=='provider.invalid':direct_requests.append(p.scheme)
                page.on('response',record)
                page.route('https://covers.example.invalid/**',lambda r:r.fulfill(status=404,body=''))
                def fire_back(repeat=False):
                    page.evaluate("""(repeat)=>{for(const type of ['keydown','keyup']){
                        const event=new KeyboardEvent(type,{key:'Unidentified',bubbles:true,cancelable:true,repeat});
                        Object.defineProperty(event,'keyCode',{value:4});
                        document.activeElement.dispatchEvent(event);
                        if(!event.defaultPrevented)throw Error('Fire TV Back not consumed: '+type);
                    }}""",repeat)
                def legacy_key(code,key='Unidentified',repeat=False):
                    page.evaluate("""(args)=>{
                        const event=new KeyboardEvent('keydown',{key:args.key,bubbles:true,cancelable:true,repeat:args.repeat});
                        Object.defineProperty(event,'keyCode',{value:args.code});
                        document.activeElement.dispatchEvent(event);
                        if(!event.defaultPrevented)throw Error('Remote navigation not consumed: '+args.code);
                    }""",{'code':code,'key':key,'repeat':repeat})
                initial=page.goto(base+'/tv')
                self.assertTrue(page.evaluate("window.isSecureContext && location.protocol==='https:' && typeof VideoDecoder==='function'"))
                if homologation:
                    import hashlib
                    self.assertEqual(initial.status,200)
                    self.assertIn('var cinemaOnly=true;',initial.text())
                    self.assertIn('window.__wvLabBoundedSource=true;',initial.text())
                    module=ctx.request.get(base+'/lab-ts/mediabunny.mjs')
                    self.assertEqual(module.status,200)
                    self.assertEqual(hashlib.sha256(module.body()).hexdigest(),'10d057e8c1083f9bcdbf7e7bd3a4bc48f71484c199574aabf8eaa60d9efd6b66')
                    print('WV_HOMOLOGATION_IMAGE_ENGINE_ACTIVE PASS',flush=True)
                expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
                mac=page.locator('#code').inner_text()
                login=ctx.request.post(base+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
                self.assertEqual(login.status,200)
                cookie=login.headers['set-cookie'].split(';')[0]
                def admin(path,data):
                    response=ctx.request.post(base+'/api/admin/'+path,data=data,headers={'Cookie':cookie})
                    self.assertIn(response.status,(200,202))
                admin('update',{'action':'activate','code':mac,'name':'Fixture','days':30})
                direct_m3u=os.environ.get('WV_DIRECT_M3U_FIXTURE')=='1'
                if direct_m3u:
                    rows=['#EXTM3U']
                    for ident,protocol,ext in ((1,'http','m3u8'),(2,'http','ts'),(3,'https','m3u8'),(4,'https','ts'),(5,'http','mp4')):
                        rows.extend([f'#EXTINF:-1 group-title="Filmes",Filme {ident}',f'{protocol}://provider.invalid/movie/test/fake/{ident}.{ext}'])
                    for ident,ext in ((2,'ts'),(3,'m3u8')):
                        rows.extend([f'#EXTINF:-1 group-title="TV aberta",Canal M3U {ident}',f'http://provider.invalid/live/test/fake/{ident}.{ext}'])
                    rows.extend(['#EXTINF:-1 group-title="Esportes",Canal M3U 4','http://provider.invalid/live/test/fake/4.ts'])
                    rows.extend(['#EXTINF:-1 group-title="Séries",Série de ação 2','http://provider.invalid/series/test/fake/8.mp4'])
                    # Synthetic category spanning two actual catalogue pages; never tuned.
                    for n in range(1,66):
                        rows.extend([f'#EXTINF:-1 group-title="ZZ Laboratorio",Canal Lab {n:03d}',f'http://provider.invalid/live/test/fake/{100+n}.ts'])
                    imported=jobs.store.import_stream(server.device_code(mac),io.BytesIO(('\n'.join(rows)+'\n').encode()))
                    self.assertTrue(imported['version'])
                else:
                    admin('playlists',{'action':'add','code':mac,'name':'Fixture','url':'http://provider.invalid/get.php?username=test&password=fake&type=m3u_plus&output=mpegts'})
                    self.assertTrue(jobs.process_one())
                page.locator('#check').click()
                expect(page.locator('#catalog')).to_be_visible()
                if homologation:
                    # The same magnifier searches the selected content type, not Live by default.
                    def search_in(tab,term,expected):
                        page.locator('#topNav').get_by_role('button',name=tab,exact=True).click()
                        page.locator('#searchShortcut').click()
                        page.locator('#search').fill(term)
                        expect(page.locator('#content .caption').filter(has_text='busca concluída')).to_be_visible(timeout=30000)
                        expect(page.locator('#content .tile').filter(has_text=expected).first).to_be_visible()
                    def assert_home_groups(expected):
                        for kind,title,name in expected:
                            section=page.locator('#content [data-result-kind='+kind+']')
                            expect(section.get_by_role('heading',name=title,exact=True)).to_be_visible()
                            expect(section.locator('.tile').filter(has_text=name).first).to_be_visible()
                        self.assertEqual(page.locator('#content .searchGroup:not([hidden])').count(),3)
                        self.assertEqual(page.locator('#content .searchGroup:not([hidden])').evaluate_all('(nodes)=>nodes.map(n=>n.dataset.resultKind)'),['movie','series','live'])
                    if not direct_m3u:
                        search_in('Início','ação','Série de ação')
                        expect(page.locator('#content .tile').filter(has_text='Canal teste 2')).to_be_visible()
                        expect(page.locator('#content .tile').filter(has_text='Filme 1').first).to_be_visible()
                        assert_home_groups([('movie','Filmes','Filme 1'),('series','Séries','Série de ação'),('live','Canais','Canal teste 2')])
                    else:
                        # The shared query must yield all three content kinds in
                        # an indexed M3U catalogue, not just the first kind.
                        search_in('Início','2','Filme 2')
                        for name in ('Filme 2','Série de ação 2','Canal M3U 2'):
                            expect(page.locator('#content .tile').filter(has=page.get_by_text(name,exact=True)).first).to_be_visible()
                        assert_home_groups([('movie','Filmes','Filme 2'),('series','Séries','Série de ação 2'),('live','Canais','Canal M3U 2')])
                        for tab,name in (('Filmes','Filme 2'),('Séries','Série de ação 2'),('Ao vivo','Canal M3U 2')):
                            search_in(tab,'2',name)
                            titles=page.locator('#content .tile .name').all_text_contents()
                            self.assertIn(name,titles)
                            prefix={'Filmes':'Filme','Séries':'Série','Ao vivo':'Canal'}[tab]
                            self.assertTrue(all(title.startswith(prefix) for title in titles),titles)
                        print('WV_SEARCH_M3U_SHARED_TERM_SCOPE PASS',flush=True)
                    page.locator('#topNav').get_by_role('button',name='Início',exact=True).click()
                    home_tile=page.locator('#content .rail .tile').last
                    expect(home_tile).to_be_visible(timeout=20000)
                    home_tile.scroll_into_view_if_needed()
                    home_tile.focus()
                    page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
                    legacy_key(461,'Unidentified')
                    expect(page.locator('#topNav [data-nav=home]')).to_be_focused()
                    page.wait_for_function("()=>Math.abs(window.scrollY)<=2&&Math.abs(document.scrollingElement.scrollTop)<=2&&['catalog','content'].every(id=>Math.abs(document.getElementById(id).scrollTop)<=2)&&Array.from(document.querySelectorAll('#content .rail,#content .continueRail')).every(r=>Math.abs(r.scrollLeft)<=2)")
                    print('WV_HOME_BACK_TOP PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','legacyKey':461,'focus':True}),flush=True)
                    # TV virtual keyboards can commit the value without an input event.
                    page.locator('#topNav').get_by_role('button',name='Filmes',exact=True).click()
                    page.locator('#searchShortcut').click()
                    page.locator('#search').evaluate("(e)=>{e.value='Filme 2'}")
                    legacy_key(13,'Unidentified')
                    expect(page.locator('#content .tile').filter(has_text='Filme 2').first).to_be_visible(timeout=30000)
                    legacy_key(40,'Unidentified')
                    expect(page.locator('#content .grid .tile').first).to_be_focused()
                    page.locator('#topNav').get_by_role('button',name='Séries',exact=True).click()
                    page.locator('#searchShortcut').click()
                    page.locator('#search').evaluate("(e)=>{e.value='ação';e.dispatchEvent(new KeyboardEvent('keyup',{key:'Process',bubbles:true}))}")
                    expect(page.locator('#content .tile').filter(has_text='Série de ação').first).to_be_visible(timeout=30000)
                    print('WV_TV_SEARCH_COMMIT PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','legacyOK':True,'change':True,'resultFocus':True}),flush=True)
                    search_in('Início','Filme','Filme 1')
                    search_in('Filmes','Filme','Filme 1')
                    self.assertTrue(page.evaluate("Array.from(document.querySelectorAll('#content .tile')).every(b=>b.textContent.includes('Filme'))"))
                    expect(page.locator('#content [data-search-kind]')).to_have_count(1)
                    expect(page.locator('#content [data-search-kind=movie]')).to_be_visible()
                    search_in('Séries','ação','Série de ação')
                    expect(page.locator('#content [data-search-kind]')).to_have_count(1)
                    expect(page.locator('#content [data-search-kind=series]')).to_be_visible()
                    print('WV_HOME_GROUPS_AND_FIXED_SEARCH_SCOPE PASS',flush=True)
                    self.assertTrue(page.evaluate("Array.from(document.querySelectorAll('#content .tile')).every(b=>!b.textContent.includes('Canal'))"))
                    for tab,term,expected in (('Filmes','Filme 2','Filme 2'),('Séries','ação','Série de ação')):
                        page.locator('#topNav').get_by_role('button',name=tab,exact=True).click()
                        field=page.get_by_role('textbox',name='Filtrar categorias')
                        expect(field).to_be_enabled()
                        field.focus()
                        field.evaluate('(e,v)=>{e.value=v;e.dispatchEvent(new KeyboardEvent("keyup",{key:"Process",bubbles:true}))}',term)
                        legacy_key(13,'Unknown')
                        expect(page.locator('#search')).to_have_value('')
                        page.locator('#searchShortcut').click()
                        page.locator('#search').fill(term)
                        legacy_key(13,'Unknown')
                        expect(page.locator('#content .tile').filter(has_text=expected).first).to_be_visible(timeout=30000)
                        expect(page.locator('#content .caption').filter(has_text='busca concluída')).to_be_visible(timeout=30000)
                        titles=page.locator('#content .tile .name').all_text_contents()
                        self.assertTrue(all(title.startswith('Filme' if tab=='Filmes' else 'Série') for title in titles),titles)
                    print('WV_SEARCH_SCOPED PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','home':True,'movies':True,'series':True,'categoryField':True,'categoryFieldSeries':True}),flush=True)
                for ident,protocol,fmt in ((1,'http','hls'),(2,'http','ts'),(3,'https','hls'),(4,'https','ts'),(5,'http','mp4')):
                    before=len(origin_events);r_before=len(media_requests)
                    page.locator('#topNav').get_by_role('button',name='Filmes',exact=True).click()
                    page.locator('#content .tile').filter(has=page.get_by_text('Filme '+str(ident),exact=True)).first.click()
                    resolve_calls=[]
                    def observe_resolve(route):
                        resolve_calls.append(1)
                        route.continue_()
                    page.route('**/api/device/xtream/resolve',observe_resolve)
                    if fmt=='ts':
                        # Observe the real Premium loader lifecycle, including the
                        # frame count at the instant the loading panel is hidden.
                        page.evaluate("""()=>{
                            const root=document.getElementById('play');
                            const events=window.wvTsLoadingEvents=[];
                            const observer=new MutationObserver(()=>{
                                const panel=root.querySelector('.wvFullLoading');
                                if(!panel)return;
                                const open=!panel.hidden;
                                if(!events.length||events[events.length-1].open!==open)
                                    events.push({open,drawn:root.querySelector('#experimentalTsCanvas')?._wvTs?.drawn||0});
                            });
                            observer.observe(root,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden']});
                            window.wvTsLoadingObserver=observer;
                        }""")
                    play_calls=[]
                    def observe_play_request(request):
                        if request.url.split('?')[0].endswith(('/api/device/xtream/play','/api/device/catalog/play')):
                            play_calls.append(request.url)
                    if homologation:
                        page.on('request',observe_play_request)
                        page.locator('#detailPlay').evaluate('(b)=>{for(let n=0;n<5;n++)b.click()}')
                    else:
                        page.locator('#detailPlay').click()
                    expect(page.locator('#play')).to_be_visible()
                    if homologation:
                        page.remove_listener('request',observe_play_request)
                        self.assertEqual(len(play_calls),1,'Repeated Assistir must authorize the movie only once')
                        print('WV_VOD_OPEN_SINGLE_FLIGHT PASS '+json.dumps({'format':fmt,'origin':protocol,'requests':len(play_calls)}),flush=True)
                    self.assertEqual(resolve_calls,[],'Valid signed catalog token should avoid redundant resolve')
                    page.unroute('**/api/device/xtream/resolve',observe_resolve)
                    engine="document.querySelector('#experimentalTsCanvas')?._wvTs" if fmt=='ts' else "document.getElementById('video')"
                    pos='confirmedPosition' if fmt=='ts' else 'currentTime'
                    page.wait_for_function(f"({engine})?.{pos}>1",timeout=35000)
                    if fmt=='ts':
                        self.assertTrue(page.evaluate("()=>{const v=document.getElementById('video');return v.paused&&!v._wvMediaEngine&&!v.getAttribute('src')&&!!document.querySelector('#experimentalTsCanvas')?._wvTs}"))
                        print('WV_CINEMA_ASSISTIR_ENGINE '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','origin':protocol,'engine':'TS Cinema / WebCodecs','legacy':False}),flush=True)
                    expect(page.locator('.wvFullLoading')).to_be_hidden()
                    if fmt=='ts':
                        states=page.evaluate("()=>{window.wvTsLoadingObserver.disconnect();return window.wvTsLoadingEvents}")
                        self.assertTrue(any(e['open'] for e in states),states)
                        opened=next(i for i,e in enumerate(states) if e['open'])
                        closed=next((e for e in states[opened+1:] if not e['open']),None)
                        self.assertIsNotNone(closed,states)
                        self.assertGreater(closed['drawn'],0,states)
                        expect(page.locator('#mediaTracks')).to_be_enabled()
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        print('WV_PREMIUM_TS_LOADING '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','origin':protocol,'firstFrame':True,'loaderHidden':True}),flush=True)
                    if homologation:
                        if fmt=='ts' or page.locator('#video').evaluate("v=>typeof v.requestVideoFrameCallback==='function'"):
                            metrics="document.getElementById('experimentalTsCanvas')._wvMetric" if fmt=='ts' else "document.getElementById('video')._wvMetric"
                            page.wait_for_function(f'Number.isFinite(({metrics}).firstFrameMs)&&Number.isFinite(({metrics}).actionFirstFrameMs)',timeout=10000)
                            timing=page.evaluate(f'()=>({{frameMs:({metrics}).firstFrameMs,actionMs:({metrics}).actionFirstFrameMs}})')
                            self.assertGreaterEqual(timing['actionMs'],timing['frameMs'])
                            print('WV_CINEMA_FIRST_FRAME '+json.dumps({'format':fmt,'origin':protocol,**timing}),flush=True)
                        # A burst of physical remote commands must keep the original playback session.
                        page.evaluate("""()=>{const v=document.getElementById('video');window.__wvRemoteSession={video:v,epoch:v._wvMediaEpoch,mediaEngine:v._wvMediaEngine,ts:document.querySelector('#experimentalTsCanvas')?._wvTs}}""")
                        initial_play_calls=len(play_calls)
                        page.on('request',observe_play_request)
                        # Device OK variants must toggle playback, never select Back.
                        page.wait_for_function("document.getElementById('play').classList.contains('cinemaIdle')",timeout=10000)
                        legacy_key(13,'Unidentified')
                        page.wait_for_function(f"({engine})?.paused")
                        expect(page.locator('#play')).to_be_visible()
                        expect(page.locator('#mediaToggle')).to_be_focused()
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        legacy_key(13,'OK',True)
                        self.assertTrue(page.evaluate(f"({engine}).paused"))
                        legacy_key(13,'OK')
                        page.wait_for_function(f"!({engine})?.paused")
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        page.keyboard.press('Enter')
                        page.wait_for_function(f"({engine})?.paused")
                        expect(page.locator('#play')).to_be_visible()
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        # Real remote sequence: OK leaves focus on pause, then Right.
                        expect(page.locator('#mediaToggle')).to_be_focused()
                        baseline=page.evaluate(f"({engine}).currentTime")
                        legacy_key(39,'Unknown')
                        page.wait_for_function(f"start=>Math.abs(({engine}).{pos}-(start+10))<1.5",arg=baseline,timeout=15000)
                        expect(page.locator('#mediaSeek')).to_be_focused()
                        legacy_key(37,'Process')
                        page.wait_for_function(f"start=>Math.abs(({engine}).{pos}-start)<1.5",arg=baseline,timeout=15000)
                        baseline=page.evaluate(f"({engine}).currentTime")
                        print('WV_MSX_LEGACY_OK_SEEK PASS '+json.dumps({'format':fmt,'origin':protocol}),flush=True)
                        # Vertical arrows move focus, never trigger the native range step.
                        page.keyboard.press('ArrowDown')
                        expect(page.locator('#mediaToggle')).to_be_focused()
                        page.keyboard.press('ArrowUp')
                        expect(page.locator('#mediaSeek')).to_be_focused()
                        legacy_key(40)
                        expect(page.locator('#mediaToggle')).to_be_focused()
                        legacy_key(38)
                        expect(page.locator('#mediaSeek')).to_be_focused()
                        self.assertAlmostEqual(page.evaluate(f"({engine}).currentTime"),baseline,delta=0.25)
                        print('WV_VOD_VERTICAL_FOCUS PASS '+json.dumps({'format':fmt,'origin':protocol,'noSeek':True}),flush=True)
                        legacy_key(39)
                        page.wait_for_function(f"start=>Math.abs(({engine}).{pos}-(start+10))<1.5",arg=baseline,timeout=15000)
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        legacy_key(37)
                        page.wait_for_function(f"start=>Math.abs(({engine}).{pos}-start)<1.5",arg=baseline,timeout=15000)
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        # Hold Right: two consecutive 10s steps, not two native 1s steps.
                        legacy_key(39)
                        legacy_key(39,repeat=True)
                        page.wait_for_function(f"start=>Math.abs(({engine}).{pos}-(start+20))<1.5",arg=baseline,timeout=15000)
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        legacy_key(37)
                        legacy_key(37,repeat=True)
                        page.wait_for_function(f"start=>Math.abs(({engine}).{pos}-start)<1.5",arg=baseline,timeout=15000)
                        expect(page.locator('#mediaToggle')).to_be_enabled()
                        if fmt=='ts':
                            # Exercise actual DOM key handlers on the packaged Cinema
                            # runtime while a real asynchronous seek is in flight.
                            # Dispatch in one task so slow/fast runners cannot finish
                            # decoding between the repeated keydown events.
                            start_pos=page.evaluate(f"({engine}).confirmedPosition")
                            for key,code,delta in (('ArrowRight',39,10),('ArrowLeft',37,-10)):
                                drawn=page.evaluate(f"({engine}).drawn")
                                page.evaluate("""([key,code])=>{
                                    const bar=document.getElementById('mediaSeek');
                                    const forward=document.getElementById('mediaForward10');
                                    bar.focus();
                                    const send=(type,repeat)=>{
                                        const event=new KeyboardEvent(type,{key:'Unidentified',bubbles:true,cancelable:true,repeat});
                                        Object.defineProperty(event,'keyCode',{value:code});
                                        bar.dispatchEvent(event);
                                        if(type==='keydown'&&!event.defaultPrevented)throw Error('Remote command not consumed');
                                    };
                                    send('keydown',false);
                                    if(!forward.disabled)throw Error('Expected a real seek in flight');
                                    for(let i=0;i<20;i++)send('keydown',true);
                                    send('keyup',false);
                                }""",[key,code])
                                target=start_pos+delta
                                page.wait_for_function(f"([t,d])=>{{const e=({engine});return e&&e.paused&&e.drawn>d&&Math.abs(e.confirmedPosition-t)<.25&&!document.getElementById('mediaForward10').disabled}}",arg=[target,drawn],timeout=20000)
                                observed=page.evaluate(f"()=>({{position:({engine}).confirmedPosition,drawn:({engine}).drawn}})")
                                # A queued repeat must not start after the first
                                # confirmed frame. Paused playback must stay put.
                                page.wait_for_timeout(500)
                                self.assertEqual(page.evaluate(f"({engine}).drawn"),observed['drawn'])
                                self.assertAlmostEqual(page.evaluate(f"({engine}).confirmedPosition"),observed['position'],delta=.01)
                                self.assertAlmostEqual(observed['position'],target,delta=.25)
                                start_pos=observed['position']
                            print('WV_TS_REMOTE_RELEASE_REAL PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','origin':protocol,'repeatEventsPerDirection':20,'steps':[10,-10],'paused':True,'decodedFrames':True,'noQueuedSeekAfterRelease':True}),flush=True)
                        page.remove_listener('request',observe_play_request)
                        self.assertEqual(len(play_calls),initial_play_calls,'Remote commands must not authorize the movie again')
                        self.assertTrue(page.evaluate("""()=>{const v=document.getElementById('video'),s=window.__wvRemoteSession;return s.video===v&&s.epoch===v._wvMediaEpoch&&s.mediaEngine===v._wvMediaEngine&&s.ts===document.querySelector('#experimentalTsCanvas')?._wvTs}"""),'Remote commands must preserve the original playback session')
                        page.evaluate('delete window.__wvRemoteSession')
                        print('WV_REMOTE_BURST_SAME_SESSION PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','format':fmt,'origin':protocol,'newAuthorizations':0}),flush=True)
                        print('WV_CINEMA_REMOTE_OK_AND_SEEK PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','format':fmt,'origin':protocol,'step':10,'repeat':True}),flush=True)
                    else:
                        page.locator('#mediaToggle').click()
                        page.wait_for_function(f"({engine})?.paused")
                    expect(page.locator('#mediaSeek')).to_be_enabled()
                    old=page.evaluate(f"({engine}).currentTime")
                    page.locator('#mediaForward10').click()
                    page.wait_for_function(f"(old)=>Math.abs(({engine}).currentTime-(old+10))<1",arg=old,timeout=15000)
                    if homologation and fmt=='ts':
                        page.wait_for_function(f"(old)=>Math.abs(({engine}).confirmedPosition-(old+10))<1.5",arg=old,timeout=15000)
                        expect(page.locator('#mediaSeek')).to_be_enabled()
                    page.locator('#mediaBack10').click()
                    page.wait_for_function(f"(old)=>Math.abs(({engine}).currentTime-old)<1",arg=old,timeout=15000)
                    if homologation and fmt=='ts':
                        page.wait_for_function(f"(old)=>Math.abs(({engine}).confirmedPosition-old)<1.5",arg=old,timeout=15000)
                    # A TS seek publishes its position before the async command
                    # releases the controls. Wait for readiness, like a real remote user.
                    expect(page.locator('#mediaSeek')).to_be_enabled()
                    page.locator('#mediaSeek').focus()
                    page.locator('#mediaSeek').evaluate("(e)=>{e.value='17';e.dispatchEvent(new Event('change',{bubbles:true}))}")
                    try:
                        page.wait_for_function(f"Math.abs(({engine}).currentTime-17)<1",timeout=15000)
                        expect(page.locator('#mediaSeek')).to_be_enabled()
                    except Exception:
                        print('WV_GATEWAY_SEEK_FAILURE '+json.dumps({'origin':protocol,'format':fmt,'state':page.evaluate(f"()=>({{position:({engine})?.currentTime,confirmed:({engine})?.{pos},paused:({engine})?.paused,disabled:document.getElementById('mediaSeek').disabled,value:document.getElementById('mediaSeek').value,message:document.getElementById('playMsg').textContent}})")}),flush=True)
                        raise
                    page.locator('#mediaToggle').click()
                    page.wait_for_function(f"({engine})?.{pos}>18",timeout=15000)
                    if homologation:
                        # All three VOD formats keep tracking playback while
                        # the remote leaves focus on the timeline.
                        page.locator('#mediaSeek').focus()
                        initial_bar=int(page.locator('#mediaSeek').input_value())
                        page.wait_for_function(f"start=>{{const e=({engine}),bar=document.getElementById('mediaSeek');return !e.paused&&document.activeElement===bar&&Number(bar.value)>=start+1&&Math.abs(Number(bar.value)-e.currentTime)<1.5}}",arg=initial_bar,timeout=5000)
                        print(('WV_TS_FOCUSED_PROGRESS_REAL PASS ' if fmt=='ts' else 'WV_NATIVE_FOCUSED_PROGRESS_REAL PASS ')+json.dumps({'format':fmt,'origin':protocol,'catalog':'m3u' if direct_m3u else 'xtream','initial':initial_bar,'current':int(page.locator('#mediaSeek').input_value())}),flush=True)
                    events=origin_events[before:]
                    self.assertTrue(events)
                    self.assertTrue(all(p==protocol for p,n,r in events),events)
                    self.assertTrue(any(p=='https' and f==fmt and st in (200,206) for p,f,st in media_requests[r_before:]))
                    if fmt=='ts':self.assertTrue(any(r for p,n,r in events))
                    elif fmt=='hls':self.assertTrue(any(n.endswith('.ts') for p,n,r in events))
                    else:self.assertTrue(any(n.endswith('.mp4') and r for p,n,r in events))
                    checkpoint=page.evaluate(f"({engine})?.{pos}")
                    page.keyboard.press('Escape')
                    expect(page.locator('#catalog')).to_be_visible()
                    if homologation and fmt=='ts' and protocol=='http':
                        # Closing the player and reloading must retain the actual
                        # decoded checkpoint in the selected profile, not start at zero.
                        expect(page.locator('#experimentalTsCanvas')).to_have_count(0)
                        record="""()=>Object.keys(localStorage).filter(k=>k.includes('wv_resume_v1')).flatMap(k=>Object.values(JSON.parse(localStorage.getItem(k)||'{}')).filter(r=>r.name==='Filme 2').map(r=>({key:k,position:r.position})))"""
                        saved=page.evaluate(record)
                        self.assertEqual(len(saved),1,saved)
                        self.assertGreaterEqual(saved[0]['position'],checkpoint-1.5)
                        page.reload()
                        tile=page.locator('.continueTile').filter(has_text='Filme 2')
                        expect(tile).to_be_visible(timeout=15000)
                        self.assertEqual(page.evaluate(record),saved)
                        tile.click()
                        if page.locator('#detail').is_visible():page.locator('#detailPlay').click()
                        page.wait_for_function("p=>{const e=document.querySelector('#experimentalTsCanvas')?._wvTs;return e?.drawn>0&&e.confirmedPosition>=p-1.5&&e.confirmedPosition<=p+4}",arg=saved[0]['position'],timeout=15000)
                        resumed=page.evaluate("document.querySelector('#experimentalTsCanvas')._wvTs.confirmedPosition")
                        page.keyboard.press('Escape')
                        expect(page.locator('#catalog')).to_be_visible()
                        print('WV_HOMOLOGATION_HTTP_TS_RESUME '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','checkpoint':saved[0]['position'],'resumed':resumed,'sameProfile':True,'confirmedForwardBack':True}),flush=True)
                    print('WV_GATEWAY_PLAYBACK '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','origin':protocol,'format':fmt,'played':True,'pause':True,'forward10':True,'back10':True,'seek':True,'frontendHTTPS':True,'originRequests':len(events)}),flush=True)
                if homologation:
                    # A short-host Cinema page remains Cinema even when TS opt-in is off.
                    # Use actual handler and actual authorized HTTP/HTTPS sources.
                    def select_ts(ident):
                        page.locator('#topNav').get_by_role('button',name='Filmes',exact=True).click()
                        page.locator('#content .tile').filter(has=page.get_by_text('Filme '+str(ident),exact=True)).first.click()
                        page.locator('#detailPlay').click()
                        expect(page.locator('#play')).to_be_visible()
                    def assert_no_legacy():
                        expect(page.locator('#experimentalTsCanvas')).to_have_count(0)
                        expect(page.locator('#video')).not_to_have_attribute('src',re.compile('.+'))
                        self.assertTrue(page.evaluate("()=>{const v=document.getElementById('video');return v.paused&&!v._wvMediaEngine}"))
                        expect(page.locator('#mediaSeek')).to_be_disabled()
                    catalog_name='m3u' if direct_m3u else 'xtream'
                    with patch.dict(os.environ,{'WV_CINEMA_TS_HOMOLOGATION':'0'}):
                        disabled=page.reload()
                        self.assertIn('var cinemaOnly=true;',disabled.text())
                        self.assertNotIn('window.__wvLabBoundedSource=true;',disabled.text())
                        self.assertEqual(ctx.request.get(base+'/lab-ts/mediabunny.mjs').status,404)
                        expect(page.locator('#catalog')).to_be_visible()
                        for ident in (2,4):
                            select_ts(ident)
                            expect(page.locator('#playMsg')).to_contain_text('Motor Cinema MPEG-TS indisponível')
                            assert_no_legacy()
                            self.assertEqual(page.locator('#video').evaluate("v=>v._wvMetric.format"),'TS Cinema indisponível')
                            page.keyboard.press('Escape')
                            expect(page.locator('#catalog')).to_be_visible()
                        print('WV_CINEMA_TS_NO_LEGACY_FLAG_OFF PASS '+json.dumps({'catalog':catalog_name,'http':True,'https':True,'warning':True}),flush=True)
                    enabled=page.reload()
                    self.assertIn('window.__wvLabBoundedSource=true;',enabled.text())
                    expect(page.locator('#catalog')).to_be_visible()
                    page.evaluate("()=>{window.wvSavedVideoDecoder=window.VideoDecoder;window.VideoDecoder=undefined}")
                    try:
                        select_ts(2)
                        expect(page.locator('#playMsg')).to_contain_text('não oferece os recursos necessários para reproduzir MPEG-TS')
                        assert_no_legacy()
                        expect(page.locator('#playRetry')).to_be_hidden()
                        page.keyboard.press('Escape')
                        expect(page.locator('#catalog')).to_be_visible()
                    finally:
                        page.evaluate("()=>{window.VideoDecoder=window.wvSavedVideoDecoder;delete window.wvSavedVideoDecoder}")
                    print('WV_CINEMA_TS_NO_LEGACY_API_MISSING PASS '+json.dumps({'catalog':catalog_name,'warning':True,'retry':False}),flush=True)
                    # Fresh page/module cache: fail the real engine module download.
                    page.reload()
                    expect(page.locator('#catalog')).to_be_visible()
                    module_failures=[]
                    def fail_ts_module(route):
                        module_failures.append(1)
                        route.fulfill(status=503,content_type='text/plain',body='Fixture module unavailable')
                    page.route('**/lab-ts/mediabunny.mjs',fail_ts_module)
                    try:
                        select_ts(2)
                        expect(page.locator('#playMsg')).to_contain_text('Falha no motor TS experimental',timeout=15000)
                        self.assertGreaterEqual(len(module_failures),1)
                        self.assertTrue(page.evaluate("()=>{const v=document.getElementById('video');return v.paused&&!v._wvMediaEngine&&!v.getAttribute('src')}"))
                        expect(page.locator('#mediaSeek')).to_be_disabled()
                        page.keyboard.press('Escape')
                        expect(page.locator('#catalog')).to_be_visible()
                        expect(page.locator('#experimentalTsCanvas')).to_have_count(0)
                    finally:
                        page.unroute('**/lab-ts/mediabunny.mjs',fail_ts_module)
                    print('WV_CINEMA_TS_NO_LEGACY_MODULE_UNAVAILABLE PASS '+json.dumps({'catalog':catalog_name,'warning':True,'legacy':False}),flush=True)
                    # A fresh document clears the failed dynamic import before other tests.
                    page.reload()
                    expect(page.locator('#catalog')).to_be_visible()
                # Fault injection: suspend never resolves, as may happen in a
                # defective media environment. Compress only the startup timer.
                page.locator('#topNav').get_by_role('button',name='Filmes',exact=True).click()
                page.locator('#content .tile').filter(has=page.get_by_text('Filme 2',exact=True)).first.click()
                page.evaluate("""()=>{
                    const original=window.setTimeout,proto=window.AudioContext.prototype;
                    window.wvOriginalTimeout=original;window.wvOriginalSuspend=proto.suspend;
                    window.wvOpeningFaults=0;
                    proto.suspend=function(){window.wvOpeningFaults++;return new Promise(()=>{})};
                    window.setTimeout=function(fn,ms,...args){return original.call(window,fn,ms===25000?2000:ms,...args)};
                }""")
                try:
                    page.locator('#detailPlay').click()
                    expect(page.locator('#experimentalTsCanvas')).to_have_count(1)
                    expect(page.locator('.wvFullLoading')).to_be_visible()
                    for control in ('#mediaToggle','#mediaSeek','#mediaBack10','#mediaForward10','#mediaTracks'):
                        expect(page.locator(control)).to_be_disabled()
                    expect(page.locator('#playMsg')).to_contain_text('Reconectando (1/2)',timeout=10000)
                    self.assertGreater(page.evaluate('window.wvOpeningFaults'),0)
                    expect(page.locator('.wvFullLoading')).to_be_hidden()
                    page.keyboard.press('Escape')
                    expect(page.locator('#catalog')).to_be_visible()
                    page.wait_for_timeout(1800)
                    expect(page.locator('#experimentalTsCanvas')).to_have_count(0)
                    expect(page.locator('#play')).to_be_hidden()
                    self.assertEqual(page.evaluate('window.wvOpeningFaults'),1)
                finally:
                    page.evaluate("()=>{window.setTimeout=window.wvOriginalTimeout;window.AudioContext.prototype.suspend=window.wvOriginalSuspend}")
                print('WV_TS_OPENING_DEADLINE_CANCEL PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream'}),flush=True)
                def live_visual_evidence(state):
                    # Real Premium render, synthetic authorized catalogue only.
                    if os.environ.get('GITHUB_ACTIONS')!='true':return
                    import base64
                    frame=page.screenshot(type='jpeg',quality=55,animations='disabled')
                    print('WV_LIVE_PREMIUM_JPEG '+('m3u' if direct_m3u else 'xtream')+'-'+state+'-720p '+base64.b64encode(frame).decode('ascii'),flush=True)
                def verify_live_remote_isolation(channel_name):
                    # A queued channel switch must not fire behind an open guide.
                    calls=[]
                    route_pattern='**/api/device/'+('catalog' if direct_m3u else 'xtream')+'/play'
                    def record_play(route):
                        calls.append(1);route.continue_()
                    page.route(route_pattern,record_play)
                    try:
                        page.locator('#video').focus()
                        page.evaluate("""()=>{
                            for(const key of ['ArrowUp','ArrowRight']){
                                const e=new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true});
                                document.activeElement.dispatchEvent(e);
                                if(!e.defaultPrevented)throw Error('Remote action not consumed: '+key);
                            }
                        }""")
                        guide=page.locator('#wvQuickGuide')
                        expect(guide).to_be_visible()
                        page.wait_for_timeout(300)
                        live_visual_evidence('guide-right')
                        expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text(channel_name)
                        page.locator('#wvQuickCategory').focus()
                        page.keyboard.press('ArrowRight')
                        self.assertTrue(page.evaluate("document.activeElement.classList.contains('wvQuickChannel')"))
                        page.keyboard.press('ArrowLeft')
                        expect(page.locator('#wvQuickCategory')).to_be_focused()
                        page.keyboard.press('Enter')
                        expect(guide.locator('.wvQuickCategoryRow').first).to_be_visible()
                        live_visual_evidence('categories')
                        # Failed category loading must restore the last valid channel list.
                        failed=[]
                        page_pattern='**/api/device/'+('catalog' if direct_m3u else 'xtream')+'/page'
                        def fail_category(route):
                            failed.append(1)
                            route.fulfill(status=503,content_type='application/json',body=json.dumps({'error':'Temporary fixture outage'}))
                        page.route(page_pattern,fail_category)
                        try:
                            guide.locator('.wvQuickCategoryRow').first.focus()
                            page.keyboard.press('Enter')
                            expect(guide.locator('.wvQuickStatus')).to_contain_text('Categoria anterior preservada')
                            expect(guide.locator('.wvQuickChannel').first).to_be_visible()
                            expect(guide.locator('.wvQuickChannel[aria-current=true]')).to_have_attribute('aria-label',channel_name)
                            self.assertEqual(len(failed),1)
                            self.assertEqual(calls,[])
                        finally:
                            page.unroute(page_pattern,fail_category)
                        page.locator('#wvQuickCategory').focus()
                        page.keyboard.press('Enter')
                        expect(guide.locator('.wvQuickCategoryRow').first).to_be_visible()
                        print('WV_LIVE_GUIDE_CATEGORY_ROLLBACK PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream'}),flush=True)
                        # Keep the old page response pending while returning to categories.
                        held=[]
                        def hold_category(route):
                            held.append(route)
                        page.route(page_pattern,hold_category)
                        try:
                            guide.locator('.wvQuickCategoryRow').first.focus()
                            page.keyboard.press('Enter')
                            expect(guide.locator('.wvQuickStatus')).to_have_text('Carregando canais…')
                            for _ in range(100):
                                if held:break
                                page.wait_for_timeout(20)
                            self.assertEqual(len(held),1)
                            expect(guide.locator('#wvQuickCategory')).to_be_focused()
                            page.keyboard.press('Enter')
                            expect(guide.locator('.wvQuickCategoryRow').first).to_be_visible()
                            guide.get_by_role('button',name='Fechar guia',exact=True).focus()
                            with page.expect_response(lambda r:r.url.endswith('/page') and r.request.method=='POST') as completed:
                                held.pop().continue_()
                            self.assertEqual(completed.value.status,200)
                            page.wait_for_timeout(150)
                            expect(guide.locator('.wvQuickCategoryRow').first).to_be_visible()
                            expect(guide.locator('.wvQuickChannel')).to_have_count(0)
                            expect(guide.get_by_role('button',name='Fechar guia',exact=True)).to_be_focused()
                            self.assertEqual(calls,[])
                        finally:
                            for pending in held:pending.abort()
                            page.unroute(page_pattern,hold_category)
                        print('WV_LIVE_GUIDE_STALE_PAGE_IGNORED PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','focusPreserved':True}),flush=True)
                        # Enter on the category returns to its channels without tuning.
                        guide.locator('.wvQuickCategoryRow').first.focus()
                        page.keyboard.press('Enter')
                        expect(guide.locator('.wvQuickChannel').first).to_be_visible()
                        # Even if the host loses focus, OK must not activate a background control.
                        page.locator('#video').focus()
                        page.keyboard.press('Enter')
                        self.assertTrue(page.evaluate("document.getElementById('wvQuickGuide').contains(document.activeElement)"))
                        legacy_key(427);legacy_key(428);legacy_key(458)
                        fire_back()
                        expect(guide).to_have_count(0)
                        expect(page.locator('#video')).to_be_focused()
                        page.keyboard.press('ArrowLeft')
                        expect(guide).to_be_visible()
                        fire_back()
                        expect(page.locator('#video')).to_be_focused()
                        # Open from an explicit control: Back restores that control.
                        page.keyboard.press('Enter')
                        opener=page.locator('#wvLiveInfo').get_by_role('button',name='Guia de canais',exact=True)
                        expect(opener).to_be_focused()
                        page.keyboard.press('Enter')
                        expect(guide).to_be_visible()
                        fire_back()
                        expect(opener).to_be_focused()
                        options=page.locator('#wvLiveOptions')
                        options.focus()
                        page.keyboard.press('Enter')
                        expect(page.locator('#mediaFit')).to_be_visible()
                        live_visual_evidence('options')
                        # Visible upper-bar options must remain accessible by remote.
                        page.keyboard.press('ArrowUp')
                        expect(page.locator('#playFav')).to_be_focused()
                        page.keyboard.press('ArrowUp')
                        timer=page.locator('#sleepSelect')
                        expect(timer).to_be_focused()
                        expect(timer).to_have_value('0')
                        legacy_key(40,'Down')
                        expect(timer).to_have_value('15')
                        page.keyboard.press('ArrowUp')
                        expect(timer).to_have_value('0')
                        page.keyboard.press('ArrowRight')
                        expect(page.locator('#playFav')).to_be_focused()
                        page.keyboard.press('ArrowRight')
                        expect(options).to_be_focused()
                        self.assertEqual(calls,[])
                        print('WV_LIVE_OPTIONS_TOP_CONTROLS PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','timerReset':True}),flush=True)
                        for key in ('ArrowRight','ArrowDown','ArrowLeft','ArrowUp'):
                            page.keyboard.press(key)
                            self.assertTrue(page.evaluate("document.activeElement.id==='wvLiveOptions'||!!document.activeElement.closest('.transportButtons')"))
                        legacy_key(427);legacy_key(428);legacy_key(458)
                        expect(guide).to_have_count(0)
                        expect(page.locator('#wvEpgFull')).to_have_count(0)
                        fire_back()
                        expect(options).to_be_focused()
                        expect(page.locator('#mediaFit')).to_be_hidden()
                        fire_back()
                        expect(page.locator('#video')).to_be_focused()
                        expect(page.locator('#play')).to_be_visible()
                        expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text(channel_name)
                        self.assertTrue(page.evaluate("!document.getElementById('video').paused"))
                        self.assertEqual(calls,[])
                        # Restore the visible controls for the following existing EPG assertions.
                        page.keyboard.press('Enter')
                        expect(opener).to_be_focused()
                        print('WV_LIVE_MENU_FOCUS_AND_PENDING_ZAP PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','backRestoresOpener':True,'noBackgroundPlay':True}),flush=True)
                    finally:
                        page.unroute(route_pattern,record_play)
                def verify_live_guide_pagination(channel_name):
                    page_pattern='**/api/device/'+('catalog' if direct_m3u else 'xtream')+'/page'
                    play_pattern='**/api/device/'+('catalog' if direct_m3u else 'xtream')+'/play'
                    play_calls=[]
                    def observe_pagination_play(route):
                        play_calls.append(1)
                        route.continue_()
                    page.route(play_pattern,observe_pagination_play)
                    page.evaluate("""()=>{
                        const v=document.getElementById('video');
                        window.wvPaginationVideo=v;window.wvPaginationMediaEvents=[];
                        window.wvPaginationObserve=e=>window.wvPaginationMediaEvents.push(e.type);
                        for(const event of ['pause','emptied','loadstart','error'])v.addEventListener(event,window.wvPaginationObserve);
                    }""")
                    try:
                        # Navigate a real 65-channel category without tuning any of its items.
                        page.locator('#video').focus()
                        page.keyboard.press('ArrowRight')
                        guide=page.locator('#wvQuickGuide')
                        page.locator('#wvQuickCategory').focus()
                        page.keyboard.press('Enter')
                        guide.get_by_role('button',name='ZZ Laboratorio',exact=True).focus()
                        page.keyboard.press('Enter')
                        channels=guide.locator('.wvQuickChannel')
                        expect(channels).to_have_count(60)
                        first_page=channels.evaluate_all("nodes=>nodes.map(n=>n.getAttribute('aria-label'))")
                        self.assertEqual(len(set(first_page)),60)
                        next_page=guide.get_by_role('button',name='Mais canais',exact=True)
                        prev_page=guide.locator('.wvQuickFooter').get_by_role('button',name='Anterior',exact=True,include_hidden=True)
                        expect(next_page).to_be_visible()
                        expect(prev_page).to_be_hidden()
                        failures=[]
                        def fail_next(route):
                            failures.append(1)
                            route.fulfill(status=503,content_type='application/json',body=json.dumps({'error':'Temporary fixture outage'}))
                        page.route(page_pattern,fail_next)
                        try:
                            next_page.focus()
                            page.keyboard.press('Enter')
                            expect(guide.locator('.wvQuickStatus')).to_contain_text('Categoria anterior preservada')
                            expect(channels).to_have_count(60)
                            self.assertEqual(channels.evaluate_all("nodes=>nodes.map(n=>n.getAttribute('aria-label'))"),first_page)
                            expect(next_page).to_be_visible()
                            expect(prev_page).to_be_hidden()
                            expect(channels.first).to_be_focused()
                            self.assertEqual(len(failures),1)
                        finally:
                            page.unroute(page_pattern,fail_next)
                        next_page.focus()
                        page.keyboard.press('Enter')
                        expect(channels).to_have_count(5)
                        second_page=channels.evaluate_all("nodes=>nodes.map(n=>n.getAttribute('aria-label'))")
                        self.assertEqual(len(set(first_page+second_page)),65)
                        expect(prev_page).to_be_visible()
                        expect(next_page).to_be_hidden()
                        prev_page.focus()
                        page.keyboard.press('Enter')
                        expect(channels).to_have_count(60)
                        self.assertEqual(channels.evaluate_all("nodes=>nodes.map(n=>n.getAttribute('aria-label'))"),first_page)
                        fire_back()
                        expect(guide).to_have_count(0)
                        expect(page.locator('#video')).to_be_focused()
                        expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text(channel_name)
                        self.assertTrue(page.evaluate("!document.getElementById('video').paused"))
                        self.assertEqual(set(first_page+second_page),{f'Canal Lab {n:03d}' for n in range(1,66)})
                        self.assertTrue(page.evaluate("()=>{const v=document.getElementById('video');return v===window.wvPaginationVideo&&v.readyState>=2&&!v.paused&&!v.error}"))
                        self.assertEqual(play_calls,[],'Guide pagination must not request a new playback authorization')
                        self.assertEqual(page.evaluate('window.wvPaginationMediaEvents'),[],'Guide pagination interrupted the playing video')
                        print('WV_LIVE_GUIDE_PAGINATION PASS '+json.dumps({'catalog':'m3u' if direct_m3u else 'xtream','channels':65,'pages':[60,5],'rollback503':True,'sameChannel':True,'focusRestored':True,'newPlayRequests':0,'mediaInterruptions':0}),flush=True)
                    finally:
                        page.unroute(play_pattern,observe_pagination_play)
                        page.evaluate("""()=>{
                            const v=window.wvPaginationVideo;
                            for(const event of ['pause','emptied','loadstart','error'])v.removeEventListener(event,window.wvPaginationObserve);
                            delete window.wvPaginationVideo;delete window.wvPaginationObserve;delete window.wvPaginationMediaEvents;
                        }""")
                if direct_m3u:
                    page.locator('#topNav').get_by_role('button',name='Ao vivo',exact=True).click()
                    categories=page.locator('.liveCategories .categoryButton')
                    expect(categories).to_have_count(3)
                    page.evaluate("window.wvCategoryList=document.querySelector('.liveCategories .liveScroll')")
                    page.locator('.liveCategories').get_by_role('button',name='Esportes',exact=True).click()
                    expect(page.locator('.channelButton')).to_have_count(1)
                    page.locator('.liveCategories').get_by_role('button',name='TV aberta',exact=True).click()
                    expect(page.locator('.channelButton')).to_have_count(2)
                    self.assertTrue(page.evaluate("window.wvCategoryList===document.querySelector('.liveCategories .liveScroll')"))
                    legacy_key(39)
                    expect(page.get_by_role('button',name='Canal M3U 2',exact=True)).to_be_focused()
                    page.keyboard.press('Enter')
                    expect(page.locator('.previewVideo')).to_have_count(1)
                    expect(page.get_by_role('button',name='▶ Tela cheia',exact=True)).to_have_count(0)
                    page.wait_for_function("()=>{const v=document.querySelector('.previewVideo');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                    live_visual_evidence('preview')
                    page.keyboard.press('Enter')
                    page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                    expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text('Canal M3U 2')
                    verify_live_remote_isolation('Canal M3U 2')
                    expect(page.locator('#wvLiveInfo .wvLivePrograms')).to_contain_text('Programação não disponível')
                    expect(page.locator('#wvLiveInfo .wvLiveProgress')).to_be_hidden()
                    page.locator('#wvLiveInfo').get_by_role('button',name='Programação',exact=True).click()
                    expect(page.locator('#wvEpgFull .wvEpgRow')).to_have_count(2)
                    expect(page.locator('#wvEpgFull .wvEpgEmpty').first).to_have_text('EPG não disponibilizado pela lista')
                    expect(page.locator('#wvEpgFull .wvEpgCell')).to_have_count(0)
                    page.keyboard.press('Escape')
                    expect(page.locator('#wvEpgFull')).to_have_count(0)
                    expect(page.locator('#play')).to_be_visible()
                    page.locator('#video').focus()
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#wvQuickGuide .wvQuickChannel')).to_have_count(2)
                    expect(page.locator('#wvQuickGuide')).to_have_class(re.compile(r'wvGuideRight'))
                    page.keyboard.press('Escape')
                    page.locator('#video').focus()
                    page.keyboard.press('ArrowLeft')
                    expect(page.locator('#wvQuickGuide')).not_to_have_class(re.compile(r'wvGuideRight'))
                    page.locator('#wvQuickCategory').click()
                    page.locator('#wvQuickGuide').get_by_role('button',name='Esportes',exact=True).click()
                    expect(page.locator('#wvQuickGuide .wvQuickChannel')).to_have_count(1)
                    self.assertTrue(page.evaluate("!document.getElementById('video').paused"))
                    page.locator('#wvQuickGuide').get_by_role('button',name='Canal M3U 4',exact=True).click()
                    expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text('Canal M3U 4',timeout=20000)
                    page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                    page.locator('#wvLiveInfo').get_by_role('button',name='Último canal').click()
                    expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text('Canal M3U 2',timeout=20000)
                    page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                    page.locator('#video').focus()
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#wvQuickGuide .wvQuickChannel')).to_have_count(2)
                    page.keyboard.press('Tab')
                    self.assertTrue(page.evaluate("document.getElementById('wvQuickGuide').contains(document.activeElement)"))
                    page.locator('#wvQuickGuide').get_by_role('button',name='Canal M3U 3',exact=True).click()
                    expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text('Canal M3U 3',timeout=20000)
                    page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                    page.locator('#wvLiveInfo').get_by_role('button',name='Último canal').click()
                    expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text('Canal M3U 2',timeout=20000)
                    page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                    verify_live_guide_pagination('Canal M3U 2')
                    page.keyboard.press('Escape')
                    expect(page.locator('#catalog')).to_be_visible()
                    print('WV_LIVE_M3U_ZAP '+json.dumps({'guide':True,'ts':True,'hls':True,'last_channel':True,'missing_epg':True}),flush=True)
                    self.assertEqual(direct_requests,[])
                    self.assertEqual(errors,[])
                    ctx.close();browser.close();return
                # The live preview and fullscreen must not use the VOD Range engine.
                page.locator('#topNav').get_by_role('button',name='Ao vivo',exact=True).click()
                expect(page.locator('.channelButton')).to_have_count(3)
                for channel,fmt in ((0,'ts'),(1,'hls')):
                    before=len(media_requests)
                    # Select by the provider identity rather than assuming sort order.
                    channel_name='Canal teste '+str(channel+2)
                    # Delay only the authorized play API to expose the startup state deterministically.
                    play_calls=[]
                    def delay_play(route):
                        play_calls.append(1)
                        import time
                        time.sleep(0.45)
                        if channel==0 and len(play_calls)==1:
                            route.fulfill(status=503,content_type='application/json',body=json.dumps({'error':'Temporary fixture outage'}))
                            return
                        route.continue_()
                    page.route('**/api/device/xtream/play',delay_play)
                    page.get_by_role('button',name=channel_name,exact=True).click()
                    expect(page.locator('.wvPreviewStage .wvMediaLoading')).to_be_visible()
                    expect(page.locator('.wvPreviewStage .wvLoadingTitle')).to_have_text(channel_name)
                    expect(page.locator('.wvPreviewStage .previewVideo')).to_have_css('opacity','0')
                    try:
                        page.wait_for_function("()=>{const v=document.querySelector('.previewVideo');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                    except Exception:
                        print('WV_LIVE_GATEWAY_FAILURE '+json.dumps({'format':fmt,'originEvents':origin_events[-25:],'gatewayResponses':media_requests[before:][-30:],'state':page.evaluate("()=>{const v=document.querySelector('.previewVideo');return {time:v?.currentTime,ready:v?.readyState,paused:v?.paused,error:v?.error?.code,metric:v?._wvMetric,visible:!!v&&!v.classList.contains('hidden'),status:document.querySelector('.liveCinema [role=status]')?.textContent}}")}),flush=True)
                        raise
                    expect(page.locator('.wvPreviewStage .wvMediaLoading')).to_be_hidden()
                    expect(page.locator('.wvPreviewStage .previewVideo')).to_have_css('opacity','1')
                    self.assertEqual(len(play_calls),2 if channel==0 else 1)
                    if channel==0:print('WV_PREVIEW_RECOVERY '+json.dumps({'injected_status':503,'attempts':len(play_calls),'recovered':True}),flush=True)
                    page.unroute('**/api/device/xtream/play',delay_play)
                    expect(page.locator('.epgGuide .onAir')).to_contain_text('Notícias')
                    # Clicking the same playing channel must not rotate its media grant.
                    full_calls=[]
                    def observe_play(route):
                        full_calls.append(1)
                        route.continue_()
                    page.route('**/api/device/xtream/play',observe_play)
                    expect(page.get_by_role('button',name='▶ Tela cheia',exact=True)).to_have_count(0)
                    expect(page.locator('.previewHint')).to_contain_text('OK novamente')
                    if channel==0:live_visual_evidence('preview')
                    import time
                    started=time.monotonic()
                    page.get_by_role('button',name=channel_name,exact=True).focus()
                    legacy_key(13,repeat=True)
                    expect(page.locator('.previewVideo')).to_be_visible()
                    page.keyboard.press('Enter')
                    page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                    expect(page.locator('#experimentalTsCanvas')).to_have_count(0)
                    expect(page.locator('.wvFullLoading')).to_be_hidden()
                    expect(page.locator('#wvLiveInfo')).to_be_visible()
                    expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text(channel_name)
                    expect(page.locator('#wvLiveInfo .wvLiveBadge')).to_have_text('AO VIVO')
                    expect(page.locator('#wvLiveInfo .wvLivePrograms')).to_contain_text('Notícias')
                    expect(page.locator('#wvLiveInfo .wvLiveQuality')).to_have_text(re.compile(r'^\d+p$'))
                    expect(page.locator('#wvLiveInfo .wvLiveProgress')).to_be_visible()
                    expect(page.locator('#mediaSeek')).to_be_hidden()
                    expect(page.locator('#mediaBack10')).to_be_hidden()
                    expect(page.locator('#mediaFit')).to_be_hidden()
                    page.locator('#wvLiveOptions').click()
                    expect(page.locator('#mediaFit')).to_be_visible()
                    page.locator('#wvLiveOptions').click()
                    expect(page.locator('#mediaFit')).to_be_hidden()
                    expect(page.locator('.wvPreviewStage .previewVideo')).to_have_css('opacity','0')
                    self.assertEqual(full_calls,[],'A fresh preview authorization should avoid another play API call')
                    page.unroute('**/api/device/xtream/play',observe_play)
                    print('WV_PREVIEW_HANDOFF '+json.dumps({'format':fmt,'open_ms':round((time.monotonic()-started)*1000),'extra_play_calls':len(full_calls)}),flush=True)
                    self.assertTrue(any(p=='https' and f==fmt and st in (200,206) for p,f,st in media_requests[before:]))
                    expect(page.locator('#play')).to_have_class(re.compile(r'wvLiveControlMode'))
                    page.wait_for_timeout(4500)
                    expect(page.locator('#wvLiveInfo')).to_be_visible()
                    expect(page.locator('#wvLiveOptions')).to_be_focused()
                    fire_back()
                    expect(page.locator('#play')).to_have_class(re.compile(r'cinemaIdle'),timeout=8000)
                    expect(page.locator('#wvLiveInfo')).to_be_hidden()
                    page.keyboard.press('Enter')
                    expect(page.locator('#wvLiveInfo')).to_be_visible()
                    if channel==0:
                        verify_live_remote_isolation(channel_name)
                        # Browsing the quick guide must not replace the playing stream.
                        zap_calls=[]
                        def observe_zap(route):
                            zap_calls.append(1)
                            route.continue_()
                        page.route('**/api/device/xtream/play',observe_zap)
                        epg_calls=[]
                        def observe_epg(route):
                            epg_calls.append(1)
                            route.continue_()
                        page.route('**/api/device/xtream/epg',observe_epg)
                        page.locator('#wvLiveInfo').get_by_role('button',name='Programação',exact=True).click()
                        expect(page.locator('#wvEpgFull .wvEpgRow')).to_have_count(3)
                        expect(page.locator('#wvEpgFull .wvEpgTick')).to_have_count(4)
                        expect(page.locator('#wvEpgFull .wvEpgCell').filter(has_text='Documentário')).to_have_count(3,timeout=20000)
                        expect(page.locator('#wvEpgFull .wvEpgChannel[aria-current=true]')).to_have_text(channel_name)
                        self.assertLessEqual(len(epg_calls),2)
                        future=page.locator('#wvEpgFull .wvEpgCell').filter(has_text='Documentário').first
                        future.focus()
                        page.keyboard.press('Enter')
                        expect(page.locator('#wvEpgFull')).to_be_visible()
                        expect(page.locator('#wvEpgFull .wvEpgDetails')).to_contain_text('Documentário')
                        legacy_key(40)
                        self.assertTrue(page.evaluate("document.activeElement.closest('.wvEpgRow')?.dataset.row==='1'"))
                        page.locator('#wvEpgFull').get_by_role('button',name='+ 30 min',exact=True).click()
                        self.assertLessEqual(len(epg_calls),2)
                        self.assertEqual(zap_calls,[])
                        self.assertTrue(page.evaluate("!document.getElementById('video').paused"))
                        fire_back()
                        expect(page.locator('#wvEpgFull')).to_have_count(0)
                        print('WV_FIRETV_LIVE_EPG_BACK PASS',flush=True)
                        expect(page.locator('#play')).to_be_visible()
                        page.unroute('**/api/device/xtream/epg',observe_epg)
                        print('WV_LIVE_EPG '+json.dumps({'rows':3,'epg_calls':len(epg_calls),'no_zap_on_browse':True,'future_info':True}),flush=True)
                        page.locator('#video').focus()
                        page.keyboard.press('ArrowRight')
                        expect(page.locator('#wvQuickGuide')).to_be_visible()
                        expect(page.locator('#wvQuickGuide .wvQuickChannel')).to_have_count(3)
                        expect(page.locator('#wvQuickGuide [aria-current=true]')).to_have_attribute('aria-label',channel_name)
                        page.keyboard.press('ArrowDown')
                        self.assertEqual(zap_calls,[])
                        fire_back(True)
                        expect(page.locator('#wvQuickGuide')).to_be_visible()
                        fire_back()
                        expect(page.locator('#wvQuickGuide')).to_have_count(0)
                        expect(page.locator('#play')).to_be_visible()
                        self.assertTrue(page.evaluate("!document.getElementById('video').paused"))
                        print('WV_FIRETV_LIVE_GUIDE_BACK PASS',flush=True)
                        page.locator('#video').focus()
                        legacy_key(37)
                        expect(page.locator('#wvQuickGuide')).to_be_visible()
                        expect(page.locator('#wvQuickGuide')).not_to_have_class(re.compile(r'wvGuideRight'))
                        legacy_key(40,'Down')
                        expect(page.locator('#wvQuickGuide').get_by_role('button',name='Canal teste 3',exact=True)).to_be_focused()
                        page.locator('#wvQuickGuide').get_by_role('button',name='Fechar guia',exact=True).focus()
                        legacy_key(13,repeat=True)
                        expect(page.locator('#wvQuickGuide')).to_be_visible()
                        legacy_key(13,'OK')
                        expect(page.locator('#wvQuickGuide')).to_have_count(0)
                        self.assertEqual(zap_calls,[])
                        page.locator('#video').focus()
                        legacy_key(13)
                        expect(page.locator('#wvLiveInfo').get_by_role('button',name='Guia de canais')).to_be_focused()
                        legacy_key(39)
                        expect(page.locator('#wvLiveInfo').get_by_role('button',name='Programação',exact=True)).to_be_focused()
                        expect(page.locator('#wvQuickGuide')).to_have_count(0)
                        page.locator('#wvLiveOptions').focus()
                        legacy_key(13)
                        expect(page.locator('#mediaFit')).to_be_visible()
                        fire_back()
                        expect(page.locator('#mediaFit')).to_be_hidden()
                        expect(page.locator('#play')).to_be_visible()
                        self.assertEqual(zap_calls,[])
                        print('WV_MSX_LEGACY_REMOTE PASS',flush=True)
                        # Waiting longer than the automatic overlay timer must not
                        # return the focus to the video while navigating controls.
                        page.wait_for_timeout(4500)
                        expect(page.locator('#play')).to_have_class(re.compile(r'wvLiveControlMode'))
                        expect(page.locator('#wvLiveOptions')).to_be_focused()
                        expect(page.locator('#wvLiveInfo')).to_be_visible()
                        for key in ['ArrowLeft','ArrowUp','ArrowRight','ArrowDown']:
                            page.keyboard.press(key)
                            expect(page.locator('#play')).to_have_class(re.compile(r'wvLiveControlMode'))
                            expect(page.locator('#wvQuickGuide')).to_have_count(0)
                            self.assertFalse(page.evaluate("document.activeElement===document.getElementById('video')"))
                        legacy_key(427)
                        legacy_key(428)
                        legacy_key(458)
                        self.assertEqual(zap_calls,[])
                        expect(page.locator('#wvEpgFull')).to_have_count(0)
                        fire_back()
                        expect(page.locator('#play')).not_to_have_class(re.compile(r'wvLiveControlMode'))
                        expect(page.locator('#video')).to_be_focused()
                        legacy_key(39)
                        expect(page.locator('#wvQuickGuide')).to_be_visible()
                        legacy_key(427)
                        self.assertEqual(zap_calls,[])
                        fire_back()
                        expect(page.locator('#wvQuickGuide')).to_have_count(0)
                        expect(page.locator('#video')).to_be_focused()
                        expect(page.locator('#play')).to_be_visible()
                        print('WV_LIVE_REMOTE_MODE_ISOLATION PASS',flush=True)
                        # The M3U path alone cannot qualify Xtream's offset API.
                        verify_live_guide_pagination(channel_name)
                        self.assertEqual(zap_calls,[])
                        expect(page.locator('#play')).to_be_visible()
                        page.locator('#video').focus()
                        page.keyboard.press('ArrowUp')
                        page.keyboard.press('ArrowDown')
                        page.keyboard.press('ArrowUp')
                        expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text('Canal teste 3',timeout=20000)
                        page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                        self.assertEqual(len(zap_calls),1)
                        page.locator('#wvLiveInfo').get_by_role('button',name='Último canal').click()
                        expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text(channel_name,timeout=20000)
                        page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                        self.assertEqual(len(zap_calls),2)
                        page.unroute('**/api/device/xtream/play',observe_zap)
                        recovery_calls=[]
                        def transient_zap(route):
                            recovery_calls.append(1)
                            if len(recovery_calls)==1:
                                route.fulfill(status=503,content_type='application/json',body=json.dumps({'error':'Temporary fixture outage'}))
                            else:
                                route.continue_()
                        page.route('**/api/device/xtream/play',transient_zap)
                        page.locator('#video').focus()
                        page.keyboard.press('ArrowUp')
                        expect(page.locator('#wvLiveInfo .wvLiveName')).to_have_text('Canal teste 3',timeout=20000)
                        page.wait_for_function("()=>{const v=document.getElementById('video');return v&&v.readyState>=2&&v.currentTime>0.2&&!v.paused}",timeout=35000)
                        self.assertEqual(len(recovery_calls),2)
                        expect(page.locator('#playRetry')).to_be_hidden()
                        page.unroute('**/api/device/xtream/play',transient_zap)
                        print('WV_LIVE_AUTO_ZAP_RECOVERY '+json.dumps({'injected_status':503,'attempts':2,'recovered':True}),flush=True)
                        print('WV_LIVE_PREMIUM_ZAP '+json.dumps({'guide':True,'rapid_keys':3,'authorizations':1,'last_channel':True}),flush=True)
                    if page.locator('#play').evaluate("el=>el.classList.contains('wvLiveControlMode')"):
                        page.keyboard.press('Escape')
                        expect(page.locator('#play')).to_be_visible()
                        expect(page.locator('#video')).to_be_focused()
                    page.keyboard.press('Escape')
                    expect(page.locator('#wvLiveInfo')).to_have_count(0)
                    page.locator('#topNav').get_by_role('button',name='Ao vivo',exact=True).click()
                    expect(page.locator('.channelButton')).to_have_count(3)
                    print('WV_LIVE_GATEWAY '+json.dumps({'origin':'http','format':fmt,'preview':True,'fullscreen':True,'epg':True}),flush=True)
                self.assertEqual(direct_requests,[])
                self.assertEqual(errors,[])
                ctx.close();browser.close()

if __name__=='__main__':unittest.main()

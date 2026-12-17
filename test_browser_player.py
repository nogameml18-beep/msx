"""Browser integration: actual WhoVision HTTP server, synthetic provider and playable test video."""
import contextlib
import io
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs,urlsplit

from playwright.sync_api import sync_playwright,expect
from catalog_jobs import CatalogJobs
import server

@contextlib.contextmanager
def provider(url):
    q=parse_qs(urlsplit(url).query)
    action=q.get('action',[''])[0]
    if not action:result={'user_info':{'auth':1,'status':'Active'}}
    elif action.endswith('_categories'):result=[{'category_id':'1','category_name':'Ação e aventura'}]
    elif action=='get_series':result=[{'series_id':8,'category_id':'1','name':'Série de ação'}]
    elif action=='get_series_info':result={'info':{'plot':'Uma aventura'},'episodes':{'2':[{'id':'11','title':'Final da temporada seguinte','episode_num':1,'container_extension':'webm'}],'1':[{'id':'10','title':'Segundo episódio','episode_num':2,'container_extension':'webm'},{'id':'9','title':'Piloto','episode_num':1,'container_extension':'webm'}]}}
    elif action=='get_vod_info':result={'info':{'plot':'Sinopse de teste realista','genre':'Ação','duration':'00:45'}}
    elif action=='get_short_epg':
        now=int(time.time())
        result={'epg_listings':[
            {'title':'Notícias','start_timestamp':str(now-900),'stop_timestamp':str(now+900)},
            {'title':'Documentário','start_timestamp':str(now+900),'stop_timestamp':str(now+2700)}]}
    elif action=='get_live_streams':result=[{'stream_id':n,'category_id':'1','name':'Canal teste '+str(n)} for n in (2,3,4)]
    elif action=='get_vod_streams':result=[{'stream_id':n,'category_id':'1','name':'Filme '+str(n),'genre':'Ação','container_extension':'webm','stream_icon':('https://covers.example.invalid/ok.svg' if n==1 else 'https://covers.example.invalid/missing.svg' if n==2 else '')} for n in range(1,64)]
    else:raise AssertionError('Unexpected provider action: '+action)
    yield io.BytesIO(json.dumps(result).encode())

def audit_home_hero_remote(case,page,phase):
    """Measure real D-pad navigation with available catalog cards in both TV sizes."""
    expect(page.locator('.homeHero .primary')).to_be_visible()
    expect(page.locator('.homeHero .heroFavorite')).to_be_visible()
    expect(page.locator('.homeSection .tile').first).to_be_visible()
    # Hero controls are adjacent; unrelated poster style checks are
    # avoidable work on each repeated D-pad event, especially on TV.
    for width,height in ((1280,720),(1920,1080)):
        page.set_viewport_size({'width':width,'height':height})
        page.evaluate('window.scrollTo(0,0)')
        hero_nav=page.evaluate("""() => {
            const primary=document.querySelector('.homeHero .primary'),favorite=document.querySelector('.homeHero .heroFavorite');
            primary.focus({preventScroll:true});
            const original=window.getComputedStyle;
            const availableCards=document.querySelectorAll('.homeSection .tile,.continueTile').length;
            let cardStyleReads=0,totalStyleReads=0,moves=0;
            window.getComputedStyle=function(element,...args){
                totalStyleReads++;
                if(element.matches && element.matches('.tile,.continueTile'))cardStyleReads++;
                return original.call(window,element,...args);
            };
            try{
                for(let n=0;n<12;n++){
                    const right=n%2===0;
                    const e=new KeyboardEvent('keydown',{key:'Unidentified',bubbles:true,cancelable:true,repeat:true});
                    Object.defineProperty(e,'keyCode',{value:right?39:37});
                    document.activeElement.dispatchEvent(e);
                    if(e.defaultPrevented && document.activeElement===(right?favorite:primary))moves++;
                }
                return {availableCards,moves,cardStyleReads,totalStyleReads,restored:document.activeElement===primary};
            }finally{window.getComputedStyle=original;}
        }""")
        print('WV_HOME_HERO_REMOTE_WORK '+json.dumps({'phase':phase,'width':width,**hero_nav}),flush=True)
        case.assertGreater(hero_nav['availableCards'],0,hero_nav)
        case.assertEqual(hero_nav['moves'],12,hero_nav)
        case.assertTrue(hero_nav['restored'],hero_nav)
        case.assertEqual(hero_nav['cardStyleReads'],0,hero_nav)
        case.assertLessEqual(hero_nav['totalStyleReads'],24,hero_nav)
    page.set_viewport_size({'width':1280,'height':720})


class BrowserTests(unittest.TestCase):
    def test_web_player(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            video=folder/'fixture.webm'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=white:s=160x90:r=10','-t','45','-c:v','libvpx','-b:v','80k','-an',str(video)],check=True)
            media=video.read_bytes()
            class Handler(server.Handler):
                def do_GET(self):
                    if self.path!='/fixture.webm':return super().do_GET()
                    start,end=0,len(media)-1
                    match=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
                    if match:
                        start=int(match[1]);end=min(end,int(match[2]) if match[2] else end)
                        if start>end:
                            self.send_response(416);self.send_header('Content-Range',f'bytes */{len(media)}');self.end_headers();return
                    self.send_response(206 if match else 200)
                    self.send_header('Content-Type','video/webm')
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Content-Length',str(end-start+1))
                    if match:self.send_header('Content-Range',f'bytes {start}-{end}/{len(media)}')
                    self.end_headers()
                    try:self.wfile.write(media[start:end+1])
                    except (BrokenPipeError,ConnectionResetError):pass
            server.DB=folder/'legacy.sqlite3';server.PASSWORD='browser-test-password'
            server.PUBLIC='';server.RAILWAY=False;server.SESSIONS.clear();server.ATTEMPTS.clear();server.init()
            jobs=CatalogJobs(folder/'catalog.sqlite3',opener=provider);server.CATALOG_V3=jobs
            http=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{http.server_port}'
            original=jobs.direct.playback
            def fixture_playback(*args):
                original(*args) # validate the signed reference and real authorization path first
                return base+'/fixture.webm'
            jobs.direct.playback=fixture_playback
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    ctx=browser.new_context(viewport={'width':1280,'height':720})
                    page=ctx.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                    page.route('https://covers.example.invalid/ok.svg',lambda route:route.fulfill(status=200,content_type='image/svg+xml',body='<svg xmlns="http://www.w3.org/2000/svg" width="80" height="120"><rect width="80" height="120" fill="purple"/></svg>'))
                    page.route('https://covers.example.invalid/missing.svg',lambda route:route.fulfill(status=404,body=''))
                    evidence_dir=os.environ.get('WV_VISUAL_EVIDENCE_DIR')
                    def capture(target,name):
                        if evidence_dir:
                            directory=Path(evidence_dir)/('cinema-only' if os.environ.get('WV_CINEMA_ONLY')=='1' else 'legacy')
                            directory.mkdir(parents=True,exist_ok=True)
                            target.screenshot(path=str(directory/(name+'.png')),animations='disabled',mask=[target.locator('#code'),target.locator('#pairing'),target.locator('#device')])
                    page.goto(base+'/tv')
                    expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
                    if os.environ.get('WV_CINEMA_ONLY')=='1':
                        expect(page.get_by_role('heading',name='Já é cliente?')).to_be_visible()
                        expect(page.get_by_role('heading',name='Ative seu aparelho')).to_be_visible()
                        expect(page.locator('#entryLoginMount input:disabled')).to_have_count(3)
                        expect(page.locator('#entryLoginMount button')).to_be_disabled()
                        expect(page.locator('#pairing')).to_have_text(re.compile(r'^\d+$'))
                        for width,height in ((854,400),(1280,720),(1920,1080)):
                            page.set_viewport_size({'width':width,'height':height})
                            self.assertTrue(page.evaluate("""() => {
                              const a=document.querySelector('.entryLogin').getBoundingClientRect(),b=document.querySelector('.entryRight').getBoundingClientRect(),c=document.querySelector('#check').getBoundingClientRect();
                              return a.right<=b.left && c.bottom<=innerHeight+2 && document.documentElement.scrollWidth<=innerWidth+2;
                            }"""))
                        page.locator('#check').focus()
                        expect(page.locator('#check')).to_be_focused()
                        capture(page,'activation-1080p')
                        page.set_viewport_size({'width':1280,'height':720})
                        capture(page,'activation-720p')
                        print('WV_PREMIUM_ENTRY_LAYOUT PASS',flush=True)
                    mac=page.locator('#code').inner_text()
                    response=ctx.request.post(base+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD});self.assertEqual(response.status,200)
                    cookie=response.headers['set-cookie'].split(';')[0]
                    def admin(path,data):
                        result=ctx.request.post(base+'/api/admin/'+path,data=data,headers={'Cookie':cookie})
                        self.assertIn(result.status,(200,202),result.text());return result.json()
                    admin('update',{'action':'activate','code':mac,'name':'Browser fixture','days':30})
                    admin('playlists',{'action':'add','code':mac,'name':'Teste Xtream','url':'http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts'})
                    self.assertTrue(jobs.process_one())
                    page.locator('#check').click()
                    expect(page.locator('#catalog')).to_be_visible()
                    expect(page.get_by_role('heading',name='Filmes em destaque')).to_be_visible()
                    expect(page.locator('#topNav')).to_be_visible()
                    self.assertEqual(page.locator('#topNav [data-nav]').count(),5)
                    expect(page.locator('#topNav [data-nav=fav],#topNav [data-nav=recent],#topNav [data-nav=provider]')).to_have_count(0)
                    expect(page.locator('#settingsShortcut')).to_be_visible()
                    expect(page.locator('#settingsShortcut + #profileShortcut')).to_have_count(1)
                    expect(page.locator('.side')).to_be_hidden()
                    # The optional MSX link must never silently register a second
                    # device or use an unrelated browser device token.
                    web_token=page.evaluate("localStorage.getItem('wv_device_token')")
                    pilot=ctx.new_page()
                    duplicate=[]
                    pilot.on('request',lambda req:duplicate.append(req.url) if req.url.endswith('/api/device/register') else None)
                    pilot.goto(base+'/health')
                    pilot.goto(base+'/tv?from=msx')
                    expect(pilot.locator('#state')).to_contain_text('Não foi possível recuperar a ativação')
                    expect(pilot.locator('#activation')).to_be_visible()
                    expect(pilot.locator('#catalog')).to_be_hidden()
                    self.assertIsNone(pilot.evaluate("localStorage.getItem('wv_native_token')"))
                    self.assertEqual(pilot.evaluate("localStorage.getItem('wv_device_token')"),web_token)
                    expect(pilot.locator('#entryExitMsx')).to_be_visible()
                    self.assertEqual(duplicate,[])
                    pilot.locator('#entryExitMsx').click()
                    expect(pilot).to_have_url(base+'/health')
                    # Invalid shared registration: no new device, no repeated status
                    # calls using the same rejected token, even after manual retry.
                    status_requests=[]
                    pilot.on('request',lambda req:status_requests.append(req.url) if req.url.endswith('/api/device/status') else None)
                    page.evaluate("localStorage.setItem('wv_native_token','invalid-fixture-token')")
                    pilot.goto(base+'/tv?from=msx')
                    expect(pilot.locator('#state')).to_contain_text('Registro nativo não encontrado')
                    self.assertEqual(len(status_requests),1)
                    pilot.locator('#check').click()
                    expect(pilot.locator('#state')).to_contain_text('Registro nativo não encontrado')
                    self.assertEqual(len(status_requests),1)
                    self.assertEqual(duplicate,[])
                    # Recovery uses the changed native token without reloading.
                    page.evaluate("(token)=>localStorage.setItem('wv_native_token',token)",web_token)
                    pilot.locator('#check').click()
                    expect(pilot.locator('#catalog')).to_be_visible()
                    expect(pilot.locator('#code')).to_have_text(mac)
                    expect(pilot.locator('#exitMsx')).to_be_visible()
                    self.assertEqual(duplicate,[])
                    self.assertEqual(pilot.evaluate("localStorage.getItem('wv_device_token')"),web_token)
                    self.assertEqual(len(status_requests),2)
                    pilot.locator('#profileShortcut').click()
                    expect(pilot.locator('.profileScreen')).to_contain_text('Cada perfil tem seus favoritos e seu progresso neste aparelho.' if os.environ.get('WV_CINEMA_ONLY')=='1' else 'Os dados do modo nativo ainda são separados')
                    pilot.locator('#exitMsx').click()
                    if os.environ.get('WV_CINEMA_ONLY')=='1':
                        expect(pilot.get_by_role('dialog',name='Deseja sair?')).to_be_visible()
                        expect(pilot.locator('#cinemaExitCancel')).to_be_focused()
                        pilot.locator('#cinemaExitConfirm').click()
                    expect(pilot).to_have_url(base+'/health')
                    pilot.close()
                    # Intercept an HTTPS origin entirely inside the test browser.
                    # Forward only requests to the disposable local HTTP fixture.
                    # The genuine production client code must reject HTTP media.
                    secure=ctx.new_page()
                    secure.on('pageerror',lambda error:errors.append(str(error)))
                    fake_origin='https://cinema-fixture.invalid'
                    def secure_fixture(route):
                        req=route.request
                        path=urlsplit(req.url).path
                        if path not in ('/health','/tv') and not path.startswith('/api/device/'):
                            route.abort()
                            return
                        options={'method':req.method,'headers':{'Content-Type':'application/json'},'max_redirects':0}
                        if req.post_data is not None:options['data']=req.post_data
                        response=ctx.request.fetch(base+path,**options)
                        route.fulfill(response=response)
                    secure.route(fake_origin+'/**',secure_fixture)
                    secure.route('https://covers.example.invalid/**',lambda route:route.fulfill(status=404,body=''))
                    secure.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(web_token)+")")
                    media_requests=[]
                    secure.route(base+'/fixture.webm',lambda route:(media_requests.append(1),route.abort()))
                    secure.goto(fake_origin+'/health')
                    secure.goto(fake_origin+'/tv?from=msx')
                    expect(secure.locator('#catalog')).to_be_visible()
                    if os.environ.get('WV_CINEMA_ONLY')=='1':
                        secure.wait_for_function("window.history.state && window.history.state.wvCinemaBack===1")
                    secure.locator('.homeHero .primary').click()
                    expect(secure.locator('#playBlocked')).to_be_visible()
                    expect(secure.locator('#play')).to_have_class(re.compile('cinemaMode'))
                    expect(secure.locator('#video')).to_be_hidden()
                    expect(secure.locator('#playRetry')).to_be_hidden()
                    if os.environ.get('WV_CINEMA_ONLY')=='1':
                        expect(secure.locator('#cinemaToggle')).to_be_hidden()
                        expect(secure.locator('#playNativeReturn')).to_be_hidden()
                        expect(secure.locator('#nativeSelectionHint')).to_be_hidden()
                        expect(secure.locator('#back')).to_be_focused()
                        expect(secure.locator('#mediaSeek')).to_be_disabled()
                        expect(secure.locator('#premiumTransport')).to_be_hidden()
                        expect(secure.locator('#playBlocked p:not([hidden])')).to_have_text('Não foi possível preparar a transmissão segura. Tente novamente ou consulte o diagnóstico técnico.')
                        self.assertEqual(media_requests,[])
                        capture(secure,'http-error-720p')
                        secure.locator('#back').click()
                        expect(secure.locator('#catalog')).to_be_visible()
                        secure.locator('#topNav').get_by_role('button',name='Ao vivo').click()
                        secure.locator('.channelButton').first.click()
                        expect(secure.locator('.previewBlocked')).to_be_visible()
                        expect(secure.get_by_role('button',name='Voltar ao MSX',exact=True)).to_have_count(0)
                        self.assertEqual(media_requests,[])
                        capture(secure,'live-http-error')
                        entry_url=secure.url
                        expect(secure.locator('#topNav [data-nav=live]')).to_have_attribute('aria-current','page')
                        # TV remote codes and OS web-history back are separate paths.
                        secure.evaluate("""() => {
                          const event=new KeyboardEvent('keydown',{key:'Unidentified',keyCode:10009,which:10009,bubbles:true,cancelable:true});
                          document.activeElement.dispatchEvent(event);
                          if(!event.defaultPrevented)throw Error('TV Back was not consumed');
                        }""")
                        expect(secure.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current','page')
                        expect(secure.locator('#topNav [data-nav=home]')).to_be_focused()
                        secure.locator('#topNav [data-nav=movie]').click()
                        expect(secure.locator('#topNav [data-nav=movie]')).to_have_attribute('aria-current','page')
                        secure.wait_for_timeout(300)
                        secure.evaluate("""() => {
                          window.__wvHistoryAudit={pushes:0,forwards:0,length:history.length};
                          const push=history.pushState.bind(history),forward=history.forward.bind(history);
                          history.pushState=function(...args){window.__wvHistoryAudit.pushes++;return push(...args)};
                          history.forward=function(){window.__wvHistoryAudit.forwards++;return forward()};
                        }""")
                        secure.evaluate("window.history.back()")
                        expect(secure.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current','page')
                        self.assertEqual(secure.url,entry_url)
                        self.assertEqual(secure.evaluate("window.history.state.wvCinemaBack"),1)
                        secure.evaluate("window.history.back()")
                        dialog=secure.get_by_role('dialog',name='Deseja sair?')
                        expect(dialog).to_be_visible()
                        expect(secure.locator('#cinemaExitCancel')).to_be_focused()
                        secure.wait_for_function("window.history.state && window.history.state.wvCinemaBack===1")
                        self.assertEqual(secure.url,entry_url)
                        self.assertEqual(secure.evaluate("window.__wvHistoryAudit.pushes"),0)
                        self.assertEqual(secure.evaluate("window.__wvHistoryAudit.forwards"),2)
                        self.assertTrue(secure.evaluate("history.length===window.__wvHistoryAudit.length"))
                        print('WV_CINEMA_HISTORY_RESTORE_NO_NEW_ENTRY PASS',flush=True)
                        capture(secure,'exit-confirmation-720p')
                        secure.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        expect(secure.locator('#topNav [data-nav=home]')).to_be_focused()
                        self.assertEqual(secure.url,entry_url)
                        secure.keyboard.press('Escape')
                        expect(dialog).to_be_visible()
                        secure.keyboard.press('Escape')
                        expect(dialog).to_be_hidden()
                        self.assertEqual(secure.url,entry_url)
                        # Holding the remote Back key must not repeatedly toggle the dialog.
                        # Home Back from content must reset focus and scroll before offering exit.
                        home_action=secure.locator('.homeSection').filter(has=secure.get_by_role('heading',name='TV ao vivo',exact=True)).get_by_role('button',name='Canal teste 4',exact=True)
                        expect(home_action).to_be_visible()
                        home_action.scroll_into_view_if_needed()
                        home_action.focus()
                        expect(home_action).to_be_focused()
                        self.assertGreater(secure.evaluate('(document.scrollingElement || document.documentElement).scrollTop'),2)
                        secure.keyboard.press('Escape')
                        expect(dialog).to_be_hidden()
                        expect(secure.locator('#topNav [data-nav=home]')).to_be_focused()
                        secure.wait_for_function("(document.scrollingElement || document.documentElement).scrollTop <= 2")
                        self.assertEqual(secure.url,entry_url)
                        capture(secure,'back-home-initial-point-720p')
                        secure.keyboard.press('Escape')
                        expect(dialog).to_be_visible()
                        expect(secure.locator('#cinemaExitCancel')).to_be_focused()
                        secure.evaluate("""() => {
                          for(let i=0;i<5;i++){
                            const event=new KeyboardEvent('keydown',{key:'Escape',repeat:true,bubbles:true,cancelable:true});
                            document.activeElement.dispatchEvent(event);
                            if(!event.defaultPrevented)throw Error('Repeated Back was not consumed');
                          }
                        }""")
                        expect(dialog).to_be_visible()
                        expect(secure.locator('#cinemaExitCancel')).to_be_focused()
                        secure.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        expect(secure.locator('#topNav [data-nav=home]')).to_be_focused()
                        self.assertEqual(secure.url,entry_url)
                        # Native Enter autorepeat must not activate a different button after focus moves.
                        secure.keyboard.press('Escape')
                        expect(dialog).to_be_visible()
                        expect(secure.locator('#cinemaExitCancel')).to_be_focused()
                        secure.evaluate("""() => {
                          window.__wvOkAudit={cancel:0,home:0};
                          document.getElementById('cinemaExitCancel').addEventListener('click',()=>window.__wvOkAudit.cancel++);
                          document.querySelector('#topNav [data-nav=home]').addEventListener('click',()=>window.__wvOkAudit.home++);
                        }""")
                        secure.keyboard.down('Enter')
                        expect(dialog).to_be_hidden()
                        expect(secure.locator('#topNav [data-nav=home]')).to_be_focused()
                        for _ in range(5):
                            secure.keyboard.down('Enter')
                        secure.keyboard.up('Enter')
                        self.assertEqual(secure.evaluate("window.__wvOkAudit"),{'cancel':1,'home':0})
                        self.assertEqual(secure.url,entry_url)
                        # A fresh press is not blocked; repeats never submit another button.
                        secure.keyboard.press('Escape')
                        expect(dialog).to_be_visible()
                        secure.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        print('WV_CINEMA_NATIVE_ENTER_REPEAT_SINGLE_ACTION PASS',flush=True)
                        # Fire TV Back arrives as Android key code 4, not Escape.
                        fire_back = """(repeat=false) => {
                          for (const type of ['keydown','keyup']) {
                            const event = new KeyboardEvent(type,{key:'Unidentified',bubbles:true,cancelable:true,repeat});
                            Object.defineProperty(event,'keyCode',{value:4});
                            document.activeElement.dispatchEvent(event);
                            if (!event.defaultPrevented) throw Error('Fire TV Back was not consumed: '+type);
                          }
                        }"""
                        home_action.scroll_into_view_if_needed()
                        home_action.focus()
                        secure.evaluate(fire_back)
                        expect(dialog).to_be_hidden()
                        expect(secure.locator('#topNav [data-nav=home]')).to_be_focused()
                        secure.wait_for_function("(document.scrollingElement || document.documentElement).scrollTop <= 2")
                        secure.evaluate(fire_back)
                        expect(dialog).to_be_visible()
                        expect(secure.locator('#cinemaExitCancel')).to_be_focused()
                        secure.evaluate(fire_back,True)
                        expect(dialog).to_be_visible()
                        secure.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        self.assertEqual(secure.url,entry_url)
                        # A single physical Back may arrive as both a DOM key and a host history transition.
                        # The history guard must restore its existing entry, not invoke Back a second time.
                        home_action.scroll_into_view_if_needed()
                        home_action.focus()
                        expect(home_action).to_be_focused()
                        secure.wait_for_function("window.history.state && window.history.state.wvCinemaBack===1")
                        audit=secure.evaluate("({...window.__wvHistoryAudit})")
                        secure.evaluate("""() => {
                          const event=new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true});
                          document.activeElement.dispatchEvent(event);
                          if(!event.defaultPrevented)throw Error('Back was not consumed');
                          window.history.back();
                        }""")
                        secure.wait_for_function("(before)=>window.__wvHistoryAudit.forwards===before+1 && history.state && history.state.wvCinemaBack===1",arg=audit['forwards'])
                        expect(dialog).to_be_hidden()
                        expect(secure.locator('#topNav [data-nav=home]')).to_be_focused()
                        self.assertEqual(secure.url,entry_url)
                        self.assertEqual(secure.evaluate("window.__wvHistoryAudit.pushes"),audit['pushes'])
                        self.assertEqual(secure.evaluate("history.length"),audit['length'])
                        secure.keyboard.press('Escape')
                        expect(dialog).to_be_visible()
                        secure.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        print('WV_CINEMA_BACK_DOM_AND_HISTORY_SINGLE_DISPATCH PASS',flush=True)
                        # Simulate an Android host navigating away without a DOM Back event.
                        # The native MSX container itself is not available in Chromium.
                        secure.evaluate("""() => {
                          Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (Linux; Android 9; AFTMM)',configurable:true});
                          window.dispatchEvent(new Event('pagehide'));
                        }""")
                        self.assertGreater(int(secure.evaluate("localStorage.getItem('wv_cinema_unconfirmed_return_v1')")),0)
                        plugin=server.ASSETS['plugin.html']
                        welcome=plugin[plugin.index('function cinemaWelcome('):plugin.index('function home(d,cb)',plugin.index('function cinemaWelcome('))]
                        # Include the real request builder used by compatibility/retry screens.
                        request_builder=next(line for line in plugin.splitlines() if line.startswith('function req('))
                        welcome="var base=location.protocol+'//'+location.host+'/msx/plugin.html'; "+request_builder+"; "+welcome
                        native_root="() => { var state='active'; "+welcome+"; var result; cinemaWelcome({},function(d){result=d},0);return result; }"
                        fallback=secure.evaluate(native_root)
                        self.assertEqual(fallback['headline'],'Deseja sair?')
                        self.assertNotIn('action',fallback)
                        self.assertEqual(fallback['pages'][0]['items'][2]['title'],'Não, continuar')
                        self.assertEqual(fallback['pages'][0]['items'][-1]['action'],'exit')
                        self.assertEqual(fallback['pages'][0]['items'][-1]['title'],'Sim, sair')
                        self.assertIsNone(secure.evaluate("localStorage.getItem('wv_cinema_unconfirmed_return_v1')"))
                        self.assertTrue(secure.evaluate(native_root)['action'].startswith('link:'))
                        secure.evaluate("localStorage.setItem('wv_cinema_unconfirmed_return_v1',String(Date.now()-31000))")
                        self.assertTrue(secure.evaluate(native_root)['action'].startswith('link:'))
                        secure.evaluate("window.dispatchEvent(new Event('pagehide'));window.dispatchEvent(new Event('pageshow'));delete navigator.userAgent")
                        self.assertIsNone(secure.evaluate("localStorage.getItem('wv_cinema_unconfirmed_return_v1')"))
                        secure.evaluate("localStorage.setItem('wv_cinema_confirmed_exit_v1',String(Date.now()))")
                        confirmed_root=secure.evaluate(native_root)
                        self.assertEqual(confirmed_root['action'],'system:tvx:exit')
                        self.assertFalse(confirmed_root['restore'])
                        self.assertIsNone(secure.evaluate("localStorage.getItem('wv_cinema_confirmed_exit_v1')"))
                        self.assertTrue(secure.evaluate(native_root)['action'].startswith('link:'))
                        secure.evaluate("localStorage.setItem('wv_cinema_confirmed_exit_v1',String(Date.now()-16000))")
                        self.assertTrue(secure.evaluate(native_root)['action'].startswith('link:'))
                        # MSX validation setting is host-wide: changing it must require an explicit choice.
                        startup="(value) => new Promise((resolve,reject) => { var deadline=setTimeout(()=>reject(Error('MSX startup fixture returned no response: '+String(value))),2500); var state='active'; "+welcome+"; var TVXInteractionPlugin={requestData:function(id,cb){if(id!=='info')throw Error('Unexpected request');if(value!=='timeout')cb(value==='unknown-platform'?{}:{info:{platform:value==='uwp'?'uwp':'tizen',application:{settings:{validateLinks:value}}}})}}; cinemaWelcomeWithSettings({},function(d){clearTimeout(deadline);resolve(d)}); })"
                        secure.evaluate("localStorage.removeItem('wv_direct_launch_approved_v1')")
                        setup=secure.evaluate(startup,1)
                        self.assertNotIn('action',setup)
                        direct_button=next(i for i in setup['pages'][0]['items'] if i.get('id')=='wv_direct_launch')
                        self.assertEqual(direct_button['action'],'[interaction:commit:message:wv-direct-launch-approved|silent:settings:validate_links:0|link:'+fake_origin+'/tv?from=msx]')
                        setup_items={i.get('id'):i for i in setup['pages'][0]['items']}
                        self.assertIn('todo o MSX',setup_items['wv_entry_description']['text'])
                        self.assertIn('Links incompatíveis podem travar o MSX',setup_items['wv_entry_risk']['text'])
                        self.assertIn('Reative a validação nas configurações do MSX',setup_items['wv_entry_reenable']['text'])
                        self.assertEqual(setup_items['wv_cinema_enter']['action'],'link:'+fake_origin+'/tv?from=msx')
                        self.assertIsNone(secure.evaluate("localStorage.getItem('wv_direct_launch_approved_v1')"))
                        # Duplicate host replies must not emit two startup actions or bypass the first result.
                        duplicate_reply="() => new Promise(resolve => { var state='active'; "+welcome+"; var results=[]; var TVXInteractionPlugin={requestData:function(id,cb){cb({info:{platform:'tizen',application:{settings:{validateLinks:1}}}});cb({info:{platform:'tizen',application:{settings:{validateLinks:0}}}})}}; cinemaWelcomeWithSettings({},function(d){results.push(d)}); setTimeout(function(){resolve(results)},50); })"
                        replies=secure.evaluate(duplicate_reply)
                        self.assertEqual(len(replies),1)
                        self.assertNotIn('action',replies[0])
                        self.assertTrue(any(i.get('id')=='wv_direct_launch' for i in replies[0]['pages'][0]['items']))
                        print('WV_MSX_STARTUP_DUPLICATE_REPLY_SINGLE_DISPATCH PASS',flush=True)
                        self.assertEqual(secure.evaluate(startup,0)['action'],'link:'+fake_origin+'/tv?from=msx')
                        self.assertEqual(secure.evaluate(startup,False)['action'],'link:'+fake_origin+'/tv?from=msx')
                        self.assertNotIn('action',secure.evaluate(startup,True))
                        self.assertNotIn('action',secure.evaluate(startup,None))
                        self.assertNotIn('action',secure.evaluate(startup,'timeout'))
                        secure.evaluate("localStorage.setItem('wv_direct_launch_approved_v1','1')")
                        for unknown in (None,'timeout','unknown-platform','uwp'):
                            guarded=secure.evaluate(startup,unknown)
                            self.assertNotIn('action',guarded)
                            self.assertNotIn('validate_links:0',json.dumps(guarded))
                            if unknown in ('timeout','unknown-platform','uwp'):
                                self.assertNotIn('link:',json.dumps(guarded))
                                self.assertEqual(guarded['headline'],'WhoVision | Compatibilidade')
                            else:
                                self.assertEqual(guarded['headline'],'WhoVision | Verificar abertura')
                            retry=next(i for i in guarded['pages'][0]['items'] if i.get('id') in ('wv_entry_retry','wv_windows_check'))
                            self.assertEqual(retry['action'],'content:request:interaction:home@'+fake_origin+'/msx/plugin.html')
                        print('WV_MSX_BROWSER_UNKNOWN_HOST_NO_AUTOLAUNCH PASS',flush=True)
                        self.assertNotIn('action',secure.evaluate(startup,1))
                        secure.evaluate("localStorage.setItem('wv_cinema_confirmed_exit_v1',String(Date.now()))")
                        self.assertEqual(secure.evaluate(startup,1)['action'],'system:tvx:exit')
                        secure.evaluate("localStorage.removeItem('wv_direct_launch_approved_v1')")
                        print('WV_MSX_DIRECT_LAUNCH_EXPLICIT_CONSENT_SIMULATION PASS',flush=True)
                        print('WV_FIRETV_CONFIRMED_EXIT_NATIVE_ACTION_SIMULATION PASS',flush=True)
                        print('WV_FIRETV_UNCONFIRMED_NATIVE_RETURN_FALLBACK_SIMULATION PASS',flush=True)
                        print('WV_FIRETV_BACK_CODE4_SIMULATION PASS',flush=True)
                        # Even if focus remains on Home, a scrolled page must first return to the top.
                        secure.evaluate("""() => {
                          document.querySelector('#topNav [data-nav=home]').focus({preventScroll:true});
                          window.scrollTo(0,document.documentElement.scrollHeight);
                        }""")
                        secure.wait_for_function("(document.scrollingElement || document.documentElement).scrollTop > 2")
                        secure.evaluate(fire_back)
                        expect(dialog).to_be_hidden()
                        expect(secure.locator('#topNav [data-nav=home]')).to_be_focused()
                        secure.wait_for_function("[document.scrollingElement,document.body,document.getElementById('catalog'),document.getElementById('content')].every(n=>!n||n.scrollTop<=2)")
                        secure.evaluate(fire_back)
                        expect(dialog).to_be_visible()
                        secure.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        print('WV_CINEMA_BOTTOM_TO_TOP_BEFORE_EXIT PASS',flush=True)
                        print('WV_CINEMA_HOME_TWO_STAGE_BACK PASS',flush=True)
                        print('WV_CINEMA_EXIT_REPEAT_FOCUS PASS',flush=True)
                        capture(secure,'remote-back-home-720p')
                        secure.keyboard.press('Escape')
                        expect(dialog).to_be_visible()
                        secure.keyboard.press('ArrowRight')
                        expect(secure.locator('#cinemaExitConfirm')).to_be_focused()
                        secure.keyboard.press('Enter')
                        expect(secure).to_have_url(fake_origin+'/health')
                        print('WV_CINEMA_EXIT_CONFIRM PASS',flush=True)
                        print('WV_CINEMA_REMOTE_BACK PASS',flush=True)
                        secure.close()
                        # Emulate only the documented Samsung application API, not an actual TV.
                        native_exit=ctx.new_page()
                        native_exit.on('pageerror',lambda error:errors.append(str(error)))
                        native_exit.route(fake_origin+'/**',secure_fixture)
                        native_exit.add_init_script("""window.__exitCalls=0;window.tizen={application:{getCurrentApplication:function(){return {exit:function(){window.__exitCalls++}}}}};""")
                        native_exit.goto(fake_origin+'/tv?from=msx')
                        expect(native_exit.locator('#catalog')).to_be_visible()
                        native_exit.locator('#topNav [data-nav=home]').focus()
                        native_exit.keyboard.press('Escape')
                        expect(native_exit.get_by_role('dialog',name='Deseja sair?')).to_be_visible()
                        native_exit.keyboard.press('Enter')
                        self.assertEqual(native_exit.evaluate('window.__exitCalls'),0)
                        native_exit.keyboard.press('Escape')
                        expect(native_exit.get_by_role('dialog',name='Deseja sair?')).to_be_visible()
                        native_exit.locator('#cinemaExitConfirm').click()
                        self.assertEqual(native_exit.evaluate('window.__exitCalls'),1)
                        self.assertEqual(native_exit.evaluate("localStorage.getItem('wv_native_token')"),web_token)
                        # Simulate a cached document restored after committing
                        # to exit; Chromium is not the physical native host.
                        native_exit.evaluate("localStorage.setItem('wv_cinema_confirmed_exit_v1',String(Date.now()))")
                        with native_exit.expect_navigation(wait_until='domcontentloaded'):
                            native_exit.evaluate("setTimeout(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})),0)")
                        expect(native_exit.locator('#catalog')).to_be_visible()
                        expect(native_exit.locator('#activation')).to_be_hidden()
                        self.assertEqual(native_exit.evaluate("localStorage.getItem('wv_native_token')"),web_token)
                        self.assertIsNone(native_exit.evaluate("localStorage.getItem('wv_cinema_confirmed_exit_v1')"))
                        self.assertEqual(native_exit.evaluate('window.__exitCalls'),0)
                        native_exit.locator('#topNav [data-nav=home]').focus()
                        native_exit.keyboard.press('Escape')
                        expect(native_exit.get_by_role('dialog',name='Deseja sair?')).to_be_visible()
                        native_exit.keyboard.press('Enter')
                        expect(native_exit.get_by_role('dialog',name='Deseja sair?')).to_be_hidden()
                        print('WV_CINEMA_CACHED_EXIT_REENTRY PASS',flush=True)
                        native_exit.close()
                        reopened=ctx.new_page()
                        reopened.route(fake_origin+'/**',secure_fixture)
                        registrations=[]
                        reopened.on('request',lambda req:registrations.append(req.url) if req.url.endswith('/api/device/register') else None)
                        reopened.goto(fake_origin+'/tv?from=msx')
                        expect(reopened.locator('#catalog')).to_be_visible()
                        expect(reopened.locator('#activation')).to_be_hidden()
                        self.assertEqual(registrations,[])
                        self.assertEqual(reopened.evaluate("localStorage.getItem('wv_native_token')"),web_token)
                        reopened.close()
                        print('WV_CINEMA_NATIVE_EXIT_REOPEN_SIMULATION PASS',flush=True)
                        expect(page.locator('.homeHero h1')).to_be_visible()
                        films=page.locator('.homeSection').filter(has=page.get_by_role('heading',name='Filmes em destaque')).locator('.tile')
                        expect(films.first).to_be_visible()
                        for width,height in ((1280,720),(1920,1080),(854,400)):
                            page.set_viewport_size({'width':width,'height':height})
                            page.locator('.homeHero .primary').focus()
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth+2"))
                            capture(page,f'home-{width}x{height}')
                        page.set_viewport_size({'width':1280,'height':720})
                        films.first.focus()
                        page.keyboard.press('ArrowRight')
                        expect(films.nth(1)).to_be_focused()
                        self.assertEqual(films.nth(1).evaluate("(e)=>getComputedStyle(e).outlineColor"),'rgb(218, 178, 255)')
                        capture(page,'catalog-focus-720p')
                        page.emulate_media(reduced_motion='reduce')
                        self.assertEqual(films.nth(1).locator('.poster').evaluate("(e)=>getComputedStyle(e.querySelector('img')||e).transform"),'none')
                        page.emulate_media(reduced_motion='no-preference')
                        films.first.click()
                        expect(page.locator('#detailPlay')).to_be_focused()
                        capture(page,'movie-detail-720p')
                        page.keyboard.press('Escape')
                        expect(films.first).to_be_focused()
                        print('WV_CINEMA_VISUAL_FOCUS PASS',flush=True)
                        films.first.click()
                        with page.expect_request(lambda req:req.url.endswith('/api/device/xtream/play') and req.method=='POST') as playback_request:
                            page.locator('#detailPlay').click()
                        self.assertIs(playback_request.value.post_data_json.get('vod_auto'),False)
                        expect(page.locator('#play')).to_have_class(re.compile('cinemaMode'))
                        expect(page.locator('#cinemaToggle')).to_be_hidden()
                        expect(page.locator('#premiumTransport')).to_be_visible()
                        page.wait_for_function("document.getElementById('video').currentTime>0.2",timeout=20000)
                        page.locator('#mediaToggle').click()
                        page.wait_for_function("document.getElementById('video').paused")
                        page.locator('#mediaForward10').click()
                        page.wait_for_function("document.getElementById('video').currentTime>=10")
                        expect(page.locator('#play')).to_have_class(re.compile('cinemaMode'))
                        page.wait_for_function("Number(document.getElementById('mediaSeek').value)>=10")
                        capture(page,'player-bright-scene-720p')
                        page.locator('#mediaForward10').click()
                        page.wait_for_function("document.getElementById('video').currentTime>=20")
                        page.locator('#mediaBack10').click()
                        page.wait_for_function("document.getElementById('video').currentTime>=10 && document.getElementById('video').currentTime<15")
                        page.locator('#mediaSeek').evaluate("(e)=>{e.value='25';e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))}")
                        page.wait_for_function("Math.abs(document.getElementById('video').currentTime-25)<1")
                        page.keyboard.press('Escape')
                        expect(page.locator('#catalog')).to_be_visible()
                        expect(films.first).to_be_focused()
                        expect(page.locator('.continueSection')).to_be_visible()
                        capture(page,'return-same-cover-720p')
                        films.first.click()
                        expect(page.locator('#detailPlay')).to_contain_text('Retomar')
                        page.keyboard.press('Escape')
                        page.reload()
                        expect(page.locator('.continueTile').first).to_be_visible()
                        page.locator('.continueTile').first.click()
                        page.wait_for_function("document.getElementById('video').currentTime>=24 && document.getElementById('video').currentTime<35",timeout=20000)
                        capture(page,'resume-after-reopen-720p')
                        page.locator('#back').click()
                        expect(page.locator('#catalog')).to_be_visible()
                        self.assertEqual(errors,[])
                        print('WV_CINEMA_RETURN_RESUME PASS',flush=True)
                        print('WV_CINEMA_ONLY_BROWSER PASS',flush=True)
                        return
                    expect(secure.locator('#playNativeReturn')).to_be_focused()
                    expect(secure.locator('#playBlocked')).to_contain_text('HTTP')
                    for width,height in ((854,400),(1280,720),(1920,1080)):
                        secure.set_viewport_size({'width':width,'height':height})
                        expect(secure.locator('#play')).to_have_class(re.compile('mediaBlocked'))
                        geometry=secure.evaluate("""() => {
                          const button=document.querySelector('#playNativeReturn');
                          const a=button.getBoundingClientRect(),b=document.querySelector('#premiumTransport').getBoundingClientRect();
                          const hit=document.elementFromPoint(a.x+a.width/2,a.y+a.height/2);
                          return {noOverlap:a.bottom<=b.top+1,visible:a.top>=0&&a.bottom<=innerHeight,hit:button.contains(hit)};
                        }""")
                        self.assertTrue(all(geometry.values()),str((width,height,geometry)))
                    print('WV_HTTP_BLOCKED_LAYOUT PASS',flush=True)
                    self.assertEqual(media_requests,[])
                    secure.locator('#back').click()
                    secure.locator('#topNav').get_by_role('button',name='Ao vivo').click()
                    secure.locator('.channelButton').first.click()
                    expect(secure.locator('.previewBlocked')).to_be_visible()
                    expect(secure.locator('.previewVideo')).to_be_hidden()
                    expect(secure.locator('.previewControls')).to_be_disabled()
                    self.assertEqual(media_requests,[])
                    secure.get_by_role('button',name='Voltar ao MSX',exact=True).click()
                    expect(secure).to_have_url(fake_origin+'/health')
                    handoff=secure.evaluate("JSON.parse(localStorage.getItem('wv_cinema_native_selection_v1'))")
                    self.assertEqual(handoff['kind'],'live')
                    self.assertEqual(handoff['id'],'2')
                    self.assertEqual(handoff['category'],'1')
                    self.assertEqual(handoff['profile'],'principal')
                    self.assertEqual(set(handoff),{'device','list','revision','profile','kind','id','category','series','created'})
                    self.assertNotIn(web_token,json.dumps(handoff))
                    secure.close()
                    page.evaluate("localStorage.removeItem('wv_native_token')")
                    expect(page.locator('#exitMsx')).to_be_hidden()
                    def nav(name):
                        page.locator('#topNav').get_by_role('button',name=name,exact=False).click()
                    # Delay the second Home rail to exercise incremental banner updates.
                    nav('Filmes')
                    pending_series=[]
                    def delay_home_series(route):
                        payload=route.request.post_data_json or {}
                        if payload.get('kind')=='series':pending_series.append(route)
                        else:route.continue_()
                    page.route('**/api/device/xtream/page',delay_home_series)
                    try:
                        nav('Início')
                        initial_dots=page.locator('.homeHero .dots button')
                        expect(initial_dots).to_have_count(4)
                        initial_dots.first.focus()
                        page.evaluate("window.__wvHeroDot=document.activeElement;window.__wvHeroTitle=document.querySelector('.homeHero h1')")
                        # Poll through Playwright so its synchronous event loop dispatches routes.
                        for _ in range(40):
                            if pending_series:break
                            page.wait_for_timeout(50)
                        self.assertTrue(pending_series,'Expected deferred series page')
                        for route in pending_series:route.continue_()
                        expect(initial_dots.nth(4)).to_be_visible()
                        self.assertTrue(page.evaluate("document.activeElement===window.__wvHeroDot && document.querySelector('.homeHero h1')===window.__wvHeroTitle"))
                        initial_dots.nth(4).focus();page.keyboard.press('Enter')
                        expect(page.locator('.homeHero h1')).to_have_text('Série de ação')
                        expect(initial_dots.nth(4)).to_be_focused()
                        initial_dots.first.focus();page.keyboard.press('Enter')
                        print('WV_HOME_HERO_INCREMENTAL PASS',flush=True)
                    finally:
                        page.unroute('**/api/device/xtream/page',delay_home_series)
                    # 720p and 1080p TV layout: no horizontal page overflow, usable rails and remote focus.
                    expect(page.locator('.homeHero')).to_be_visible()
                    # Wide landscape device from the physical test: header and hero
                    # must not overlap at the top of the catalogue.
                    page.set_viewport_size({'width':1356,'height':610})
                    page.evaluate('window.scrollTo(0,0)')
                    page.wait_for_function("window.scrollY===0")
                    self.assertTrue(page.evaluate("""() => {
                        const hero=document.querySelector('.homeHero'), header=document.querySelector('.top');
                        return hero.getBoundingClientRect().top>=header.getBoundingClientRect().bottom-1 &&
                          document.documentElement.scrollWidth<=innerWidth+1;
                    }"""))
                    page.set_viewport_size({'width':1280,'height':720})
                    expect(page.locator('#searchShortcut')).to_be_visible()
                    expect(page.locator('#search')).to_be_hidden()
                    page.locator('#searchShortcut').click()
                    expect(page.locator('#search')).to_be_focused()
                    expect(page.locator('#searchShortcut')).to_have_attribute('aria-expanded','true')
                    page.locator('#searchShortcut').click()
                    expect(page.locator('#search')).to_be_hidden()
                    expect(page.locator('#refresh')).to_be_visible()
                    expect(page.locator('#profileShortcut')).to_be_visible()
                    expect(page.locator('#profileShortcut svg')).to_have_count(1)
                    expect(page.locator('#topClock')).to_have_text(re.compile(r'^\d{2}:\d{2}$'))
                    expect(page.locator('.homeUtilities')).to_be_visible()
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"))
                    self.assertTrue(page.evaluate("document.querySelector('.homeHero').getBoundingClientRect().height >= 260"))
                    home=page.locator('#topNav [data-nav=home]')
                    home.focus();page.keyboard.press('ArrowRight')
                    expect(page.locator('#topNav [data-nav=live]')).to_be_focused()
                    page.keyboard.press('ArrowLeft');expect(home).to_be_focused()
                    page.keyboard.press('Enter');expect(home).to_be_focused()
                    expect(home).to_have_attribute('aria-current','page')
                    expect(page.locator('.homeHero .dots button').first).to_be_visible()
                    self.assertTrue(page.evaluate("""() => Array.from(document.querySelectorAll('.homeHero .dots button')).every(b=>{const c=getComputedStyle(b,'::after');return parseFloat(c.height)===6 && parseFloat(c.width)===(b.classList.contains('active')?18:6)})"""),'Carousel indicators must be dots or horizontal active pill')
                    dots=page.locator('.homeHero .dots button')
                    dots.first.focus();page.keyboard.press('Enter')
                    expect(dots.first).to_be_focused()
                    expect(dots.first).to_have_attribute('aria-pressed','true')
                    expect(page.locator('.homeHero .heroSynopsis')).to_have_text('Sinopse de teste realista')
                    hero_fav=page.locator('.homeHero .heroFavorite[aria-pressed]')
                    expect(hero_fav).to_have_attribute('aria-pressed','false')
                    hero_fav.focus();page.keyboard.press('Enter')
                    expect(hero_fav).to_be_focused()
                    expect(hero_fav).to_have_attribute('aria-pressed','true')
                    expect(page.locator('[data-personal=fav] .personalPoster')).to_have_count(1)
                    page.keyboard.press('Enter')
                    expect(hero_fav).to_be_focused()
                    expect(hero_fav).to_have_attribute('aria-pressed','false')
                    expect(page.locator('[data-personal=fav]')).to_have_count(0)
                    # Adjacent rails keep focus within the current row horizontally.
                    films=page.locator('.homeSection').filter(has=page.get_by_role('heading',name='Filmes em destaque')).locator('.tile')
                    series=page.locator('.homeSection').filter(has=page.get_by_role('heading',name='Séries em destaque')).locator('.tile')
                    expect(series.first).to_be_visible()
                    audit_home_hero_remote(self,page,'web-default')
                    films.first.focus();page.keyboard.press('ArrowLeft')
                    expect(films.first).to_be_focused()
                    page.keyboard.press('ArrowRight');expect(films.nth(1)).to_be_focused()
                    # Burst of actual legacy key events must move once per event
                    # without rescanning the entire document or the current rail.
                    result=page.evaluate("""() => {
                        const first=document.activeElement, rail=first.closest('.rail');
                        const cards=Array.from(rail.querySelectorAll('.tile'));
                        const start=cards.indexOf(first), docQuery=document.querySelectorAll, railQuery=rail.querySelectorAll;
                        let globalScans=0,railScans=0,moves=0;
                        document.querySelectorAll=function(...args){globalScans++;return docQuery.apply(this,args)};
                        rail.querySelectorAll=function(...args){railScans++;return railQuery.apply(this,args)};
                        try{
                          for(const [delta,code] of [[1,39],[1,39],[-1,37],[-1,37]]){
                            const before=cards.indexOf(document.activeElement);
                            const e=new KeyboardEvent('keydown',{key:'Unidentified',bubbles:true,cancelable:true,repeat:true});
                            Object.defineProperty(e,'keyCode',{value:code});
                            document.activeElement.dispatchEvent(e);
                            if(e.defaultPrevented&&cards.indexOf(document.activeElement)===before+delta)moves++;
                          }
                          return {globalScans,railScans,moves,restored:cards.indexOf(document.activeElement)===start};
                        }finally{document.querySelectorAll=docQuery;rail.querySelectorAll=railQuery}
                    }""")
                    self.assertEqual(result,{'globalScans':0,'railScans':0,'moves':4,'restored':True})
                    print('WV_REMOTE_RAIL_FAST_PATH PASS '+json.dumps(result),flush=True)
                    # Vertical repeated legacy remote keys cross the same two
                    # rails without a document or descendant focus scan.
                    vertical=page.evaluate("""() => {
                        const first=document.activeElement,from=first.closest('.rail');
                        const rails=Array.from(document.querySelectorAll('#content .rail,#content .continueRail')).filter(r=>r.getClientRects().length&&r.querySelector('.tile,.continueTile'));
                        const to=rails[rails.indexOf(from)+1],docQuery=document.querySelectorAll,fromQuery=from.querySelectorAll,toQuery=to.querySelectorAll;
                        let globalScans=0,railScans=0,moves=0;
                        document.querySelectorAll=function(...args){globalScans++;return docQuery.apply(this,args)};
                        from.querySelectorAll=function(...args){railScans++;return fromQuery.apply(this,args)};
                        to.querySelectorAll=function(...args){railScans++;return toQuery.apply(this,args)};
                        try{
                            for(let n=0;n<12;n++){
                                const key=new KeyboardEvent('keydown',{key:'Unidentified',bubbles:true,cancelable:true,repeat:true});
                                Object.defineProperty(key,'keyCode',{value:n%2===0?40:38});
                                document.activeElement.dispatchEvent(key);
                                if(key.defaultPrevented&&(n%2===0?to:from).contains(document.activeElement))moves++;
                            }
                            return {globalScans,railScans,moves};
                        }finally{document.querySelectorAll=docQuery;from.querySelectorAll=fromQuery;to.querySelectorAll=toQuery}
                    }""")
                    self.assertEqual(vertical,{'globalScans':0,'railScans':0,'moves':12})
                    print('WV_HOME_VERTICAL_REMOTE_BURST PASS '+json.dumps(vertical),flush=True)
                    page.keyboard.press('ArrowDown')
                    expect(page.locator('.homeSection').filter(has=page.get_by_role('heading',name='Séries em destaque')).locator('.tile:focus')).to_have_count(1)
                    page.keyboard.press('ArrowUp')
                    expect(page.locator('.homeSection').filter(has=page.get_by_role('heading',name='Filmes em destaque')).locator('.tile:focus')).to_have_count(1)
                    dots.first.focus()
                    page.evaluate('window.scrollTo(0,0)')
                    page.set_viewport_size({'width':1920,'height':1080})
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"))
                    self.assertTrue(page.evaluate("parseFloat(getComputedStyle(document.querySelector('.homeHero h1')).fontSize)>=40"))
                    evidence=os.environ.get('WV_VISUAL_EVIDENCE_DIR')
                    if evidence:
                        output=Path(evidence);output.mkdir(parents=True,exist_ok=True)
                        page.screenshot(path=str(output/'web-home-1080p.png'),animations='disabled')
                    page.set_viewport_size({'width':1280,'height':720})
                    self.assertTrue(page.evaluate("""() => {const nav=document.querySelector('#topNav'), bounds=nav.getBoundingClientRect();return Array.from(nav.querySelectorAll('button')).every(b=>{const r=b.getBoundingClientRect();return r.left>=bounds.left-1&&r.right<=bounds.right+1})}"""),'TV menu labels must all fit at 1280x720')
                    # Keep the initial film rail useful without requiring vertical scrolling at HD.
                    self.assertGreaterEqual(page.evaluate("""() => {
                        const rail=document.querySelector('#content .rail');
                        if(!rail)return 0;
                        const bounds=rail.getBoundingClientRect();
                        return Array.from(rail.querySelectorAll('.tile')).filter(tile=>{
                            const r=tile.getBoundingClientRect(),name=tile.querySelector('.name');
                            return name&&r.left>=bounds.left-1&&r.right<=bounds.right+1&&
                                name.getBoundingClientRect().bottom<=innerHeight+1;
                        }).length;
                    }"""),8,'HD Home must show at least eight full film cards with readable titles')
                    if evidence:page.screenshot(path=str(output/'web-home-720p.png'),animations='disabled')
                    page.get_by_role('button',name='🎲 Escolher por mim').click()
                    expect(page.get_by_role('heading',name='Sessão Surpresa')).to_be_visible()
                    page.get_by_role('button',name='Escolher um filme').click()
                    expect(page.locator('.surprisePick .tile')).to_be_visible()
                    first_title=page.locator('.surprisePick .tile').inner_text()
                    page.get_by_role('button',name='Outra sugestão').click()
                    self.assertNotEqual(page.locator('.surprisePick .tile').inner_text(),first_title)
                    expect(page.locator('#play')).to_be_hidden()
                    nav('Filmes')
                    expect(page.locator('.vodGrid .tile')).to_have_count(60)
                    expect(page.locator('.vodCount')).to_have_text('1–60 de 63 títulos')
                    for width,height in ((1280,720),(1920,1080)):
                        page.set_viewport_size({'width':width,'height':height})
                        page.locator('.vodGrid .tile').first.focus()
                        grid_nav=page.evaluate("""() => {
                            const tiles=Array.from(document.querySelectorAll('.vodGrid .tile'));
                            const scan=document.querySelectorAll;
                            let scans=0,moves=0;
                            document.querySelectorAll=function(...args){scans++;return scan.apply(this,args)};
                            try {
                                for(const [code,target] of [[39,tiles[1]],[37,tiles[0]],[40,tiles[6]],[38,tiles[0]]]){
                                    const key=new KeyboardEvent('keydown',{key:code===39?'Unknown':'Process',bubbles:true,cancelable:true});
                                    Object.defineProperty(key,'keyCode',{value:code});
                                    document.activeElement.dispatchEvent(key);
                                    if(key.defaultPrevented&&document.activeElement===target)moves++;
                                }
                                return {scans,moves};
                            } finally {document.querySelectorAll=scan}
                        }""")
                        self.assertEqual(grid_nav,{'scans':0,'moves':4},f'Grid navigation {width}x{height}, Cinema only={os.environ.get("WV_CINEMA_ONLY")=="1"}')
                        print('WV_REMOTE_GRID_FAST_PATH PASS '+json.dumps({'width':width,**grid_nav}),flush=True)
                    page.set_viewport_size({'width':1280,'height':720})
                    expect(page.locator('.vodCategoryCount')).to_have_text('1 categoria')
                    for width,height in ((1280,720),(1920,1080)):
                        page.set_viewport_size({'width':width,'height':height})
                        self.assertTrue(page.evaluate("""() => {
                            const grid=document.querySelector('.vodGrid'), cards=Array.from(grid.querySelectorAll('.tile')), poster=cards[0].querySelector('.poster').getBoundingClientRect();
                            return getComputedStyle(grid).gridTemplateColumns.split(' ').length===6 &&
                              Math.abs(poster.width/poster.height-2/3)<0.025 &&
                              document.documentElement.scrollWidth<=innerWidth+1;
                        }"""),f'VOD poster proportions and columns at {width}x{height}')
                        if evidence:page.screenshot(path=str(output/f'web-movies-{height}p.png'),animations='disabled')
                    page.set_viewport_size({'width':1280,'height':720})
                    page.get_by_role('textbox',name='Filtrar categorias').fill('categoria inexistente')
                    expect(page.locator('.vodCategoryCount')).to_have_text('0 de 1 categorias')
                    expect(page.locator('.vodCategories .categoryButton')).to_have_count(0)
                    expect(page.locator('.vodGrid .tile')).to_have_count(60)
                    page.get_by_role('button',name='Limpar filtro de categorias').click()
                    expect(page.get_by_role('textbox',name='Filtrar categorias')).to_be_focused()
                    expect(page.locator('.vodCategoryCount')).to_have_text('1 categoria')
                    expect(page.locator('.vodCategories .categoryButton')).to_have_count(1)
                    # Successful covers use lazy loading and async decoding;
                    # unavailable covers preserve the selectable title and fallback.
                    good=page.locator('.vodGrid .tile').filter(has=page.get_by_text('Filme 1',exact=True))
                    bad=page.locator('.vodGrid .tile').filter(has=page.get_by_text('Filme 2',exact=True))
                    expect(good.locator('img')).to_have_attribute('loading','lazy')
                    expect(good.locator('img')).to_have_attribute('decoding','async')
                    expect(good.locator('img')).to_have_attribute('referrerpolicy','no-referrer')
                    good.scroll_into_view_if_needed()
                    page.wait_for_function("Array.from(document.querySelectorAll('.vodGrid img')).some(i=>i.src.endsWith('/ok.svg')&&i.complete&&i.naturalWidth>0)")
                    bad.scroll_into_view_if_needed()
                    expect(bad.locator('img')).to_have_count(0)
                    expect(bad.locator('.poster')).to_be_visible()
                    expect(bad.locator('.name')).to_have_text('Filme 2')
                    expect(page.locator('.vodCategories .selected')).to_have_attribute('aria-pressed','true')
                    page.get_by_role('textbox',name='Filtrar categorias').fill('aventura')
                    expect(page.locator('.vodCategories .categoryButton')).to_have_count(1)
                    page.locator('.vodCategories .selected').click()
                    expect(page.locator('.vodCategories .selected')).to_be_focused()
                    expect(page.get_by_role('textbox',name='Filtrar categorias')).to_have_value('aventura')
                    expect(page.locator('.vodGrid .tile')).to_have_count(60)
                    page.get_by_role('combobox',name='Ordem da lista').select_option('az')
                    expect(page.get_by_role('combobox',name='Ordem da lista')).to_have_value('az')
                    expect(page.get_by_role('textbox',name='Filtrar categorias')).to_have_value('aventura')
                    expect(page.locator('.vodGrid .tile')).to_have_count(60)
                    page.get_by_role('combobox',name='Ordem da lista').select_option('provider')
                    expect(page.locator('.vodGrid .tile')).to_have_count(60)
                    page.get_by_role('button',name='Próxima página →').click()
                    expect(page.locator('.vodGrid .tile')).to_have_count(3)
                    expect(page.locator('.vodCount')).to_have_text('61–63 de 63 títulos')
                    expect(page.locator('.vodGrid .tile').first).to_be_focused()
                    expect(page.get_by_role('textbox',name='Filtrar categorias')).to_have_value('aventura')
                    page.set_viewport_size({'width':854,'height':400})
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"))
                    page.set_viewport_size({'width':1280,'height':720})
                    # Legacy keyboard commit filters categories only; OK must not search titles.
                    field=page.get_by_role('textbox',name='Filtrar categorias')
                    field.evaluate("e=>{e.value='acao 63';e.dispatchEvent(new KeyboardEvent('keyup',{key:'Process',bubbles:true}))}")
                    expect(page.locator('.vodCategoryCount')).to_have_text('0 de 1 categorias')
                    field.press('Enter')
                    expect(page.locator('.vodGrid .tile')).to_have_count(3)
                    expect(page.locator('#search')).to_have_value('')
                    field.fill('aventura')
                    expect(page.locator('.vodCategoryCount')).to_have_text('1 categoria')
                    print('WV_CATEGORY_FIELD_ISOLATED PASS',flush=True)
                    # Search must preserve access to all results while bounding DOM nodes.
                    if not page.locator('#search').is_visible():page.locator('#searchShortcut').click()
                    page.locator('#search').fill('Filme')
                    expect(page.locator('#content .caption').filter(has_text='63 resultados · busca concluída')).to_be_visible(timeout=30000)
                    expect(page.locator('#content .grid .tile')).to_have_count(60)
                    page.get_by_role('button',name='Ver mais resultados').click()
                    expect(page.locator('#content .grid .tile')).to_have_count(3)
                    expect(page.locator('#content .grid .tile').first).to_be_focused()
                    page.get_by_role('button',name='← Resultados anteriores').click()
                    expect(page.locator('#content .grid .tile')).to_have_count(60)
                    expect(page.locator('#content .grid .tile').first).to_be_focused()
                    if not page.locator('#search').is_visible():page.locator('#searchShortcut').click()
                    page.locator('#search').fill('acao 63')
                    expect(page.locator('#content .tile').filter(has_text='Filme 63')).to_be_visible(timeout=15000)
                    page.locator('#content .tile').filter(has_text='Filme 63').first.click()
                    expect(page.locator('#detailSynopsis')).to_contain_text('Sinopse de teste realista')
                    expect(page.locator('#detailFacts')).to_contain_text('Gênero')
                    expect(page.locator('#detailFacts')).to_contain_text('00:45')
                    for width,height in ((1280,720),(1920,1080)):
                        page.set_viewport_size({'width':width,'height':height})
                        self.assertTrue(page.evaluate("""() => {
                            const d=document.querySelector('.detailCinema').getBoundingClientRect(),
                              art=document.querySelector('.detailArt').getBoundingClientRect(),
                              body=document.querySelector('.detailBody').getBoundingClientRect();
                            return d.left>=-1 && d.right<=innerWidth+1 && art.right<=body.left+1 &&
                              document.documentElement.scrollWidth<=innerWidth+1;
                        }"""),f'Detail panel fits at {width}x{height}')
                        if evidence:page.screenshot(path=str(output/f'web-movie-detail-{height}p.png'),animations='disabled')
                    page.set_viewport_size({'width':1280,'height':720})
                    # D-pad and Tab stay in the dialog; remote Back restores the selected tile.
                    page.locator('#detailClose').focus()
                    page.keyboard.press('Tab')
                    expect(page.locator('#detailPlay')).to_be_focused()
                    page.keyboard.press('ArrowDown')
                    self.assertTrue(page.evaluate("document.getElementById('detail').contains(document.activeElement)"))
                    page.keyboard.press('Escape')
                    expect(page.locator('#detail')).to_be_hidden()
                    expect(page.locator('#content .tile').filter(has_text='Filme 63').first).to_be_focused()
                    # Empty metadata must be represented honestly; the title remains playable.
                    page.route('**/api/device/xtream/details',lambda route:route.fulfill(status=200,content_type='application/json',body='{}'))
                    page.keyboard.press('Enter')
                    expect(page.locator('#detailSynopsis')).to_have_text('Sinopse não disponibilizada pelo provedor.')
                    expect(page.locator('#detailFacts')).to_be_empty()
                    expect(page.locator('#detailPlay')).to_be_enabled()
                    page.keyboard.press('Escape')
                    page.unroute('**/api/device/xtream/details')
                    page.keyboard.press('Enter')
                    expect(page.locator('#detailSynopsis')).to_contain_text('Sinopse de teste realista')
                    page.locator('#detailLater').click()
                    expect(page.locator('#detailLater')).to_have_text('Remover de Assistir mais tarde')
                    page.locator('#detailFav').click()
                    # Failed preparation keeps the same title, hides raw provider errors,
                    # and allows a new authorized attempt from the focused button.
                    page.route('**/api/device/xtream/play',lambda route:route.fulfill(status=503,content_type='application/json',body='{"error":"fixture-sensitive-provider-error"}'))
                    page.locator('#detailPlay').click()
                    expect(page.locator('#detailPlaybackStatus')).to_contain_text('Não foi possível abrir a reprodução')
                    expect(page.locator('#detailTitle')).to_contain_text('Filme 63')
                    expect(page.locator('#detailPlay')).to_be_focused()
                    expect(page.locator('#play')).to_be_hidden()
                    self.assertNotIn('fixture-sensitive-provider-error',page.locator('#detail').inner_text())
                    page.unroute('**/api/device/xtream/play')
                    page.locator('#detailPlay').click()
                    expect(page.locator('#play')).to_be_visible()
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2")
                    expect(page.locator('#mediaSeek')).to_be_enabled()
                    expect(page.locator('#mediaDuration')).to_have_text('0:45')
                    page.locator('#mediaToggle').click()
                    page.wait_for_function("document.getElementById('video').paused")
                    expect(page.locator('#mediaToggle')).to_have_attribute('aria-label','Reproduzir')
                    page.evaluate("document.getElementById('video').currentTime=15")
                    page.wait_for_function("!document.getElementById('video').seeking")
                    page.locator('#mediaForward10').click()
                    page.wait_for_function("Math.abs(document.getElementById('video').currentTime-25)<0.5 && !document.getElementById('video').seeking")
                    page.locator('#mediaBack10').click()
                    page.wait_for_function("Math.abs(document.getElementById('video').currentTime-15)<0.5 && !document.getElementById('video').seeking")
                    for label,fit in (('Preencher','cover'),('Esticar','fill'),('Original','contain')):
                        page.locator('#mediaFit').click()
                        expect(page.locator('#mediaFit')).to_have_attribute('aria-label','Tela: '+label)
                        self.assertEqual(page.locator('#video').evaluate('(v)=>getComputedStyle(v).objectFit'),fit)
                    page.locator('#mediaTracks').click()
                    expect(page.locator('#settingsModal')).to_contain_text('Nenhuma faixa adicional')
                    page.get_by_role('button',name='Fechar',exact=True).click()
                    page.locator('#mediaToggle').click()
                    page.wait_for_function("!document.getElementById('video').paused")
                    page.locator('#cinemaToggle').click()
                    expect(page.locator('#play')).to_have_class(re.compile('cinemaMode'))
                    if evidence:page.screenshot(path=str(output/'web-premium-player-720p.png'),animations='disabled')
                    page.wait_for_function("document.getElementById('play').classList.contains('cinemaIdle')",timeout=10000)
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#back')).to_be_focused()
                    expect(page.locator('#cinemaToggle')).to_be_visible()
                    page.locator('#playDiagnostics').click()
                    expect(page.get_by_role('heading',name='Informações técnicas')).to_be_visible()
                    # Hit-test a real dialog control: visible is insufficient if Cinema overlays it.
                    page.get_by_role('button',name='Atualizar relatório').click()
                    page.get_by_role('button',name='Fechar',exact=True).click()
                    expect(page.locator('#playDiagnostics')).to_be_focused()
                    page.locator('#sleepSelect').select_option('15')
                    expect(page.locator('#sleepSelect')).to_have_value('15')
                    page.locator('#sleepSelect').select_option('0')
                    page.locator('#cinemaToggle').click()
                    expect(page.locator('#play')).not_to_have_class(re.compile('cinemaMode'))
                    page.locator('#playFav').focus()
                    page.keyboard.press('Tab')
                    expect(page.locator('#mediaSeek')).to_be_focused()
                    page.locator('#mediaTracks').focus()
                    page.keyboard.press('Tab')
                    expect(page.locator('#playDiagnostics')).to_be_focused()
                    page.keyboard.press('Tab')
                    expect(page.locator('#video')).to_be_focused()
                    page.locator('#back').focus()
                    page.keyboard.press('ArrowUp')
                    self.assertTrue(page.evaluate("document.getElementById('play').contains(document.activeElement)"))
                    page.evaluate("document.getElementById('video').currentTime=15")
                    page.wait_for_function("document.getElementById('video').currentTime >= 15")
                    page.evaluate("document.getElementById('video').pause()")
                    page.locator('#back').click()
                    nav('Início')
                    expect(page.locator('.continueSection')).to_be_visible()
                    expect(page.locator('.continueTile')).to_contain_text('Filme 63')
                    self.assertTrue(page.evaluate("document.querySelector('.homeHero').nextElementSibling.classList.contains('continueSection')"))
                    recent_card=page.locator('.continueTile').filter(has_text='Filme 63')
                    expect(recent_card).to_contain_text('Faltam')
                    expect(recent_card.locator('.continueFill')).to_be_visible()
                    expect(page.locator('[data-personal=recent]')).to_have_count(1)
                    expect(page.locator('[data-personal=recent] .personalPoster')).to_have_count(0)
                    expect(recent_card).to_have_count(1)
                    print('WV_HOME_SINGLE_HISTORY_RAIL PASS',flush=True)
                    # Isolated synthetic rank rows; production still requires recorded views.
                    def rank_fixture(route):
                        kind=route.request.post_data_json['kind']
                        rows=[{'kind':kind,'id':str(n),'category':'1','name':('Filme ' if kind=='movie' else 'Série ')+str(n),'views':11-n} for n in range(1,11)]
                        route.fulfill(status=200,content_type='application/json',body=json.dumps(rows))
                    page.route('**/api/device/xtream/top',rank_fixture)
                    try:
                        nav('Início')
                        expect(page.locator('.homeRankings .rankRail')).to_have_count(2)
                        expect(page.locator('.continueTile').filter(has_text='Filme 63')).to_have_count(1)
                        for width,height in ((1280,720),(1920,1080)):
                            page.set_viewport_size({'width':width,'height':height})
                            page.evaluate('window.scrollTo(0,0)')
                            layout=page.evaluate("""()=>{const a=document.querySelector('.continueSection'),r=document.querySelectorAll('.homeRankings .section'),first=r[0].querySelector('.tile'),h=r[0].querySelector('h2');return {order:a.getBoundingClientRect().bottom<=r[0].getBoundingClientRect().top&&r[0].getBoundingClientRect().bottom<=r[1].getBoundingClientRect().top,history:a.getBoundingClientRect().bottom<=innerHeight,topHeading:h.getBoundingClientRect().bottom<=innerHeight,firstCard:first.getBoundingClientRect().bottom<=innerHeight,scroll:document.documentElement.scrollWidth<=innerWidth+1}}""")
                            self.assertTrue(all(layout.values()),(width,height,layout,page.evaluate("()=>{const sels=['.top','.homeHero','.continueSection','.homeRankings .section','.homeRankings .tile'];return sels.map(s=>{const r=document.querySelector(s).getBoundingClientRect();return [s,Math.round(r.top),Math.round(r.bottom),Math.round(r.height)]})}")))
                            print('WV_HOME_HISTORY_TOP10_LAYOUT PASS '+json.dumps({'width':width,'height':height,'syntheticRanks':True,**layout}),flush=True)
                        page.set_viewport_size({'width':1280,'height':720})
                    finally:
                        page.unroute('**/api/device/xtream/top',rank_fixture)
                    expect(page.locator('[data-personal=fav] .personalPoster').filter(has_text='Filme 63')).to_be_visible()
                    recent_card.click()
                    expect(page.locator('#play')).to_be_visible()
                    page.wait_for_function("document.getElementById('video').currentTime >= 14")
                    # Simulate a transient HTML5 network error and a late playing event.
                    # A failed media epoch must not cancel its own scheduled recovery.
                    page.evaluate("""() => {const v=document.getElementById('video');v.pause();
                        Object.defineProperty(v,'error',{configurable:true,value:{code:2}});
                        v.dispatchEvent(new Event('error'));delete v.error;
                        if(!document.getElementById('playMsg').textContent.includes('Reconectando'))throw Error('Network error did not schedule retry');
                        v.dispatchEvent(new Event('playing'));
                        if(!document.getElementById('playMsg').textContent.includes('Reconectando'))throw Error('Late playing event canceled recovery');
                    }""")
                    expect(page.locator('#playMsg')).to_contain_text('Reconectando')
                    page.wait_for_function("document.getElementById('video').currentTime >= 14 && !document.getElementById('video').paused && document.getElementById('playRetry').classList.contains('hidden')")
                    # Unsupported format: no automatic retry, explicit retry button remains available.
                    page.evaluate("""() => {const v=document.getElementById('video');v.pause();
                        Object.defineProperty(v,'error',{configurable:true,value:{code:4}});
                        v.dispatchEvent(new Event('error'));delete v.error;}""")
                    expect(page.locator('#playRetry')).to_be_visible()
                    page.locator('#playDiagnostics').click()
                    expect(page.get_by_role('heading',name='Informações técnicas')).to_be_visible()
                    report=page.get_by_role('textbox',name='Relatório técnico sem credenciais').input_value()
                    self.assertIn('WV-FORMAT',report)
                    self.assertNotIn('http',report)
                    self.assertNotIn('Filme 63',report)
                    page.get_by_role('button',name='Atualizar relatório').click()
                    expect(page.get_by_role('textbox',name='Relatório técnico sem credenciais')).to_have_value(report)
                    page.get_by_role('button',name='Fechar',exact=True).click()
                    expect(page.locator('#playDiagnostics')).to_be_focused()
                    page.locator('#playRetry').click()
                    page.wait_for_function("document.getElementById('video').currentTime >= 14 && !document.getElementById('video').paused && document.getElementById('playRetry').classList.contains('hidden')")
                    page.locator('#back').click()
                    page.locator('#profileShortcut').click()
                    expect(page.get_by_role('heading',name='Quem vai assistir?')).to_be_visible()
                    page.get_by_role('button',name='Adicionar perfil').click()
                    page.locator('.profileForm input').fill('Segundo')
                    page.get_by_role('button',name='Salvar',exact=True).click()
                    page.get_by_role('button',name='Segundo',exact=False).first.click()
                    expect(page.get_by_role('heading',name='Filmes em destaque')).to_be_visible()
                    expect(page.locator('.continueSection')).to_have_count(0)
                    expect(page.locator('[data-personal=recent] .personalPoster')).to_have_count(0)
                    expect(page.locator('[data-personal=fav] .personalPoster')).to_have_count(0)
                    expect(page.locator('#settingsModal')).to_be_hidden()
                    expect(page.locator('#settingsModalBody')).to_be_empty()
                    page.get_by_role('button',name='Abrir minha lista').click()
                    expect(page.get_by_text('Nenhum título salvo para assistir mais tarde.')).to_be_visible()
                    page.locator('#profileShortcut').click()
                    page.locator('.profilePersonal').get_by_role('button',name='♡ Favoritos').click()
                    expect(page.get_by_text('Nenhum favorito nesta lista.')).to_be_visible()
                    page.locator('#profileShortcut').click()
                    page.get_by_role('button',name='Principal',exact=False).first.click()
                    expect(page.locator('.continueSection')).to_be_visible()
                    page.get_by_role('button',name='Abrir minha lista').click()
                    expect(page.locator('.laterCard .tile')).to_contain_text('Filme 63')
                    page.get_by_role('button',name='Remover Filme 63 de Assistir mais tarde').click()
                    expect(page.get_by_text('Nenhum título salvo para assistir mais tarde.')).to_be_visible()
                    page.locator('#profileShortcut').click()
                    page.locator('.profilePersonal').get_by_role('button',name='♡ Favoritos').click()
                    expect(page.locator('#content .tile').filter(has_text='Filme 63')).to_be_visible()
                    nav('Séries')
                    expect(page.locator('.vodGrid .tile')).to_have_count(1)
                    expect(page.locator('.vodGrid .tile').first).to_have_attribute('aria-label','Série de ação')
                    if evidence:page.screenshot(path=str(output/'web-series-720p.png'),animations='disabled')
                    page.locator('.vodGrid .tile').first.click()
                    page.locator('#detailPlay').click()
                    season1=page.get_by_role('button',name='Temporada 1',exact=True)
                    season2=page.get_by_role('button',name='Temporada 2',exact=True)
                    expect(season1).to_have_attribute('aria-pressed','true')
                    expect(page.locator('.episodeHeading')).to_have_text('Temporada 1 · 2 episódios')
                    season2.click()
                    expect(season2).to_be_focused()
                    expect(season2).to_have_attribute('aria-pressed','true')
                    expect(page.locator('.episodeHeading')).to_have_text('Temporada 2 · 1 episódio')
                    expect(page.locator('.episodeButton')).to_contain_text('Final da temporada seguinte')
                    season1.click()
                    expect(season1).to_be_focused()
                    expect(page.locator('.episodeButton').first).to_contain_text('Piloto')
                    for width,height in ((1280,720),(1920,1080)):
                        page.set_viewport_size({'width':width,'height':height})
                        self.assertTrue(page.evaluate("""() => {
                            const a=document.querySelector('.seasonColumn').getBoundingClientRect(),
                              b=document.querySelector('.episodeColumn').getBoundingClientRect();
                            return a.right<=b.left+1 && b.right<=innerWidth+1 &&
                              document.documentElement.scrollWidth<=innerWidth+1;
                        }"""),f'Season and episode columns fit at {width}x{height}')
                        if evidence:page.screenshot(path=str(output/f'web-seasons-{height}p.png'),animations='disabled')
                    page.set_viewport_size({'width':1280,'height':720})
                    page.get_by_role('button',name='← Voltar ao catálogo').click()
                    expect(page.locator('.vodGrid .tile').first).to_be_focused()
                    page.keyboard.press('Enter')
                    page.locator('#detailPlay').click()
                    expect(season1).to_have_attribute('aria-pressed','true')
                    episode=page.get_by_role('button',name=re.compile('Piloto'))
                    expect(episode).to_be_visible()
                    episode.click()
                    expect(page.locator('#play')).to_be_visible()
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2")
                    expect(page.locator('#marathonToggle')).to_have_attribute('aria-pressed','false')
                    page.locator('#marathonToggle').click()
                    expect(page.locator('#marathonToggle')).to_have_attribute('aria-pressed','true')
                    page.evaluate("document.getElementById('video').currentTime=document.getElementById('video').duration-0.15")
                    expect(page.locator('#marathonPanel')).to_be_visible(timeout=10000)
                    expect(page.locator('#marathonTitle')).to_contain_text('Segundo episódio')
                    # Seeking back into the finished episode must cancel the old
                    # countdown and any outstanding transition authorization.
                    page.evaluate("() => {const v=document.getElementById('video');v.pause();v.currentTime=0.5}")
                    expect(page.locator('#marathonPanel')).to_be_hidden()
                    page.wait_for_function("!document.getElementById('video').seeking && !document.getElementById('video').ended")
                    expect(page.locator('#playTitle')).to_have_text('Piloto')
                    page.evaluate("() => document.getElementById('video').play()")
                    page.wait_for_function("!document.getElementById('video').paused && document.getElementById('video').currentTime>0.5")
                    page.evaluate("document.getElementById('video').currentTime=document.getElementById('video').duration-0.15")
                    expect(page.locator('#marathonPanel')).to_be_visible(timeout=10000)
                    expect(page.locator('#marathonTitle')).to_contain_text('Segundo episódio')
                    page.locator('#marathonCancel').click()
                    expect(page.locator('#marathonPanel')).to_be_hidden()
                    expect(page.locator('#playTitle')).to_have_text('Piloto')
                    page.locator('#marathonToggle').click()
                    page.locator('#marathonToggle').click()
                    expect(page.locator('#marathonPanel')).to_be_visible()
                    page.locator('#marathonNext').click()
                    expect(page.locator('#playTitle')).to_have_text('Segundo episódio')
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2 && document.getElementById('video').currentTime < 10")
                    page.evaluate("document.getElementById('video').currentTime=document.getElementById('video').duration-0.15")
                    expect(page.locator('#marathonPanel')).to_be_visible(timeout=10000)
                    expect(page.locator('#marathonTitle')).to_contain_text('Final da temporada seguinte')
                    expect(page.locator('#playTitle')).to_have_text('Final da temporada seguinte',timeout=16000)
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2 && document.getElementById('video').currentTime < 10")
                    page.locator('#marathonToggle').click()
                    page.keyboard.press('Escape')
                    expect(page.locator('#play')).to_be_hidden()
                    expect(page.locator('.seasonTabs .categoryButton[data-season="2"]')).to_have_attribute('aria-pressed','true')
                    returned=page.get_by_role('button',name=re.compile('Final da temporada seguinte'))
                    expect(returned).to_be_focused()
                    page.get_by_role('button',name='← Voltar ao catálogo').click()
                    expect(page.locator('.vodGrid .tile').first).to_be_focused()
                    nav('Ao vivo')
                    expect(page.locator('.channelButton')).to_have_count(3)
                    self.assertTrue(page.evaluate("document.querySelector('.liveCinema').children.length===3"))
                    if evidence:page.screenshot(path=str(output/'web-live-720p.png'),animations='disabled')
                    epg_requests=[]
                    page.on('request',lambda req:epg_requests.append(req.url) if req.url.endswith('/api/device/xtream/epg') else None)
                    channel_requests=[]
                    def observe(req):
                        if req.url.endswith('/api/device/xtream/resolve') and req.method=='POST' and req.post_data_json.get('kind')=='live':
                            channel_requests.append(req.post_data_json)
                    page.on('request',observe)
                    # Fast selections must start only the final channel.
                    page.evaluate("() => {const b=document.querySelectorAll('.channelButton');b[0].click();b[1].click();b[2].click()}")
                    expect(page.locator('.livePreview h2')).to_have_text('Canal teste 4')
                    expect(page.locator('.epgGuide .onAir')).to_contain_text('Notícias')
                    expect(page.locator('.epgGuide .onAir')).to_contain_text('AGORA')
                    expect(page.locator('.epgGuide .epgEntry:not(.onAir)')).to_contain_text('Documentário')
                    expect(page.locator('.epgProgress span')).to_be_visible()
                    selected_channel=page.locator('.channelButton[aria-pressed="true"]')
                    expect(selected_channel).to_have_count(1)
                    expect(selected_channel).to_have_attribute('aria-label','Canal teste 4')
                    expect(selected_channel.locator('.channelNow')).to_have_text('Notícias')
                    expect(selected_channel.locator('.channelProgress span')).to_be_visible()
                    expect(page.locator('.channelButton[aria-pressed="false"] .channelNow:visible')).to_have_count(0)
                    expect(page.locator('.channelButton .channelArt')).to_have_count(3)
                    self.assertTrue(page.evaluate("document.querySelector('.channelButton.selected .channelProgress span').style.width===document.querySelector('.epgProgress span').style.width"))
                    self.assertEqual(len(epg_requests),1,'Only the final selected channel should request EPG')

                    self.assertTrue(page.evaluate("parseFloat(document.querySelector('.epgProgress span').style.width)>45 && parseFloat(document.querySelector('.epgProgress span').style.width)<55"))
                    page.wait_for_function("document.querySelector('.previewVideo') && document.querySelector('.previewVideo').currentTime > 0.2")
                    # The guide must advance without a new provider request or
                    # replacing/restarting the selected live video.
                    page.evaluate("()=>{window.__epgOriginalNow=Date.now;window.__epgVideo=document.querySelector('.previewVideo');Date.now=()=>window.__epgOriginalNow()+901000}")
                    try:
                        expect(page.locator('.epgGuide .onAir')).to_contain_text('Documentário',timeout=8000)
                        expect(selected_channel.locator('.channelNow')).to_have_text('Documentário')
                        expect(page.locator('.epgGuide .onAir')).to_have_count(1)
                        self.assertEqual(len(epg_requests),1)
                        self.assertTrue(page.evaluate("document.querySelector('.previewVideo')===window.__epgVideo"))
                    finally:
                        page.evaluate("()=>{Date.now=window.__epgOriginalNow;delete window.__epgOriginalNow;delete window.__epgVideo}")
                    expect(page.locator('.epgGuide .onAir')).to_contain_text('Notícias',timeout=8000)
                    print('WV_LIVE_EPG_CLOCK '+json.dumps({'programTransition':True,'channelLabel':True,'sameVideo':True,'noExtraRequest':True}),flush=True)
                    # Keep the preview clean without removing accessible playback controls.
                    expect(page.locator('.previewControls')).to_have_attribute('aria-pressed','false')
                    self.assertFalse(page.evaluate("document.querySelector('.previewVideo').controls"))
                    page.locator('.previewControls').click()
                    expect(page.locator('.previewControls')).to_have_attribute('aria-pressed','true')
                    self.assertTrue(page.evaluate("document.querySelector('.previewVideo').controls"))
                    page.locator('.previewControls').click()
                    expect(page.locator('.previewControls')).to_have_attribute('aria-pressed','false')
                    self.assertFalse(page.evaluate("document.querySelector('.previewVideo').controls"))
                    # Verify the actual three-column layout and capture live playback,
                    # rather than just the loading placeholder, in both TV resolutions.
                    for width,height in ((1280,720),(1920,1080)):
                        page.set_viewport_size({'width':width,'height':height})
                        self.assertTrue(page.evaluate("""() => {
                            const [a,b,c]=Array.from(document.querySelector('.liveCinema').children).map(el=>el.getBoundingClientRect());
                            return a.right<=b.left && b.right<=c.left && c.right<=innerWidth+1 && document.documentElement.scrollWidth<=innerWidth+1;
                        }"""),f'Live TV columns must fit at {width}x{height}')
                        if evidence:page.screenshot(path=str(output/f'web-live-epg-{height}p.png'),animations='disabled')
                    page.set_viewport_size({'width':1280,'height':720})
                    self.assertEqual([str(r['id']) for r in channel_requests],['4'])
                    page.evaluate("window.oldPreview=document.querySelector('.previewVideo')")
                    page.locator('.channelButton').first.click()
                    self.assertTrue(page.evaluate("window.oldPreview.paused && !window.oldPreview.hasAttribute('src')"))
                    expect(page.locator('.livePreview h2')).to_have_text('Canal teste 2')
                    page.wait_for_function("document.querySelector('.previewVideo') && document.querySelector('.previewVideo').currentTime > 0.2")
                    page.evaluate("window.oldPreview=document.querySelector('.previewVideo')")
                    page.locator('.channelButton[aria-pressed=true]').click()
                    expect(page.locator('#play')).to_be_visible()
                    self.assertTrue(page.evaluate("window.oldPreview.paused && !window.oldPreview.hasAttribute('src')"))
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2")
                    page.locator('#back').click()
                    expect(page.locator('.channelButton')).to_have_count(3)
                    # Leaving during the debounce must not issue a late request.
                    before=len(channel_requests)
                    page.evaluate("() => {document.querySelector('.channelButton').click();Array.from(document.querySelectorAll('#topNav button')).find(b=>b.textContent.includes('Início')).click()}")
                    expect(page.get_by_role('heading',name='Filmes em destaque')).to_be_visible()
                    page.wait_for_timeout(300)
                    self.assertEqual(len(channel_requests),before)
                    expect(page.locator('.previewVideo')).to_have_count(0)
                    # Fail closed on a transient status error, preserve the registered device,
                    # and recover immediately on the next successful online check.
                    saved_token=page.evaluate("localStorage.getItem('wv_device_token')")
                    page.route('**/api/device/status',lambda route:route.fulfill(status=503,content_type='application/json',body='{"error":"fixture outage"}'))
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#state')).to_contain_text('Não foi possível confirmar')
                    expect(page.locator('#catalog')).to_be_hidden()
                    self.assertEqual(page.evaluate("localStorage.getItem('wv_device_token')"),saved_token)
                    page.unroute('**/api/device/status')
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    expect(page.locator('#catalog')).to_be_visible()
                    expect(page.locator('#code')).to_have_text(mac)
                    nav('Ao vivo')
                    page.locator('.channelButton').first.click()
                    page.locator('.channelButton[aria-pressed=true]').click()
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2")
                    page.locator('#playDiagnostics').click()
                    expect(page.locator('#settingsModal')).to_be_visible()
                    admin('update',{'action':'block','code':mac})
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#state')).to_have_text('Dispositivo bloqueado.')
                    expect(page.locator('#settingsModal')).to_be_hidden()
                    expect(page.locator('#play')).to_be_hidden()
                    self.assertTrue(page.evaluate("document.getElementById('video').paused && !document.getElementById('video').hasAttribute('src')"))
                    admin('update',{'action':'unblock','code':mac})
                    page.locator('#check').click()
                    expect(page.locator('#catalog')).to_be_visible()
                    self.assertEqual(page.evaluate("localStorage.getItem('wv_device_token')"),saved_token)
                    page.set_viewport_size({'width':390,'height':844})
                    expect(page.locator('#mobileNav')).to_be_visible()
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))
                    self.assertEqual(errors,[])
                    ctx.close();browser.close()
                    print('Chromium real video, seek/resume, keyword search, pagination, profiles, EPG and mobile layout verified')
            finally:
                http.shutdown();http.server_close();thread.join();jobs.close();server.CATALOG_V3=None

if __name__=='__main__':unittest.main()

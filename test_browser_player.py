"""Browser integration: actual WhoVision HTTP server, synthetic provider and playable test video."""
import contextlib
import io
import json
import os
import re
import subprocess
import tempfile
import threading
from tv_browser_test_setup import browser_artwork_namespace
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs,urlsplit

from playwright.sync_api import sync_playwright,expect
from catalog_jobs import CatalogJobs
from test_catalog_api import M3U
from tv_browser_test_setup import select_startup_profile, expect_home_focus

import server

ACTIVATION_M3U = "https://example.invalid/activation.m3u"

@contextlib.contextmanager
def provider(url):
    if url==ACTIVATION_M3U:
        yield io.BytesIO(M3U)
        return
    q=parse_qs(urlsplit(url).query)
    action=q.get('action',[''])[0]
    if not action:result={'user_info':{'auth':1,'status':'Active'}}
    elif action.endswith('_categories'):result=[{'category_id':'1','category_name':'Ação e aventura'}]
    elif action=='get_series':result=[{'series_id':8,'category_id':'1','name':'Série de ação','cover':'https://art.example.org/fixtures/portrait.svg'}]
    elif action=='get_series_info':result={'info':{'plot':'Uma aventura'},'episodes':{'2':[{'id':'11','title':'Final da temporada seguinte','episode_num':1,'container_extension':'webm'}],'1':[{'id':'10','title':'Segundo episódio','episode_num':2,'container_extension':'webm'},{'id':'9','title':'Piloto','episode_num':1,'container_extension':'webm'}]}}
    elif action=='get_vod_info':result={'info':{'plot':'Sinopse de teste realista','genre':'Ação','duration':'00:45:00'}}
    elif action=='get_short_epg':result={'epg_listings':[{'title':'Notícias','start_timestamp':'1700000000','stop_timestamp':'1700003600'}]}
    elif action=='get_live_streams':result=[{'stream_id':n,'category_id':'1','name':'Canal teste '+str(n)} for n in (2,3,4)]
    elif action=='get_vod_streams':result=[{'stream_id':n,'category_id':'1','name':'Filme '+str(n),'genre':'Ação','container_extension':'webm','stream_icon':'https://art.example.org/fixtures/portrait.svg'} for n in range(1,64)]
    else:raise AssertionError('Unexpected provider action: '+action)
    yield io.BytesIO(json.dumps(result).encode())

class BrowserTests(unittest.TestCase):
    def test_msx_platform_session_and_player(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
            stack.enter_context(browser_artwork_namespace())
            folder=Path(directory)
            jobs=CatalogJobs(folder/'catalog.sqlite3',opener=provider)
            stack.enter_context(patch.multiple(server,DB=folder/'tv.sqlite3',CATALOG_V3=jobs,
                PASSWORD='browser-test-password',PUBLIC='',RAILWAY=False,SESSIONS={},ATTEMPTS={}))
            server.init()
            http=stack.enter_context(ThreadingHTTPServer(('127.0.0.1',0),server.Handler))
            threading.Thread(target=http.serve_forever,daemon=True).start()
            stack.callback(http.shutdown)
            base=f'http://127.0.0.1:{http.server_port}'
            pw=stack.enter_context(sync_playwright())
            browser=pw.chromium.launch()
            stack.callback(browser.close)
            # Only the host bridge is mocked. Exercise the real plugin, HTTP routes and SQLite.
            errors=[]
            def launch(ua,fail=False):
                page=browser.new_page(user_agent=ua,viewport={'width':1280,'height':720})
                select_startup_profile(page)
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('https://art.example.org/fixtures/**',lambda r:r.fulfill(content_type='image/svg+xml',
                    body='<svg xmlns="http://www.w3.org/2000/svg" width="300" height="450"><rect width="100%" height="100%" fill="#482564"/></svg>'))
                page.route('https://msx.benzac.de/js/tvx-plugin.min.js',lambda route:route.fulfill(
                    content_type='application/javascript',body="""
                    window.TVXPluginTools={onReady:f=>f()};
                    window.TVXInteractionPlugin={
                      setupHandler:h=>window.handler=h, init(){},
                      executeAction:a=>window.actions.push(a)
                    };window.actions=[];
                    """))
                start=page.request.get(base+'/msx/start.json?mode=plugin',headers={'User-Agent':ua}).json()
                action,url=start['parameter'].split('@')
                self.assertEqual(action.split(':')[-1],'home' if 'Windows' in ua else 'launch')
                page.goto(url)
                if fail:page.route(re.compile(r'/msx/cinema\?v=[a-f0-9]{10}&from=msx(?:&|$)'),lambda r:r.fulfill(status=503))
                result=page.evaluate("id=>new Promise(done=>handler.handleRequest(id,{},done))",action.split(':')[-1])
                self.assertNotIn('Compatibilidade',json.dumps(result))
                self.assertEqual(result['background'],base+'/msx/cinema-bg.png')
                if 'Windows' in ua or fail:
                    if fail:page.wait_for_load_state('networkidle')
                    self.assertEqual(page.evaluate('actions'),[])
                    if fail:
                        self.assertFalse(result['restore'])
                        self.assertEqual([item['title'] for item in result['items']],['Abrir WhoVision'])
                    else:self.assertIn('Já ativei / Verificar agora',json.dumps(result,ensure_ascii=False))
                    page.close()
                    return
                page.wait_for_function('actions.length>0',timeout=5000)
                actions=page.evaluate('actions')
                self.assertEqual(len(actions),1)
                self.assertRegex(actions[0],r'^'+re.escape('link:'+base+server.MSX_CINEMA_ENTRY)+
                    r'&mac=[A-F0-9]{2}(?:%3A[A-F0-9]{2}){5}#wv-msx-launch=[a-z0-9-]{8,80}$')
                return page
            launch('Media Station X UWP (Windows NT 10.0)')
            launch('Web0S SmartTV',True)
            for ua in ['Android TV','AFTMM Fire TV','webOS','MSX unknown']:
                launch(ua).close()
            page=launch('SMART-TV Tizen/5.0')
            token=page.evaluate('localStorage.wv_native_token')
            device=page.request.post(base+'/api/device/status',data={'token':token}).json()
            page.evaluate("localStorage.wv_device_token='standalone'")
            page.goto(page.evaluate('actions[0].slice(5)'))
            expect(page.locator('#code')).to_have_text(device['mac'])
            expect(page.locator('#pairing')).to_have_text(device['pairing_pin'])
            expect(page.locator('body.layout-modern')).to_have_count(1)
            expect(page.locator('.entryRight .entryLogin')).to_be_visible()
            brand=page.locator('.wvActivationBrand')
            expect(brand).to_be_visible()
            self.assertLess(brand.bounding_box()['x'],page.locator('.entryRight').bounding_box()['x'])
            login=page.request.post(base+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD})
            def admin(action,path='update',**kwargs):
                response=page.request.post(base+'/api/admin/'+path,headers={'Cookie':login.headers['set-cookie'].split(';')[0]},
                    data=dict(action=action,code=device['mac'],**kwargs))
                self.assertTrue(response.ok,response.text())
                return response.json()
            admin('activate',name='TV',days=30,m3u_url=ACTIVATION_M3U)
            job=admin('add','playlists',name='Teste',url='http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts')
            self.assertTrue(jobs.process_one())
            selection=page.request.post(base+'/api/device/playlists/select',
                data={'token':token,'playlist':job['playlist']})
            self.assertTrue(selection.ok,selection.text())
            expect(page.locator('.homeHero')).to_be_visible(timeout=7500)
            expect(page.locator('#wvHomePreload')).to_have_count(0)
            expect(page.locator('#topNav .nav')).to_have_count(5)
            movie_tiles=page.locator('.homeSection .tile')
            movie_tiles.first.focus()
            page.keyboard.press('ArrowRight')
            # The D-pad commits focus on an animation frame. Check the
            # expected next item, rather than sampling the prior :focus.
            expect_home_focus(movie_tiles.nth(1))
            expect(page.locator('.homeHero h1')).to_have_text(movie_tiles.nth(1).get_attribute('aria-label'))
            admin('block')
            page.reload()
            expect(page.locator('#state')).to_contain_text('bloqueado')
            admin('unblock')
            expect(page.locator('.homeHero')).to_be_visible(timeout=7500)
            self.assertEqual(page.evaluate('[localStorage.wv_native_token,localStorage.wv_device_token]'),[token,'standalone'])
            # Use a local clip after validating the real playback authorization.
            clip=folder/'movie.webm'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=purple:s=160x90:r=10',
                '-t','12','-c:v','libvpx','-an',str(clip)],check=True)
            authorize=jobs.direct.playback
            def playback(*args):
                authorize(*args)
                return base+'/movie.webm'
            jobs.direct.playback=playback
            page.route('**/movie.webm',lambda route:route.fulfill(path=clip,content_type='video/webm'))
            page.locator('.homeSection .tile').first.click()
            # Initial catalog metadata contains the genre; the VoD API adds
            # duration asynchronously. Assert the stable enriched rendering.
            facts=page.locator('#detailFacts')
            expect(facts).to_contain_text('45 min')
            expect(facts.locator('.detailFact dt')).to_have_text(['Duração','Gêneros'])
            expect(facts).not_to_contain_text(re.compile('undefined|null|NaN'))
            expect(page.get_by_role('heading',name='Sobre o filme')).to_be_visible()
            page.locator('#detailPlay').click()
            page.wait_for_function("document.querySelector('#video').currentTime>0.1",timeout=6000)
            expect(page.locator('.wvFullLoading')).to_be_hidden()
            page.keyboard.press('Escape')
            expect(page.locator('#play')).to_be_hidden()
            if page.locator('#detail').is_visible():page.keyboard.press('Escape')
            page.unroute('**/movie.webm')
            pending=[]
            page.route('**/movie.webm',lambda route:pending.append(route))
            epg=[]
            page.on('request',lambda r:epg.append((str(r.post_data_json['id']),r.post_data_json.get('day') is True)) if r.url.endswith('/xtream/epg') else None)
            page.locator('#topNav [data-nav=live]').click()
            channels=page.locator('.channelButton')
            channels.first.focus()
            expect(page.locator('#play.wvLiveDocked #video')).to_have_attribute('src',re.compile('/movie.webm$'))
            before_highlight=page.locator('#video').evaluate('v=>v._wvMediaEpoch')
            page.keyboard.press('ArrowDown')
            expect(channels.nth(1)).to_be_focused()
            page.wait_for_timeout(450)
            self.assertEqual(before_highlight,page.locator('#video').evaluate('v=>v._wvMediaEpoch'))
            # The new visible-row EPG prefetch is allowed, but hovering must
            # neither reconnect the preview nor duplicate per-channel requests.
            self.assertIn(('2',True),epg)
            self.assertNotIn(('3',True),epg)
            self.assertEqual(len(epg),len(set(epg)))
            with page.expect_request(lambda r:r.url.endswith('/xtream/epg') and
                                     str(r.post_data_json['id'])=='3' and r.post_data_json.get('day') is True):
                page.keyboard.press('Enter')
            expect(channels.nth(1)).to_have_attribute('aria-pressed','true')
            expect(page.locator('#play.wvLiveDocked #video')).to_have_attribute('src',re.compile('/movie.webm$'))
            self.assertIn(('3',True),epg)
            self.assertEqual(len(epg),len(set(epg)))
            epoch=page.locator('#video').evaluate('v=>v._wvMediaEpoch')
            page.keyboard.press('Enter')
            expect(page.locator('#play:not(.wvLiveDocked)')).to_be_visible()
            self.assertEqual(epoch,page.locator('#video').evaluate('v=>v._wvMediaEpoch'))
            page.keyboard.press('Escape')
            expect(page.locator('#play.wvLiveDocked')).to_be_visible()
            self.assertEqual(epoch,page.locator('#video').evaluate('v=>v._wvMediaEpoch'))

            for route in pending:route.abort()
            page.close()
            self.assertEqual(errors,[])

    def test_web_player(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            video=folder/'fixture.webm'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=purple:s=160x90:r=10','-t','45','-c:v','libvpx','-b:v','80k','-an',str(video)],check=True)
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
                    select_startup_profile(page)
                    page.set_default_timeout(6500)
                    page.goto(base+'/tv')
                    expect(page.locator('#code')).to_have_text(re.compile(r'^02(?::[0-9A-F]{2}){5}$'))
                    mac=page.locator('#code').inner_text()
                    response=ctx.request.post(base+'/api/admin/login',data={'email':'admin@example.invalid','password':server.PASSWORD});self.assertEqual(response.status,200)
                    cookie=response.headers['set-cookie'].split(';')[0]
                    def admin(path,data):
                        result=ctx.request.post(base+'/api/admin/'+path,data=data,headers={'Cookie':cookie})
                        self.assertIn(result.status,(200,202),result.text());return result.json()
                    admin('update',{'action':'activate','code':mac,'name':'Browser fixture','days':30,'m3u_url':ACTIVATION_M3U})
                    job=admin('playlists',{'action':'add','code':mac,'name':'Teste Xtream','url':'http://example.invalid/get.php?username=alice&password=fake&type=m3u_plus&output=mpegts'})
                    self.assertTrue(jobs.process_one())
                    token=page.evaluate('localStorage.wv_device_token')
                    selection=ctx.request.post(base+'/api/device/playlists/select',
                        data={'token':token,'playlist':job['playlist']})
                    self.assertTrue(selection.ok,selection.text())
                    page.locator('#check').click()
                    expect(page.locator('#catalog')).to_be_visible()
                    expect(page.locator('.homeHero')).to_be_visible()
                    expect(page.locator('#topNav')).to_be_visible()
                    expect(page.locator('.side')).to_be_hidden()
                    def nav(name):
                        expect(page.locator('#catalog')).not_to_have_attribute('inert','')
                        key={'Início':'home','Filmes':'movie','Séries':'series','Ao vivo':'live'}[name]
                        target=page.locator(f'#topNav [data-nav={key}]')
                        for _ in range(4):
                            if target.is_visible():
                                break
                            page.keyboard.press('Escape')
                        expect(target).to_be_visible()
                        target.focus()
                        page.keyboard.press('Enter')
                    # 720p and 1080p TV layout: no horizontal page overflow, usable rails and remote focus.
                    expect(page.locator('.homeHero')).to_be_visible()
                    expect(page.locator('.homeUtilities')).to_be_visible()
                    expect(page.locator('#wvHomePreload')).to_have_count(0)
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"))
                    self.assertTrue(page.evaluate("document.querySelector('.homeHero').getBoundingClientRect().height >= 260"))
                    home=page.locator('#topNav [data-nav=home]')
                    home.focus();page.keyboard.press('ArrowRight')
                    expect(page.locator('#topNav [data-nav=live]')).to_be_focused()
                    page.keyboard.press('ArrowLeft');expect(home).to_be_focused()
                    page.keyboard.press('Enter');expect(home).to_be_focused()
                    expect(home).to_have_attribute('aria-current','page')
                    page.set_viewport_size({'width':1920,'height':1080})
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"))
                    page.set_viewport_size({'width':1280,'height':720})
                    expect(page.locator('#play')).to_be_hidden()
                    nav('Filmes')
                    expect(page.locator('.wvVodCatalog[data-kind="movie"]')).to_be_visible()
                    expect(page.locator('.wvVodCategory[data-vod-category="all"]')).to_be_focused()
                    self.assertLessEqual(page.locator('.wvVodCard').count(),48)
                    page.locator('.wvVodCategory[data-vod-category="search"]').focus()
                    page.keyboard.press('Enter')
                    page.get_by_role('searchbox',name='Título').fill('filme 63')
                    page.keyboard.press('Enter')
                    match=page.locator('.wvVodCard').filter(has_text='Filme 63').first
                    expect(match).to_be_visible(timeout=15000)
                    match.click()
                    expect(page.locator('#detailSynopsis')).to_contain_text('Sinopse de teste realista')
                    expect(page.locator('#detailFacts')).to_contain_text('Gênero')
                    expect(page.locator('#detailFacts')).to_contain_text('45 min')
                    # D-pad and Tab stay in the dialog; remote Back restores the selected tile.
                    movie=page.locator('#wvMovieDetails')
                    expect(movie).to_be_focused()
                    expect(movie).to_have_attribute('aria-activedescendant','detailPlay')
                    page.keyboard.press('ArrowUp')
                    expect(movie).to_have_attribute('aria-activedescendant','detailClose')
                    page.keyboard.press('Tab')
                    expect(movie).to_be_focused()
                    expect(movie).to_have_attribute('aria-activedescendant','detailPlay')
                    page.keyboard.press('ArrowDown')
                    self.assertTrue(page.evaluate("document.getElementById('detail').contains(document.activeElement)"))
                    page.keyboard.press('Escape')
                    expect(page.locator('#detail')).to_be_hidden()
                    expect(match).to_be_focused()
                    page.keyboard.press('Enter')
                    expect(page.locator('#detailSynopsis')).to_contain_text('Sinopse de teste realista')
                    page.get_by_role('button',name='Assistir mais tarde',exact=True).click()
                    saved=page.get_by_role('button',name='Remover de Assistir mais tarde',exact=True)
                    expect(saved).to_have_attribute('aria-pressed','true')
                    page.locator('#detailFav').click()
                    page.locator('#detailPlay').click()
                    expect(page.locator('#play')).to_be_visible()
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2")
                    expect(page.locator('#play')).to_have_class(re.compile('cinemaMode'))
                    page.wait_for_function("document.getElementById('play').classList.contains('cinemaIdle')",timeout=10000)
                    before=page.locator('#video').evaluate('v=>v.currentTime')
                    page.keyboard.press('ArrowRight')
                    page.wait_for_function('(before)=>document.getElementById("video").currentTime > before+5',arg=before)
                    page.mouse.move(500,500)
                    page.locator('#mediaMore').click()
                    page.get_by_role('button',name='Informações técnicas',exact=True).click()
                    expect(page.get_by_role('heading',name='Informações técnicas')).to_be_visible()
                    page.get_by_role('button',name='Atualizar relatório').click()
                    page.get_by_role('button',name='Fechar',exact=True).click()
                    expect(page.locator('#mediaMore')).to_be_focused()
                    page.evaluate("document.getElementById('video').currentTime=15")
                    page.wait_for_function("document.getElementById('video').currentTime >= 15")
                    page.evaluate("document.getElementById('video').pause()")
                    page.keyboard.press('Escape')
                    nav('Início')
                    expect(page.locator('.continueSection')).to_be_visible()
                    expect(page.locator('.continueTile')).to_contain_text('Filme 63')
                    self.assertTrue(page.evaluate("document.querySelector('.homeHero').nextElementSibling.classList.contains('continueSection')"))
                    page.locator('.continueTile').first.focus();page.keyboard.press('Enter')
                    expect(page.locator('#play')).to_be_visible()
                    page.wait_for_function("document.getElementById('video').currentTime >= 14")
                    # Simulate a transient HTML5 network error and verify real playback resumes.
                    page.evaluate("""() => {const v=document.getElementById('video');v.pause();
                        Object.defineProperty(v,'error',{configurable:true,value:{code:2}});
                        v.dispatchEvent(new Event('error'));delete v.error;}""")
                    expect(page.locator('#playMsg')).to_contain_text('Reconectando')
                    page.wait_for_function("document.getElementById('video').currentTime >= 14 && !document.getElementById('video').paused && document.getElementById('playRetry').classList.contains('hidden')")
                    # Unsupported format: no automatic retry, explicit retry button remains available.
                    page.evaluate("""() => {const v=document.getElementById('video');v.pause();
                        Object.defineProperty(v,'error',{configurable:true,value:{code:4}});
                        v.dispatchEvent(new Event('error'));delete v.error;}""")
                    expect(page.locator('#playRetry')).to_be_visible()
                    page.locator('#mediaMore').click()
                    page.get_by_role('button',name='Informações técnicas',exact=True).click()
                    expect(page.get_by_role('heading',name='Informações técnicas')).to_be_visible()
                    report=page.get_by_role('textbox',name='Relatório técnico sem credenciais').input_value()
                    self.assertIn('WV-FORMAT',report)
                    self.assertNotIn('http',report)
                    self.assertNotIn('Filme 63',report)
                    page.get_by_role('button',name='Atualizar relatório').click()
                    expect(page.get_by_role('textbox',name='Relatório técnico sem credenciais')).to_have_value(report)
                    page.get_by_role('button',name='Fechar',exact=True).click()
                    expect(page.locator('#mediaMore')).to_be_focused()
                    page.locator('#playRetry').click()
                    page.wait_for_function("document.getElementById('video').currentTime >= 14 && !document.getElementById('video').paused && document.getElementById('playRetry').classList.contains('hidden')")
                    page.keyboard.press('Escape')
                    page.locator('#profileShortcut').click()
                    expect(page.get_by_role('heading',name='Quem vai assistir?')).to_be_visible()
                    page.get_by_role('button',name='Adicionar perfil').click()
                    page.locator('.profileForm input').fill('Segundo')
                    page.get_by_role('button',name='Salvar',exact=True).click()
                    page.get_by_role('button',name='Segundo',exact=False).first.click()
                    expect(page.locator('.homeHero')).to_be_visible()
                    expect(page.locator('.continueSection')).to_have_count(0)
                    expect(page.locator('#settingsModal')).to_be_hidden()
                    expect(page.locator('#settingsModalBody')).to_be_empty()
                    page.locator('#wvLaterShortcut').focus();page.keyboard.press('Enter')
                    expect(page.get_by_text('Nenhum título salvo para assistir mais tarde.')).to_be_visible()
                    nav('Filmes')
                    page.locator('.wvVodCategory[data-vod-category="favorite"]').click()
                    expect(page.get_by_text('Nenhum título em Favoritos ainda.')).to_be_visible()
                    nav('Início')
                    page.locator('#profileShortcut').click()
                    page.get_by_role('button',name='Principal',exact=False).first.click()
                    expect(page.locator('.continueSection')).to_be_visible()
                    page.locator('#wvLaterShortcut').focus();page.keyboard.press('Enter')
                    expect(page.locator('.laterCard .tile')).to_contain_text('Filme 63')
                    page.get_by_role('button',name='Remover Filme 63 de Assistir mais tarde').click()
                    expect(page.get_by_text('Nenhum título salvo para assistir mais tarde.')).to_be_visible()
                    nav('Filmes')
                    page.locator('.wvVodCategory[data-vod-category="favorite"]').click()
                    expect(page.locator('.wvVodCard').filter(has_text='Filme 63')).to_be_visible()
                    nav('Séries')
                    page.locator('.wvVodCard').first.click()
                    page.locator('#detailPlay').click()
                    expect(page.get_by_role('button',name='Temporada 1',exact=True)).to_be_visible()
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
                    nav('Ao vivo')
                    expect(page.locator('.channelButton')).to_have_count(3)
                    # Live previews and fullscreen use one video surface.
                    docked=page.locator('#play.wvLiveDocked #video')
                    expect(docked).to_be_visible()
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2")
                    page.evaluate("window.oldPreview=document.getElementById('video')")
                    active_channel=page.locator('.channelButton.selected')
                    active_channel.focus()
                    page.keyboard.press('Enter')
                    expect(page.locator('#play:not(.wvLiveDocked)')).to_be_visible()
                    self.assertTrue(page.evaluate("window.oldPreview===document.getElementById('video')"))
                    page.keyboard.press('Escape')
                    expect(docked).to_be_visible()
                    page.keyboard.press('Escape')
                    page.keyboard.press('Escape')
                    expect(page.locator('.homeHero')).to_be_visible()
                    # Fail closed on a transient status error, preserve the registered device,
                    # and recover immediately on the next successful online check.
                    saved_token=page.evaluate("localStorage.getItem('wv_device_token')")
                    page.route('**/api/device/status?*',lambda route:route.fulfill(status=503,content_type='application/json',body='{"error":"fixture outage"}'))
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    expect(page.locator('#activation')).to_be_hidden()
                    expect(page.locator('#wvLinkedRecovery')).to_contain_text('HTTP 503')
                    expect(page.locator('#wvLinkedRetry')).to_be_focused()
                    expect(page.locator('#catalog')).to_be_hidden()
                    self.assertEqual(page.evaluate("localStorage.getItem('wv_device_token')"),saved_token)
                    page.unroute('**/api/device/status?*')
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    expect(page.locator('#catalog')).to_be_visible()
                    expect(page.locator('#code')).to_have_text(mac)
                    nav('Ao vivo')
                    expect(page.locator('.channelButton.selected')).to_be_visible()
                    page.locator('.channelButton.selected').focus();page.keyboard.press('Enter')
                    page.wait_for_function("document.getElementById('video').currentTime > 0.2")
                    admin('update',{'action':'block','code':mac})
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    expect(page.locator('#activation')).to_be_visible()
                    expect(page.locator('#state')).to_have_text('Dispositivo bloqueado.')
                    expect(page.locator('#settingsModal')).to_be_hidden()
                    expect(page.locator('#play')).to_be_hidden()
                    self.assertTrue(page.evaluate("document.getElementById('video').paused && !document.getElementById('video').hasAttribute('src')"))
                    admin('update',{'action':'unblock','code':mac})
                    # The automatic checker may already restore Home while the
                    # activation card is entering. Recheck regardless of the view.
                    page.evaluate("window.dispatchEvent(new Event('online'))")
                    expect(page.locator('#catalog')).to_be_visible()
                    expect(page.locator('#catalog')).not_to_have_attribute('inert','')
                    self.assertEqual(page.evaluate("localStorage.getItem('wv_device_token')"),saved_token)
                    page.set_viewport_size({'width':390,'height':844})
                    expect(page.locator('#mobileNav')).to_be_visible()
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))
                    self.assertEqual(errors,[])
                    ctx.close();browser.close()
                    print('Chromium real video, seek/resume, search, virtual catalog, profiles, and unified Live verified')
            finally:
                http.shutdown();http.server_close();thread.join();jobs.close();server.CATALOG_V3=None

if __name__=='__main__':unittest.main()

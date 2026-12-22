"""Remote-control and relay integration through the Smart TV Live screen."""
import json
import os
import re
import subprocess
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from tv_browser_test_setup import select_startup_profile

from tv_browser_test_setup import expect_home_focus

import server
import test_tv_https_relay as relay
import xtream_direct


class LiveTvControlsTests(unittest.TestCase):
    # Reuse only the relay fixture, not its test methods.
    setUp = relay.TvHttpsRelayTests.setUp
    start_http = relay.TvHttpsRelayTests.start_http
    exchange = relay.TvHttpsRelayTests.exchange
    post = relay.TvHttpsRelayTests.post

    def configure_live(self):
        self.xtream_channels = {
            '1': [
                {'category_id': '1', 'stream_id': 100+n, 'name': f'Canal {n+1:02d} HD'}
                for n in range(28)
            ] + [{'category_id': '1', 'stream_id': 170, 'name': 'Canal 01 FHD'}],
        }
        # Dynamic current/next fixture. In particular this never goes stale with
        # wall-clock changes in the test runner.
        now = int(time.time())
        self.day_epg = [
            {'title':'Programa atual', 'description':'Descrição do programa em exibição',
             'start_timestamp':str(now-300), 'stop_timestamp':str(now+300)},
            {'title':'Próximo programa', 'description':'Descrição do programa seguinte',
             'start_timestamp':str(now+300), 'stop_timestamp':str(now+900)},
        ]
        br = timezone(timedelta(hours=-3))
        tomorrow = datetime.fromtimestamp(now, br).replace(hour=13,minute=0,second=0,microsecond=0)+timedelta(days=1)
        self.day_epg.append({'title':'Programa de amanhã', 'description':'Nova programação',
             'start_timestamp':str(int(tomorrow.timestamp())),
             'stop_timestamp':str(int((tomorrow+timedelta(minutes=30)).timestamp()))})
        self.short_epg_override = {str(n): self.day_epg[:2] for n in range(100,171)}
        self.short_epg_override['108'] = []
        self.day_epg_override['108'] = []
        self.stack.enter_context(patch.object(xtream_direct, 'base_url', lambda url:self.source))
        self.jobs.enqueue(self.device['code'], self.source+
                          '/get.php?username=user&password=fake&type=m3u_plus&output=mpegts')
        self.assertTrue(self.jobs.process_one())
        self.use_real_media = True
        self.media_idle_timeout = 60
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=12',
                        '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','40',
                        '-c:v','libx264','-preset','ultrafast','-c:a','aac','-g','12',
                        '-pix_fmt','yuv420p',str(self.folder/'stream.ts')],check=True)
        self.tv_origin = f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server, 'PUBLIC', self.tv_origin))

    def launch(self, pw):
        return pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,
                                  args=['--no-proxy-server'])

    def live_page(self, browser, width, height):
        page = browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                                viewport={'width':width,'height':height})
        select_startup_profile(page)
        page.set_default_timeout(8500)
        page.add_init_script("localStorage.setItem('wv_native_token',"+json.dumps(self.token)+")")
        page.goto(self.tv_origin+'/tv?from=msx')
        page.locator('#topNav [data-nav=live]').click()
        expect(page.locator('.liveCinema .channelButton')).to_have_count(28)
        self.decoded(page, '#play.wvLiveDocked #video')
        self.assertTrue(page.locator('#video').evaluate('''v=>{
          const slot=document.querySelector('.wvPreviewStage').getBoundingClientRect(),r=v.getBoundingClientRect();
          if(Math.abs(r.top-slot.top)>3||Math.abs(r.left-slot.left)>3||Math.abs(r.width-slot.width)>3||Math.abs(r.height-slot.height)>3)return false;
          for(let node=v;node&&node.id!=='catalog'&&node!==document.body;node=node.parentElement){
            const css=getComputedStyle(node);
            if(css.clipPath!=='none'||css.backdropFilter!=='none'||css.transform!=='none'||
               ((css.overflowX==='hidden'||css.overflowY==='hidden')&&parseFloat(css.borderTopLeftRadius)>0))return false;
          }
          return true;
        }'''),'preview overlay must not move, transform or clip the TV video surface')
        return page

    def decoded(self, page, selector):
        page.wait_for_function(
            """s=>{const v=document.querySelector(s);return v&&v.readyState>=2&&
                   v.videoWidth>0&&v.videoHeight>0&&v.currentTime>0.05&&getComputedStyle(v).opacity==='1'}""",
            arg=selector, timeout=12000)

    @staticmethod
    def remote(page, target):
        target.focus()
        page.keyboard.press('Enter')

    @staticmethod
    def button(page, action):
        return page.locator(f'.wvLiveControl[data-live-action="{action}"]')

    def expect_live_title(self, page, number):
        expect(page.locator('#playTitle')).to_have_text(re.compile(rf'Canal 0*{number}(?:\D|$)', re.I))

    def stream(self, stream_id):
        return self.quality_connections[f'/live/user/fake/{stream_id}.ts'][-1]

    def test_fullscreen_controls_drawer_previous_overlays_and_preview_continuity(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser = self.launch(pw)
            for width,height in ((1280,720),(1920,1080)):
                with self.subTest(viewport=(width,height)):
                    page = self.live_page(browser,width,height)
                    rows = page.locator('.liveCinema .channelButton')
                    full = page.locator('#play:not(.wvLiveDocked)')
                    dock = page.locator('#play.wvLiveDocked')
                    channels = self.button(page,'channels')
                    previous = self.button(page,'previous')
                    page.locator('#video').evaluate('v=>{window.sharedLiveVideo=v}')
                    self.remote(page, rows.first)
                    expect(full).to_be_visible()
                    page.keyboard.press('Enter')
                    expect(channels).to_be_focused()
                    expect(channels).to_have_accessible_name(re.compile('Ao vivo',re.I))
                    expect(previous).to_be_hidden()
                    page.keyboard.press('ArrowRight')
                    expect(self.button(page,'favorite')).to_be_focused()
                    page.keyboard.press('ArrowLeft')
                    expect(channels).to_be_focused()
                    quality = self.button(page,'quality')
                    self.remote(page,quality)
                    quality_dialog = page.locator('#wvQualityDialog')
                    expect(quality_dialog).to_be_visible()
                    expect(quality_dialog.get_by_role('button',name='FHD',exact=True)).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(quality).to_be_focused()
                    self.remote(page,channels)
                    drawer = page.locator('#wvLiveChannelDrawer')
                    expect(drawer).to_be_visible()
                    expect(drawer.locator('.wvLiveDrawerLogo').first).to_be_visible()
                    expect(drawer.locator('.wvLiveDrawerProgram').first).to_contain_text('Programa atual')
                    expect(drawer.get_by_role('button',name='Próxima categoria')).to_be_visible()
                    last = drawer.get_by_role('button', name=re.compile(r'^Canal 0*28(?:\D|$)',re.I))
                    # Reach the bottom with the remote and verify the focused row is not clipped.
                    first = drawer.get_by_role('button', name=re.compile(r'^Canal 0*1(?:\D|$)',re.I))
                    first.focus()
                    for _ in range(27):
                        page.keyboard.press('ArrowDown')
                    expect(last).to_be_focused()
                    self.assertTrue(last.evaluate("""b=>{const r=b.getBoundingClientRect(), d=b.closest('#wvLiveChannelDrawer').getBoundingClientRect();
                        return r.top>=d.top-1 && r.bottom<=Math.min(innerHeight,d.bottom)+1}"""))
                    old = self.stream(100)
                    page.keyboard.press('Enter')
                    expect(drawer).to_have_count(0)
                    self.expect_live_title(page,28)
                    self.decoded(page,'#play:not(.wvLiveDocked) #video')
                    self.assertTrue(old.wait(1),'choosing a new channel must release the old relay')
                    if not channels.is_visible():
                        page.keyboard.press('Enter')
                    expect(previous).to_be_visible()
                    self.remote(page,previous)
                    self.expect_live_title(page,1)
                    self.decoded(page,'#play:not(.wvLiveDocked) #video')
                    if not channels.is_visible():
                        page.keyboard.press('Enter')
                    self.remote(page,previous)
                    self.expect_live_title(page,28)
                    self.decoded(page,'#play:not(.wvLiveDocked) #video')

                    if not channels.is_visible():
                        page.keyboard.press('Enter')
                    # Direct zap works with the OSD visible and with it hidden.
                    page.keyboard.press('ArrowUp')
                    self.expect_live_title(page,27)
                    self.decoded(page,'#play:not(.wvLiveDocked) #video')
                    if channels.is_visible():
                        page.keyboard.press('Escape')
                    expect(full).to_be_visible()
                    page.keyboard.press('ArrowDown')
                    self.expect_live_title(page,28)
                    self.decoded(page,'#play:not(.wvLiveDocked) #video')
                    if not channels.is_visible():
                        page.keyboard.press('Enter')

                    zoom = self.button(page,'zoom')
                    zoom_panel = page.locator('#wvLiveZoom')
                    scale = """v=>{for(let node=v;node&&node.id!=='catalog';node=node.parentElement){
                       const transform=getComputedStyle(node).transform;
                       if(transform!=='none'){const m=new DOMMatrix(transform);if(m.a>1.01)return m.a;}
                    }return 1}"""
                    self.remote(page,zoom)
                    expect(zoom_panel.locator('output')).to_have_text('100%')
                    page.keyboard.press('ArrowRight')
                    page.keyboard.press('ArrowRight')
                    expect(zoom_panel.locator('output')).to_have_text('110%')
                    self.assertAlmostEqual(page.locator('#video').evaluate(scale),1.10,delta=.015)
                    for _ in range(5):
                        page.keyboard.press('ArrowRight')
                    expect(zoom_panel.locator('output')).to_have_text('130%')
                    self.remote(page,zoom_panel.get_by_role('button',name='Voltar a 100%',exact=True))
                    if not zoom_panel.is_visible():
                        self.remote(page,zoom)
                    expect(zoom_panel.locator('output')).to_have_text('100%')
                    self.assertAlmostEqual(page.locator('#video').evaluate(scale),1,delta=.015)
                    page.keyboard.press('Escape')
                    expect(zoom).to_be_focused()

                    diagnostics = self.button(page,'diagnostics')
                    self.remote(page,diagnostics)
                    dialog = page.locator('#wvLiveDiagnostics')
                    expect(dialog).to_be_visible()
                    text = dialog.inner_text()
                    self.assertFalse(any(value in text for value in (self.token,self.source,'/user/fake/')),
                                     'diagnostics exposed a token, provider origin or credentials')
                    page.keyboard.press('Escape')
                    expect(dialog).to_have_count(0)
                    expect(diagnostics).to_be_focused()

                    reload_button = self.button(page,'reload')
                    current = self.stream(127)
                    ticket = page.locator('#video').evaluate('v=>v._wvTvRelay.ticket')
                    self.remote(page,reload_button)
                    page.wait_for_function("t=>{const v=document.getElementById('video');return v._wvTvRelay&&v._wvTvRelay.ticket!==t}",arg=ticket,timeout=7000)
                    self.expect_live_title(page,28)
                    self.decoded(page,'#play:not(.wvLiveDocked) #video')
                    self.assertTrue(current.wait(1),'reload did not stop the replaced relay')
                    self.assertIsNot(current,self.stream(127))

                    if not channels.is_visible():
                        page.keyboard.press('Enter')
                    favorite = self.button(page,'favorite')
                    def set_favorite(on):
                        with page.expect_response(lambda r: r.url.endswith('/api/device/live/favorites') and
                                                  r.request.post_data_json.get('action') == 'set') as saved:
                            self.remote(page,favorite)
                        self.assertTrue(saved.value.ok)
                        self.assertIs(saved.value.json()['favorite'],on)
                        expect(favorite).to_have_attribute('aria-pressed',str(on).lower())
                    if width==1920:
                        # A fresh browser context has no local favorite. The
                        # same device/profile must restore the 720p session's write.
                        expect(favorite).to_have_attribute('aria-pressed','true')
                        set_favorite(False)
                    set_favorite(True)

                    # Open and cancel quality without modifying the active stream.
                    quality = self.button(page,'quality')
                    self.remote(page,quality)
                    expect(page.locator('#wvQualityDialog')).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(page.locator('#wvQualityDialog')).to_have_count(0)
                    expect(quality).to_be_focused()

                    self.remote(page,zoom)
                    page.keyboard.press('ArrowRight')
                    expect(zoom_panel.locator('output')).to_have_text('105%')
                    page.keyboard.press('Escape')
                    expect(zoom).to_be_focused()
                    self.assertAlmostEqual(page.locator('#video').evaluate(scale),1.05,delta=.015)
                    page.locator('#video').evaluate('v=>{window.beforeDemote=v._wvTvRelay.ticket}')
                    page.keyboard.press('Escape')
                    expect(channels).to_be_hidden()
                    expect(full).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(dock).to_be_visible()
                    self.decoded(page,'#play.wvLiveDocked #video')
                    self.assertTrue(page.locator('#video').evaluate("""v=>v===window.sharedLiveVideo&&
                        v._wvTvRelay.ticket===window.beforeDemote&&getComputedStyle(v).transform==='none'"""))
                    self.assertAlmostEqual(page.locator('#video').evaluate(scale),1,delta=.015)
                    page.locator('.categoryButton[data-category=fav]').click()
                    expect(page.locator('.liveCinema .channelButton .channelName')).to_have_count(1)
                    expect(page.locator('.liveCinema .channelButton .channelName').first).to_contain_text(re.compile(r'Canal 0*28',re.I))
                    page.keyboard.press('Escape')
                    expect(page.locator('#topNav [data-nav=live]')).to_be_focused()
                    page.keyboard.press('Escape')
                    expect(page.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current','page')
                    page.close()
            browser.close()

    def test_live_grid_epg_search_and_fullscreen_schedule(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser = self.launch(pw)
            for width, height in ((1280,720), (1920,1080)):
                with self.subTest(width=width, height=height):
                    page = self.live_page(browser,width,height)
                    grid = page.locator('.liveCinema')
                    rows = grid.locator('.channelButton')
                    expect(grid.locator('.wvGradeNowTitle')).to_contain_text('Programa atual')
                    expect(grid.locator('.wvGradeNext')).to_contain_text('Próximo programa')
                    progress = grid.locator('.wvGradeProgress[role=progressbar]')
                    expect(progress).to_be_visible()
                    value = float(progress.get_attribute('aria-valuenow'))
                    self.assertTrue(0 < value < 100)
                    expect(rows.first.locator('.wvChannelProgram')).to_contain_text('Programa atual')
                    # Browsing focus alone cannot open a new stream or refetch already-visible EPG rows.
                    # The video request is long-lived; do not wait for page-wide networkidle.
                    for index in range(3):
                        expect(rows.nth(index).locator('.wvChannelProgram')).to_contain_text('Programa atual')
                    observed = []
                    def capture(req):
                        if req.url.endswith('/xtream/play'):
                            observed.append('play')
                        elif req.url.endswith('/xtream/epg') and str(req.post_data_json.get('id')) in {'100','101','102'}:
                            observed.append('already visible EPG')
                    page.on('request',capture)
                    rows.first.focus()
                    page.keyboard.press('ArrowDown')
                    page.keyboard.press('ArrowDown')
                    expect(rows.nth(2)).to_be_focused()
                    page.wait_for_timeout(450)
                    self.assertEqual(observed,[])

                    search = grid.locator('.categoryButton[data-category=search]')
                    self.remote(page,search)
                    name = page.get_by_role('searchbox', name='Nome ou número do canal')
                    expect(name).to_be_focused()
                    name.fill('09')
                    page.keyboard.press('Enter')
                    expect(rows).to_have_count(1)
                    expect(rows.first.locator('.channelName')).to_contain_text(re.compile(r'Canal 0*9\b',re.I))
                    self.remote(page,rows.first)
                    self.decoded(page,'#play.wvLiveDocked #video')
                    expect(grid.locator('.wvGradeUnavailable')).to_be_visible()

                    self.remote(page,grid.locator('.categoryButton[data-category=all]'))
                    expect(rows).to_have_count(28)
                    first = rows.filter(has=page.locator('.channelName').filter(has_text=re.compile(r'^Canal 0*1$',re.I)))
                    self.remote(page,first)
                    # Some views resume the saved channel as soon as the category returns.
                    if page.locator('#play.wvLiveDocked').is_visible():
                        self.remote(page,first)
                    self.decoded(page,'#play:not(.wvLiveDocked) #video')
                    page.keyboard.press('Enter')
                    guide = self.button(page,'guide')
                    self.remote(page,guide)
                    schedule = page.locator('#wvEpgFull')
                    expect(schedule).to_be_visible()
                    expect(schedule.get_by_role('heading',name='Programação',exact=True)).to_be_visible()
                    expect(schedule.locator('.wvScheduleChannel')).to_contain_text(re.compile(r'Canal 0*1\b',re.I))
                    expect(schedule.locator('.wvScheduleProgram').filter(has_text='Programa atual')).to_be_visible()
                    expect(schedule.locator('.wvScheduleProgram').filter(has_text='Próximo programa')).to_be_visible()
                    expect(schedule.locator('[data-epg-day=tomorrow]')).to_be_visible()
                    page.keyboard.press('ArrowRight')
                    expect(schedule.locator('.wvScheduleProgram').filter(has_text='Programa de amanhã')).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(schedule).to_have_count(0)
                    expect(guide).to_be_focused()
                    page.keyboard.press('Escape')
                    page.keyboard.press('Escape')
                    expect(page.locator('#play.wvLiveDocked')).to_be_visible()
                    self.remote(page,grid.locator('.categoryButton[data-category=recent]'))
                    expect(grid.locator('.channelButton .channelName').filter(has_text=re.compile(r'Canal 0*1\b',re.I))).to_have_count(1)
                    page.close()
            browser.close()
    def test_home_cinema_live_zoom_back_and_terminal_exit(self):
        self.configure_live()
        self.playlist_expiry = str(int(time.time()) + 7*86400)
        self.stack.enter_context(patch.object(self.jobs.direct,'account_opener',self.jobs.direct.opener))
        # Prime the async account cache through the real status route, not by injecting a UI payload.
        deadline=time.monotonic()+3
        while True:
            status,account=self.post('status',{'token':self.token,'playlist_expiry':True})
            self.assertEqual(status,200)
            if account.get('playlist_exp_date') or time.monotonic()>=deadline:
                break
            time.sleep(.025)
        self.assertEqual(account.get('playlist_exp_date'),int(self.playlist_expiry))

        version, _ = self.jobs.direct_source(self.device['code'])
        art = 'https://image.tmdb.org/t/p/w342/wv-fixture-poster.jpg'
        backdrop = 'https://image.tmdb.org/t/p/w1280/wv-fixture-wide.jpg'
        offerings = {
            kind:[{'id':str(i+1),'kind':kind,'name':f'{label} {i+1:02d}','year':'2026',
                   'category':'1','category_name':'Cinema','logo':art,'backdrop':backdrop}
                  for i in range(12)]
            for kind,label in (('movie','Filme'),('series','Série'))
        }
        storage = {
            'wv_native_token':self.token,
            f'wv_home_snapshot_v1:{self.device["code"]}:{version}':
                json.dumps(dict(schema=2,owner=self.device['code'],catalogKinds=1,at=int(time.time()*1000),**offerings,
                                hero=dict(key=f'xtream|{version}|movie|1|1',backdrop=backdrop,
                                          plot='Uma aventura cinematográfica de teste.')))
        }

        with sync_playwright() as pw, self.launch(pw) as browser:
            for width,height in ((1280,720),(1920,1080)):
                with self.subTest(viewport=(width,height)):
                    page=browser.new_page(ignore_https_errors=True,user_agent='SMART-TV Tizen MSX',
                                          viewport={'width':width,'height':height},timezone_id='America/Bahia')
                    select_startup_profile(page)
                    page.set_default_timeout(8500)
                    page.add_init_script(
                        f"Object.entries({json.dumps(storage)}).forEach(([k,v])=>"
                        "localStorage.setItem(k,v));window.nativeExit=[];"
                        "window.TVXInteractionPlugin={executeAction:a=>nativeExit.push(a)}"
                    )
                    def serve_art(route):
                        w,h=(1280,720) if 'wide' in route.request.url else (342,513)
                        route.fulfill(content_type='image/svg+xml',body=
                            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">'
                            '<rect width="100%" height="100%" fill="purple"/></svg>')
                    held=[]
                    page.route('https://image.tmdb.org/**',serve_art)
                    page.route('**/api/device/catalog/home',lambda route: held.append(route))
                    page.goto(self.tv_origin+'/tv?from=msx',wait_until='domcontentloaded')
                    nav=page.locator('#topNav')
                    home=nav.locator('[data-nav=home]')
                    live=nav.locator('[data-nav=live]')
                    track=page.locator('.wvHomeView')
                    hero=page.locator('.homeHero')
                    shelves=page.locator('.homeRankings .homeSection')
                    films=shelves.first.locator('.tile')
                    expect(hero.locator('h1')).to_have_text('Filme 01')
                    expiry=page.locator('#expiryNotice')
                    expect(expiry).to_have_text('Vence em 7 dias')
                    expect(page.locator('.top #exitMsx')).to_have_count(0)
                    expect(shelves).to_have_count(2)
                    expect(films).to_have_count(10)
                    expect(page.locator('.wvGranted')).to_have_count(0)
                    self.assertTrue(held,'Home did not revalidate its shared snapshot')
                    for route in held[:]:
                        req=route.request.post_data_json
                        route.fulfill(json={'version':req['version'],'cache':'fresh','items':offerings[req['kind']]})
                    track.evaluate("node=>window.integratedHome=node")
                    first_rail=shelves.first.locator('.wvPivotTrack')
                    first_rail.evaluate("node=>window.integratedRail=node")
                    home.focus()
                    page.keyboard.press('ArrowDown')
                    expect_home_focus(hero.locator('.heroActions .primary'))
                    page.keyboard.press('ArrowDown')
                    expect_home_focus(films.first)
                    page.keyboard.press('ArrowRight')
                    expect_home_focus(films.nth(1))
                    expect(page.locator('.tv-focused')).to_have_count(1)
                    self.assertTrue(films.nth(1).locator('.poster').evaluate("n=>getComputedStyle(n,'::after').borderTopWidth==='4px'&&getComputedStyle(n,'::after').borderTopColor==='rgb(255, 255, 255)'"))
                    for index in range(2, 9):
                        page.keyboard.press('ArrowRight')
                        expect_home_focus(films.nth(index))
                    page.wait_for_function("""() => new DOMMatrix(getComputedStyle(
                        document.querySelector('.wvPivotTrack')).transform).m41<0""")
                    page.keyboard.press('ArrowUp')
                    expect_home_focus(hero.locator('.heroActions .primary'))
                    page.wait_for_function("""() => new DOMMatrix(getComputedStyle(
                        document.querySelector('.wvHomeView')).transform).m42===0""")
                    selected_title=hero.locator('h1').text_content()
                    self.remote(page,live)
                    channels=page.locator('.liveCinema .channelButton')
                    expect(channels).to_have_count(28)
                    preview='#play.wvLiveDocked #video'
                    self.decoded(page,preview)
                    stream=self.stream(100)
                    video=page.locator(preview).element_handle()
                    self.remote(page,channels.first)
                    full='#play:not(.wvLiveDocked) #video'
                    self.decoded(page,full)
                    page.keyboard.press('Enter')
                    expect(self.button(page,'channels')).to_be_focused()
                    self.remote(page,self.button(page,'zoom'))
                    expect(page.locator('#wvLiveZoom')).to_be_visible()
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#wvLiveZoomValue')).to_have_text('105%')
                    page.keyboard.press('Escape')  # panel → OSD
                    expect(self.button(page,'zoom')).to_be_focused()
                    page.keyboard.press('Escape')  # OSD → fullscreen, same stream
                    expect(self.button(page,'channels')).to_be_hidden()
                    expect(page.locator(full)).to_be_visible()
                    page.keyboard.press('Enter')
                    expect(self.button(page,'channels')).to_be_focused()
                    guide=self.button(page,'guide')
                    self.remote(page,guide)
                    schedule=page.locator('#wvEpgFull')
                    expect(schedule.locator('[aria-current=true].wvScheduleProgram')).to_contain_text('Programa atual')
                    self.assertTrue(schedule.get_by_role('heading',name='Programação',exact=True).evaluate(
                        'h=>{const r=h.getBoundingClientRect();return h.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2))}'))
                    page.keyboard.press('ArrowRight')
                    expect(schedule.locator('.wvScheduleProgram')).to_contain_text('Programa de amanhã')
                    page.keyboard.press('Escape')
                    expect(guide).to_be_focused()
                    self.assertIs(stream,self.stream(100))
                    ticket=page.locator(full).evaluate('v=>v._wvTvRelay.ticket')
                    quality=self.button(page,'quality').locator('.wvLiveControlValue')
                    expect(quality).to_have_text('HD')
                    preflight=[]
                    def capture(req):
                        if re.search(r'/(?:xtream/(?:epg|categories|page|search|top|details)|catalog/)\b',req.url):
                            preflight.append(req.url)
                    page.on('request',capture)
                    with page.expect_response('**/api/device/tv-media/renew') as renewed:
                        self.remote(page,self.button(page,'reload'))
                    self.assertTrue(renewed.value.ok)
                    self.assertTrue(stream.wait(2),'manual reload left old origin open')
                    self.decoded(page,full)
                    expect(page.locator('#wvLiveReconnect')).to_be_hidden()
                    self.assertNotEqual(page.locator(full).evaluate('v=>v._wvTvRelay.ticket'),ticket)
                    expect(quality).to_have_text('HD',use_inner_text=False)
                    self.assertEqual(preflight,[],'manual reload requested a new catalog or EPG')
                    page.remove_listener('request',capture)
                    stream=self.stream(100)
                    page.keyboard.press('Escape')  # fullscreen → preview
                    self.decoded(page,preview)
                    expect(channels.first).to_be_focused()
                    self.assertTrue(page.locator(preview).evaluate('(node,prev)=>node===prev',video))
                    expect(page.locator(preview)).to_have_css('transform','none')
                    self.assertIs(stream,self.stream(100))
                    self.assertFalse(stream.is_set())
                    page.keyboard.press('Escape')
                    expect(live).to_be_focused()
                    page.keyboard.press('Escape')
                    expect(home).to_be_focused()
                    expect(hero.locator('h1')).to_have_text(selected_title)
                    expect(expiry).to_have_text('Vence em 7 dias')
                    expect(page.locator('#play')).to_be_hidden()
                    self.assertTrue(stream.wait(2),'returning to Home left the Live relay open')
                    self.assertTrue(track.evaluate('node=>node===window.integratedHome'))
                    self.assertTrue(first_rail.evaluate('node=>node===window.integratedRail'))
                    # Back clears remembered shelf offsets, then asks for confirmation.
                    page.keyboard.press('Escape')
                    if not page.locator('#cinemaExitCancel').is_visible():
                        page.keyboard.press('Escape')
                    expect(page.locator('#cinemaExitCancel')).to_be_focused()
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#cinemaExitConfirm')).to_be_focused()
                    expect(page.locator('#cinemaExitCancel')).not_to_have_css('background-color','rgb(255, 255, 255)')
                    page.keyboard.press('Enter')
                    page.wait_for_function("nativeExit.join()==='exit'")
                    expect(page.get_by_text('WhoVision encerrado',exact=True)).to_be_visible()
                    page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));dispatchEvent(new Event('online'))")
                    expect(page.locator('#catalog')).to_be_hidden()
                    self.assertEqual(page.evaluate('nativeExit'),['exit'])
                    page.close()

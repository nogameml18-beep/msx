"""Settings integration against real HTTP fixtures and the production MSX entry."""
import json
import os
import re
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from tv_browser_test_setup import select_startup_profile

import server
import test_tv_https_relay as relay
import xtream_direct


class TvPlayerAndList(unittest.TestCase):
    setUp = relay.TvHttpsRelayTests.setUp
    start_http = relay.TvHttpsRelayTests.start_http
    exchange = relay.TvHttpsRelayTests.exchange
    post = relay.TvHttpsRelayTests.post
    setup_m3u = relay.TvHttpsRelayTests.setup_m3u

    def browser_page(self, browser, width, height, lite=False, force_hls_js=False, layout=None):
        origin = f'https://127.0.0.1:{self.http.server_port}'
        page = browser.new_page(ignore_https_errors=True, viewport={'width': width, 'height': height})
        select_startup_profile(page)
        page.set_default_timeout(6500)
        page.add_init_script(f"""if (!sessionStorage.getItem('fixture-ready')) {{
            localStorage.setItem('wv_native_token',{json.dumps(self.token)});
            sessionStorage.setItem('fixture-ready','1');
        }}""")
        if force_hls_js:
            page.add_init_script("const native=HTMLMediaElement.prototype.canPlayType;HTMLMediaElement.prototype.canPlayType=function(type){return type==='application/vnd.apple.mpegurl'?'':native.call(this,type)}")
        if layout:
            page.add_init_script(f"localStorage.setItem('whovision_layout_mode',{json.dumps(layout)})")
        if lite:
            page.add_init_script("localStorage.setItem('wv_performance_mode_v1','1')")
        page.goto(origin+'/tv?from=msx')
        return page

    @staticmethod
    def settings(page):
        shortcut = page.locator('#settingsShortcut')
        expect(shortcut).to_be_visible()
        # The remaining startup handoff may briefly own the keyboard even
        # after its loading overlay is removed, particularly after reload.
        page.wait_for_function("""()=>window.WvHomePreload && !WvHomePreload.active() &&
            document.getElementById('entryChecking').classList.contains('hidden')""")
        shortcut.focus()
        expect(shortcut).to_be_focused()
        shortcut.press('Enter')
        expect(page.locator('.settingsScreen')).to_be_visible()

    def test_detach_keeps_license_blocks_old_catalog_and_requires_selection(self):
        revision, rows = self.setup_m3u()
        before = self.post('status', {'token': self.token})[1]
        self.assertEqual(self.post('playlists/detach', {'token': 'invalid'})[0], 401)
        self.assertEqual(self.post('playlists/detach', {'token': self.token})[0], 200)
        after = self.post('status', {'token': self.token})[1]
        self.assertTrue(after['playlist_detached'])
        self.assertNotIn('pairing_pin',before)
        self.assertRegex(after['pairing_pin'],r'^\d{8}$')
        with server.connect() as db:
            # Existence of a display code must not convert an active device into one
            # that can be claimed by a reseller. These are the claim route's gates.
            claimable = db.execute('''SELECT 1 FROM devices d JOIN claimable_devices q ON q.code=d.code
                WHERE d.code=? AND d.expires=0 AND d.blocked=0 AND d.name='' AND d.playlist='[]'
                AND NOT EXISTS(SELECT 1 FROM client_meta m WHERE m.code=d.code)''',(after['code'],)).fetchone()
            self.assertIsNone(claimable)
        self.assertEqual(self.post('status',{'token':'unregistered','code':after['code']})[0],401)
        self.assertEqual([after[k] for k in ('mac','status','expires')], [before[k] for k in ('mac','status','expires')])
        self.assertEqual(self.post('catalog/play', {'token':self.token, 'seq':rows[0]['seq'], 'version':revision})[0], 409)
        self.assertEqual(self.post('playlists/refresh', {'token':self.token})[0], 409)
        _, lists = self.post('playlists', {'token':self.token})
        self.assertEqual(len(lists),1)
        self.assertFalse(lists[0]['selected'])
        self.assertEqual(self.post('playlists/select', {'token':self.token, 'playlist':lists[0]['id']})[0], 200)
        self.assertEqual(self.post('status', {'token':self.token})[1]['revision'],revision)

    def test_msx_player_settings_and_list_logout_by_remote(self):
        self.setup_m3u()
        self.stack.enter_context(patch.object(server,'PUBLIC',f'https://127.0.0.1:{self.http.server_port}'))
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None, args=['--no-proxy-server'])
            for width,height in ((960,540),(1280,720),(1920,1080)):
                with self.subTest(size=(width,height)):
                    self.post('playlists/select', {'token':self.token,'playlist':self.device['code']})
                    page = self.browser_page(browser,width,height,lite=(width==1280))
                    self.settings(page)
                    panel = page.locator('#settingsModal')
                    card = page.locator('#wvPlayerSettings')
                    card.focus();page.keyboard.press('Enter')
                    expect(page.locator('#wvPlayerOption-buffer')).to_be_focused()
                    page.keyboard.press('ArrowDown')
                    expect(page.locator('#wvPlayerOption-format')).to_be_focused()
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#wvPlayerOption-format')).to_contain_text('HLS')
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#wvPlayerOption-format')).to_contain_text('TS')
                    page.keyboard.press('ArrowDown')
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#wvPlayerOption-zoom')).to_contain_text('110%')
                    page.keyboard.press('ArrowDown')
                    page.keyboard.press('Enter')
                    expect(page.locator('#wvPlayerOption-timing')).to_contain_text('Mostrar')
                    page.keyboard.press('Escape')
                    expect(card).to_be_focused()
                    expect(panel).to_be_hidden()
                    page.reload()
                    self.settings(page)
                    expect(card).to_contain_text('TS · 110%')
                    leave = page.locator('#wvLeaveList')
                    page.locator('#wvSettingsRefresh').focus();page.keyboard.press('ArrowDown')
                    expect(leave).to_be_focused()
                    self.assertTrue(leave.evaluate("b=>getComputedStyle(b).outlineColor==='rgb(255, 255, 255)'&&parseFloat(getComputedStyle(b).outlineWidth)>=3"))
                    page.keyboard.press('Enter')
                    cancel = page.locator('#wvLeaveCancel')
                    expect(cancel).to_be_focused()
                    page.keyboard.press('Escape')
                    expect(leave).to_be_focused()
                    page.keyboard.press('Enter')
                    expect(cancel).to_be_focused()
                    page.keyboard.press('Enter')
                    expect(leave).to_be_focused()
                    page.keyboard.press('Enter')
                    page.keyboard.press('ArrowRight')
                    expect(page.locator('#wvLeaveConfirm')).to_be_focused()
                    with page.expect_response(lambda r:r.url.endswith('/playlists/detach')) as detach:
                        page.keyboard.press('Enter')
                    self.assertEqual(detach.value.status,200)
                    expect(page.locator('#wvDetachedEntry')).to_have_text('Você saiu da lista. Entre com outra.')
                    expect(page.locator('#catalog')).to_be_hidden()
                    page.keyboard.press('Escape')
                    expect(page.locator('#catalog')).to_be_hidden()
                    page.reload()
                    expect(page.locator('#wvDetachedEntry')).to_be_visible()
                    self.assertEqual(page.evaluate("JSON.parse(localStorage.getItem('wv_player_controls_v1')).format"),'ts')
                    page.close()
            browser.close()

    def test_detached_activation_notice_mac_pin_and_geometry(self):
        self.setup_m3u()
        with server.connect() as db:
            db.execute('INSERT INTO provider_login_allowed VALUES (?,0)',(self.device['code'],))
        self.post('playlists/detach',{'token':self.token})
        self.stack.enter_context(patch.object(server,'PUBLIC',f'https://127.0.0.1:{self.http.server_port}'))
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None, args=['--no-proxy-server'])
            for width,height in ((960,540),(1280,720),(1920,1080)):
                for layout in ('modern','classic'):
                    with self.subTest(size=(width,height),layout=layout):
                        page=self.browser_page(browser,width,height,layout=layout,lite=(width==1280))
                        notice=page.locator('#wvDetachedEntry')
                        expect(notice).to_have_text('Você saiu da lista. Entre com outra.')
                        expect(page.locator('#pairing')).to_have_text(re.compile(r'^\d{8}$'))
                        expect(page.locator('#code')).to_have_text(self.device['mac'])
                        expect(page.locator('#check')).to_be_focused()
                        expect(page.locator('#providerLoginForm')).to_be_visible()
                        page.wait_for_function("""()=>document.querySelector('.entryRight').getAnimations().every(a=>a.playState==='finished')""")
                        result=page.evaluate("""()=>{
                            const r=id=>document.querySelector(id).getBoundingClientRect();
                            const inside=(a,b)=>a.left>=b.left&&a.right<=b.right&&a.top>=b.top&&a.bottom<=b.bottom;
                            const screen={top:0,left:0,bottom:innerHeight,right:innerWidth};
                            const check=r('#check'),notice=r('#wvDetachedEntry'),card=r('.entryRight');
                            const last=Array.from(document.querySelectorAll('#activation button')).filter(b=>!b.disabled&&b.getClientRects().length).pop();
                            return {inside:inside(card,screen)&&inside(check,card)&&inside(notice,card),
                                separate:r('.entryInfo').bottom<=notice.top&&notice.bottom<check.top&&check.bottom<=r('.entryFooter').top,
                                last:last.id};
                        }""")
                        self.assertEqual(result,{'inside':True,'separate':True,'last':'check'},[page.locator(s).bounding_box() for s in ('.entryRight','#check','#wvDetachedEntry','.entryGrid')])
                        page.reload()
                        expect(notice).to_be_visible()
                        expect(page.locator('#pairing')).to_have_text(re.compile(r'^\d{8}$'))
                        expect(page.locator('#catalog')).to_be_hidden()
                        expect(page.locator('#code')).to_have_text(self.device['mac'])
                        self.assertTrue(self.post('status',{'token':self.token})[1]['playlist_detached'])
                        page.close()
            browser.close()

    def test_forced_live_formats_from_same_xtream_token(self):
        self.xtream_channels = {'1':[{'category_id':'1','stream_id':100,'name':'Canal 1'}]}
        self.stack.enter_context(patch.object(xtream_direct, 'base_url', lambda url:self.source))
        self.jobs.enqueue(self.device['code'],self.source+'/get.php?username=user&password=fake&type=m3u_plus&output=mpegts')
        self.assertTrue(self.jobs.process_one())
        d = self.post('status',{'token':self.token,'supports_v3':True,'supports_xtream':True})[1]
        data = {'version':d['revision'],'token':self.token}
        code, row = self.post('xtream/resolve',{**data,'kind':'live','category':'1','id':'100'})
        self.assertEqual(code,200,row)
        params = {**data,'item_token':row['token'],'tv_relay':True}
        for fmt,ext in ((None,'.ts'),('m3u8','.m3u8'),('ts','.ts')):
            req = {**params,'live_output':fmt} if fmt else params
            status, result = self.post('xtream/play', req)
            self.assertEqual(status,200,result)
            self.assertTrue(result['url'].endswith(ext),result)

    def test_live_falls_back_from_unsupported_ts_and_applies_hls_buffer_zoom_and_timing(self):
        import subprocess
        self.xtream_channels={'1':[{'category_id':'1','stream_id':2,'name':'Canal HLS'}]}
        self.stack.enter_context(patch.object(xtream_direct,'base_url',lambda url:self.source))
        self.jobs.enqueue(self.device['code'],self.source+'/get.php?username=user&password=fake&type=m3u_plus&output=mpegts')
        self.assertTrue(self.jobs.process_one())
        self.use_real_media=True
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=12',
                        '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','10',
                        '-c:v','libx264','-preset','ultrafast','-c:a','aac','-g','12',
                        '-pix_fmt','yuv420p','-hls_time','1','-hls_list_size','0','fixture.m3u8'],
                       cwd=self.folder,check=True)
        origin=f'https://127.0.0.1:{self.http.server_port}'
        self.stack.enter_context(patch.object(server,'PUBLIC',origin))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
            page=self.browser_page(browser,1280,720,force_hls_js=True)
            page.route('**/api/device/network-probe',lambda route:route.fulfill(status=503))
            page.route('**/media/mpegts.min.js',lambda route:route.fulfill(content_type='application/javascript',body='window.mpegts={isSupported:function(){return false}};'))
            self.settings(page)
            page.locator('#wvPlayerSettings').focus();page.keyboard.press('Enter')
            buffer=page.locator('#wvPlayerOption-buffer')
            for _ in range(3):
                if 'Alto' in buffer.inner_text():break
                page.keyboard.press('ArrowRight')
            expect(buffer).to_contain_text('Alto')
            page.keyboard.press('ArrowDown')
            page.keyboard.press('ArrowLeft')
            expect(page.locator('#wvPlayerOption-format')).to_contain_text('TS')
            page.keyboard.press('ArrowDown')
            page.keyboard.press('ArrowLeft')
            expect(page.locator('#wvPlayerOption-zoom')).to_contain_text('150%')
            page.keyboard.press('ArrowDown');page.keyboard.press('Enter')
            page.keyboard.press('Escape')
            page.reload()
            formats=[]
            page.on('request',lambda r:formats.append(r.post_data_json.get('live_output')) if r.url.endswith('/xtream/play') else None)
            page.locator('#topNav [data-nav=live]').click()
            toast=page.locator('#wvLiveOpenTime')
            expect(toast).to_have_text(re.compile(r'^Primeira imagem em [0-9]+,[0-9]s · HLS · Buffer (?:—|[0-9]+,[0-9] s)$'),timeout=12000)
            self.assertNotRegex(toast.inner_text(),r'https?://|/api/|fake|token')
            result=page.locator('#video').evaluate("""v=>{
              const c=v._wvMediaEngine.config;
              return [v.videoWidth,c.maxBufferLength,c.maxMaxBufferLength,c.liveSyncDurationCount,getComputedStyle(v).transform];
            }""")
            self.assertEqual(formats[:2],['ts','m3u8'])
            self.assertEqual(result,[160,35,60,6,'none'])
            page.locator('.liveCinema .channelButton').first.focus()
            page.keyboard.press('Enter')
            expect(page.locator('#play')).not_to_have_class(re.compile('wvLiveDocked'))
            self.assertEqual(page.locator('#video').evaluate('v=>getComputedStyle(v).transform'),'matrix(1.5, 0, 0, 1.5, 0, 0)')
            expect(toast).to_be_hidden(timeout=4000)
            page.keyboard.press('Enter')
            page.locator('.wvLiveControl[data-live-action="diagnostics"]').focus()
            page.keyboard.press('Enter')
            expect(page.locator('#wvLiveDiagnostics')).to_contain_text('HLS.js · HLS')
            self.assertNotIn('fake',page.locator('#wvLiveDiagnostics').inner_text())
            browser.close()

    def test_connect_another_list_requires_panel_permission_and_preserves_old_one(self):
        code=self.device['code']
        revision,_=self.setup_m3u()
        self.stack.enter_context(patch.object(xtream_direct,'base_url',lambda url:self.source))
        # A synthetic DNS and permission, equivalent to entries configured by a reseller.
        with self.jobs.store.connect() as db:
            db.execute("INSERT INTO provider_dns(url,label,position) VALUES (?,?,?)",(self.source,'Fixture',0))
        login={'token':self.token,'provider':self.jobs.provider.config()['code'],'username':'other','password':'fixture'}
        self.post('playlists/detach',{'token':self.token})
        self.assertEqual(self.post('provider/connect',login)[0],403)
        with server.connect() as db:
            db.execute('INSERT INTO provider_login_allowed VALUES (?,0)',(code,))
        status,job=self.post('provider/connect',login)
        self.assertEqual(status,202,job)
        self.assertTrue(self.jobs.process_one())
        self.assertEqual(self.post('provider/status',{'token':self.token,'id':job['id'],'playlist':job['playlist']})[1]['state'],'ready')
        self.assertTrue(self.post('status',{'token':self.token})[1]['playlist_detached'])
        self.assertEqual(self.post('playlists/select',{'token':self.token,'playlist':job['playlist']})[0],200)
        self.assertNotEqual(self.post('status',{'token':self.token})[1]['revision'],revision)
        self.assertEqual(self.jobs.store.summary(code)['version'],revision)

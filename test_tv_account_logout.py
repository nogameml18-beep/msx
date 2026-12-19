"""Log out from the actual TV surface without deleting the linked license."""
import json
import re
import socket
import unittest
from urllib.parse import urlsplit
from unittest.mock import patch
from playwright.sync_api import expect
import server
import test_tv_home_profile_cache as fixtures

class TvAccountLogoutTests(unittest.TestCase):
    setUp = fixtures.HomeTvProfileCacheTests.setUp
    open_page = fixtures.HomeTvProfileCacheTests.open_page

    def enter(self, size, perf):
        page = self.open_page()
        page.set_viewport_size(dict(width=size[0], height=size[1]))
        session = self.device
        scope = self.snapshot_key
        device = session['code']
        page.add_init_script(f"""
          if (!sessionStorage.getItem('fixture-seeded')) {{
            sessionStorage.setItem('fixture-seeded','1');
            localStorage.setItem('wv_native_token',{json.dumps(session['token'])});
            localStorage.setItem('whovision_layout_mode','{"classic" if perf else "modern"}');
            localStorage.setItem('wv_performance_mode_v1','{int(perf)}');
            localStorage.setItem({json.dumps(scope)},'{{}}');
            localStorage.setItem('wv_profiles_v1:{device}',JSON.stringify({{
              selected:'other',profiles:[{{id:'principal',name:'Principal',avatar:0}},{{id:'other',name:'Outro',avatar:1}}]
            }}));
          }}
        """)
        page.goto(self.origin+'/tv?from=msx')
        page.locator('#settingsShortcut').focus()
        page.keyboard.press('Enter')
        expect(page.get_by_role('heading',name='Configurações')).to_be_visible()
        return page

    def focus_logout(self, page, upper='#wvReloadApp'):
        page.locator(upper).focus()
        page.keyboard.press('ArrowDown')
        logout = page.locator('#wvLogoutButton')
        expect(logout).to_be_focused()
        focus = logout.evaluate("""n=>{
          const s=getComputedStyle(n),r=n.getBoundingClientRect();
          return [s.outlineColor, parseFloat(s.outlineWidth),s.outlineStyle,
                  r.top>=0 && r.bottom<=innerHeight+1, n.dataset.tvFocus];
        }""")
        self.assertEqual(focus[0:1]+focus[2:], ['rgb(255, 255, 255)','solid',True,'true'], focus)
        self.assertGreaterEqual(focus[1], 2.5)

    def test_dpad_cancel_and_white_cursor_in_both_modes(self):
        for size in ((960,540),(1280,720),(1920,1080)):
            for perf in (False,True):
                with self.subTest(size=size, perf=perf):
                    page=self.enter(size,perf)
                    for upper in ('#wvReloadApp','#wvTechnicalApp'):
                        self.focus_logout(page,upper)
                        page.keyboard.press('ArrowUp')
                        expect(page.locator(upper)).to_be_focused()
                    self.focus_logout(page)
                    for cancel in ('Escape','Enter'):
                        page.keyboard.press('Enter')
                        expect(page.get_by_role('dialog',name='Sair da conta?')).to_be_visible()
                        expect(page.locator('#wvLogoutCancel')).to_be_focused()
                        if cancel=='Enter':
                            page.keyboard.press('ArrowRight')
                            expect(page.locator('#wvLogoutConfirm')).to_be_focused()
                            page.keyboard.press('ArrowLeft')
                            expect(page.locator('#wvLogoutCancel')).to_be_focused()
                        page.keyboard.press(cancel)
                        expect(page.locator('#wvLogoutButton')).to_be_focused()
                    page.close()

    def test_revokes_session_preserves_license_and_reactivates_only_after_panel_and_ok(self):
        page=self.enter((1280,720),True)
        self.focus_logout(page)
        original=self.device['token']
        code=self.device['code']
        def state():
            with server.connect() as db:
                return tuple(db.execute('SELECT name,expires,blocked,playlist FROM devices WHERE code=?',(code,)).fetchone())
        previous=state()
        selected=server.CATALOG_V3.selected_owner(code)
        # An outstanding server-side media grant is revoked with the token.
        relay=server.TV_MEDIA
        path=relay.issue(code,server.digest(original),selected,self.revision,'xtream','https://example.invalid/live/fixture.m3u8')
        ticket=urlsplit(path).path.split('/')[-2]
        key=relay.key(ticket)
        a,b=socket.socketpair()
        self.addCleanup(a.close);self.addCleanup(b.close)
        with relay.lock:
            row=relay.sessions[key]
        relay.track_socket(row,a)
        page.keyboard.press('Enter')
        page.keyboard.press('ArrowRight')
        with page.expect_response('**/api/device/tv-logout') as response:
            page.keyboard.press('Enter')
        self.assertTrue(response.value.ok)
        self.assertNotIn(key,relay.sessions)
        b.settimeout(2);self.assertEqual(b.recv(1),b'')
        expect(page.locator('#activation')).to_be_visible()
        expect(page.locator('#check')).to_be_focused()
        expect(page.locator('#catalog')).to_be_hidden()
        expect(page.locator('#entryExitMsx')).to_have_count(0)
        self.assertEqual(page.locator('#activation button:enabled').last.get_attribute('id'),'check')
        self.assertEqual(state(),previous)
        self.assertEqual(server.CATALOG_V3.selected_owner(code),selected)
        self.assertIsNone(page.evaluate("localStorage.getItem('wv_native_token')"))
        self.assertIsNone(page.evaluate("(key)=>localStorage.getItem(key)",self.snapshot_key))
        self.assertEqual(page.evaluate("localStorage.getItem('wv_performance_mode_v1')"),'1')
        expect(page.locator('body')).to_have_class(re.compile('layout-classic'))
        receipt=page.evaluate("JSON.parse(localStorage.getItem('wv_tv_signed_out_v1')).receipt")
        for invalid in (original,receipt):
            self.assertEqual(page.request.post(self.origin+'/api/device/status',data={'token':invalid}).status,401)
        page.reload();expect(page.locator('#activation')).to_be_visible()
        page.keyboard.press('Escape')
        expect(page.locator('#catalog')).to_be_hidden()
        if page.locator('#cinemaExitCancel').is_visible():page.keyboard.press('Enter')
        page.goto(self.origin+'/tv')
        expect(page.locator('#activation')).to_be_visible()
        page.locator('#check').press('Enter')
        expect(page.locator('#state')).to_contain_text('Aguardando desbloqueio')
        self.assertEqual(page.request.post(self.origin+'/api/admin/update',data={'action':'unblock','code':code}).status,401)
        with patch.object(server.Handler,'auth',lambda self:True):
            self.assertTrue(page.request.post(self.origin+'/api/admin/update',data={'action':'unblock','code':code}).ok)
        page.reload();expect(page.locator('#activation')).to_be_visible()
        expect(page.locator('#catalog')).to_be_hidden()
        page.locator('#check').press('Enter')
        expect(page.locator('#catalog')).to_be_visible()
        self.assertIsNone(page.evaluate("localStorage.getItem('wv_tv_signed_out_v1')"))
        self.assertEqual(page.request.post(self.origin+'/api/device/tv-reactivate',data={'receipt':receipt}).status,401)
        self.assertEqual(state(),previous)

    def test_logout_failure_keeps_session_and_allows_retry(self):
        page=self.enter((960,540),False)
        self.focus_logout(page)
        page.route('**/api/device/tv-logout', lambda route:route.fulfill(
            status=503, json={'error':'Indisponível'}))
        page.keyboard.press('Enter')
        page.keyboard.press('ArrowRight')
        page.keyboard.press('Enter')
        expect(page.get_by_role('status').get_by_text('Não foi possível desconectar. Tente novamente.')).to_be_visible()
        expect(page.locator('#wvLogoutConfirm')).to_be_enabled()
        self.assertEqual(page.evaluate("localStorage.getItem('wv_native_token')"),self.device['token'])
        page.keyboard.press('Escape')
        expect(page.locator('#wvLogoutButton')).to_be_focused()

    def test_msx_launch_loads_adaptive_entry_without_issuing_another_session(self):
        page=self.open_page()
        page.set_viewport_size(dict(width=1920,height=1080))
        page.add_init_script("""
          localStorage.setItem('wv_tv_signed_out_v1', JSON.stringify({receipt:'fixture',mac:'02:00:00:00:00:01'}))
        """)
        page.route('**/js/tvx-plugin.min.js',lambda route:route.fulfill(
            content_type='text/javascript',body="""
              window.TVXPluginTools={onReady:f=>f()};
              window.TVXInteractionPlugin={
                setupHandler:h=>window.fixtureHandler=h,
                init(){},
                executeAction(a){if(a.startsWith('link:'))location.assign(a.slice(5))}
              };
            """))
        calls=[]
        page.on('request',lambda r:calls.append(urlsplit(r.url).path) if r.method=='POST' else None)
        page.goto(self.origin+'/msx/plugin.html')
        page.evaluate("window.fixtureHandler.handleRequest('launch',{},()=>{})")
        expect(page.locator('#activation')).to_be_visible()
        expect(page.locator('#check')).to_be_focused()
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertEqual(calls,[])

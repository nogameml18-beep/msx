"""Android bridge is authoritative for telemetry, not a credential."""
import json
import unittest
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

import server
import test_tv_bootstrap as fixture


class AndroidBridgePlatformTests(unittest.TestCase):
    setUp = fixture.TvBootstrapTests.setUp
    tearDown = fixture.TvBootstrapTests.tearDown
    open_page = fixture.TvBootstrapTests.open_page
    home = fixture.TvBootstrapTests.home

    def android_init(self, page, platform):
        page.add_init_script("""
          window.WhoVisionNative={
            getPlatform:function(){return %s},
            getAppVersion:function(){return {versionName:'2.7.4',versionCode:274}},
            getDeviceMac:function(){return 'B2:10:20:30:40:50'}
          };
          if(!sessionStorage.androidIdSetup){
            localStorage.setItem('wv_android_mac_v1',window.WhoVisionNative.getDeviceMac());
            sessionStorage.androidIdSetup='1';
          }
        """ % json.dumps(platform))

    def test_real_platform_and_installed_version_with_msx_isolation(self):
        for ua,mode,msx,expected in (
                ('Android TV Mobile','android_mobile',False,'android_mobile'),
                ('Android Mobile','android_tv',False,'android_tv'),
                ('Android TV Mobile','android_tv',True,'msx_generic')):
            with self.subTest(ua=ua,mode=mode,msx=msx):
                page,url=self.open_page(ua,msx,mobile=mode=='android_mobile')
                self.android_init(page,mode)
                with page.expect_response('**/api/device/bootstrap?*') as pending:
                    page.goto(url)
                resp=pending.value
                self.assertEqual(resp.status,200)
                params=parse_qs(urlsplit(resp.url).query)
                self.assertEqual(params['platform'],[expected])
                self.assertEqual(params['version'],['tv-3.1.0' if msx else '2.7.4'])
                if msx:
                    self.assertEqual(params['mac'],[self.device['mac']])
                    self.assertNotIn('native_mac',params)
                    self.assertNotIn('device_id',params)
                else:
                    self.assertEqual(params['mac'],['B2:10:20:30:40:50'])
                    self.assertEqual(params['native_mac'],params['mac'])
                    self.assertEqual(params['device_id'],[self.code])
                with server.connect() as db:
                    row=db.execute('SELECT platform,app_version FROM devices WHERE code=?',(self.code,)).fetchone()
                    self.assertEqual(tuple(row),(expected,params['version'][0]))
                page.close()

    def test_notice_dismissal_then_real_remote_logout_keeps_mac(self):
        with server.connect() as db:
            db.execute("UPDATE app_notices SET target='android' WHERE id=1")
        page,url=self.open_page('Android Mobile',mobile=True)
        self.android_init(page,'android_mobile')
        page.goto(url)
        self.home(page)
        notice=page.locator('#wvPlatformNotice')
        expect(notice).to_have_text('Aviso <b>teste</b>')
        notice.get_by_role('button',name='Dispensar aviso').click()
        expect(notice).to_be_hidden()
        page.reload()
        self.home(page)
        expect(notice).to_be_hidden()
        page.wait_for_timeout(1050)
        admin=page.request.post(self.origin+'/api/admin/login',data=dict(
             email='admin@example.invalid',password=server.PASSWORD))
        self.assertEqual(admin.status,200)
        result=page.request.post(self.origin+'/api/admin/devices/'+self.device['mac']+'/actions',
                                 data={'action':'force_logout'})
        self.assertEqual(result.status,200)
        session=result.json()['force_logout_at']
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(page.locator('#wvAndroidEntryStatus')).to_contain_text('remotamente')
        expect(page.locator('#wvDetachedEntry')).to_have_count(0)
        # A faster bootstrap can reload while the remote-logout banner is
        # already visible. Wait on the persisted values across navigation.
        key='wv_bootstrap_v1:wv_device_token:'+self.code
        page.wait_for_function("x=>{try{return localStorage.wv_android_mac_v1===x.mac && JSON.parse(localStorage.getItem(x.key)).last_force_logout_handled_at===x.session}catch(e){return false}}", arg={'mac':'B2:10:20:30:40:50','key':key,'session':session})
        self.assertIsNone(server.CATALOG_V3.selected_owner(self.code))
        page.reload()
        expect(page.locator('#wvAndroidEntryStatus')).to_contain_text('remotamente')
        expect(page.locator('#wvDetachedEntry')).to_have_count(0)
        expect(page.locator('#catalog')).to_be_hidden()
        self.assertEqual(page.evaluate("localStorage.wv_android_mac_v1"),'B2:10:20:30:40:50')
        self.assertEqual(self.errors,[])
        page.close()

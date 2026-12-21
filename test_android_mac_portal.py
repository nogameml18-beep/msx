"""Portal activation by a recognized Android installation identifier."""
import time
import unittest
from urllib.parse import quote

from playwright.sync_api import expect

import server
import test_android_cloud_backend as backend
import test_android_cloud_ui as ui
from device_identity import normalize_mac

MAC='06:D5:D4:BB:50:70'
SOURCE='https://example.invalid/catalog'


class AndroidMacPortalApiTests(unittest.TestCase):
    setUp=backend.AndroidCloudBackendTests.setUp
    tearDown=backend.AndroidCloudBackendTests.tearDown
    post=backend.AndroidCloudBackendTests.post
    get=backend.AndroidCloudBackendTests.get
    admin=backend.AndroidCloudBackendTests.admin
    register=backend.AndroidCloudBackendTests.register
    bootstrap=backend.AndroidCloudBackendTests.bootstrap

    def authorized_alias(self):
        device=self.register()
        # A previously enrolled app can also be dormant/expired when the
        # operator renews its subscription. Model each plan independently.
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+600,device['code']))
        self.assertTrue(self.bootstrap(device,MAC)[1]['native_mac_registered'])
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=0 WHERE code=?',(device['code'],))
        return device

    def test_known_android_mac_accepts_monthly_old_alias_and_trial(self):
        for plan in ('monthly_alias','monthly','trial'):
            with self.subTest(plan=plan):
                device=self.authorized_alias()
                admin=self.admin()
                path={'monthly_alias':'update','monthly':'monthly','trial':'trial'}[plan]
                data=dict(code={'monthly_alias':MAC.lower().replace(':','-'),
                    'monthly':'  '+MAC.replace(':','')+' ', 'trial':MAC.lower().replace(':',' ')}[plan],
                    name='Android '+plan,request_id='android-mac-'+plan)
                if plan!='trial':data.update(action='activate',m3u_url=SOURCE)
                if plan=='monthly_alias':data.update(days=30,category='monthly')
                status,body,_=self.post('/api/admin/'+path,data,admin)
                self.assertEqual(status,200,body)
                status,found,_=self.get('/api/device/bootstrap?mac='+quote(MAC),
                                      {'Authorization':'Bearer '+device['token']})
                self.assertEqual(status,200,found)
                self.assertEqual(found['code'],device['code'])
                self.assertEqual(found['status'],'active')
                self.assertEqual(bool(found['playlists']),plan!='trial')
                with server.connect() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
                    db.execute('DELETE FROM devices WHERE code=?',(device['code'],))

    def test_portal_search_renew_and_replace_use_the_same_device(self):
        d=self.authorized_alias()
        admin=self.admin()
        self.assertEqual(self.post('/api/admin/monthly',dict(action='activate',code=MAC,
            name='Android fixture',request_id='activate-android-mac-06',m3u_url=SOURCE),admin)[0],200)
        status,rows,_=self.get('/api/admin/devices',{'Cookie':admin})
        self.assertEqual(status,200)
        self.assertEqual([(row['code'],row['mac']) for row in rows if row.get('native_mac')==MAC],
                         [(d['code'],MAC)])
        before=self.get('/api/device/bootstrap?mac='+quote(MAC),{'Authorization':'Bearer '+d['token']})[1]
        action_path='/api/admin/devices/'+quote(' '+MAC.lower().replace(':','-')+' ')+'/actions'
        status,result,_=self.post(action_path,dict(action='renew',plan='monthly',
            request_id='renew-android-mac-06',reason='Renovação de teste',m3u_url=SOURCE),admin)
        self.assertEqual(status,200,result)
        after=self.get('/api/device/bootstrap?mac='+quote(MAC),{'Authorization':'Bearer '+d['token']})[1]
        self.assertGreater(after['expires_at'],before['expires_at'])
        status,job,_=self.post('/api/admin/playlists',dict(action='refresh',code=MAC.replace(':',''),
            playlist=d['code'],url='https://example.invalid/new',apply_on_device=True),admin)
        self.assertEqual(status,202,job)
        self.assertTrue(server.CATALOG_V3.process_one())
        latest=self.get('/api/device/bootstrap?mac='+quote(MAC),{'Authorization':'Bearer '+d['token']})[1]
        self.assertEqual(latest['code'],d['code'])
        self.assertNotEqual(latest['catalog_revision'],after['catalog_revision'])

    def test_valid_unbound_android_mac_can_be_activated_directly_from_panel(self):
        status,body,_=self.post('/api/admin/update',dict(action='activate',code=MAC,
            name='Dispositivo ainda não vinculado',days=30,category='monthly',m3u_url=SOURCE),self.admin())
        self.assertEqual(status,200,body)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT native_mac FROM android_device_cloud').fetchone()[0],MAC)

    def test_first_activation_creates_one_native_mac_only_after_valid_m3u(self):
        admin=self.admin()
        data=dict(action='activate',code=MAC,name='Android',request_id='first-android-direct')
        self.assertEqual(self.post('/api/admin/monthly',data,admin)[0],400)
        with server.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],0)
        data['m3u_url']=SOURCE
        for replay in (False,True):
            status,body,_=self.post('/api/admin/monthly',data,admin)
            self.assertEqual(status,200,body)
            self.assertEqual(body['replayed'],replay)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM devices').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT native_mac FROM android_device_cloud').fetchone()[0],MAC)

    def test_first_trial_does_not_require_a_playlist(self):
        status,body,_=self.post('/api/admin/trial',dict(code=MAC,name='Teste Android',
            request_id='trial-native-mac-06'),self.admin())
        self.assertEqual(status,200,body)
        with server.connect() as db:
            row=db.execute('SELECT d.expires,a.native_mac FROM devices d JOIN android_device_cloud a ON a.device=d.code').fetchone()
            self.assertEqual(row['native_mac'],MAC)
            self.assertGreater(row['expires'],time.time())

    def test_bootstrap_requires_same_device_bearer_and_no_mac_only_recovery(self):
        authorized=self.authorized_alias()
        other=self.register()
        url='/api/device/bootstrap?mac='+quote(MAC.lower())
        self.assertEqual(self.get(url,{})[0],401)
        self.assertEqual(self.get(url,{'Authorization':'Bearer '+other['token']})[0],401)
        self.assertEqual(self.get(url,{'Authorization':'Bearer '+authorized['token']})[1]['code'],
                         authorized['code'])
        self.assertEqual(normalize_mac('06-d5-D4:bb 50:70'),MAC)


class AndroidMacPortalUiTests(unittest.TestCase):
    setUp=ui.AndroidCloudUiTests.setUp
    tearDown=ui.AndroidCloudUiTests.tearDown
    post=ui.AndroidCloudUiTests.post
    admin=ui.AndroidCloudUiTests.admin
    new_device=ui.AndroidCloudUiTests.new_device
    home=ui.AndroidCloudUiTests.home

    def test_pending_android_auto_opens_after_portal_activation_by_known_mac(self):
        d=self.new_device(self.admin(),active=False,authorize=False)
        page,url=ui.AndroidCloudUiTests.page(self,1280,720,d)
        page.add_init_script('localStorage.setItem('+repr('wv_profiles_v1:'+d['code'])+
                             ",JSON.stringify({selected:'child',profiles:[{id:'principal',name:'Principal',avatar:0},"+
                             "{id:'child',name:'Infantil',avatar:1}]}));")
        page.add_init_script("""Object.defineProperty(window,'WhoVisionNative',{configurable:true,
          get:function(){return {getDeviceMac:function(){return '06:d5:d4:bb:50:70'},
          getPlatform:function(){return 'android_tv'}}},set:function(){}})""")
        try:
            # Existing trust is persisted on the server; a MAC seen in the
            # browser alone cannot establish this mapping.
            with server.connect() as db:db.execute('INSERT INTO android_device_cloud(device,native_mac) VALUES (?,?)',(d['code'],MAC))
            page.goto(url)
            expect(page.locator('#wvAndroidEntryMac')).to_have_text('MAC: '+MAC)
            expect(page.locator('#wvAndroidPanelPairing, #pairing, #check')).to_have_count(0)
            expect(page.locator('#settingsModal')).to_be_hidden()
            expect(page.get_by_text(d['mac'],exact=False)).to_have_count(0)
            status,body,_=self.post('/api/admin/update',dict(action='activate',code=MAC,
                name='Android',days=30,category='monthly',m3u_url=SOURCE),self.admin())
            self.assertEqual(status,200,body)
            # With multiple known profiles, the shared Cinema chooser opens
            # directly after activation and keeps the saved profile focused.
            picker=page.get_by_role('dialog',name='Quem está assistindo?')
            selected=picker.get_by_role('button',name='Infantil',exact=True)
            expect(selected).to_be_focused(timeout=12000)
            page.keyboard.press('Enter')
            self.home(page)
            expect(page.locator('#profileShortcut')).to_have_attribute('aria-label','Trocar perfil: Infantil')
            expect(page.locator('#settingsModal')).to_be_hidden()
            expect(page.locator('#activation')).to_be_hidden()
        finally: page.close()

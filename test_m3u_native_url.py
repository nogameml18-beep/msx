"""The APK must not accept M3U URLs; regression for the retired bridge."""
import http.client
import json
import unittest
import server
import test_catalog_api as fixture
from test_m3u_file_upload import FILE,URL

NATIVE='/api/device/m3u-link/'
PANEL='/api/admin/catalog/file-url'

class PanelOnlyUrlTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_panel_does_not_issue_native_url_grant(self):
        _,d,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        args={'code':d['code'],'name':'Fixture','url':URL,'apply_on_device':True}
        self.assertEqual(self.post(PANEL,args)[0],401)
        st,r,_=self.post(PANEL,args,cookie)
        self.assertEqual(st,410,r)
        self.assertNotIn('grant',r)
        self.assertNotIn('secret-fixture',json.dumps(r))
        self.assertEqual(server.CATALOG_V3.playlist_rows(d['code']),[])

    def test_retired_device_routes_never_redeem_or_publish(self):
        for route in ('open','finish','status','abort'):
            with self.subTest(route=route):
                st,r,_=self.post(NATIVE+route,{'grant':'x'*43,'ticket':'x'*43,'access':'x'*43})
                self.assertEqual(st,410,r)
                self.assertNotIn('url',r)
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        try:
            c.request('POST',NATIVE+'chunk',body=FILE,headers={'Content-Type':'application/octet-stream',
                      'X-WV-Upload-Token':'x'*43,'X-WV-Native-Key':'x'*43,'X-WV-Upload-Offset':'0'})
            response=c.getresponse()
            self.assertEqual(response.status,410)
            response.read()
        finally:c.close()

    def test_original_url_can_still_be_added_from_panel(self):
        _,d,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        url='https://example.invalid/catalog'
        st,job,_=self.post('/api/admin/playlists',{'action':'add','code':d['code'],'name':'Painel','url':url},cookie)
        self.assertEqual(st,202,job)
        self.assertTrue(server.CATALOG_V3.process_one())
        row=server.CATALOG_V3.playlist_rows(d['code'])[0]
        self.assertTrue(row['ready'])
        self.assertEqual(row['id'],job['playlist'])

if __name__=='__main__':unittest.main()

"""Android presentation identity never substitutes for session proof."""
import unittest
from urllib.parse import quote

import test_android_cloud_backend as fixture


MAC='06:D5:D4:BB:50:70'


class AndroidSingleIdentityTests(unittest.TestCase):
    setUp=fixture.AndroidCloudBackendTests.setUp
    tearDown=fixture.AndroidCloudBackendTests.tearDown
    post=fixture.AndroidCloudBackendTests.post
    get=fixture.AndroidCloudBackendTests.get
    admin=fixture.AndroidCloudBackendTests.admin
    activate=fixture.AndroidCloudBackendTests.activate
    register=fixture.AndroidCloudBackendTests.register

    def test_native_identifier_does_not_issue_a_virtual_mac_or_pin(self):
        status,device,_=self.post('/api/device/register',{'native_mac':MAC.lower().replace(':','-')})
        self.assertEqual(status,200,device)
        self.assertEqual(device['mac'],MAC)
        self.assertRegex(device['code'],r'^[A-F0-9]{10}$')
        status,report,_=self.post('/api/device/status',
            {'token':device['token'],'native_mac':MAC,'entry_diagnostics':True})
        self.assertEqual(status,200,report)
        self.assertEqual(report['mac'],MAC)
        self.assertEqual(report['status'],'pending')
        self.assertNotIn('pairing_pin',report)

    def test_bootstrap_only_migrates_alias_from_the_same_authorized_record(self):
        device=self.register()
        self.activate(device,self.admin())
        other=self.register()
        url='/api/device/bootstrap?platform=android_tv&mac='+quote(MAC)+'&native_mac='+quote(MAC)+'&device_id='+device['code']
        self.assertEqual(self.get(url,{})[0],401)
        self.assertEqual(self.get(url,{'Authorization':'Bearer '+other['token']})[0],401)
        status,report,_=self.get(url,{'Authorization':'Bearer '+device['token']})
        self.assertEqual(status,200,report)
        self.assertEqual(report['mac'],MAC)
        self.assertEqual(report['code'],device['code'])
        self.assertTrue(report['native_mac_registered'])
        self.assertTrue(report['playlist_ready'])
        denied,body,_=self.post('/api/device/status',{'native_mac':MAC,'catalog':True})
        self.assertEqual(denied,401,body)

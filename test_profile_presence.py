"""Real HTTP contracts for advisory profile use across linked active devices."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import unittest
from unittest.mock import patch

import profile_cloud
import server
import test_profile_cloud as fixtures


SESSION_A='0123456789abcdef0123456789abcdef'
SESSION_B='fedcba9876543210fedcba9876543210'


class ProfilePresenceTests(unittest.TestCase):
    setup_admin=fixtures.ProfileCloudTests.setup_admin
    authorize=fixtures.ProfileCloudTests.authorize
    scope=fixtures.ProfileCloudTests.scope
    post=fixtures.ProfileCloudTests.post
    cloud_state=fixtures.ProfileCloudTests.state
    request=fixtures.ProfileCloudTests.request

    def setUp(self):
        fixtures.ProfileCloudTests.setUp(self)
        self.addCleanup(fixtures.ProfileCloudTests.tearDown,self)
        self.clock=100.0
        mock=patch.multiple(profile_cloud,_PRESENCE={},_presence_clock=lambda:self.clock)
        mock.start()
        self.addCleanup(mock.stop)
        self.admin=self.setup_admin()

    def link(self,target,source):
        result=self.post('/api/admin/clients',{'action':'cloud_link','code':target['code'],'source':source['mac']},self.admin)
        self.assertEqual(result[0],200,result[1])

    def request_presence(self,device,action,*,profile='principal',session=SESSION_A,
                         version=None,extra=None,fields=None,method='POST'):
        body={'version':version or self.scope(device),'profile':profile,'action':action,'session':session,**(fields or {})}
        conn=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        headers={'Authorization':'Bearer '+device.get('token',''),'Content-Type':'application/json',**(extra or {})}
        try:
            conn.request(method,profile_cloud.PRESENCE_PATH,body=json.dumps(body),headers=headers)
            response=conn.getresponse()
            return response.status,json.loads(response.read()),dict(response.getheaders())
        finally:
            conn.close()

    def result(self,*args,**kwargs):
        status,body,headers=self.request_presence(*args,**kwargs)
        self.assertEqual(status,200,body)
        self.assertEqual(set(body),{'in_use','conflict','active','ttl_seconds'})
        self.assertEqual(body['in_use'],body['conflict'])
        self.assertEqual(body['ttl_seconds'],100)
        self.assertIn('private',headers['Cache-Control'])
        self.assertIn('no-store',headers['Cache-Control'])
        self.assertIn('authorization',headers['Vary'].lower())
        return body

    def test_simultaneous_claims_are_advisory_across_distinct_linked_catalogue_revisions(self):
        a,b=(self.authorize(self.admin) for _ in range(2))
        self.assertNotEqual(self.scope(a),self.scope(b))
        self.link(b,a)
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims=list(pool.map(lambda device:self.result(device,'claim',profile='cinema'),[a,b]))
        self.assertEqual(sorted(row['in_use'] for row in claims),[False,True])
        self.assertTrue(all(row['active'] for row in claims))
        self.assertTrue(self.result(a,'check',profile='cinema')['in_use'])
        self.assertFalse(self.result(b,'check',profile='not-the-same')['in_use'])
        self.assertEqual(self.cloud_state(b)['records'],[])  # no cloud profile seeded
        self.assertEqual(self.cloud_state(a)['records'],[])
        for device in (a,b):
            self.assertNotIn(device['code'],json.dumps(claims))
            self.assertNotIn(device['token'],json.dumps(claims))

    def test_unlinked_devices_and_other_sessions_on_one_device_do_not_warn(self):
        a,b=(self.authorize(self.admin) for _ in range(2))
        self.result(a,'claim')
        self.assertFalse(self.result(b,'check')['in_use'])
        self.assertFalse(self.result(a,'check',session=SESSION_B)['in_use'])
        self.assertTrue(self.result(a,'claim',session=SESSION_B)['active'])
        self.assertFalse(self.result(a,'heartbeat',session=SESSION_A)['active'])
        self.assertTrue(self.result(a,'heartbeat',session=SESSION_B)['active'])

    def test_expiry_heartbeat_and_stale_release_are_safe(self):
        a,b=(self.authorize(self.admin) for _ in range(2))
        self.link(b,a)
        self.result(a,'claim')
        self.clock+=75
        self.assertTrue(self.result(a,'heartbeat')['active'])
        self.clock+=30
        self.assertTrue(self.result(b,'check')['in_use'])
        self.result(a,'claim',session=SESSION_B)
        self.result(a,'release',session=SESSION_A)
        self.assertTrue(self.result(b,'check')['in_use'])
        self.result(a,'release',session=SESSION_B)
        self.assertFalse(self.result(b,'check')['in_use'])
        self.result(a,'claim')
        self.clock+=101
        self.assertFalse(self.result(b,'check')['in_use'])
        self.assertFalse(self.result(a,'heartbeat')['active'])

    def test_current_license_catalog_origin_and_payload_are_authorized(self):
        a,b=(self.authorize(self.admin) for _ in range(2))
        self.link(b,a)
        current=self.scope(a)
        self.assertEqual(self.request_presence(dict(a,token=''),'check',version=current)[0],401)
        self.assertEqual(self.request_presence(a,'check',version=self.scope(b))[0],409)
        self.assertEqual(self.request_presence(a,'check',extra={'Origin':'https://evil.example'})[0],403)
        self.assertEqual(self.request_presence(a,'check',extra={'Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(self.request_presence(a,'check',fields={'device':b['code']})[0],400)
        self.assertEqual(self.request_presence(a,'check',session='invalid')[0],400)
        self.result(a,'claim')
        self.assertTrue(self.result(b,'check')['in_use'])
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(a['code'],))
        self.assertEqual(self.request_presence(a,'heartbeat',version=current)[0],403)
        self.assertFalse(self.result(b,'check')['in_use'])

    def test_revoked_bearer_and_revised_catalogue_stop_peer_advertising(self):
        a,b=(self.authorize(self.admin) for _ in range(2))
        self.link(b,a)
        self.result(a,'claim')
        self.assertTrue(self.result(b,'check')['in_use'])
        prior=self.scope(a)
        updated='A'*43
        with server.connect() as db:
            db.execute('UPDATE devices SET tokenhash=? WHERE code=?',(server.digest(updated),a['code']))
        self.assertFalse(self.result(b,'check')['in_use'])
        self.assertEqual(self.request_presence(a,'heartbeat',version=prior)[0],401)
        updated_device=dict(a,token=updated)
        self.assertTrue(self.result(updated_device,'claim')['active'])
        self.assertTrue(self.result(b,'check')['in_use'])
        job=server.CATALOG_V3.enqueue(a['code'],'https://example.invalid/renewed')
        self.assertTrue(server.CATALOG_V3.process_one(),job)
        self.assertNotEqual(self.scope(a),prior)
        self.assertEqual(self.request_presence(updated_device,'heartbeat',version=prior)[0],409)
        self.assertFalse(self.result(b,'check')['in_use'])


if __name__=='__main__':
    unittest.main()

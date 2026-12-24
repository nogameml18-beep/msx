"""Real HTTP tests: accounts, no-cache, catalogue identity and mutation CAS."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import io
import json
import unittest

import server
import test_catalog_api as fixture
from profile_cloud import PATH


class ProfileCloudTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def setup_admin(self):
        status,body,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        self.assertEqual(status,200,body)
        return cookie.split(';')[0]

    def authorize(self,admin=None):
        status,device,_=self.post('/api/device/register',{})
        self.assertEqual(status,200,device)
        status,body,_=self.post('/api/admin/monthly',{'action':'activate','code':device['code'],
            'name':'Cloud test','request_id':'profile-cloud-test-'+device['code'],'m3u_url':'https://example.invalid/catalog'},admin or self.setup_admin())
        self.assertEqual(status,200,body)
        return device

    def scope(self,device):
        catalog=server.CATALOG_V3
        owner=catalog.selected_owner(device['code'])
        direct=catalog.direct_source(owner)
        return direct[0] if direct else catalog.store.summary(owner)['version']

    def request(self,device,method='GET',body=None,version=None,extra=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=6)
        headers={'Authorization':'Bearer '+device.get('token',''),**(extra or {})}
        if body is not None:headers['Content-Type']='application/json'
        v=version or self.scope(device)
        try:
            conn.request(method,PATH+'?version='+v+'&_ts=19999&_n=1',
                         body=None if body is None else json.dumps(body),headers=headers)
            r=conn.getresponse()
            return r.status,json.loads(r.read()),dict(r.getheaders())
        finally:conn.close()

    def state(self,device):
        status,data,headers=self.request(device)
        self.assertEqual(status,200,data)
        self.assertIn('no-store',headers['Cache-Control'])
        self.assertIn('private',headers['Cache-Control'])
        self.assertIn('authorization',headers['Vary'].lower())
        return data

    def put(self,device,account,changes,method='PATCH'):
        return self.request(device,method,{'version':self.scope(device),'account':account,'changes':changes})[:2]

    @staticmethod
    def change(kind,value,*,profile='principal',key='',base=None,item=None):
        data={'kind':kind,'profile':profile,'key':key,'value':value,'base_updated_at':base}
        if item is not None:data['item']=item
        return data

    def test_activation_identical_m3u_requires_explicit_link_and_recovers_on_another_device(self):
        admin=self.setup_admin()
        a,b=(self.authorize(admin) for _ in range(2))
        sa=self.state(a);sb=self.state(b)
        self.assertNotEqual(sa['account'],sb['account'])
        ref={'kind':'movie','seq':1}
        status,data=self.put(a,sa['account'],[
          self.change('profile',{'name':'Cinema em família','avatar':2},profile='cinema'),
          self.change('favorite',True,profile='cinema',item=ref),
          self.change('settings',{'quality':'uhd','marathon':True},profile='cinema'),
          self.change('progress',{'position':61,'duration':120},profile='cinema',item=ref)],'PUT')
        self.assertEqual(status,200,data)
        self.assertEqual(len(data['records']),4)
        self.assertEqual(self.state(b)['records'],[])
        wrong=self.put(b,sa['account'],[])
        self.assertEqual(wrong[0],409)
        status,body,_=self.post('/api/admin/clients',{'action':'cloud_link','code':b['code'],'source':a['mac']},admin)
        self.assertEqual(status,200,body)
        joined=self.state(b)
        self.assertEqual(joined['account'],sa['account'])
        self.assertEqual({r['kind'] for r in joined['records']},{'profile','favorite','settings','progress'})
        item=next(r['item'] for r in joined['records'] if r['kind']=='progress')
        self.assertEqual((item['name'],item['version'],item['seq']),('Example film',self.scope(b),1))
        self.assertNotIn('://',json.dumps(joined))
        self.assertNotIn(a['token'],json.dumps(joined))
        status,_,_=self.post('/api/admin/clients',{'action':'cloud_unlink','code':b['code']},admin)
        self.assertEqual(status,200)
        self.assertEqual(self.state(b)['records'],[])
        self.assertEqual(len(self.state(a)['records']),4)

    def test_empty_cache_never_wins_and_timestamp_compares_atomically(self):
        d=self.authorize()
        account=self.state(d)['account']
        ref={'kind':'movie','seq':1}
        status,record=self.put(d,account,[self.change('progress',{'position':17,'duration':200},item=ref)])
        self.assertEqual(status,200,record)
        first=record['records'][0]
        def try_write(p):
            return self.put(d,account,[self.change('progress',{'position':p,'duration':200},key=first['key'],
                base=first['updated_at'],item=ref)])
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses=list(pool.map(try_write,(99,107)))
        self.assertEqual(sorted(len(result['conflicts']) for status,result in responses if status==200),[0,1])
        winner=self.state(d)['records'][0]
        status,result=self.put(d,account,[self.change('progress',{'position':0,'duration':200},item=ref)])
        self.assertEqual(status,200,result)
        self.assertEqual(len(result['conflicts']),1)
        self.assertEqual(self.put(d,account,[])[1]['records'][0],winner)
        self.assertEqual(self.put(d,account,[self.change('progress',None,key=winner['key'],
            base=winner['updated_at']-1)])[1]['records'][0],winner)
        complete=self.change('progress',{'position':199,'duration':200,'completed':True},key=winner['key'],
                             base=winner['updated_at'],item=ref)
        result=self.put(d,account,[complete])[1]
        self.assertTrue(result['records'][0]['value']['completed'])
        server.init()
        self.assertEqual(self.state(d)['records'],result['records'])

    def test_revoked_or_wrong_catalog_and_credentials_are_never_accepted(self):
        d=self.authorize()
        account=self.state(d)['account']
        self.assertEqual(self.request(dict(d,token=''))[0],401)
        self.assertEqual(self.request(d,extra={'Origin':'https://evil.example'})[0],403)
        self.assertEqual(self.request(d,version='a'*64)[0],409)
        self.assertEqual(self.put(d,account,[self.change('profile',{'name':'https://bad.example/x','avatar':1})])[0],400)
        self.assertEqual(self.put(d,account,[self.change('settings',{'PIN':'1234'})])[0],400)
        self.assertEqual(self.put(d,account,[self.change('favorite',True,item={'kind':'movie','seq':2})])[0],404)
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?',(d['code'],))
        self.assertEqual(self.request(d)[0],403)

    def test_android_recovery_rotation_retains_cloud_rows_without_retaining_bearer(self):
        from test_android_device_recovery import AndroidRecoveryTests as recovery
        d=self.authorize()
        account=self.state(d)['account']
        status,result=self.put(d,account,[
            self.change('profile',{'name':'Principal','avatar':2}),
            self.change('progress',{'position':44,'duration':90},item={'kind':'movie','seq':1})])
        self.assertEqual(status,200,result)
        status,prepared=recovery.prepare(self,d)
        self.assertEqual(status,200,prepared)
        status,restored=recovery.restore(self,prepared['recovery_code'])
        self.assertEqual(status,200,restored)
        self.assertEqual(d['code'],restored['code'])
        self.assertNotEqual(d['token'],restored['token'])
        self.assertEqual(self.request(d)[0],401)
        self.assertEqual(self.state(restored)['records'],result['records'])
        self.assertEqual(self.state(restored)['account'],account)

    def test_scope_change_and_m3u_order_do_not_reuse_sequence_number(self):
        d=self.authorize()
        account=self.state(d)['account']
        prior=self.scope(d)
        self.assertEqual(self.put(d,account,[self.change('progress',{'position':20,'duration':200},
            item={'kind':'movie','seq':1})])[0],200)
        # The same catalogue metadata survives a new M3U import; the item's
        # old sequence is now a channel. The historical cloud record follows the title.
        reordered=b'#EXTM3U\n'+b'\n'.join(fixture.M3U.splitlines()[3:5]+fixture.M3U.splitlines()[1:3])+b'\n'
        with server.CATALOG_V3.store.connect() as db:
            original=db.execute("""SELECT s.name FROM catalog_active a JOIN catalog_versions v ON v.storage_id=a.version
                JOIN metadata_scopes s ON s.id=v.scope_id WHERE a.owner=?""",(d['code'],)).fetchone()[0]
        server.CATALOG_V3.store.import_stream(d['code'],io.BytesIO(reordered),scope=original)
        self.assertEqual(self.request(d,version=prior)[0],409)
        record=self.state(d)['records'][0]
        self.assertEqual(record['item']['seq'],2)
        self.assertEqual(record['value']['position'],20)

        with server.connect() as db:
            group=db.execute("INSERT INTO client_groups(name) VALUES ('Different reseller')").lastrowid
            db.execute('UPDATE client_meta SET group_id=? WHERE code=?',(group,d['code']))
        self.assertNotEqual(self.state(d)['account'],account)
        self.assertEqual(self.state(d)['records'],[])

    def test_xtream_episode_requires_real_series_membership_and_matching_provider(self):
        admin=self.setup_admin()
        d=self.authorize(admin)
        account=self.state(d)['account']
        def select(username):
            status,job,_=self.post('/api/admin/playlists',{'action':'add','code':d['code'],
                'name':'Fixture streaming','url':'http://example.invalid/get.php?username='+username+
                    '&password=fixture-passwd&type=m3u_plus&output=mpegts'},admin)
            self.assertEqual(status,202,job)
            self.assertTrue(server.CATALOG_V3.process_one())
            self.assertEqual(self.post('/api/device/playlists/select',{'token':d['token'],
                'playlist':job['playlist']})[0],200)
            return job['playlist']
        one=select('alice')
        sample={'kind':'episode','category':'1','id':'9','series_id':'8'}
        self.assertEqual(self.put(d,account,[self.change('progress',{'position':22,'duration':120},
            item={**sample,'series_id':'3030'})])[0],404)
        status,state=self.put(d,account,[self.change('progress',{'position':22,'duration':120},item=sample)])
        self.assertEqual(status,200,state)
        card=state['records'][0]['item']
        self.assertEqual((card['series_id'],card['id'],card['season'],card['episode']),('8','9',1,1))
        for secret in ('fixture-passwd','alice','example.invalid',d['token']):
            self.assertNotIn(secret,json.dumps(state))
        select('bob')
        self.assertEqual(self.state(d)['records'],[])
        self.assertEqual(self.state(d)['account'],account)
        self.assertEqual(self.post('/api/device/playlists/select',{'token':d['token'],'playlist':one})[0],200)
        self.assertEqual(self.state(d)['records'][0]['value']['position'],22)

    def test_cloud_link_respects_password_and_reseller_boundary(self):
        admin=self.setup_admin()
        a,b=(self.authorize(admin) for _ in range(2))
        secret='An extra MAC passphrase'
        # Use the real MAC password guard for cloud linkage.
        with server.connect() as db:
            group=db.execute("INSERT INTO client_groups(name) VALUES ('Owner')").lastrowid
            other=db.execute("INSERT INTO client_groups(name) VALUES ('Unrelated')").lastrowid
            for owner,email in [(group,'owner'),(other,'other')]:
                salt='a'*32
                db.execute('INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)',
                    (owner,email+'@example.invalid',salt,server.reseller_hash('reseller-credential-test',salt)))
            db.execute('UPDATE client_meta SET group_id=? WHERE code IN (?,?)',(group,a['code'],b['code']))
        def login(name):
            return self.post('/api/admin/login',{'email':name+'@example.invalid','password':'reseller-credential-test'})[2].split(';')[0]
        owner=login('owner');outside=login('other')
        self.assertEqual(self.post('/api/admin/clients',{'action':'mac_password','code':a['code'],
            'new_mac_password':secret},owner)[0],200)
        changes={'action':'cloud_link','code':b['code'],'source':a['code']}
        self.assertEqual(self.post('/api/admin/clients',changes,admin)[0],403)
        self.assertEqual(self.post('/api/admin/clients',dict(changes,mac_password=secret),outside)[0],403)
        with server.connect() as db:
            db.execute('UPDATE client_meta SET group_id=? WHERE code=?',(other,b['code']))
        self.assertEqual(self.post('/api/admin/clients',dict(changes,mac_password=secret),admin)[0],403)

    def test_maximo_quatro_perfis_kids_preservado(self):
        device=self.authorize()
        state=self.state(device)
        account=state['account']
        # Principal implícito conta 1 dos 4: cabem mais 3.
        changes=[self.change('profile',{'name':'P'+str(i),'avatar':i,
            **({'kids':True} if i==1 else {})},profile='p'+str(i))
            for i in (1,2,3)]
        status,data=self.put(device,account,changes,'PUT')
        self.assertEqual(status,200,data)
        self.assertEqual(data['max_profiles'],4)
        self.assertEqual(data['profiles_total'],4)
        # Quinto perfil: recusado sem abortar o lote.
        status,data=self.put(device,account,[
            self.change('profile',{'name':'Extra','avatar':4},profile='p4')])
        self.assertEqual(status,200,data)
        self.assertEqual(data['rejected'][0]['reason'],'profile_limit')
        self.assertNotIn('p4',[r['profile'] for r in data['records']
                               if r['kind']=='profile'])
        # Cliente antigo edita sem kids: infantil é preservado.
        current=next(r for r in data['records'] if r['profile']=='p1')
        status,data=self.put(device,account,[
            self.change('profile',{'name':'Crianças','avatar':2},
                        profile='p1',base=current['updated_at'])])
        self.assertEqual(status,200,data)
        p1=next(r for r in data['records'] if r['profile']=='p1')
        self.assertTrue(p1['value']['kids'])
        self.assertEqual(p1['value']['name'],'Crianças')

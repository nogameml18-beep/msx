"""Admin retry uses a saved authorized source without surfacing provider material."""
import contextlib
import io
import json
import time
import unittest
from unittest.mock import patch

import server
from catalog_jobs import TemporaryCatalogError
from xtream_sync import SyncTransport
import test_catalog_api as fixture


class AdminCatalogRetryTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_legacy_import_does_not_compete_with_worker(self):
        _,device,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        jobs=server.CATALOG_V3
        with jobs.guard,patch.object(server,'download_catalog') as download:
            status,_,_=self.post('/api/admin/update',{'action':'playlist','code':device['code'],
                'url':'https://example.invalid/list'},cookie)
        self.assertEqual(status,429)
        download.assert_not_called()

    def test_saved_source_and_cooldown(self):
        _,device,_=self.post('/api/device/register',{})
        _,other,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        code=device['code']; jobs=server.CATALOG_V3
        route='/api/admin/playlists'
        url='https://example.invalid/list?username=private-user&password=private-password&token=private-token'
        attempts=[]

        @contextlib.contextmanager
        def limited(source):
            attempts.append(source)
            if len(attempts)==1:raise TemporaryCatalogError('Provider secret: '+source,429,70)
            yield io.BytesIO(fixture.M3U)

        with patch.object(jobs,'opener',limited):
            status,job,_=self.post(route,{'action':'add','code':code,'name':'Reserva','url':url},cookie)
            self.assertEqual(status,202,job)
            self.assertTrue(jobs.process_one())
            status,rows,_=self.post(route,{'action':'list','code':code},cookie)
            self.assertEqual(status,200,rows)
            self.assertTrue(rows[0]['failure_reason'].startswith('Provedor limitou acesso (HTTP 429)'),rows[0])
            self.assertIn('etapa:',rows[0]['failure_reason'])
            self.assertGreater(rows[0]['retry_after_seconds'],50)
            for secret in ('private-user','private-password','private-token','example.invalid'):
                self.assertNotIn(secret,json.dumps(rows))
            retry={'action':'retry','code':code,'playlist':job['playlist'],'job':job['id']}
            self.assertEqual(self.post(route,retry)[0],401)
            self.assertEqual(self.post(route,dict(retry,code=other['code']),cookie)[0],400)
            self.assertEqual(self.post(route,retry,cookie)[0],429)
            self.assertEqual(attempts,[url])
            with jobs.store.connect() as db:
                db.execute('DELETE FROM catalog_import_retry WHERE job=?',(job['id'],))
                db.execute('UPDATE catalog_panel_retry SET not_before=? WHERE job=?',(int(time.time())-1,job['id']))
                db.execute("INSERT INTO catalog_host_cooldown VALUES (?,?)",(SyncTransport._scope(url),time.time()+60))
            self.assertEqual(self.post(route,retry,cookie)[0],429)  # same host, separate persisted cooldown
            with jobs.store.connect() as db:db.execute('DELETE FROM catalog_host_cooldown')
            status,resumed,_=self.post(route,retry,cookie)
            self.assertEqual(status,202,resumed)
            self.assertNotEqual(resumed['id'],job['id'])
            self.assertEqual(self.post(route,retry,cookie)[0],400)
            self.assertTrue(jobs.process_one())
            self.assertEqual(attempts,[url,url])
            self.assertEqual(jobs.status(job['playlist'],resumed['id'])['state'],'ready')

    def test_paid_activation_retry_keeps_atomic_validation_and_no_early_license(self):
        _,device,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        code=device['code']; jobs=server.CATALOG_V3
        status,result,_=self.post('/api/admin/monthly',{'action':'activate','code':code,
            'server_first':True,'request_id':'admin-retry-activation-1',
            'm3u_url':'https://example.invalid/catalog'},cookie)
        self.assertEqual(status,202,result)
        old=result['catalog_sync']
        @contextlib.contextmanager
        def bad_stream(_):
            yield io.BytesIO(b'bad')
        with patch.object(jobs,'opener',bad_stream):self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.status(code,old['id'])['state'],'failed')
        with server.connect() as db:self.assertFalse(db.execute('SELECT 1 FROM monthly_operations').fetchone())
        status,new,_=self.post('/api/admin/playlists',{'action':'retry','code':code,'playlist':code,'job':old['id']},cookie)
        self.assertEqual(status,202,new)
        with server.connect() as db:self.assertFalse(db.execute('SELECT 1 FROM monthly_operations').fetchone())
        self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.status(code,new['id'])['state'],'ready')
        with server.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM monthly_operations').fetchone()[0],1)

    def test_retry_xtream_refresh_uses_owned_revision_without_switching_to_m3u(self):
        _,device,_=self.post('/api/device/register',{})
        _,_,cookie=self.post('/api/admin/login',{'email':'admin@example.invalid','password':server.PASSWORD})
        cookie=cookie.split(';')[0]
        code=device['code']; jobs=server.CATALOG_V3
        jobs.complete_xtream=True
        route='/api/admin/playlists'
        from test_xtream_sync import Fixture
        from xtream_sync import queued_refresh_source
        provider=Fixture()
        jobs.opener=jobs.direct.opener=provider.open
        initial=jobs.enqueue(code,queued_refresh_source(provider.source))
        self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.status(code,initial['id'])['state'],'ready')
        revision=jobs.direct_source(code)[0]
        job=jobs.enqueue_xtream_sync(code,code,revision)
        with patch.object(jobs.xtream_preparer,'prepare',side_effect=TimeoutError('private upstream detail')):
            self.assertTrue(jobs.process_one())
        status,rows,_=self.post(route,{'action':'list','code':code},cookie)
        self.assertEqual(status,200)
        self.assertEqual(rows[0]['retry_job_id'],job['id'])
        self.assertTrue(rows[0]['ready'])
        self.assertNotIn('private',json.dumps(rows))
        status,retried,_=self.post(route,{'action':'retry','code':code,'playlist':code,'job':job['id']},cookie)
        self.assertEqual(status,202,retried)
        with jobs.store.connect() as db:
            row=db.execute('SELECT source FROM import_jobs WHERE id=?',(retried['id'],)).fetchone()
        command=json.loads(jobs.vault.open(row[0],'job:'+code+':'+retried['id']))
        self.assertEqual((command['type'],command['revision']),('xtream-refresh',revision))
        self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.status(code,retried['id'])['state'],'ready')

"""Contract tests for complete prepared Xtream catalog revisions."""
import contextlib
import io
import json
import unittest
from urllib.parse import parse_qs, urlsplit

from xtream_direct import XtreamDirect
from xtream_sync import CatalogSyncError, ProviderCatalogHTTP, XtreamPreparer


class Fixture:
    def __init__(self):
        self.source={'base':'http://example.invalid','auth':{'username':'fixture','password':'secret'},'output':'m3u8'}
        self.calls=[]
        self.clock=10
        self.slept=[]
        self.answers={}
        self.adapter=XtreamDirect(self.open)
        self.preparer=XtreamPreparer(clock=lambda:self.clock,sleep=self.wait)
        for cat,items,key in [('get_live_categories','get_live_streams','stream_id'),
                              ('get_vod_categories','get_vod_streams','stream_id'),
                              ('get_series_categories','get_series','series_id')]:
            self.answers[(cat,'')]=[{'category_id':'1','category_name':'One','stream_count':2},
                                     {'category_id':'2','category_name':'Two','stream_count':1}]
            rows=[{key:i,'category_id':'1' if i<3 else '2','name':'Title '+str(i)} for i in (1,2,3)]
            self.answers[(items,'')]=rows
            self.answers[(items,'1')]=rows[:2];self.answers[(items,'2')]=rows[2:]
        self.answers[('','')]={'user_info':{'auth':1,'status':'Active'}}

    def wait(self,delay):
        self.slept.append(delay);self.clock+=delay

    @contextlib.contextmanager
    def open(self,url):
        params=parse_qs(urlsplit(url).query)
        key=(params.get('action',[''])[0],params.get('category_id',[''])[0])
        self.calls.append(key)
        value=self.answers[key]
        if isinstance(value,Exception):raise value
        yield io.BytesIO(json.dumps(value).encode())

    def run(self,**options):
        return self.preparer.prepare(self.adapter,self.source,**options)


class XtreamSyncTests(unittest.TestCase):
    def test_verified_bulk_covers_all_kinds_without_reclassifying_live(self):
        f=Fixture()
        f.answers[('get_live_streams','')][0]['name']='Filmes e Séries'
        progress=[]
        prepared=f.run(progress=progress.append)
        self.assertEqual(prepared.counts,{'live':3,'movie':3,'series':3})
        self.assertEqual(prepared.category_counts['live'],{'1':2,'2':1})
        self.assertEqual(len(f.calls),7)
        self.assertEqual(progress[-1],9)

    def test_inconsistent_or_unadvertised_bulk_uses_scoped_authoritative_rows(self):
        f=Fixture()
        f.answers[('get_live_streams','')].pop()
        f.answers[('get_series_categories','')][0].pop('stream_count')
        prepared=f.run()
        self.assertEqual(prepared.counts,{'live':3,'movie':3,'series':3})
        self.assertIn(('get_live_streams','2'),f.calls)
        self.assertIn(('get_series','1'),f.calls)

    def test_known_partial_response_is_never_published(self):
        f=Fixture()
        f.answers[('get_vod_streams','')].pop()
        f.answers[('get_vod_streams','2')]=[]
        with self.assertRaises(CatalogSyncError) as failure:f.run()
        self.assertEqual(failure.exception.code,'incomplete')

    def test_rate_limit_blocks_fallback_and_immediate_retry(self):
        f=Fixture()
        f.answers[('get_live_streams','')]=ProviderCatalogHTTP(429,'12')
        with self.assertRaises(CatalogSyncError) as first:f.run()
        self.assertEqual((first.exception.code,first.exception.retry_after),('rate_limited',12))
        before=list(f.calls)
        with self.assertRaises(CatalogSyncError) as limited:f.run()
        self.assertGreaterEqual(limited.exception.retry_after,11)
        self.assertEqual(f.calls,before)

    def test_short_bulk_cooldown_is_observed_before_scoped_fallback(self):
        f=Fixture()
        f.answers[('get_live_streams','')]=ProviderCatalogHTTP(429,'2')
        self.assertEqual(f.run().counts['live'],3)
        self.assertIn(2,f.slept)
        self.assertIn(('get_live_streams','1'),f.calls)
        self.assertEqual(f.calls.count(('get_live_streams','')),1)

    def test_limit_fails_atomically_rather_than_slicing(self):
        f=Fixture()
        with self.assertRaises(CatalogSyncError) as failure:f.run(max_items=2)
        self.assertEqual(failure.exception.code,'capacity')

    def test_snapshot_is_selected_by_published_revision_and_serves_direct_pages(self):
        import sqlite3
        from xtream_sync import lookup_live_window, lookup_snapshot, lookup_summary, migrate_snapshot, save_snapshot
        f=Fixture()
        staged=f.run()
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE direct_playlists(owner,revision,source)')
            migrate_snapshot(db)
            @contextlib.contextmanager
            def connect():
                with db:yield db
            self.assertIsNone(lookup_snapshot(connect,'a','r1','get_live_streams',{}))
            save_snapshot(db,'a','r1',staged)
            db.commit()
            self.assertIsNone(lookup_snapshot(connect,'a','r1','get_live_streams',{}))
            db.execute("INSERT INTO direct_playlists VALUES ('a','r1','protected')")
            db.commit()
            clean_calls=list(f.calls)
            f.adapter.snapshot_lookup=lambda owner,rev,action,params:lookup_snapshot(connect,owner,rev,action,params)
            result=f.adapter.page('a','r1',f.source,'live','2')
            self.assertEqual([row['id'] for row in result['items']],['3'])
            f.adapter.snapshot_live_page=lambda owner,rev,category,offset,limit:lookup_live_window(connect,owner,rev,category,offset,limit)
            result=f.adapter.page('a','r1',f.source,'live','1',offset=1,limit=1)
            self.assertEqual(([row['id'] for row in result['items']],result['count'],result['next']),(['2'],2,None))
            self.assertEqual(lookup_summary(connect,'a','r1')['digest'],staged.digest)
            with self.assertRaises(CatalogSyncError):
                lookup_snapshot(connect,'a','r1','get_live_streams',{'category_id':'999'})
            self.assertEqual(f.calls,clean_calls)
            self.assertIsNone(lookup_snapshot(connect,'a','r0','get_live_streams',{}))
            self.assertIsNone(lookup_snapshot(connect,'b','r1','get_live_streams',{}))
            self.assertIsNone(lookup_snapshot(connect,'a','r1','get_series_info',{'series_id':'3'}))
            db.execute("DELETE FROM direct_playlists WHERE owner='a'")
            for table in ('xtream_sync_meta','xtream_sync_pages','xtream_sync_live_categories','xtream_sync_live_chunks'):
                self.assertEqual(db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)


    def test_unsupported_bulk_falls_back_without_reusing_another_source(self):
        f=Fixture()
        f.answers[('get_live_streams','')]=ProviderCatalogHTTP(404)
        self.assertEqual(f.run().counts['live'],3)
        self.assertIn(('get_live_streams','1'),f.calls)
        self.assertIn(('get_live_streams','2'),f.calls)

    def test_empty_group_list_with_unclassified_rows_is_not_complete(self):
        f=Fixture()
        f.answers[('get_live_categories','')]=[]
        with self.assertRaises(CatalogSyncError) as invalid:f.run()
        self.assertEqual(invalid.exception.code,'incomplete')

    def test_explicitly_verified_empty_catalog_reports_no_invented_items(self):
        f=Fixture()
        for categories,items,_ in xt_kind_values():
            f.answers[(categories,'')]=[]
            f.answers[(items,'')]=[]
        ready=f.run()
        self.assertEqual(ready.counts,{'live':0,'movie':0,'series':0})
        self.assertTrue(ready.empty_verified)

    def test_native_metadata_keeps_original_movie_codec_and_dimensions(self):
        from xtream_sync import install_validated
        f=Fixture()
        f.answers[('get_vod_streams','')][0].update(container_extension='mkv', info={
            'video':{'codec_name':'hevc','height':2160,'width':3840},'audio':{'codec_name':'eac3'}})
        staged=f.run()
        self.assertTrue(install_validated(f.adapter,'D','R',f.source,staged))
        old=list(f.calls)
        item=f.adapter.resolve_item('D','R',f.source,'movie','1','1',media_meta=True)
        self.assertEqual((item['_native_hints']['height'],item['_native_hints']['width']),(2160,3840))
        self.assertIn('hevc',item['_native_hints']['labels'])
        self.assertIn('eac3',item['_native_hints']['labels'])
        self.assertEqual(item['_native_hints']['extension'],'mkv')
        self.assertEqual(f.calls,old)

    def test_refresh_reference_round_trips_same_trusted_source(self):
        from xtream_direct import source_from_m3u
        from xtream_sync import queued_refresh_source
        f=Fixture()
        self.assertEqual(source_from_m3u(queued_refresh_source(f.source)),f.source)


def xt_kind_values():
    from xtream_direct import KINDS
    return KINDS.values()


class CatalogTransportTests(unittest.TestCase):
    def test_same_origin_redirect_pins_each_hop_and_reports_final_source(self):
        from unittest.mock import MagicMock, patch
        from catalog_jobs import open_catalog
        origin=MagicMock()
        origin.getresponse.return_value.status=302
        origin.getresponse.return_value.getheader.return_value='/snapshot/list.m3u?ticket=one'
        cdn=MagicMock()
        cdn.getresponse.return_value.status=200
        cdn.getresponse.return_value.getheader.return_value='identity'
        with patch('catalog_jobs.socket.getaddrinfo',side_effect=[
            [(None,None,None,None,('198.50.100.1',8443))],
            [(None,None,None,None,('198.50.100.2',8443))]]), \
            patch('catalog_jobs.http.client.HTTPSConnection',side_effect=[origin,cdn]):
            with open_catalog('https://example.invalid:8443/snapshot?private=off',follow_m3u_redirects=True) as stream:
                self.assertEqual(stream.source_url,'https://example.invalid:8443/snapshot/list.m3u?ticket=one')
                self.assertEqual(cdn.request.call_args.args[1],'/snapshot/list.m3u?ticket=one')

    def test_same_origin_redirect_revalidates_private_dns_without_dial(self):
        from unittest.mock import MagicMock, patch
        from catalog_jobs import open_catalog
        origin=MagicMock()
        origin.getresponse.return_value.status=302
        origin.getresponse.return_value.getheader.return_value='/redirected.m3u'
        with patch('catalog_jobs.socket.getaddrinfo',side_effect=[
            [(None,None,None,None,('198.50.100.1',80))],
            [(None,None,None,None,('127.0.0.1',80))]]), \
            patch('catalog_jobs.http.client.HTTPConnection',return_value=origin) as request:
            with self.assertRaises(ValueError):
                with open_catalog('http://example.invalid/snapshot',follow_m3u_redirects=True):
                    self.fail('private origin admitted')
            self.assertEqual(request.call_count,1)

    def test_cross_authority_redirect_is_rejected_before_resolving_hostname(self):
        from unittest.mock import MagicMock, patch
        from catalog_jobs import open_catalog
        origin=MagicMock()
        origin.getresponse.return_value.status=302
        origin.getresponse.return_value.getheader.return_value='http://cdn.example.invalid/list.m3u'
        with patch('catalog_jobs.socket.getaddrinfo',return_value=[
            (None,None,None,None,('198.50.100.1',80))]) as dns, \
            patch('catalog_jobs.http.client.HTTPConnection',return_value=origin):
            with self.assertRaises(ValueError):
                with open_catalog('http://example.invalid/snapshot',follow_m3u_redirects=True):
                    self.fail('alternate origin admitted')
            self.assertEqual(dns.call_count,1)

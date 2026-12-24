"""Bounded live native pipeline; no raw list or complete spool on the server."""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from catalog_file_import import Uploads
class LivePipelineTests(unittest.TestCase):
    def test_reader_starts_before_finish_and_no_spool(self):
        manager=Uploads();first=threading.Event();received=[]
        with tempfile.TemporaryDirectory() as directory:
            def consume(stream):
                received.append(stream.read(8));first.set()
                received.append(stream.read())
                return {'count':1,'playlist':'synthetic'}
            info=manager.create('sid',None,Path(directory),consume,lambda:None,unknown=True,streaming=True)
            t=info['ticket']
            manager.append(t,'sid',0,b'#EXTM3U\n')
            self.assertTrue(first.wait(2),'Reader must start before final upload')
            self.assertIsNone(manager.sessions[t]['file'])
            manager.append(t,'sid',8,b'#EXTINF:1,Demo\nhttps://example.invalid/item\n')
            n=manager.status(t,'sid')['received']
            manager.finish(t,'sid',received=n)
            deadline=time.monotonic()+5
            while manager.status(t,'sid')['state']=='importing' and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(manager.status(t,'sid')['state'],'ready')
            self.assertEqual(b''.join(received),b'#EXTM3U\n#EXTINF:1,Demo\nhttps://example.invalid/item\n')

    def test_backpressure_keeps_exact_offset_and_uses_bounded_queue(self):
        from catalog_file_import import UploadBusy,STREAM_QUEUE_BLOCKS
        manager=Uploads();release=threading.Event();entered=threading.Event()
        with tempfile.TemporaryDirectory() as directory:
            def consume(stream):
                entered.set();release.wait(5);data=stream.read()
                self.assertEqual(data,b'x'*(STREAM_QUEUE_BLOCKS+1))
                return {'count':1,'playlist':'synthetic'}
            t=manager.create('sid',None,Path(directory),consume,lambda:None,unknown=True,streaming=True)['ticket']
            for i in range(STREAM_QUEUE_BLOCKS):manager.append(t,'sid',i,b'x')
            self.assertTrue(entered.wait(2))
            with self.assertRaises(UploadBusy):manager.append(t,'sid',STREAM_QUEUE_BLOCKS,b'x')
            self.assertEqual(manager.status(t,'sid')['received'],STREAM_QUEUE_BLOCKS)
            release.set()
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                try:
                    manager.append(t,'sid',STREAM_QUEUE_BLOCKS,b'x');break
                except UploadBusy:time.sleep(.01)
            manager.finish(t,'sid',received=STREAM_QUEUE_BLOCKS+1)
            deadline=time.monotonic()+3
            while manager.status(t,'sid')['state']=='importing' and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(manager.status(t,'sid')['state'],'ready')

    def test_aborted_stream_never_completes(self):
        manager=Uploads();started=threading.Event();finished=threading.Event();published=[]
        with tempfile.TemporaryDirectory() as directory:
            def consume(stream):
                started.set()
                try:stream.read();published.append(True);return {'count':1,'playlist':'not-allowed'}
                finally:finished.set()
            t=manager.create('sid',None,Path(directory),consume,lambda:None,unknown=True,streaming=True)['ticket']
            manager.append(t,'sid',0,b'#EXTM3U\n')
            self.assertTrue(started.wait(2))
            manager.abort(t,'sid')
            self.assertTrue(finished.wait(2));self.assertEqual(published,[])
            with self.assertRaises(PermissionError):manager.status(t,'sid')

    def test_catalog_play_revision_http(self):
        # This focused CI suite also exercises the actual HTTP regression
        # from the larger catalogue suite without running unrelated cases.
        from test_catalog_api import ApiTests
        case=ApiTests('test_changed_m3u_revision_is_not_a_missing_title_or_a_reused_seq')
        result=unittest.TestResult();case.run(result)
        self.assertTrue(result.wasSuccessful(),str(result.errors+result.failures))

    def test_native_alias_and_relay_http_regressions(self):
        from test_login_alias_cliente import LoginAliasTests
        from test_tv_https_relay import TvHttpsRelayTests
        from test_movie_details import MovieDetailsHttpTests
        from test_movie_favorites import MovieFavoriteTests
        from test_parental_protection_integration import ParentalProtectionIntegrationTests
        for case in (
            LoginAliasTests('test_bound_alias_reuses_authorized_catalog_without_upstream_probe'),
            LoginAliasTests('test_alias_login_both_modes_and_lifecycle'),
            LoginAliasTests('test_reserved_local_alias_never_leaks_failed_credentials_to_provider'),
            LoginAliasTests('test_panel_activated_main_alias_reconnects_without_import'),
            LoginAliasTests('test_panel_list_rejects_unrelated_login_without_provider_probe'),
            LoginAliasTests('test_panel_source_change_during_auth_does_not_rotate_session'),
            LoginAliasTests('test_panel_reconnection_reissues_session_without_reimport_or_new_client'),
            LoginAliasTests('test_installation_proof_automatic_reopen_without_panel_or_import'),
            LoginAliasTests('test_existing_bearer_can_enroll_installation_but_wrong_mac_cannot'),
            LoginAliasTests('test_activation_check_every_five_seconds_is_read_only_and_rechecks_binding'),
            LoginAliasTests('test_native_status_reports_installed_version_before_catalog_ready'),
            LoginAliasTests('test_authenticated_startup_refreshes_stale_selected_catalog_once_in_background'),
            TvHttpsRelayTests('test_extensionless_ts_and_hls_relay_with_relative_redirects'),
            TvHttpsRelayTests('test_unexpected_ts_transport_failure_logs_only_safe_stage_and_class'),
            TvHttpsRelayTests('test_authorized_main_and_sub_tokens_relay_same_index_but_blocked_sub_is_refused'),
            MovieDetailsHttpTests('test_inline_legacy_movie_details_checked_by_token_and_revision'),
            MovieDetailsHttpTests('test_indexed_movies_related_are_authorized_only_and_return_playable_refs'),
            MovieFavoriteTests('test_m3u_favorites_tombstones_are_scoped_to_device_profile_and_revision'),
            MovieFavoriteTests('test_invalid_items_adult_and_revoked_access_do_not_expose_or_change_favorites'),
            ParentalProtectionIntegrationTests('test_pin_protects_all_kinds_and_cannot_be_bypassed_by_client_flags'),
        ):
            result=unittest.TestResult();case.run(result)
            self.assertTrue(result.wasSuccessful(),str(result.errors+result.failures))

    def test_home_seed_and_curated_ranking_http_regressions(self):
        from test_premium_home_backend import PremiumHomeHttpTests
        from test_home_snapshot import HomeSnapshotTest
        for case in (
            HomeSnapshotTest('test_initial_slice_is_transient_and_full_result_replaces_it'),
            PremiumHomeHttpTests('test_cold_m3u_home_serves_authorized_seed_while_full_ranking_is_busy'),
            PremiumHomeHttpTests('test_home_real_image_shelves_no_tmdb_or_live'),
        ):
            result=unittest.TestResult();case.run(result)
            self.assertTrue(result.wasSuccessful(),str(result.errors+result.failures))

    def test_authorization_predicate_is_not_quoted_inside_sql(self):
        import ast
        for filename in ('server.py','movie_favorites.py'):
            tree=ast.parse(Path(filename).read_text())
            quoted=[node.lineno for node in ast.walk(tree) if isinstance(node,ast.Constant)
                    and isinstance(node.value,str) and 'sub_devices.TOKEN_MATCH' in node.value]
            self.assertFalse(quoted,(filename,quoted))

if __name__=='__main__':unittest.main()

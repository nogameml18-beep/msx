import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler, Request
from unittest.mock import patch
import server

MANIFEST = dict(versionCode=11, versionName="1.1.1",
                apkUrl="https://github.com/nogameml18-beep/msx/releases/download/android-v1.1.1-b11/WhoVision-AndroidTV-stable.apk",
                sha256="a"*64, publishedAt="2026-12-20T17:00:00Z", notes="Ajustes de reprodução")


class AndroidOtaTests(unittest.TestCase):
    def test_manual_override_always_wins_including_rollback(self):
        import android_ota as ota
        with patch.dict(ota.os.environ, {"ANDROID_OTA_MANIFEST_URL": ota.DEFAULT_MANIFEST,
                        "ANDROID_LATEST_VERSION_CODE":"10", "ANDROID_LATEST_VERSION_NAME":"1.1.0",
                        "ANDROID_LATEST_APK_URL":"https://cdn.example.com/release.apk",
                        "ANDROID_LATEST_SHA256":"b"*64}, clear=True), patch.object(ota.CACHE, "get") as fetch:
            info=server.android_version(10)
            self.assertFalse(info["updateAvailable"])
            self.assertEqual((info["latestVersionCode"],info["sha256"]),(10,"b"*64))
            fetch.assert_not_called()

    def test_cached_manifest_comparison_retry_and_safe_fallback(self):
        import android_ota as ota
        t=[0]
        cache=ota.ManifestCache(clock=lambda:t[0])
        env={"ANDROID_OTA_MANIFEST_URL":ota.DEFAULT_MANIFEST}
        with patch.object(ota,"CACHE",cache), patch.dict(ota.os.environ,env,clear=True),                 patch.object(ota,"fetch_manifest",side_effect=[MANIFEST,TimeoutError()]) as fetch:
            info=server.android_version(10)
            self.assertTrue(info["updateAvailable"])
            self.assertEqual((info["latestVersionCode"],info["latestVersionName"],info["sha256"],info["notes"]),
                             (11,"1.1.1","a"*64,MANIFEST["notes"]))
            self.assertFalse(server.android_version(11)["updateAvailable"])
            self.assertFalse(server.android_version(12)["updateAvailable"])
            self.assertEqual(fetch.call_count,1)
            t[0]=301
            # A failed refresh must not advertise a potentially withdrawn release.
            self.assertFalse(server.android_version(10)["updateAvailable"])
            self.assertFalse(server.android_version(10)["available"])
            self.assertEqual(fetch.call_count,2)

    def test_manifest_rejects_untrusted_origin_unpinned_apk_and_bad_hash(self):
        import android_ota as ota
        self.assertFalse(ota.manifest_url_allowed("https://127.0.0.1/latest-android.json"))
        self.assertFalse(ota.manifest_url_allowed("https://github.com/another/repo/releases/latest/download/latest-android.json"))
        self.assertIsNone(ota.normalize_manifest(dict(MANIFEST,sha256="missing")))
        self.assertIsNone(ota.normalize_manifest(dict(MANIFEST,apkUrl="https://example.com/update.apk")))
        self.assertIsNotNone(ota.normalize_manifest(MANIFEST))

    def test_real_release_asset_redirect_path_and_historical_names_are_allowed(self):
        import android_ota as ota

        req = Request(ota.DEFAULT_MANIFEST)
        redirect = ota.ReleaseRedirect()
        for host, prefix in (
                ('release-assets.githubusercontent.com', 'github-production-release-asset'),
                ('objects.githubusercontent.com', 'github-production-release-asset-2e65be')):
            target = f'https://{host}/{prefix}/1485209197/cf75f95a-2928-4d86-8431-388a27444222?sig=fixture'
            with self.subTest(host=host, prefix=prefix):
                next_req = redirect.redirect_request(req, None, 302, 'Found', {}, target)
                self.assertEqual(next_req.full_url, target)
        for denied in (
                'https://release-assets.githubusercontent.com/github-production-release-assets/1485209197/cf75f95a-2928-4d86-8431-388a27444222',
                'https://release-assets.githubusercontent.com/github-production-release-asset/7/cf75f95a-2928-4d86-8431-388a27444222',
                'https://release-assets.githubusercontent.com/github-production-release-asset-other/path',
                'https://outside.example/github-production-release-asset/123/asset-id',
                'http://release-assets.githubusercontent.com/github-production-release-asset/123/asset-id',
                'https://release-assets.githubusercontent.com:444/github-production-release-asset/123/asset-id'):
            with self.subTest(denied=denied), self.assertRaises(URLError):
                redirect.redirect_request(req, None, 302, 'Found', {}, denied)

    def test_api_compares_the_query_without_removing_legacy_representation(self):
        import android_ota as ota
        with patch.object(ota.CACHE,"get",return_value=ota.normalize_manifest(MANIFEST)),                 patch.dict(ota.os.environ,{},clear=True), patch.object(server,"PUBLIC_ORIGINS",()),                 ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as http:
            worker=threading.Thread(target=http.serve_forever,args=(.01,),daemon=True);worker.start()
            try:
                endpoint=f"http://127.0.0.1:{http.server_port}/api/android/version"
                opener=build_opener(ProxyHandler({}))
                with opener.open(endpoint+"?versionCode=10",timeout=3) as r:
                    self.assertEqual(r.headers["Cache-Control"],"no-store")
                    self.assertTrue(json.load(r)["updateAvailable"])
                with opener.open(endpoint,timeout=3) as r:
                    legacy=json.load(r)
                    self.assertEqual(legacy["versionCode"],0)
                    self.assertNotIn("updateAvailable",legacy)
            finally:
                http.shutdown();worker.join()


if __name__=="__main__":
    unittest.main()

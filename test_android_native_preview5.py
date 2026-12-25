"""Prepare independent OTA metadata; no live service or network calls."""
import unittest
from unittest.mock import patch
import android_ota

OLD = "online.whovision.tv.nativepreview4"
NEW = "online.whovision.tv.nativepreview5"
OLD_URL = "https://github.com/nogameml18-beep/msx/releases/download/native-preview-v2.0.18-b31/WhoVision-Native-preview.apk"
NEW_URL = "https://github.com/nogameml18-beep/msx/releases/download/native-preview5-v2.0.19-b32/WhoVision-Native-preview5.apk"

def config(prefix, code, name, url, sha):
    return {prefix + "_OTA_ENABLED": "1", prefix + "_VERSION_CODE": str(code),
            prefix + "_VERSION_NAME": name, prefix + "_APK_URL": url,
            prefix + "_SHA256": sha, prefix + "_CHANGELOG": "isolado"}

OLD_CONFIG = config("ANDROID_NATIVE_PREVIEW", 31, "2.0.18", OLD_URL, "a"*64)
NEW_CONFIG = config("ANDROID_NATIVE_PREVIEW5", 32, "2.0.19", NEW_URL, "b"*64)

class Preview5OtaTest(unittest.TestCase):
    def test_new_channel_disabled_by_old_config(self):
        with patch.dict("os.environ", OLD_CONFIG, clear=True):
            new = android_ota.native_version(NEW, 0)
            self.assertEqual(new["packageName"], NEW)
            self.assertFalse(new["available"])
            self.assertFalse(new["updateAvailable"])
            self.assertTrue(android_ota.native_version(OLD, 30)["updateAvailable"])

    def test_two_channels_independent(self):
        with patch.dict("os.environ", {**OLD_CONFIG, **NEW_CONFIG}, clear=True):
            self.assertEqual(android_ota.native_version(OLD, 30)["apkUrl"], OLD_URL)
            new = android_ota.native_version(NEW, 31)
            self.assertEqual(new["apkUrl"], NEW_URL)
            self.assertEqual(new["sha256"], "b"*64)
            self.assertEqual(new["channel"], "native-preview")
            self.assertTrue(new["updateAvailable"])
            self.assertFalse(android_ota.native_version(NEW, 32)["updateAvailable"])

    def test_new_config_does_not_enable_old(self):
        with patch.dict("os.environ", NEW_CONFIG, clear=True):
            self.assertFalse(android_ota.native_version(OLD, 0)["available"])

    def test_cross_channel_urls_rejected(self):
        config = {**OLD_CONFIG, **NEW_CONFIG,
                  "ANDROID_NATIVE_PREVIEW5_APK_URL": OLD_URL,
                  "ANDROID_NATIVE_PREVIEW_APK_URL": NEW_URL}
        with patch.dict("os.environ", config, clear=True):
            self.assertFalse(android_ota.native_version(OLD, 0)["available"])
            self.assertFalse(android_ota.native_version(NEW, 0)["available"])

    def test_direct_downloads_require_correct_package(self):
        config = {**OLD_CONFIG, **NEW_CONFIG,
                  "ANDROID_NATIVE_PREVIEW5_APK_URL": "https://tv.whovision.online/downloads/native/WhoVision-Native-preview.apk",
                  "ANDROID_NATIVE_PREVIEW_APK_URL": "https://tv.whovision.online/downloads/native/WhoVision-Native-preview5.apk"}
        with patch.dict("os.environ", config, clear=True):
            self.assertFalse(android_ota.native_version(OLD, 0)["available"])
            self.assertFalse(android_ota.native_version(NEW, 0)["available"])

    def test_new_channel_missing_hash_disabled(self):
        with patch.dict("os.environ", {**NEW_CONFIG, "ANDROID_NATIVE_PREVIEW5_SHA256": ""}, clear=True):
            self.assertFalse(android_ota.native_version(NEW, 0)["available"])

    def test_stable_or_unknown_package_rejected(self):
        with patch.dict("os.environ", {**OLD_CONFIG, **NEW_CONFIG}, clear=True):
            for package in ("online.whovision.tv", "online.whovision.tv.nativepreview6"):
                with self.assertRaises(ValueError):
                    android_ota.native_version(package, 0)

if __name__ == "__main__":
    unittest.main()

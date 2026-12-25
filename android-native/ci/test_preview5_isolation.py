"""The prepared package must coexist with nativepreview4, not replace it."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class Preview5Isolation(unittest.TestCase):
    def test_native_build_is_new_isolated_package(self):
        gradle = (ROOT / "app/build.gradle").read_text()
        self.assertIn("applicationIdSuffix '.nativepreview5'", gradle)
        self.assertNotIn("applicationIdSuffix '.nativepreview4'", gradle)
        self.assertIn("versionCode 32", gradle)
        self.assertIn("versionName '2.0.19-native-preview'", gradle)

    def test_distribution_requires_explicit_key(self):
        gradle = (ROOT / "app/build.gradle").read_text()
        self.assertIn("WV_PREVIEW5_KEYSTORE", gradle)
        self.assertIn("WV_PREVIEW5_STORE_PASSWORD", gradle)
        self.assertNotIn("'whovision-preview'\n", gradle)
        self.assertNotIn("?: 'whovision-preview'", gradle)

    def test_package_validation_requires_new_preview(self):
        script = (ROOT / "ci/check_packages.py").read_text()
        self.assertIn("online.whovision.tv.nativepreview5", script)
        self.assertNotIn("online.whovision.tv.nativepreview4", script)

    def test_package_guard_blocks_unconfigured_new_certificate(self):
        from verify_preview_release import expected_certificate, ReleaseError
        with self.assertRaises(ReleaseError):
            expected_certificate("online.whovision.tv.nativepreview5")

if __name__ == "__main__":
    unittest.main()

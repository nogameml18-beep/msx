"""The prepared package must coexist with nativepreview4, not replace it."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class Preview5Isolation(unittest.TestCase):
    def test_native_build_is_new_isolated_package(self):
        gradle = (ROOT / "app/build.gradle").read_text()
        self.assertIn("applicationIdSuffix '.nativepreview5'", gradle)
        self.assertNotIn("applicationIdSuffix '.nativepreview4'", gradle)
        self.assertIn("versionCode 36", gradle)
        self.assertIn("versionName '2.0.23-native-preview'", gradle)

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

    def test_package_guard_pins_new_certificate_and_rejects_wrong_signer(self):
        from verify_preview_release import expected_certificate, check_signature, ReleaseError
        from test_verify_preview_release import SIGNATURE, PREVIEW_CERT
        package = "online.whovision.tv.nativepreview5"
        certificate = "04f1566246490a8a5146c606679f1cb8ea7c688473f1ccab814641ec66d923f0"
        self.assertEqual(expected_certificate(package), certificate)
        check_signature(SIGNATURE.replace(PREVIEW_CERT, certificate), package)
        with self.assertRaises(ReleaseError):
            check_signature(SIGNATURE, package)

    def test_package_guard_still_blocks_unconfigured_new_certificate(self):
        from unittest.mock import patch
        from verify_preview_release import expected_certificate, ReleaseError
        with patch("verify_preview_release.PREVIEW5_CERT", None):
            with self.assertRaises(ReleaseError):
                expected_certificate("online.whovision.tv.nativepreview5")

if __name__ == "__main__":
    unittest.main()

import unittest
import warnings
import tempfile
import zipfile
from pathlib import Path

from verify_preview_release import (
    PREVIEW_CERT, ReleaseError, check_signature, check_manifest,
    compare_payload, artifact_sha256
)

SIGNATURE = """Verified using v1 scheme (JAR signing): true
Verified using v2 scheme (APK Signature Scheme v2): true
Verified using v3 scheme (APK Signature Scheme v3): true
Number of signers: 1
Signer #1 certificate SHA-256 digest: """ + PREVIEW_CERT + "\n"

MANIFEST = """<manifest xmlns:android="http://schemas.android.com/apk/res/android"
 package="online.whovision.tv.nativepreview4" android:versionCode="32"
 android:versionName="2.0.19-native-preview-debug"><uses-sdk android:minSdkVersion="22"
 android:targetSdkVersion="36"/></manifest>"""


class PreviewReleaseTests(unittest.TestCase):
    def test_matching_signer(self):
        check_signature(SIGNATURE)

    def test_wrong_signer(self):
        with self.assertRaises(ReleaseError):
            check_signature(SIGNATURE.replace(PREVIEW_CERT, "0" * 64))

    def test_missing_v1_for_legacy_device(self):
        with self.assertRaises(ReleaseError):
            check_signature(SIGNATURE.replace("JAR signing): true", "JAR signing): false"))

    def test_multiple_signers(self):
        with self.assertRaises(ReleaseError):
            check_signature(SIGNATURE.replace("Number of signers: 1", "Number of signers: 2"))

    def test_manifest_match(self):
        check_manifest(MANIFEST, 32, "2.0.19", 31)

    def test_reject_stable_package(self):
        with self.assertRaises(ReleaseError):
            check_manifest(MANIFEST.replace(".nativepreview4", ""), 32, "2.0.19", 31)

    def test_stale_build(self):
        with self.assertRaises(ReleaseError):
            check_manifest(MANIFEST, 32, "2.0.19", 32)

    def test_wrong_version_name(self):
        with self.assertRaises(ReleaseError):
            check_manifest(MANIFEST, 32, "2.0.18", 31)

    def test_wrong_version_code(self):
        with self.assertRaises(ReleaseError):
            check_manifest(MANIFEST, 33, "2.0.19", 31)

    def test_min_sdk_for_legacy_tv(self):
        with self.assertRaises(ReleaseError):
            check_manifest(MANIFEST.replace('minSdkVersion="22"', 'minSdkVersion="26"'), 32, "2.0.19", 31)

    def test_payload_ignores_only_signature_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.apk", Path(tmp) / "b.apk"
            for path, signer in ((a, b"debug"), (b, b"permanent")):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("classes.dex", b"same")
                    z.writestr("AndroidManifest.xml", b"same")
                    z.writestr("META-INF/CERT.RSA", signer)
                    z.writestr("META-INF/services/service", b"unchanged")
            compare_payload(a, b)
            self.assertNotEqual(artifact_sha256(a), artifact_sha256(b))
            with zipfile.ZipFile(b, "w") as z:
                z.writestr("classes.dex", b"changed")
                z.writestr("AndroidManifest.xml", b"same")
                z.writestr("META-INF/CERT.RSA", b"permanent")
                z.writestr("META-INF/services/service", b"unchanged")
            with self.assertRaises(ReleaseError):
                compare_payload(a, b)

    def test_reject_duplicate_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "a.apk"
            with zipfile.ZipFile(a, "w") as z:
                z.writestr("AndroidManifest.xml", b"same")
                z.writestr("classes.dex", b"same")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    z.writestr("classes.dex", b"duplicate")
            with self.assertRaisesRegex(ReleaseError, "Duplicate ZIP entry"):
                compare_payload(a, a)

    def test_reject_non_signature_meta_inf_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.apk", Path(tmp) / "b.apk"
            for path, content in ((a, b"a"), (b, b"b")):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("classes.dex", b"same")
                    z.writestr("AndroidManifest.xml", b"same")
                    z.writestr("META-INF/services/service", content)
            with self.assertRaises(ReleaseError):
                compare_payload(a, b)


if __name__ == "__main__":
    unittest.main()

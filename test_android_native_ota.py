import unittest
from unittest.mock import patch
import android_ota

class NativePreviewOtaTest(unittest.TestCase):
    package=android_ota.NATIVE_PACKAGE
    url='https://github.com/nogameml18-beep/msx/releases/download/native-preview-v2.0.9-b22/WhoVision-Native-preview.apk'
    def configured(self, **extra):
        return dict(ANDROID_NATIVE_PREVIEW_OTA_ENABLED='1',
                    ANDROID_NATIVE_PREVIEW_VERSION_CODE='22',
                    ANDROID_NATIVE_PREVIEW_VERSION_NAME='2.0.9',
                    ANDROID_NATIVE_PREVIEW_APK_URL=self.url,
                    ANDROID_NATIVE_PREVIEW_SHA256='a'*64, **extra)
    def test_disabled_by_default_even_when_legacy_is_configured(self):
        with patch.dict('os.environ', {'ANDROID_LATEST_VERSION_CODE':'99'}, clear=True):
            self.assertFalse(android_ota.native_version(self.package,21)['available'])
    def test_only_newer_native_package_is_offered(self):
        with patch.dict('os.environ', self.configured(), clear=True):
            v=android_ota.native_version(self.package,21)
            self.assertEqual(v['channel'],'native-preview')
            self.assertTrue(v['updateAvailable'])
            self.assertFalse(android_ota.native_version(self.package,22)['updateAvailable'])
            self.assertEqual(v['sha256'],'a'*64)
            with self.assertRaises(ValueError): android_ota.native_version('online.whovision.tv',21)
    def test_missing_hash_and_wrong_asset_are_disabled(self):
        config=self.configured(); config['ANDROID_NATIVE_PREVIEW_SHA256']=''
        with patch.dict('os.environ', config,clear=True): self.assertFalse(android_ota.native_version(self.package,21)['available'])
        config=self.configured();config['ANDROID_NATIVE_PREVIEW_APK_URL']='https://example.com/app.apk'
        with patch.dict('os.environ',config,clear=True): self.assertFalse(android_ota.native_version(self.package,21)['available'])
    def test_no_cross_channel_or_downgrade(self):
        config=self.configured();config['ANDROID_NATIVE_PREVIEW_APK_URL']='https://github.com/nogameml18-beep/msx/releases/download/android-v1.1.7-b9/WhoVision-AndroidTV-stable.apk'
        with patch.dict('os.environ',config,clear=True): self.assertFalse(android_ota.native_version(self.package,21)['available'])
        with patch.dict('os.environ',self.configured(),clear=True):
            self.assertFalse(android_ota.native_version(self.package,23)['updateAvailable'])
if __name__ == '__main__': unittest.main()

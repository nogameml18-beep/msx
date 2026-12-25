#!/usr/bin/env python3
"""Check manifests decoded from actual APK/AAB artifacts, not source XML."""
import argparse
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

ANDROID = '{http://schemas.android.com/apk/res/android}'
MAIN = 'online.whovision.tv.nativeapp.NativeMainActivity'
PLAYER = 'online.whovision.tv.nativeapp.NativePlayerActivity'


def need(condition, message):
    if not condition:
        raise SystemExit(message)


def check_manifest(path, package, debug=False):
    root = ET.parse(path).getroot()
    need(root.attrib.get('package') == package, f'{path}: unexpected package')
    app = root.find('application')
    need(app is not None, f'{path}: application missing')
    need(app.get(ANDROID + 'allowBackup') == 'false', f'{path}: backup must be off')
    need(bool(app.get(ANDROID + 'banner')) and bool(app.get(ANDROID + 'icon')),
         f'{path}: TV banner/icon missing')
    if not debug:
        need(app.get(ANDROID + 'debuggable') != 'true', f'{path}: release debuggable')
    sdk = root.find('uses-sdk')
    need(sdk is not None, f'{path}: SDK declaration missing')
    need(sdk.get(ANDROID + 'minSdkVersion') == '22', f'{path}: min SDK mismatch')
    need(sdk.get(ANDROID + 'targetSdkVersion') == '36', f'{path}: target SDK mismatch')
    permissions = {e.get(ANDROID + 'name') for e in root if e.tag.startswith('uses-permission')}
    need('android.permission.INTERNET' in permissions, f'{path}: Internet missing')
    need(('android.permission.REQUEST_INSTALL_PACKAGES' in permissions) == debug, f'{path}: installer permission only for isolated sideload preview')
    for forbidden in ('android.permission.INSTALL_PACKAGES',
                      'android.permission.WRITE_EXTERNAL_STORAGE'):
        need(forbidden not in permissions, f'{path}: forbidden permission {forbidden}')
    features = {e.get(ANDROID + 'name'):e.get(ANDROID + 'required')
                for e in root.findall('uses-feature')}
    for feature in ('android.software.leanback','android.hardware.touchscreen','android.hardware.faketouch',
                    'android.hardware.screen.landscape','android.hardware.screen.portrait'):
        need(features.get(feature) == 'false', f'{path}: feature should be optional: {feature}')
    activities = {e.get(ANDROID + 'name'): e for e in app.findall('activity')}
    need(MAIN in activities and PLAYER in activities, f'{path}: native entry points missing')
    need(activities[MAIN].get(ANDROID + 'exported') == 'true', f'{path}: main not exported')
    need(activities[PLAYER].get(ANDROID + 'exported') == 'false', f'{path}: player must be private')
    categories = set()
    for filt in activities[MAIN].findall('intent-filter'):
        if any(e.get(ANDROID + 'name') == 'android.intent.action.MAIN' for e in filt.findall('action')):
            categories.update(e.get(ANDROID + 'name') for e in filt.findall('category'))
    need({'android.intent.category.LAUNCHER','android.intent.category.LEANBACK_LAUNCHER'} <= categories,
         f'{path}: phone and TV launcher declarations required')
    need(not any('capacitor' in (e.get(ANDROID + 'name') or '').lower()
                 for e in app.iter()), f'{path}: Capacitor leaked into native preview')
    print(f'{path}: verified {package}, min22/target36, launchers, permissions')


def check_archive(path, unsigned=False):
    need(Path(path).stat().st_size > 1000, f'{path}: missing or tiny artifact')
    with ZipFile(path) as z:
        names = z.namelist()
        need(any(re.search(r'(^|/)classes[0-9]*\.dex$', n) for n in names), f'{path}: DEX missing')
        need(not any('assets/public/' in n.lower() or n.lower().endswith('android-update.js')
                     for n in names), f'{path}: legacy web/updater assets packaged')
        for asset in ("hls.min.js","mpegts.min.js","hls.LICENSE","mpegts.LICENSE"):
            need(any(n.endswith("/wv-live/"+asset) or n=="assets/wv-live/"+asset for n in names),
                 f"{path}: missing local media asset {asset}")
        for abi in ("armeabi-v7a","arm64-v8a","x86","x86_64"):
            need(any(n.endswith("/lib/"+abi+"/libvlc.so") or n=="lib/"+abi+"/libvlc.so" for n in names),
                 f"{path}: VLC missing {abi}")
        if not unsigned:
            need(Path(path).stat().st_size < 100*1024*1024, f"{path}: exceeds installed preview OTA size limit")
        if unsigned:
            need(not any(re.match(r'META-INF/[^/]+\.(?:RSA|DSA|EC|SF)$', n, re.I)
                         for n in names), f'{path}: release must be unsigned')
    print(f'{path}: package content verified')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--apk', required=True)
    p.add_argument('--release-apk', required=True)
    p.add_argument('--aab', required=True)
    p.add_argument('--debug-manifest', required=True)
    p.add_argument('--release-manifest', required=True)
    p.add_argument('--bundle-manifest', required=True)
    args = p.parse_args()
    check_manifest(args.debug_manifest, 'online.whovision.tv.nativepreview5', debug=True)
    check_manifest(args.release_manifest, 'online.whovision.tv')
    check_manifest(args.bundle_manifest, 'online.whovision.tv')
    check_archive(args.apk)
    check_archive(args.release_apk, unsigned=True)
    check_archive(args.aab, unsigned=True)


if __name__ == '__main__':
    main()


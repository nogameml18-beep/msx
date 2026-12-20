'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const read = p => readFileSync(p, 'utf8');
const cfg = JSON.parse(read('capacitor.config.json'));
const manifest = read('android/app/src/main/AndroidManifest.xml');
test('opens TV playback, not the administrative root', () => {
  assert.equal(cfg.appName, 'WhoVision');
  assert.equal(cfg.appId, 'online.whovision.tv');
  assert.equal(cfg.server.url, 'https://tv.whovision.online');
  assert.equal(new URL(cfg.server.appStartPath, cfg.server.url).pathname, '/tv');
  assert.match(read('www/index.html'), /href="https:\/\/tv\.whovision\.online\/tv"/);
});
test('Android TV and regular box launchers; no touch required', () => {
  assert.match(manifest, /android\.intent\.category\.LEANBACK_LAUNCHER/);
  assert.match(manifest, /android\.intent\.category\.LAUNCHER/);
  assert.match(manifest, /android\.software\.leanback" android:required="false"/);
  assert.match(manifest, /android\.hardware\.touchscreen" android:required="false"/);
  assert.match(manifest, /android:name="\.MainActivity"[^>]*android:screenOrientation="unspecified"/);
  assert.match(manifest, /android:name="\.PlayerActivity"[^>]*android:screenOrientation="sensorLandscape"/);
  assert.equal(manifest.match(/sensorLandscape/g).length, 1);
  assert.match(manifest, /android:banner="@drawable\/wv_tv_banner"/);
  assert.match(manifest, /android\.permission\.INTERNET/);
  const png = readFileSync('android/app/src/main/res/drawable-xhdpi/wv_tv_banner.png');
  assert.equal(png.readUInt32BE(16), 320);
  assert.equal(png.readUInt32BE(20), 180);
});
test('keeps debug compatibility without forcing WebView debugging in release', () => {
  assert.equal(cfg.server.cleartext, true);
  assert.equal(cfg.android.allowMixedContent, true);
  assert.equal(cfg.android.webContentsDebuggingEnabled, undefined); // Capacitor uses the APK debuggable flag.
  assert.match(manifest, /android:usesCleartextTraffic="false"\s+tools:replace="android:usesCleartextTraffic"/);
  assert.match(read('android/app/src/debug/AndroidManifest.xml'), /android:usesCleartextTraffic="true"/);
});
test('injects only the derived MAC synchronously on the first-party main /tv document', () => {
  const plugin = read('android/app/src/main/java/online/whovision/tv/PlaybackPlugin.java');
  assert.match(plugin, /Collections\.singleton\("https:\/\/tv\.whovision\.online"\)/);
  assert.match(plugin, /Settings\.Secure\.getString\([\s\S]*Settings\.Secure\.ANDROID_ID/);
  assert.match(plugin, /JSONObject\.quote\(DeviceMac\.fromAndroidId\(androidId\)\)/);
  assert.match(plugin, /addDocumentStartJavaScript\(web,[\s\S]*window === top && location\.pathname === '\/tv'[\s\S]*getDeviceMac\(\)\{return /);
  assert.doesNotMatch(plugin, /addJavascriptInterface\(/);
});

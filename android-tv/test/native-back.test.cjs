'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const sources = 'android/app/src/main/java/online/whovision/tv/';
const read = name => readFileSync(sources + name + '.java', 'utf8');

function runBack({ url = 'https://tv.whovision.online/tv', handler, child = false } = {}) {
  const script = read('NativeBack').match(/static final String SCRIPT = """([\s\S]*?)""";/)?.[1];
  assert.ok(script);
  const events = [];
  const window = {};
  if (handler) window.WhoVisionHandleBack = handler;
  const result = runInNewContext(script, {
    window, top: child ? {} : window, location: new URL(url), URLSearchParams,
    KeyboardEvent: class { constructor(type, options) { Object.assign(this, { type }, options); } },
    document: { activeElement: { dispatchEvent(event) { events.push(event); } } }
  });
  return { result, events };
}

test('back returns explicit protocol values only, never closes without a valid response', () => {
  assert.equal(runBack({ handler: () => 'handled' }).result, 'handled');
  assert.equal(runBack({ handler: () => 'exit' }).result, 'exit');
  assert.equal(runBack({ handler: () => ({ result: 'exit' }) }).result, 'ignored');
  assert.equal(runBack({ handler: () => 'EXIT' }).result, 'ignored');
  assert.equal(runBack({ handler: () => { throw new Error('Broke'); } }).result, 'ignored');
  const activity = read('MainActivity');
  assert.match(activity, /getOnBackPressedDispatcher\(\)\.addCallback\(this,/);
  assert.match(activity, /evaluateJavascript\(NativeBack\.SCRIPT,/);
  assert.match(activity, /NativeBack\.isExit\(result\)[\s\S]*finish\(\)/);
  assert.doesNotMatch(activity, /\.goBack\(/);
});

test('allowed main document only and one legacy Escape without forced close', () => {
  const old = runBack();
  assert.equal(old.result, 'handled');
  assert.equal(old.events.length, 1);
  assert.equal(old.events[0].key, 'Escape');
  assert.equal(old.events[0].bubbles, true);
  const exit = () => 'exit';
  for (const url of ['http://tv.whovision.online/tv', 'https://tv.whovision.online:444/tv',
      'https://tv.whovision.online.evil.example/tv', 'https://tv.whovision.online/admin',
      'https://tv.whovision.online/tv?from=msx']) {
    assert.equal(runBack({ url, handler: exit }).result, 'ignored', url);
  }
  assert.equal(runBack({ child: true, handler: exit }).result, 'ignored');
});

test('reports actual Android TV/mobile platform and APK version without changing MAC/OTA', () => {
  const plugin = read('PlaybackPlugin');
  assert.match(plugin, /MainActivity\.isTelevision\(getContext\(\)\)/);
  assert.match(plugin, /getPlatform\(\)\{return /);
  assert.match(plugin, /getAppVersion\(\)\{return /);
  assert.match(plugin, /BuildConfig\.VERSION_CODE/);
  assert.match(plugin, /BuildConfig\.VERSION_NAME/);
  assert.match(plugin, /getDeviceMac\(\)\{return /);
  assert.match(read('MainActivity'), /getSystemService\(UiModeManager\.class\)[\s\S]+UI_MODE_TYPE_TELEVISION/);
  const manifest = readFileSync('android/app/src/main/AndroidManifest.xml', 'utf8');
  assert.match(manifest, /android:name="\.MainActivity"[^>]+android:enableOnBackInvokedCallback="true"/);
  // src/play is only a permission overlay; the activity retains this attribute.
  assert.doesNotMatch(readFileSync('android/app/src/play/AndroidManifest.xml', 'utf8'), /<activity\b/);
});

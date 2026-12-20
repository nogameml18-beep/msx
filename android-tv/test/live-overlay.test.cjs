const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const source = name => readFileSync('android/app/src/main/java/online/whovision/tv/' + name + '.java', 'utf8');
test('Android live player uses native EPG progress and returns to web channel actions', () => {
  const controls = source('PlayerControls');
  assert.match(controls, /LiveOverlayPolicy\.progress/);
  assert.match(controls, /requestLiveExit\("channels"\)/);
  assert.match(controls, /requestLiveExit\("schedule"\)/);
  assert.match(source('PlaybackPlugin'), /__wvOnNativeLiveAction/);
});
test('native live PiP is opt-in on supported Android, with no player overlay in the system window', () => {
  const activity = source('PlayerActivity');
  const manifest = readFileSync('android/app/src/main/AndroidManifest.xml', 'utf8');
  assert.match(manifest, /android:name="\.PlayerActivity"[\s\S]*?android:supportsPictureInPicture="true"/);
  assert.match(activity, /SDK_INT >= 26/);
  assert.match(activity, /FEATURE_PICTURE_IN_PICTURE/);
  assert.match(activity, /onPictureInPictureModeChanged[\s\S]*?controls\.setVisibility\(active \? View\.INVISIBLE : View\.VISIBLE\)/);
});

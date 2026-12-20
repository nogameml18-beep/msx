const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const source = name => readFileSync('android/app/src/main/java/online/whovision/tv/' + name + '.java', 'utf8');
test('Android live player uses native EPG progress and returns to web channel actions', () => {
  const controls = source('PlayerControls');
  assert.match(controls, /LiveOverlayPolicy\.progress/);
  assert.match(controls, /requestLiveExit\("channels"\)/);
  assert.match(controls, /wv_live_schedule[\s\S]*?this::showSchedule/);
  assert.match(controls, /showReadablePanel\("Programação", schedule, "Abrir guia completo"/);
  assert.match(controls, /requestLiveExit\("schedule"\)/);
  assert.match(source('PlaybackPlugin'), /__wvOnNativeLiveAction/);
});
test('native live PiP is opt-in on supported Android, with no player overlay in the system window', () => {
  const activity = source('PlayerActivity');
  const manifest = readFileSync('android/app/src/main/AndroidManifest.xml', 'utf8');
  assert.match(manifest, /android:name="\.PlayerActivity"[\s\S]*?android:supportsPictureInPicture="true"/);
  assert.match(activity, /SDK_INT >= 26/);
  assert.match(activity, /FEATURE_PICTURE_IN_PICTURE/);
  assert.match(activity, /controlsVisible = aligned && !pip/);
  assert.match(activity, /onPictureInPictureModeChanged[\s\S]*?updateStage\(\)/);
});

test('native video waits for aligned bounds and diagnostics stay reachable on error', () => {
  const activity = source("PlayerActivity"), controls = source("PlayerControls");
  assert.match(activity, /PlayerPresentationPolicy\.canReveal\(/);
  assert.match(activity, /setKeepContentOnPlayerReset\(true\)/);
  assert.match(controls, /PlayerPresentationPolicy\.showSpinner\(loading, retainedFrame\)/);
  assert.match(controls, /textButton\(actions, "Diagnóstico", live \? this::diagnostics : this::showVodDiagnostics\)/);
  assert.match(controls, /return \(\(PlayerActivity\) getContext\(\)\)\.mediaDiagnostics\(\);/);
  assert.match(activity, /PlayerDiagnosticPolicy\.nativeReport\(/);
  assert.match(controls, /window\.setLayout\(-1, -1\)/);
  assert.match(controls, /WindowInsetsCompat\.Type\.displayCutout\(\)/);
});

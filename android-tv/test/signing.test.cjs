const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const cp = require('node:child_process');

const script = path.join(__dirname, '../scripts/build-stable-apk.sh');
const varNames = ['ANDROID_KEYSTORE_BASE64', 'ANDROID_KEYSTORE_PASSWORD',
  'ANDROID_KEY_ALIAS', 'ANDROID_KEY_PASSWORD', 'ANDROID_KEYSTORE_PATH'];
const complete = {
  ANDROID_KEYSTORE_BASE64: Buffer.from('fixture-key').toString('base64'),
  ANDROID_KEYSTORE_PASSWORD: 'fixture-password',
  ANDROID_KEY_ALIAS: 'fixture-alias',
  ANDROID_KEY_PASSWORD: 'fixture-key-password'
};

function run(t, override) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'wv-signing-test-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const env = { ...process.env };
  for (const name of varNames) delete env[name];
  const gradle = path.join(dir, 'gradlew');
  fs.writeFileSync(gradle, `#!/usr/bin/env bash
set -euo pipefail
[[ "$*" == '--no-daemon --console=plain :app:assembleRelease' ]]
[[ ! -v ANDROID_KEYSTORE_BASE64 ]]
[[ $(cat "$ANDROID_KEYSTORE_PATH") == 'fixture-key' ]]
[[ $(stat -c '%a' "$ANDROID_KEYSTORE_PATH") == '600' ]]
echo "$ANDROID_KEYSTORE_PATH" > invoked
`, { mode: 0o700 });
  const result = cp.spawnSync('bash', [script], {
    cwd: dir, env: { ...env, RUNNER_TEMP: dir, ...override }, encoding: 'utf8'
  });
  return { dir, result, invoked: path.join(dir, 'invoked') };
}

test('absent secrets keep only the debug APK; partial or invalid signing fails', t => {
  const absent = run(t, {});
  assert.equal(absent.result.status, 0, absent.result.stderr);
  assert.match(absent.result.stdout, /only the test APK/);
  assert.equal(fs.existsSync(absent.invoked), false);

  const partial = run(t, { ANDROID_KEY_ALIAS: 'fixture-alias' });
  assert.notEqual(partial.result.status, 0);
  assert.match(partial.result.stderr, /all four/);
  assert.equal(fs.existsSync(partial.invoked), false);

  const invalid = run(t, { ...complete, ANDROID_KEYSTORE_BASE64: '???' });
  assert.notEqual(invalid.result.status, 0);
  assert.deepEqual(fs.readdirSync(invalid.dir), ['gradlew']);
});

test('configured signing hands the release build a private file and removes it afterwards', t => {
  const { dir, result, invoked } = run(t, complete);
  assert.equal(result.status, 0, result.stderr);
  const keystore = fs.readFileSync(invoked, 'utf8').trim();
  assert.equal(fs.existsSync(keystore), false);
  assert.deepEqual(fs.readdirSync(dir).sort(), ['gradlew', 'invoked']);
});

test('stable signing secrets are scoped to trusted branch events, not pull requests', () => {
  const workflow = fs.readFileSync(path.join(__dirname, '../../.github/workflows/build-android-tv.yml'), 'utf8');
  const step = workflow.split('- name: Build release with stable signing')[1].split('- name:')[0];
  assert.match(step, /if: github\.ref == 'refs\/heads\/android-tv-apk-v1' && \(github\.event_name == 'push' \|\| github\.event_name == 'workflow_dispatch'\)/);
  for (const name of varNames.slice(0, 4)) {
    assert.ok(step.includes('secrets.' + name));
    assert.equal(workflow.split('secrets.' + name).length, 2);
  }
});

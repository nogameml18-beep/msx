const test = require('node:test');
const assert = require('node:assert/strict');
const { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } = require('node:fs');
const { spawnSync } = require('node:child_process');
const { tmpdir } = require('node:os');
const { join } = require('node:path');

const script = join(__dirname, '../scripts/gradle-ci.sh');
const central = "Could not GET 'https://repo.maven.apache.org/maven2/org/example/example.pom'. Received status code 429 from server: Too Many Requests";

function run(t, message, failures, mirror = false) {
  const dir = mkdtempSync(join(tmpdir(), 'wv-gradle-ci-test-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  writeFileSync(join(dir, 'gradlew'), `#!/usr/bin/env bash
printf '%s\\n' "$*" >> calls
if [[ $(wc -l < calls) -le "$WV_TEST_FAILURES" ]]; then
  echo "$WV_TEST_ERROR" >&2
  exit 42
fi
`, { mode: 0o700 });
  writeFileSync(join(dir, 'sleep'), '#!/usr/bin/env bash\necho "$*" >> delays\n', { mode: 0o700 });
  const result = spawnSync('bash', [script, ':app:testDebugUnitTest'], {
    cwd: dir, encoding: 'utf8',
    env: { ...process.env, PATH: dir + ':' + process.env.PATH, RUNNER_TEMP: dir,
      WV_CI_USE_GOOGLE_CENTRAL_MIRROR: String(mirror), WV_TEST_FAILURES: String(failures), WV_TEST_ERROR: message }
  });
  assert.ok(readdirSync(dir).every(name => !name.startsWith('whovision-gradle.')));
  const calls = readFileSync(join(dir, 'calls'), 'utf8').trim().split('\n');
  assert.ok(calls.every(call => call === '--no-daemon --console=plain :app:testDebugUnitTest'));
  return { dir, result, calls };
}

test('temporarily throttled Maven downloads back off and retry', t => {
  const { dir, result, calls } = run(t, central, 2);
  assert.equal(result.status, 0, result.stderr);
  assert.equal(calls.length, 3);
  const [first, second] = readFileSync(join(dir, 'delays'), 'utf8').trim().split('\n').map(Number);
  assert.ok(first >= 15 && first <= 20);
  assert.ok(second >= 30 && second <= 35);
});

test('persistent Maven throttling stops at three attempts and keeps the original failure', t => {
  const { result, calls } = run(t, central, 99);
  assert.equal(result.status, 42, result.stderr);
  assert.equal(calls.length, 3);
});

test('signing, compilation, and non-Maven errors are not retried', t => {
  for (const message of ['Keystore was tampered with, or password was incorrect', 'Compilation failed',
    central.replace('429', '403'), central.replace('repo.maven.apache.org', 'example.org')]) {
    const { result, calls } = run(t, message, 99);
    assert.equal(result.status, 42, result.stderr);
    assert.equal(calls.length, 1);
  }
});

test('the CI Gradle source is the Google-managed Central mirror, not a fallback', () => {
  const config = readFileSync(join(__dirname, '../android/build.gradle'), 'utf8');
  const workflow = readFileSync(join(__dirname, '../../.github/workflows/build-android-tv.yml'), 'utf8');
  const selection = /if \(System\.getenv\("WV_CI_USE_GOOGLE_CENTRAL_MIRROR"\) == "true"\) \{\s*maven \{ url = uri\("https:\/\/maven-central\.storage-download\.googleapis\.com\/maven2\/"\) \}\s*\} else \{\s*mavenCentral\(\)/g;
  assert.equal([...config.matchAll(selection)].length, 2);
  assert.match(workflow, /env:\s+WV_CI_USE_GOOGLE_CENTRAL_MIRROR: 'true'/);
});

test('mirror mode retries its configured source but never retries direct Central', t => {
  const mirror = central.replace('repo.maven.apache.org', 'maven-central.storage-download.googleapis.com');
  const configured = run(t, mirror, 1, true);
  assert.equal(configured.result.status, 0, configured.result.stderr);
  assert.equal(configured.calls.length, 2);
  const other = run(t, central, 1, true);
  assert.equal(other.result.status, 42);
  assert.equal(other.calls.length, 1);
});

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const child = require('node:child_process');
const {createHash}=require('node:crypto');

const script = path.join(__dirname, '../scripts/publish-stable-apk.sh');
const repo = 'nogameml18-beep/msx';
const sha = 'a'.repeat(40);
const clean = {
  GITHUB_REF:'refs/heads/android-tv-apk-v1', GITHUB_EVENT_NAME:'push',
  GITHUB_REPOSITORY:repo, GITHUB_SHA:sha, GITHUB_SERVER_URL:'https://github.com',
};
function fixture(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),'wv-ota-release-test-'));
  t.after(() => fs.rmSync(dir, {force:true,recursive:true}));
  fs.writeFileSync(path.join(dir,'ota-version.txt'),'3\n1.1.1\n');
  fs.writeFileSync(path.join(dir,'WhoVision-AndroidTV.apk'),'signed APK fixture');
  const digest=createHash('sha256').update('signed APK fixture').digest('hex');
  fs.writeFileSync(path.join(dir,'WhoVision-AndroidTV.apk.sha256'),digest+'  WhoVision-AndroidTV.apk\n');
  fs.writeFileSync(path.join(dir,'apk-signing.txt'),'Signer certificate SHA-256: '+'b'.repeat(64)+'\n');
  fs.writeFileSync(path.join(dir,'apk-badging.txt'),"package: name='online.whovision.tv' versionCode='3' versionName='1.1.1'\n");
  fs.writeFileSync(path.join(dir,'gh'),`#!/bin/bash
printf '%s\\n' "$*" >> "${dir}/gh.log"
case "$1 $2" in
  "release list") echo "\${WV_TEST_TAGS:-[]}" ;;
  "api repos/"*) exit 1 ;;
  "api --method") echo "${sha}" ;;
  "release view")
    if test -e created; then
       echo '{"isDraft":true,"assets":[{"name":"latest-android.json","size":48},{"name":"WhoVision-AndroidTV-stable.apk","size":1024}]}'
    else exit 1
    fi ;;
  "release create") touch created ;;
  "release edit") test -e created ;;
  *) exit 1 ;;
esac
`, {mode:0o700});
  return {dir,digest,run(extend={}) {
    return child.spawnSync('bash',[script,dir],{env:{...process.env,...clean,PATH:dir+':'+process.env.PATH,...extend},encoding:'utf8'});
  }};
}
test('publishes latest only after draft assets; manifest pins tag URL and digest', t => {
  const f=fixture(t);
  const r=f.run();
  assert.equal(r.status,0,r.stderr);
  const data=JSON.parse(fs.readFileSync(path.join(f.dir,'latest-android.json'),'utf8'));
  assert.equal(data.versionCode,3);
  assert.equal(data.versionName,'1.1.1');
  assert.equal(data.sha256,f.digest);
  assert.equal(data.apkUrl,`https://github.com/${repo}/releases/download/android-v1.1.1-b3/WhoVision-AndroidTV-stable.apk`);
  assert.ok(Number.isFinite(Date.parse(data.publishedAt)));
  const commands=fs.readFileSync(path.join(f.dir,'gh.log'),'utf8');
  assert.ok(commands.indexOf('release create')<commands.indexOf('release edit'));
  assert.match(commands,/release create .*--draft .*WhoVision-AndroidTV-stable\.apk latest-android\.json/);
  assert.match(commands,/release edit .*--draft=false --latest/);
});
test('PRs and other branches never call GitHub; older builds never create a release', t => {
  const f=fixture(t);
  for (const override of [{GITHUB_EVENT_NAME:'pull_request'},{GITHUB_REF:'refs/heads/feature'}])
    assert.notEqual(f.run(override).status,0);
  assert.equal(fs.existsSync(path.join(f.dir,'gh.log')),false);
  assert.notEqual(f.run({WV_TEST_TAGS:'[{"tagName":"android-v1.2.0-b4"}]'}).status,0);
  assert.doesNotMatch(fs.readFileSync(path.join(f.dir,'gh.log'),'utf8'),/release create|release edit/);
});

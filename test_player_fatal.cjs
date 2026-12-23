'use strict';
/* Player fatal client harness: OTA callback timeout, mobile peek back,
   url-only grant reauthorization. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');

// ---------- OTA: native callback that never arrives must not wedge busy ----
(function otaWatchdog() {
  const script = execFileSync('python3', ['-c', 'from android_ota_ui import SCRIPT; print(SCRIPT)'],
    {encoding: 'utf8'});
  const timers = [];
  const window = {}; window.top = window;
  const c = {
    window, URL, wvMsxHost: false, $: () => null,
    setTimeout: (fn, ms) => { timers.push({fn, ms}); return timers.length; },
    clearTimeout: () => {}, setInterval: () => 0,
  };
  vm.createContext(c); vm.runInContext(script, c);
  window.WhoVisionNative = {
    getAppVersion: () => ({versionCode: 10, versionName: '1.0', selfUpdateEnabled: true, serverUpdateUi: true}),
    downloadAndInstallUpdate: () => true, // never emits whovision-update-status
  };
  c.wvOta.release = {url: 'https://example.com/app.apk', sha: 'a'.repeat(64), name: '1.1', code: 11, notes: ''};
  c.wvOtaInstall();
  assert.equal(c.wvOta.busy, true);
  const watchdog = timers.filter(t => t.ms >= 30000);
  assert.ok(watchdog.length, 'install must arm a callback watchdog');
  watchdog[watchdog.length - 1].fn();
  assert.equal(c.wvOta.busy, false, 'watchdog frees busy for retry');
  assert.equal(c.wvOta.installing, false);
  assert.ok(c.wvOta.release, 'release kept so retry can reinstall');
  assert.match(c.wvOta.message, /tente novamente/i);
  // Progress resets the watchdog instead of timing out mid-download.
  timers.length = 0;
  c.wvOtaInstall();
  const armed = timers.filter(t => t.ms >= 30000).length;
  c.wvOtaStatus({detail: {state: 'downloading', progress: 50}});
  assert.ok(timers.filter(t => t.ms >= 30000).length > armed, 'progress re-arms watchdog');
  c.wvOtaStatus({detail: {state: 'error'}});
  assert.equal(c.wvOta.busy, false);
  console.log('OTA callback watchdog ok');
})();

// ---------- Mobile peek: back must eventually leave, not peek forever -----
(function peekBack() {
  const runtime = execFileSync('python3',
    ['-c', 'from cinema_home_live_headers import RUNTIME; print(RUNTIME)'], {encoding: 'utf8'});
  const js = runtime.replace(/<\/?script>/g, '');
  const classes = new Set(['wvPhoneDevice', 'wvUnifiedLive']);
  const intervals = [];
  let originalCalls = 0;
  const document = {
    body: {classList: {
      contains: n => classes.has(n),
      add: n => classes.add(n),
      remove: n => classes.delete(n),
    }},
    addEventListener: () => {},
    querySelectorAll: () => [],
    querySelector: () => null,
    getElementById: () => null,
    createElement: () => ({style: {}, classList: {add() {}, contains: () => false}}),
    head: {appendChild() {}},
    fullscreenElement: null,
  };
  const window = {
    WhoVisionHandleBack: () => { originalCalls++; return 'handled'; },
    matchMedia: () => ({matches: true}),
    innerWidth: 400, innerHeight: 800,
    dispatchEvent: () => {},
  };
  const c = {
    window, document, navigator: {userAgent: 'Android Mobile'},
    setInterval: fn => { intervals.push(fn); return intervals.length; },
    setTimeout: () => 1, clearTimeout: () => {}, Event: function () {},
    screen: {},
  };
  window.window = window;
  vm.createContext(c); vm.runInContext(js, c);
  intervals.forEach(fn => fn()); // markPhone/iconify/wrapBack
  // 1st back: peek only. Peek auto-hides (class removed by timer in real UI).
  assert.equal(window.WhoVisionHandleBack(), 'handled');
  assert.equal(originalCalls, 0, 'first back shows peek');
  assert.ok(classes.has('wvLiveHeaderPeek'));
  classes.delete('wvLiveHeaderPeek'); // 3.5s elapsed, user presses back again
  window.WhoVisionHandleBack();
  assert.equal(originalCalls, 1, 'second back leaves instead of peeking forever');
  console.log('mobile peek back ok');
})();

// ---------- Url-only item: expired relay grant is renewed, not reused ------
(async function urlOnlyGrant() {
  const source = fs.readFileSync('server.py', 'utf8');
  const start = source.indexOf('function liveReloadGrant(');
  const end = source.indexOf('function clearLiveReconnect(', start);
  assert.ok(start >= 0 && end > start);
  const calls = [];
  const ticket = 'A'.repeat(43);
  const env = vm.createContext({
    token: 'device-token', URL, location: {href: 'https://tv.example/tv'},
    tvRelayTicket: url => {
      const m = /\/api\/device\/tv-media\/([A-Za-z0-9_-]{43})\//.exec(url || '');
      return m && m[1];
    },
    boundedCheck: (path, args) => {
      calls.push([path, args]);
      return Promise.resolve({
        url: `/api/device/tv-media/${'B'.repeat(43)}/` + 'b'.repeat(32) + '.m3u8',
        master: `/api/device/tv-media/${'B'.repeat(43)}/` + 'b'.repeat(32) + '.m3u8',
      });
    },
  });
  vm.runInContext(source.slice(start, end), env);
  const item = {url: `/api/device/tv-media/${ticket}/${'a'.repeat(32)}.m3u8`};
  // No stored _wvTvRelay on the video element (url-only item).
  const grant = env.liveReloadGrant({}, item);
  assert.ok(grant, 'grant derived from relay url alone');
  assert.equal(grant.ticket, ticket);
  const media = await env.renewLiveMedia(item, grant);
  assert.equal(calls[0][0], 'tv-media/renew');
  assert.notEqual(media.url, item.url, 'fresh grant, not the expired url');
  // liveUnifiedAuthorize url-only branch must renew too.
  const authStart = source.indexOf('function liveUnifiedAuthorize(');
  const authEnd = source.indexOf('function liveUnifiedHlsChoice(', authStart);
  const body = source.slice(authStart, authEnd);
  assert.match(body, /liveUrlOnlyAuthorize|renewLiveMedia/,
    'url-only authorize renews the relay grant');
  console.log('url-only grant renewal ok');
})().catch(error => { console.error(error); process.exitCode = 1; });

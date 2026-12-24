'use strict';
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');
const html = execFileSync(process.env.PYTHON || 'python3', ['-c', 'from admin_v2_page import render; print(render())'], {encoding: 'utf8'});
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
const now = Math.floor(Date.now() / 1000);

const nodes = new Map();
const listeners = {};
const fetches = [];
const intervals = [];
let payload = {online: [], total: 0, generated_at: now};
let failNext = false;
const documentStub = {
  hidden: false,
  getElementById(id) { if (!nodes.has(id)) nodes.set(id, {}); return nodes.get(id); },
  addEventListener(name, fn) { (listeners[name] ||= []).push(fn); },
};
const ctx = vm.createContext({
  URLSearchParams,
  window: {addEventListener() {}},
  history: {replaceState() {}, pushState() {}, back() {}},
  location: {pathname: '/admin', search: ''},
  document: documentStub,
  setTimeout, clearTimeout,
  setInterval(fn, ms) { intervals.push({fn, ms}); return intervals.length; },
  clearInterval() {},
  // api() routes through this authenticated fetch wrapper.
  async wvMacPasswordFetch(path, options) {
    fetches.push({path, options});
    if (failNext) { failNext = false; throw new Error('offline'); }
    return {ok: true, status: 200, json: async () => payload};
  },
});
vm.runInContext(script.replace(/load\(\)\.catch\(\(\)=>\{\}\);\s*$/, ''), ctx);
const run = code => vm.runInContext(code, ctx);
const tick = () => new Promise(resolve => setImmediate(resolve));

(async () => {
  run("account={role:'admin'}; devices=[]; summary={credits:7}; drawHome()");
  const home = nodes.get('page').innerHTML;
  assert.ok(home.indexOf('dashboardLower') < home.indexOf('monitoringCard'),
    'monitoring card is the final Home card');
  assert.match(home, /Monitoramento/);
  assert.match(home, /clientes online/);
  await tick(); await tick();
  assert.deepEqual(fetches.map(f => f.path), ['/api/admin/monitoring?status=online&limit=500']);
  assert.equal(fetches[0].options.method, undefined, 'monitoring is a GET');
  assert.match(nodes.get('monitoringBody').innerHTML, /Nenhum cliente online agora\./);
  assert.equal(nodes.get('monitoringTotal').textContent, '0');
  assert.equal(intervals.at(-1).ms, 10000, 'refreshes every 10s');

  // Full contract row: customer/content/episode/time/start/last activity, escaped.
  payload = {
    total: 2,
    generated_at: now,
    online: [
      {customer: 'Ana <script>alert(1)</script>', mac_masked: 'AA:••:••:••:••:01',
       content: 'Jornal da Noite', kind: 'live', episode: '',
       started_at: now - 3725, last_seen: now - 5, watching_seconds: 3725},
      {customer: {name: 'Bruno'}, mac_masked: 'BB:••:02',
       content: {title: 'Série Exemplo'}, kind: 'series', episode: 'T1 E3 — O começo',
       started_at: new Date((now - 754) * 1000).toISOString(),
       last_seen: (now - 2) * 1000, watching_seconds: 754},
    ],
  };
  await run('refreshMonitoring()');
  const body = nodes.get('monitoringBody').innerHTML;
  assert.equal(nodes.get('monitoringTotal').textContent, '2');
  assert.equal(nodes.get('monitoringTotalLabel').textContent, 'clientes online');
  assert.match(body, /Ana &lt;script&gt;/);
  assert.doesNotMatch(body, /<script>alert/);
  assert.match(body, /AA:••:••:••:••:01/);
  assert.match(body, /Ao vivo/);
  assert.match(body, /Jornal da Noite/);
  assert.match(body, /Assistindo há<\/dt><dd>1 h 02 min/);
  assert.match(body, /Bruno/);
  assert.match(body, /Série Exemplo/);
  assert.match(body, /T1 E3 — O começo/);
  assert.match(body, /Assistindo há<\/dt><dd>12 min/);
  assert.match(body, /Início<\/dt><dd>\d{2}\/\d{2}, \d{2}:\d{2}/);
  assert.match(body, /Última atividade<\/dt><dd>\d{2}\/\d{2}, \d{2}:\d{2}/);
  assert.match(nodes.get('monitoringUpdated').textContent, /Atualizado às .*atualiza a cada 10 s/);
  assert.equal(nodes.get('monitoringError').hidden, true);

  // Real backend contract: summary.online is the total (summary.total counts
  // offline too), content is an object, offline items never render.
  payload = {
    server_time: now,
    summary: {total: 9, online: 2, offline: 7, watching: 1},
    items: [
      {name: 'Diego', mac: '02:AA:BB:CC:DD:01', profile: 'principal', online: true,
       state: 'paused', content: {kind: 'episode', title: 'O começo', series_title: 'Série Real',
       season: 2, episode: 5, category: 'Séries', restricted: false},
       started_at: now - 900, watching_seconds: 840, last_activity_at: now - 3},
      {name: 'Elisa', mac: '02:AA:BB:CC:DD:02', online: true, state: 'idle', content: null,
       started_at: now - 60, watching_seconds: 0, last_activity_at: now - 1},
      {name: 'Fora', mac: '02:AA:BB:CC:DD:03', online: false, state: 'stopped', content: null,
       started_at: now - 7200, watching_seconds: 60, last_activity_at: now - 3600},
    ],
  };
  await run('refreshMonitoring()');
  const real = nodes.get('monitoringBody').innerHTML;
  assert.equal(nodes.get('monitoringTotal').textContent, '2', 'summary.online, not summary.total');
  assert.match(real, /Diego[\s\S]*principal/);
  assert.match(real, /Série · Pausado/);
  assert.match(real, /Série Real/);
  assert.match(real, /T2 E5 — O começo/);
  assert.match(real, /Assistindo há<\/dt><dd>14 min/);
  assert.match(real, /Elisa[\s\S]*Online sem reproduzir[\s\S]*Nenhum conteúdo em reprodução/);
  assert.doesNotMatch(real, /Fora/);

  // Surface labels: live preview vs live fullscreen vs VOD.
  payload = {
    server_time: now,
    summary: {total: 3, online: 3, offline: 0, watching: 3},
    surface_summary: {preview: 1, fullscreen: 1, vod: 1},
    items: [
      {name: 'Prévia', mac: '02:AA:BB:CC:DD:11', online: true,
       state: 'playing', surface: 'preview',
       content: {kind: 'live', title: 'Canal Um', restricted: false},
       started_at: now - 60, watching_seconds: 60, last_activity_at: now},
      {name: 'Cheia', mac: '02:AA:BB:CC:DD:12', online: true,
       state: 'playing', surface: 'fullscreen',
       content: {kind: 'live', title: 'Canal Dois', restricted: false},
       started_at: now - 120, watching_seconds: 120, last_activity_at: now},
      {name: 'Filme', mac: '02:AA:BB:CC:DD:13', online: true,
       state: 'playing', surface: 'vod',
       content: {kind: 'movie', title: 'Um Filme', restricted: false},
       started_at: now - 180, watching_seconds: 180, last_activity_at: now},
    ],
  };
  await run('refreshMonitoring()');
  const surfaces = nodes.get('monitoringBody').innerHTML;
  assert.match(surfaces, /Ao vivo · Prévia/);
  assert.match(surfaces, /Ao vivo · Tela cheia/);
  assert.match(surfaces, /Filme · VOD/);

  // Defensive payload: no total, unknown fields, duration derived from start.
  payload = {online: [{name: 'Carla', title: 'Filme X', type: 'movie',
    started_at: now - 180, last_seen: now}]};
  await run('refreshMonitoring()');
  assert.equal(nodes.get('monitoringTotal').textContent, '1');
  assert.equal(nodes.get('monitoringTotalLabel').textContent, 'cliente online');
  assert.match(nodes.get('monitoringBody').innerHTML, /Carla[\s\S]*Filme[\s\S]*3 min/);

  // Error keeps the last list and exposes a clean retry; retry recovers.
  const before = nodes.get('monitoringBody').innerHTML;
  failNext = true;
  await run('refreshMonitoring()');
  assert.equal(nodes.get('monitoringBody').innerHTML, before, 'error preserves rows');
  assert.equal(nodes.get('monitoringError').hidden, false);
  payload = {online: [], total: 0, generated_at: now};
  await nodes.get('monitoringRetry').onclick();
  await tick(); await tick();
  assert.match(nodes.get('monitoringBody').innerHTML, /Nenhum cliente online agora\./);
  assert.equal(nodes.get('monitoringError').hidden, true);

  // Hidden tab pauses polling; returning resumes with an immediate fetch.
  const fetchCount = fetches.length;
  documentStub.hidden = true;
  for (const fn of listeners.visibilitychange) fn();
  await run('refreshMonitoring()');
  assert.equal(fetches.length, fetchCount, 'no fetch while hidden');
  documentStub.hidden = false;
  for (const fn of listeners.visibilitychange) fn();
  await tick(); await tick();
  assert.equal(fetches.length, fetchCount + 1, 'immediate fetch when visible again');
  assert.equal(intervals.at(-1).ms, 10000, 'interval re-armed on resume');

  console.log('Monitoring card: final on Home, 10s GET polling, empty/error/retry, pause/resume, escaped rows');
})().catch(error => { console.error(error); process.exit(1); });

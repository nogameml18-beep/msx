'use strict';
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');
const html = execFileSync(process.env.PYTHON || 'python3',
  ['-c', 'from admin_v2_page import render; print(render())'], {encoding: 'utf8'});
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
const SHA = 'a'.repeat(64);
const now = Math.floor(Date.now() / 1000);

const nodes = new Map();
const fetches = [];
let rolloutMode = 'all';
let checkedResellers = [];
const makeNode = () => ({
  dataset: {}, style: {}, hidden: false, open: false, value: '', textContent: '',
  classList: {add() {}, remove() {}, contains: () => false},
  querySelector: () => ({focus() {}}),
  querySelectorAll: () => [],
  showModal() { this.open = true; },
  close() { this.open = false; },
  focus() {}, setAttribute() {}, removeAttribute() {}, hasAttribute: () => false,
});
const documentStub = {
  hidden: false, title: '',
  getElementById(id) { if (!nodes.has(id)) nodes.set(id, makeNode()); return nodes.get(id); },
  addEventListener() {},
  querySelector(sel) {
    if (sel.includes('otaRolloutMode')) return {value: rolloutMode};
    return null;
  },
  querySelectorAll(sel) {
    if (sel.includes('data-ota-reseller')) return checkedResellers;
    return [];
  },
};
let releasesPayload = {
  publications: [
    {id: 7, channel: 'stable', packageName: 'online.whovision.tv',
     versionName: '2.0.0', versionCode: 40,
     apkUrl: 'https://exemplo.com/app.apk', sha256: SHA, signatureSha256: '',
     sizeBytes: 5242880, notes: 'Correções <script>alert(1)</script>',
     mandatory: false, rolloutPercent: 10, resellerGroupIds: [],
     status: 'active', actor: 'admin@whovision.online',
     createdAt: now - 3600, updatedAt: now - 3600},
    {id: 6, channel: 'stable', packageName: 'online.whovision.tv',
     versionName: '1.9.0', versionCode: 39,
     apkUrl: 'https://exemplo.com/app19.apk', sha256: 'b'.repeat(64),
     signatureSha256: '', sizeBytes: 5000000, notes: 'Versão anterior.',
     mandatory: false, rolloutPercent: 100, resellerGroupIds: [],
     status: 'superseded', actor: 'admin@whovision.online',
     createdAt: now - 86400, updatedAt: now - 86400},
  ],
  active: [],
  events: [{publicationId: 7, action: 'publish', actor: 'admin@whovision.online',
            detail: {rolloutPercent: 10, resellerGroupIds: []},
            createdAt: now - 3600}],
  envOverride: true,
};
const ctx = vm.createContext({
  URL, URLSearchParams, crypto: require('node:crypto').webcrypto,
  window: {addEventListener() {}, scrollTo() {}, matchMedia: () => ({matches: false})},
  history: {replaceState() {}, pushState() {}, back() {}},
  location: {pathname: '/admin', search: '?view=updates'},
  document: documentStub,
  setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {},
  async wvMacPasswordFetch(path, options) {
    fetches.push({path, options});
    if (path.includes('monitoring')) {
      return {ok: true, status: 200, json: async () => ({online: [], total: 0})};
    }
    if (options?.method === 'POST' && path === '/api/admin/android-ota') {
      const body = JSON.parse(options.body);
      if (body.action === 'publish') {
        const pub = {id: 8, channel: body.channel, packageName: body.packageName,
          versionName: body.versionName, versionCode: body.versionCode,
          apkUrl: body.apkUrl, sha256: body.sha256, signatureSha256: body.signatureSha256 || '',
          sizeBytes: body.sizeBytes, notes: body.notes, mandatory: body.mandatory,
          rolloutPercent: body.rolloutPercent, resellerGroupIds: body.resellerGroupIds,
          status: 'active', actor: 'admin@whovision.online', createdAt: now, updatedAt: now};
        releasesPayload = {...releasesPayload, publications: [pub,
          ...releasesPayload.publications.map(r => r.channel === body.channel && r.status === 'active'
            ? {...r, status: 'superseded'} : r)]};
        return {ok: true, status: 200,
          json: async () => ({publication: pub, history: releasesPayload})};
      }
      if (body.action === 'rollback') {
        releasesPayload = {...releasesPayload, publications: releasesPayload.publications.map(r =>
          r.id === body.id ? {...r, status: 'active'}
            : r.status === 'active' ? {...r, status: 'rolled_back'} : r)};
        return {ok: true, status: 200, json: async () => ({
          publication: releasesPayload.publications.find(r => r.id === body.id),
          history: releasesPayload})};
      }
      if (body.action === 'rollout' || body.action === 'unpublish') {
        releasesPayload = {...releasesPayload, publications: releasesPayload.publications.map(r =>
          r.id !== body.id ? r : body.action === 'unpublish'
            ? {...r, status: 'unpublished'}
            : {...r, rolloutPercent: body.rolloutPercent, resellerGroupIds: body.resellerGroupIds})};
        return {ok: true, status: 200, json: async () => ({
          publication: releasesPayload.publications.find(r => r.id === body.id),
          history: releasesPayload})};
      }
    }
    return {ok: true, status: 200, json: async () => releasesPayload};
  },
});
vm.runInContext(script.replace(/load\(\)\.catch\(\(\)=>\{\}\);\s*$/, ''), ctx);
const run = code => vm.runInContext(code, ctx);
const tick = () => new Promise(resolve => setImmediate(resolve));
const valid = {channel: 'stable', package_name: 'online.whovision.tv',
  version_name: '2.1.0', version_code: 42,
  apk_url: 'https://exemplo.com/WhoVision-2.1.0.apk', sha256: SHA,
  size_bytes: 5242880, notes: 'Novidades da versão.', mandatory: false,
  rollout: {mode: 'percent', percent: 25, reseller_ids: []}};

(async () => {
  run("account={role:'admin',email:'admin@whovision.online'}; devices=[]; summary={credits:7}; " +
      "groups=[{id:2,name:'Revenda A'},{id:3,name:'Revenda B'}]; page='updates'; version=1; drawUpdates(1)");
  await tick(); await tick();
  assert.deepEqual(fetches.map(f => f.path), ['/api/admin/android-ota']);
  assert.equal(fetches[0].options.method, undefined, 'list is a GET');
  const body = nodes.get('otaBody').innerHTML;
  assert.match(body, /CANAL ESTÁVEL/);
  assert.match(body, /2\.0\.0/);
  assert.match(body, /Liberação gradual: 10% dos aparelhos/);
  assert.match(body, /Correções &lt;script&gt;/);
  assert.doesNotMatch(body, /<script>alert/);
  assert.match(body, /Sem publicação/, 'preview channel empty state');
  assert.match(body, /Publicar atualização/);
  assert.match(body, /Notas da versão \(obrigatório\)/);
  assert.match(body, /1\.9\.0[\s\S]*Voltar para esta versão \(rollback\)/);
  assert.match(body, /Registro de ações[\s\S]*Publicação/);
  assert.match(body, /Revenda A/);
  assert.match(body, /Override manual do ambiente ativo/, 'envOverride warning');
  assert.match(body, /online\.whhovision\.tv|online\.whovision\.tv/);

  // Validation names the field and the real cause.
  const validate = (patch, current = 40) => {
    ctx.__v = {...valid, ...patch};
    return run(`otaValidateRelease(__v, ${current})`);
  };
  assert.equal(validate({}), null);
  assert.equal(validate({apk_url: 'http://exemplo.com/app.apk'}).field, 'otaApkUrl');
  assert.match(validate({apk_url: 'https://exemplo.com/app.apk#x'}).error, /HTTPS/);
  assert.equal(validate({sha256: 'abc'}).field, 'otaSha256');
  assert.equal(validate({notes: '  '}).field, 'otaNotes');
  assert.equal(validate({size_bytes: 0}).field, 'otaSizeBytes');
  assert.equal(validate({package_name: 'sem-ponto'}).field, 'otaPackageName');
  assert.equal(validate({channel: 'preview'}).field, 'otaPackageName',
    'preview exige pacote nativepreview');
  assert.equal(validate({apk_url: 'https://exemplo.com:8443/app.apk'}).field, 'otaApkUrl');
  assert.equal(validate({apk_url: 'https://exemplo.com/app.apk?token=x'}).field, 'otaApkUrl');
  assert.match(validate({version_code: 40}).error, /maior.*rollback/);
  assert.match(validate({rollout: {mode: 'percent', percent: 0, reseller_ids: []}}).error, /1 e 100/);
  assert.match(validate({rollout: {mode: 'resellers', percent: 0, reseller_ids: []}}).error,
    /pelo menos uma revenda/);
  assert.equal(run("otaBytes(5242880)"), '5 MB');
  ctx.__r = {rollout: {mode: 'resellers', reseller_ids: [2, 3]}};
  assert.equal(run('otaRolloutText(__r)'), 'Somente revendas: Revenda A, Revenda B');
  ctx.__r = {rollout: {mode: 'combined', percent: 25, reseller_ids: [2]}};
  assert.equal(run('otaRolloutText(__r)'),
    'Liberação gradual: 25% dos aparelhos, somente revendas: Revenda A');
  // Normalize: active->published, combined rollout, event detail object.
  ctx.__d = {publications: [{id: 9, channel: 'preview',
    packageName: 'online.whovision.tv.nativepreview2', versionName: '3.0',
    versionCode: 50, apkUrl: 'https://exemplo.com/p.apk', sha256: SHA,
    sizeBytes: 10, notes: 'n', mandatory: true, rolloutPercent: 25,
    resellerGroupIds: [2], status: 'active', actor: 'a@b', createdAt: now}],
    events: [{publicationId: 9, action: 'rollout', actor: 'a@b',
      detail: {rolloutPercent: 25, resellerGroupIds: [2]}, createdAt: now}],
    envOverride: false};
  const norm = run('otaNormalize(__d)');
  assert.equal(norm.releases[0].status, 'published');
  assert.equal(norm.releases[0].rollout.mode, 'combined');
  assert.equal(norm.history[0].channel, 'preview');
  assert.match(norm.history[0].detail, /25%/);

  // Publish posts the backend contract (action + camelCase + rollout).
  ctx.__v = valid;
  await run('otaSubmitPublish(__v)');
  const post = fetches.at(-1);
  assert.equal(post.path, '/api/admin/android-ota');
  assert.equal(post.options.method, 'POST');
  const sent = JSON.parse(post.options.body);
  assert.equal(sent.action, 'publish');
  assert.equal(sent.channel, 'stable');
  assert.equal(sent.packageName, 'online.whovision.tv');
  assert.equal(sent.versionCode, 42);
  assert.equal(sent.versionName, '2.1.0');
  assert.equal(sent.sha256, SHA);
  assert.equal(sent.rolloutPercent, 25);
  assert.deepEqual(sent.resellerGroupIds, []);
  assert.match(nodes.get('otaBody').innerHTML, /2\.1\.0/);
  assert.match(nodes.get('toast').textContent, /publicada no canal Estável/);

  // Rollback asks first, explains no-downgrade, then posts to the release.
  ctx.__btn = {dataset: {otaAction: 'rollback', otaId: '6'}};
  await run('otaButton(__btn)');
  assert.match(nodes.get('operation').innerHTML, /Rollback para Estável 1\.9\.0/);
  assert.match(nodes.get('operation').innerHTML, /não<\/b> volta automaticamente/);
  await nodes.get('operationForm').onsubmit({preventDefault() {}});
  await tick(); await tick();
  assert.equal(fetches.at(-1).path, '/api/admin/android-ota');
  assert.deepEqual(JSON.parse(fetches.at(-1).options.body), {action: 'rollback', id: 6});
  assert.match(nodes.get('otaBody').innerHTML, /Retirada \(rollback\)/);

  // Rollout edit posts percent+resellers (backend model, combinable).
  ctx.__btn = {dataset: {otaAction: 'rollout', otaId: '6'}};
  await run('otaButton(__btn)');
  assert.match(nodes.get('operation').innerHTML, /Percentual dos aparelhos \(0 a 100\)/);
  run("$('otaRolloutEditPercent').value='50'");
  await nodes.get('operationForm').onsubmit({preventDefault() {}});
  await tick(); await tick();
  assert.deepEqual(JSON.parse(fetches.at(-1).options.body),
    {action: 'rollout', id: 6, rolloutPercent: 50, resellerGroupIds: []});

  // Unpublish posts action+id.
  ctx.__btn = {dataset: {otaAction: 'unpublish', otaId: '6'}};
  await run('otaButton(__btn)');
  await nodes.get('operationForm').onsubmit({preventDefault() {}});
  await tick(); await tick();
  assert.deepEqual(JSON.parse(fetches.at(-1).options.body), {action: 'unpublish', id: 6});
  assert.equal(fetches.at(-1).options.method, 'POST');

  // Reseller never opens the tab and never calls the OTA API.
  const otaFetches = fetches.filter(f => f.path.includes('android-ota')).length;
  run("account={role:'reseller'}; page='updates'; draw()");
  await tick();
  assert.equal(run('page'), 'home');
  run("show('updates')");
  await tick();
  assert.equal(run('page'), 'home');
  assert.equal(fetches.filter(f => f.path.includes('android-ota')).length, otaFetches,
    'no OTA fetch for reseller');

  console.log('OTA panel: admin-only tab, channels, validation, publish contract, rollback, reseller blocked');
})().catch(error => { console.error(error); process.exit(1); });

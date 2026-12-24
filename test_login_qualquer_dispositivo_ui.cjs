'use strict';
/* Login novo/tradicional em qualquer dispositivo — frente B (interface).
 * Fixtures 100% sintéticas. Executa os formulários reais embutidos em
 * server.py (web/MSX, Android WebView e tv.html) com DOM falso:
 * identidade estável, adoção da sessão do sub, poll/select com token
 * adotado, mensagens reais por estado, espera da bridge Android e
 * teto de 4 perfis (normalize/seed/apply/rejected + reporte do sub). */
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const source = fs.readFileSync('server.py', 'utf8');
const msxAt = source.indexOf("ASSETS['msx-tv.html']");
assert.ok(msxAt > 0, 'asset msx presente');
function slice(src, start, end, from = 0) {
  const i = src.indexOf(start, from);
  assert.ok(i >= 0, 'marker present: ' + start);
  const j = src.indexOf(end, i);
  assert.ok(j > i, 'end marker present: ' + end);
  return src.slice(i, j);
}
const unescapeTv = s => s.replace(/\\n/g, '\n').replace(/\\\\\./g, '\\.');
const tvAt = source.indexOf('function wvProviderLoginFailure(err){');
const tvHelper = unescapeTv(slice(source, 'function wvProviderLoginFailure(err){',
  'function providerLoginForm(){', tvAt));
const tvForm = unescapeTv(slice(source, 'function providerLoginForm(){',
  'function pendingCatalogCard', tvAt));
const msxHelper = slice(source, 'function wvProviderLoginFailure(err){',
  'function androidProviderEntryForm(){', msxAt);
const androidForm = slice(source, 'function androidProviderEntryForm(){',
  '\nfunction providerLoginForm(minimal)', msxAt);
const msxForm = slice(source, 'function providerLoginForm(minimal){',
  'function render(returnLive)', msxAt);
const cloud = slice(source, '/* BEGIN PROFILE CLOUD */',
  '/* END PROFILE CLOUD */', msxAt);
const normalize = slice(source, "var wvProfileNotice='';",
  'function currentProfile()', msxAt);
const switchBlock = slice(source, "var wvSubProfileReported='';",
  'function profileScreen()', msxAt);

/* ---------- mensagens reais por estado (paridade tv x msx) ---------- */
function loadHelper(code) {
  const ctx = vm.createContext({});
  vm.runInContext(code, ctx);
  return ctx.wvProviderLoginFailure;
}
const classifyTv = loadHelper(tvHelper);
const classifyMsx = loadHelper(msxHelper);
const stateCases = [
  ['sub_device_limit', /4 sub-dispositivos/],
  ['sub_device_blocked', /sub-dispositivo foi bloqueado/],
  ['sub_device_other_client', /outro cliente/],
  ['other_client', /outro cliente/],
  ['screen_limit', /telas simultâneas/],
  ['blocked', /bloqueado no painel/],
  ['expired', /licença venceu/],
  ['list_not_ready', /ainda não ficou pronta/],
  ['importing', /já está sendo importada/],
  ['provider_unavailable', /indisponível/],
  ['account_inactive', /vencida ou inativa/],
];
for (const [state, msg] of stateCases) {
  for (const classify of [classifyTv, classifyMsx]) {
    const f = classify({ code: 403, state, message: 'genérico' });
    assert.equal(f.clearPassword, false, state + ': preserva senha');
    assert.equal(f.focus, 'submit', state + ': foco no retry');
    assert.match(f.message, msg, state + ': mensagem real');
    assert.match(f.message, /mantidos|mantidas|sem redigitar/, state + ': avisa preservação');
  }
  assert.equal(JSON.stringify(classifyTv({ code: 403, state, message: 'x' })),
    JSON.stringify(classifyMsx({ code: 403, state, message: 'x' })),
    'paridade tv/msx ' + state);
}
{
  const refused = classifyMsx({ code: 401, errorCode: 'unauthorized', message: 'recusado' });
  assert.equal(refused.clearPassword, true, 'recusa limpa senha');
  assert.equal(refused.focus, 'password');
}

/* ---------- formulários com DOM falso ---------- */
class El {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {};
    this.value = ''; this.textContent = ''; this.className = ''; this.disabled = false;
  }
  appendChild(c) { this.children.push(c); c.parentNode = this; return c; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  focus() { this.ownerDocument.activeElement = this; }
  contains(e) { return this === e || this.children.some(c => c.contains(e)); }
  find(pred) {
    if (pred(this)) return this;
    for (const c of this.children) { const r = c.find(pred); if (r) return r; }
    return null;
  }
}
const tick = () => new Promise(r => setImmediate(r));
async function ticks(n = 8) { for (let i = 0; i < n; i++) await tick(); }
const SUB_TOKEN = 'S'.repeat(43);
const MAIN_TOKEN = 'M'.repeat(43);

function makeSurface(kind, opts = {}) {
  const doc = { activeElement: null, hidden: false, documentElement: { contains: () => true } };
  const sent = [], queue = [], timers = [], events = [];
  let form = null, feedback = '';
  const el = (tag, cls, txt) => {
    const e = new El(tag); e.ownerDocument = doc; e.className = cls || '';
    if (txt !== undefined) e.textContent = txt; return e;
  };
  const request = (path, data) => {
    sent.push({ path, data: { ...data } });
    const next = queue.shift();
    assert.ok(next, 'resposta enfileirada para ' + path);
    return next();
  };
  const ctx = vm.createContext({
    Promise, Date, JSON, Math, RegExp, console,
    document: doc, el,
    btn: (txt, fn, cls) => { const b = el('button', cls, txt); b.onclick = fn; return b; },
    token: opts.token !== undefined ? opts.token : 'token-pendente-sintetico',
    post: request, boundedCheck: request,
    sync: () => events.push('sync'),
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: () => {},
    $: id => id === 'wvAndroidEntryForm' ? form
      : id === 'activation' ? { contains: () => true } : null,
    androidMinimal: kind === 'android',
    androidNativeMac: opts.mac !== undefined ? opts.mac : '02:11:22:33:44:62',
    androidBridgeWaiting: !!opts.bridgeWaiting,
    wvMsxHost: kind === 'msx',
    bootMac: opts.bootMac !== undefined ? opts.bootMac : '02:11:22:33:44:61',
    licenseInfo: {},
    cinemaExitCommitted: false,
    detachedEntry: !!opts.detached, entryAwaiting: true,
    androidEntryFeedback: v => { feedback = v; },
    androidResumeAutoLogin: () => events.push('resume-auto'),
    wvSaveDeviceToken: t => events.push('save:' + t),
    bootBind: d => events.push('boot:' + d.code + ':' + d.mac),
    initProfiles: code => events.push('profiles:' + code),
    androidPersistedSession: () => Promise.reject(new Error('sem claim no fixture')),
    localStorage: { setItem: (k, v) => events.push('ls:' + k + ':' + v) },
  });
  const code = kind === 'tv' ? tvHelper + tvForm
    : msxHelper + androidForm + msxForm;
  vm.runInContext(code, ctx);
  form = kind === 'android' ? ctx.androidProviderEntryForm()
    : kind === 'msx' ? ctx.providerLoginForm(false) : ctx.providerLoginForm();
  const byId = id => form.find(e => e.id === id);
  const inputs = {
    provider: byId('connect-provider'), username: byId('connect-username'),
    password: byId('connect-password'),
  };
  const submit = form.find(e => e.tagName === 'BUTTON' &&
    ['Entrar', 'Conectar'].includes(e.textContent));
  assert.ok(inputs.provider && inputs.username && inputs.password && submit,
    kind + ': campos presentes');
  const status = () => kind === 'android' ? feedback
    : form.find(e => e.getAttribute && e.getAttribute('role') === 'status').textContent;
  return {
    kind, ctx, doc, form, inputs, submit, sent, timers, events, status,
    respond: v => queue.push(() => Promise.resolve(v)),
    reject: e => queue.push(() => Promise.reject(e)),
    fill() {
      inputs.provider.value = '123456';
      inputs.username.value = 'doctor123';
      inputs.password.value = 'senha-sintetica';
    },
    async submitForm() { form.onsubmit({ preventDefault() {} }); await ticks(); },
  };
}

(async () => {
  /* Web/MSX: token pendente + identidade estável; ready do sub é adotado. */
  {
    const s = makeSurface('msx');
    s.fill();
    s.respond({ state: 'ready', token: SUB_TOKEN, code: 'ABCDEF1234',
      mac: '02:11:22:33:44:61',
      sub_device: { id: 'sub1', mac: '02:11:22:33:44:61' },
      playlist: 'lista:1' });
    await s.submitForm();
    assert.equal(s.sent[0].path, 'provider/connect');
    assert.equal(s.sent[0].data.token, 'token-pendente-sintetico');
    assert.equal(s.sent[0].data.native_mac, '02:11:22:33:44:62',
      'native_mac estável enviado (bridge/boot), sem inventar');
    assert.equal(s.ctx.token, SUB_TOKEN, 'sessão do sub adotada');
    assert.ok(s.events.includes('save:' + SUB_TOKEN), 'token do sub persistido');
    assert.ok(s.events.some(e => e.startsWith('boot:ABCDEF1234:')), 'bootBind do principal');
    assert.ok(s.events.includes('profiles:ABCDEF1234'), 'initProfiles do principal');
    assert.ok(s.events.includes('sync'), 'sync após adoção');
    assert.equal(s.sent.length, 1, 'sub não seleciona lista (read-only)');
    assert.equal(s.inputs.password.value, '', 'sucesso limpa senha');
  }
  /* Poll: job com token adota antes; status/select usam token adotado. */
  {
    const s = makeSurface('msx', { detached: true });
    s.fill();
    s.respond({ id: 'job1', playlist: 'lista:1', token: MAIN_TOKEN, code: 'ABCDEF1234' });
    s.respond({ state: 'ready' });
    s.respond({ ok: true });
    await s.submitForm();
    assert.deepEqual(s.sent.map(x => x.path),
      ['provider/connect', 'provider/status', 'playlists/select']);
    assert.equal(s.sent[1].data.token, MAIN_TOKEN, 'poll com token adotado');
    assert.equal(s.sent[2].data.token, MAIN_TOKEN, 'select com token adotado');
    assert.ok(s.events.includes('sync'));
  }
  /* Importing espera e tenta de novo; list_not_ready mostra causa real. */
  {
    const s = makeSurface('msx');
    s.fill();
    const err = new Error('Sua lista já está sendo importada.');
    err.code = 409; err.state = 'importing';
    s.reject(err);
    await s.submitForm();
    assert.match(s.status(), /já está sendo importada/);
    assert.equal(s.inputs.password.value, 'senha-sintetica', 'importing preserva');
    assert.equal(s.timers.length, 1);
    assert.equal(s.timers[0].ms, 5000);
    s.respond({ state: 'ready', token: SUB_TOKEN, code: 'ABCDEF1234',
      sub_device: { id: 'sub1', mac: '02:11:22:33:44:61' } });
    s.timers[0].fn(); await ticks();
    assert.equal(s.ctx.token, SUB_TOKEN, 'retry do importing adota sub');

    const t = makeSurface('msx');
    t.fill();
    const err2 = new Error('não pronta'); err2.code = 409; err2.state = 'list_not_ready';
    t.reject(err2);
    await t.submitForm();
    assert.match(t.status(), /ainda não ficou pronta/);
    assert.equal(t.inputs.password.value, 'senha-sintetica');
    assert.equal(t.doc.activeElement, t.submit);
    assert.equal(t.timers.length, 0, 'list_not_ready não fica em loop');
  }
  /* Aparelho ativo/lista protegida: outro cliente não toma a sessão. */
  {
    const s = makeSurface('msx', { token: MAIN_TOKEN });
    s.fill();
    const err = new Error('vinculado'); err.code = 403; err.state = 'sub_device_other_client';
    s.reject(err);
    await s.submitForm();
    assert.match(s.status(), /outro cliente/);
    assert.equal(s.ctx.token, MAIN_TOKEN, 'sessão atual intacta');
    assert.ok(!s.events.includes('sync'));
    assert.equal(s.inputs.password.value, 'senha-sintetica');
  }
  /* Bridge Android atrasada: preenche, enviar espera com mensagem clara. */
  {
    const s = makeSurface('msx', { token: '', mac: '', bootMac: '', bridgeWaiting: true });
    s.fill();
    await s.submitForm();
    assert.equal(s.sent.length, 0, 'sem identidade não envia nem registra web');
    assert.match(s.status(), /Identificando o aparelho/);
    assert.equal(s.inputs.password.value, 'senha-sintetica', 'dados mantidos');
    assert.equal(s.form._wvWaitingMac, true);
    assert.equal(s.doc.activeElement, s.submit);
  }
  /* Android recém-baixado: sem token prévio, native_mac identifica. */
  {
    const s = makeSurface('android', { token: '' });
    s.fill();
    s.respond({ state: 'ready', token: SUB_TOKEN, code: 'ABCDEF1234',
      mac: '02:11:22:33:44:62', sub_device: { id: 'sub1', mac: '02:11:22:33:44:62' },
      playlist: 'lista:1' });
    await s.submitForm();
    assert.equal(s.sent[0].data.token, undefined, 'não exige token prévio');
    assert.equal(s.sent[0].data.native_mac, '02:11:22:33:44:62');
    assert.equal(s.ctx.token, SUB_TOKEN);
    assert.equal(s.sent.length, 1, 'sub não seleciona lista');
    assert.ok(s.events.includes('sync'));
    assert.equal(s.inputs.password.value, '');
  }
  /* Android com token: envia token + native_mac (sub usa MAC real). */
  {
    const s = makeSurface('android', { token: 'token-pendente-sintetico' });
    s.fill();
    const err = new Error('limite'); err.code = 403; err.state = 'sub_device_limit';
    s.reject(err);
    await s.submitForm();
    assert.equal(s.sent[0].data.token, 'token-pendente-sintetico');
    assert.equal(s.sent[0].data.native_mac, '02:11:22:33:44:62');
    assert.match(s.status(), /4 sub-dispositivos/);
    assert.equal(s.inputs.password.value, 'senha-sintetica');
    assert.equal(s.doc.activeElement, s.submit);
  }
  /* tv.html: mesma adoção/mensagem. */
  {
    const s = makeSurface('tv');
    s.fill();
    s.respond({ state: 'ready', token: SUB_TOKEN, code: 'ABCDEF1234',
      sub_device: { id: 'sub1', mac: '02:11:22:33:44:61' }, playlist: 'lista:1' });
    await s.submitForm();
    assert.equal(s.ctx.token, SUB_TOKEN);
    assert.ok(s.events.includes('ls:wv_device_token:' + SUB_TOKEN));
    assert.equal(s.sent.length, 1, 'sub não seleciona lista no tv.html');
  }

  /* ---------- perfis: teto de 4 ---------- */
  function profileCtx() {
    const store = {};
    const ctx = vm.createContext({
      Promise, Date, JSON, Math, RegExp, console,
      document: { hidden: false, body: null, getElementById: () => null, addEventListener: () => {} },
      window: { addEventListener: () => {} },
      navigator: { platform: 'Linux', userAgent: 'fixture' },
      token: MAIN_TOKEN, active: true, playing: false, current: 'home',
      profileDevice: 'ABCDEF1234', profileId: 'principal',
      profiles: [{ id: 'principal', name: 'Principal', avatar: 0 }],
      avatarColors: ['#1', '#2', '#3', '#4', '#5', '#6'],
      rev: 'rev1', v3: { version: 'rev1' }, items: [{}],
      licenseInfo: {}, favs: {},
      localRead: (k, fb) => (k in store ? store[k] : fb),
      localWrite: (k, v) => { store[k] = v; return true; },
      persistProfiles: () => true,
      updateProfileShortcut: () => {},
      loadProfileFavorites: () => {},
      applyScreen: () => {},
      resumeKey: () => 'r', itemKey: () => 'i',
      liveUnifiedGroupKey: () => 'g', homeApplySavedArt: () => {},
      el: () => ({ setAttribute() {}, style: {} }),
      $: () => null,
      setTimeout: () => 1, clearTimeout: () => {},
    });
    vm.runInContext(normalize, ctx);
    vm.runInContext(cloud, ctx);
    return ctx;
  }
  const prof = (id, name) => ({ id, name: name || id, avatar: 1 });
  {
    const ctx = profileCtx();
    const five = ['principal', 'p1', 'p2', 'p3', 'p4'].map(id => prof(id));
    assert.equal(ctx.normalizeProfiles(five).length, 4, 'normalize padrão corta 5º novo');
    assert.equal(ctx.normalizeProfiles(five, 5).length, 5, 'legado 5 preservado com limit=5');
    assert.equal(ctx.normalizeProfiles(five.slice(0, 3)).length, 3);
  }
  {
    // Apply: 4 locais + 5º da nuvem não mostra; legado 5 preserva sem novo.
    const ctx = profileCtx();
    ctx.profiles = ['principal', 'p1', 'p2', 'p3'].map(id => prof(id));
    const state = { maxProfiles: 4, pending: {}, remote: {
      'profile:p4:': { kind: 'profile', profile: 'p4', value: { name: 'Novo', avatar: 2 } },
    } };
    ctx.wvCloudApply(state);
    assert.equal(ctx.profiles.length, 4, 'apply não mostra 5º novo');
    assert.ok(!ctx.profiles.some(p => p.id === 'p4'));

    ctx.profiles = ['principal', 'p1', 'p2', 'p3', 'p4'].map(id => prof(id));
    ctx.wvCloudApply({ maxProfiles: 4, pending: {}, remote: {
      'profile:p1:': { kind: 'profile', profile: 'p1', value: { name: 'Editado', avatar: 3 } },
      'profile:p5:': { kind: 'profile', profile: 'p5', value: { name: 'Sexto', avatar: 1 } },
    } });
    assert.equal(ctx.profiles.length, 5, 'legado 5 preservado');
    assert.equal(ctx.profiles.find(p => p.id === 'p1').name, 'Editado');
    assert.ok(!ctx.profiles.some(p => p.id === 'p5'), 'nenhum novo além do legado');
  }
  {
    // Seed: nuvem já com 4, 5º local não é enviado (nem apagado).
    const ctx = profileCtx();
    ctx.profiles = ['principal', 'p1', 'p2', 'p3', 'p4'].map(id => prof(id));
    const state = ctx.wvCloudState();
    state.account = 'conta1'; state.seeded = false;
    for (const id of ['p1', 'p2', 'p3']) {
      state.remote['profile:' + id + ':'] =
        { kind: 'profile', profile: id, value: { name: id, avatar: 1 }, updated_at: 1 };
    }
    ctx.wvCloudSeed(state);
    assert.ok(!state.pending['profile:p4:'], 'seed não cria 5º na nuvem');
    assert.equal(ctx.profiles.length, 5, 'legado local preservado no seed');
  }
  {
    // Rejected profile_limit: perfil novo explícito sai da tela com aviso.
    const ctx = profileCtx();
    ctx.profiles = ['principal', 'p1', 'p2', 'pnovo'].map(id => prof(id));
    ctx.profileId = 'pnovo';
    const state = ctx.wvCloudState();
    state.account = 'conta1'; state.seeded = true;
    const entry = { kind: 'profile', profile: 'pnovo', key: '', item: null,
      base_updated_at: null, value: { name: 'Novo', avatar: 1 }, stamp: 1, seed: false };
    state.pending['profile:pnovo:'] = entry;
    const ok = ctx.wvCloudRemember(state, {
      account: 'conta1', records: [], max_profiles: 4,
      rejected: [{ kind: 'profile', profile: 'pnovo', reason: 'profile_limit',
        max: 4, message: 'Limite de 4 perfis por cliente atingido. Exclua um perfil para criar outro.' }],
    }, { 'profile:pnovo:': entry });
    assert.equal(ok, true);
    assert.ok(!ctx.profiles.some(p => p.id === 'pnovo'),
      'rejected remove o 5º fantasma');
    assert.notEqual(ctx.profileId, 'pnovo', 'seleção volta a perfil válido');
    assert.match(ctx.wvProfileNotice, /Limite de 4 perfis/);
    assert.ok(!state.pending['profile:pnovo:'], 'fila limpa');
  }
  {
    // Reporte do perfil do sub para o card; principal não reporta.
    const sent = [];
    const ctx = vm.createContext({
      Promise, Date, JSON, Math, RegExp, console,
      active: true, token: SUB_TOKEN, profileDevice: 'ABCDEF1234',
      profileId: 'principal',
      profiles: [prof('principal', 'Principal'), prof('p1', 'Kids')],
      licenseInfo: { sub_device: { id: 'sub1' } },
      wvParentalClear: () => {}, homeCoverCancel: () => {}, stop: () => {},
      persistProfiles: () => true, loadProfileFavorites: () => {},
      updateProfileShortcut: () => {}, wvCloudState: () => null,
      wvCloudWake: () => {}, go: () => {},
      currentProfile: () => ctx.profiles.find(p => p.id === ctx.profileId),
      wvProviderPlatform: () => ({ platform: 'android_tv', app_version: '2.0.6' }),
      boundedCheck: (path, data) => { sent.push({ path, data }); return Promise.resolve({ ok: true }); },
    });
    ctx.lastMedia = {};
    vm.runInContext(switchBlock, ctx);
    ctx.switchProfile('p1');
    await ticks();
    assert.equal(sent.length, 1);
    assert.equal(sent[0].path, 'sub-device/profile');
    assert.equal(JSON.stringify(sent[0].data.profile),
      JSON.stringify({ id: 'p1', name: 'Kids', avatar: 1 }));
    assert.equal(sent[0].data.platform, 'android_tv');
    assert.equal(sent[0].data.app_version, '2.0.6');
    ctx.licenseInfo = {};
    ctx.switchProfile('principal');
    await ticks();
    assert.equal(sent.length, 1, 'principal não reporta como sub');
  }

  console.log('login qualquer dispositivo UI: identidade/adoção do sub, ' +
    'mensagens por estado, espera Android e perfis máx. 4 validados');
})().catch(e => { console.error(e); process.exitCode = 1; });

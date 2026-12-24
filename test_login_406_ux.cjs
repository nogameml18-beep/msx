'use strict';
/* HTTP 406 / UX de senha do login do provedor (Android, TV e MSX) e causa
 * com perfis tentados no painel. Fixtures 100% sintéticas.
 *
 * Regra sob teste: senha só é limpa no sucesso ou quando o provedor
 * recusou a credencial. Indisponibilidade (406/403/429/5xx/rede) e conta
 * inativa preservam provedor/usuário/senha e o foco vai ao retry, para
 * tentar de novo sem redigitar. */
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const source = fs.readFileSync('server.py', 'utf8');
const admin = fs.readFileSync('admin_v2_page.py', 'utf8');

function slice(src, start, end, from = 0) {
  const i = src.indexOf(start, from);
  assert.ok(i >= 0, 'marker present: ' + start);
  const j = src.indexOf(end, i);
  assert.ok(j > i, 'end marker present: ' + end);
  return src.slice(i, j);
}
// tv.html vive numa string Python com \n escapado; desescapa p/ executar.
const unescapeTv = s => s.replace(/\\n/g, '\n').replace(/\\\\\./g, '\\.');
const tvHelperAt = source.indexOf('function wvProviderLoginFailure(err){');
const tvHelper = unescapeTv(slice(source, 'function wvProviderLoginFailure(err){',
  'function providerLoginForm(){', tvHelperAt));
const tvForm = unescapeTv(slice(source, 'function providerLoginForm(){',
  'function pendingCatalogCard', tvHelperAt));
const msxHelper = slice(source, 'function wvProviderLoginFailure(err){',
  'function androidProviderEntryForm(){', tvHelperAt + 10);
const androidForm = slice(source, 'function androidProviderEntryForm(){',
  '\nfunction providerLoginForm(minimal)');
const msxForm = slice(source, 'function providerLoginForm(minimal){',
  'function render(returnLive)');
const profilesHelper = slice(admin, 'function attemptedProfilesText(r){',
  '\nfunction bindPlaylistRows');

assert.doesNotMatch(source,
  /inputs\.password\.value='';\s*(post|request)\('provider\/connect'/,
  'senha nunca é limpa ao enviar');
assert.doesNotMatch(androidForm, /inputs\.password\.value='';\s*\n\s*if\(credential\)/,
  'Android não limpa a senha ao enviar');
for (const seg of [tvForm, androidForm, msxForm])
  assert.doesNotMatch(seg, /localStorage|sessionStorage/,
    'senha preservada nunca é persistida');

/* ---------- classificação pura (paridade tv.html x msx-tv.html) ---------- */
function loadHelper(code) {
  const ctx = vm.createContext({});
  vm.runInContext(code, ctx);
  return ctx.wvProviderLoginFailure;
}
const classifyTv = loadHelper(tvHelper);
const classifyMsx = loadHelper(msxHelper);
const cases = [
  [{ code: 503, errorCode: 'provider_unavailable', upstreamStatus: 406, message: 'Nenhum servidor do provedor respondeu agora.' }, 'unavailable', false, 'submit', /HTTP 406/],
  [{ code: 406, message: '' }, 'unavailable', false, 'submit', /HTTP 406/],
  [{ errorCode: 'upstream_406', message: 'Provedor recusou o formato (HTTP 406)' }, 'unavailable', false, 'submit', /Não foi recusa da sua senha/],
  [{ errorCode: 'upstream_403', message: 'Provedor bloqueou o acesso (HTTP 403)' }, 'unavailable', false, 'submit', /bloqueou/],
  [{ code: 429, message: '' }, 'unavailable', false, 'submit', /limitou/],
  [{ code: 503, message: 'Catálogo indisponível' }, 'unavailable', false, 'submit', /indisponível/],
  [{ message: 'Failed to fetch' }, 'unavailable', false, 'submit', /sem redigitar/],
  [{ errorCode: 'timeout', message: 'Tempo limite ao baixar a lista' }, 'unavailable', false, 'submit', /Tempo limite/],
  [{ code: 401, errorCode: 'unauthorized', message: 'Usuário ou senha recusados pelo provedor.' }, 'refused', true, 'password', /recusou o usuário ou a senha/],
  [{ errorCode: 'upstream_401', message: 'Credenciais recusadas pelo provedor (HTTP 401)' }, 'refused', true, 'password', /recusou/],
  [{ code: 401, message: 'Credenciais de teste inválidas' }, 'refused', true, 'password', /recusou/],
  [{ code: 403, errorCode: 'account_inactive', message: 'vencida' }, 'inactive', false, 'submit', /vencida ou inativa/],
  [{ code: 403, message: 'Código do provedor não encontrado. Confira os seis dígitos.' }, 'other', false, 'provider', /Código do provedor/],
  [{ code: 403, message: 'Dispositivo bloqueado no painel.' }, 'other', false, 'submit', /bloqueado/],
];
for (const [err, kind, clear, focus, msg] of cases) {
  for (const classify of [classifyTv, classifyMsx]) {
    const f = classify(err);
    assert.equal(f.kind, kind, JSON.stringify(err));
    assert.equal(f.clearPassword, clear, JSON.stringify(err));
    assert.equal(f.focus, focus, JSON.stringify(err));
    assert.match(f.message, msg, JSON.stringify(err));
  }
  assert.equal(JSON.stringify(classifyTv(err)), JSON.stringify(classifyMsx(err)), 'paridade tv/msx');
}

/* ---------- painel: perfis tentados ---------- */
{
  const ctx = vm.createContext({});
  vm.runInContext(profilesHelper, ctx);
  const text = ctx.attemptedProfilesText;
  assert.equal(text({ failure_reason: 'HTTP 406; etapa: download.' }), '',
    'sem campo do backend, causa inalterada');
  assert.equal(text({}), '');
  assert.equal(text({
    failure_reason: 'Provedor recusou o formato (HTTP 406); etapa: download da lista M3U.',
    attempted_profiles: ['vlc', 'browser', 'android_tv', 'vlc',
      'https://example.invalid/get.php?username=sintetico&password=sintetica',
      'senha-sintetica', 'usuario-sintetico'],
  }), ' Perfis tentados: VLC, navegador, Android TV.');
  assert.equal(text({
    failure_attempts: [{ profile: 'curl', url: 'https://example.invalid/x' },
      { request_profile: 'generic' }, { stage: 'fetch' }],
  }), ' Perfis tentados: curl, genérico.');
  assert.equal(text({
    failure_reason: 'HTTP 406. Perfis tentados: VLC.',
    attempted_profiles: ['browser'],
  }), '', 'não duplica se a causa já traz os perfis');
  assert.doesNotMatch(text({ attempted_profiles: [{ profile: 'https://example.invalid' }] }),
    /example/, 'URL nunca é exibida');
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
async function ticks(n = 6) { for (let i = 0; i < n; i++) await tick(); }

function makeSurface(kind) {
  const doc = { activeElement: null, hidden: false, documentElement: { contains: () => true } };
  const sent = [], queue = [], timers = [];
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
    token: kind === 'android' ? '' : 'token-sintetico',
    post: request, boundedCheck: request,
    sync: () => {}, setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: () => {},
    $: id => id === 'wvAndroidEntryForm' ? form
      : id === 'activation' ? { contains: () => true } : null,
    androidMinimal: kind === 'android', androidNativeMac: 'MAC-SINTETICO',
    cinemaExitCommitted: false, detachedEntry: false, entryAwaiting: true,
    androidEntryFeedback: v => { feedback = v; },
    androidResumeAutoLogin: () => {}, wvSaveDeviceToken: () => {}, bootBind: () => {},
    androidPersistedSession: () => Promise.reject(new Error('sem claim no fixture')),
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
    kind + ': campos e botão presentes');
  const status = () => kind === 'android' ? feedback
    : form.find(e => e.getAttribute && e.getAttribute('role') === 'status').textContent;
  return {
    kind, doc, form, inputs, submit, sent, status,
    respond: v => queue.push(() => Promise.resolve(v)),
    reject: e => queue.push(() => Promise.reject(e)),
    fill() {
      inputs.provider.value = 'provedor-sintetico';
      inputs.username.value = 'usuario-sintetico';
      inputs.password.value = 'senha-sintetica';
    },
    async submitForm() { form.onsubmit({ preventDefault() {} }); await ticks(); },
    readyBody: kind === 'android'
      ? { state: 'ready', token: 'A'.repeat(43) } : { state: 'ready' },
  };
}

function assertPreserved(s, label) {
  assert.equal(s.inputs.provider.value, 'provedor-sintetico', label + ': provedor');
  assert.equal(s.inputs.username.value, 'usuario-sintetico', label + ': usuário');
  assert.equal(s.inputs.password.value, 'senha-sintetica', label + ': senha preservada');
  assert.equal(s.doc.activeElement, s.submit, label + ': foco no retry');
  assert.equal(s.submit.textContent, 'Tentar novamente', label + ': botão de retry');
}

(async () => {
  for (const kind of ['android', 'msx', 'tv']) {
    // 406/indisponível no connect: preserva tudo e o retry reenvia igual.
    let s = makeSurface(kind); s.fill();
    if (kind === 'android') s.inputs.password.type = 'text'; // olho aberto
    const err406 = new Error('Nenhum servidor do provedor respondeu agora. Tente novamente em instantes.');
    err406.code = 503; err406.errorCode = 'provider_unavailable'; err406.upstreamStatus = 406;
    s.reject(err406);
    await s.submitForm();
    assertPreserved(s, kind + ' 406');
    assert.match(s.status(), /HTTP 406/);
    assert.match(s.status(), /Não foi recusa da sua senha/);
    assert.match(s.status(), /sem redigitar/);
    if (kind === 'android')
      assert.equal(s.inputs.password.type, 'password', 'remascara ao preservar');
    s.respond(s.readyBody);
    await s.submitForm();
    assert.equal(s.sent.length, 2, kind + ': retry enviado');
    assert.equal(s.sent[1].data.password, 'senha-sintetica',
      kind + ': retry sem redigitar reenvia a mesma senha');
    assert.equal(s.inputs.password.value, '', kind + ': sucesso limpa a senha');

    // Credencial recusada: limpa só a senha, foco nela.
    s = makeSurface(kind); s.fill();
    const refused = new Error('Usuário ou senha recusados pelo provedor.');
    refused.code = 401; refused.errorCode = 'unauthorized';
    s.reject(refused);
    await s.submitForm();
    assert.equal(s.inputs.provider.value, 'provedor-sintetico');
    assert.equal(s.inputs.username.value, 'usuario-sintetico');
    assert.equal(s.inputs.password.value, '', kind + ': recusa limpa a senha');
    assert.equal(s.doc.activeElement, s.inputs.password, kind + ': foco na senha');
    assert.match(s.status(), /O provedor recusou o usuário ou a senha/);

    // Falha do job (poll) com 406: preserva; com recusa: limpa.
    s = makeSurface(kind); s.fill();
    s.respond({ id: 'job-sintetico', playlist: 'lista-sintetica' });
    s.respond({ state: 'failed', error_code: 'upstream_406', failure_http_status: 406,
      message: 'Provedor recusou o formato da requisição (HTTP 406)' });
    await s.submitForm();
    assertPreserved(s, kind + ' poll 406');
    assert.match(s.status(), /HTTP 406/);

    s = makeSurface(kind); s.fill();
    s.respond({ id: 'job-sintetico', playlist: 'lista-sintetica' });
    s.respond({ state: 'failed', error_code: 'unauthorized',
      message: 'Usuário ou senha recusados pelo provedor' });
    await s.submitForm();
    assert.equal(s.inputs.password.value, '', kind + ': poll recusado limpa');
    assert.equal(s.doc.activeElement, s.inputs.password);
    assert.match(s.status(), /recusou o usuário ou a senha/);

    // Conta inativa, 429, rede e código do provedor errado: preserva.
    for (const [err, msg, focus] of [
      [Object.assign(new Error('inativa'), { code: 403, errorCode: 'account_inactive' }), /vencida ou inativa/, 'submit'],
      [Object.assign(new Error(''), { code: 429 }), /limitou/, 'submit'],
      [new Error('Failed to fetch'), /indisponível/, 'submit'],
      [Object.assign(new Error('Código do provedor não encontrado. Confira os seis dígitos.'), { code: 403 }), /Código do provedor/, 'provider'],
    ]) {
      s = makeSurface(kind); s.fill(); s.reject(err);
      await s.submitForm();
      assert.equal(s.inputs.password.value, 'senha-sintetica',
        kind + ' preserva em ' + (err.errorCode || err.code || 'rede'));
      assert.equal(s.doc.activeElement, focus === 'submit' ? s.submit : s.inputs[focus]);
      assert.match(s.status(), msg);
    }
  }
  console.log('login 406 UX: Android/TV/MSX preservam em indisponível/406, ' +
    'limpam só em recusa/sucesso, retry sem redigitar; painel mostra perfis tentados');
})().catch(e => { console.error(e); process.exitCode = 1; });

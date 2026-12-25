'use strict';
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');
const html = execFileSync(process.env.PYTHON || 'python3',
  ['-c', 'from admin_v2_page import render; print(render())'], {encoding: 'utf8'});
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
const now = Math.floor(Date.now() / 1000);
const fixtures = Array.from({length: 60}, (_, i) => ({
  code: 'C' + String(i).padStart(9, '0'), name: 'Cliente ' + i,
  mac: '02:00:00:00:00:01', expires: now + 86400,
  platform: 'android_tv', platform_observed_at: now,
  last_seen_at: now - i, lists_count: 1,
}));
fixtures[59].pinned = true; fixtures[59].pin_order = 1;
fixtures[58].pinned = true; fixtures[58].pin_order = 2;
const nodes = new Map();
const node = id => {
  if (!nodes.has(id)) nodes.set(id, {innerHTML: '', textContent: '',
    querySelectorAll: () => [], querySelector: () => null});
  return nodes.get(id);
};
const ctx = vm.createContext({
  URLSearchParams, fixtures, console, setTimeout, clearTimeout,
  setInterval: () => 0, clearInterval() {},
  window: {addEventListener() {}, scrollY: 0, scrollTo() {}},
  history: {replaceState() {}, pushState() {}, back() {}},
  location: {pathname: '/admin', search: ''},
  document: {getElementById: node, addEventListener() {}},
});
vm.runInContext(script.replace(/load\(\)\.catch\(\(\)=>\{\}\);\s*$/, ''), ctx);
vm.runInContext("account={role:'reseller',group_id:1}; devices=fixtures; " +
  "filter='all'; query=''; groupFilter=''; clientPage=1;", ctx);

// Ordenação antes de paginar: fixados primeiro, na ordem em que fixaram.
const order = vm.runInContext('visibleClients().map(d=>d.code)', ctx);
assert.equal(order[0], fixtures[59].code);
assert.equal(order[1], fixtures[58].code);
assert.equal(order[2], fixtures[0].code);
assert.equal(order.slice(0, 48).includes(fixtures[59].code), true);

// Card: pin acessível, estado visual e alvo próprio.
const pinnedCard = vm.runInContext('clientCard(fixtures[59])', ctx);
assert.match(pinnedCard, /data-pinned="true"/);
assert.match(pinnedCard, /class="pinClient" data-client-action="pin" aria-pressed="true" aria-label="Desafixar cliente" title="Desafixar cliente"/);
const plainCard = vm.runInContext('clientCard(fixtures[0])', ctx);
assert.match(plainCard, /aria-pressed="false" aria-label="Fixar cliente" title="Fixar cliente"/);

// Busca continua respeitando o topo dentro do resultado filtrado.
vm.runInContext("query='cliente 5';", ctx);
const filtered = vm.runInContext('visibleClients().map(d=>d.code)', ctx);
assert.equal(filtered[0], fixtures[59].code);
vm.runInContext("query='';", ctx);

(async () => {
  // Sucesso otimista confirmado pelo servidor.
  vm.runInContext(`api=async(path,data)=>{globalThis.lastPost=[path,data];
    return {ok:true,code:data.code,pinned:data.pinned,pin_order:99}}`, ctx);
  await vm.runInContext('togglePin(fixtures[5])', ctx);
  assert.equal(fixtures[5].pinned, true);
  assert.equal(fixtures[5].pin_order, 99);
  assert.equal(JSON.stringify(ctx.lastPost), JSON.stringify(['clients',
    {action: 'pin', code: fixtures[5].code, pinned: true}]));
  // Erro do servidor reverte o estado otimista.
  vm.runInContext("api=async()=>{throw new Error('Cliente não autorizado')}", ctx);
  await vm.runInContext('togglePin(fixtures[6])', ctx);
  assert.equal(fixtures[6].pinned, false);
  assert.equal(fixtures[6].pin_order, null);
  console.log('Clientes fixados UI: ordem, paginação, card, sucesso e reversão OK');
})().catch(error => { console.error(error); process.exit(1); });

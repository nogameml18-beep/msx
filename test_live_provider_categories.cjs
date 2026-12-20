'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('server.py', 'utf8');
const helpers = source.split('function wvLiveCategoryEntry(')[1].split('function liveUnifiedGrid(')[0];
const context = vm.createContext({});
vm.runInContext('function wvLiveCategoryEntry(' + helpers, context);
for (const [id, display] of [
  ['| HBO / + &', 'HBO / + &'],
  ['| Filmes Legendados', 'Filmes Legendados'],
  ['CANAIS | 4K UHD', 'CANAIS | 4K UHD']
]) {
  const entry = context.wvLiveCategoryEntry({id, name: id});
  assert.equal(entry.name, display);
  assert.equal(entry.id, id);
  assert.equal(entry.rawName, id);
  assert.notEqual(entry.key, 'all');
  assert.equal(JSON.parse(JSON.stringify({category: entry.id})).category, id);
}
const xtream = context.wvLiveCategoryEntry({id: 7, name:'| Filmes Legendados'});
assert.equal(xtream.id, '7');
assert.equal(xtream.name, 'Filmes Legendados');
const promo = {key:'provider', name:'| Filmes e Séries sempre atualizado...'};
const another = {key:'message', name:'Aviso: leia antes de assistir'};
const real = {key:'real', name:'HBO'};
assert.equal(context.wvLiveInitialChannel([promo, another, real], 'provider'), real);
assert.equal(context.wvLiveInitialChannel([promo, another], 'provider'), null);
assert.equal(context.wvLiveInitialChannel([real, {key:'last', name:'Canal Horizonte'}], 'last').name, 'Canal Horizonte');
console.log('Live category identity, punctuation and non-promotional preview checks passed.');

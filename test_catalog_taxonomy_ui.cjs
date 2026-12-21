const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');

const html = execFileSync(process.env.WV_PYTHON || 'python',
  ['-c', "import server; print(server.ASSETS['msx-tv.html'])"], {encoding:'utf8', maxBuffer:4*1024*1024});
const start = html.indexOf('function wvLiveCategoryEntry(');
const end = html.indexOf('function wvLiveInitialChannel(',start);
assert(start >= 0 && end > start, 'rendered category helpers exist');
const ctx = vm.createContext({});
vm.runInContext(html.slice(start,end),ctx);
const row = ctx.wvLiveCategoryEntry({id:'| HBO / + &', name:'| HBO / + &',cat_key:'opaque', count:17});
assert.equal(row.name,'HBO / + &');
assert.equal(row.rawName,'| HBO / + &');
assert.equal(row.id,'| HBO / + &');
assert.equal(row.catKey,'opaque');
assert.equal(row.providerCount,17);
assert.equal(ctx.wvCategoryLabel('CANAIS | 4K UHD'),'CANAIS | 4K UHD');
assert(html.includes('display_name:wvCategoryLabel(g.category),cat_key:g.cat_key,count:g.count'));
console.log('Catalog category key, count and presentation remain independent');

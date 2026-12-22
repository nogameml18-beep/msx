'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('server.py','utf8');
const context={
  msxCinema:true,
  homeIdentity:i=>i.title,
  homeUnique:rows=>rows.filter((r,n)=>rows.findIndex(x=>x.title===r.title)===n),
  wvLinearCategory:name=>name==='Ao Vivo',
  msxRestrictedLabel:name=>name==='Adulto'
};
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('function homeRefId('),source.indexOf('function homeRequest(')),context);
const movies=Array.from({length:18},(_,n)=>({kind:'movie',id:String(n+1),title:'Filme '+n,poster_url:'/art/'+n,poster_available:n<2}));
const live={kind:'live',id:'live',title:'Canal',poster_url:'/art/live',poster_available:true};
const noImage={kind:'movie',id:'empty',title:'Sem imagem',poster_available:true};
const refs=movies.map(x=>x.id);
let plan=context.homeShelfPlan({top:['1','2','live','unknown'],hero_candidates:['1','3','empty','live','1'],releases:refs,recently_added:refs,categories:[{name:'Real | Filmes',items:refs},{name:'Ao Vivo',items:['live']},{name:'Adulto',items:refs}]},movies.concat(live,noImage),'movie');
assert.equal(plan.top.length,10);
assert.ok(plan.top.every(x=>x.kind==='movie'));
assert.equal(plan.hero.length,1);
assert.equal(plan.hero[0].id,'1');
assert.equal(plan.releases.length,15);
assert.equal(plan.recent.length,15);
assert.equal(plan.categories.length,1);
assert.equal(plan.categories[0].name,'Real | Filmes');
assert.equal(plan.categories[0].rows.length,15);
assert.equal(context.homeShelfPlan(null,movies,'movie'),null);
assert.doesNotMatch(fs.readFileSync('tv_parity_home.py','utf8'),/xtream\/top/);
console.log('Premium Home: verified Hero, real rankings, validated category/release refs');

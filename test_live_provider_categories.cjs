'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('server.py', 'utf8');
const WV_CLIENT_PAGE = Number(/var WV_CLIENT_PAGE=(\d+)/.exec(source)[1]);
assert.ok(WV_CLIENT_PAGE>=24&&WV_CLIENT_PAGE<=40);
const helpers = source.split('function wvLiveCategoryEntry(')[1].split('function liveUnifiedGrid(')[0];
const context = vm.createContext({});
const restrictedLabel=source.slice(source.indexOf('function msxRestrictedLabel('),source.indexOf('function msxFamilyItem('));
vm.runInContext(restrictedLabel+'function wvLiveCategoryEntry(' + helpers, context);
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

// Exercise the grid's actual paging, grouping and counter code. Simulate a
// temporary failure on page two so a retry cannot duplicate the first page.
async function exerciseGrid() {
  const names = ['| HBO','| Filmes Legendados','CANAIS | 4K UHD','| HBO / + &','HBO'];
  const cats = names.map(name => context.wvLiveCategoryEntry({id:name,name}));
  const buttons = Object.create(null);
  for(const key of ['all', ...cats.map(cat => cat.key)]) buttons[key]={_wvCount:{textContent:''}};
  const calls = [];
  const data = Object.create(null);
  const grid = vm.createContext({
    cats,data,allCat:{id:null,key:"all",rawName:"Todos",synthetic:true},catButtons:buttons,byKey:Object.create(null),totalUnified:0,
    shell:{querySelector:()=>null},session:{extras:{},choices:{}},
    token:'local',version:'v',direct:false,valid:()=>true,itemKey:i=>i.seq,
    WV_CLIENT_PAGE,loadedCategoryKeys:[],
    categoryTimer:0,categoryRunning:false,categoryCoolingUntil:0,categoryQueue:[],mode:'all',
    catalogRows:()=>Object.values(data).flat(),clearTimeout:()=>{},
    setTimeout:fn=>fn(),
    boundedCheck: async (path,args)=>{
      assert.equal(path,'catalog/page');
      const {category,after,limit}=JSON.parse(JSON.stringify(args));
      assert.equal(limit,WV_CLIENT_PAGE);
      if(category==null)return {version:'v',items:[{kind:'live',name:'Canal agregado HD',seq:100,category:'HBO',station_key:'CANAL AGREGADO'}],count:51,source_count:92,next:1,live_index:true};
      const index=names.indexOf(category);
      assert.ok(index>=0);
      calls.push([category,after]);
      if(calls.length===2)throw {code:503};
      const name='Canal '+index+(after?' SD':' HD');
      return {version:'v',items:[{kind:'live',name,seq:index*2+after,category}],next:after?null:1};
    }
  });
  const section=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
  vm.runInContext(section('function wvLiveCatalogRequest(','function liveUnifiedGrid(')+
    section('/* BEGIN LIVE UNIFIED GROUPING */','/* END LIVE UNIFIED GROUPING */')+
    section('function liveUnifiedGroupKey(i)','function liveUnifiedScoped(')+
    section('function forceKey(r)','function liveFavs()')+
    section('function updateCounts(){\n  Object.keys(catButtons)','function catButton(key,name)')+
    section('function pumpCategories(){','function populateAll()'),grid);
  for(const cat of cats){
    const rows=await grid.load(cat);
    assert.equal(rows.length,1,'only the requested page loads');
    assert.ok(rows.every(r=>r.group===cat.rawName&&r.category===cat.id));
    assert.equal(buttons[cat.key]._wvCount.textContent,'1');
    if(cat===cats[0]){
      assert.deepEqual(calls,[['| HBO',0]],'first page does not dispatch the next cursor');
      const next=await grid.load(cat,true,1);
      assert.equal(next.length,1);
      assert.match(next[0].name,/SD$/);
    }
  }
  assert.deepEqual(calls.slice(0,3),[['| HBO',0],['| HBO',1],['| HBO',1]]);
  assert.equal(Object.keys(data).length,4);
  assert.equal(buttons.all._wvCount.textContent,'','not a fake total for a partial window');
  await grid.load(grid.allCat);
  assert.equal(buttons.all._wvCount.textContent,'51','server count remains exact even though only one window is loaded');
  // An authorization error and a catalog change must never trigger a second call.
  for (const code of [403,429]) {
    let active=true,attempts=0;
    grid.setTimeout=(fn,ms)=>{assert.equal(ms,2500);active=false;fn()};
    grid.boundedCheck=async()=>{attempts++;throw {code,liveWait:2500}};
    await assert.rejects(grid.wvLiveCatalogRequest('xtream/categories',{},10000,()=>active),
      error=>error.code===code);
    assert.equal(attempts,1);
  }
  for(const name of ['⚠ | AVISO DO PROVEDOR','★ Filmes & séries sempre atualizados','[PUBLICIDADE]']){
    assert.equal(context.wvLiveInitialChannel([{key:'last',name},real],'last'),real);
  }
}
exerciseGrid().catch(e=>{console.error(e);process.exitCode=1});

const vod = vm.createContext({auth:'local',version:'v',kind:'movie',sortKeys:['az'],
  effectiveSort:()=>0,byCategory:{},categoryIndex:new Map(),term:'',WV_CLIENT_PAGE});
vm.runInContext(source.slice(source.indexOf('function pageParams(offset){'),
  source.indexOf('function loadPage(offset){',source.indexOf('function pageParams(offset){'))),vod);
for (const kind of ['movie','series']) {
  vod.kind=kind;
  const name='| Cinema / Ação + Sci-Fi & Drama | 4K';
  vod.selected='group:'+name;
  assert.equal(context.wvCategoryLabel(name),'Cinema / Ação + Sci-Fi & Drama | 4K');
  vod.categoryIndex.set(name,{cat_key:'cat:'+kind});
  const request=JSON.parse(JSON.stringify(vod.pageParams(0)));
  assert.equal(request.category,name);
  assert.equal(request.cat_key,'cat:'+kind);
  assert.equal(request.limit,WV_CLIENT_PAGE);
}

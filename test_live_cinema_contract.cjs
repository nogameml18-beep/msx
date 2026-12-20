const assert = require('node:assert/strict');
const source = require('node:fs').readFileSync('server.py', 'utf8');
assert.match(source, /wvLiveCategorySheet/);
assert.match(source, /wvLiveDrawerProgram/);
assert.match(source, /wvLiveDrawerLogo/);
assert.match(source, /payload\.liveInfo/);
assert.match(source, /__wvOnNativeLiveAction/);
const vm = require('node:vm');
const bridge = source.slice(source.indexOf('var androidPlayback=null'), source.indexOf('function play(i,openStarted)'));
const item = {kind:'live'};
const calls = [];
const native = {
  hasNativePlayer:()=>true, hasNativeLiveInfo:()=>true,
  openNativePlayer(json) { calls.push(JSON.parse(json)); return true; }
};
const context = vm.createContext({
  window:{WhoVisionNative:native},URL,location:{href:'https://example.test/tv'},
  document:{activeElement:null},wvMsxHost:false,active:true,profileDevice:'a',profileId:'b',rev:1,token:'c',
  liveInfoSnapshot:{scope:{},rows:{}},sameLiveInfoScope:()=>true,
  liveProgramWindow:()=>({current:{title:'Notícias',start:30,end:60},next:[{title:'Cinema'}]}),
  favorite:()=>true,toggleFav:i=>calls.push(['favorite',i]),liveUnifiedRelease(){},
  liveUnifiedView:{valid:()=>true,refresh(){},nativeReturn:(i,r)=>calls.push([r,i])}
});
vm.runInContext(bridge,context);
assert.equal(context.nativeTvPlayback('/stream','Canal',item),true);
assert.deepEqual(calls[0].liveInfo,{now:'Notícias',next:'Cinema',startsAtMs:30000,endsAtMs:60000,favorite:true});
context.window.__wvOnNativeLiveAction('favorite');
context.window.__wvOnNativePlayerClosed(JSON.stringify({reason:'schedule'}));
assert.deepEqual(calls.slice(1),[['favorite',item],['schedule',item]]);
context.window.__wvOnNativeLiveAction('favorite');
assert.equal(calls.length,3,'stale callbacks cannot mutate favorites');
delete native.hasNativeLiveInfo;
assert.equal(context.nativeTvPlayback('/stream','Canal',item),true);
assert.equal(calls[3].liveInfo,undefined);
const cloud = source.slice(source.indexOf('var liveCloudWrites='),source.indexOf('function laterRead()',source.indexOf('var liveCloudWrites=')));
const cloudCalls=[];
const favs={};
const liveCard={kind:'live',version:'revision',direct:true,id:5,category:1,name:'Canal'};
const mock=vm.createContext({
  active:true,token:'session',profileDevice:'device',profileId:'profile',rev:'revision',v3:{version:'revision'},
  liveUnifiedGroupKey:i=>i.name, liveFavoriteKeys:i=>[i.name],
  favs,favorite:i=>!!favs[i.name],profileKey:k=>k,localWrite(){},
  boundedCheck:(route,body)=>{cloudCalls.push([route,body]);return Promise.resolve({entries:[{item:liveCard,favorite:true}]})}
});
vm.runInContext(cloud,mock);
(async()=>{
  mock.wvLiveCloudFavoriteWrite(liveCard,true);
  mock.wvLiveCloudFavoriteWrite(liveCard,false);
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(cloudCalls.map(([route,b])=>[route,b.action,b.favorite,b.id]),[
    ['live/favorites','set',true,'5'], ['live/favorites','set',false,'5']
  ]);
  mock.wvLiveCloudFavoriteSync({valid:()=>true,refresh(){}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(favs.Canal,liveCard);
  delete favs.Canal;
  mock.wvLiveCloudFavoriteSync({valid:()=>true,refresh(){}});
  mock.profileId='another';
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(favs,{},'late cloud hydration cannot write into another profile');
})().catch(error=>{console.error(error);process.exitCode=1});

const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const vm=require('node:vm');

const bundles=JSON.parse(execFileSync('python',['-c','import json,server; print(json.dumps([server.ASSETS["msx-tv.html"],server.ASSETS["msx-cinema.html"]]))'],{maxBuffer:20*1024*1024}));
const moduleCode=bundles.map(html=>/\/\* BEGIN PROFILE CLOUD \*\/([\s\S]+?)\/\* END PROFILE CLOUD \*\//.exec(html)[1]);
assert.equal(moduleCode[0],moduleCode[1]);
assert.doesNotMatch(moduleCode[0],/=>|\?\.|\?\?/);
const clone=x=>JSON.parse(JSON.stringify(x));
const movie={kind:'movie',version:'rev1',seq:72,name:'Filme de teste',group:'Cinema',category:'Cinema',id:72};
const older={position:5,duration:180,completed:false}, mid={position:35,duration:180,completed:false};
const clear=()=>new Promise(resolve=>setImmediate(resolve));

function mockAccount(){
 let account='conta-validada', stamp=1000,records={};
 const identify=p=>[p.kind,p.profile,p.item&&p.item.seq||p.key||''].join(':');
 function external(p){const key=identify(p);records[key]={...clone(p),key:p.item?'ref-'+p.item.seq:'',updated_at:++stamp}}
 return {external,reset(){account='nova-conta';records={}}, records:()=>Object.values(records),
  exec(method,body){
   if(method==='PATCH'){
    if(body.account!==account)return {status:409};
    for(const p of body.changes){
     let key=identify(p);
     if(p.value===null&&p.key)key=Object.keys(records).find(k=>records[k].kind===p.kind&&records[k].profile===p.profile&&records[k].key===p.key);
     const winner=records[key];
     if((winner&&winner.updated_at||null)!==p.base_updated_at)continue;
     const item=p.item?{...movie,...p.item}:winner&&winner.item;
     records[key]={kind:p.kind,profile:p.profile,key:item?'ref-'+item.seq:'',value:clone(p.value),updated_at:++stamp,item};
    }
   }
   return {status:200,body:{account,records:Object.values(records)}}
  }
 }
}
function app(code,server,device,existing={},options={}){
 const storage=clone(existing),calls=[],refresh=[];
 let fault=options.offline;
 const ctx=vm.createContext({window:{addEventListener(){}},document:{addEventListener(){}},navigator:{userAgent:options.ua||'AFTM MSX',platform:'Linux'},
  Date,Promise,Array,JSON,Number,Math,Object,setTimeout:()=>17,clearTimeout(){},token:'test-token',profileDevice:device,profileId:'principal',profiles:[{id:'principal',name:'Principal',avatar:0}],avatarColors:[1,2,3,4,5,6],
  rev:'rev1',v3:{version:'rev1'},active:true,items:[],licenseInfo:{},playing:true,cinemaOnly:false,
  wvFreshUrl:url=>url+'&_ts=170001&_n=1',localRead:(k,fallback)=>storage[k]===undefined?fallback:clone(storage[k]),
  localWrite:(k,v)=>{storage[k]=clone(v);return true},resumeKey:i=>'m|'+i.version+'|'+i.seq,itemKey:i=>'v3|'+i.version+'|'+i.seq,homeApplySavedArt(){},
  defaultProfile:()=>({id:'principal',name:'Principal',avatar:0}),normalizeProfiles:p=>p,
  persistProfiles(){},loadProfileFavorites(){},updateProfileShortcut(){},applyScreen(){},favs:{},
  fetch(url,opts){
   assert.match(url,/^\/api\/device\/profile-cloud\?version=rev1&/);
   assert.equal(opts.headers.Authorization,'Bearer test-token');
   assert.ok(!url.includes('test-token'));
   const method=opts.method, body=opts.body?JSON.parse(opts.body):undefined;
   calls.push({method,body});
   if(fault)throw Error('offline');
   const reply=server.exec(method,body);
   return Promise.resolve({ok:reply.status===200,status:reply.status,json:()=>Promise.resolve(clone(reply.body))})
  }
 });
 vm.runInContext(code,ctx);
 ctx.wvCloudRefreshUI=(...args)=>refresh.push(args);
 return {ctx,storage,calls,refresh,setOffline(v){fault=v},
  async run(){ctx.wvProfileCloudTimer=0;ctx.wvCloudSync();await clear()}
 }
}

(async()=>{
 const remote=mockAccount();
 const empty=app(moduleCode[0],remote,'empty');
 await empty.run(); await empty.run();
 assert.deepEqual(empty.calls.map(c=>c.method),['GET'],'zerado não cria Principal implícito nem snapshot');
 assert.equal(remote.records().length,0,'conta vazia permanece vinculável enquanto estiver esperando a configuração');
 const first=app(moduleCode[0],remote,'tv');
 await first.run();
 first.ctx.wvCloudAdd('profile','kids',null,{name:'Cinema',avatar:2});
 first.ctx.wvCloudAdd('settings','principal',null,{buffer:'stable',timing:true});
 first.ctx.wvCloudAdd('favorite','principal',movie,true);
 first.ctx.wvCloudCheckpoint({...movie,url:'https://secret.invalid/internal?token=secret'},35,180,false,true);
 await first.run();
 assert.equal(first.calls.at(-1).body.changes.length,4);
 assert.doesNotMatch(JSON.stringify(first.calls),/secret.invalid|test-token/);
 const joined=app(moduleCode[1],remote,'mobile');
 await joined.run();await joined.run();
 assert.deepEqual(joined.calls.map(c=>c.method),['GET']);
 assert.equal(joined.storage['wv_resume_v1:mobile:principal']['m|rev1|72'].position,35);
 assert.equal(joined.storage['wv_favs:mobile:principal']['v3|rev1|72'].name,'Filme de teste');
 assert.equal(joined.storage['wv_settings_v1:mobile:principal'].buffer,'stable');
 assert.ok(joined.ctx.profiles.some(p=>p.id==='kids'&&p.name==='Cinema'));
 // A stale local update cannot overwrite a checkpoint updated from another
 // device while this client was offline. No maximum-position merge either:
 // seeking backwards is an intentional newer checkpoint.
 remote.external({kind:'progress',profile:'principal',item:movie,value:{position:16,duration:180,completed:false}});
 joined.ctx.wvCloudAdd('progress','principal',movie,older);
 await joined.run();
 assert.equal(joined.storage['wv_resume_v1:mobile:principal']['m|rev1|72'].position,16);
 assert.equal(remote.records().find(r=>r.kind==='progress').value.position,16);
 // Wipe the local device again and restore; don't replay old local changes
 // or resurrect an explicit removal on an already-empty client.
 const wiped=app(moduleCode[0],remote,'tv');
 await wiped.run();
 assert.equal(wiped.storage['wv_resume_v1:tv:principal']['m|rev1|72'].position,16);
 wiped.ctx.wvCloudRemoveHistory(movie);
 await wiped.run();
 assert.deepEqual(wiped.storage['wv_resume_v1:tv:principal'],{});
 const afterDelete=app(moduleCode[1],remote,'mobile');
 await afterDelete.run();
 assert.equal(afterDelete.storage['wv_resume_v1:mobile:principal'],undefined);
 assert.deepEqual(afterDelete.calls.map(c=>c.method),['GET']);
 // If a device switches to a different authorized account, restore the
 // new account without transferring any cached records from its old one.
 const beforeRelink=app(moduleCode[0],remote,'linked');
 await beforeRelink.run();
 beforeRelink.ctx.wvCloudAdd('progress','principal',movie,mid);
 remote.reset(); beforeRelink.ctx.wvProfileCloud.last=0;
 await beforeRelink.run();
 assert.equal(beforeRelink.ctx.wvProfileCloud.revalidate,true);
 beforeRelink.ctx.wvProfileCloud.errorUntil=0;await beforeRelink.run();await beforeRelink.run();
 assert.deepEqual(beforeRelink.storage['wv_favs:linked:principal'],{});
 assert.equal(remote.records().length,0);
 assert.equal(beforeRelink.storage['wv_profile_cloud_account:linked'],'nova-conta');
 const outside=app(moduleCode[0],remote,'unsupported',{}, {ua:'MSX Roku'});
 await outside.run();assert.deepEqual(outside.calls,[]);
 console.log('Profile cloud: login vazio, perfis/favoritos/progresso, CAS, remoção e revínculo validados');
})().catch(e=>{console.error(e);process.exitCode=1});

const {execFileSync} = require('node:child_process');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const html = execFileSync('python',['-c','import server;print(server.ASSETS["msx-tv.html"])'],{encoding:'utf8'});
const source = html.split('/* BEGIN ANDROID INSTALLATION APPROVAL */')[1].split('/* END ANDROID INSTALLATION APPROVAL */')[0];

function scenario(options={}) {
 let time=100000, requests=[], scheduled=new Map(), secretWrites=[], waiting=[], highlighted=false, appOpened=0, next=0;
 let form={}, fields={}, local={};
 let context=vm.createContext({
  Date:{now:()=>time}, Uint8Array, location:{protocol:options.http?'http:':'https:'}, document:{hidden:false},
  AbortController, browser:null, window:{btoa:s=>Buffer.from(s,'latin1').toString('base64'),
   crypto:options.noCrypto?undefined:{getRandomValues(array){array.fill(23);return array}}},
  androidNativeMac:options.msx?'':'06:D5:D4:BB:50:70', token:'', active:false, androidPendingToken:'', cinemaExitCommitted:false, bootRemoteExit:false,
  wvMac:str=>str, wvStorageRead:(_,key)=>local[key]||'',
  wvStorageSave:(_,key,val)=>{if(!options.storageDenied)local[key]=val;secretWrites.push(key);return !options.storageDenied},
  wvStorageDrop:(_,key)=>delete local[key],
  $:id=>id==='wvAndroidEntryForm'?form:id==='wvAndroidEntry'?{classList:{toggle:(_,value)=>highlighted=value}}:fields[id],
  bootAndroidIdentity:()=>({platform:'android_mobile'}), bootPlatform:identity=>identity.platform, wvSaveDeviceToken:()=>{}, bootBind:()=>{}, androidEntryFeedback:()=>{}, sync:()=>appOpened++,
  setTimeout:(fn,t)=>{const id=++next;scheduled.set(id,{fn,at:time+t});return id},
  clearTimeout:id=>scheduled.delete(id),
  fetch:(url,init)=>{requests.push({url,body:JSON.parse(init.body),options:init});
   return new Promise(resolve=>waiting.push(resolve))},
 });
 vm.runInContext(source,context);
 return {context, requests, form, fields, local, secretWrites, approval:context.androidInstallApproval,
  respond:d=>waiting.shift()({ok:true,json:()=>Promise.resolve(d)}),
  get opened(){return appOpened}, get highlighted(){return highlighted},
  advance(ms){time+=ms; for(const [id,{fn,at}] of scheduled){if(at<=time){scheduled.delete(id);fn()}}}};
}
const settled=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 for(const flags of [{http:true},{msx:true},{noCrypto:true}]){
  const s=scenario(flags);s.approval.tick();await settled();
  assert.equal(s.requests.length,0);
 }
 const s=scenario({storageDenied:true});
 s.approval.tick();s.approval.tick();await settled();
 assert.equal(s.requests.length,1);
 assert.equal(s.requests[0].url,'/api/android/device/approval');
 const base=s.requests[0].body;
 assert.deepEqual(base,{action:'request',native_mac:'06:D5:D4:BB:50:70',platform:'android_mobile',
  installation_key:Buffer.alloc(32,23).toString('base64url')});
 assert.equal(s.requests[0].options.cache,'no-store');
 s.respond({state:'pending',identify_until:107000,identify_for_ms:7000});await settled();
 assert.equal(s.opened,0);assert.equal(s.highlighted,true);
 s.approval.tick();await settled();assert.equal(s.requests.length,1);
 s.advance(5100);s.context.document.hidden=true;s.approval.clearHighlight();s.approval.tick();await settled();
 assert.equal(s.highlighted,false);assert.equal(s.requests.length,1);
 s.context.document.hidden=false;s.approval.tick();await settled();
 assert.deepEqual(s.requests[1].body,{...base,action:'poll'});
 s.form._wvEditingUntil=200000;
 s.respond({state:'approved',token:'A'.repeat(43),code:'123ABC456D',mac:base.native_mac});await settled();assert.equal(s.opened,0);
 s.form._wvEditingUntil=0;s.advance(4600);s.approval.tick();await settled();
 s.respond({state:'approved',token:'B'.repeat(43),code:'123ABC456D',mac:base.native_mac});await settled();assert.equal(s.opened,1);
 s.advance(10000);s.approval.tick();await settled();assert.equal(s.requests.length,3);

 const provisional=scenario();
 provisional.context.token='existing-pending-token';
 provisional.approval.tick();await settled();
 assert.equal(provisional.requests.length,0,'an unchecked/active token must not join approval');
 provisional.context.androidPendingToken=provisional.context.token;
 provisional.form._wvEditingUntil=200000;
 provisional.approval.tick();await settled();
 assert.equal(provisional.requests.length,1,'a verified pending token and an edited form still send the request');
 provisional.respond({state:'pending',request_id:'id'});
 await settled();

 const denied=scenario();
 denied.local.wv_android_installation_logout_v1=base.native_mac;
 denied.approval.tick();await settled();assert.equal(denied.requests.length,0);
 denied.approval.manualConnected();denied.approval.tick();await settled();
 denied.approval.logout();
 denied.respond({state:'approved',token:'C'.repeat(43),code:'123ABC456D',mac:base.native_mac});
 await settled();assert.equal(denied.opened,0);
 assert.equal(denied.local.wv_android_installation_logout_v1,base.native_mac);
 console.log('Android install approval: entropy, memory-only fallback, no duplicate requests, visibility, visible identify, login and logout guards passed');
})().catch(err=>{console.error(err);process.exitCode=1});

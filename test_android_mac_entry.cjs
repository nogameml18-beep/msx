const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');

const source=fs.readFileSync('server.py','utf8');
const admin=fs.readFileSync('admin_v2_page.py','utf8');
assert.doesNotMatch(source,/\/api\/android\/device\/approval|\/api\/admin\/android-pairing|android_installation_entry|android_installation_admin/);
assert.doesNotMatch(source,/Pedido\s*\+label\s*\+.*Aguardando aprovação/);
assert.doesNotMatch(admin,/Gerenciar vínculo Android|installationHelp|Aprovar aparelho Android/);

const start=source.indexOf('function androidPersistedSession(payload){');
const end=source.indexOf('function androidCopyMac(output){',start);
assert.ok(start>=0&&end>start,'Android cold-start source is present');
const block=source.slice(start,end);

function fixture(){
 const requests=[],pending=[],timers=new Map(),storage={};
 let timerId=0,feedback='',opens=0,binds=0,linkedTitle='',manual=0;
 const form={_wvSubmitting:false};
 const ctx=vm.createContext({
  Promise,Date,JSON,Math,RegExp,location:{protocol:'https:'},document:{hidden:false},
  androidNativeMac:'06:D5:D4:BB:50:70',androidEntryFlight:false,androidResumeNext:0,
  androidRecoverLink:false,token:'',active:false,cinemaExitCommitted:false,
  wvStorageRead:(_,key)=>storage[key]||'',wvStorageSave:(_,key,value)=>{storage[key]=value;return true},
  wvStorageDrop:(_,key)=>{delete storage[key]},wvSaveDeviceToken:()=>{},
  wvMac:value=>value,bootBind:()=>{binds++},sync:()=>{opens++},
  show:(id,visible)=>{if(id==='activation'&&visible)manual++},
  wvLinkedClear:()=>{linkedTitle=''},wvLinkedWaiting:(_message,_detail,title)=>{linkedTitle=title},
  androidEntryFeedback:value=>{feedback=value},
  $:id=>id==='wvAndroidEntryForm'?form:null,
  setTimeout:(fn,delay)=>{const id=++timerId;timers.set(id,{fn,delay});return id},
  clearTimeout:id=>timers.delete(id),
  fetch:(url,options)=>{requests.push({url,options,body:JSON.parse(options.body)});
   return new Promise(resolve=>pending.push(resolve))}
 });
 vm.runInContext(block,ctx);
 return {ctx,requests,pending,timers,storage,form,
  respond(status,body){const resolve=pending.shift();assert.ok(resolve,'request is pending');
   resolve({ok:status>=200&&status<300,status,headers:{get:()=>null},json:()=>Promise.resolve(body)})},
  get opens(){return opens},get binds(){return binds},get feedback(){return feedback},
  get linkedTitle(){return linkedTitle},get manual(){return manual}};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));

(async()=>{
 const app=fixture();
 app.ctx.androidEntryStart();
 app.ctx.androidEntryStart();
 assert.equal(app.requests.length,1,'entry requests are deduplicated while in flight');
 assert.equal(app.requests[0].body.action,'resume');
 app.respond(401,{});await tick();await tick();
 assert.equal(app.requests.length,2);
 assert.deepEqual(app.requests[1].body,{action:'open',native_mac:'06:D5:D4:BB:50:70'});
 app.respond(200,{token:'A'.repeat(43),code:'123ABC456D',mac:'06:D5:D4:BB:50:70'});
 await tick();await tick();
 assert.equal(app.ctx.token,'A'.repeat(43));
 assert.equal(app.binds,1);
 assert.equal(app.opens,1);

 const denied=fixture();
 denied.ctx.androidEntryStart();
 denied.respond(401,{});await tick();await tick();
 denied.respond(403,{state:'blocked',message:'Dispositivo bloqueado no painel.'});
 await tick();await tick();
 assert.equal(denied.opens,0);
 assert.match(denied.feedback,/bloqueado/);
 assert.equal([...denied.timers.values()][0].delay,15000);
 const outage=fixture();
 outage.ctx.androidEntryStart();
 outage.respond(503,{});await tick();await tick();
 assert.equal(outage.requests.length,1,'transient resume outage is not definitive denial');
 assert.equal(outage.opens,0,'no authenticated catalogue was granted');
 assert.equal(outage.manual,0,'do not send a native user to the provider form on a transient failure');
 assert.equal(outage.linkedTitle,'Verificando dispositivo');
 assert.equal([...outage.timers.values()][0].delay,15000);
 console.log('Android fixed-MAC entry: resume/open, deduplication, authorized session, transient recovery and blocked denial passed');
})().catch(error=>{console.error(error);process.exitCode=1});

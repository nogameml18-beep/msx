const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const raw=fs.readFileSync('server.py','utf8').split('\n').find(l=>l.startsWith("ASSETS['tv.html'] = "));
const html=JSON.parse(raw.slice("ASSETS['tv.html'] = ".length));
const js=html.split('<script>')[1].split('</script>')[0];
new vm.Script(js);
// Keep isolated VM fixtures wired to the actual UI helpers used by the player.
const loadingHelpers=js.slice(js.indexOf('function mediaLoadingState('),js.indexOf('function bufferProfile('));
assert.ok(loadingHelpers.includes('function beginFullLoading('));
const diagnostic=vm.createContext({});vm.runInContext(js.slice(js.indexOf('function diagnosticReason('),js.indexOf('function technicalSettings(')),diagnostic);
const legacyHardware=vm.createContext({});vm.runInContext(js.slice(js.indexOf('function legacyFireStick('),js.indexOf('function attachMedia(')),legacyHardware);
assert.ok(legacyHardware.legacyFireStick('Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LMY47O)'));
assert.ok(legacyHardware.vodDecodeMessage(3,false,'AFTM').includes('1080p'));
assert.ok(legacyHardware.vodDecodeMessage(4,false,'AFTM').includes('SDR'));
for(const ua of ['AFTMM','AFTM123','AFTKA','LG webOS','Samsung Tizen','']){assert.ok(!legacyHardware.legacyFireStick(ua));assert.ok(!legacyHardware.vodDecodeMessage(3,false,ua).includes('2014'))}
assert.ok(!legacyHardware.vodDecodeMessage(2,false,'AFTM').includes('2014'));
assert.ok(!legacyHardware.vodDecodeMessage(3,true,'AFTM').includes('2014'));
console.log('WV_LEGACY_AFTM_GUIDANCE PASS');
const quality=(mode,live,ua,high)=>JSON.parse(JSON.stringify(legacyHardware.hlsVodQuality({quality:mode},live,ua,high)));
assert.deepEqual(quality('auto',false,'LG webOS',true),{capLevelToPlayerSize:true});
assert.deepEqual(quality('uhd',false,'Samsung Tizen',true),{capLevelToPlayerSize:false,videoPreference:{preferHDR:true}});
assert.deepEqual(quality('uhd',false,'Android TV',false),{capLevelToPlayerSize:false});
assert.deepEqual(quality('uhd',true,'Android TV',true),{capLevelToPlayerSize:true});
assert.deepEqual(quality('uhd',false,'AFTM',true),{capLevelToPlayerSize:true});
assert.ok(diagnostic.diagnosticReport({format:'HLS.js',quality:'uhd',sourceRange:'PQ',width:3840,height:2160}).includes('não comprova saída HDR'));
assert.ok(!diagnostic.diagnosticReport({format:'HLS.js',sourceRange:'https://private.invalid'}).includes('private'));
console.log('WV_UHD_HDR_POLICY PASS');
assert.equal(diagnostic.localHdrDisplayHint(),'não consultável');
diagnostic.matchMedia=q=>({matches:q==='(dynamic-range: high)'});assert.equal(diagnostic.localHdrDisplayHint(),'alta faixa dinâmica declarada');
diagnostic.matchMedia=q=>({matches:q==='(dynamic-range: standard)'});assert.equal(diagnostic.localHdrDisplayHint(),'faixa padrão declarada');
diagnostic.matchMedia=()=>{throw Error('private')};assert.equal(diagnostic.localHdrDisplayHint(),'não consultável');
console.log('WV_HDR_DISPLAY_HINT PASS');

const codecReport=diagnostic.localDecodeCapabilities({canPlayType(type){if(type.includes('avc1'))return 'probably';if(type.includes('hvc1'))return 'maybe';if(type.includes('dvhe'))throw Error('https://private.invalid');return ''}});assert.ok(codecReport.includes('AVC/H.264: provável'));assert.ok(codecReport.includes('HEVC Main 10: possível'));assert.ok(codecReport.includes('Dolby Vision perfil 5: não consultável'));assert.ok(codecReport.includes('Dolby Vision perfil 8: não declarado'));assert.ok(codecReport.includes('não é teste de reprodução'));assert.ok(!/private|https:/.test(codecReport));console.log('WV_LOCAL_CODEC_HINTS PASS');
const report=diagnostic.diagnosticReport({format:'HTML5',failure:'FORMAT',openMs:500,waits:2,mode:'stable',live:false,stallMs:100,maxBufferAhead:4,width:1920,height:1080,url:'https://secret.invalid/user/password',token:'private-token',title:'private-title'});assert.ok(report.includes('WV-FORMAT'));assert.ok(report.includes('1920 × 1080'));assert.ok(!/secret|private|https:/.test(report));assert.ok(diagnostic.diagnosticReport({format:'https://private.invalid',failure:'__proto__'}).includes('Não identificado'));assert.ok(diagnostic.diagnosticReport({}).includes('Nenhuma reprodução'));assert.ok(diagnostic.diagnosticReport({format:'HTML5',mode:'__proto__'}).includes('Modo de buffer: Normal'));
const bounded=vm.createContext({Promise,Error,setTimeout,clearTimeout,AbortController,post:()=>new Promise(()=>{})});vm.runInContext(js.slice(js.indexOf('function boundedCheck('),js.indexOf('var entryAwaiting=')),bounded);
(async()=>{await assert.rejects(bounded.boundedCheck('status',{},5),e=>e.timeout===true);bounded.post=()=>Promise.resolve({status:'active'});assert.equal((await bounded.licenseCheck({})).status,'active');bounded.post=()=>Promise.reject(Object.assign(new Error('Dispositivo não registrado'),{code:401}));await assert.rejects(bounded.licenseCheck({}),e=>e.invalidDevice===true);bounded.post=()=>Promise.reject(Object.assign(new Error('Falha temporária'),{code:401}));await assert.rejects(bounded.licenseCheck({}),e=>!e.invalidDevice);console.log('Bounded license checks and explicit registration rejection passed')})().catch(e=>{console.error(e);process.exitCode=1});
const configContext=vm.createContext({});vm.runInContext(js.slice(js.indexOf('function bufferProfile('),js.indexOf('function detachMedia(')),configContext);
for(const mode of ['fast','normal','stable']){const vod=configContext.bufferProfile(mode,false),live=configContext.bufferProfile(mode,true);assert.ok(live.target<vod.target&&vod.target<=vod.max&&vod.cleanupMin<vod.cleanupMax);assert.ok(vod.bytes<=32*1024*1024)}
assert.equal(configContext.bufferProfile('invalid',true).target,12);assert.equal(configContext.bufferProfile('fast',false).stash,false);assert.equal(configContext.bufferProfile('stable',false).stash,true);
const home=js.slice(js.indexOf('function directHome('),js.indexOf('function searchWords('));assert.ok(/c\.appendChild\(hero\);\s*continueRow\(c\);var recommended=/.test(home),'unified history rail immediately below hero, followed by rankings');
(async()=>{
  const pending=[],calls=[];
  const ctx=vm.createContext({active:true,playing:false,v3:{version:'r1'},requestSerial:1,profileId:'p1',profileDevice:'d1',token:'t1',boundedCheck:(path,args,ms)=>new Promise(resolve=>{calls.push({path,id:args.id,ms});pending.push(resolve)})});
  vm.runInContext(js.slice(js.indexOf('var homeCoverActive='),js.indexOf('function continueRow(')),ctx);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  const item=id=>({direct:true,kind:'movie',category:'1',id});
  const a=ctx.homeCoverRequest(item('1'),()=>true),dup=ctx.homeCoverRequest(item('1'),()=>true),b=ctx.homeCoverRequest(item('2'),()=>true),old=ctx.homeCoverRequest(item('3'),()=>true);
  await flush();assert.equal(a,dup);assert.equal(calls.length,2);assert.equal(ctx.homeCoverActive,2);assert.ok(calls.every(x=>x.ms===8000));
  ctx.requestSerial=2;const next=ctx.homeCoverRequest(item('4'),()=>true);assert.equal(await old,null);await flush();assert.equal(calls.length,2);
  pending.shift()({logo:'a'});await flush();assert.equal(calls.length,3);assert.equal(calls[2].id,'4');assert.equal(ctx.homeCoverActive,2);
  pending.shift()({logo:'b'});pending.shift()({logo:'c'});await Promise.all([a,b,next]);await flush();assert.equal(ctx.homeCoverActive,0);
  console.log('WV_HOME_COVER_BUDGET PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
const rc=vm.createContext({});vm.runInContext(js.slice(js.indexOf('function recommendationPlan('),js.indexOf('function recommendedRow(')),rc);
const rp=rc.recommendationPlan([{kind:'movie',category:'7',id:'12'}],[{kind:'episode',category:'8',series_id:'9',id:'10'}],[{kind:'movie',category:'7',id:'12'}]);assert.equal(rp.groups.length,2);assert.equal(rp.groups[0].score,3);assert.equal(rp.groups[1].kind,'series');const candidates=rc.recommendationCandidates(rp,rp.groups[0],[{kind:'movie',category:'7',id:'12'},{kind:'movie',category:'7',id:'13'},{kind:'movie',category:'8',id:'14'},{kind:'movie',category:'7',id:'13'}]);assert.equal(candidates.length,1);assert.equal(candidates[0].id,'13');
vm.runInContext(js.slice(js.indexOf('function surpriseShuffle('),js.indexOf('function surpriseScreen(')),rc);const sg=rc.surpriseGroups('movie',[{id:'7',name:'Ação'},{id:'9',name:'Comédia'},{id:'10',name:'Drama'}],rp);assert.equal(sg[0].category,'7');assert.equal(sg[0].personal,true);assert.equal(sg.length,3);assert.equal(rc.surpriseGroups('series',[],rp).length,0);
const sleepNodes={sleepSelect:{value:'0'},back:{click(){sleepStops++}}};let sleepStops=0,scheduled=null;const sleepCtx=vm.createContext({playing:true,profileId:'principal',$:id=>sleepNodes[id],setTimeout:(fn,ms)=>{scheduled={fn,ms};return 1},clearTimeout:()=>{scheduled=null}});vm.runInContext("var sleepTimer=null,sleepDeadline=0;"+js.slice(js.indexOf('function clearSleep('),js.indexOf('function clearCinema(')),sleepCtx);assert.equal(sleepCtx.setSleep(1),false);assert.equal(sleepCtx.setSleep(15),true);assert.equal(scheduled.ms,900000);scheduled.fn();assert.equal(sleepStops,1);assert.equal(sleepNodes.sleepSelect.value,'0');sleepCtx.setSleep(30);const oldTimer=scheduled.fn;sleepCtx.clearSleep();oldTimer();assert.equal(sleepStops,1);sleepCtx.setSleep(60);const otherProfileTimer=scheduled.fn;sleepCtx.profileId='other';otherProfileTimer();assert.equal(sleepStops,1);
const marathon=vm.createContext({});vm.runInContext(js.slice(js.indexOf('function nextSeriesEpisode('),js.indexOf('function updateMarathonToggle(')),marathon);const eps=[{id:'3',series_id:'8',season:'2',episode:'1'},{id:'2',series_id:'8',season:'1',episode:'2'},{id:'1',series_id:'8',season:'1',episode:'1'},{id:'4',series_id:'99',season:'1',episode:'3'}];assert.equal(marathon.nextSeriesEpisode(eps,eps[2]).id,'2');assert.equal(marathon.nextSeriesEpisode(eps,eps[1]).id,'3');assert.equal(marathon.nextSeriesEpisode(eps,eps[0]),null);assert.equal(marathon.nextSeriesEpisode(eps,{id:'missing',series_id:'8'}),null);
assert.equal(marathon.nextSeriesEpisode(eps.concat({...eps[1],id:'different-id'}),eps[2]),null,'ambiguous next slot');
assert.equal(marathon.nextSeriesEpisode(eps.concat({...eps[2],id:'different-id'}),eps[2]),null,'ambiguous current slot');
assert.equal(marathon.nextSeriesEpisode(eps.concat({...eps[1],season:'4'}),eps[2]),null,'conflicting repeated ID');
assert.equal(marathon.nextSeriesEpisode(eps.concat({...eps[1]}),eps[2]).id,'2','identical duplicate is harmless');
assert.equal(marathon.nextSeriesEpisode(eps,{...eps[2],episode:'9'}),null,'stale current episode coordinates');
assert.equal(marathon.nextSeriesEpisode(eps.slice().reverse(),eps[2]).id,'2','provider order does not matter');

const source=js.slice(js.indexOf('var resumeSeek='),js.indexOf('function stop()'));
let storage={},video={currentTime:120,duration:3600,ended:false},plays=[],called=[];
const ctx={profileKey:k=>k,playing:true,chosen:{direct:true,version:'a',kind:'movie',id:'12',category:'7',name:'Test movie',url:'http://private.invalid/user/password',token:'secret-token'},active:true,v3:{version:'a',direct:true},playSerial:0,token:'fixture-device',profileId:'principal',profileDevice:'device',localStorage:{getItem:k=>storage[k],setItem:(k,v)=>storage[k]=v},$:()=>video,play:i=>plays.push(i),boundedCheck:(path,args,ms)=>{assert.equal(ms,30000);assert.equal(args.token,'fixture-device');path=path.replace('xtream/','');called.push(path);return Promise.resolve(path==='resolve'?{token:'fresh-series'}:[{id:'22',series_id:'8',kind:'episode',token:'fresh-episode'}])},details:()=>{},console,setTimeout};
vm.createContext(ctx);vm.runInContext(source,ctx);
ctx.resumeReady=true;ctx.saveResume(true);

{
 const shared={},v={currentTime:15,duration:90,ended:false};
 const c=vm.createContext({profileKey:k=>k+':'+c.profileDevice+':'+c.profileId,active:true,playing:true,chosen:{direct:true,version:'a',kind:'movie',id:'12',category:'7',name:'TS title',url:'https://private.invalid/title.ts',token:'private-item'},profileDevice:'dev',profileId:'A',token:'fixture-token',playSerial:10,v3:{version:'a'},$:()=>v,localStorage:{getItem:k=>shared[k],setItem:(k,val)=>shared[k]=val}});
 vm.runInContext(source,c);
 const scope=c.captureVodCheckpointScope();
 assert.ok(scope);
 assert.equal(c.saveConfirmedVodCheckpoint(scope,{position:45,duration:90,completed:false}),true);
 const key='x|a|movie|7|12',aKey='wv_resume_v1:dev:A',bKey='wv_resume_v1:dev:B';
 assert.equal(JSON.parse(shared[aKey])[key].position,45);
 // Inactive HTML5 timeupdate/pause cannot replace the decoded TS checkpoint.
 c.resumeReady=true;v.classList={contains:k=>k==='hidden'};v.currentTime=70;
 assert.equal(c.saveResume(true),false);assert.equal(JSON.parse(shared[aKey])[key].position,45);
 v.classList={contains:()=>false};c.resumeReady=false;
 assert.ok(!JSON.stringify(shared).includes('private'));
 assert.equal(c.saveConfirmedVodCheckpoint(scope,{position:20,duration:90,completed:true}),false);
 assert.equal(c.saveConfirmedVodCheckpoint(scope,{position:100,duration:90,completed:false}),false);
 c.profileId='B';
 assert.equal(c.saveConfirmedVodCheckpoint(scope,{position:60,duration:90,completed:false}),false);
 assert.equal(shared[bKey],undefined);
 const bScope=c.captureVodCheckpointScope();
 assert.equal(c.saveConfirmedVodCheckpoint(bScope,{position:30,duration:90,completed:false}),true);
 assert.equal(JSON.parse(shared[aKey])[key].position,45);
 assert.equal(JSON.parse(shared[bKey])[key].position,30);
 // Existing history must follow a real rewind, even before the initial 10s threshold.
 assert.equal(c.saveConfirmedVodCheckpoint(bScope,{position:4,duration:90,completed:false}),true);
 assert.equal(JSON.parse(shared[bKey])[key].position,4);
 assert.equal(c.saveConfirmedVodCheckpoint(bScope,{position:0,duration:90,completed:false}),true);
 assert.equal(JSON.parse(shared[bKey])[key],undefined);
 assert.equal(JSON.parse(shared['wv_recent_v1:dev:B'])[key].position,0);
 assert.equal(c.saveConfirmedVodCheckpoint(bScope,{position:3,duration:90,completed:false}),true);
 assert.equal(JSON.parse(shared[bKey])[key].position,3);
 assert.equal(JSON.parse(shared[aKey])[key].position,45);
 const original=c.chosen;c.chosen={...original,id:'99'};
 const unseen=c.captureVodCheckpointScope();
 assert.equal(c.saveConfirmedVodCheckpoint(unseen,{position:4,duration:90,completed:false}),false);
 assert.equal(JSON.parse(shared[bKey])['x|a|movie|7|99'],undefined);
 c.chosen=original;
 console.log('WV_EXISTING_HISTORY_EARLY_REWIND PASS');
 c.playSerial++;
 assert.equal(c.saveConfirmedVodCheckpoint(bScope,{position:80,duration:90,completed:false}),false);
 const fresh=c.captureVodCheckpointScope();
 assert.equal(c.saveConfirmedVodCheckpoint(fresh,{position:89.8,duration:90,completed:true}),true);
 assert.equal(JSON.parse(shared[bKey])[key],undefined);
 assert.equal(JSON.parse(shared['wv_recent_v1:dev:B'])[key].completed,true);
 assert.equal(JSON.parse(shared[aKey])[key].position,45);
 c.chosen={kind:'live',version:'a',seq:1};
 assert.equal(c.captureVodCheckpointScope(),null);
 console.log('Confirmed-frame history boundary: isolated profiles, stale scope, completion and no persisted credentials');
}

// A denied storage write must not be reported as a confirmed persisted checkpoint.
{
 const stored={},item={direct:true,version:'a',kind:'movie',id:'12',category:'7',name:'Fixture'};
 let deny='';
 const c=vm.createContext({profileKey:k=>k,lastMedia:{format:'HTML5'},localStorage:{getItem:k=>stored[k],setItem(k,v){if(deny==='all'||deny===k)throw Error('fixture quota');stored[k]=v}}});
 vm.runInContext(js.slice(js.indexOf('function resumeKey('),js.indexOf('var pendingEpisodeResume='))+'\nvar lastResumeWrite=0;',c);
 const key='x|a|movie|7|12',save=(pos,complete=false)=>c.persistVodCheckpoint(item,pos,90,complete,true);
 assert.equal(save(25),true);
 deny='all';assert.equal(save(40),false);assert.equal(c.readResume()[key].position,25);
 assert.equal(c.lastMedia.checkpointStorageFailed,true);
 assert.ok(diagnostic.diagnosticReport(c.lastMedia).includes('não foi possível confirmar a gravação local do progresso'));
 assert.ok(!diagnostic.diagnosticReport(c.lastMedia).includes('fixture quota'));
 deny='wv_recent_v1';assert.equal(save(45),false);assert.equal(c.readResume()[key].position,45);
 deny='wv_resume_v1';assert.equal(save(55),false);assert.equal(c.readResume()[key].position,45);
 assert.equal(save(90,true),false);assert.equal(c.readResume()[key].position,45);
 deny='';assert.equal(save(60),true);assert.equal(c.readResume()[key].position,60);
 assert.equal(c.lastMedia.checkpointStorageFailed,false);
 assert.ok(!diagnostic.diagnosticReport(c.lastMedia).includes('não foi possível confirmar a gravação local do progresso'));
 assert.equal(save(90,true),true);assert.equal(c.readResume()[key],undefined);assert.equal(c.readRecent()[key].completed,true);
 console.log('WV_CHECKPOINT_STORAGE_FAILURE_RESULT PASS');
}

let saved=JSON.parse(storage.wv_resume_v1),key=Object.keys(saved)[0];
assert.equal(saved[key].position,120);assert.equal(saved[key].duration,3600);
video.seeking=true;video.currentTime=3599;assert.equal(ctx.saveResume(true),false);assert.equal(JSON.parse(storage.wv_resume_v1)[key].position,120);assert.equal(JSON.parse(storage.wv_recent_v1)[key].completed,false);
video.seeking=false;video.currentTime=150;ctx.saveResume(true);assert.equal(JSON.parse(storage.wv_resume_v1)[key].position,150);video.currentTime=120;ctx.saveResume(true);
console.log('WV_UNCONFIRMED_SEEK_CHECKPOINT_GUARD PASS');
assert.ok(!storage.wv_resume_v1.includes('private.invalid')&&!storage.wv_resume_v1.includes('secret-token'));
ctx.resumeItem(saved[key]);assert.equal(plays[0].resumeAt,120);
ctx.v3.version='b';ctx.resumeItem(saved[key]);assert.equal(plays.length,1);
ctx.v3.version='a';video.currentTime=3599;ctx.saveResume(true);assert.equal(Object.keys(JSON.parse(storage.wv_resume_v1)).length,0);let recent=JSON.parse(storage.wv_recent_v1);assert.equal(recent[key].completed,true);assert.ok(!storage.wv_recent_v1.includes('private.invalid')&&!storage.wv_recent_v1.includes('secret-token'));
ctx.chosen={kind:'live',direct:true,version:'a',id:'1',category:'7'};video.currentTime=150;ctx.saveResume(true);assert.equal(Object.keys(JSON.parse(storage.wv_resume_v1)).length,0);
ctx.chosen={kind:'episode',direct:true,version:'a',id:'22',series_id:'8',category:'7',seriesName:'Series',season:'1',episode:'2',name:'Episode',token:'old-secret'};ctx.saveResume(true);
saved=JSON.parse(storage.wv_resume_v1);key=Object.keys(saved)[0];assert.equal(saved[key].series_id,'8');assert.ok(!storage.wv_resume_v1.includes('old-secret'));
(async()=>{for(let i=0;i<5;i++)ctx.resumeItem(saved[key]);await new Promise(r=>setImmediate(r));assert.deepEqual(called,['resolve','episodes']);console.log('WV_EPISODE_RESUME_SINGLE_FLIGHT PASS');assert.equal(plays[1].token,'fresh-episode');assert.equal(plays[1].resumeAt,150);let release;ctx.boundedCheck=()=>new Promise(r=>{release=r});ctx.resumeItem(saved[key]);ctx.profileId='other';release({token:'stale'});await new Promise(r=>setImmediate(r));assert.equal(plays.length,2);console.log('Resume playback, version isolation, episode reauthorization and credential exclusion passed');})().catch(e=>{console.error(e);process.exitCode=1});

/* Actual attachMedia implementation, with a deterministic fake video and timer. */
{
  let nextTimer=0;const timers=new Map(),listeners=new Map(),failures=[];
  const v={paused:true,ended:false,seeking:false,readyState:2,currentTime:10,videoWidth:1280,videoHeight:720,buffered:{length:0},classList:{toggle(){}},addEventListener(name,fn,options){if(!listeners.has(name))listeners.set(name,new Map());listeners.get(name).set(fn,options&&options.once)},removeEventListener(name,fn){if(listeners.has(name))listeners.get(name).delete(fn)},pause(){this.paused=true},play(){this.paused=false;return Promise.resolve()},removeAttribute(){},load(){},canPlayType(){return ''}};
  function emit(name){for(const [fn,once] of Array.from(listeners.get(name)||[])){if(once)listeners.get(name).delete(fn);fn()}}
  function tick(ms){for(const [id,timer] of Array.from(timers)){if(timer.ms===ms){timers.delete(id);timer.fn()}}}
  function count(ms){return Array.from(timers.values()).filter(t=>t.ms===ms).length}
  const media=vm.createContext({cinemaOnly:false,URL,location:{protocol:'https:'},$:()=>v,preferences:()=>({buffer:'normal',fit:'contain',timing:false}),bufferProfile:()=>({}),setTimeout:(fn,ms)=>{timers.set(++nextTimer,{fn,ms});return nextTimer},clearTimeout:id=>timers.delete(id),lastMedia:null});
  vm.runInContext(loadingHelpers+js.slice(js.indexOf('function detachMedia('),js.indexOf('var playbackRetryTimer=')),media);
  function open(){media.attachMedia(v,'https://example.invalid/video.mp4',false,()=>{},(message,transient)=>failures.push({message,transient}));emit('playing')}
  // Exercise the real loading helper against a minimal DOM-shaped panel.
  const classes=new Set(),parentClasses=new Set(),loadingStatus={textContent:''};
  const toggle=(set,name,on)=>on?set.add(name):set.delete(name);
  v._wvLoading={hidden:false,parentNode:{classList:{toggle:(name,on)=>toggle(parentClasses,name,on)}},classList:{toggle:(name,on)=>toggle(classes,name,on)},querySelector:()=>loadingStatus};
  let frameCallback=null,canceled=0;v.requestVideoFrameCallback=fn=>{frameCallback=fn;return 42};v.cancelVideoFrameCallback=id=>{assert.equal(id,42);canceled++};
  open();assert.equal(v._wvMetric.firstFrameMs,undefined);frameCallback();assert.ok(Number.isFinite(v._wvMetric.firstFrameMs));assert.equal(count(25000),0);assert.equal(v._wvLoading.hidden,true);assert.equal(parentClasses.has('wvOpening'),false);
  assert.equal(v._wvMetric.initialWidth,1280);assert.equal(v._wvMetric.initialHeight,720);
  const initialMetric=v._wvMetric;v.videoWidth=3840;v.videoHeight=2160;emit('resize');
  assert.equal(initialMetric.width,3840);assert.equal(initialMetric.height,2160);assert.equal(initialMetric.initialWidth,1280);
  assert.ok(diagnostic.diagnosticReport(initialMetric).includes('Resolução inicial: 1280 × 720'));
  assert.ok(diagnostic.diagnosticReport(initialMetric).includes('Resolução: 3840 × 2160'));
  v.videoWidth=0;v.videoHeight=0;emit('resize');assert.equal(initialMetric.width,3840);
  media.detachMedia(v);assert.equal((listeners.get('resize')||new Map()).size,0);open();const staleFrame=frameCallback,staleMetric=v._wvMetric;media.detachMedia(v);assert.ok(canceled>0);staleFrame();assert.equal(staleMetric.firstFrameMs,undefined);
  v.videoWidth=1920;v.videoHeight=1080;emit('resize');assert.equal(initialMetric.width,3840);open();assert.equal(v._wvMetric.initialWidth,1920);
  console.log('WV_VOD_RESOLUTION_TRACKING PASS');
  v.onwaiting();v.onwaiting();assert.equal(count(20000),1);
  tick(20000);assert.equal(failures.length,1);assert.equal(failures[0].transient,true);assert.equal(v._wvMetric.failure,'STALL');assert.equal(count(20000),0);assert.equal(v._wvLoading.hidden,false);assert.equal(classes.has('wvFailed'),true);assert.equal(parentClasses.has('wvOpening'),true);assert.match(loadingStatus.textContent,/sem dados/);
  v.onwaiting();assert.equal(count(20000),0);
  open();v.onwaiting();emit('playing');tick(20000);assert.equal(failures.length,1);
  v.onwaiting();v.paused=true;emit('pause');tick(20000);assert.equal(failures.length,1);
  v.paused=false;v.onwaiting();v.seeking=true;emit('seeking');tick(20000);assert.equal(failures.length,1);v.seeking=false;
  v.onwaiting();v.readyState=3;tick(20000);assert.equal(failures.length,1);v.readyState=2;
  v.onwaiting();v.currentTime+=1;tick(20000);assert.equal(failures.length,1);
  v.onwaiting();media.detachMedia(v);assert.equal(count(20000),0);assert.equal(v.onwaiting,null);for(const event of ['progress','playing','pause','seeking','ended','error','resize'])assert.equal((listeners.get(event)||new Map()).size,0);
  open();v.onwaiting();v.ended=true;emit('ended');tick(20000);assert.equal(failures.length,1);v.ended=false;media.detachMedia(v);
  let attempts=0;v.play=function(){attempts++;return Promise.resolve()};
  media.attachMedia(v,'http://example.invalid/fixture.mp4',false,()=>{},(message,transient)=>failures.push({message,transient}));
  assert.equal(v._wvMetric.failure,'HTTP');assert.equal(failures.at(-1).transient,false);assert.equal(attempts,0);assert.equal(count(25000),0);
  media.detachMedia(v);
  assert.ok(diagnostic.diagnosticReport({format:'HTML5',failure:'STALL'}).includes('WV-STALL'));
  console.log('Playback stall detection, cancellation and cleanup passed');
}

/* Search must never paint a response from an obsolete profile, device or catalog. */
(async()=>{
  function element(tag,cls,text){return {tag,cls,textContent:text||'',children:[],hidden:false,dataset:{},setAttribute(){},appendChild(child){this.children.push(child);return child},get firstElementChild(){return this.children[0]},focus(){}}}
  const pending=[];
  const scope=vm.createContext({query:'filme',current:'movie',searchScopeOverride:null,itemKey:i=>[i.kind,i.category,i.id].join('|'),v3:{direct:true,version:'r1'},token:'device-token',profileDevice:'device1',profileId:'principal',el:element,btn:(text,fn,cls)=>Object.assign(element('button',cls,text),{onclick:fn}),tile:i=>element('tile','tile',i.name),setTimeout:()=>{},boundedCheck:(path,data,ms)=>new Promise(resolve=>pending.push({path,data,ms,resolve})),console});
  vm.runInContext(js.slice(js.indexOf('function searchWords('),js.indexOf('function directEpisodes(')),scope);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  function reply(name,version='r1'){return {version,items:[{id:'1',kind:'movie',category:'1',name,category_name:'Filmes'}],next:null}}
  async function begin(){const root=element('root');scope.renderDirectSearch(root,()=>true);await flush();return root}
  function grid(root){return root.children.find(x=>x.cls==='grid')}
  let root=await begin();assert.equal(pending.length,1);assert.equal(pending[0].ms,30000);
  pending.shift().resolve(reply('Antigo'));await flush();assert.equal(grid(root).children.length,1);
  root=await begin();assert.equal(grid(root).children.length,0);pending.shift().resolve(reply('Atual'));await flush();assert.equal(grid(root).children[0].textContent,'Atual');
  root=await begin();scope.profileId='second';pending.shift().resolve(reply('Perfil anterior'));await flush();assert.equal(grid(root).children.length,0);
  root=await begin();scope.token='new-token';scope.profileDevice='device2';pending.shift().resolve(reply('Dispositivo anterior'));await flush();assert.equal(grid(root).children.length,0);
  root=await begin();scope.v3={direct:true,version:'r2'};pending.shift().resolve(reply('Lista anterior'));await flush();assert.equal(grid(root).children.length,0);
  root=await begin();pending.shift().resolve(reply('Versão errada','r1'));await flush();assert.equal(grid(root).children.length,0);assert.ok(root.children.some(x=>x.textContent.includes('Busca interrompida')));
  root=await begin();scope.query='outra busca';pending.shift().resolve(reply('Consulta antiga','r2'));await flush();assert.equal(grid(root).children.length,0);
  console.log('Search response isolation across query, device, profile and revision passed');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Recovery must not wait forever for authorization or use an obsolete session. */
(async()=>{
  const pending=[],started=[],nodes={video:{currentTime:120},playRetry:{disabled:false},playMsg:{textContent:''}};
  const timers=new Map();let timerId=0;
  const r=vm.createContext({cinemaOnly:false,active:true,playing:true,chosen:{kind:'movie',seq:1,version:'r1'},token:'t1',rev:'r1',playSerial:0,resumeReady:true,retryPosition:0,retryBusy:false,playbackRetryTimer:null,autoRetryCount:0,lastMedia:{},$:id=>nodes[id],clearMarathon(){},clearTimeout(id){timers.delete(id)},setTimeout(fn,ms){timers.set(++timerId,{fn,ms});return timerId},saveResume(){},detachMedia(){},show(){},stop(){r.playing=false},sync(){},startFullMedia:url=>started.push(url),boundedCheck:(path,data,timeout)=>new Promise((resolve,reject)=>pending.push({path,data,timeout,resolve,reject}))});
  vm.runInContext(js.slice(js.indexOf('function retryPlayback()'),js.indexOf('var marathonSession=')),r);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  // A failed, unfinished seek must not replace the pre-seek retry checkpoint.
  r.retryPosition=120;nodes.video.currentTime=3500;nodes.video.seeking=true;
  r.retryPlayback();assert.equal(r.retryPosition,120);assert.equal(nodes.playRetry.disabled,true);assert.equal(pending[0].timeout,8000);
  nodes.video.currentTime=120;nodes.video.seeking=false;
  assert.equal(r.chosen._wvRetryAudit.count,1);assert.equal(r.chosen._wvRetryAudit.cause,'UNKNOWN');assert.deepEqual(Array.from(r.chosen._wvRetryAudit.recent),['UNKNOWN']);
  console.log('WV_RETRY_PENDING_SEEK_GUARD PASS');
  pending.shift().reject(Object.assign(Error('timeout'),{timeout:true}));await flush();assert.equal(r.retryBusy,false);assert.equal(nodes.playRetry.disabled,false);assert.equal(r.lastMedia.failure,'SERVICE');
  assert.equal(r.autoRetryCount,1);assert.equal(timers.size,1);
  let scheduled=timers.get(r.playbackRetryTimer);assert.equal(scheduled.ms,1500);timers.delete(r.playbackRetryTimer);scheduled.fn();
  pending.shift().reject(Object.assign(Error('temporary'),{code:503}));await flush();
  assert.equal(r.autoRetryCount,2);assert.equal(timers.size,1);
  scheduled=timers.get(r.playbackRetryTimer);assert.equal(scheduled.ms,3000);timers.delete(r.playbackRetryTimer);scheduled.fn();
  pending.shift().reject(Object.assign(Error('temporary'),{code:503}));await flush();
  assert.equal(timers.size,0);assert.equal(r.autoRetryCount,2);
  r.retryPlayback();pending.shift().resolve({status:'active',revision:'r1'});await flush();assert.equal(pending[0].path,'catalog/play');assert.equal(pending[0].timeout,30000);
  pending.shift().resolve({url:'https://example.invalid/movie.mp4'});await flush();assert.equal(started.length,1);assert.equal(r.resumeSeek,120);
  r.chosen={kind:'episode',direct:true,series_id:'9',id:'10',category:'1'};r.retryPlayback();pending.shift().resolve({status:'active',revision:'r1'});await flush();assert.equal(pending[0].path,'xtream/resolve');
  r.token='t2';pending.shift().resolve({token:'series-ref'});await flush();assert.equal(pending.length,0);assert.equal(started.length,1);
  // In the real UI, stopping playback clears the old retry state before a
  // different session can start. Exercise the production cleanup function.
  vm.runInContext(js.slice(js.indexOf('function clearPlaybackRetry()'),js.indexOf('function vodCandidates(')),r);
  r.clearPlaybackRetry();
  assert.equal(r.retryBusy,false);assert.equal(timers.size,0);
  r.token='t1';r.chosen={kind:'movie',seq:1,version:'r1'};r.autoRetryCount=0;
  r.retryPlayback();pending.shift().reject(Object.assign(Error('denied'),{code:403}));await flush();
  assert.equal(timers.size,0);assert.equal(r.autoRetryCount,0);assert.equal(r.lastMedia.failure,'AUTH');
  r.retryPlayback();pending.shift().reject(Object.assign(Error('offline'),{name:'TypeError'}));await flush();
  scheduled=timers.get(r.playbackRetryTimer);assert.ok(scheduled);r.playing=false;timers.delete(r.playbackRetryTimer);scheduled.fn();assert.equal(pending.length,0);
  console.log('Recovery authorization timeout, resume and stale-session guards passed');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Repeat actual attach/detach paths with fake engines, including obsolete events. */
(async()=>{
  const timers=new Map(),listeners=new Map(),engines=[],failures=[];
  let timerId=0,created=0,destroyed=0,activeEngines=0,peakEngines=0,plays=0;
  const v={paused:true,ended:false,seeking:false,readyState:2,currentTime:10,videoWidth:1280,videoHeight:720,buffered:{length:0},classList:{toggle(){}},addEventListener(n,fn,o){if(!listeners.has(n))listeners.set(n,new Map());listeners.get(n).set(fn,!!(o&&o.once))},removeEventListener(n,fn){listeners.get(n)?.delete(fn)},pause(){this.paused=true},play(){this.paused=false;plays++;return Promise.resolve()},removeAttribute(n){if(n==='src')delete this.src},load(){},canPlayType(){return ''}};
  function emit(n){for(const [fn,once] of Array.from(listeners.get(n)||[])){if(once)listeners.get(n).delete(fn);fn()}}
  function Engine(){this.events=new Map();this.dead=false;created++;activeEngines++;peakEngines=Math.max(peakEngines,activeEngines);engines.push(this)}
  Engine.prototype.on=function(n,fn){this.events.set(n,fn)};
  Engine.prototype.destroy=function(){assert.equal(this.dead,false,'double destroy');this.dead=true;destroyed++;activeEngines--};
  Engine.prototype.attachMedia=Engine.prototype.attachMediaElement=Engine.prototype.loadSource=Engine.prototype.load=function(){};
  Engine.isSupported=()=>true;Engine.Events={ERROR:'error',MANIFEST_PARSED:'manifest'};Engine.ErrorTypes={NETWORK_ERROR:'net'};
  const mpegts={isSupported:()=>true,getFeatureList:()=>({mseLivePlayback:true}),createPlayer:()=>new Engine(),Events:{ERROR:'error'},ErrorTypes:{NETWORK_ERROR:'net'}};
  const m=vm.createContext({cinemaOnly:false,URL,location:{protocol:'https:'},$:()=>v,preferences:()=>({buffer:'normal',fit:'contain',timing:false}),bufferProfile:()=>({}),setTimeout:(fn,ms)=>{timers.set(++timerId,{fn,ms});return timerId},clearTimeout:id=>timers.delete(id),lastMedia:null,loadMediaLibrary:()=>Promise.resolve(),Hls:Engine,mpegts,window:{Hls:Engine,mpegts}});
  vm.runInContext(loadingHelpers+js.slice(js.indexOf('function detachMedia('),js.indexOf('var playbackRetryTimer=')),m);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  function attach(ext){m.attachMedia(v,'https://example.invalid/media.'+ext,ext==='ts',()=>{},(...args)=>failures.push(args))}
  function assertClean(){assert.equal(timers.size,0);assert.equal(activeEngines,0);assert.equal(v._wvMediaEngine,null);assert.equal(v._wvBufferCleanup,null);assert.equal(v.onwaiting,null);assert.equal(v.src,undefined);for(const l of listeners.values())assert.equal(l.size,0)}
  for(let cycle=0;cycle<300;cycle++){
    const ext=['m3u8','ts','mp4'][cycle%3];attach(ext);await flush();
    const engine=v._wvMediaEngine;if(ext==='m3u8')engine.events.get('manifest')();
    emit('playing');v.onwaiting();assert.equal(timers.size,1);
    const stale=Array.from(timers.values())[0].fn;
    m.detachMedia(v);assertClean();
    stale();if(engine){const before=plays;if(ext==='m3u8')engine.events.get('manifest')();engine.events.get('error')('net',{fatal:true,type:'net'});assert.equal(plays,before)}
    assert.equal(failures.length,0);
    // Leave a pending engine initialization, then detach before its microtask.
    if(cycle%10===0){attach('m3u8');m.detachMedia(v);await flush();assertClean()}
  }
  assert.equal(created,200);assert.equal(destroyed,created);assert.equal(peakEngines,1);assert.equal(failures.length,0);
  console.log('300 simulated playback cycles: '+created+' engines created/destroyed; zero retained listeners/timers');
})().catch(e=>{console.error(e);process.exitCode=1});

/* A stalled engine download must not poison future playback attempts. */
(async()=>{
  const timers=new Map(),scripts=[];let id=0;
  const head={appendChild(s){s.parentNode=this;scripts.push(s)},removeChild(s){s.parentNode=null}};
  const c=vm.createContext({el:()=>({}),document:{head},setTimeout:(fn,ms)=>{assert.equal(ms,15000);timers.set(++id,fn);return id},clearTimeout:k=>timers.delete(k)});
  vm.runInContext(js.slice(js.indexOf('var mediaLoads='),js.indexOf('function bufferProfile(')),c);
  const first=c.loadMediaLibrary('hls');assert.equal(first,c.loadMediaLibrary('hls'));
  const rejected=assert.rejects(first,/indisponível/);Array.from(timers.values())[0]();await rejected;
  assert.equal(scripts[0].parentNode,null);assert.equal(timers.size,0);
  const retry=c.loadMediaLibrary('hls');assert.notEqual(first,retry);scripts[1].onload();await retry;
  assert.equal(c.loadMediaLibrary('hls'),retry);assert.equal(timers.size,0);
  const second=c.loadMediaLibrary('mpegts');const failed=assert.rejects(second,/indisponível/);scripts[2].onerror();await failed;
  assert.equal(scripts[2].parentNode,null);assert.equal(timers.size,0);
})().catch(e=>{console.error(e);process.exitCode=1});

/* HLS fatal decode errors get one bounded engine-level recovery per attachment. */
(async()=>{
  const timers=new Map(),listeners=new Map(),failures=[];let timerId=0,recoveries=0,engine;
  const v={paused:false,ended:false,seeking:false,readyState:2,currentTime:20,videoWidth:1280,videoHeight:720,buffered:{length:0},classList:{toggle(){}},addEventListener(n,fn){if(!listeners.has(n))listeners.set(n,new Set());listeners.get(n).add(fn)},removeEventListener(n,fn){listeners.get(n)?.delete(fn)},pause(){this.paused=true},play(){this.paused=false;return Promise.resolve()},removeAttribute(){},load(){},canPlayType(){return ''}};
  function Hls(config){this.config=config;this.events={};engine=this}
  Hls.isSupported=()=>true;Hls.Events={ERROR:'error',MANIFEST_PARSED:'manifest'};Hls.ErrorTypes={NETWORK_ERROR:'network',MEDIA_ERROR:'media'};
  Hls.prototype.on=function(n,fn){this.events[n]=fn};Hls.prototype.attachMedia=Hls.prototype.loadSource=Hls.prototype.destroy=function(){};
  Hls.prototype.recoverMediaError=function(){recoveries++};
  const m=vm.createContext({cinemaOnly:false,URL,location:{protocol:'https:'},$:()=>v,preferences:()=>({buffer:'normal',fit:'contain',timing:false}),bufferProfile:()=>({}),setTimeout:(fn,ms)=>{timers.set(++timerId,{fn,ms});return timerId},clearTimeout:id=>timers.delete(id),lastMedia:null,loadMediaLibrary:()=>Promise.resolve(),Hls,window:{Hls}});
  vm.runInContext(loadingHelpers+js.slice(js.indexOf('function detachMedia('),js.indexOf('var playbackRetryTimer=')),m);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  function emit(n){for(const fn of Array.from(listeners.get(n)||[]))fn()}
  function timer(ms){return Array.from(timers.values()).find(t=>t.ms===ms)}
  function error(){engine.events.error(null,{fatal:true,type:'media'})}
  async function open(live){m.attachMedia(v,'https://example.invalid/video.m3u8',live,()=>{},(...args)=>failures.push(args));await flush();engine.events.manifest();emit('playing');assert.equal(engine.config.lowLatencyMode,live);assert.equal(engine.config.capLevelToPlayerSize,true)}
  await open(true);error();assert.equal(recoveries,1);assert.ok(timer(8000));emit('playing');assert.equal(timer(8000),undefined);assert.equal(failures.length,0);
  error();assert.equal(recoveries,1);assert.equal(failures.length,1);
  await open(false);error();assert.equal(recoveries,2);timer(8000).fn();assert.equal(failures.length,2);assert.equal(failures[1][1],true);assert.equal(timer(8000),undefined);
  await open(true);error();m.detachMedia(v);assert.equal(timer(8000),undefined);
  console.log('HLS bounded recovery and live/VOD configuration passed');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Initial playback authorization must also be bounded and scoped. */
(async()=>{
 const pending=[],nodes={detailPlaybackStatus:{textContent:'',hidden:true},detail:{classList:{contains:()=>false}},detailPlay:{focus(){this.focused=true}}},shown=[];
 const c=vm.createContext({cinemaOnly:false,warmMediaEngine(){},active:true,v3:{version:'r1'},rev:'r1',token:'t1',profileId:'p1',profileDevice:'d1',playSerial:0,chosen:null,$:id=>nodes[id],show:(...a)=>shown.push(a),boundedCheck:(path,data,ms)=>new Promise((resolve,reject)=>pending.push({path,data,ms,resolve,reject}))});
 vm.runInContext(js.slice(js.indexOf('function detailPlaybackStatus('),js.indexOf('function details(i)'))+js.slice(js.indexOf('function play(i,openStarted)'),js.indexOf('function pageV3(')),c);
 c.details=i=>{c.playSerial++;c.chosen=i;c.detailPlaybackStatus('')};
 const flush=()=>new Promise(r=>setImmediate(r)), item={direct:true,kind:'movie',id:'1',category:'7',version:'r1'};
 c.play(item);assert.equal(pending[0].path,'xtream/resolve');assert.equal(pending[0].ms,30000);
 c.profileId='p2';pending.shift().resolve({token:'old'});await flush();assert.equal(pending.length,0);
 c.play(item);pending.shift().resolve({token:'fresh'});await flush();assert.equal(pending[0].path,'xtream/play');assert.equal(pending[0].data.token,'t1');
 pending.shift().reject(Error('fixture-sensitive-timeout'));await flush();assert.equal(nodes.detailPlaybackStatus.textContent,'Não foi possível abrir a reprodução. Tente novamente.');assert.equal(nodes.detailPlaybackStatus.hidden,false);assert.equal(nodes.detailPlay.focused,true);
 c.play({seq:1,version:'r1'});assert.equal(pending[0].path,'catalog/play');assert.equal(nodes.detailPlaybackStatus.textContent,'Preparando reprodução…');assert.equal(nodes.detailPlaybackStatus.hidden,false);
 // Model the new detail view after changing devices; the old rejection must not overwrite it.
 c.token='t2';const obsolete=pending.shift();c.details({kind:'movie',name:'Novo dispositivo'});obsolete.reject(Error('obsolete'));await flush();assert.equal(nodes.detailPlaybackStatus.textContent,'');assert.equal(nodes.detailPlaybackStatus.hidden,true);assert.equal(c.chosen.name,'Novo dispositivo');
 c.play(item);const delayed=pending.shift();c.details({kind:'movie',name:'Outro título'});delayed.resolve({token:'obsolete'});await flush();assert.equal(pending.length,0);assert.equal(c.chosen.name,'Outro título');
 c.cinemaOnly=true;c.resumeKey=i=>[i.version,i.kind,i.category,i.series_id,i.id].join('|');c.itemKey=c.resumeKey;c.pendingVodOpen=null;const episode={direct:true,kind:'episode',id:'22',series_id:'8',category:'7',version:'r1',token:'episode-token'};for(let i=0;i<5;i++)c.play(episode);assert.equal(pending.length,1);assert.equal(pending[0].path,'xtream/play');pending.shift().reject(Error('fixture'));await flush();assert.equal(c.pendingVodOpen,null);c.play(episode);assert.equal(pending.length,1);pending.shift().reject(Error('fixture'));await flush();console.log('WV_EPISODE_PLAY_SINGLE_FLIGHT PASS');
 console.log('Initial playback timeout and profile/device/session isolation passed');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Registration cannot hold startup forever; stale summary cannot be rendered. */
(async()=>{
 const nodes={},pending=[],rendered=[];const c=vm.createContext({cinemaOnly:false,premiumEntryLogin(){},busy:false,token:'',active:false,v3:null,rev:'',licenseInfo:{},items:[],playing:false,msxCinema:false,refreshExpiry(){},localStorage:{setItem(){},removeItem(){}},$:id=>id==='entryQr'?null:nodes[id]||(nodes[id]={textContent:''}),show(){},stop(){},initProfiles(){},applyScreen(){},resetPage(){},render(){rendered.push(1)},boundedCheck:(path,data,ms)=>new Promise((resolve,reject)=>pending.push({path,ms,resolve,reject})),licenseCheck:()=>Promise.resolve({status:'active',code:'device',revision:'r1',catalog_v3:true,catalog_mode:'m3u'})});
 c.document={body:{classList:{toggle(){}}},querySelector(){return null}};vm.runInContext(js.slice(js.indexOf('function setEntryContextMissing('),js.indexOf('function initPremiumEntry('))+js.slice(js.indexOf('var entryAwaiting='),js.indexOf('var transportFit=0;')),c);
 const flush=()=>new Promise(r=>setImmediate(r));
 c.sync(true);assert.equal(pending[0].path,'register');assert.equal(pending[0].ms,8000);pending.shift().reject(Object.assign(Error('timeout'),{timeout:true}));await flush();assert.equal(c.busy,false);
 c.sync(true);pending.shift().resolve({token:'fresh'});await flush();assert.equal(pending[0].path,'catalog/summary');pending.shift().resolve({version:'old'});await flush();assert.equal(c.busy,false);assert.equal(c.v3,null);assert.equal(rendered.length,0);
 c.sync(true);await flush();pending.shift().resolve({version:'r1',groups:[]});await flush();assert.equal(c.rev,'r1');assert.equal(rendered.length,1);
})().catch(e=>{console.error(e);process.exitCode=1});

/* Cinema: a transient summary failure must not invalidate a just-verified, unchanged catalog. */
(async()=>{
 const flush=()=>new Promise(r=>setImmediate(r));
 for(const scenario of ['timeout','502','503','504','401','403','500','license-timeout','blocked','expired','changed','permission','token-change','no-cache','stale','success','legacy']){
  const nodes={},stops=[],catalog={version:'r1'},selection={kind:'movie'},media={checkpoint:18};
  const c=vm.createContext({cinemaOnly:scenario!=='legacy',msxCinema:true,token:'fixture',busy:false,active:true,v3:catalog,rev:'r1',licenseInfo:{provider_login:false},items:[],playing:true,chosen:selection,lastMedia:media,group:'Filmes',refreshExpiry(){},premiumEntryLogin(){},$:id=>id==='entryQr'?null:nodes[id]||(nodes[id]={textContent:''}),show(){},stop(){stops.push(1);c.playing=false},initProfiles(){},applyScreen(){},resetPage(){},render(){},
   licenseCheck:()=>scenario==='license-timeout'?Promise.reject(Object.assign(Error('timeout'),{timeout:true})):Promise.resolve({status:scenario==='blocked'?'blocked':scenario==='expired'?'expired':'active',revision:scenario==='changed'?'r2':'r1',code:'fixture',catalog_v3:true,catalog_mode:'m3u',provider_login:scenario==='permission'}),
   boundedCheck:()=>{if(scenario==='success'||scenario==='stale')return Promise.resolve({version:scenario==='stale'?'old':'r1'});if(scenario==='token-change')c.token='new';if(scenario==='no-cache')c.v3=null;return Promise.reject(Object.assign(Error('fixture'),/^\d+$/.test(scenario)?{code:Number(scenario)}:{timeout:true}))}});
  c.document={body:{classList:{toggle(){}}},querySelector(){return null}};vm.runInContext(js.slice(js.indexOf('function setEntryContextMissing('),js.indexOf('function initPremiumEntry('))+js.slice(js.indexOf('var entryAwaiting='),js.indexOf('var transportFit=0;')),c);
  c.sync(true);await flush();assert.equal(c.busy,false,scenario);
  if(['timeout','502','503','504'].includes(scenario)){assert.equal(c.active,true,scenario);assert.equal(c.playing,true,scenario);assert.equal(c.v3,catalog,scenario);assert.equal(c.chosen,selection,scenario);assert.equal(c.lastMedia,media,scenario);assert.equal(c.group,'Filmes',scenario);assert.equal(stops.length,0,scenario)}
  else if(scenario==='success'){assert.equal(c.active,true);assert.equal(c.playing,true);assert.equal(c.rev,'r1');assert.equal(stops.length,0)}
  else{assert.equal(c.active,false,scenario);assert.equal(c.playing,false,scenario);assert.equal(c.v3,null,scenario);assert.ok(stops.length>0,scenario)}
 }
 console.log('WV_CINEMA_VERIFIED_CATALOG_TRANSIENT_RECOVERY PASS (17 cases)');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Cinema: playlist refresh callbacks belong to the initiating device and token. */
(async()=>{
 const flush=()=>new Promise(r=>setImmediate(r));
 for(const scenario of ['normal','duplicate','changed','token-only','late-poll','late-error','late-timer','failure','blocked']){
  const pending=[],timers=[],requests=[];let renders=0,syncs=0;
  const c=vm.createContext({refreshBusy:false,refreshNote:'',active:true,profileDevice:'a',token:'token-a',current:'provider',settingsScreen(){renders++},sync(){syncs++},
   post(path,data){requests.push({path,data});return new Promise((ok,fail)=>pending.push({ok,fail}))},setTimeout(fn){timers.push(fn)}});
  vm.runInContext(js.slice(js.indexOf('function refreshPlaylist()'),js.indexOf('function settingsScreen()')),c);
  c.refreshPlaylist();
  if(scenario==='normal'||scenario==='duplicate'){if(scenario==='duplicate')c.refreshPlaylist();pending.shift().ok({state:'ready'});await flush()}
  else if(scenario==='changed'){c.profileDevice='b';c.token='token-b';pending.shift().ok({state:'ready'});await flush()}
  else if(scenario==='token-only'){c.token='token-b';pending.shift().ok({state:'ready'});await flush()}
  else if(scenario==='late-error'){c.profileDevice='b';c.token='token-b';pending.shift().fail(Error('old-session-error'));await flush()}
  else if(scenario==='blocked'){c.active=false;pending.shift().ok({state:'ready'});await flush()}
  else{pending.shift().ok({state:'running',playlist:'p',id:'job-a'});await flush();assert.equal(requests[1].data.token,'token-a');
   if(scenario==='late-poll'){c.profileDevice='b';c.token='token-b';pending.shift().ok({state:'running',count:999});await flush()}
   else if(scenario==='late-timer'){pending.shift().ok({state:'running',count:10});await flush();c.token='token-b';timers.shift()();await flush()}
   else{pending.shift().ok({state:'failed'});await flush()}}
  assert.equal(c.refreshBusy,false,scenario);assert.equal(timers.length,0,scenario);assert.equal(pending.length,0,scenario);
  if(scenario==='normal'||scenario==='duplicate'){assert.equal(syncs,1,scenario);assert.equal(requests.length,1,scenario);assert.equal(renders,2,scenario)}
  else{assert.equal(syncs,0,scenario);assert.equal(requests.length,['late-poll','late-timer','failure'].includes(scenario)?2:1,scenario);if(scenario==='failure')assert.match(c.refreshNote,/preservado/);else assert.equal(c.refreshNote,'',scenario);if(scenario==='late-poll')assert.equal(renders,1,scenario)}
 }
 console.log('WV_CINEMA_REFRESH_SESSION_ISOLATION PASS (9 cases)');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Live preview requests have deadlines and cannot follow an obsolete selection. */
{
 const start=js.indexOf('function preview(i,b)'),end=js.indexOf("\\ndirectPost('categories',{kind:'live'})",start);
 const preview=js.slice(start,end<0?js.indexOf('function recommendationPlan(',start):end);
 assert.ok(preview.includes("request('epg',{category:i.category,id:i.id},8000)"));
 assert.ok(preview.includes("request('play',{item_token:d.token,relay_hls:cinemaOnly},15000)"));
 assert.ok(preview.includes("request('play',{item_token:i.token,relay_hls:true},15000)"));
 assert.ok(preview.includes('token===deviceToken&&v3.version===version&&profileId===profile&&profileDevice===device'));
 assert.ok(preview.includes('if(!selected())return null;return request('));
}

/* Automatic episode transitions must preserve authorization and bounded requests. */
(async()=>{
 const item={kind:'episode'},m={item,profile:'p',device:'d',token:'t',version:'r',serial:1},calls=[];
 const c=vm.createContext({marathonSession:m,active:true,playing:true,$:()=>({ended:true}),chosen:item,profileId:'p',profileDevice:'d',token:'t',v3:{direct:true,version:'r'},playSerial:1,preferences:()=>({marathon:true}),boundedCheck:(...args)=>{calls.push(args);return Promise.resolve({})}});
 vm.runInContext(js.slice(js.indexOf('function vodMediaEnded('),js.indexOf('function stop()',js.indexOf('function validMarathon('))),c);
 await c.marathonRequest(m,'episodes',{item_token:'fixture'});
 assert.equal(calls[0][0],'xtream/episodes');assert.equal(calls[0][1].token,'t');assert.equal(calls[0][2],30000);
 c.token='new';await assert.rejects(c.marathonRequest(m,'play',{}),/alterada/);assert.equal(calls.length,1);
 c.token='t';c.profileDevice='other';assert.equal(c.validMarathon(m),false);
 c.profileDevice='d';c.marathonSession=null;await assert.rejects(c.marathonRequest(m,'play',{}),/alterada/);assert.equal(calls.length,1);
 c.marathonSession=m;c.playSerial=2;assert.equal(c.validMarathon(m),false);
 c.playSerial=1;c.v3.version='new';assert.equal(c.validMarathon(m),false);

})().catch(e=>{console.error(e);process.exitCode=1});


/* Playback return is scoped to the same device, profile, source and catalogue. */
{
 const scope=vm.createContext({profileDevice:'d',profileId:'p',token:'t',rev:'r',current:'series',group:'g',query:'',active:true,v3:{direct:true,version:'r'}});
 vm.runInContext(js.slice(js.indexOf('function episodeScope('),js.indexOf('function restoreEpisodeOrigin(')),scope);
 const origin={scope:scope.episodeScope(),series:{id:'8',category:'g'}};
 const ep={direct:true,kind:'episode',version:'r',series_id:'8',category:'g'};
 assert.equal(scope.episodeReturnMatches(origin,ep),true);
 assert.equal(scope.episodeReturnMatches(origin,{...ep,series_id:'other'}),false);
 assert.equal(scope.episodeReturnMatches(origin,{...ep,category:'other'}),false);
 for(const [key,value] of [['profileId','other'],['profileDevice','other'],['token','other'],['rev','other'],['query','search'],['group','other'],['current','movie'],['active',false]]){
  const old=scope[key];scope[key]=value;assert.equal(scope.episodeReturnMatches(origin,ep),false,key);scope[key]=old;
 }
 scope.v3={direct:false,version:'r'};assert.equal(scope.episodeReturnMatches(origin,ep),false);
}


/* VOD format choice: source ordering is bounded, never rewrites an extension. */
{
 const ctx=vm.createContext({URL,location:{protocol:'https:'}});
 const start=js.indexOf('function vodCandidates('),end=js.indexOf('function startFullMedia(',start);
 assert.ok(start>=0&&end>start);
 vm.runInContext(js.slice(start,end),ctx);
 const primary='https://example.invalid/title.ts';
 const hls={format:'hls',url:'https://example.invalid/title.m3u8'};
 const mp4={format:'mp4',url:'https://example.invalid/title.mp4'};
 assert.deepEqual(Array.from(ctx.vodCandidates(primary,[hls,mp4],{})),[primary]);
 assert.deepEqual(Array.from(ctx.vodCandidates(primary,[],{})),[primary]);
 assert.deepEqual(Array.from(ctx.vodCandidates('http://example.invalid/title.mp4',[hls],{})),['http://example.invalid/title.mp4']);
 assert.deepEqual(Array.from(ctx.vodCandidates(primary,[{format:'mp4',url:'https://example.invalid/title.ts'},{format:'hls',url:'javascript:invalid'}],{})),[primary]);
 assert.deepEqual(Array.from(ctx.vodCandidates(hls.url,[hls],{})),[hls.url]);
 console.log('VOD candidate priority, source identity contract and protocol guards passed');
}
/* Resume waits for a real range; linear direct TS never replaces saved progress. */
{
 const v={readyState:1,duration:90,currentTime:0,seekable:{length:0},_wvMetric:{format:'HLS.js'}};
 let timerId=0,failures=0;const timers=new Map();v._wvResumeFailure=()=>failures++;const ctx=vm.createContext({active:true,playing:true,chosen:{kind:'movie'},resumeReady:false,resumeSeek:45,setTimeout:(fn,ms)=>{assert.equal(ms,8000);timers.set(++timerId,fn);return timerId},clearTimeout:id=>timers.delete(id)});
 vm.runInContext(js.slice(js.indexOf('function applyVodResume('),js.indexOf("$('video').onloadedmetadata=function(){applyVodResume",js.indexOf('function applyVodResume('))),ctx);
 v.classList={contains:k=>k==='hidden'};v.readyState=2;v.seekable={length:1,start:()=>0,end:()=>90};
 ctx.applyVodResume(v,true);assert.equal(ctx.resumeSeek,45);assert.equal(ctx.resumeReady,false);assert.equal(v.currentTime,0);assert.equal(timers.size,0);
 v.classList={contains:()=>false};v.readyState=1;v.seekable={length:0};
 ctx.applyVodResume(v);assert.equal(ctx.resumeSeek,45);assert.equal(ctx.resumeReady,false);
 v.seekable={length:1,start:()=>0,end:()=>90};ctx.applyVodResume(v);assert.equal(v.currentTime,45);assert.equal(ctx.resumeReady,false);assert.equal(ctx.resumeSeek,45);
 const pending=v._wvResumePending;
 v.currentTime=12;ctx.applyVodResume(v);assert.equal(v.currentTime,12);assert.equal(v._wvResumePending,pending);
 v.readyState=2;ctx.applyVodResume(v,true);assert.equal(ctx.resumeReady,false);
 v.currentTime=45;v.seeking=true;ctx.applyVodResume(v,true);assert.equal(ctx.resumeReady,false);
 v.seeking=false;v.readyState=1;ctx.applyVodResume(v,true);assert.equal(ctx.resumeReady,false);assert.equal(v._wvResumePending.seeked,true);
 v.readyState=2;ctx.applyVodResume(v);assert.equal(ctx.resumeReady,true);assert.equal(ctx.resumeSeek,0);assert.equal(v._wvResumePending,null);assert.equal(timers.size,0);
 ctx.resumeReady=false;ctx.resumeSeek=65;v.seekable={length:0};ctx.applyVodResume(v);assert.equal(v._wvResumePending.issued,false);
 const deadline=timers.get(v._wvResumePending.timer);deadline();assert.equal(failures,1);assert.equal(ctx.resumeSeek,65);assert.equal(ctx.resumeReady,false);
 v.seekable={length:1,start:()=>0,end:()=>90};v.currentTime=65;ctx.applyVodResume(v,true);assert.equal(ctx.resumeReady,false);
 ctx.chosen={kind:'movie'};ctx.applyVodResume(v);assert.equal(v._wvResumePending,null);deadline();assert.equal(failures,1);
 v.currentTime=45;console.log('WV_NATIVE_RESUME_DEADLINE_AND_DELAYED_DATA PASS');
 console.log('WV_NATIVE_RESUME_WAIT_FOR_SEEKED PASS');
 ctx.resumeReady=false;ctx.resumeSeek=50;v._wvMetric={format:'mpegts.js',linearOnly:true};ctx.applyVodResume(v);assert.equal(ctx.resumeSeek,50);assert.equal(ctx.resumeReady,false);assert.equal(v.currentTime,45);
 console.log('Deferred VOD resume and linear TS progress protection passed');
}

/* Same authorized HLS source: one native-to-MSE retry, then normal fallback. */
{
 const nodes={},calls=[],v={currentTime:15,classList:{remove(){}},controls:false};
 const ctx=vm.createContext({cinemaOnly:false,URL,location:{protocol:'https:'},$:id=>id==='video'?v:(nodes[id]||(nodes[id]={classList:{contains:()=>false},focus(){}})),playing:true,active:true,chosen:{kind:'movie'},resumeReady:true,retryPosition:0,autoRetryCount:2,msxCinema:false,resetTransport(){},show(){},clearCinemaIdle(){},clearMarathon(){},saveResume(){},attachMedia:(video,url,live,msg,fail,force)=>calls.push({url,live,fail,force})});
 vm.runInContext(loadingHelpers+js.slice(js.indexOf('function vodCandidates('),js.indexOf('function retryPlayback(')),ctx);
 const url='https://example.invalid/title.m3u8';
 ctx.startFullMedia(url);assert.equal(calls.length,1);assert.equal(calls[0].force,undefined);
 v._wvMetric={format:'HLS nativo',failure:'DECODE'};calls[0].fail('fixture',false);
 assert.equal(calls.length,2);assert.equal(calls[1].url,url);assert.equal(calls[1].force,true);assert.equal(ctx.resumeSeek,15);
 v._wvMetric={format:'HLS.js',failure:'DECODE'};calls[1].fail('fixture',false);
 assert.equal(calls.length,2);assert.match(nodes.playMsg.textContent,/Tente novamente/);
 // A refreshed authorization must still explicitly contain the preferred URL.
 const primary='https://example.invalid/alternate.m3u8';
 ctx.chosen={kind:'movie',vodPrimary:primary,alternatives:[{format:'hls',url}],vodLibraryUrl:url};
 ctx.startFullMedia(primary,undefined,url);
 assert.equal(calls.at(-1).url,url);assert.equal(calls.at(-1).force,true);
 ctx.chosen={kind:'movie',vodPrimary:primary,alternatives:[],vodLibraryUrl:url};
 ctx.startFullMedia(primary,undefined,url);
 assert.equal(calls.at(-1).url,primary);assert.notEqual(calls.at(-1).force,true);
 console.log('Same-source native HLS fallback is bounded and preserves position');
}

/* TS transport adapter: avoid redundant DOM writes and discard queued commands after error. */
(async()=>{
  let writes=0,raf=0,callbacks=new Map(),failures=[],seeks=[],pending=[],checkpoints=[],ended=0;
  function node(){const n={attrs:{},listeners:{},setAttribute(k,v){writes++;this.attrs[k]=v},getAttribute(k){return this.attrs[k]||null},addEventListener(k,v){this.listeners[k]=v},removeEventListener(k){delete this.listeners[k]}};
    for(const k of ['disabled','max','value','textContent']){let value=k==='disabled'?false:'';Object.defineProperty(n,k,{get:()=>value,set:v=>{writes++;value=v}})}return n}
  const nodes=Object.fromEntries(['mediaSeek','mediaBack10','mediaForward10','mediaToggle','mediaElapsed','mediaDuration'].map(k=>[k,node()]));
  nodes.mediaToggle.firstElementChild=node();nodes.mediaToggle.lastElementChild=node();
  const root={querySelector:k=>nodes[k.slice(1)],activeElement:null};
  const engine={ready:true,closed:false,error:null,duration:90,currentTime:20,confirmedPosition:20,drawn:1,paused:true,
    seek(target){seeks.push(target);return new Promise((resolve,reject)=>pending.push({resolve,reject,target}))}};
  const c=vm.createContext({requestAnimationFrame:fn=>{callbacks.set(++raf,fn);return raf},cancelAnimationFrame:id=>callbacks.delete(id)});
  vm.runInContext(fs.readFileSync('experimental/ts_controls.mjs','utf8').replace('export function bindTsControls','function bindTsControls'),c);
  const binding=c.bindTsControls({engine,root,scope:{},isCurrent:()=>true,onError:e=>failures.push(e),onEnded:()=>ended++,onCheckpoint:(_s,r)=>checkpoints.push(r)});
  writes=0;for(let i=0;i<20;i++)binding.refresh();assert.equal(writes,0,'unchanged state must not mutate DOM');
  engine.currentTime=21;binding.refresh();assert.equal(writes,2,'only elapsed label and progress need updating');
  const first=binding.seek(65);binding.seekRelative(10);binding.seek(89);binding.seekRelative(-10);assert.deepEqual(seeks,[65]);
  // A target clock jump without a rendered frame must not advance the UI.
  engine.currentTime=65;binding.refresh();assert.equal(nodes.mediaSeek.value,'20');assert.equal(nodes.mediaElapsed.textContent,'0:20');
  // Stale final frame while a seek is pending must not trigger marathon/end.
  engine.currentTime=90;engine.confirmedPosition=89.9;
  const tick=Array.from(callbacks.entries())[0];callbacks.delete(tick[0]);tick[1](200);assert.equal(ended,0);
  engine.currentTime=20;engine.confirmedPosition=20;pending.shift().reject(Error('fixture seek failure'));await first;
  assert.equal(failures.length,1);assert.deepEqual(seeks,[65]);assert.equal(checkpoints.length,0);
  root.activeElement=nodes.mediaSeek;
  const next=binding.seek(45);const p=pending.shift();engine.currentTime=p.target;engine.confirmedPosition=p.target;engine.drawn++;p.resolve();await next;
  assert.equal(nodes.mediaSeek.value,'45','focused seek bar must show the confirmed target when the command finishes');
  assert.equal(nodes.mediaElapsed.textContent,'0:45');
  engine.currentTime=46;binding.refresh();assert.equal(nodes.mediaSeek.value,'46','focus alone must not freeze playback progress');
  nodes.mediaSeek.value='70';nodes.mediaSeek.listeners.input();engine.currentTime=47;binding.refresh();assert.equal(nodes.mediaSeek.value,'70','do not overwrite a real range edit');assert.equal(nodes.mediaElapsed.textContent,'0:47');
  nodes.mediaSeek.listeners.pointercancel();assert.equal(nodes.mediaSeek.value,'47');
  nodes.mediaSeek.value='71';nodes.mediaSeek.listeners.input();nodes.mediaSeek.listeners.blur();assert.equal(nodes.mediaSeek.value,'47');
  assert.deepEqual(seeks,[65,45],'cancelled edits never seek');
  engine.currentTime=45;binding.refresh();root.activeElement=null;
  assert.deepEqual(seeks,[65,45]);assert.equal(checkpoints[0].position,45);
  // Repeated keydown events coalesce; keyup drops repeats not yet submitted.
  const confirm=()=>{const p=pending.shift();engine.currentTime=p.target;engine.confirmedPosition=p.target;engine.drawn++;p.resolve()};
  const held=binding.seekRelative(10);
  for(let i=0;i<20;i++)binding.seekRelative(10,true);
  binding.releaseRemoteSeek();confirm();await held;
  assert.deepEqual(seeks,[65,45,55]);assert.equal(pending.length,0);
  // If still held, only one more ten-second step can be queued.
  const continuous=binding.seekRelative(-10);
  for(let i=0;i<20;i++)binding.seekRelative(-10,true);
  confirm();await continuous;assert.deepEqual(seeks,[65,45,55,45,35]);
  binding.releaseRemoteSeek();confirm();await new Promise(r=>setImmediate(r));assert.equal(pending.length,0);
  // Separate physical taps remain queued even if release fires.
  const tap=binding.seekRelative(10);binding.seekRelative(10);binding.releaseRemoteSeek();
  confirm();await tap;assert.deepEqual(seeks,[65,45,55,45,35,45,55]);confirm();await new Promise(r=>setImmediate(r));
  console.log('WV_TS_REMOTE_REPEAT_RELEASE PASS');
  binding.dispose(false);assert.equal(callbacks.size,0);
  console.log('WV_TS_CONTROL_IDLE_WRITES_AND_FAILED_QUEUE PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Actual TS engine seek completion is tied to a drawn frame from the new session. */
(async()=>{
  let now=0,scheduled=[],resumes=0,failures=[];
  const c=vm.createContext({performance:{now:()=>now},setTimeout:fn=>{scheduled.push(fn)},console});
  vm.runInContext(fs.readFileSync('experimental/ts_transport.mjs','utf8').replace(/export class /g,'class ')+'\nthis.TsTransport=TsTransport;',c);
  const e=new c.TsTransport({}, {getContext:()=>({})},{resume:async()=>{resumes++}});
  e.ready=true;e.duration=90;e.paused=false;e.confirmedPosition=20;
  e.startAt=async target=>{e.session={target,firstDrawn:false};return e.session};
  e.failSource=err=>{failures.push(err);e.error=err;e.session=null};
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  let completed=false;
  const first=e.seek(45.25).then(()=>{completed=true});
  await flush();assert.equal(completed,false);assert.equal(e.confirmedPosition,20);assert.equal(resumes,0);
  e.session.firstDrawn=true;e.confirmedPosition=45.3;scheduled.shift()();await first;
  assert.equal(completed,true);assert.equal(resumes,1);
  const canceled=e.seek(60);const rejected=assert.rejects(canceled,/TS seek canceled/);await flush();e.intent++;scheduled.shift()();await rejected;
  assert.equal(resumes,1);assert.equal(e.confirmedPosition,45.3);
  const timeout=e.seek(70);const timed=assert.rejects(timeout,/TS seek first frame timeout/);await flush();now=8001;scheduled.shift()();await timed;
  assert.equal(failures.length,1);assert.equal(e.confirmedPosition,45.3);assert.equal(resumes,1);
  console.log('WV_TS_SEEK_WAIT_FOR_DRAWN_FRAME PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Exercise the actual TS startAt/render/seek path with a discontinuous sample.
   The fake demuxer supplies timestamps; this is not a real-media qualification. */
(async()=>{
  let frames=new Map(),nextFrame=0,painted=0,closed=0,resumed=0,sourceReleased=0;
  let timestamp=75;
  const video={canDecode:async()=>true,getFirstTimestamp:async()=>100};
  const track={canDecode:async()=>true};
  const lib={VideoSampleSink:class{async *samples(){yield {timestamp:100+timestamp,toVideoFrame:()=>({close(){closed++}}),close(){}}}},AudioBufferSink:class{async *buffers(start){yield {timestamp:start,buffer:{duration:.5}}}}};
  const audio={currentTime:0,suspend:async()=>{},resume:async()=>{resumed++},createBufferSource:()=>({connect(){},disconnect(){},start(){},stop(){}})};
  const c=vm.createContext({performance:{now:()=>0},setTimeout,requestAnimationFrame:fn=>{frames.set(++nextFrame,fn);return nextFrame},cancelAnimationFrame:id=>frames.delete(id),console});
  vm.runInContext(fs.readFileSync('experimental/ts_transport.mjs','utf8').replace(/export class /g,'class ')+'\nthis.TsTransport=TsTransport;',c);
  const e=new c.TsTransport(lib,{width:16,height:16,getContext:()=>({drawImage(){painted++}})},audio);
  e.ready=true;e.duration=90;e.paused=false;e.position=20;e.confirmedPosition=20;
  e.makeInput=()=>({getPrimaryVideoTrack:async()=>video,getAudioTracks:async()=>[track],dispose(){}});
  e.releaseSource=()=>{sourceReleased++};
  const render=async()=>{for(let i=0;i<100&&!frames.size;i++)await new Promise(r=>setTimeout(r,5));assert.ok(frames.size,'decoder scheduled a frame');const [id,fn]=frames.entries().next().value;frames.delete(id);fn()};
  const wrong=e.seek(45),rejected=assert.rejects(wrong,/TS seek frame outside requested position/);
  await render();await rejected;
  assert.equal(e.confirmedPosition,20);assert.equal(e.position,20);assert.equal(painted,0);assert.equal(closed,1);assert.equal(resumed,0);assert.equal(sourceReleased,1);assert.equal(e.paused,true);
  timestamp=45.2;
  const good=e.seek(45);await render();await good;
  assert.ok(Math.abs(e.confirmedPosition-45.2)<.001);assert.equal(painted,1);assert.equal(closed,2);
  e.stopSession();assert.equal(frames.size,0);
  console.log('WV_TS_SEEK_TIMESTAMP_DISCONTINUITY_GUARD PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Actual transport backpressure: paused queues do not poll or grow;
   consumption wakes producers and cancellation releases both blocked tasks. */
(async()=>{
  let callbacks=new Map(),raf=0,closed=0,generated=0,disposed=0;
  const video={getFirstTimestamp:async()=>100},track={canDecode:async()=>true};
  const lib={VideoSampleSink:class{async *samples(start){for(let i=0;i<60;i++){generated++;yield {timestamp:start+i*.1,toVideoFrame:()=>({close(){closed++}}),close(){}}}}},AudioBufferSink:class{async *buffers(start){for(let i=0;i<60;i++)yield {timestamp:start+i*.1,buffer:{duration:.1}}}}};
  const audio={currentTime:0,suspend:async()=>{},resume:async()=>{},createBufferSource:()=>({connect(){},disconnect(){},start(){},stop(){}})};
  const c=vm.createContext({performance:{now:()=>0},setTimeout,requestAnimationFrame:fn=>{callbacks.set(++raf,fn);return raf},cancelAnimationFrame:id=>callbacks.delete(id)});
  vm.runInContext(fs.readFileSync('experimental/ts_transport.mjs','utf8').replace(/export class /g,'class ')+'\nthis.TsTransport=TsTransport;',c);
  const e=new c.TsTransport(lib,{width:16,height:16,getContext:()=>({drawImage(){}})},audio);
  e.duration=90;e.ready=true;e.makeInput=()=>({getPrimaryVideoTrack:async()=>video,getAudioTracks:async()=>[track],dispose(){disposed++}});
  const s=await e.startAt(20,true);
  const spin=async pred=>{for(let i=0;i<100&&!pred();i++)await new Promise(r=>setTimeout(r,1));assert.ok(pred())};
  await spin(()=>s.waiters.video&&s.waiters.audio);
  const tick=()=>{const [id,fn]=callbacks.entries().next().value;callbacks.delete(id);fn()};
  tick();await spin(()=>s.waiters.video&&s.frames.length===8);
  const waits=[s.queueWaits.video,s.queueWaits.audio],count=generated;
  for(let i=0;i<20;i++){tick();await Promise.resolve()}
  assert.deepEqual([s.queueWaits.video,s.queueWaits.audio],waits);
  assert.equal(generated,count);assert.equal(s.frames.length,8);
  assert.ok(s.nodes.size<=96);
  e.paused=false;audio.currentTime=.6;tick();
  await spin(()=>s.queueWaits.video>waits[0]&&s.queueWaits.audio>waits[1]);
  assert.ok(s.peakFrames<=8&&s.peakNodes<=96);
  e.stopSession();await Promise.all(s.tasks);
  assert.equal(s.waiters.video,null);assert.equal(s.waiters.audio,null);assert.equal(s.frames.length,0);assert.equal(s.nodes.size,0);assert.equal(callbacks.size,0);assert.equal(disposed,1);assert.ok(closed>0);
  console.log('WV_TS_BACKPRESSURE_NO_PAUSED_POLL PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Return to the same logical history poster, even if the row is rebuilt/reordered. */
(()=>{
 const make=(key,top=100)=>({dataset:{personalKey:key},getBoundingClientRect:()=>({top}),focus(){focused=this}});
 let focused=null,scrolled=0,remote=null,oldRemoved=false;
 const original=make('movie-a'),other=make('movie-b'),replacement=make('movie-a',120),fallback=make('hero');
 const old={contains:n=>n===original,querySelector:()=>({scrollLeft:80}),remove(){oldRemoved=true}};
 const rail={scrollLeft:0,querySelectorAll:()=>[other,replacement]};
 const hero={nextSibling:null,querySelector:()=>fallback};
 const content={querySelector:sel=>sel==='.homeHero'?hero:sel==='.continueSection'?old:rail,insertBefore(){}};
 const c=vm.createContext({document:{createDocumentFragment:()=>({})},window:{scrollBy:(x,y)=>scrolled=y},continueRow(){},usableFocus:n=>!!n,remoteFocus:n=>{remote=n}});
 vm.runInContext(js.slice(js.indexOf('function refreshReturnedHistory('),js.indexOf('function continueRow(')),c);
 assert.equal(c.refreshReturnedHistory(content,original),true);
 assert.equal(focused,replacement);assert.equal(remote,replacement);assert.equal(rail.scrollLeft,80);assert.equal(scrolled,20);assert.equal(oldRemoved,true);
 console.log('WV_HISTORY_RETURN_FRESH_LOGICAL_FOCUS PASS');
})();

/* Full history screen: new checkpoint, same title focus, stale profile click rejected. */
(()=>{
 const make=(tag,cls='',text='')=>({tag,cls,text,dataset:{},children:[],isConnected:true,classList:{contains:c=>cls.split(' ').includes(c)},appendChild(n){this.children.push(n)},get firstElementChild(){return this.children[0]||null},set textContent(t){this.children.forEach(n=>n.isConnected=false);this.children=[]},focus(){},addEventListener(){}});
 const root=make('div'),catalog=make('div');let chosen=null,focused=null,checkpoint=25;
 const record=()=>({kind:'movie',version:'r1',id:'2',name:'Filme 2',position:checkpoint,duration:36,updated:2});
 const ctx=vm.createContext({heroTimer:null,requestSerial:0,profileId:'A',profileDevice:'dev',token:'t',v3:{version:'r1'},current:'recent',active:true,playing:false,$:id=>id==='content'?root:catalog,el:make,btn:(text,fn,cls)=>Object.assign(make('button',cls,text),{onclick:fn}),currentProfile:()=>({name:'A'}),readRecent:()=>({movie:record()}),readResume:()=>({movie:record()}),resumeKey:()=> 'movie',resumeItem:i=>{chosen=i},usableFocus:n=>!!n,remoteFocus:n=>{focused=n},focusFirst(){},homeCoverRequest:()=>Promise.resolve(null)});
 vm.runInContext(js.slice(js.indexOf('function historyReturnTarget('),js.indexOf('var homeCoverActive=')),ctx);
 ctx.recentScreen('movie');const old=focused;assert.ok(ctx.historyReturnTarget(old,record()));old.onclick();assert.equal(chosen.position,25);
 checkpoint=12;ctx.recentScreen('movie');assert.notEqual(focused,old);focused.onclick();assert.equal(chosen.position,12);
 ctx.profileId='B';chosen=null;focused.onclick();assert.equal(chosen,null);
 console.log('WV_FULL_HISTORY_RETURN_FRESH_SCOPE PASS');
})();

/* History artwork: one authorized request per card; no stale or insecure cover. */
(async()=>{
 const pending=[],calls=[],images=[];
 let valid=true;
 const button=()=>({isConnected:true,handlers:{},addEventListener(name,fn){this.handlers[name]=fn}});
 const art=()=>({isConnected:true,children:[],appendChild(img){this.children.push(img)}});
 const c=vm.createContext({homeCoverRequest:(i,guard)=>new Promise(resolve=>{calls.push({i,guard});pending.push(resolve)}),coverImage:url=>{images.push(url);return {url}}});
 vm.runInContext(js.slice(js.indexOf('function bindRecentCover('),js.indexOf('function recentScreen(')),c);
 const b=button(),a=art();c.bindRecentCover({id:'1'},b,a,()=>valid,true);
 await Promise.resolve();assert.equal(calls.length,1);b.handlers.focus();b.handlers.pointerenter();assert.equal(calls.length,1);
 pending.shift()({logo:'https://example.invalid/cover.jpg'});await Promise.resolve();assert.equal(a.children.length,1);
 const lazy=button(),lazyArt=art();c.bindRecentCover({id:'2'},lazy,lazyArt,()=>valid,false);await Promise.resolve();assert.equal(calls.length,1);
 lazy.handlers.focus();assert.equal(calls.length,2);valid=false;assert.equal(calls[1].guard(),false);
 pending.shift()({logo:'https://example.invalid/stale.jpg'});await Promise.resolve();assert.equal(lazyArt.children.length,0);
 valid=true;const bad=button(),badArt=art();c.bindRecentCover({id:'3'},bad,badArt,()=>valid,false);bad.handlers.focus();pending.shift()({logo:'http://example.invalid/insecure.jpg'});await Promise.resolve();assert.equal(badArt.children.length,0);
 assert.deepEqual(images,['https://example.invalid/cover.jpg']);
 console.log('WV_RECENT_AUTHORIZED_COVER_LAZY_SCOPE PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Home vertical remote navigation: visible cards only, no descendant scan. */
(()=>{
 const rect=(left,right)=>({left,right,width:right-left});
 let checked=0;
 const tile=(left,right,enabled=true)=>({enabled,classList:{contains:k=>k==='tile'},getBoundingClientRect:()=>rect(left,right)});
 const cards=Array.from({length:60},(_,i)=>tile(i*100-2000,i*100-1910));
 const rail={children:cards,classList:{contains:()=>false},getBoundingClientRect:()=>rect(0,500)};
 const c=vm.createContext({usableFocus:n=>{checked++;return !!n&&n.enabled}});
 vm.runInContext(js.slice(js.indexOf('function nearestVisibleHomeCard('),js.indexOf('function vodRemoteSeek(')),c);
 assert.equal(c.nearestVisibleHomeCard(rail,245),cards[22]);assert.equal(checked,5);
 cards[22].enabled=false;assert.equal(c.nearestVisibleHomeCard(rail,245),cards[21]);
 const wrap=t=>({classList:{contains:k=>k==='continueCard'},getBoundingClientRect:t.getBoundingClientRect,querySelector:()=>t});
 const history={children:cards.map(wrap),classList:{contains:k=>k==='continueRail'},getBoundingClientRect:rail.getBoundingClientRect};
 assert.equal(c.nearestVisibleHomeCard(history,345),cards[23]);
 rail.children.push({classList:{contains:()=>false}});assert.equal(c.nearestVisibleHomeCard(rail,345),null);
 console.log('WV_HOME_VERTICAL_VISIBLE_CARD_FAST_PATH PASS');
})();

/* Restore a cached, exited Cinema document through fresh session validation. */
(()=>{
 let reloads=0,removed=[];
 const c=vm.createContext({cinemaOnly:true,msxCinema:true,cinemaBackLeaving:false,window:{location:{reload(){reloads++}}},localStorage:{removeItem:k=>removed.push(k)}});
 vm.runInContext(js.slice(js.indexOf('function recoverExitedCinemaPage('),js.indexOf("window.addEventListener('pagehide',markUnexpectedCinemaReturn)")),c);
 assert.equal(c.recoverExitedCinemaPage({persisted:true}),false);
 c.cinemaBackLeaving=true;assert.equal(c.recoverExitedCinemaPage({persisted:false}),false);
 c.msxCinema=false;assert.equal(c.recoverExitedCinemaPage({persisted:true}),false);
 c.msxCinema=true;assert.equal(c.recoverExitedCinemaPage({persisted:true}),true);
 assert.equal(reloads,1);assert.deepEqual(removed,['wv_cinema_confirmed_exit_v1','wv_cinema_unconfirmed_return_v1']);
 c.localStorage.removeItem=()=>{throw Error('storage unavailable')};
 assert.equal(c.recoverExitedCinemaPage({persisted:true}),true);assert.equal(reloads,2);
 console.log('WV_CINEMA_CACHED_EXIT_RECOVERY_SCOPE PASS');
})();

/* Retry diagnostics preserve a bounded, sanitized sequence, not source data. */
(async()=>{
  const nodes={video:{currentTime:0},playRetry:{disabled:false},playMsg:{textContent:''}};
  const r=vm.createContext({cinemaOnly:false,active:true,playing:true,chosen:{kind:'movie',seq:1,version:'r1'},token:'fixture-token',rev:'r1',playSerial:0,resumeReady:false,retryPosition:0,retryBusy:false,playbackRetryTimer:null,autoRetryCount:0,lastMedia:{},$:id=>nodes[id],clearMarathon(){},clearTimeout(){},saveResume(){},detachMedia(){},show(){},boundedCheck:()=>new Promise(()=>{})});
  vm.runInContext(js.slice(js.indexOf('function retryPlayback()'),js.indexOf('var marathonSession=')),r);
  for(const code of ['NETWORK','STALL','TIMEOUT','DECODE','TS_TRANSPORT','https://secret.invalid/token','AUTH']){
    r.retryBusy=false;r.lastMedia={failure:code};r.retryPlayback();
  }
  assert.equal(r.chosen._wvRetryAudit.count,7);
  assert.deepEqual(Array.from(r.chosen._wvRetryAudit.recent),['TIMEOUT','DECODE','TS_TRANSPORT','UNKNOWN','AUTH']);
  assert.deepEqual(Array.from(r.lastMedia.retryCauses),Array.from(r.chosen._wvRetryAudit.recent));
  const report=diagnostic.retryDiagnostic(r.lastMedia);
  assert.ok(report.includes('WV-TIME → WV-DECODE → WV-TS → Não identificada → WV-AUTH'));
  assert.ok(!/secret|https:|token/.test(report));
  const poisoned=diagnostic.retryDiagnostic({retryCount:2,retryCause:'AUTH',retryCauses:['https://secret.invalid','AUTH','__proto__']});
  assert.ok(!/secret|https:|__proto__/.test(poisoned));
  console.log('WV_RETRY_CAUSE_HISTORY_BOUNDED PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Keep unsupported browsers out of the modern parser: lazy fixed module loader. */
(async()=>{
 const bridge=fs.readFileSync('experimental/cinema_ts_bridge.js','utf8');
 new vm.Script(bridge);
 assert.ok(!/\b(?:import\s*\(|async\s+function|await\s+)/.test(bridge));
 const a=bridge.indexOf('    var runtimePromise=null;'),b=bridge.indexOf('    function updateTsReport(',a);
 assert.ok(a>=0&&b>a);
 const scripts=[],timers=new Map();let seq=0;
 const c=vm.createContext({window:{},document:{createElement:()=>({remove(){this.removed=true}}),head:{appendChild:s=>scripts.push(s)}},setTimeout:fn=>{timers.set(++seq,fn);return seq},clearTimeout:id=>timers.delete(id)});
 vm.runInContext(bridge.slice(a,b),c);
 const p=c.loadTsRuntime();assert.equal(p,c.loadTsRuntime());assert.equal(scripts.length,1);
 assert.equal(scripts[0].type,'module');assert.equal(scripts[0].src,'/lab-ts/ts_runtime_loader.mjs');
 const rejected=assert.rejects(p,/TS module loader failed/);scripts[0].onerror();await rejected;assert.ok(scripts[0].removed);assert.equal(timers.size,0);
 const q=c.loadTsRuntime();assert.equal(scripts.length,2);c.window.__wvTsLoadModules=()=>{};scripts[1].onload();assert.equal(await q,c.window.__wvTsLoadModules);assert.equal(await c.loadTsRuntime(),c.window.__wvTsLoadModules);assert.equal(timers.size,0);
 console.log('WV_TS_LAZY_MODULE_CLASSIC_BRIDGE PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

/* Real bridge recovery helper: early confirmed frames override an older retry
   point, while an unopened or obsolete decoder must not change it. */
{
  const persisted=[],scope={item:'fixture'};
  const c=vm.createContext({retryPosition:45,validVodCheckpointScope:s=>s===scope,saveConfirmedVodCheckpoint:(s,row)=>persisted.push(row.position)});
  const bridge=fs.readFileSync('experimental/cinema_ts_bridge.js','utf8');
  const a=bridge.indexOf('function rememberTsRetry('),z=bridge.indexOf('function dispose(save)',a);
  assert.ok(a>=0&&z>a);vm.runInContext(bridge.slice(a,z),c);
  const session={scope,engine:{drawn:0,confirmedPosition:0,duration:90}};
  assert.equal(c.rememberTsRetry(session),false);assert.equal(c.retryPosition,45);
  session.engine.drawn=1;session.engine.confirmedPosition=4.2;
  assert.equal(c.rememberTsRetry(session),true);assert.equal(c.retryPosition,4.2);assert.deepEqual(persisted,[4.2]);
  session.engine.confirmedPosition=0;assert.equal(c.rememberTsRetry(session),true);assert.equal(c.retryPosition,0);
  session.engine.confirmedPosition=22;assert.equal(c.rememberTsRetry(session),true);assert.equal(c.retryPosition,22);assert.deepEqual(persisted,[4.2,0,22]);
  session.scope={};session.engine.confirmedPosition=2;assert.equal(c.rememberTsRetry(session),false);assert.equal(c.retryPosition,22);
  session.scope=scope;session.engine.confirmedPosition=NaN;assert.equal(c.rememberTsRetry(session),false);assert.equal(c.retryPosition,22);
  console.log('WV_TS_RETRY_EARLY_CONFIRMED_POSITION PASS');
}

/* Native VOD controls: no redundant writes, no partial seek to a range edge. */
{
  let writes=0,wakes=0;
  function node(){const n={attrs:{},setAttribute(k,v){writes++;this.attrs[k]=v},getAttribute(k){return this.attrs[k]||null}};
    for(const k of ['disabled','max','value','textContent']){let v=k==='disabled'?false:'';Object.defineProperty(n,k,{get:()=>v,set:x=>{writes++;v=x}})}return n}
  const nodes=Object.fromEntries(['mediaSeek','mediaBack10','mediaForward10','mediaToggle','mediaElapsed','mediaDuration'].map(k=>[k,node()]));
  nodes.mediaToggle.firstElementChild=node();nodes.mediaToggle.lastElementChild=node();
  const video=nodes.video={currentTime:20,duration:90,readyState:4,paused:true,ended:false,seeking:false,error:null,classList:{contains:()=>false},seekable:{length:2,start:i=>[0,40][i],end:i=>[21,90][i]}};
  const c=vm.createContext({playing:true,active:true,chosen:{kind:'movie'},resumeReady:true,retryPosition:18,$:id=>nodes[id],document:{activeElement:null},mediaClock:n=>String(Math.floor(n)),wakeCinema:()=>wakes++});
  vm.runInContext(js.slice(js.indexOf('function transportSeekable('),js.indexOf('function applyTransportFit(')),c);
  c.refreshTransport();writes=0;for(let i=0;i<20;i++)c.refreshTransport();assert.equal(writes,0);
  c.document.activeElement=nodes.mediaSeek;
  video.currentTime=21;c.refreshTransport();assert.equal(writes,2);assert.equal(nodes.mediaSeek.value,'21');
  nodes.mediaSeek._wvNativeEditing=true;nodes.mediaSeek.value='70';video.currentTime=20;c.refreshTransport();assert.equal(nodes.mediaSeek.value,'70');
  nodes.mediaSeek._wvNativeEditing=false;video.currentTime=21;c.refreshTransport();assert.equal(nodes.mediaSeek.value,'21');
  assert.equal(c.seekTransport(31),false);assert.equal(video.currentTime,21);assert.equal(c.retryPosition,18);assert.equal(wakes,0);
  assert.equal(c.seekTransport(45),true);assert.equal(video.currentTime,45);assert.equal(c.retryPosition,21);assert.equal(wakes,1);
  video._wvMetric={linearOnly:true};assert.equal(c.seekTransport(55),false);assert.equal(video.currentTime,45);
  video._wvMetric=null;video.classList={contains:k=>k==='hidden'};assert.equal(c.seekTransport(55),false);c.refreshTransport();assert.equal(nodes.mediaSeek.disabled,true);assert.equal(video.currentTime,45);
  video.classList={contains:()=>false};video.error={code:2};assert.equal(c.seekTransport(55),false);c.refreshTransport();assert.equal(nodes.mediaSeek.disabled,true);assert.equal(video.currentTime,45);
  console.log('WV_NATIVE_VOD_IDLE_WRITES_AND_EXACT_SEEK PASS');
}

/* Removing a continuation must keep the independent history accurate and
   never mutate another profile or display a removal that failed to persist. */
{
  let focused=null,writes=0,canWrite=false;
  function node(tag,cls,txt){return {tag,cls,textContent:txt||'',children:[],dataset:{},style:{},isConnected:true,appendChild(n){n.parent=this;this.children.push(n);return n},setAttribute(){},focus(){focused=this},remove(){this.isConnected=false;this.parent.children=this.parent.children.filter(n=>n!==this)}}}
  const find=(n,cls)=>n.cls===cls?n:n.children.map(c=>find(c,cls)).find(Boolean);
  const key='fixture',item={direct:true,version:'r1',kind:'movie',name:'Filme',category:'1',id:'1',duration:120,position:90,updated:2};
  let resume={[key]:item},recent={[key]:{...item,position:30,updated:1}};
  const root=node('div','root');
  const c=vm.createContext({v3:{version:'r1'},active:true,playing:false,requestSerial:1,profileId:'A',profileDevice:'dev',token:'fixture',readResume:()=>({...resume}),readRecent:()=>({...recent}),writeResume:d=>{writes++;if(!canWrite)return false;resume=d;return true},el:node,btn:(txt,fn,cls)=>Object.assign(node('button',cls,txt),{onclick:fn}),itemKey:()=>key,homeCoverRequest:()=>Promise.resolve(null)});
  vm.runInContext(js.slice(js.indexOf('function continueRow('),js.indexOf('function homePersonalRows(')),c);
  c.continueRow(root);
  const remove=find(root,'resumeRemove'),card=find(root,'continueTile'),bar=find(root,'continueFill');
  assert.equal(bar.style.width,'75%');
  c.profileId='B';remove.onclick();assert.equal(writes,0);assert.ok(resume[key]);
  c.profileId='A';remove.onclick();assert.equal(writes,1);assert.equal(remove.isConnected,true);assert.equal(bar.style.width,'75%');
  canWrite=true;remove.onclick();assert.equal(writes,2);assert.equal(resume[key],undefined);assert.equal(recent[key].position,30);assert.equal(bar.style.width,'25%');assert.equal(focused,card);assert.equal(remove.isConnected,false);
  console.log('WV_HOME_REMOVE_RESUME_SCOPE_AND_PROGRESS PASS');
}

/* The candidate must never hand rejected original TS to the default engine. */
{
 const bridge=fs.readFileSync('experimental/cinema_ts_bridge.js','utf8');
 const start=bridge.indexOf('function tsRoute('),end=bridge.indexOf('var audioPreference=expectedRetry===chosen?',start);
 assert.ok(start>=0&&end>start);
 const movie={kind:'movie'},episode={kind:'episode'},live={kind:'live'};
 let native=0,detached=0,focus=0,network=0;
 const nodes={video:{classList:{add(){}},controls:true},mediaTracks:{},playMsg:{},nativeSelectionHint:{hidden:false},back:{focus(){focus++}}};
 const visibility={};
 const c=vm.createContext({URL,location:{href:'https://fixture.invalid/tv',protocol:'https:'},chosen:movie,expectedRetry:null,expectedAudio:null,resumeReady:true,lastMedia:null,$:id=>nodes[id],originalStart(){native++},originalDetach(){detached++},dispose(){},clearPlaybackRetry(){},clearCinemaIdle(){},clearMarathon(){},resetTransport(){},show(id,visible){visibility[id]=visible},mediaLoadingState(){},network:()=>network++});
 vm.runInContext(bridge.slice(start,end)+'network();}',c);
 const parse=u=>new URL(u);
 assert.equal(c.tsRoute(movie,parse('https://fixture.invalid/movie.ts'),false,true),'cinema');
 assert.equal(c.tsRoute(episode,parse('https://fixture.invalid/movie.ts'),true,true),'cinema');
 assert.equal(c.tsRoute(movie,parse('http://fixture.invalid/movie.ts'),false,false),'cinema');
 assert.equal(c.tsRoute(live,parse('http://fixture.invalid/live.ts'),false,true),'native');
 c.startFullMedia('http://fixture.invalid/movie.ts');
 assert.equal(c.lastMedia.failure,'HTTP');assert.equal(c.resumeReady,false);assert.equal(nodes.mediaTracks.disabled,true);
 assert.equal(visibility.playBlocked,true);assert.equal(visibility.playNativeReturn,false);assert.equal(visibility.playRetry,false);assert.equal(nodes.nativeSelectionHint.hidden,true);
 c.startFullMedia('https://user:password@fixture.invalid/movie.ts');
 assert.equal(c.lastMedia.failure,'ADDRESS');assert.ok(!nodes.playMsg.textContent.includes('password'));assert.equal(visibility.playBlocked,false);assert.equal(visibility.playNativeReturn,false);
 c.expectedRetry=movie;c.startFullMedia('https://fixture.invalid/movie.mp4');
 assert.equal(c.lastMedia.failure,'ADDRESS');assert.equal(c.expectedRetry,null);
 assert.equal(native,0);assert.equal(network,0);assert.equal(detached,3);assert.equal(focus,3);
 c.startFullMedia('https://fixture.invalid/movie.m3u8');assert.equal(native,1);
 c.chosen=live;c.startFullMedia('https://fixture.invalid/live.ts');assert.equal(native,2);
 c.chosen=episode;c.startFullMedia('https://fixture.invalid/movie.ts');assert.equal(network,1);
 console.log('WV_TS_ROUTE_NO_SILENT_FALLBACK PASS');
}

/* The real TS report must expose safe reason codes even before opening a decoder. */
{
 const bridge=fs.readFileSync('experimental/cinema_ts_bridge.js','utf8');
 const start=bridge.indexOf('diagnosticReport=function(m){'),end=bridge.indexOf('cinemaCanHide=function()',start);
 assert.ok(start>=0&&end>start);
 const ctx=vm.createContext({session:null,updateTsReport(){},originalReport:diagnostic.diagnosticReport,diagnosticReason:diagnostic.diagnosticReason,retryDiagnostic:diagnostic.retryDiagnostic});
 vm.runInContext(bridge.slice(start,end),ctx);
 const blocked=ctx.diagnosticReport({format:'TS Cinema',state:'source',failure:'HTTP',url:'http://secret.invalid/user/password',token:'private-token'});
 assert.ok(blocked.includes('WV-HTTPS'));assert.ok(blocked.includes('APIs de decodificação: Não consultadas'));
 assert.ok(blocked.includes('fonte HTTPS autorizada'));assert.ok(!/secret|password|private-token|player nativo|http:\/\//i.test(blocked));
 const address=ctx.diagnosticReport({format:'TS Cinema',state:'source',failure:'ADDRESS'});assert.ok(address.includes('WV-URL'));
 const transport=ctx.diagnosticReport({format:'TS Cinema',state:'transient',failure:'TS_TRANSPORT',capable:true,retryCount:2,retryCause:'TS_TRANSPORT'});assert.ok(transport.includes('WV-TS'));assert.ok(transport.includes('Reaberturas nesta sessão: 2'));
 const invalid=ctx.diagnosticReport({format:'TS Cinema',state:'__proto__',failure:'https://secret.invalid',capable:false});assert.ok(invalid.includes('Estado: Não identificado'));assert.ok(!/secret|__proto__|object Object/.test(invalid));assert.ok(invalid.includes('Indisponíveis'));
 assert.ok(ctx.diagnosticReport({format:'HTML5',failure:'HTTP'}).includes('WV-HTTPS'));
 console.log('WV_TS_DIAGNOSTIC_SAFE_REASON PASS');
}

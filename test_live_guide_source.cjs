const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('server.py','utf8');
// Python string literal escape layer in the embedded JS.
const js=source.slice(source.indexOf('/* BEGIN LIVE GUIDE SOURCE */'),source.indexOf('/* END LIVE GUIDE SOURCE */')).replace(/\\\\/g,'\\');
const extended=source.slice(source.indexOf('var liveExtendedCache='),source.indexOf('function scheduleText(',source.indexOf('var liveExtendedCache=')));
let calls=[],resolveLate;
const payload={title:'Real',start:4,end:5};
const c=vm.createContext({
 active:true,token:'auth',rev:'r1',profileDevice:'mac',profileId:'p1',
 itemKey:i=>i.direct?['xtream',i.version,i.category,i.id].join('|'):['v3',i.version,i.seq].join('|'),
 AbortController,Date,Intl,
 boundedCheck(path,body,timeout){
   calls.push({path,body:JSON.parse(JSON.stringify(body)),timeout});
   if(!body.day&&body.seq===7)return new Promise(resolve=>resolveLate=resolve);
   return Promise.resolve(body.day?{programs:[payload,{title:' ',start:6,end:7},{title:'Incompleto',start:8},{start:1,end:2}]}:[payload]);
 }
});
vm.runInContext(js+extended,c);
const first={kind:'live',version:'r1',seq:1,url:'https://secret.invalid',tvg_id:'other',name:'TV',_wvUnifiedKey:'same'};
const second={...first,seq:2};
const direct={kind:'live',version:'r1',direct:true,category:'1',id:8};
const asJSON=x=>JSON.parse(JSON.stringify(x));
(async()=>{
 assert.deepEqual(asJSON(c.liveGuideReference(first)),{path:'catalog/epg',payload:{token:'auth',version:'r1',seq:1}});
 assert.deepEqual(asJSON(c.liveGuideReference({...first,seq:50000000})),{path:'catalog/epg',payload:{token:'auth',version:'r1',seq:50000000}});
 assert.deepEqual(asJSON(c.liveGuideReference(direct)),{path:'xtream/epg',payload:{token:'auth',version:'r1',category:'1',id:8}});
 for(const bad of [{...first,seq:'bad'},{...first,seq:0},{...first,seq:50000001},{...first,seq:null},{...first,version:'old'},{...first,kind:'movie'},{kind:'live',url:'https://secret.invalid'}])
  assert.equal(c.liveGuideReference(bad),null);
 await c.liveExtendedSchedule(first);
 await c.liveExtendedSchedule(first);
 await c.liveExtendedSchedule(second);
 await c.liveExtendedSchedule(direct);
 assert.equal(calls.length,3,'same channel deduplicates; never reuse guide from another M3U sequence');
 assert.equal(calls[0].body.days,7);
 assert.equal(calls[0].body.seq,1);
 assert.equal(calls[1].body.seq,2);
 assert.equal(calls[2].path,'xtream/epg');
 assert.equal(calls[0].timeout,20000);
 assert.equal(calls[2].timeout,20000);
 assert.ok(!JSON.stringify(calls).includes('secret.invalid'));
 assert.deepEqual(asJSON(c.liveExtendedPrograms(await c.liveExtendedSchedule(first))),[payload]);
 await c.liveGuideRequest(second,{cached_only:true},8000);assert.equal(calls.at(-1).body.cached_only,true);
 await c.liveGuideRequest(direct,{cached_only:true},8000);assert.ok(!('cached_only' in calls.at(-1).body));
 const late=c.liveGuideRequest({...first,seq:7},null,8000);
 c.profileId='p2';resolveLate([payload]);assert.equal(await late,null,'late reply discarded after profile change');
 c.active=false;assert.equal(await c.liveGuideRequest(first,null,8000),null);
 console.log('M3U/Xtream source, sequence scope, cache identity and no fictional entries: OK');
})().catch(e=>{console.error(e);process.exitCode=1});

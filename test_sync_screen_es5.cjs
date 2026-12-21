'use strict';
const {execFileSync}=require('node:child_process');
if (!process.execArgv.includes('--expose-internals')) {
  const child=require('node:child_process').spawnSync(process.execPath,
    ['--expose-internals',__filename],{stdio:'inherit'});
  process.exit(child.status??1);
}
const acorn=require('internal/deps/acorn/acorn/dist/acorn');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const src=execFileSync('python',['-c','import sync_screen; print(sync_screen.JS)'],{encoding:'utf8'});
assert.doesNotThrow(()=>acorn.parse(src,{ecmaVersion:5}));
const env={window:{setTimeout,clearTimeout},document:{}};
vm.runInNewContext(src,env);
assert.equal(typeof env.window.WvSyncScreen.create,'function');

// Keep the fixture deterministic: real seconds or timers would make the
// transition/cooldown assertions flaky on slow TV-class CPUs.
class Element {
  constructor(doc){this.doc=doc;this.children=[];this.hidden=false;this.disabled=false;this.style={};this.attrs={}}
  appendChild(n){this.children.push(n);n.parentNode=this;return n}
  setAttribute(k,v){this.attrs[k]=v}
  removeAttribute(k){delete this.attrs[k]}
  contains(n){return this===n||this.children.some(c=>c.contains(n))}
  focus(){if(!this.disabled)this.doc.activeElement=this}
  click(){if(!this.disabled&&this.onclick)this.onclick()}
}
const doc={createElement(){return new Element(this)}};
doc.documentElement=doc.createElement('html');
doc.body=doc.documentElement.appendChild(doc.createElement('body'));
doc.activeElement=doc.body;
const window={setTimeout,clearTimeout,addEventListener(){},removeEventListener(){}};
vm.runInNewContext(src,{window,document:doc});
let clock=1000,serial=0;
const timers=new Map(),requests=[];
const screen=window.WvSyncScreen.create({pollMs:400,now:()=>clock,
  setTimer:(fn,delta)=>{timers.set(++serial,{fn,due:clock+delta});return serial},
  clearTimer:id=>timers.delete(id),
  request:(kind,payload)=>new Promise(resolve=>requests.push({kind,payload,resolve}))});
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const advance=async ms=>{
  const end=clock+ms;
  for(;;){
    const next=[...timers].filter(([,t])=>t.due<=end).sort((a,b)=>a[1].due-b[1].due)[0];
    if(!next)break;
    const [id,t]=next;
    timers.delete(id);
    clock=t.due;
    t.fn();
    await flush();
  }
  clock=end;
};
const find=(node,cls)=>node.className===cls?node:node.children.map(n=>find(n,cls)).find(Boolean);

(async()=>{
  let outcome;
  screen.start({token:'test-token'}).then(value=>{outcome=value});
  await flush();
  const respond=async (index,state,fields={})=>{
    assert.ok(requests[index],`request ${index}`);
    requests[index].resolve({managed:true,sync_id:'same-job',state,...fields});
    await flush();
  };
  await respond(0,'indexing_live',{counts:{live:5},progress:32});
  const status=find(doc.body,'wvCatalogSyncStatus');
  const retry=find(doc.body,'wvCatalogSyncRetry');
  const meter=find(doc.body,'wvCatalogSyncMeter');
  const live=find(doc.body,'wvCatalogSyncCount').children[1];
  await advance(400);
  await respond(1,'waiting_rate_limit',{retry_after_seconds:4});
  assert.match(status.textContent,/Retomando automaticamente em 4 s/);
  assert.equal(meter.attrs['aria-valuenow'],'32');
  assert.equal(live.textContent,'5');
  assert.equal(retry.hidden,true);
  await advance(1000);
  assert.match(status.textContent,/Retomando automaticamente em 3 s/);
  assert.equal(requests.length,3);
  assert.equal(requests[2].kind,'status');
  await respond(2,'indexing_movies',{progress:37});
  assert.doesNotMatch(status.textContent,/429/);
  assert.equal(meter.attrs['aria-valuenow'],'37');
  assert.equal(live.textContent,'5');
  await advance(400);
  await respond(3,'error',{error_message:'Limite do provedor',retry_after_seconds:3});
  assert.equal(retry.hidden,false);
  assert.equal(retry.disabled,true);
  for(let i=0;i<5;i++)retry.onclick(); // bypass native disable to test action guard
  await advance(2999);
  assert.equal(requests.length,4);
  assert.equal(retry.disabled,true);
  await advance(1);
  assert.equal(retry.disabled,false);
  retry.click();
  retry.click();
  await flush();
  assert.equal(requests.length,5);
  assert.equal(requests[4].kind,'start');
  assert.equal(requests[4].payload.refresh,true);
  await respond(4,'ready',{sync_revision:'revision'});
  assert.equal(outcome.outcome,'ready');
  assert.equal(timers.size,0);
})().catch(error=>{console.error(error);process.exitCode=1});

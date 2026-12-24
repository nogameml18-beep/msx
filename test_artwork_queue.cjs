const assert = require('node:assert/strict');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const js = execFileSync('python', ['-c','import catalog_artwork_ui as art; print(art.ARTWORK_QUEUE_SCRIPT)'], {encoding:'utf8'});
const window = {};
let timerId=0;
const timers=new Map();
function fakeTimeout(callback,ms){
  const id=++timerId;
  timers.set(id,{callback,ms});
  return id;
}
const runTimer=()=>{for(const [id, timer] of timers){timers.delete(id);timer.callback();break;}};
function image(){
  const listeners={};
  return {complete:false,naturalWidth:0,getAttribute(){return this.src;},
    removeAttribute(){delete this.src;},
    addEventListener(name,fn){listeners[name]=fn;},
    removeEventListener(name){delete listeners[name];},
    fire(name){listeners[name]?.();}};
}
vm.runInNewContext(js, {window, Promise, Math, Number,setTimeout:fakeTimeout,clearTimeout:id=>timers.delete(id)});
const tick = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  const pending = [], start = [];
  let epoch = 'old';
  const q = window.WvArtworkQueue.create(5);
  function job(key, priority, revision) {
    return q.offer({
      priority,
      valid: () => epoch === revision,
      load: () => new Promise(resolve => {
        start.push(key); pending.push({key,resolve});
      })
    });
  }
  const promises = [];
  for (let i=0;i<6;i++) promises.push(job('off-'+i,1,'old'));
  promises.push(job('visible',9,'old'));
  await tick();
  // Reserva visível: aquecimento (prioridade 1) usa no máximo
  // limit-reserve slots; 2 ficam livres para capa da tela.
  assert.deepEqual(start,['visible','off-0','off-1']);
  assert.equal(pending.length,3,'warm lane capped, visible reserve held');
  pending.shift().resolve('in-view-art');
  assert.equal(await promises[6],'in-view-art');
  await tick();
  assert.equal(start[3],'off-2');
  epoch='current';
  const current = job('new-visible',9,'current');
  for (const item of pending.splice(0)) item.resolve('stale-art');
  await tick();
  assert.equal(start.includes('off-5'),false);
  assert.equal(start[4],'new-visible');
  pending.shift().resolve('new-art');
  assert.equal(await current,'new-art');
  assert.deepEqual(await Promise.all(promises.slice(0,6)),Array(6).fill(null));
  assert.equal(await q.offer({priority:0,valid:()=>true,load:()=>Promise.reject(Error('bad image'))}),null);
  assert.equal(await q.offer({priority:0,valid:()=>true,load:()=>Promise.resolve('recovered')}),'recovered');
  const stalled=image();
  let timeouts=0;
  const timed=q.image(stalled,'/provider.jpg',()=>epoch==='current',5,8500,()=>timeouts++);
  await tick();
  assert.equal([...timers.values()][0].ms,8500);
  runTimer();
  assert.equal(await timed,false);
  assert.equal(stalled.src,undefined);
  assert.equal(timeouts,1,'a real timeout invokes fallback exactly once');
  const stale=image();
  const old=q.image(stale,'/old.jpg',()=>epoch==='current',5,8500,()=>timeouts++);
  await tick();epoch='different';
  runTimer();
  assert.equal(await old,null);
  assert.equal(timeouts,1,'revision change may not trigger fallback');
  const actualError=image();
  const broken=q.image(actualError,'/missing.jpg',()=>true,5,8500,()=>timeouts++);
  await tick();actualError.fire('error');runTimer();
  assert.equal(await broken,false);
  assert.equal(timeouts,1,'normal error event does not double-dispatch');
  process.stdout.write('verified bounded priority, stale revision discard, and slot recovery\n');
})().catch(e=>{ console.error(e); process.exitCode = 1; });

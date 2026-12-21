const assert = require('node:assert/strict');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const js = execFileSync('python', ['-c','import catalog_artwork_ui as art; print(art.ARTWORK_QUEUE_SCRIPT)'], {encoding:'utf8'});
const window = {};
vm.runInNewContext(js, {window, Promise, Math, Number});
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
  assert.deepEqual(start,['visible','off-0','off-1','off-2','off-3']);
  assert.equal(pending.length,5,'at most five in flight');
  pending.shift().resolve('in-view-art');
  assert.equal(await promises[6],'in-view-art');
  await tick();
  assert.equal(start[5],'off-4');
  epoch='current';
  const current = job('new-visible',9,'current');
  for (const item of pending.splice(0)) item.resolve('stale-art');
  await tick();
  assert.equal(start.includes('off-5'),false);
  assert.equal(start[6],'new-visible');
  pending.shift().resolve('new-art');
  assert.equal(await current,'new-art');
  assert.deepEqual(await Promise.all(promises.slice(0,6)),Array(6).fill(null));
  assert.equal(await q.offer({priority:0,valid:()=>true,load:()=>Promise.reject(Error('bad image'))}),null);
  assert.equal(await q.offer({priority:0,valid:()=>true,load:()=>Promise.resolve('recovered')}),'recovered');
  process.stdout.write('verified bounded priority, stale revision discard, and slot recovery\n');
})().catch(e=>{ console.error(e); process.exitCode = 1; });

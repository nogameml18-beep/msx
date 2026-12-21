const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');

const html = execFileSync(process.env.WV_PYTHON || 'python',
  ['-c', "import server; print(server.ASSETS['msx-tv.html'])"],
  {encoding: 'utf8', maxBuffer: 4*1024*1024});
const start = html.indexOf('var heroTimerOwner=null;');
const finish = html.indexOf('// This preference belongs', start);
assert(start >= 0 && finish > start, 'rendered Hero timer implementation exists');

let now=0, serial=0, focused=null, mounted=true;
const timers=new Map(), focusEvents={}, screen={classList:{contains:s=>s==='hidden'}}, inside={kind:'hero-action'};
const doc={hidden:false,body:{classList:{contains:()=>false}},
  addEventListener:(k,v)=>{focusEvents[k]=v}};
const picks=[];
let settle;
const hero={_wvParts:{controls:{contains:n=>n===inside}}, _wvHeroGeneration:1,
  _wvShown:'first', parentNode:{}, contains:n=>n===inside};
const rows=['first','second','third'].map(id=>({id}));
const ctx = vm.createContext({
  heroTimer:null, heroIndex:0, document:doc, homeNavHero:hero,
  homeView:()=>mounted, homeLogicalFocus:()=>focused,
  homeCameraActive:()=>false, homeCameraY:0, performanceMode:false,
  $:id=>id==='content'?{contains:n=>n===inside}:screen,
  WvHomePreload:{active:()=>false}, homeRemoteBusy:()=>false, heroVisible:()=>true,
  itemKey:i=>i.id,
  homeHeroCompleteCandidate:()=>new Promise(resolve=>{settle=resolve}),
  drawHero:(h,items,item)=>{h._wvShown=item.id;h._wvHeroGeneration++;picks.push(item.id);ctx.homeTourSync(h,true);},
  setTimeout(fn,ms){const id=++serial;timers.set(id,{fn,due:now+ms});return id},
  clearTimeout(id){timers.delete(id)},
});
vm.runInContext(html.slice(start,finish),ctx);
function advance(ms){
  now+=ms;
  for(const [id,t] of timers) if(t.due<=now){timers.delete(id);t.fn()}
}
(async()=>{
  ctx.homeTour(hero,rows,()=>mounted);
  ctx.homeTour(hero,rows,()=>mounted);
  assert.equal(timers.size,1);
  advance(7900);
  assert.equal(settle,undefined);
  ctx.drawHero(hero,rows,rows[1]); // manual selection after nearly one interval
  assert.equal(timers.size,1);
  advance(7500);
  assert.equal(settle,undefined);
  advance(500);
  assert.equal(typeof settle,'function');
  focused=inside;
  focusEvents.focusin(); // cancels in-flight lookup while focus is in the controls
  assert.equal(timers.size,0);
  settle({complete:true,image:{}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(picks,['second']);
  advance(20000);
  assert.equal(timers.size,0);
  focused=null;
  focusEvents.focusin();
  assert.equal(timers.size,1);
  advance(8000);
  settle({complete:true,image:{}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(picks,['second','third']);
  assert.equal(timers.size,1);
  mounted=false;
  ctx.homeTourCancel();
  advance(20000);
  assert.equal(timers.size,0);
  console.log('Hero auto-tour: one timer, release on focus/exit, old promise cannot replace current title');
})().catch(error=>{console.error(error);process.exitCode=1});

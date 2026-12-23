'use strict';
// Run the MSX-transformed wakeCinema() and OSD sorter without browser
// dependencies. Browser integration additionally exercises the grid/remote.
const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const child = require('child_process');
const source = fs.readFileSync('server.py','utf8');
function section(text, a, b) {
 const start=text.indexOf(a), end=text.indexOf(b,start+1);
 assert(start>=0 && end>start, a);
 return text.slice(start,end);
}
const wake = section(source,'\nfunction wakeCinema()','\nfunction updateCinema()');
const runtime = fs.readFileSync('cinema_refino_premium.py','utf8');
const sorter = section(runtime,' function tidyOsd()',' function decorateDrawer()');
// The module accepts these genuine slices as well as the full composition.
function applySnippet(input) {
 return child.execFileSync(process.env.PYTHON || 'python',['-c',
  'import sys,msx_live_performance as m; print(getattr(m,"refine_live_controls",lambda s:s)(sys.stdin.read()),end="")'],
 {input,encoding:'utf8'});
}
let delayed=0,hidden=0,leave=0,open=true,clear=0;
const root={contains:()=>false,classList:{add(){hidden++}}};
const ctx=vm.createContext({
 cinemaIdleTimer:null,clearCinemaIdle(){clear++},cinemaCanHide:()=>true,liveControlMode:()=>open,
 setTimeout(fn){delayed++;fn();return 1},liveOsdInFull:()=>true,
 leaveLiveControls(){leave++},$:()=>root,document:{activeElement:{}}
});
vm.runInContext(applySnippet(wake),ctx);
ctx.wakeCinema();
assert.equal(clear,1);
assert.equal(delayed,0,'explicit MSX menu should not schedule an auto-close');
assert.equal(leave,0);
open=false;ctx.wakeCinema();
assert.equal(hidden,1,'passive playback hints still auto-hide');
const names=['wvLiveChannels','wvLiveFavorite','wvLiveSchedule','wvQualityButton','wvLiveAspect','wvLiveReload'];
let mutations=0,children=[];
const container={children,appendChild(n){mutations++;children.splice(children.indexOf(n),1);children.push(n)}};
const nodes={};names.forEach(id=>{
 const n={id,parentNode:container,querySelector:()=>({textContent:'Guia'}),setAttribute(){}};
 nodes[id]=n;children.push(n);
});
const sortCtx=vm.createContext({
 REMOVE:[],ORDER:names,phone:()=>false,document:{querySelector:()=>container,getElementById:id=>nodes[id]}
});
vm.runInContext(applySnippet(sorter),sortCtx);
sortCtx.tidyOsd();
assert.equal(mutations,0,'stable OSD must not move its focused buttons every interval');
console.log('MSX OSD idle + stable ordering contracts passed');

// The compiled entry, not a copy of the helper, is the test subject.
const html = JSON.parse(child.execFileSync(process.env.PYTHON || 'python',
 ['-c','import json,server; print(json.dumps(server.ASSETS["msx-cinema.html"]))'],
 {encoding:'utf8',maxBuffer:16*1024*1024}));
const helpers = section(html,' function paintChannelFavorite(b)','function refreshFavorites()');
const keyboard = section(html,' function keys(e,key){',' var source=direct?homeLiveCategories(version)');
const middle = {}, left = {}, right = {};
let marked=false, tunes=0, writes=0, refresh=0;
const attrs={}, starAttrs={};
const row={
 tagName:'BUTTON',_wvGroup:{key:'stable',name:'Canal 2',selected:{id:'sd'}},
 _wvStar:{textContent:'☆',classList:{toggle(){}},setAttribute(k,v){starAttrs[k]=v}},
 setAttribute(k,v){attrs[k]=v},getAttribute(k){return attrs[k]},removeAttribute(k){delete attrs[k]},
 closest(){return middle},click(){tunes++}
};
const favContext = vm.createContext({
 document:{activeElement:row},liveFocusJob:null,valid:()=>true,playing:false,
 $:(id)=>id==='detail'||id==='settingsModal'?{classList:{contains:()=>true}}:null,
 shell:{contains:()=>true,querySelector:()=>null},
 menuOpen:false,middle,left,right,
 liveUnifiedItem:(g,item)=>({key:g.key,id:item.id}),favorite:()=>marked,
 toggleFav:i=>{assert.deepEqual(i,{key:'stable',id:'sd'});marked=!marked;writes++},
 refreshFavorites(){refresh++;favContext.paintChannelFavorite(row)}
});
vm.runInContext(helpers+keyboard,favContext);
favContext.keys({},'ArrowRight');
assert.equal(attrs['data-wv-star-focus'],'true');
assert.match(attrs['aria-label'],/Favoritar canal/);
favContext.keys({repeat:true},'ArrowRight');
assert.equal(attrs['data-wv-star-focus'],'true','held Right must not skip the star');
favContext.keys({},'Enter');
assert.equal(starAttrs['aria-pressed'],'true');
assert.equal(tunes,0);
favContext.keys({repeat:true},'Enter');
assert.equal(writes,1,'held OK should not oscillate the favorite');
favContext.keys({},'Enter');
assert.equal(starAttrs['aria-pressed'],'false');
assert.equal(writes,2);
assert.equal(refresh,2);
favContext.keys({},'ArrowLeft');
assert.equal(attrs['data-wv-star-focus'],undefined);
favContext.keys({},'Enter');
assert.equal(tunes,1,'returning to the channel row restores tune behavior');
console.log('compiled MSX grid: D-pad star toggles only one channel without tuning');

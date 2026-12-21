/* Exercise the production cap and legacy viewport fallback without a network. */
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('server.py','utf8');
const script=fs.readFileSync('catalog_artwork_ui.py','utf8').split('r"""')[1].split('"""')[0];
const frames=[],listeners={};
const window={innerWidth:400,innerHeight:300,requestAnimationFrame(fn){frames.push(fn);return frames.length},
 addEventListener(event,callback){listeners[event]=callback}};
const calls=[],ctx=vm.createContext({window,Promise,rev:'test',profileDevice:'device',token:'test',
 document:{documentElement:{contains(node){return !!node.attached}}},
 setTimeout,clearTimeout,
});
vm.runInContext(script,ctx);
vm.runInContext(source.slice(source.indexOf('var wvLazyPosters='),source.indexOf('function posterSettled(')),ctx);
function image(n,top){
 const events={};
 const result={attached:true,parentNode:{getBoundingClientRect(){return {left:0,right:100,top,bottom:top+40}}},
  naturalWidth:0,complete:false,
  getAttribute(name){return name==='src'?this.src:null},
  removeAttribute(name){if(name==='src')this._src=''},
  addEventListener(name,fn){events[name]=fn},removeEventListener(name){delete events[name]},
  ready(){this.complete=true;this.naturalWidth=100;if(events.load)events.load()},
  _wvPosterSrc:'https://art.example/'+n+'.jpg'};
 Object.defineProperty(result,'src',{get(){return this._src},set(src){this._src=src;calls.push(n)}});
 return result
}
async function tick(){for(let i=0;i<12;i++)await Promise.resolve()}
(async()=>{
 const visible=Array.from({length:9},(_,n)=>image(n,12)),offscreen=image(10,1000),gone=image(11,12);
 visible.concat(offscreen,gone).forEach(i=>ctx.wvLazyPoster(i));gone.attached=false;
 assert.deepEqual(calls,[],'registration must not access images during input/render');
 frames.shift()();await tick();
 assert.equal(calls.length,5,'at most five concurrently started');
 assert(!calls.includes(10)&&!calls.includes(11),'offscreen/detached work never starts');
 visible[0].ready();await tick();assert.equal(calls.length,6);
 ctx.wvReleasePoster(visible[1]);assert(!visible[1].src,'detached bitmap released');
 await tick();assert.equal(calls.length,7);
 visible.filter(i=>i.src).forEach(i=>i.ready());await tick();
 visible.filter(i=>i.src).forEach(i=>i.ready());await tick();
 assert.equal(calls.length,9);assert(!offscreen.src);
 offscreen.parentNode.getBoundingClientRect=()=>({left:0,right:100,top:100,bottom:140});
 listeners.scroll();frames.shift()();await tick();
 assert.equal(calls.at(-1),10);offscreen.ready();
 console.log('Artwork: five slots, async scroll fallback, detached release.');
})().catch(e=>{console.error(e);process.exitCode=1});

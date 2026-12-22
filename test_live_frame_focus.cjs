'use strict';
// Browser-independent unit regressions for decoded readiness and visual focus.
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const source = fs.readFileSync('server.py','utf8');
function extract(name, end) {
 const start = source.indexOf('function '+name+'('), at = source.indexOf('function '+end+'(', start);
 assert(start >= 0 && at > start, 'Expected '+name+' implementation');
 return source.slice(start, at);
}
let selected = null;
const context = { tvPainted:null };
vm.createContext(context);
vm.runInContext(extract('tvPaint','tvMark'),context);
function node(tag,role) {
 const cls=new Set(), attributes={};
 return {tagName:tag, getAttribute:k=>k==='role'?role:attributes[k],
  matches(selector){return /^(BUTTON|INPUT|SELECT|TEXTAREA|A)$/.test(tag)||['button','option','menuitem','tab','slider','checkbox','switch','radio'].indexOf(role)>=0},
  classList:{add:k=>cls.add(k),remove:k=>cls.delete(k),contains:k=>cls.has(k)},
  setAttribute(k,v){attributes[k]=v}, removeAttribute(k){delete attributes[k]}};
}
const button=node('BUTTON'), player=node('VIDEO'), container=node('DIV');
context.tvPaint(button,false);
assert(button.classList.contains('tv-focused'));
context.tvPaint(player,false);
assert(!button.classList.contains('tv-focused'));
assert(!player.classList.contains('tv-focused'),'video focus is logical, never a visible frame around fullscreen');
context.tvPaint(container,false);
assert(!container.classList.contains('tv-focused'),'layout anchors are not visual controls');
const slider=node('OUTPUT','slider');
context.tvPaint(slider,false);
assert(slider.classList.contains('tv-focused'),'keyboard zoom slider remains visibly accessible');

vm.runInContext(extract('wvWaitLiveFrame','attachMedia'),context);
function media(modern) {
 const listeners={}, callbacks=new Map();let serial=0;
 const v={readyState:1,videoWidth:0,videoHeight:0,
  addEventListener(k,fn){(listeners[k]||(listeners[k]=new Set())).add(fn)},
  removeEventListener(k,fn){if(listeners[k])listeners[k].delete(fn)},
  emit(k){for(const f of Array.from(listeners[k]||[]))f()},
  present(){const pending=Array.from(callbacks);callbacks.clear();for(const [_,fn] of pending)fn()}};
 if(modern){v.requestVideoFrameCallback=fn=>{callbacks.set(++serial,fn);return serial};
 v.cancelVideoFrameCallback=id=>callbacks.delete(id)}
 return v;
}
let ready=0,v=media(true);
let stop=context.wvWaitLiveFrame(v,()=>true,()=>ready++);
v.emit('playing');assert.equal(ready,0,'audio/playing signal is not decoded video');
v.videoWidth=640;v.videoHeight=360;v.readyState=2;
v.emit('loadeddata');assert.equal(ready,0,'modern waits for frame callback');
v.present();assert.equal(ready,1);
v.emit('playing');v.present();assert.equal(ready,1,'one notification per attachment');
stop();
v=media(false);stop=context.wvWaitLiveFrame(v,()=>true,()=>ready++);
v.emit('playing');assert.equal(ready,1);
v.videoWidth=640;v.videoHeight=360;v.readyState=2;v.emit('loadeddata');
assert.equal(ready,2,'legacy decoded readiness');
stop();v=media(true);stop=context.wvWaitLiveFrame(v,()=>true,()=>ready++);
stop();v.videoWidth=640;v.videoHeight=360;v.readyState=2;v.present();assert.equal(ready,2,'detached streams cannot clear a newer loading state');
console.log('live frame readiness and logical-only surface focus OK');

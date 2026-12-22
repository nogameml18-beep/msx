'use strict';
const assert=require('assert'),fs=require('fs'),vm=require('vm');
const source=fs.readFileSync('server.py','utf8');
const from=source.indexOf('function vodRemoteSeek('),to=source.indexOf('function remoteRoot(',from);
const nodes={},classes=new Set();
let seeks=0, clicks={}, wakes=0;
const doc={activeElement:null};
const context={document:doc,window:{addEventListener(){}},cinemaOnly:true,playing:true,chosen:{kind:'movie'},active:true,
 normalizedRemoteKey:e=>e.key,$:x=>nodes[x],usableFocus:n=>!!n&&!n.disabled&&!n.hidden,wakeCinema(){classes.delete('cinemaIdle');wakes++},
 transportSeekable:()=>true,seekTransport:()=>{seeks++;return true},wvWebVodPosition:()=>30};
function node(id){return nodes[id]={id,tagName:'BUTTON',hidden:false,disabled:false,classList:{contains:c=>c==='hidden'},focus(){doc.activeElement=this},click(){clicks[id]=(clicks[id]||0)+1}}}
for(const id of ['video','experimentalTsCanvas','settingsModal','detail','mediaSeek','mediaToggle','back','mediaBack10','mediaForward10','mediaMore','playFav','wvParityFullscreen','playOriginal','playDiagnosticsBlocked','cinemaToggle','sleepSelect','mediaFit','mediaTracks','playDiagnostics','marathonToggle','playRetry','marathonNext','marathonCancel'])node(id);
nodes.video.tagName='VIDEO';nodes.mediaSeek.tagName='INPUT';
nodes.play={contains:n=>Object.values(nodes).includes(n),classList:{contains:c=>classes.has(c)}};
for(const id of ['wvParityFullscreen','playOriginal','playDiagnosticsBlocked','cinemaToggle','sleepSelect','mediaFit','mediaTracks','playDiagnostics','marathonToggle','playRetry','marathonNext','marathonCancel'])nodes[id].hidden=true;
vm.createContext(context);vm.runInContext(source.slice(from,to),context);
function hit(key,repeat=false){return context.vodRemoteKey({repeat},key)}
nodes.mediaToggle.focus();assert(hit('ArrowRight'));assert.strictEqual(doc.activeElement,nodes.mediaForward10);assert.equal(seeks,0,'navigation cannot advance video');
assert(hit('ArrowLeft'));assert.strictEqual(doc.activeElement,nodes.mediaToggle);assert.equal(seeks,0);
assert(hit('ArrowLeft'));assert.strictEqual(doc.activeElement,nodes.mediaBack10);assert.equal(seeks,0);
nodes.mediaForward10.focus();hit('Enter');assert.equal(clicks.mediaForward10,1);
nodes.mediaToggle.focus();hit('Enter');assert.equal(clicks.mediaToggle,1);
hit('ArrowUp');assert.strictEqual(doc.activeElement,nodes.mediaSeek);
hit('ArrowRight');assert.equal(seeks,1,'seek bar explicitly permits seek');
hit('ArrowRight',true);assert.equal(seeks,2,'hold seek bar continues seek');
hit('ArrowDown');assert.strictEqual(doc.activeElement,nodes.mediaToggle);
nodes.back.focus();hit('Enter');assert.equal(clicks.back,1,'OK on back is back, not pause');
nodes.video.focus();classes.add('cinemaIdle');hit('ArrowLeft');assert.equal(seeks,3,'hidden cinema surface explicitly permits ±10');
nodes.video.focus();classes.delete('cinemaIdle');hit('ArrowRight');assert.equal(seeks,3,'visible chrome navigation cannot skip');
assert.strictEqual(doc.activeElement,nodes.mediaToggle);
nodes.mediaMore.focus();hit('Enter');assert.equal(clicks.mediaMore,1);
context.chosen.kind='live';assert.equal(hit('ArrowRight'),false);
console.log('VOD D-pad separates navigation and explicit seek; OK actions preserved');

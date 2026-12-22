const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const src=fs.readFileSync('server.py','utf8');
const a=src.indexOf('function wvVodEditorialCandidates('),b=src.indexOf('function homePosterOptions(',a);
assert.ok(a>=0&&b>a,'missing focused-title artwork resolver');
const ctx={homeArtSize:(value,role)=>value||'',homePosterOptions:i=>i.logo?[{url:i.logo}]:[]};
vm.runInNewContext(src.slice(a,b),ctx);
const plain={kind:'movie',logo:'poster.jpg'};
assert.deepEqual(JSON.parse(JSON.stringify(ctx.wvVodEditorialCandidates(plain))),[{url:'poster.jpg',portrait:true}]);
const info={backdrop:'wide.jpg',poster:'poster.jpg'};
assert.deepEqual(JSON.parse(JSON.stringify(ctx.wvVodEditorialCandidates(plain,info))),[{url:'wide.jpg',portrait:false},{url:'poster.jpg',portrait:true}]);
assert.equal(ctx.wvVodEditorialCandidates(null).length,0);
console.log('Editorial: wide artwork first, current poster as portrait fallback, no stale previous title.');
// The shared Home shelf also rejects a decoded landscape passed as a series
// poster. Exercise the actual renderer callback (not a separate validator).
const coverStart=src.indexOf('function homeCover(slot,i,eager,onFailure){');
const coverEnd=src.indexOf('function homeArtSize(',coverStart);
const placeholder={hidden:false};
const img={style:{},naturalWidth:1280,naturalHeight:720,removeAttribute(){this.naturalWidth=0;this.naturalHeight=0}};
const slot={isConnected:true,appendChild(){}};
const coverCtx={homeCoverPlaceholder:()=>placeholder,homePosterOptions:()=>[{url:'source.jpg'}],wvPosterAttached:()=>true,
 wvMarkMissingCover:()=>{},homeDeferCover:()=>false,coverImage:()=>img,
 wvNativeVodLegacy:()=>false,wvCatalogPosterFallback:()=>Promise.resolve(''),wvSchedulePoster:()=>{},Promise};
vm.runInNewContext(src.slice(coverStart,coverEnd),coverCtx);
coverCtx.homeCover(slot,{kind:'series'},true);
img.onload();
assert.equal(placeholder.hidden,false,'a decoded landscape frame must not be displayed as a series poster');
assert.equal(img.style.visibility,'hidden');

// A warm image can already be decoded before its load event reaches the
// property callback. The shared queue's successful completion must paint it.
const headerStart=src.indexOf(' function setBackdrop(i,extra){');
const headerEnd=src.indexOf(' function showItem(i){',headerStart);
let shown=null;
function makeImage(){
 const names=new Set();return {naturalWidth:340,naturalHeight:500,complete:true,
 classList:{add:x=>names.add(x),remove:x=>names.delete(x),contains:x=>names.has(x)},
 remove(){if(shown===this)shown=null},getAttribute:()=>null}
}
const headerCtx={activeBackdrop:'',imageGeneration:0,valid:()=>true,detailKey:i=>i.name,el:makeImage,
 editorial:{querySelector:()=>shown,insertBefore(img){shown=img}},window:{WvArtworkQueue:{shared:{image:()=>Promise.resolve(true)}}},
 requestAnimationFrame:cb=>cb(),wvReleasePoster:()=>{},wvVodEditorialCandidates:()=>[{url:'poster.jpg',portrait:true}],setTimeout,clearTimeout,Promise};
vm.runInNewContext(src.slice(headerStart,headerEnd),headerCtx);
headerCtx.setBackdrop({kind:'series',name:'Current title'});
setImmediate(()=>{assert.ok(shown&&shown.classList.contains('wvVodBackdropOn'),'warm decoded image must paint using queue completion even if no separate load callback fires')});

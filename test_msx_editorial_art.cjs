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

const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const src=fs.readFileSync('server.py','utf8');
function extract(start,end) {
  const a=src.indexOf(start), b=src.indexOf(end,a);
  assert.ok(a>=0&&b>a,start);
  return src.slice(a,b);
}
const ctx=vm.createContext({
  v3:{version:'r'},wvHomeView:{scope:'scope',art:Object.create(null)},
  homeScope:()=> 'scope',homeTitle:s=>String(s),homeYear:y=>String(y||''),
  homeArtUrl:s=>s||'',homeArtStorageUrl:s=>s||'',
  homeSnapshotSafeArt:(r,k)=>r[k]||'',homePublicArt:s=>typeof s==='string'&&s.startsWith('https://image.tmdb.org/')?s:''
});
vm.runInContext(extract('function homeSeriesIdentity(i)','/* END HOME PRESENTATION */')+
                extract('function homeArtworkId(i)','function homePosterOptions(')+
                extract('function homeSnapshotArt(value)','function homeSnapshotHero('),ctx);
const a={kind:'series',name:'Same',year:'2021',version:'r',seq:1,series_key:'a'.repeat(64),logo:'https://art.invalid/a.jpg'};
const b={kind:'series',name:'Same',year:'2021',version:'r',seq:2,series_key:'b'.repeat(64),logo:'https://art.invalid/b.jpg'};
const membership={...a,seq:3,category:'Other'};
assert.equal(ctx.homeUnique([a,b,membership]).length,2);
ctx.homeArtIndex(ctx.wvHomeView,a);
assert.equal(ctx.homeArtMatch(b),null);
ctx.homeArtIndex(ctx.wvHomeView,b);
assert.equal(ctx.homeArtMatch(a).logo,a.logo);
assert.equal(ctx.homeArtMatch(b).logo,b.logo);
assert.equal(ctx.homeArtMatch(membership).logo,a.logo);
const direct1={...a,direct:true,id:'11',series_key:undefined};
const direct2={...b,direct:true,id:'12',series_key:undefined};
assert.equal(ctx.homeUnique([direct1,direct2]).length,2);
ctx.homeArtIndex(ctx.wvHomeView,direct1);
assert.equal(ctx.homeArtMatch(direct2),null);
ctx.homeArtIndex(ctx.wvHomeView,direct2);
assert.equal(ctx.homeArtMatch(direct1).logo,a.logo);
assert.equal(ctx.homeArtMatch(direct2).logo,b.logo);
const snapshots=ctx.homeSnapshotItems([a,b],'series');
assert.equal(snapshots[0].series_key,a.series_key);
assert.equal(snapshots[1].series_key,b.series_key);
assert.equal(ctx.homeSnapshotItems([{...a,series_key:'http://private.example/token'}],'series')[0].series_key,undefined);
const leak=ctx.homeSnapshotItems([{...a,poster_url:'https://provider.invalid/secret/user/pass/poster.jpg',thumb:'/api/device/artwork-thumb/'+'f'.repeat(32),backdrop_url:'https://provider.invalid/secret/backdrop.jpg',plot:'https://provider.invalid/secret'}],'series')[0];
assert.equal(leak.poster_url,'/api/device/artwork-thumb/'+'f'.repeat(32));assert.equal(leak.backdrop,'');
assert.ok(!JSON.stringify(leak).includes('provider.invalid'));
// Old series/movie without stable identity keep the previous title/year fallback.
const old={kind:'series',name:'Legacy',year:'2010',version:'r',seq:5,logo:'https://art.invalid/old.jpg'};
ctx.homeArtIndex(ctx.wvHomeView,old);
assert.equal(ctx.homeArtMatch({...old,seq:6}).logo,old.logo);
assert.equal(ctx.homeUnique([{...a,kind:'movie'},{...b,kind:'movie'}]).length,1);
console.log('Home series dedup, stable scoped artwork cache and snapshot hash verified.');

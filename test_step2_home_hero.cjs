const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');

const html = execFileSync(process.env.WV_PYTHON || 'python',
  ['-c', "import server; print(server.ASSETS['msx-tv.html'])"],
  {encoding:'utf8',maxBuffer:4*1024*1024});
const start=html.indexOf('function homeHeroFallback(');
const end=html.indexOf('function homeHeroPlot(',start);
assert(start>=0&&end>start);
assert.match(html,/infoButton\.appendChild\(el\('span','wvHeroInfoLabel','Info'\)\)/);
assert.match(html,/var marker=el\('span','wvHeroDot'\)/);
const calls=[];
const image={naturalWidth:1000};
const ctx=vm.createContext({
  token:'current',v3:{version:'active'},itemKey:i=>i.id||i.seq,
  wvNativeVodLegacy:()=>false,
  boundedCheck(path,data){
    calls.push([path,JSON.parse(JSON.stringify(data))]);
    return Promise.resolve({backdrop:'tmdb-wide',poster:'tmdb-poster'});
  },
  homeHeroArtwork(url,h,poster){
    calls.push([url,poster]);
    return Promise.resolve(['good','tmdb-poster'].includes(url)?image:null);
  },
  homeHeroDetails:()=>Promise.resolve(null),
  homePosterOptions:i=>[{url:i.logo}],
});
vm.runInContext(html.slice(start,end),ctx);
(async()=>{
  const item={kind:'movie',direct:true,id:'4',category:'9',version:'active',
    backdrop_url:'provider-grant',backdrop_thumb:'provider-grant',poster_url:'good',logo:'logo-unused'};
  let result=await ctx.homeHeroCandidate({},item,()=>true);
  assert.equal(result.image,image);
  assert.deepEqual(calls,[['provider-grant',false],['good',true]]);
  calls.length=0;
  result=await ctx.homeHeroCandidate({},{
    kind:'series',seq:22,version:'active',backdrop_url:'provider-failed',logo:'provider-poster-failed',
  },()=>true);
  assert.equal(result.image,image);
  assert.deepEqual(calls,[['provider-failed',false],['provider-poster-failed',true],
    ['msx/series/details',{token:'current',version:'active',artwork_only:true,hero_artwork:true,parental_filter:true,seq:22}],
    ['tmdb-wide',false],['tmdb-poster',true]]);
  calls.length=0;
  assert.equal(await ctx.homeHeroFallback({}, {...item,version:'removed'},()=>true),null);
  assert.equal(await ctx.homeHeroCandidate({},item,()=>false),null);
  assert.deepEqual(calls,[]);
  let current=true, release;
  ctx.homeHeroArtwork=()=>new Promise(resolve=>{release=resolve;});
  const old=ctx.homeHeroCandidate({},item,()=>current);
  current=false;
  release(image);
  assert.equal(await old,null);
  console.log('Hero authorized artwork aliases, provider-first order, TMDB fallback and stale-view rejection');
})().catch(error=>{console.error(error);process.exitCode=1});

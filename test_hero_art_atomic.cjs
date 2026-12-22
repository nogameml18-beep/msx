const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const s=fs.readFileSync('server.py','utf8');
const start=s.indexOf('function drawHero(h,arr,focused,prepared,neighbors'), end=s.indexOf('var homeQuietTimer=',start);
assert.ok(start>=0&&end>start);
const first={id:'1',name:'Primeiro',kind:'movie',plot:'Primeiro enredo'}, second={id:'2',name:'Segundo',kind:'series',plot:'Segundo enredo'}, third={id:'3',name:'Terceiro',kind:'movie'};
const rows=[first,second,third], img1={naturalWidth:1280}, img2={naturalWidth:1280};
const part={title:{textContent:'Primeiro'},meta:{textContent:'',appendChild(){}},synopsis:{},dots:{},showFavorite(){}};
const hero={_wvShown:'1',_wvHeroItem:first,_wvHeroImage:img1,_wvSelectedSlide:0,isConnected:true};
let pending={}, calls=[], timers=new Map(), next=0;
const ctx={active:true,playing:false,requestSerial:1,profileId:'p',profileDevice:'d',token:'t',heroIndex:0,
 homeView:()=>true,homeHeroParts:()=>part,homeTitle:v=>v,homeYear:v=>v||'',homeDuration:v=>v||'',homeHeroPlot:v=>v||'',itemKey:i=>i.id,
 syncHeroDots(h){calls.push(['dot',h._wvSelectedSlide])},homeTourSync(){},homeTourCancel(){},homeWhenQuiet:()=>Promise.resolve(true),
 homeHeroDetails:()=>Promise.resolve(null),homeHeroWarm:()=>{},
 homeHeroPicture(h,img){calls.push(['image',img]);h._wvHeroImage=img;},
 homeHeroCandidate(h,i){return new Promise(resolve=>pending[i.id]=resolve)},
 setTimeout(fn,ms){let id=++next;timers.set(id,{fn,ms});return id},clearTimeout(id){timers.delete(id)}};
vm.createContext(ctx);vm.runInContext(s.slice(start,end),ctx);
const drain=()=>new Promise(resolve=>setImmediate(resolve));
async function fire(){const entries=[...timers].filter(([,t])=>t.ms===35);for(const [id,t] of entries){timers.delete(id);t.fn()}await drain();}
(async()=>{
 ctx.drawHero(hero,rows,second);
 assert.equal(hero._wvHeroItem,first,'play target must match still visible artwork');
 assert.equal(part.title.textContent,'Primeiro','do not swap title before artwork is decoded');
 assert.equal(hero._wvHeroImage,img1);
 await fire();pending['2'](null);await drain();await drain();
 assert.equal(hero._wvHeroImage,img1,'failed candidate must not black out a decoded hero');
 assert.equal(hero._wvHeroItem,first);
 ctx.drawHero(hero,rows,second);await fire();
 assert.equal(part.title.textContent,'Primeiro');pending['2']({image:img2});await drain();await drain();
 assert.equal(hero._wvHeroItem,second);assert.equal(hero._wvShown,'2');
 assert.equal(part.title.textContent,'Segundo');assert.equal(hero._wvHeroImage,img2);assert.equal(hero._wvSelectedSlide,1);
 ctx.drawHero(hero,rows,third);await fire();ctx.drawHero(hero,rows,second);pending['3']({image:img1});await drain();await drain();
 assert.equal(hero._wvHeroItem,second,'returning to the visible title cancels stale request');
 assert.equal(hero._wvHeroImage,img2);
 ctx.drawHero(hero,rows,first);await fire();ctx.requestSerial++;pending['1']({image:img1});await drain();await drain();
 assert.equal(hero._wvHeroItem,second,'stale view must never install delayed artwork');
 ctx.homeHeroDetails=()=>Promise.resolve({plot:'',genre:''});
 ctx.drawHero(hero,rows,third,{image:img1,info:{plot:'Sinopse real já exibida',genre:'Drama'}});
 assert.equal(part.synopsis.textContent,'Sinopse real já exibida');
 await fire();await drain();await drain();
 assert.equal(part.synopsis.textContent,'Sinopse real já exibida','incomplete refresh cannot erase known synopsis');

 console.log('Hero artwork, title, dots and playable item switch together; failed and stale candidates preserve the decoded screen');
})().catch(e=>{console.error(e);process.exitCode=1});

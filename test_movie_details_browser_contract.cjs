'use strict';
const assert=require('node:assert/strict'), vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const script=execFileSync('python',['-c','from movie_details_integration import BRIDGE; print(BRIDGE)'],{encoding:'utf8'});
const c={window:{WvMovieDetails:{}},$:()=>({}),navigator:{userAgent:'AFTM'},
 token:'fixture-token',rev:'selected-v7',profileId:'principal',profileDevice:'TV00000001',
 active:true,items:[{kind:'movie',name:'Filme autorizado',url:'https://fixture.invalid/fixture.mp4'}],
 wvNativeVodLegacy:i=>i._wvLegacyIndex===0,msxRestrictedLabel:group=>group==='Adultos',
 itemKey:i=>String(i.id||i.seq), favorite:()=>true,
 readResume:()=>({abc:{position:120,duration:1000}}),resumeKey:()=> 'abc',
 homeArtSize:(value,kind)=>kind+':'+value};
vm.createContext(c);vm.runInContext(script,c);
const direct={kind:'movie',direct:true,id:'45',category:'1',version:c.rev,
              url:'https://provider.invalid/do-not-send'};
const body=c.wvMovieLookup(direct);
assert.equal(body.id,'45');assert.equal(body.version,c.rev);
assert.equal(body.category,'1');assert.equal(body.parental_filter,true);
assert.equal(Object.prototype.hasOwnProperty.call(body,'url'),false);
assert.equal(c.wvMovieResolveCard({kind:'movie',seq:3,version:'stale'}),null);
assert.equal(c.wvMovieResolveCard({kind:'series',seq:3,version:c.rev}),null);
assert.equal(c.wvMovieResolveCard({kind:'movie',_wvLegacyIndex:0,_wvLegacyVersion:c.rev,name:'falso'}),c.items[0]);
assert.equal(c.wvMovieFavoriteBody({kind:'movie',group:'Adultos'},'set'),null);
assert.equal(c.wvMovieFavoriteBody(direct,'set').profile,'principal');
assert.equal(c.wvMovieResume(direct).position,120);
c.navigator.userAgent='Windows NT';
assert.equal(c.wvMovieAllowed(direct),false);
c.navigator.userAgent='Roku';
assert.equal(c.wvMovieAllowed(direct),false);
c.navigator.userAgent='SMART-TV; Tizen';
assert.equal(c.wvMovieAllowed(direct),true);
console.log('Contrato: identidade da lista, perfis, retomada e referências sem URL');

// Exercise the component's actual certificate mapping and run the served script.
const component=execFileSync('python',['-c','from movie_details_ui import SCRIPT; print(SCRIPT)'],{encoding:'utf8'});
const end=component.indexOf('function date(value)');
assert.ok(end>0);
const classInd=vm.runInNewContext(component.slice(0,end)+'return classInd;})(this)');
for(const [input,rank] of [['Livre','L'],['10','10'],[12,'12'],['14+','14'],['16 anos','16'],['18','18']]){
 assert.equal(classInd(input).rank,rank);
}
for(const input of ['',undefined,null,'PG-13','NR'])assert.equal(classInd(input),null);
vm.runInNewContext(component,{window:{}});

// The TV result panel moves the virtual cursor, never the DOM focus.
c.wvMovieActorPanel={classList:{contains:value=>value==='wvActorVirtual'}};
let opened=0;
const actor={actorIndex:0,actorNodes:[{click(){}},{click(){opened++;}},{click(){opened++;}},{click(){opened++;}}],
  actorRects:[null,{x:1,y:4},{x:2,y:4},{x:1,y:12}]};
c.wvMovieActorSelect=(panel,index)=>{panel.actorIndex=index;};
for(const [key,index] of [['ArrowDown',1],['ArrowRight',2],['ArrowDown',3],['ArrowUp',1],['ArrowUp',0],['ArrowDown',1]]){
 assert.equal(c.wvMovieActorKey(actor,{},key),true);
 assert.equal(actor.actorIndex,index);
}
assert.equal(c.wvMovieActorKey(actor,{repeat:false},'Enter'),true);
assert.equal(opened,1);

// The artwork loader tries the catalog grant first, then the TMDB alternative,
// and returns clean initials only when every source fails.
c.homePosterOptions=row=>row.thumb?[{url:row.thumb}]:[];
c.homeArtSize=value=>value||'';
const makeNode=(tag,cls,text)=>({
 tag,cls,text,children:[],setAttribute(){},
 removeAttribute(k){delete this[k];},
 appendChild(child){this.children.push(child);child.parentNode=this;},
 removeChild(child){this.children.splice(this.children.indexOf(child),1);child.parentNode=null;}
});
c.el=makeNode;
c.setTimeout=()=>123;c.clearTimeout=()=>{};
c.wvMovieUi={initials:vm.runInNewContext(component.slice(0,component.indexOf('function filmTitle'))+'return initials;})(this)')};
const panel={};c.wvMovieActorPanel=panel;c.wvMovieActorCancelImages(panel);
const boxes=Array.from({length:5},()=>makeNode('span','wvActorPoster'));
const row={thumb:'/api/device/artwork-thumb/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
 tmdb_poster:'https://image.tmdb.org/t/p/w185/actor-result.jpg'};
boxes.forEach(box=>c.wvMovieActorPoster(panel,box,row,'Vitória (2025) [DUB]'));
c.wvMovieActorPump(panel);
assert.equal(panel._wvActorLoading.length,3);
assert.equal(boxes[0].children[1].src,row.thumb);
assert.equal(boxes[3].children[1].src,undefined);
assert.equal(boxes[0].children[0].hidden,true);
boxes[0].children[1].onerror();
assert.equal(boxes[0].children[1].src,row.tmdb_poster);
boxes[0].children[1].onload();
assert.equal(boxes[3].children[1].src,row.thumb);
boxes[1].children[1].onerror();
boxes[1].children[1].onerror();
assert.equal(boxes[1].children[0].hidden,false);
assert.equal(boxes[1].children[0].text,'VI');
assert.equal(boxes[1].children.length,1);
c.wvMovieActorCancelImages(panel);
assert.equal(boxes[3].children[1].src,undefined);

// Keep priority from the actor API: provider alternatives before TMDB.
c.homeArtSize=value=>typeof value==='string'?value:'';
c.homePosterOptions=row=>[row.thumb,row.logo,row.tmdb_poster].filter(Boolean).map(url=>({url}));
const posters=c.wvMovieActorPosters({
 thumb:'/api/device/artwork-thumb/primary',logo:'',
 poster_alternates:['/api/device/artwork-thumb/backup','/api/device/artwork-thumb/primary'],
 tmdb_poster:'https://image.tmdb.org/t/p/w185/fallback.jpg'
});
assert.deepEqual(Array.from(posters),[
 '/api/device/artwork-thumb/primary','/api/device/artwork-thumb/backup',
 'https://image.tmdb.org/t/p/w185/fallback.jpg'
]);

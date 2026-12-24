/* Heartbeat de reprodução do Monitoramento: web, Android nativo e MSX. */
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');
const vm=require('node:vm');

const html=JSON.parse(execFileSync(process.env.PYTHON||'python',['-c',
 'import json,server;print(json.dumps([server.ASSETS["msx-tv.html"],'+
 'server.ASSETS["msx-cinema.html"],server.ASSETS["msx-classic.html"],'+
 'server.ASSETS["tv-layout-legacy.html"]]))'],
 {encoding:'utf8',maxBuffer:8*1024*1024}));
const [tv,cinema,classic,legacy]=html;
for(const asset of [tv,cinema,classic]){
 assert.equal(asset.split('/* BEGIN WATCHING PRESENCE */').length-1,1);
 assert.ok(asset.includes("fetch('/api/presence/watching'"));
}
assert.ok(!legacy.includes('WATCHING PRESENCE'),'legado Windows/Roku fora');

const start=tv.indexOf('/* BEGIN WATCHING PRESENCE */');
const end=tv.indexOf('/* END WATCHING PRESENCE */',start);
assert.ok(start>0&&end>start);
const script=tv.slice(start,end);

let now=1_800_000_000_000;
const calls=[];
let fetchMode='ok';
const videoHandlers={},docHandlers={},winHandlers={};
const video={paused:true,ended:false,
 addEventListener(name,fn){(videoHandlers[name]=videoHandlers[name]||[]).push(fn)}};
let intervalFn=null,intervalMs=0;
const ctx={
 console,JSON,Math,String,Number,Date:{now:()=>now},
 setInterval(fn,ms){intervalFn=fn;intervalMs=ms;return 1},
 clearInterval(){},
 active:true,token:'session-token',playing:false,chosen:null,selectedRaw:null,
 wvMsxHost:false,androidPlayback:null,
 nativeTvPlayback(url,title,item){ctx.androidPlayback=()=>{};return true},
 wvNativeVodLaunch(item,hadWeb){return true},
 wvWebVodEligible(){return false},
 queueNativeSelection(item){return true},
 document:{hidden:false,getElementById:id=>id==='video'?video:null,
  addEventListener(name,fn){(docHandlers[name]=docHandlers[name]||[]).push(fn)}},
 window:{addEventListener(name,fn){(winHandlers[name]=winHandlers[name]||[]).push(fn)}},
 fetch(url,options){
  calls.push({url,options,body:JSON.parse(options.body)});
  if(fetchMode==='reject')return Promise.reject(new Error('offline'));
  return Promise.resolve({ok:fetchMode==='ok',status:fetchMode==='ok'?200:500});
 }
};
vm.createContext(ctx);
vm.runInContext(script,ctx);
assert.equal(intervalMs,1000);
const tick=()=>intervalFn();
const flush=async()=>{await Promise.resolve();await Promise.resolve()};
const fire=(handlers,name)=>{(handlers[name]||[]).forEach(fn=>fn())};

(async()=>{
 // Nada tocando: nenhum aviso.
 tick();await flush();assert.equal(calls.length,0);

 // Prévia ao vivo encaixada CONTA: playing=false, vídeo tocando o canal
 // selecionado -> surface=preview. Promover mantém o started_at e troca
 // para fullscreen; demover volta para preview; pausar limpa.
 ctx.selectedRaw={kind:'live',id:'42',name:'Canal Prévia'};
 video.paused=false;video.readyState=4;
 tick();await flush();
 assert.equal(calls.length,1);
 assert.deepEqual(calls[0].body,{watching:true,title:'Canal Prévia',
  kind:'live',episode:'',platform:'web',surface:'preview',
  started_at:1800000000});
 now+=20000;ctx.playing=true;ctx.chosen=ctx.selectedRaw;
 tick();await flush();
 assert.equal(calls.at(-1).body.surface,'fullscreen');
 assert.equal(calls.at(-1).body.started_at,1800000000,
  'promover não reinicia o tempo assistindo');
 now+=5000;ctx.playing=false;ctx.chosen=null;
 tick();await flush();
 assert.equal(calls.at(-1).body.surface,'preview');
 assert.equal(calls.at(-1).body.started_at,1800000000);
 video.paused=true;tick();await flush();
 assert.deepEqual(calls.at(-1).body,{watching:false});
 ctx.selectedRaw=null;now=1800000000000;calls.length=0;

 // Filme no player web: aviso imediato, sem credenciais/URL no corpo.
 ctx.chosen={kind:'movie',id:'7',name:'Um Filme',url:'http://u:p@host/x',
  token:'lista-secreta'};
 ctx.playing=true;video.paused=false;
 fire(videoHandlers,'playing');await flush();
 assert.equal(calls.length,1);
 assert.equal(calls[0].url,'/api/presence/watching');
 assert.equal(calls[0].options.method,'POST');
 assert.equal(calls[0].options.credentials,'same-origin');
 assert.equal(calls[0].options.headers.Authorization,'Bearer session-token');
 assert.deepEqual(calls[0].body,{watching:true,title:'Um Filme',kind:'movie',
  episode:'',platform:'web',surface:'vod',started_at:1800000000});
 assert.ok(!JSON.stringify(calls[0].body).includes('host'));
 assert.ok(!JSON.stringify(calls[0].body).includes('secreta'));

 // Repete só a cada 15s, mantendo o início original.
 now+=14000;tick();await flush();assert.equal(calls.length,1);
 now+=1000;tick();await flush();assert.equal(calls.length,2);
 assert.equal(calls[1].body.started_at,1800000000);

 // Troca de canal ao vivo avisa o novo título sem esperar 15s.
 ctx.chosen={kind:'live',id:'9',name:'Canal Um'};
 now+=1000;tick();await flush();
 assert.equal(calls.length,3);
 assert.equal(calls[2].body.title,'Canal Um');
 assert.equal(calls[2].body.kind,'live');
 assert.equal(calls[2].body.surface,'fullscreen');
 assert.equal(calls[2].body.started_at,1800000016);

 // Pausa limpa; retomar episódio traz série + T/E + nome do episódio.
 video.paused=true;fire(videoHandlers,'pause');await flush();
 assert.deepEqual(calls.at(-1).body,{watching:false});
 ctx.chosen={kind:'episode',id:'22',series_id:'8',seriesName:'Minha Série',
  season:1,episode:2,name:'O Começo'};
 video.paused=false;now+=3000;fire(videoHandlers,'playing');await flush();
 assert.equal(calls.at(-1).body.title,'Minha Série');
 assert.equal(calls.at(-1).body.kind,'episode');
 assert.equal(calls.at(-1).body.episode,'T1 E2 · O Começo');

 // Falha de rede é silenciosa e tenta de novo no próximo ciclo de 15s.
 fetchMode='reject';
 now+=15000;tick();await flush();
 const failed=calls.length;
 now+=15000;tick();await flush();
 assert.equal(calls.length,failed+1);
 fetchMode='ok';

 // Parar (playing=false) limpa uma vez só.
 ctx.playing=false;tick();await flush();
 assert.deepEqual(calls.at(-1).body,{watching:false});
 const cleared=calls.length;
 now+=20000;tick();await flush();assert.equal(calls.length,cleared);

 // Android nativo (Media3): item capturado no handoff, plataforma
 // android, limpa quando o callback de fechamento zera androidPlayback.
 ctx.window.WhoVisionNative={};
 assert.equal(ctx.nativeTvPlayback('https://host/x','Filme Android',
  {kind:'movie',id:'3',name:'Filme Android'}),true);
 await flush();
 assert.equal(calls.at(-1).body.title,'Filme Android');
 assert.equal(calls.at(-1).body.platform,'android');
 assert.equal(calls.at(-1).body.surface,'vod');
 now+=15000;tick();await flush();
 assert.equal(calls.at(-1).body.platform,'android');
 ctx.androidPlayback=null;tick();await flush();
 assert.deepEqual(calls.at(-1).body,{watching:false});

 // MSX nativo VOD: plataforma msx; retorno ao cinema (foco após a
 // carência) limpa.
 ctx.wvMsxHost=true;
 assert.equal(ctx.wvNativeVodLaunch(
  {kind:'movie',id:'4',name:'Filme MSX'},false),true);
 await flush();
 assert.equal(calls.at(-1).body.title,'Filme MSX');
 assert.equal(calls.at(-1).body.platform,'msx');
 fire(winHandlers,'focus');await flush();
 assert.equal(calls.at(-1).body.watching,true,'carência protege o launch');
 now+=6000;fire(winHandlers,'focus');await flush();
 assert.deepEqual(calls.at(-1).body,{watching:false});

 // Seleção ao vivo devolvida ao MSX: aviso inicial com keepalive.
 assert.equal(ctx.queueNativeSelection(
  {kind:'live',id:'5',name:'Canal MSX'}),true);
 await flush();
 assert.equal(calls.at(-1).body.title,'Canal MSX');
 assert.equal(calls.at(-1).body.platform,'msx');
 assert.equal(calls.at(-1).body.surface,'fullscreen');
 assert.equal(calls.at(-1).options.keepalive,true);

 // Logout/troca de sessão limpa com o token antigo.
 ctx.token='outra-sessao';tick();await flush();
 assert.deepEqual(calls.at(-1).body,{watching:false});
 assert.equal(calls.at(-1).options.headers.Authorization,
  'Bearer session-token');

 console.log('Watching presence: prévia/fullscreen/VOD web/Android/MSX, pausa limpa, '+
  'sem credenciais, falha silenciosa');
})().catch(error=>{console.error(error);process.exit(1)});

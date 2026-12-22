const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const explicitCinema=process.env.WV_NATIVE_JSON_CINEMA==='1';
const server=fs.readFileSync('server.py','utf8');
const line=server.split('\n').find(l=>l.startsWith("ASSETS['plugin.html'] = "));
const html=explicitCinema?execFileSync('python',['-c',"import server;print(server.ASSETS['plugin.html'])"],{encoding:'utf8'}):
  JSON.parse(line.slice("ASSETS['plugin.html'] = ".length));
const script=html.split('<script>')[1].split('</script>')[0];
let handler, timers=new Map(), timerSerial=0, summaryError=false, focusUpdates=[], legacyItems=[], legacyMode=false, blocked=false,statusOverride=null,searchBulk=false, mode='xtream', lastQuery, requests=[], refreshState='running', revM='rev-m', holdStatus=false, held=[], actions=[], episodeGeneration=0, viewCalls=0, viewCount=0, recommendFixture=false, deviceCode='TEST', storage={'wv_native_token':'device-token'};
const blockedStorage=process.env.WV_NO_LOCAL_STORAGE==='1', session={};
if(process.env.WV_ENTRY_FIRST==='1'){delete storage.wv_native_token;statusOverride={status:200,body:{status:'pending',code:'TEST',mac:'02:00:00:00:00:01',revision:'',pairing_pin:'12345678'}}}
class XHR {
  open(method,url){this.fullUrl=url;this.url=url.split('?')[0];this.headers={};}
  setRequestHeader(k,v){this.headers[k]=v;}
  send(body){
    const d=JSON.parse(body);requests.push([this.url,d,this.fullUrl,this.headers]);
    let result;
    this.status=200;
    switch(this.url){
      case '/api/device/sync/start':case '/api/device/sync/status':result={managed:true,state:'indexing_movies',sync_id:'a'.repeat(32),counts:{movies:12},progress:32};break;
      case '/api/device/register':result={token:'device-token'};break;
      case '/api/device/status':if(statusOverride){this.status=statusOverride.status;result=statusOverride.body;break}result={status:blocked?'blocked':'active',catalog_v3:true,catalog_mode:mode,revision:mode==='xtream'?'rev-x':revM,playlist_id:mode==='xtream'?'test-x':'test-m',code:deviceCode,mac:'02:00:00:00:00:01'};if(legacyMode){delete result.catalog_v3;delete result.catalog_mode;delete result.playlist_id;result.revision=legacyItems.length?'legacy-ready':'legacy-empty';if(d.catalog)result.items=legacyItems;}break;
      case '/api/device/xtream/categories':result=[{id:'7',name:'Ação'}];break;
      case '/api/device/xtream/page':result={count:1,next:null,items:[{kind:d.kind,category:'7',id:d.kind==='series'?'8':'123',name:d.kind==='series'?'Série teste':'Ação',token:'private-ref'}]};if(recommendFixture&&d.kind==='movie'){result.items.push({kind:'movie',category:'7',id:'124',name:'Novo filme'},{kind:'movie',category:'99',id:'125',name:'Outra categoria'});result.count=3}break;
      case '/api/device/xtream/epg':{const now=Math.floor(Date.now()/1000);result={programs:[
        {title:'Notícias ao vivo',start:now-5,end:now+120},{title:'Próximo jornal',start:now+120,end:now+240}]};break;}
      case '/api/device/xtream/search':lastQuery=d.query;if(explicitCinema&&d.query==='acao'){result={items:[
        {kind:'movie',category:'7',id:'44',name:'Ação do Futuro 4K',category_name:'Ação'},
        {kind:'movie',category:'7',id:'45',name:'Ação na Praia HD',category_name:'Ação'}],next:null};break;}if(searchBulk){const offset=d.cursor?d.cursor.offset:0;if(d.cursor)assert.deepEqual(d.cursor,{kind:1,category:0,offset});result={version:'rev-x',items:Array.from({length:60},(_,n)=>({kind:'movie',category:'7',id:String(offset+n+1000),name:'Ação '+(offset+n),category_name:'Filmes'})),next:{kind:1,category:0,offset:offset+60}};break}result={items:[{kind:'movie',category:'7',id:'123',name:'Ação',category_name:'Filmes'}],next:null};break;
      case '/api/device/xtream/resolve':result={token:'private-ref'};break;
      case '/api/device/xtream/details':result={plot:'Sinopse real do provedor '+('aventura '.repeat(100))+'{untrusted}',genre:'Ação',duration:'90 min',rating:'8.0',cast:'Elenco teste'};break;
      case '/api/device/xtream/episodes':episodeGeneration++;result=[{id:'900',season:'2',episode:'1',name:'Final',token:'episode-'+episodeGeneration+'-900'},...Array.from({length:45},(_,i)=>({id:String(100+i),season:'1',episode:String(i+1),name:'Piloto '+(i+1),token:'episode-'+episodeGeneration+'-'+(100+i)})).reverse()];break;
      case '/api/device/xtream/play':result={url:'https://example.invalid/movie/test/123.mp4',view_ticket:'signed-view-'+requests.length};break;
      case '/api/device/xtream/view':viewCalls++;viewCount++;result={recorded:true};break;
      case '/api/device/xtream/top':result=viewCount&&d.kind==='movie'?[{kind:'movie',category:'7',id:'123',name:'Ação',views:viewCount}]:[];break;
      case '/api/device/playlists':result=[{id:'test-x',name:'Xtream',ready:true,selected:mode==='xtream'},{id:'test-m',name:'M3U',ready:true,selected:mode==='m3u'}];break;
      case '/api/device/playlists/refresh':result=mode==='xtream'?{state:'ready',mode:'xtream'}:{state:'queued',id:'job-1',playlist:'test-m'};break;
      case '/api/device/playlists/refresh-status':result={state:refreshState,count:refreshState==='running'?12:1};break;
      case '/api/device/playlists/select':mode=d.playlist==='test-m'?'m3u':'xtream';result=[];break;
      case '/api/device/catalog/summary':if(summaryError){this.status=503;result={error:'Indisponível'};break}result={version:revM,groups:[{kind:'movie',category:'Filmes',count:1}]};break;
      case '/api/device/catalog/page':result={items:[{kind:'movie',category:'Filmes',seq:1,name:'Ação'}],next:null};break;
      case '/api/device/catalog/play':result={url:'https://example.invalid/movie/m3u/1.mp4'};break;
      default:throw Error(this.url);
    }
    this.responseText=JSON.stringify(result);if(holdStatus&&this.url.endsWith('/status'))held.push(this);else this.onload();
  }
}
function checkLocal(){if(blockedStorage)throw new Error('Local storage blocked')}
function bootNative(){
 vm.runInNewContext(script,{
  location:{protocol:'https:',host:'example.invalid',search:explicitCinema?'?v=0123456789&mode=json':''},
  navigator:explicitCinema?{userAgent:'Tizen MSX'}:undefined,
  localStorage:{getItem(k){checkLocal();return storage[k]||null},setItem(k,v){checkLocal();storage[k]=v},removeItem(k){checkLocal();delete storage[k]}},
  sessionStorage:{getItem:k=>session[k]||null,setItem(k,v){session[k]=v},removeItem(k){delete session[k]}},
  XMLHttpRequest:XHR,TVXPluginTools:{onReady:f=>f()},
  TVXInteractionPlugin:{setupHandler:h=>handler=h,init(){},executeAction(a,d){if(a.startsWith('update:content:'))focusUpdates.push([a,d.color]);else actions.push(a)},
  requestData(){throw Error('Native MSX must not query host compatibility or link settings')}},
  setTimeout:(f,ms)=>{const id=++timerSerial;timers.set(id,f);return id},clearTimeout:id=>timers.delete(id)
 });
}
bootNative();
function call(id){return new Promise(resolve=>handler.handleRequest(id,{},resolve)).then(result=>{
  assert.equal(result.background,'https://example.invalid/msx/cinema-bg.png');
  assert.ok(!result.action && !JSON.stringify(result).includes('link:') && !JSON.stringify(result).includes('video:plugin:'));
  assert.ok(!JSON.stringify(result).includes('/activation/qr/'));
  assert.notEqual(result.headline,'WhoVision | Compatibilidade');
  for(const i of (result.items||[]).concat((result.pages||[]).flatMap(p=>p.items))){
    if(i.type!=='space'){
      assert.ok(['#20172a','#7424dc'].includes(i.color),i.color);
      assert.equal(i.selection.color,'#7424dc');
      assert.equal(i.selection.colorFocused,'#b879ff');
      if(i.action)assert.match(i.selection.action,/^interaction:commit:message:wv-focus:\d+:\d+$/);
    }
    if(i.action)assert.match(i.action,/^(content:request:interaction:|video:https?:|exit$)/);
  }
  if(result.pages)for(const p of result.pages)if(p.items.every(i=>i.layout))grid({compress:result.compress,pages:[p]});
  return result;
});}
function visual(name,screen){if(!process.env.WV_MSX_VISUAL_DIR)return;fs.mkdirSync(process.env.WV_MSX_VISUAL_DIR,{recursive:true});fs.writeFileSync(process.env.WV_MSX_VISUAL_DIR+'/'+name+'.json',JSON.stringify(screen));}
function rawAction(item){return item.action.split(':interaction:')[1].split('@')[0];}
function action(item){return rawAction(item).replace(/^homeFresh[0-9]+n[0-9]+$/,'home');}
function tickPoll(){
 assert.equal(timers.size,1,'polling schedules exactly one timeout');
 const [id,f]=timers.entries().next().value;timers.delete(id);f();
}
function checkAntiCache(){
 const checks=requests.filter(([url])=>url.endsWith('/status'));
 assert.ok(checks.length>=2);
 assert.equal(new Set(checks.map(x=>x[2])).size,checks.length);
 assert.ok(checks.every(([, , full, headers])=>/\?_ts=\d+&_n=\d+$/.test(full)&&headers['Cache-Control']==='no-cache'));
}
function grid(data){
  assert.equal(data.compress,true);
  const seen=new Set();
  for(const item of data.pages[0].items){
    const [x,y,w,h]=item.layout.split(',').map(Number);
    assert.ok(x>=0&&y>=0&&x+w<=16&&y+h<=8,item.title+' out of grid');
    for(let a=x;a<x+w;a++)for(let b=y;b<y+h;b++){
      const key=a+','+b;assert.ok(!seen.has(key),'overlap '+key);seen.add(key);
    }
  }
}
(async()=>{
  if(explicitCinema){
    const home=await call('home');assert.ok(home.pages[0].items.some(i=>/TV ao vivo/i.test(i.title)));
    const cat=await call('xclivec7p0');assert.ok(cat.items[1].action.endsWith('/msx/plugin.html?v=0123456789&mode=json'));
    const channel=await call(rawAction(cat.items[1]));
    const guide=channel.items.find(i=>i.title==='Programação');assert.ok(guide);
    const epg=await call(rawAction(guide));assert.ok(epg.items.some(i=>i.title==='AGORA · Notícias ao vivo'));
    assert.ok(epg.items.some(i=>/Próximo jornal/.test(i.title)));
    assert.ok(requests.some(([u,d])=>u.endsWith('/epg')&&d.category==='7'&&d.day));
    const letters='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';let results;
    for(const ch of 'ACAO 4K')results=await call(ch===' '?'sspace':'sk'+letters.indexOf(ch));
    assert.equal(lastQuery,'acao');assert.ok(results.pages[0].items.some(i=>i.title==='Ação do Futuro 4K'));
    assert.ok(!results.pages[0].items.some(i=>i.title==='Ação na Praia HD'));
    console.log('MSX opt-in JSON: native EPG, intent search and explicit mode retained');return;
  }
  if(process.env.WV_ENTRY_FIRST==='1'){
    const first=await call('home');bootNative();const again=await call('home');
    for(const screen of [first,again])assert.equal(screen.pages[0].items.find(i=>i.id==='wv_activation_pin_value').title,'12345678');
    assert.equal(requests.filter(([u])=>u.endsWith('/register')).length,1);
    assert.equal(blockedStorage?session.wv_native_token:storage.wv_native_token,'device-token');
    console.log('WV_MSX_FIRST_CONNECTION_AND_REGISTRATION_REUSE PASS');return;
  }
  // Exercise real-shaped production status responses (no catalog_ready field).
  storage.wv_entry_web_alive_v1=JSON.stringify({code:'TEST',at:Date.now()});
  storage.wv_cinema_confirmed_exit_v1=String(Date.now());
  storage.wv_direct_launch_approved_v1='1';
  const pendingStatus={status:'pending',code:'TEST',mac:'02:00:00:00:00:01',pairing_pin:'12345678',revision:''};
  const pendingActions=actions.length;
  statusOverride={status:200,body:pendingStatus};
  const pending=await call('home');grid(pending);
  let activation=pending.pages[0].items;
  assert.equal(activation.find(i=>i.id==='wv_activation_mac_value').title,'02:00:00:00:00:01');
  assert.equal(activation.find(i=>i.id==='wv_activation_pin_value').title,'12345678');
  assert.equal(activation.filter(i=>i.focus).length,1);
  const nativeCheck=activation.find(i=>i.id==='wv_activation_check');
  assert.match(rawAction(nativeCheck),/^homeFresh[0-9]+n[0-9]+$/);
  assert.equal((await call(rawAction(nativeCheck))).headline,'WhoVision | Ativação');
  checkAntiCache();
  statusOverride={status:503,body:{error:'Temporário'}};
  const retry=await call(rawAction(nativeCheck));
  assert.equal(retry.pages[0].items.find(i=>i.id==='wv_activation_pin_value').title,'12345678');
  assert.match(retry.pages[0].items.find(i=>i.id==='wv_activation_poll').title,/503.*tentando novamente/);
  statusOverride={status:200,body:pendingStatus};
  visual('native-entry-pending',pending);
  handler.ready();
  statusOverride=null;legacyMode=true;tickPoll();assert.equal(actions.length,pendingActions+1);
  const waitingScreen=await call('home');activation=waitingScreen.pages[0].items;
  assert.ok(activation.some(i=>i.title==='Licença ativa. Aguardando a lista.'));
  visual('native-entry-waiting',waitingScreen);
  // Preserve the production list settings when the administrator hasn't published content.
  assert.ok((await call('settings')).items.some(i=>i.title==='Minhas listas'));
  legacyItems=[{name:'Canal',group:'Canais',url:'https://example.invalid/live/a.ts'},{name:'Filme',group:'Filmes',url:'https://example.invalid/movie/a.mp4'},{name:'Série S01E01',group:'Séries',url:'https://example.invalid/series/a.mp4'}];
  tickPoll();assert.equal(actions.length,pendingActions+2);
  const legacyHome=await call('home');assert.ok(legacyHome.pages[0].items.some(i=>i.title==='TV ao vivo'));
  for(const kind of ['live','movie','series']){
    const cat=await call('kind'+kind+'p0'),page=await call(action(cat.items[3]));
    const play=await call(action(page.items[1]));assert.ok(play.items[0].action.startsWith('video:https://'));
  }
  legacyMode=false;tickPoll();assert.equal(actions.length,pendingActions+3);
  let home=await call('home');grid(home);const homeItems=home.pages[0].items;visual('native-entry-home',home);
  const focusBefore=focusUpdates.length,reqBefore=requests.length;
  handler.handleData({message:homeItems[1].selection.action.split('message:')[1]});
  assert.deepEqual(focusUpdates.slice(focusBefore).map(x=>x[1]),['#20172a','#7424dc']);
  assert.equal(requests.length,reqBefore);
  const staleFocus=homeItems[1].selection.action.split('message:')[1];
  const liveCategories=await call('xlivep0'),livePage=await call(action(liveCategories.items[1])),live=await call(action(livePage.items[1]));
  assert.ok(live.items[0].action.startsWith('video:https://'));
  visual('native-player-live',live);
  handler.handleData({message:staleFocus});assert.equal(focusUpdates.length,focusBefore+2);
  assert.equal(homeItems.length,18);assert.deepEqual(Array.from(homeItems.slice(0,3),i=>i.title),['TV ao vivo','Filmes','Séries']);
  assert.ok(homeItems.some(i=>i.title==='Pesquisar'));assert.ok(homeItems.some(i=>i.title==='Top 10 filmes'));assert.ok(homeItems.some(i=>i.title==='Vistos por último'));
  assert.equal(new Set(homeItems.map(action)).size,18);
  assert.ok(homeItems.every(i=>i.action.startsWith('content:request:interaction:')&&!i.action.includes('device-token')));
  const homeRequestCount=requests.length;await call('home');assert.ok(!requests.slice(homeRequestCount).some(([url])=>url.includes('/xtream/')),'home must not call the provider');
  assert.ok((await call(action(homeItems[0]))).items.some(i=>i.title==='Ação'));
  assert.ok((await call(action(homeItems[1]))).items.some(i=>i.title==='Ação'));
  assert.ok((await call(action(homeItems[2]))).items.some(i=>i.title==='Ação'));
  assert.ok((await call('topmovie')).items.some(i=>i.title.includes('Ainda não há reproduções')));
  let search=await call('search');grid(search);
  search=await call('sk0');grid(search);assert.equal(lastQuery,'A');
  assert.ok(search.pages[0].items.some(i=>i.title==='Ação'));
  search=await call('sk2');grid(search);assert.equal(lastQuery,'AC');
  let result=search.pages[0].items.find(i=>i.title==='Ação');
  assert.ok(!result.action.includes('device-token'));
  const oldDirect=action(result);const play=await call(oldDirect);assert.ok(play.items[0].action.startsWith('video:https://'));
  search=await call('sback');assert.equal(lastQuery,'A');
  search=await call('sclear');grid(search);assert.ok(!search.pages[0].items.some(i=>i.title==='Ação'));
  const settings=await call('settings');assert.ok(settings.items.some(i=>i.title==='Atualizar lista'));assert.ok(settings.items.some(i=>i.title==='Minhas listas'));
  let refreshed=await call('refreshList');assert.ok(refreshed.items.some(i=>i.title.includes('sucesso')));assert.equal(mode,'xtream');
  const lists=await call('lists');assert.ok(lists.items.some(i=>i.title==='Xtream | Em uso'));await call(action(lists.items.find(i=>i.title.startsWith('M3U'))));assert.equal(mode,'m3u');
  const indexedHome=await call('home');grid(indexedHome);const indexedItems=indexedHome.pages[0].items;assert.equal(indexedItems.length,11);assert.ok(!indexedItems.some(i=>i.title.startsWith('Top 10')));assert.equal(action(indexedItems.find(i=>i.title==='Filmes')),'kindmoviep0');assert.ok((await call('kindmoviep0')).items.some(i=>i.title==='Filmes (1)'));
  refreshed=await call('refreshList');assert.ok(refreshed.items.some(i=>i.title.includes('12 itens')));assert.equal(mode,'m3u');
  refreshState='failed';refreshed=await call('refreshProgress');assert.ok(refreshed.items.some(i=>i.title.includes('preservado')));assert.equal(mode,'m3u');assert.equal(revM,'rev-m');
  refreshState='running';await call('refreshList');refreshState='ready';revM='rev-m-new';refreshed=await call('refreshProgress');assert.ok(refreshed.items.some(i=>i.title.includes('sucesso')));assert.equal(mode,'m3u');
  assert.ok(!requests.some(([url])=>url.includes('provider/connect')));

  search=await call('sk0');grid(search);assert.ok(requests.some(([url,d])=>url.endsWith('catalog/page')&&d.query==='A'));
  const oldLocal=action(search.pages[0].items.find(i=>i.title==='Ação'));assert.ok((await call(oldLocal)).items[0].action.startsWith('video:https://'));
  const mFirst=await call(oldLocal),mSecond=await call(oldLocal);assert.notEqual(mFirst.items[0].properties['wv:playback'],mSecond.items[0].properties['wv:playback']);handler.handleData({video:{info:{properties:mSecond.items[0].properties},data:{position:180,duration:3600}}});handler.handleData({video:{info:{properties:mFirst.items[0].properties},data:{position:3599,duration:3600,ended:true}}});assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 3 min'));
  const priorPlays=requests.filter(([u])=>u.endsWith('/play')).length;revM='rev-m-next';let stale=await call(oldLocal);assert.ok(stale.items.some(i=>i.title.includes('expirou')));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,priorPlays);
  const switchBack=await call('lists');await call(action(switchBack.items.find(i=>i.title==='Xtream | Disponível')));assert.equal(mode,'xtream');
  search=await call('sk0');grid(search);const fresh=action(search.pages[0].items.find(i=>i.title==='Ação'));assert.notEqual(fresh,oldDirect);stale=await call(oldDirect);assert.ok(stale.items.some(i=>i.title.includes('expirou')));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,priorPlays);
  assert.ok((await call(fresh)).items[0].action.startsWith('video:https://'));
  // A periodic check must not reject an action arriving while the network is slow.
  handler.ready();holdStatus=true;tickPoll();assert.equal(held.length,1);
  const qBefore=requests.length,actionBefore=actions.length;
  const first=call('sclear'),second=call('sk0'),third=call('sk2');
  assert.equal(requests.length,qBefore);
  holdStatus=false;held.shift().onload();
  await first;grid(await second);grid(await third);assert.equal(lastQuery,'AC');
  assert.equal(actions.length,actionBefore);
  // A failed status request completes once; the next queued request still runs.
  holdStatus=true;let completions=0;
  const failed=new Promise(resolve=>handler.handleRequest('home',{},v=>{completions++;resolve(v)}));
  const recovery=call('settings');assert.equal(held.length,1);const xhr=held.shift();holdStatus=false;
  xhr.ontimeout();xhr.onerror();xhr.onload();
  assert.ok((await failed).headline.includes('Conexão')||(await failed).headline.includes('Início'));assert.equal(completions,1);
  assert.ok((await recovery).items.some(i=>i.title==='Minhas listas'));
  // Malformed success and generic 401 must neither authorize a play nor erase the device token.
  statusOverride={status:200,body:{status:'active'}};assert.ok((await call('home')).headline.includes('Conexão'));
  statusOverride={status:401,body:{error:'Falha temporária'}};assert.ok((await call('home')).headline.includes('Conexão'));assert.equal(storage.wv_native_token,'device-token');
  statusOverride=null;assert.ok((await call('home')).pages[0].items.some(i=>i.title==='Pesquisar'));
  // The MSX search keeps a bounded working set; users can refine a broad search.
  await call('sclear');searchBulk=true;let broad=await call('sk0');for(let n=0;n<9;n++)broad=await call('snext');grid(broad);assert.ok(broad.pages[0].items.some(i=>i.title.includes('600 resultados · refine a busca')));assert.ok(!broad.pages[0].items.some(i=>i.title==='Continuar busca'));const beforeLimit=requests.filter(([u])=>u.endsWith('/xtream/search')).length;await call('snext');assert.equal(requests.filter(([u])=>u.endsWith('/xtream/search')).length,beforeLimit);searchBulk=false;await call('sclear');
  // Bound the waiting queue: no unbounded remote-key backlog.
  holdStatus=true;const active=call('home');const waiting=Array.from({length:4},()=>call('settings'));
  const overflow=await call('home');assert.ok(overflow.items[0].title.includes('solicitações em andamento'));
  assert.equal(held.length,1);holdStatus=false;held.shift().onload();await active;await Promise.all(waiting);
  const seriesCats=await call('xseriesp0'),seriesPage=await call(action(seriesCats.items[1]));
  await call(action(seriesPage.items.find(i=>i.title==='Recém-adicionados · 30 dias')));assert.equal(requests.filter(([u])=>u.endsWith('/xtream/page')).at(-1)[1].order,'recent');
  const series=await call(action(seriesPage.items[1]));assert.equal(series.items[1].title,'Temporada 1 (45 episódios)');assert.equal(series.items[2].title,'Temporada 2 (1 episódios)');
  const season1=await call(action(series.items[1]));assert.equal(season1.items[1].title,'E1 | Piloto 1');assert.equal(season1.items.length,42);
  const season2page=await call(action(season1.items.find(i=>i.title==='Próximos episódios')));assert.equal(season2page.items[1].title,'E41 | Piloto 41');assert.equal(season2page.items.length,7);
  const oldEpisode=action(season2page.items[1]),generationBefore=episodeGeneration;
  const episodePlay=await call(oldEpisode);visual('native-player-series',episodePlay);assert.ok(episodePlay.items[0].action.startsWith('video:https://'));assert.equal(episodeGeneration,generationBefore+1);
  assert.equal(requests.filter(([u])=>u.endsWith('/play')).at(-1)[1].item_token,'episode-'+episodeGeneration+'-140');
  const returned=await call(action(episodePlay.items[1]));assert.equal(returned.items[1].title,'E41 | Piloto 41');
  await call(action(seriesPage.items[1]));const expiredEpisode=await call(oldEpisode);assert.ok(expiredEpisode.items.some(i=>i.title.includes('expirou')));
  // Local favorites store identifiers only; never playback URLs or bearer tokens.
  const movieList=await call('xmoviep0'),movies=await call(action(movieList.items[1]));
  const movie=await call(action(movies.items[1]));const added=await call(action(movie.items.find(i=>i.title==='♡ Favoritar')));
  assert.ok(added.items.some(i=>i.title==='Favorito salvo.'));assert.ok(added.items.some(i=>i.title==='Ação'));
  assert.ok(!storage.wv_native_favorites_v1.includes('private-ref')&&!storage.wv_native_favorites_v1.includes('https://')&&!storage.wv_native_favorites_v1.includes('device-token'));
  let favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title==='Ação'));
  deviceCode='OTHER';favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title.includes('Nenhum favorito')));
  deviceCode='TEST';favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title==='Ação'));
  let listMenu=await call('lists');await call(action(listMenu.items.find(i=>i.title==='M3U | Disponível')));favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title.includes('Nenhum favorito')));
  let local=await call('kindmoviep0'),localPage=await call(action(local.items.find(i=>i.title.includes('Filmes')))),localMovie=await call(action(localPage.items.find(i=>i.title==='Ação')));await call(action(localMovie.items.find(i=>i.title==='♡ Favoritar')));
  favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title==='Ação'));revM='new-favorites-revision';favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title.includes('Nenhum favorito')));
  listMenu=await call('lists');await call(action(listMenu.items.find(i=>i.title==='Xtream | Disponível')));favorites=await call('fav0');const favoritePlay=await call(action(favorites.items.find(i=>i.title==='Ação')));await call(action(favoritePlay.items.find(i=>i.title==='♥ Remover favorito')));assert.ok((await call('fav0')).items.some(i=>i.title.includes('Nenhum favorito')));
  // MSX owns the actual resume position; history requires an attached playback observation.
  const hm=await call('xmoviep0'),hmp=await call(action(hm.items[1])),hp=await call(action(hmp.items[1]));
  const props=hp.items[0].properties;assert.ok(props['resume:key'].startsWith('wv:'));assert.equal(props['trigger:pause'],'interaction:commit:video');
  assert.ok((await call('hist0')).items.some(i=>i.title.includes('Nenhuma reprodução')));
  const viewsBefore=viewCalls;handler.handleData({video:{info:{properties:props},data:{position:5,duration:3600}}});assert.equal(viewCalls,viewsBefore);
  handler.handleData({video:{info:{properties:props},data:{position:125,duration:3600,ended:false}}});
  handler.handleData({video:{info:{properties:props},data:{position:126,duration:3600,ended:false}}});assert.equal(viewCalls,viewsBefore+1);
  const ranking=await call('topmovie');assert.ok(ranking.items.some(i=>i.title==='1º · Ação'));assert.ok((await call('topseries')).items.some(i=>i.title.includes('Ainda não há reproduções')));
  let hist=await call('hist0');assert.ok(hist.items.some(i=>i.title==='Ação · 2 min'));assert.ok(!storage.wv_native_history_v1.includes('https://')&&!storage.wv_native_history_v1.includes('private-ref'));
  const resumed=await call(action(hist.items.find(i=>i.title==='Ação · 2 min')));assert.equal(resumed.items[0].properties['resume:key'],props['resume:key']);assert.notEqual(resumed.items[0].properties['wv:playback'],props['wv:playback']);handler.handleData({video:{info:{properties:props},data:{position:128,duration:3600}}});assert.equal(viewCalls,viewsBefore+1);
  handler.handleData({video:{info:{properties:{'resume:key':'other'}},data:{position:999,duration:3600}}});
  assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 2 min'));
  // A delayed completion from the previous session must not clear current progress.
  handler.handleData({video:{info:{properties:props},data:{position:3598,duration:3600,ended:true}}});
  assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 2 min'));
  const resumedProps=resumed.items[0].properties;
  handler.handleData({video:{info:{properties:resumedProps},data:{position:3598,duration:3600,ended:true}}});
  assert.ok((await call('hist0')).items.some(i=>i.title.includes('Nenhuma reprodução')));
  assert.ok((await call('recent0')).items.some(i=>i.title==='Ação · Concluído'));
  handler.handleData({video:{info:{properties:resumedProps},data:{position:120,duration:3600}}});
  assert.ok((await call('hist0')).items.some(i=>i.title.includes('Nenhuma reprodução')));
  assert.ok((await call('recent0')).items.some(i=>i.title==='Ação · Concluído'));
  // Explicitly starting the same title again permits a new progress observation.
  const replay=await call(action(hmp.items[1]));
  handler.handleData({video:{info:{properties:replay.items[0].properties},data:{position:120,duration:3600}}});
  assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 2 min'));
  const confirmation=await call('histclear');assert.ok(confirmation.items.some(i=>i.title==='Cancelar'));await call(action(confirmation.items.find(i=>i.title.startsWith('Confirmar limpeza'))));
  assert.ok(actions.some(a=>a.startsWith('resume:clear:context:wv:')));
  assert.ok((await call('hist0')).items.some(i=>i.title.includes('Nenhuma reprodução')));
  // Profile isolation: same device, list, revision and movie, different favorites and resume keys.
  let pm=await call('profiles');assert.ok(pm.items.some(i=>i.title==='Principal | Em uso'));
  let form=await call(action(pm.items.find(i=>i.title==='Adicionar perfil')));grid(form);
  form=await call('pk0');form=await call('pk13');form=await call('pk0');grid(form);
  pm=await call('pksave');assert.ok(pm.items.some(i=>i.title==='ANA'));
  const movieMenu=await call('xmoviep0'),moviePage=await call(action(movieMenu.items[1])),primaryMovie=await call(action(moviePage.items[1]));
  const primaryProps=primaryMovie.items[0].properties;
  await call(action(primaryMovie.items.find(i=>i.title==='♡ Favoritar')));
  handler.handleData({video:{info:{properties:primaryProps},data:{position:120,duration:3600}}});
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='ANA')));
  assert.ok((await call('fav0')).items.some(i=>i.title.includes('Nenhum favorito')));
  assert.ok((await call('hist0')).items.some(i=>i.title.includes('Nenhuma reprodução')));
  handler.handleData({video:{info:{properties:primaryProps},data:{position:999,duration:3600}}});
  assert.ok((await call('hist0')).items.some(i=>i.title.includes('Nenhuma reprodução')));
  const anaMenu=await call('xmoviep0'),anaPage=await call(action(anaMenu.items[1])),anaMovie=await call(action(anaPage.items[1])),anaProps=anaMovie.items[0].properties;
  assert.notEqual(anaProps['resume:key'],primaryProps['resume:key']);assert.notEqual(anaProps['resume:context'],primaryProps['resume:context']);
  handler.handleData({video:{info:{properties:anaProps},data:{position:240,duration:3600}}});
  assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 4 min'));
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='Principal')));
  assert.ok((await call('fav0')).items.some(i=>i.title==='Ação'));assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 2 min'));
  const oldConfirmation=await call('histclear');pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='ANA')));
  assert.ok((await call(action(oldConfirmation.items.find(i=>i.title.startsWith('Confirmar limpeza'))))).items.some(i=>i.title.includes('expirou')));
  assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 4 min'));
  assert.ok((await call('recent0')).items.some(i=>i.title==='Ação · 4 min'));
  let rc=await call('recentclear');await call(action(rc.items.find(i=>i.title.startsWith('Confirmar limpeza'))));assert.ok((await call('recent0')).items.some(i=>i.title.includes('Nenhum conteúdo')));assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 4 min'));
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='Principal')));assert.ok((await call('recent0')).items.some(i=>i.title==='Ação · 2 min'));
  assert.ok(JSON.parse(storage['wv_native_profiles_v1:TEST']).profiles.some(p=>p.name==='ANA'));
  recommendFixture=true;let rec=await call('recommended');assert.ok(rec.items.some(i=>i.title==='Novo filme'));assert.ok(!rec.items.some(i=>i.title==='Ação'||i.title==='Outra categoria'));
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='ANA')));rec=await call('recommended');assert.ok(rec.items.some(i=>i.title==='Novo filme')); // resume still informs recommendations after recent history is cleared
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='Adicionar perfil')));await call('pk1');await call('pksave');pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='B')));const callsBefore=requests.filter(([u])=>u.endsWith('/xtream/page')).length;rec=await call('recommended');assert.ok(rec.items.some(i=>i.title.includes('Favorite ou assista')));assert.equal(requests.filter(([u])=>u.endsWith('/xtream/page')).length,callsBefore);
  // Fresh profile: surprise works without fake personal preferences or automatic playback.
  const sm=await call('surprise');assert.ok(sm.items.some(i=>i.title==='Escolher um filme'));
  const beforeSurprise=requests.filter(([u])=>u.endsWith('/play')).length;
  const firstSurprise=await call(action(sm.items.find(i=>i.title==='Escolher um filme')));
  assert.ok(firstSurprise.items.some(i=>i.title==='Descoberta da lista'));
  const chosen=firstSurprise.items.find(i=>i.title==='Ação'||i.title==='Novo filme');assert.ok(chosen);
  const secondSurprise=await call(action(firstSurprise.items.find(i=>i.title==='Outra sugestão')));
  assert.ok(secondSurprise.items.some(i=>i.title==='Ação'||i.title==='Novo filme'));assert.ok(!secondSurprise.items.some(i=>i.title===chosen.title));
  assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeSurprise);
  const detail=await call(action(secondSurprise.items.find(i=>i.title==='Ação'||i.title==='Novo filme')));assert.ok(detail.pages.length>=2);detail.pages.forEach(p=>grid({compress:true,pages:[p]}));assert.ok(detail.pages[0].items.some(i=>String(i.text).includes('Sinopse real do provedor')));assert.ok(detail.pages[0].items.some(i=>String(i.text).includes('Duração: 90 min')));assert.ok(!JSON.stringify(detail).includes('{untrusted}'));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeSurprise);
  const backSurprise=await call(action(detail.pages[0].items.find(i=>i.title==='Voltar')));assert.ok(backSurprise.items.some(i=>i.title!==chosen.title&&(i.title==='Ação'||i.title==='Novo filme')));
  const playDetail=await call(action(detail.pages[0].items.find(i=>i.title==='Assistir')));visual('native-player-movie',playDetail);assert.ok(playDetail.items[0].action.startsWith('video:https://'));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeSurprise+1);
  const savedLater=await call(action(playDetail.items.find(i=>i.title==='＋ Assistir mais tarde')));assert.ok(savedLater.items.some(i=>i.title==='Título salvo para assistir mais tarde.'));assert.ok(!storage.wv_native_later_v1.includes('signed-view')&&!storage.wv_native_later_v1.includes('https://'));
  assert.ok((await call('fav0')).items.some(i=>i.title.includes('Nenhum favorito')));
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='Principal')));assert.ok((await call('later0')).items.some(i=>i.title.includes('Nenhum título salvo')));
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='B')));let later=await call('later0');assert.ok(later.items.some(i=>i.title.startsWith('Remover: ')));await call(action(later.items.find(i=>i.title.startsWith('Remover: '))));assert.ok((await call('later0')).items.some(i=>i.title.includes('Nenhum título salvo')));
  const oldToken=storage.wv_native_token, beforeBlock=actions.length, playBefore=requests.filter(([url])=>url.endsWith('/play')).length;
  blocked=true;tickPoll();assert.equal(actions.length,beforeBlock+1);
  const denial=await call('search');assert.ok(denial.pages[0].items.some(i=>i.title==='Acesso bloqueado'));visual('native-entry-blocked',denial);
  assert.equal(requests.filter(([url])=>url.endsWith('/play')).length,playBefore);
  blocked=false;tickPoll();assert.equal(actions.length,beforeBlock+2);
  assert.ok((await call('home')).pages[0].items.some(i=>i.title==='Filmes'));
  statusOverride={status:200,body:{...pendingStatus,status:'expired'}};const expired=await call('home');
  assert.ok(expired.pages[0].items.some(i=>i.title==='Licença vencida'));visual('native-entry-renewal',expired);
  statusOverride=null;tickPoll();assert.equal(actions.length,beforeBlock+3);
  assert.ok((await call('home')).pages[0].items.some(i=>i.title==='Séries'));
  assert.equal(storage.wv_native_token,oldToken);
  // Pending → licensed M3U → temporary catalog 503 → automatic Home.
  statusOverride={status:200,body:pendingStatus};await call('home');
  const startRecovery=actions.length;
  statusOverride=null;mode='m3u';summaryError=true;tickPoll();
  assert.equal(actions.length,startRecovery+1);
  const missingCatalog=await call(actions.at(-1).split(':interaction:')[1].split('@')[0]);
  assert.equal(missingCatalog.headline,'WhoVision | Início');
  assert.equal(missingCatalog.pages[0].items.find(i=>i.id==='wv_activation_check').title,'Tentar novamente');
  assert.ok(missingCatalog.pages[0].items.find(i=>i.id==='wv_activation_status').title.includes('TV ativada'));
  assert.ok(!missingCatalog.pages[0].items.some(i=>i.id==='wv_activation_pin_value'));
  summaryError=false;tickPoll();
  assert.equal(actions.length,startRecovery+2);
  const recovered=await call(actions.at(-1).split(':interaction:')[1].split('@')[0]);
  assert.ok(recovered.pages[0].items.some(i=>i.title==='Filmes'));
  assert.equal(recovered.cache,false);
  checkAntiCache();
  assert.ok(!requests.some(([url])=>url.endsWith('/register')));
  statusOverride={status:200,body:{status:'active',code:'TEST',mac:'02:00:00:00:00:01',revision:'',catalog_state:'loading',sync_supported:true,playlist_status:'ready_partial',playlist_rev:'b'.repeat(32),items_count:3,bootstrap_snapshot:{sync_id:'a'.repeat(32),sync_revision:'b'.repeat(32),items:{movie:[{kind:'movie',name:'Filme parcial'}],series:[{kind:'series',name:'Série parcial'}],live:[{kind:'live',name:'Canal parcial'}]}}}};
  const gatePending=await call('home');assert.equal(gatePending.headline,'WhoVision | Sincronização');assert.ok(gatePending.pages[0].items.some(i=>i.id==='wv_gate_title'));assert.ok(!JSON.stringify(gatePending).includes('Filme parcial'));assert.ok(!JSON.stringify(gatePending).includes('video:'));
  const pendingLive=await call('partiallive');assert.equal(pendingLive.headline,'WhoVision | Sincronização');assert.ok(!JSON.stringify(pendingLive).includes('Canal parcial'));
  assert.ok(requests.some(([u,d,full])=>u.endsWith('/status')&&full.includes('rev='+'b'.repeat(32))));
  assert.ok(requests.some(([u,d])=>u.endsWith('/status')&&d.catalog_gate===true));
  statusOverride=null;
  console.log('MSX search, layout, playback, selection and blocked-license checks passed');
})().catch(e=>{console.error(e);process.exitCode=1});

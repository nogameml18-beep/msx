const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const server=fs.readFileSync('server.py','utf8');
const mobileTvLine=server.split('\n').find(l=>l.startsWith("ASSETS['tv.html'] = "));
const mobileTvHtml=JSON.parse(mobileTvLine.slice("ASSETS['tv.html'] = ".length));
assert.ok(mobileTvHtml.includes('@media (max-width: 480px) and (orientation: portrait){.liveCinema{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}'),'narrow portrait live grid must allow columns to shrink');

const line=server.split('\n').find(l=>l.startsWith("ASSETS['plugin.html'] = "));
const html=JSON.parse(line.slice("ASSETS['plugin.html'] = ".length));
const script=html.split('<script>')[1].split('</script>')[0];
let entryPlatform='tizen',entrySystem=null,validateLinks=0,failSave=false,historyWrites=0,rankFixture=false,rankFail=false,responseOverride=null,recentFixture=false;
let handler, poll, fastPoll, blocked=false,statusOverride=null,searchBulk=false, searchOverride=null, setupFailure=false, mode='xtream', lastQuery, requests=[], refreshState='running', revM='rev-m', holdStatus=false, held=[], actions=[], episodeGeneration=0, viewCalls=0, viewCount=0, recommendFixture=false, deviceCode='TEST', storage={'wv_native_token':'device-token'};
if(process.env.WV_ENTRY_FIRST==='1'){delete storage.wv_native_token;statusOverride={status:200,body:{status:'pending',code:'TEST',mac:'02:00:00:00:00:01',revision:'',pairing_pin:'12345678'}}}
class XHR {
  open(method,url){if(setupFailure){setupFailure=false;throw Error('synthetic network setup failure')}this.url=url;}
  setRequestHeader(){}
  send(body){
    const d=JSON.parse(body);requests.push([this.url,d]);let result;
    this.status=200;
    switch(this.url){
      case '/api/device/register':assert.equal(process.env.WV_ENTRY_FIRST,'1');result={token:'device-token',code:'TEST',mac:'02:00:00:00:00:01'};break;
      case '/api/device/status':if(statusOverride){this.status=statusOverride.status;result=statusOverride.body;break}result={status:blocked?'blocked':'active',catalog_v3:true,catalog_mode:mode,revision:mode==='xtream'?'rev-x':revM,playlist_id:mode==='xtream'?'test-x':'test-m',code:deviceCode,mac:'02:00:00:00:00:01'};break;
      case '/api/device/xtream/categories':result=[{id:'7',name:'Ação'}];break;
      case '/api/device/xtream/page':if(d.order==='recent'&&d.limit===8){const now=Math.floor(Date.now()/1000);result={version:'rev-x',count:recentFixture?4:0,next:null,items:recentFixture?[{kind:'movie',id:'501',category:'7',name:'Filme recente',added_at:now,logo:'https://example.invalid/recent.jpg'},{kind:'movie',id:'502',category:'7',name:'Filme antigo',added_at:now-40*86400},{kind:'movie',id:'503',category:'99',name:'Categoria externa',added_at:now},{kind:'movie',id:'504',category:'7',name:'Sem data'}]:[]};break}result={version:'rev-x',count:1,next:null,items:[{kind:d.kind,category:'7',id:d.kind==='series'?'8':'123',name:d.kind==='series'?'Série teste':'Ação',logo:'https://example.invalid/cover.jpg',token:'private-ref'}]};if(recommendFixture&&d.kind==='movie'){result.items.push({kind:'movie',category:'7',id:'124',name:'Novo filme'},{kind:'movie',category:'99',id:'125',name:'Outra categoria'});result.count=3}break;
      case '/api/device/xtream/search':lastQuery=d.query;if(searchOverride){result=searchOverride;break}if(searchBulk){const offset=d.cursor?d.cursor.offset:0;if(d.cursor)assert.deepEqual(d.cursor,{kind:1,category:0,offset});result={version:'rev-x',items:Array.from({length:60},(_,n)=>({kind:'movie',category:'7',id:String(offset+n+1000),name:'Ação '+(offset+n),category_name:'Filmes'})),next:{kind:1,category:0,offset:offset+60}};break}result={version:'rev-x',items:[{kind:'movie',category:'7',id:'123',name:'Ação',category_name:'Filmes'}],next:null};break;
      case '/api/device/xtream/resolve':result={token:'private-ref',kind:d.kind,category:d.category,id:d.id,logo:'https://example.invalid/resolved-'+d.id+'.jpg'};break;
      case '/api/device/xtream/details':result={plot:'Sinopse real do provedor '+('aventura '.repeat(100))+'{untrusted}',genre:'Ação',duration:'90 min',rating:'8.0',cast:'Elenco teste',backdrop:'https://example.invalid/backdrop.jpg'};break;
      case '/api/device/xtream/episodes':episodeGeneration++;result=[{id:'900',season:'2',episode:'1',name:'Final',token:'episode-'+episodeGeneration+'-900'},...Array.from({length:45},(_,i)=>({id:String(100+i),season:'1',episode:String(i+1),name:'Piloto '+(i+1),token:'episode-'+episodeGeneration+'-'+(100+i)})).reverse()];break;
      case '/api/device/xtream/play':result={url:'https://example.invalid/movie/test/123.mp4',view_ticket:'signed-view-'+requests.length};break;
      case '/api/device/xtream/view':viewCalls++;viewCount++;result={recorded:true};break;
      case '/api/device/xtream/top':if(rankFail===true||rankFail===d.kind){assert.equal(this.timeout,4000);this.ontimeout();return}if(rankFixture){result=Array.from({length:10},(_,j)=>({kind:d.kind,category:'7',id:String(j+1),name:d.kind+' '+(j+1)+(j===9?' {col:msx-red}':''),logo:'https://example.invalid/cover.jpg'}));break}result=viewCount&&d.kind==='movie'?[{kind:'movie',category:'7',id:'123',name:'Ação',views:viewCount}]:[];break;
      case '/api/device/playlists':result=[{id:'test-x',name:'Xtream',ready:true,selected:mode==='xtream'},{id:'test-m',name:'M3U',ready:true,selected:mode==='m3u'}];break;
      case '/api/device/playlists/refresh':result=mode==='xtream'?{state:'ready',mode:'xtream'}:{state:'queued',id:'job-1',playlist:'test-m'};break;
      case '/api/device/playlists/refresh-status':result={state:refreshState,count:refreshState==='running'?12:1};break;
      case '/api/device/playlists/select':mode=d.playlist==='test-m'?'m3u':'xtream';result=[];break;
      case '/api/device/catalog/summary':result={version:revM,groups:[{kind:'movie',category:'Filmes',count:1}]};break;
      case '/api/device/catalog/page':result={version:revM,items:[{kind:'movie',category:'Filmes',seq:1,name:'Ação'}],next:null};break;
      case '/api/device/catalog/play':result={url:'https://example.invalid/movie/m3u/1.mp4'};break;
      default:throw Error(this.url);
    }
    if(responseOverride&&this.url===responseOverride.path){result=responseOverride.body;if(responseOverride.status)this.status=responseOverride.status;}this.responseText=responseOverride&&this.url===responseOverride.path&&typeof responseOverride.raw==='string'?responseOverride.raw:JSON.stringify(result);if(holdStatus&&this.url.endsWith('/status'))held.push(this);else this.onload();
  }
}
vm.runInNewContext(process.env.WV_CINEMA_ONLY==='1'?script.replace('var cinemaOnly=false;','var cinemaOnly=true;'):script,{location:{protocol:'https:',host:'example.invalid'},localStorage:{getItem:k=>storage[k]||null,setItem(k,v){if(failSave&&['wv_native_favorites_v1','wv_native_later_v1'].includes(k))throw Error('synthetic storage failure');if(k==='wv_native_history_v1'||k==='wv_native_recent_v1')historyWrites++;storage[k]=v},removeItem(k){delete storage[k]}},XMLHttpRequest:XHR,TVXPluginTools:{onReady:f=>f()},TVXInteractionPlugin:{setupHandler:h=>handler=h,init(){},executeAction(a){actions.push(a)},requestData(key,cb){assert.equal(key,'info');cb({platform:entryPlatform,system:entrySystem,application:{settings:{validateLinks:validateLinks}}})}},setTimeout,clearTimeout,setInterval:(f,ms)=>{if(ms===3000)fastPoll=f;else poll=f;return 1}});
function call(id){return new Promise(resolve=>handler.handleRequest(id,{},resolve)).then(result=>{
  if(result===null)return result;
  const explicitScreens=['Ativação','Perfis','Configurações','Atualizar lista','Minhas listas','Catálogo M3U','Categorias'];
  if(explicitScreens.some(s=>result.headline==='WhoVision | '+s)||/^WhoVision \| (Filmes|Séries|TV ao vivo) · Catálogo$/.test(result.headline)||/ \| Temporada(?:s| .+)$/.test(result.headline)){
    assert.ok(!result.template&&!result.items,'manual layout must use pages');
    grid(result);
    return {...result,items:result.pages[0].items};
  }
  return result;
});}
// Export real interaction responses from isolated fixture tests, never live accounts.
function visual(name,root,page){
  const dir=process.env.WV_MSX_VISUAL_JSON;
  if(!dir)return;
  fs.mkdirSync(dir,{recursive:true});
  const copy=JSON.parse(JSON.stringify(root));
  delete copy.items;
  copy.pages=[copy.pages[page||0]];
  fs.writeFileSync(require('node:path').join(dir,name+'.json'),JSON.stringify(copy));
}
function action(item){return item.action.split(':interaction:')[1].split('@')[0];}
function grid(data){
  assert.equal(typeof data.compress,'boolean');
  const width=data.compress?16:12,height=data.compress?8:6;
  assert.ok(Array.isArray(data.pages)&&data.pages.length>0);
  for(const page of data.pages){
    const seen=new Set();
    for(const item of page.items){
      const [x,y,w,h]=item.layout.split(',').map(Number);
      assert.ok([x,y,w,h].every(Number.isInteger)&&x>=0&&y>=0&&w>0&&h>0&&x+w<=width&&y+h<=height,item.title+' out of grid');
      for(let a=x;a<x+w;a++)for(let b=y;b<y+h;b++){
        const key=a+','+b;assert.ok(!seen.has(key),'overlap '+key);seen.add(key);
      }
    }
  }
}
(async()=>{
  if(process.env.WV_ENTRY_FIRST==='1'){
    const entry=await call('home');grid(entry);
    assert.equal(storage.wv_native_token,'device-token');
    assert.equal(requests.filter(([u])=>u.endsWith('/register')).length,1);
    assert.ok(entry.items.some(i=>i.id==='wv_cinema_setup'&&i.action==='link:https://example.invalid/tv?from=msx'));
    assert.ok(entry.items.some(i=>i.id==='wv_activation_mac_value'));
    assert.equal(entry.action,undefined);
    const reopened=await call('home');grid(reopened);
    assert.equal(requests.filter(([u])=>u.endsWith('/register')).length,1);
    assert.equal(storage.wv_native_token,'device-token');
    console.log('WV_MSX_FIRST_CONNECTION_AND_REGISTRATION_REUSE PASS');
    return;
  }
  if(process.env.WV_CINEMA_ONLY==='1'){
    {
    entryPlatform='uwp';
    const nativeBefore=storage.wv_native_token;
    const win=await call('home');grid(win);assert.equal(win.headline,'WhoVision');assert.ok(!JSON.stringify(win).includes('link:'));
    const settings=await call('settings');grid(settings);assert.ok(!JSON.stringify(settings).includes('link:'));
    statusOverride={status:200,body:{status:'pending',code:'ABCDEF1234',mac:'02:00:00:00:00:01',revision:'',pairing_pin:'123456'}};
    const pending=await call('home');grid(pending);assert.equal(pending.headline,'WhoVision | Ativação');assert.ok(pending.items.some(i=>i.title==='MAC: 02:00:00:00:00:01'));assert.ok(!JSON.stringify(pending).includes('/activation/qr/'));assert.ok(pending.items.some(i=>i.title==='Código de vínculo: 123456'));
    statusOverride={status:200,body:{status:'active',code:'ABCDEF1234',mac:'02:00:00:00:00:01',revision:'rev-x',catalog_ready:false}};
    const waitingWindows=await call('home');grid(waitingWindows);assert.ok(waitingWindows.items.some(i=>i.title==='Carregando catálogo'));
    assert.ok(pending.items.some(i=>i.title==='Informe o MAC e o código ao administrador.'));
    assert.ok(waitingWindows.items.some(i=>i.title==='A Home abrirá automaticamente quando a lista estiver pronta.'));
    for(const screen of [pending,waitingWindows]){
      assert.equal(screen.background,'https://example.invalid/msx/cinema-bg.png');
      assert.equal(screen.items.filter(i=>i.focus===true).length,1);
      assert.equal(action(screen.items.find(i=>i.id==='wv_activation_check')),'home');
      assert.ok(!JSON.stringify(screen).includes('link:'));
      assert.ok(!JSON.stringify(screen).includes('/activation/qr/'));
    }
    visual('windows-native-activation',pending);
    visual('windows-native-waiting',waitingWindows);
    handler.ready();
    const beforeWindowsPoll=actions.length;
    statusOverride=null;
    fastPoll();
    assert.ok(actions.slice(beforeWindowsPoll).some(a=>a.includes(':interaction:home')));
    const activated=await call('home');grid(activated);assert.equal(activated.headline,'WhoVision');assert.equal(storage.wv_native_token,nativeBefore);
    for(const label of ['Início','TV ao vivo','Filmes','Séries','Futebol'])assert.ok(activated.pages[0].items.some(i=>i.title===label),label);
    visual('windows-native-home',activated);
    const nativeMovieDetails=await call(action(activated.pages[0].items.find(i=>i.title==='Detalhes')));grid(nativeMovieDetails);
    const nativePlayAction=action(nativeMovieDetails.pages[0].items.find(i=>i.title==='Assistir'));
    const nativePlayCount=requests.filter(([u])=>u.endsWith('/play')).length;
    const nativeNotice=await call(nativePlayAction);assert.equal(nativeNotice.headline,'WhoVision | Cinema');
    assert.ok(nativeNotice.items.some(i=>i.title==='Voltar ao catálogo'));assert.equal(action(nativeNotice.items.find(i=>i.title==='Início')),'home');
    assert.ok(!JSON.stringify(nativeNotice).includes('video:'));assert.ok(!JSON.stringify(nativeNotice).includes('link:'));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,nativePlayCount);
    const nativeReturn=await call('home');grid(nativeReturn);assert.equal(nativeReturn.headline,'WhoVision');assert.equal(storage.wv_native_token,nativeBefore);

    statusOverride={status:503,body:{error:'offline'}};
    const offlineWindows=await call('home');grid(offlineWindows);assert.equal(offlineWindows.headline,'WhoVision | Conexão');assert.ok(offlineWindows.pages[0].items.some(i=>i.title==='Falha de conexão' ));assert.equal(storage.wv_native_token,nativeBefore);
    statusOverride={status:200,body:{status:'blocked',code:'TEST',revision:''}};
    const blockedWindows=await call('home');assert.ok(blockedWindows.items.some(i=>i.title==='Acesso bloqueado'));assert.ok(!JSON.stringify(blockedWindows).includes('link:'));
    statusOverride={status:200,body:{status:'expired',code:'TEST',mac:'02:00:00:00:00:01',revision:'',catalog_ready:false}};
    const expiredWindows=await call('home');grid(expiredWindows);assert.ok(expiredWindows.items.some(i=>i.title==='Licença vencida'));assert.ok(!JSON.stringify(expiredWindows).includes('link:'));assert.ok(!JSON.stringify(expiredWindows).includes('/activation/qr/'));assert.equal(storage.wv_native_token,nativeBefore);
    statusOverride=null;
    const recoveredWindows=await call('home');grid(recoveredWindows);assert.equal(recoveredWindows.headline,'WhoVision');assert.equal(storage.wv_native_token,nativeBefore);
    assert.ok(!requests.some(([url])=>url.endsWith('/register')));
    for(const [platform,system] of [['Windows',null],['win32',null],['windows-uwp',null],['web',{deviceFamily:'Windows.Desktop'}],['unknown',{deviceFamily:'Windows.Xbox'}]]){entryPlatform=platform;entrySystem=system;const screen=await call('home');grid(screen);assert.equal(screen.headline,'WhoVision');assert.ok(!JSON.stringify(screen).includes('link:'));}
    }
    entrySystem=null;
    entryPlatform=null;const retainedWindows=await call('home');grid(retainedWindows);assert.equal(retainedWindows.headline,'WhoVision');assert.ok(!JSON.stringify(retainedWindows).includes('link:'));
    entryPlatform='tizen';await call('home');
    console.log('WV_MSX_WINDOWS_HOST_ALIASES_AND_NATIVE_EXIT PASS');
    for(const missing of [null,undefined,'','  ','unknown','undefined','null',42,'web','browser','ios','ipados']){entryPlatform=missing;const screen=await call('home');grid(screen);assert.equal(screen.headline,'WhoVision');assert.equal(screen.action,undefined);assert.ok(!JSON.stringify(screen).includes('link:'));assert.ok(!JSON.stringify(screen).includes('validate_links'));assert.ok(screen.pages[0].items.some(i=>i.title==='Início'));}
    for(const platform of ['web','browser','ios','ipados']){
      entryPlatform=platform;
      statusOverride={status:200,body:{status:'pending',code:'TEST',mac:'02:00:00:00:00:01',revision:'',pairing_pin:'123456'}};
      const activation=await call('home');grid(activation);assert.equal(activation.headline,'WhoVision | Ativação');assert.ok(activation.items.some(i=>i.title==='MAC: 02:00:00:00:00:01'));assert.ok(activation.items.some(i=>i.title==='Código de vínculo: 123456'));assert.ok(!JSON.stringify(activation).includes('link:'));assert.ok(!JSON.stringify(activation).includes('/activation/qr/'));
      statusOverride=null;const ready=await call('home');grid(ready);assert.equal(ready.headline,'WhoVision');assert.equal(storage.wv_native_token,'device-token');
    }
    entryPlatform='unknown';
    statusOverride={status:200,body:{status:'pending',code:'TEST',mac:'02:00:00:00:00:01',revision:'',pairing_pin:'123456'}};
    const unknownPending=await call('home');grid(unknownPending);assert.equal(unknownPending.headline,'WhoVision | Ativação');assert.ok(unknownPending.items.some(i=>i.title==='Código de vínculo: 123456'));assert.ok(!JSON.stringify(unknownPending).includes('link:'));assert.ok(!JSON.stringify(unknownPending).includes('/activation/qr/'));
    statusOverride=null;
    const unknownReady=await call('home');grid(unknownReady);assert.equal(unknownReady.headline,'WhoVision');assert.equal(storage.wv_native_token,'device-token');
    console.log('WV_MSX_UNKNOWN_PLATFORM_NO_EXTERNAL_LINK PASS');
    entryPlatform='tizen';validateLinks=0;statusOverride=null;await call('home');
    const before=requests.length;
    for(const id of ['home','settings','cinemaselection','xmoviep0','xp123','profiles']){
      const screen=await call(id);grid(screen);
      const controls=screen.items.filter(i=>i.action);
      assert.equal(controls.length,2);
      assert.equal(controls[1].id,'wv_cinema_exit');
      assert.equal(controls[1].action,'exit');
      assert.equal(controls[0].title,'Entrar');
      assert.equal(controls[0].focus,true);
      assert.equal(controls[0].action,'link:https://example.invalid/tv?from=msx');
      assert.equal(screen.action,controls[0].action);
      assert.equal(screen.background,'https://example.invalid/msx/cinema-bg.png');
      visual('cinema-entry-active',screen);
      assert.ok(!screen.items.some(i=>String(i.title).includes('experimental')));
    }
    assert.ok(requests.slice(before).every(([url])=>url==='/api/device/status'));
    // A previous approval is not proof of the current host setting.
    for(const priorApproval of [false,true]){
      if(priorApproval)storage.wv_direct_launch_approved_v1='1';else delete storage.wv_direct_launch_approved_v1;
      for(const invalidSetting of [null,undefined,2,'0','1',{},'unknown']){
        validateLinks=invalidSetting;const screen=await call('home');grid(screen);
        assert.equal(screen.headline,'WhoVision | Verificar abertura');assert.equal(screen.action,undefined);assert.equal(screen.restore,true);
        assert.ok(!JSON.stringify(screen).includes('validate_links:0'));
        const retry=screen.pages[0].items.find(i=>i.id==='wv_entry_retry');
        assert.equal(action(retry),'home');
        assert.equal(screen.pages[0].items.find(i=>i.id==='wv_cinema_enter').action,'link:https://example.invalid/tv?from=msx');
        assert.equal(screen.pages[0].items.filter(i=>i.focus===true).length,1);
      }
    }
    delete storage.wv_direct_launch_approved_v1;
    console.log('WV_MSX_UNKNOWN_LINK_VALIDATION_NO_AUTOLAUNCH PASS');
    validateLinks=1;
    const consent=await call('home');grid(consent);
    const ci=consent.pages[0].items;
    assert.equal(consent.action,undefined);assert.equal(consent.restore,true);
    assert.ok(ci.every(i=>[i.headline,i.title,i.text].filter(Boolean).length===1));
    assert.equal(ci.find(i=>i.id==='wv_cinema_enter').action,'link:https://example.invalid/tv?from=msx');
    assert.ok(ci.find(i=>i.id==='wv_direct_launch').action.includes('silent:settings:validate_links:0'));
    assert.ok(ci.find(i=>i.id==='wv_entry_description').text.includes('todo o MSX'));
    assert.ok(ci.find(i=>i.id==='wv_entry_risk').text.includes('Links incompatíveis podem travar o MSX'));
    assert.ok(ci.find(i=>i.id==='wv_entry_reenable').text.includes('Reative a validação nas configurações do MSX'));
    assert.equal(ci.filter(i=>i.focus===true).length,1);visual('cinema-entry-consent',consent);
    validateLinks=0;storage.wv_cinema_unconfirmed_return_v1=String(Date.now());
    const exit=await call('home');grid(exit);const ei=exit.pages[0].items;
    assert.equal(exit.headline,'Deseja sair?');assert.equal(exit.action,undefined);assert.equal(exit.restore,true);
    assert.ok(ei.every(i=>[i.headline,i.title,i.text].filter(Boolean).length===1));
    assert.equal(ei.find(i=>i.id==='wv_cinema_enter').title,'Não, continuar');assert.equal(ei.find(i=>i.id==='wv_cinema_enter').action,'link:https://example.invalid/tv?from=msx');
    assert.equal(ei.find(i=>i.id==='wv_cinema_exit').title,'Sim, sair');assert.equal(ei.find(i=>i.id==='wv_cinema_exit').action,'exit');visual('cinema-entry-exit',exit);
    storage.wv_cinema_confirmed_exit_v1=String(Date.now());const closed=await call('home');assert.equal(closed.action,'system:tvx:exit');assert.equal(closed.restore,false);
    console.log('WV_MSX_ENTRY_CONSENT_AND_EXIT_LAYOUT PASS');
    statusOverride={status:200,body:{status:'pending',code:'TEST',mac:'02:00:00:00:00:01',revision:'',pairing_pin:'123456'}};
    const pending=await call('home');pending.items=pending.pages[0].items;
    assert.ok(pending.items.some(i=>i.title==='Ativar por MAC'));
    grid(pending);
    assert.equal(pending.items.find(i=>i.id==='wv_cinema_setup').action,'link:https://example.invalid/tv?from=msx');
    assert.ok(!pending.items.some(i=>i.title==='123456'));
    assert.ok(pending.items.some(i=>i.title==='02:00:00:00:00:01'));
    assert.equal(pending.items.filter(i=>i.focus===true).length,1);
    assert.equal(pending.items.find(i=>i.id==='wv_activation_mac_label').title,'Endereço MAC');
    assert.equal(pending.items.find(i=>i.id==='wv_activation_mac_value').layout,'4,4,8,1');
    assert.equal(pending.items.filter(i=>i.action).length,2);
    assert.ok(pending.items.every(i=>[i.headline,i.title,i.text].filter(Boolean).length===1));
    assert.equal(action(pending.items.find(i=>i.id==='wv_activation_mac')),'activate');
    assert.equal(pending.action,undefined);
    visual('cinema-entry-pending',pending);
    assert.ok(!pending.items.some(i=>String(i.action).startsWith('video:')));
    const mac=await call('activate');
    assert.ok(mac.items.some(i=>i.title==='123456'));grid(mac);
    assert.ok(mac.items.every(i=>[i.headline,i.title,i.text].filter(Boolean).length===1));
    assert.equal(mac.items.filter(i=>i.focus===true).length,1);
    assert.equal(action(mac.items.find(i=>i.id==='wv_activation_check')),'home');
    visual('cinema-entry-mac',mac);
    console.log('WV_MSX_ACTIVATION_SINGLE_FIELD_LAYOUT PASS');
    statusOverride={status:200,body:{status:'blocked',code:'TEST',revision:''}};
    const denied=await call('xp123');
    assert.ok(denied.items.some(i=>i.title==='Acesso bloqueado'));
    assert.ok(!denied.items.some(i=>String(i.action).startsWith('link:')));
    assert.equal(denied.action,undefined);
    // Same-device catalog changes must not reopen Cinema entry in background.
    entryPlatform='tizen';validateLinks=0;statusOverride=null;
    await call('home');handler.ready();
    const pollBefore=actions.length;
    const activeStatus={status:'active',catalog_v3:true,catalog_mode:'xtream',revision:'rev-x',playlist_id:'test-x',code:'TEST'};
    for(const body of [{...activeStatus,revision:'rev-next'},{...activeStatus,revision:'rev-next',playlist_id:'alternate-x'},activeStatus]){
      statusOverride={status:200,body};poll();assert.equal(actions.length,pollBefore);
    }
    statusOverride={status:503,body:{error:'temporary failure'}};poll();assert.equal(actions.length,pollBefore);
    statusOverride={status:200,body:activeStatus};poll();assert.equal(actions.length,pollBefore);
    statusOverride={status:200,body:{...activeStatus,code:'NEW-DEVICE'}};poll();assert.equal(actions.length,pollBefore+1);
    assert.ok(actions[actions.length-1].includes('interaction:home@'));
    statusOverride={status:200,body:{...activeStatus,code:'NEW-DEVICE',status:'blocked'}};poll();assert.equal(actions.length,pollBefore+2);
    statusOverride={status:200,body:{...activeStatus,code:'NEW-DEVICE'}};poll();assert.equal(actions.length,pollBefore+3);
    statusOverride={status:403,body:{error:'denied'}};poll();assert.equal(actions.length,pollBefore+4);
    console.log('WV_CINEMA_POLL_NO_CATALOG_RELAUNCH PASS');
    // Panel activation and catalog publication are independent. While the
    // web view owns this device, the native plugin must not reopen it.
    const pendingStatus={status:'pending',code:'TEST',revision:'',catalog_ready:false};
    const waitingStatus={status:'active',code:'TEST',revision:'empty',catalog_ready:false};
    const readyStatus={...activeStatus,catalog_ready:true};
    statusOverride={status:200,body:pendingStatus};await call('home');
    storage.wv_entry_web_alive_v1=JSON.stringify({code:'TEST',at:Date.now()});
    const ownedBefore=actions.length;
    statusOverride={status:200,body:waitingStatus};fastPoll();assert.equal(actions.length,ownedBefore);
    const waitScreen=await call('home');grid(waitScreen);
    assert.equal(waitScreen.action,undefined);assert.ok(waitScreen.items.some(i=>i.id==='wv_wait_status'));
    statusOverride={status:200,body:readyStatus};fastPoll();assert.equal(actions.length,ownedBefore);
    poll();assert.equal(actions.length,ownedBefore);
    // Without a current web owner, the native waiting screen may refresh once.
    statusOverride={status:200,body:pendingStatus};await call('home');
    storage.wv_entry_web_alive_v1=JSON.stringify({code:'TEST',at:Date.now()-20000});
    const nativeBeforeReady=actions.length;
    statusOverride={status:200,body:waitingStatus};fastPoll();assert.equal(actions.length,nativeBeforeReady+1);
    statusOverride={status:200,body:readyStatus};fastPoll();assert.equal(actions.length,nativeBeforeReady+2);
    poll();assert.equal(actions.length,nativeBeforeReady+2);
    delete storage.wv_entry_web_alive_v1;
    assert.equal(storage.wv_native_token,'device-token');
    console.log('WV_NATIVE_PANEL_SYNC_NO_DUPLICATE_ENTRY PASS');
    // Real-shaped device: MSX stays QR-free throughout activation and renewal.
    const qrCode='A1B2C3D4E5',fixtureMac='02:00:00:00:00:01';
    const noQr=view=>{assert.ok(!JSON.stringify(view).includes('/activation/qr/'));assert.ok(!(view.items||view.pages.flatMap(p=>p.items)).some(i=>i.id==='wv_native_activation_qr'));assert.ok(!JSON.stringify(view).includes('Escaneie'));};
    for(const body of [{...pendingStatus,code:qrCode,mac:fixtureMac,pairing_pin:'12345678'},{...waitingStatus,code:qrCode,mac:fixtureMac}]){
      statusOverride={status:200,body};
      const view=await call('home');grid(view);noQr(view);
      assert.equal(view.action,undefined);
      assert.equal(view.items.filter(i=>i.focus===true).length,1);
      if(body.status==='pending')assert.ok(view.items.some(i=>i.title===fixtureMac));
      else assert.ok(view.items.some(i=>i.id==='wv_wait_status'));
      visual(body.status==='pending'?'cinema-entry-no-qr-pending':'cinema-entry-no-qr-waiting',view);
    }
    statusOverride={status:200,body:{...readyStatus,code:qrCode,mac:fixtureMac}};
    const readyView=await call('home');noQr(readyView);
    console.log('WV_NATIVE_ENTRY_WITHOUT_QR PASS');
    // Expired access stays locked and offers renewal by MAC.
    statusOverride={status:200,body:{status:'expired',code:qrCode,mac:fixtureMac,revision:'',catalog_ready:false}};
    const renewal=await call('home');grid(renewal);noQr(renewal);
    assert.ok(renewal.items.some(i=>i.title==='Licença vencida'));
    assert.ok(renewal.items.some(i=>i.title===fixtureMac));
    assert.ok(renewal.items.some(i=>i.id==='wv_activation_check'&&i.focus===true));
    assert.ok(!renewal.items.some(i=>String(i.action).startsWith('link:')));
    visual('cinema-entry-no-qr-renewal',renewal);
    const renewalBefore=actions.length;
    statusOverride={status:200,body:{...readyStatus,code:qrCode}};
    fastPoll();assert.equal(actions.length,renewalBefore+1);
    poll();assert.equal(actions.length,renewalBefore+1);
    assert.equal(storage.wv_native_token,'device-token');
    console.log('WV_NATIVE_EXPIRED_RENEWAL_FAST_POLL PASS');
    console.log('WV_CINEMA_ONLY_NATIVE PASS');
    return;
  }
  let home=await call('home');grid(home);const homeItems=home.pages[0].items;visual('home-empty-ranking',home);
  const named=(items,title)=>items.find(i=>i.title===title);
  assert.equal(home.compress,true);assert.equal(home.type,'list');assert.deepEqual(Array.from(homeItems.filter(i=>i.focus===true),i=>i.title),['Início']);assert.equal(homeItems[0].type,'default');assert.equal(homeItems[0].title,'Início');assert.equal(homeItems[0].layout,'0,0,2,1');assert.equal(home.headline,'WhoVision');assert.ok(!homeItems.some(i=>i.headline==='WhoVision'));
  for(const label of ['Início','TV ao vivo','Filmes','Séries','Futebol'])assert.ok(named(homeItems,label),label);
  for(const [id,route,icon,x,size] of [['wv_nav_search','search','search',13,'small'],['wv_nav_settings','settings','settings',14,'small'],['wv_nav_profile','profiles','person',15,'medium']]){
    const item=homeItems.find(i=>i.id===id);assert.ok(item,id);assert.equal(item.layout,x+',0,1,1');assert.equal(item.icon,icon);assert.equal(item.iconSize,size);assert.equal(item.round,false);assert.equal(item.title,undefined);assert.equal(action(item),route);
  }
  assert.ok(named(homeItems,'Top 10 filmes'));assert.ok(home.pages.some(p=>p.items.some(i=>i.title==='Vistos por último')));
  assert.ok(homeItems.filter(i=>i.type!=='space').every(i=>i.action.startsWith('content:request:interaction:')&&!i.action.includes('device-token')));
  assert.equal(requests.filter(([url])=>url.endsWith('/xtream/top')).length,2);assert.deepEqual(requests.filter(([url])=>url.includes('/xtream/')).map(([url])=>url),['/api/device/xtream/top','/api/device/xtream/top','/api/device/xtream/categories','/api/device/xtream/page','/api/device/xtream/page','/api/device/xtream/details']);assert.ok(homeItems.some(i=>i.id==='wv_hero_info'&&i.title==='Ação'));assert.equal(homeItems.filter(i=>i.headline==='Ainda sem ranking').length,2);assert.equal(requests.find(([url])=>url.endsWith('/xtream/page'))[1].limit,8);
  rankFixture=true;const rankedHome=await call('home');grid(rankedHome);visual('home-ranked',rankedHome);visual('top-filmes',rankedHome,1);assert.equal(rankedHome.compress,true);assert.equal(rankedHome.pages.length,4);assert.equal(rankedHome.transparent,0);assert.ok(!JSON.stringify(rankedHome).includes('{col:msx-red}'));assert.equal(rankedHome.pages[0].background,'https://example.invalid/backdrop.jpg');const hero=rankedHome.pages[0].items.find(i=>i.id==='wv_hero_info');assert.equal(hero.type,'space');assert.ok(!hero.text&&!hero.headline);assert.equal(hero.layout,'0,1,11,1');const heroSynopsis=rankedHome.pages[0].items.find(i=>i.id==='wv_hero_synopsis');assert.equal(heroSynopsis.layout,'0,2,11,1');assert.ok(heroSynopsis.text.includes('Sinopse real do provedor'));assert.ok(!heroSynopsis.title);assert.equal(heroSynopsis.truncation,'text');assert.equal(rankedHome.pages[0].items.find(i=>i.id==='wv_nav_profile').layout,'15,0,1,1');assert.equal(rankedHome.pages[0].items.find(i=>i.id==='wv_nav_search').layout,'13,0,1,1');assert.equal(rankedHome.pages[0].items.find(i=>i.id==='wv_hero_favorite').layout,'3,3,3,1');assert.ok(rankedHome.pages[0].items.filter(i=>i.type==='separate').every(i=>i.imagePreload===true));assert.equal(rankedHome.background,'https://example.invalid/msx/cinema-bg.png');assert.ok(named(rankedHome.pages[0].items,'▶ Assistir'));assert.ok(named(rankedHome.pages[0].items,'Detalhes'));assert.equal(rankedHome.pages[0].items.filter(i=>i.type==='separate').length,8);assert.ok(rankedHome.pages[0].items.filter(i=>i.type==='separate').every(i=>i.image&&i.imageFiller==='fit'&&i.imageOverlay===0&&i.layout.endsWith(',2,3')));for(const kind of ['movie','series']){const rows=rankedHome.pages.flatMap(p=>p.items).filter(i=>i.badge&&i.title.startsWith(kind+' '));assert.equal(rows.length,10);assert.deepEqual(Array.from(rows,i=>i.badge),Array.from({length:10},(_,i)=>String(i+1)))}const firstHero=rankedHome.pages[0].items.find(i=>i.id==='wv_hero_info');assert.equal(firstHero.title,'movie 1');const beforeNext=requests.length;const nextHero=await call(action(named(rankedHome.pages[0].items,'›')));assert.deepEqual(requests.slice(beforeNext).filter(([u])=>u.includes('/xtream/')).map(([u])=>u),['/api/device/xtream/details']);grid(nextHero);assert.equal(nextHero.pages[0].items.find(i=>i.id==='wv_hero_info').title,'movie 2');assert.deepEqual(Array.from(nextHero.pages[0].items.filter(i=>i.focus===true),i=>i.id),['wv_hero_next']);assert.ok(nextHero.pages[0].items.find(i=>i.id==='wv_hero_synopsis').text.includes('2/10'));const beforePrevious=requests.length;const previousHero=await call(action(named(nextHero.pages[0].items,'‹')));assert.equal(requests.slice(beforePrevious).filter(([u])=>u.includes('/xtream/')).length,0);grid(previousHero);assert.equal(previousHero.pages[0].items.find(i=>i.id==='wv_hero_info').title,'movie 1');const autoStart=await call('heroauto');grid(autoStart);assert.equal(autoStart.pages.length,1);const autoBanner=autoStart.pages[0].items.find(i=>i.id==='wv_auto_banner');assert.equal(autoBanner.title,'movie 1');assert.equal(autoBanner.live.type,'airtime');assert.equal(autoBanner.live.duration,12000);assert.ok(autoBanner.live.over.action.includes('interaction:hero'));const autoNext=await call(action({action:autoBanner.live.over.action}));grid(autoNext);assert.equal(autoNext.pages[0].items.find(i=>i.id==='wv_auto_banner').title,'movie 2');assert.ok(named(rankedHome.pages[0].items,'▶ Auto destaques'));assert.equal(autoBanner.progress,-1);const autoPrev=await call(action(named(autoNext.pages[0].items,'‹ Anterior')));grid(autoPrev);assert.equal(autoPrev.pages[0].items.find(i=>i.id==='wv_auto_banner').title,'movie 1');const manualNext=await call(action(named(autoPrev.pages[0].items,'Próximo ›')));grid(manualNext);assert.equal(manualNext.pages[0].items.find(i=>i.id==='wv_auto_banner').title,'movie 2');const autoExit=await call(action(named(manualNext.pages[0].items,'Voltar à navegação')));grid(autoExit);assert.ok(!autoExit.pages.some(p=>p.items.some(i=>i.live&&i.live.type==='airtime')));assert.equal(autoExit.pages[0].items.find(i=>i.id==='wv_hero_info').title,'movie 2');const countAfterExit=requests.length;assert.equal(await call(action({action:autoBanner.live.over.action})),null);assert.equal(requests.length,countAfterExit);rankFixture=false;rankFail=true;const unavailable=await call('home');assert.equal(unavailable.pages[0].items.filter(i=>i.headline==='Ranking indisponível').length,2);assert.ok(named(unavailable.pages[0].items,'TV ao vivo'));assert.equal(unavailable.pages[0].items.find(i=>i.id==='wv_hero_info').title,'Ação');assert.ok(named(unavailable.pages[0].items,'▶ Assistir'));grid(unavailable);rankFail=false;
  rankFixture=true;rankFail='series';const partial=await call('home');grid(partial);assert.ok(partial.pages[0].items.some(i=>i.headline==='Ranking indisponível'));const beforePartial=requests.length;const partialNext=await call(action(named(partial.pages[0].items,'›')));grid(partialNext);assert.equal(partialNext.pages[0].items.find(i=>i.id==='wv_hero_info').title,'movie 2');assert.equal(requests.slice(beforePartial).filter(([u])=>u.endsWith('/xtream/top')).length,0);assert.ok(partialNext.pages[0].items.some(i=>i.headline==='Ranking indisponível'));rankFixture=false;rankFail=false;
  responseOverride={path:'/api/device/xtream/top',body:[{kind:'movie',category:'7',id:'123',name:'Ação',logo:'https://example.invalid/cover.jpg'},{kind:'movie',category:'7',id:'123',name:'Duplicado'},{kind:'series',category:'7',id:'8',name:'Série teste'}]};const mixed=await call('home');grid(mixed);const ranked=mixed.pages.flatMap(p=>p.items).filter(i=>i.badge);assert.equal(ranked.length,2);assert.ok(!ranked.some(i=>i.title==='Duplicado'));responseOverride=null;
  recentFixture=true;const recentHome=await call('home');grid(recentHome);visual('home-recent',recentHome);const recentItems=recentHome.pages[0].items;assert.ok(recentItems.some(i=>i.headline==='Adicionados recentemente'));assert.ok(recentItems.some(i=>i.title==='Filme recente'&&i.type==='separate'));assert.ok(!recentItems.some(i=>['Filme antigo','Categoria externa','Sem data'].includes(i.title)));assert.ok(named(recentItems,'Top 10 filmes'));assert.ok(named(recentItems,'Top 10 séries'));assert.equal(recentItems.find(i=>i.id==='wv_hero_info').title,'Filme recente');recentFixture=false;
  for(const label of ['Favoritos','Minhas listas','Configurações','Assistir mais tarde','Vistos por último'])assert.ok(home.pages.some(p=>named(p.items,label)),label);
  const footballEmpty=await call(action(named(homeItems,'Futebol')));assert.ok(footballEmpty.items.some(i=>i.title.includes('Nenhuma categoria')));
  responseOverride={path:'/api/device/xtream/categories',body:[{id:'7',name:'Futebol ao vivo'},{id:'8',name:'Filmes'},{id:'9',name:'Esportes HD'}]};const football=await call('football0');assert.equal(action(named(football.items,'Futebol ao vivo')),'xclivec7p0');assert.equal(action(named(football.items,'Esportes HD')),'xclivec9p0');assert.ok(!named(football.items,'Filmes'));responseOverride=null;
  const banner=named(homeItems,'Detalhes');assert.ok(action(banner).startsWith('xd'));const bannerDetails=await call(action(banner));grid(bannerDetails);assert.ok(bannerDetails.pages[0].items.some(i=>i.title==='Assistir'));assert.equal(action(bannerDetails.pages[0].items.find(i=>i.title==='Voltar')),'home');
  assert.ok((await call(action(named(homeItems,'TV ao vivo')))).items.some(i=>i.title==='Ação'));
  const liveCats=await call('xlivep0'),livePage=await call(action(liveCats.items[1]));assert.equal(livePage.pages[0].items.find(i=>i.title==='Ação').layout,'0,1,4,1');const liveTile=livePage.items.find(i=>i.title==='Ação');assert.equal(liveTile.imageWidth,1);assert.equal(liveTile.imageFiller,'fit');assert.equal(liveTile.imageOverlay,0);const livePlay=await call(action(liveTile));assert.equal(livePlay.template.layout,'0,0,4,1');assert.ok(livePlay.items[0].action.startsWith('video:https://'));
  assert.ok((await call(action(named(homeItems,'Filmes')))).items.some(i=>i.title==='Ação'));
  assert.ok((await call(action(named(homeItems,'Séries')))).items.some(i=>i.title==='Ação'));
  assert.ok((await call('topmovie')).items.some(i=>i.title.includes('Ainda não há reproduções')));
  // Invalid provider fields and stale revisions fail closed and leave navigation available.
  responseOverride={path:'/api/device/xtream/categories',body:[{id:'7@invalid',name:'Inválida'}]};assert.ok((await call('xlivep0')).headline.includes('Conexão'));responseOverride=null;
  responseOverride={path:'/api/device/xtream/categories',body:Array.from({length:25},(_,n)=>({id:String(n+1),name:'Categoria '+(n+1)})).concat([{id:'1',name:'Duplicada'}])};
  const categoryFirst=await call('xmoviep0');grid(categoryFirst);visual('categories',categoryFirst);assert.equal(categoryFirst.items.filter(i=>/^Categoria \d+$/.test(i.title||'')).length,12);assert.equal(categoryFirst.items[1].focus,true);assert.equal(categoryFirst.items[1].layout,'0,1,8,1');assert.equal(categoryFirst.items[2].layout,'8,1,8,1');assert.ok(categoryFirst.items.some(i=>i.title==='1 / 3 · 25 categorias'));
  const categorySecond=await call(action(named(categoryFirst.items,'Próxima página')));grid(categorySecond);assert.equal(categorySecond.items[1].title,'Categoria 13');assert.ok(categorySecond.items.some(i=>i.title==='2 / 3 · 25 categorias'));
  const selectedCategory=categorySecond.items.find(i=>i.title==='Categoria 18');
  const selectedGrid=await call(action(selectedCategory));grid(selectedGrid);
  const returnCategory=action(named(selectedGrid.pages[0].items,'Categorias'));assert.ok(returnCategory.startsWith('catback'));
  const restoredCategory=await call(returnCategory);grid(restoredCategory);
  assert.ok(restoredCategory.items.some(i=>i.title==='2 / 3 · 25 categorias'));assert.deepEqual(Array.from(restoredCategory.items.filter(i=>i.focus===true),i=>i.title),['Categoria 18']);
  const originalDevice=deviceCode;deviceCode='CATEGORY-OTHER';const wrongDeviceCategory=await call(returnCategory);assert.ok(wrongDeviceCategory.items.some(i=>i.title.includes('expirou')));deviceCode=originalDevice;
  const categoryThird=await call(action(named(categorySecond.items,'Próxima página')));grid(categoryThird);assert.equal(categoryThird.items[1].title,'Categoria 25');assert.ok(!named(categoryThird.items,'Próxima página'));assert.ok(!named(categoryThird.items,'Duplicada'));assert.equal(action(named(categoryThird.items,'Anterior')),'xmoviep1');assert.ok(named(categoryThird.items,'Pesquisar'));assert.ok(named(categoryThird.items,'Minhas listas'));
  responseOverride={path:'/api/device/xtream/categories',body:[]};const emptyCategories=await call('xseriesp0');grid(emptyCategories);assert.ok(named(emptyCategories.items,'Nenhuma categoria disponível'));assert.equal(emptyCategories.items[0].focus,true);responseOverride=null;
  const validCats=await call('xmoviep0'),moviePath=action(validCats.items[1]);
  responseOverride={path:'/api/device/xtream/page',body:{version:'old',count:1,next:null,items:[{kind:'movie',id:'123',category:'7',name:'Antigo'}]}};assert.ok((await call(moviePath)).headline.includes('Conexão'));responseOverride=null;
  // Retry a temporarily unavailable category/page without losing its route.
  responseOverride={path:'/api/device/xtream/categories',status:503,raw:''};
  const categoryBusy=await call('xmoviep1'),categoryRetry=action(named(categoryBusy.items,'Tentar novamente'));
  assert.ok(categoryRetry.startsWith('catretry'));
  responseOverride={path:'/api/device/xtream/categories',body:Array.from({length:25},(_,n)=>({id:String(n+1),name:'Categoria '+(n+1)}))};
  const categoryRecovered=await call(categoryRetry);grid(categoryRecovered);
  assert.ok(named(categoryRecovered.items,'Categoria 13'));
  responseOverride={path:'/api/device/xtream/page',status:503,raw:''};
  const pageBusy=await call('xcmoviec7p60oaz'),pageRetry=action(named(pageBusy.items,'Tentar novamente'));
  assert.ok(pageRetry.startsWith('gridback'));
  responseOverride=null;
  statusOverride={status:503,body:{error:'offline'}};
  const syncBusy=await call(pageRetry);assert.equal(action(named(syncBusy.items,'Tentar novamente')),pageRetry);
  statusOverride=null;
  const pageRecovered=await call(pageRetry);grid(pageRecovered);
  const recoveredRequest=requests.filter(([u])=>u.endsWith('/xtream/page')).at(-1)[1];
  assert.equal(recoveredRequest.after,60);assert.equal(recoveredRequest.order,'az');
  deviceCode='RETRY-OTHER';const rejectedRetry=await call(pageRetry);assert.ok(rejectedRetry.items.some(i=>i.title.includes('expirou')));deviceCode='TEST';
  responseOverride={path:'/api/device/xtream/page',status:403,raw:''};
  const forbiddenPage=await call(moviePath);assert.ok(!named(forbiddenPage.items,'Tentar novamente'));responseOverride=null;
  // Unsafe artwork does not remove the content or its playback action.
  const artUrls=['https://example.invalid/cover.jpg','https://example.invalid/{col:msx-red}.jpg','https://user@example.invalid/cover.jpg','https://example.invalid/a b.jpg','http://example.invalid/cover.jpg','https://example.invalid/'+ 'x'.repeat(2050),''];
  responseOverride={path:'/api/device/xtream/page',body:{version:'rev-x',count:artUrls.length,next:null,items:artUrls.map((logo,n)=>({kind:'movie',category:'7',id:String(700+n),name:'Arte '+n,logo}))}};
  const artGrid=await call(moviePath);grid(artGrid);
  const artCards=artGrid.pages.flatMap(p=>p.items).filter(i=>/^Arte [0-9]+$/.test(i.title||''));
  assert.equal(artCards.length,artUrls.length);assert.equal(artCards[0].image,artUrls[0]);assert.ok(artCards.slice(1).every(i=>!i.image&&i.action));
  for(const kind of ['movie','series','live']){
    responseOverride={path:'/api/device/xtream/page',body:{version:'rev-x',count:0,next:null,items:[]}};
    const empty=await call('xc'+kind+'c7p0');grid(empty);assert.deepEqual(Array.from(empty.pages.flatMap(p=>p.items).filter(i=>i.focus===true),i=>i.title),['Categorias']);
  }
  responseOverride=null;
  // Full provider pages: every item remains reachable, with bounded layout and explicit next request.
  for(const kind of ['movie','series','live']){
    const route='xc'+kind+'c7p0',largeRows=Array.from({length:60},(_,j)=>({kind,category:'7',id:String(1000+j),name:'Carga '+kind+' '+j,logo:'https://example.invalid/cover.jpg'}));
    responseOverride={path:'/api/device/xtream/page',body:{version:'rev-x',count:1000000,next:60,items:largeRows}};
    const full=await call(route);grid(full);assert.equal(full.pages.length,kind==='live'?3:4);
    const cards=full.pages.flatMap(p=>p.items).filter(i=>i.title&&i.title.startsWith('Carga '));
    assert.equal(cards.length,60);assert.equal(new Set(cards.map(i=>i.action)).size,60);
    const selected=cards[37],opened=await call(action(selected));const back=action(named(opened.items,kind==='series'?'Voltar ao catálogo':'Voltar'));assert.ok(back.startsWith('gridback'));
    const restored=await call(back);grid(restored);assert.deepEqual(Array.from(restored.pages.flatMap(p=>p.items).filter(i=>i.focus===true),i=>i.title),[selected.title]);assert.equal(restored.pages.findIndex(p=>p.items.some(i=>i.focus===true)),kind==='live'?1:2);
    // Stable identity wins over position when provider sorting changes.
    responseOverride={path:'/api/device/xtream/page',body:{version:'rev-x',count:1000000,next:60,items:[largeRows[37],...largeRows.filter((_,n)=>n!==37)]}};
    const moved=await call(back);grid(moved);assert.deepEqual(Array.from(moved.pages[0].items.filter(i=>i.focus===true),i=>i.title),[selected.title]);
    responseOverride={path:'/api/device/xtream/page',body:{version:'rev-x',count:1000000,next:60,items:largeRows.filter((_,n)=>n!==37)}};
    const removed=await call(back);grid(removed);assert.deepEqual(Array.from(removed.pages.flatMap(p=>p.items).filter(i=>i.focus===true),i=>i.title),[cards[0].title]);
    const next=restored.pages.at(-1).items.find(i=>i.title==='Próxima página');assert.ok(next);
    responseOverride={path:'/api/device/xtream/page',body:{version:'rev-x',count:1000000,next:null,items:[{...largeRows[0],id:'1060',name:'Carga final'}]}};
    const after=await call(action(next));grid(after);assert.ok(after.pages[0].items.some(i=>i.title==='Carga final'));
    assert.equal(requests.filter(([u])=>u.endsWith('/xtream/page')).at(-1)[1].after,60);
    assert.equal(requests.filter(([u])=>u.endsWith('/xtream/page')).at(-1)[1].limit,60);
  }
  responseOverride=null;
  const validMovie=await call(moviePath),movieAction=action(validMovie.items.find(i=>i.title==='Ação'));assert.equal(validMovie.pages[0].items.find(i=>i.title==='Ação').layout,'0,1,2,3');assert.equal(validMovie.pages[0].items.find(i=>i.title==='Ação').type,'separate');
  const priorRequests=requests.filter(([u])=>u.endsWith('/xtream/play')).length;
  responseOverride={path:'/api/device/xtream/resolve',body:{token:''}};const resolutionError=await call(movieAction);grid(resolutionError);assert.ok(resolutionError.headline.includes('Conexão'));assert.equal(requests.filter(([u])=>u.endsWith('/xtream/play')).length,priorRequests);assert.equal(resolutionError.pages[0].items[0].headline,'Ação');assert.ok(named(resolutionError.pages[0].items,'Tentar novamente').focus);const failedBack=action(named(resolutionError.pages[0].items,'Voltar'));assert.ok(failedBack.startsWith('gridback'));responseOverride=null;const afterFailure=await call(failedBack);grid(afterFailure);assert.deepEqual(Array.from(afterFailure.pages.flatMap(p=>p.items).filter(i=>i.focus===true),i=>i.title),['Ação']);
  const recoveredMovie=await call(action(named(resolutionError.pages[0].items,'Tentar novamente')));assert.ok(recoveredMovie.items[0].action.startsWith('video:https://'));assert.equal(recoveredMovie.items[0].focus,true);
  const recoveryProps=recoveredMovie.items[0].properties;for(let percent=10;percent<100;percent+=10)assert.equal(recoveryProps['trigger:'+percent+'%'],'interaction:commit:video');assert.equal(recoveryProps['trigger:back'],'interaction:commit:video');
  const beforeReconnect=requests.length;responseOverride={path:'/api/device/xtream/play',body:{url:'https://example.invalid/movie/renewed.mp4',view_ticket:'renewed-fixture'}};
  const reconnected=await call(action(named(recoveredMovie.items,'Reconectar vídeo')));responseOverride=null;
  assert.equal(reconnected.items[0].action,'video:https://example.invalid/movie/renewed.mp4');assert.equal(reconnected.items[0].properties['resume:key'],recoveryProps['resume:key']);assert.notEqual(reconnected.items[0].properties['wv:playback'],recoveryProps['wv:playback']);
  assert.deepEqual(requests.slice(beforeReconnect).map(([u])=>u),['/api/device/status','/api/device/xtream/resolve','/api/device/xtream/play']);
  const reconnectAction=action(named(reconnected.items,'Reconectar vídeo'));const beforeOffline=requests.filter(([u])=>u.endsWith('/play')).length;
  statusOverride={status:503,body:{error:'fixture offline'}};const offline=await call(reconnectAction);grid(offline);assert.equal(offline.pages[0].items[0].headline,'Ação');assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeOffline);
  statusOverride=null;const online=await call(action(named(offline.pages[0].items,'Tentar novamente')));assert.ok(online.items[0].action.startsWith('video:https://'));assert.equal(online.items[0].properties['resume:key'],recoveryProps['resume:key']);
  responseOverride={path:'/api/device/xtream/play',status:403,body:{error:'fixture-secret'}};const deniedMovie=await call(movieAction);grid(deniedMovie);assert.ok(!named(deniedMovie.pages[0].items,'Tentar novamente'));assert.ok(named(deniedMovie.pages[0].items,'Voltar').focus);assert.ok(!JSON.stringify(deniedMovie).includes('fixture-secret'));responseOverride=null;
  assert.ok((await call(moviePath)).items.some(i=>i.title==='Ação'));
  let search=await call('search');grid(search);
  search=await call('sk0');grid(search);assert.equal(lastQuery,'A');assert.deepEqual(Array.from(search.pages[0].items.filter(i=>i.focus===true),i=>i.title),['A']);
  assert.ok(search.pages[0].items.some(i=>i.title==='Ação'));
  search=await call('sk2');grid(search);assert.equal(lastQuery,'AC');
  let result=search.pages[0].items.find(i=>i.title==='Ação');
  assert.ok(!result.action.includes('device-token'));
  const oldDirect=action(result);const play=await call(oldDirect);assert.ok(play.items[0].action.startsWith('video:https://'));const oldSearchBack=action(named(play.items,'Voltar'));const restoredSearch=await call(oldSearchBack);grid(restoredSearch);assert.deepEqual(Array.from(restoredSearch.pages[0].items.filter(i=>i.focus===true),i=>i.title),['Ação']);
  search=await call('sback');assert.equal(lastQuery,'A');assert.deepEqual(Array.from(search.pages[0].items.filter(i=>i.focus===true),i=>i.title),['Apagar']);assert.ok((await call(oldSearchBack)).items.some(i=>i.title.includes('expirou')));
  search=await call('sclear');grid(search);assert.ok(!search.pages[0].items.some(i=>i.title==='Ação'));
  // A new search must not display results from previous keywords or a wrong revision.
  await call('sk0');searchOverride={version:'rev-x',items:[],next:null};
  search=await call('sk2');grid(search);assert.ok(!search.pages[0].items.some(i=>i.title==='Ação'));
  searchOverride={version:'stale-revision',items:[{kind:'movie',category:'7',id:'999',name:'Obsoleto',category_name:'Filmes'}],next:null};
  search=await call('sk0');grid(search);assert.ok(!search.pages[0].items.some(i=>i.title==='Obsoleto'));assert.ok(search.pages[0].items.some(i=>i.title.includes('Falha ao buscar')));
  searchOverride=null;await call('sclear');
  const settings=await call('settings');assert.ok(settings.items.some(i=>i.title==='Atualizar lista'));assert.ok(settings.items.some(i=>i.title==='Minhas listas'));const cinema=settings.items.find(i=>i.title==='Interface Cinema (experimental)');assert.equal(cinema.action,'link:https://example.invalid/tv?from=msx');assert.ok(!cinema.action.includes('token'));grid(settings);
  assert.ok(settings.items.some(i=>i.title==='Seleção do Cinema'));
{
  const selectionKey='wv_cinema_native_selection_v1';
  const selection={device:'TEST',list:'test-x',revision:'rev-x',profile:'principal',kind:'movie',id:'123',category:'7',series:'',created:Date.now()};
  const beforePlay=()=>requests.filter(([url])=>url.endsWith('/xtream/play')).length;
  for(const patch of [{device:'OTHER'},{list:'other'},{revision:'old'},{profile:'other'},{created:Date.now()-121000},{created:Date.now()+100000},{id:'https://example.invalid'},{kind:'series'}]){
    const count=beforePlay();storage[selectionKey]=JSON.stringify({...selection,...patch});const rejected=await call('cinemaselection');assert.ok(rejected.items.some(i=>i.title.includes('Nenhuma seleção válida')));assert.equal(beforePlay(),count);assert.equal(storage[selectionKey],undefined);
  }
  storage[selectionKey]=JSON.stringify(selection);
  const before=beforePlay(),selectedMovie=await call('cinemaselection');
  assert.equal(beforePlay(),before+1);assert.equal(storage[selectionKey],undefined);
  assert.ok(JSON.stringify(selectedMovie).includes('video:https://example.invalid/movie/test/123.mp4'));
  const controls=selectedMovie.items.find(i=>String(i.action).startsWith('video:')).properties;
  assert.equal(controls['control:type'],'extended');assert.equal(controls['button:rewind:action'],'player:seek:-10');assert.equal(controls['button:forward:action'],'player:seek:+10');
  assert.equal(controls['control:timeout'],'5');assert.ok(controls['resume:key'].startsWith('wv:'));

  const replay=await call('cinemaselection');assert.ok(replay.items.some(i=>i.title.includes('Nenhuma seleção válida')));assert.equal(beforePlay(),before+1);
  storage[selectionKey]=JSON.stringify({...selection,kind:'episode',id:'900',series:'8',created:Date.now()});
  const ep=await call('cinemaselection');assert.ok(ep.items.some(i=>i.title==='Assistir'&&i.playerLabel==='Final'));assert.equal(storage[selectionKey],undefined);
  const lastPlay=requests.filter(([url])=>url.endsWith('/xtream/play')).at(-1)[1];assert.match(lastPlay.item_token,/^episode-\d+-900$/);
  const httpMedia='http://example.invalid/movie/fixture/test/123.mp4';
  responseOverride={path:'/api/device/xtream/play',body:{url:httpMedia,view_ticket:'fixture-ticket'}};
  storage[selectionKey]=JSON.stringify({...selection,created:Date.now()});
  const httpMovie=await call('cinemaselection');
  const vlc=httpMovie.items.find(i=>i.title.startsWith('Abrir VLC'));
  assert.ok(vlc);assert.equal(vlc.action,'system:tvx:launch:org.videolan.vlc');assert.equal(vlc.data.uri,httpMedia);assert.equal(vlc.data.type,'video/*');assert.ok(!vlc.action.includes(httpMedia));
  assert.ok(httpMovie.items.some(i=>i.action==='video:'+httpMedia));
  const actionCount=actions.length;
  handler.handleEvent({event:'app:result',id:'unrelated',code:-2});assert.equal(actions.length,actionCount);
  handler.handleEvent({event:'app:result',id:vlc.data.id,code:-2});assert.equal(actions.length,actionCount+1);assert.match(actions.at(-1),/^error:Não foi possível abrir o VLC/);
  handler.handleEvent({event:'app:result',id:vlc.data.id,code:-2});assert.equal(actions.length,actionCount+1);
  responseOverride=null;
  assert.ok(!selectedMovie.items.some(i=>i.title.startsWith('Abrir VLC')));
  // Same native MSX control contract, original URL, no format substitution.
  for(const ext of ['m3u8','ts','mp4']){
    const original='https://example.invalid/movie/test/123.'+ext;
    responseOverride={path:'/api/device/xtream/play',body:{url:original,view_ticket:'fixture-ticket'}};
    storage[selectionKey]=JSON.stringify({...selection,created:Date.now()});
    const view=await call('cinemaselection');
    const play=view.items.find(i=>i.title==='Assistir');
    assert.equal(play.action,'video:'+original);
    for(const name of ['control:type','control:timeout','button:rewind:action','button:forward:action','resume:key','resume:context']){
      assert.equal(play.properties[name],controls[name]);
    }
    assert.equal(view.items.some(i=>i.title.startsWith('Abrir VLC')),ext==='ts');
    assert.equal(view.items.some(i=>i.title.startsWith('Compatibilidade TS')),ext==='ts');
    if(ext==='ts'){
      const mpv=view.items.find(i=>i.title.startsWith('Compatibilidade TS'));
      assert.equal(mpv.action,'system:tvx:launch:is.xyz.mpv');
      assert.equal(mpv.data.uri,original);assert.equal(mpv.data.type,'video/any');
      const keys=['wv_native_history_v1','wv_native_recent_v1'];
      const previous=keys.map(k=>storage[k]);
      const before=historyWrites;
      handler.handleEvent({event:'app:result',id:'wrong',code:-1,extra:{position:30000,duration:75000}});
      assert.equal(historyWrites,before);
      handler.handleEvent({event:'app:result',id:mpv.data.id,code:-1,extra:{position:45000,duration:75000}});
      assert.ok(historyWrites>before);
      const records=JSON.parse(storage.wv_native_history_v1).flatMap(b=>b.rows);
      assert.ok(records.some(r=>r.key==='movie|7|123'&&r.position===45&&r.duration===75));
      assert.ok(!storage.wv_native_history_v1.includes(original));
      const written=historyWrites;
      handler.handleEvent({event:'app:result',id:mpv.data.id,code:-1,extra:{position:60000,duration:75000}});
      assert.equal(historyWrites,written);
      storage[selectionKey]=JSON.stringify({...selection,created:Date.now()});
      const resumedView=await call('cinemaselection');
      const resumed=resumedView.items.find(i=>i.title.startsWith('Compatibilidade TS'));
      assert.equal(resumed.data.extra.position.type,'int');assert.equal(resumed.data.extra.position.value,45000);
      handler.handleEvent({event:'app:result',id:resumed.data.id,code:-1,extra:{}});
      assert.equal(historyWrites,written);
      keys.forEach((k,j)=>{if(previous[j]===undefined)delete storage[k];else storage[k]=previous[j]});
    }
  }
  responseOverride=null;


}
  let refreshed=await call('refreshList');assert.ok(refreshed.items.some(i=>i.title.includes('sucesso')));assert.equal(mode,'xtream');
  const lists=await call('lists');assert.ok(lists.items.some(i=>i.title==='Xtream | Em uso'));await call(action(lists.items.find(i=>i.title.startsWith('M3U'))));assert.equal(mode,'m3u');
  const indexedHome=await call('home');grid(indexedHome);const indexedItems=indexedHome.pages[0].items;assert.equal(indexedHome.compress,true);grid(indexedHome);assert.ok(!indexedItems.some(i=>String(i.title||'').startsWith('Top 10')));assert.equal(action(indexedItems.find(i=>i.title==='Filmes')),'kindmoviep0');assert.ok((await call('kindmoviep0')).items.some(i=>i.title==='Filmes (1)'));
  responseOverride={path:'/api/device/catalog/page',status:503,raw:''};
  const m3uBusy=await call('g0p0'),m3uRetry=action(named(m3uBusy.items,'Tentar novamente'));
  assert.ok(m3uRetry.startsWith('gridback'));responseOverride=null;
  const m3uRecovered=await call(m3uRetry);grid(m3uRecovered);
  assert.ok(m3uRecovered.pages.flatMap(p=>p.items).some(i=>i.title==='Ação'&&i.focus));
  // M3U Home samples real items with one bounded query, and caches the same list while browsing highlights.
  responseOverride={path:'/api/device/catalog/page',body:{version:revM,items:[{kind:'movie',category:'Filmes',seq:1,name:'Ação'},{kind:'movie',category:'Filmes',seq:2,name:'Comédia',logo:'https://example.invalid/m3u.jpg'},{kind:'movie',category:'Outra',seq:3,name:'Fora da categoria'}],next:null}};
  const beforeM3UHighlights=requests.filter(([u])=>u.endsWith('/catalog/page')).length;
  const multiM3U=await call('home');grid(multiM3U);assert.equal(multiM3U.pages[0].items.find(i=>i.id==='wv_hero_info').title,'Comédia');assert.ok(multiM3U.pages[0].items.some(i=>i.title==='Ação'&&i.layout==='2,5,2,3'));assert.ok(!JSON.stringify(multiM3U).includes('Fora da categoria'));
  const nextM3U=await call(action(named(multiM3U.pages[0].items,'›')));grid(nextM3U);assert.equal(nextM3U.pages[0].items.find(i=>i.id==='wv_hero_info').title,'Ação');assert.equal(requests.filter(([u])=>u.endsWith('/catalog/page')).length,beforeM3UHighlights+1);
  responseOverride=null;
  // M3U automatic highlights reuse the same bounded catalog snapshot.
  assert.ok(named(multiM3U.pages[0].items,'▶ Auto destaques'));
  const m3uAuto=await call(action(named(multiM3U.pages[0].items,'▶ Auto destaques')));grid(m3uAuto);
  const m3uBanner=m3uAuto.pages[0].items.find(i=>i.id==='wv_auto_banner');assert.equal(m3uBanner.title,'Comédia');assert.equal(m3uBanner.live.duration,12000);
  const m3uAutoNext=await call(action({action:m3uBanner.live.over.action}));grid(m3uAutoNext);assert.equal(m3uAutoNext.pages[0].items.find(i=>i.id==='wv_auto_banner').title,'Ação');assert.equal(await call(action({action:m3uBanner.live.over.action})),null);
  const m3uAutoExit=await call(action(named(m3uAutoNext.pages[0].items,'Voltar à navegação')));grid(m3uAutoExit);assert.ok(!m3uAutoExit.pages.some(p=>p.items.some(i=>i.live&&i.live.type==='airtime')));
  assert.equal(requests.filter(([u])=>u.endsWith('/catalog/page')).length,beforeM3UHighlights+1);
  // Restore initial Home so remaining checks use the original sample.
  await call('home');
  const indexedHero=indexedItems.find(i=>i.id==='wv_hero_info');assert.equal(indexedHero.title,'Ação');assert.ok(action(named(indexedItems,'▶ Assistir')).startsWith('lp'));responseOverride={path:'/api/device/catalog/play',status:503,body:{error:'fixture failure'}};const indexedError=await call(action(named(indexedItems,'▶ Assistir')));grid(indexedError);const indexedRetry=action(named(indexedError.pages[0].items,'Tentar novamente'));responseOverride=null;const indexedPlayback=await call(indexedRetry);assert.ok(indexedPlayback.items[0].action.startsWith('video:https://'));const renewedM3U=await call(action(named(indexedPlayback.items,'Reconectar vídeo')));assert.equal(renewedM3U.items[0].properties['resume:key'],indexedPlayback.items[0].properties['resume:key']);assert.notEqual(renewedM3U.items[0].properties['wv:playback'],indexedPlayback.items[0].properties['wv:playback']);responseOverride={path:'/api/device/catalog/page',body:{version:'old',items:[{kind:'movie',category:'Filmes',seq:1,name:'Antigo'}],next:null}};const fallbackHome=await call('home');grid(fallbackHome);assert.ok(fallbackHome.pages[0].items.some(i=>i.title==='Filmes em destaque'));assert.ok(!JSON.stringify(fallbackHome).includes('Antigo'));responseOverride=null;
  // Switch catalog revision to force a fresh summary; verify channel-only lists still have a real hero.
  revM='rev-m-live';responseOverride={path:'/api/device/catalog/summary',body:{version:revM,groups:[{kind:'live',category:'Canais',count:1}]}};
  await call('home');responseOverride={path:'/api/device/catalog/page',body:{version:revM,items:[{kind:'live',category:'Canais',seq:2,name:'Canal teste'}],next:null}};
  const liveHome=await call('home');grid(liveHome);const channelHero=liveHome.pages[0].items.find(i=>i.id==='wv_hero_info');assert.equal(channelHero.title,'Canal teste');assert.ok(action(named(liveHome.pages[0].items,'▶ Assistir')).startsWith('lp'));assert.ok((await call(action(named(liveHome.pages[0].items,'▶ Assistir')))).items[0].action.startsWith('video:https://'));
  responseOverride=null;revM='rev-m';await call('home');

  refreshed=await call('refreshList');assert.ok(refreshed.items.some(i=>i.title.includes('12 itens')));assert.equal(mode,'m3u');
  refreshState='failed';refreshed=await call('refreshProgress');assert.ok(refreshed.items.some(i=>i.title.includes('preservado')));assert.equal(mode,'m3u');assert.equal(revM,'rev-m');
  refreshState='running';await call('refreshList');refreshState='ready';revM='rev-m-new';refreshed=await call('refreshProgress');assert.ok(refreshed.items.some(i=>i.title.includes('sucesso')));assert.equal(mode,'m3u');
  assert.ok(!requests.some(([url])=>url.includes('provider/connect')));

  search=await call('sk0');grid(search);assert.ok(requests.some(([url,d])=>url.endsWith('catalog/page')&&d.query==='A'));
  const oldLocal=action(search.pages[0].items.find(i=>i.title==='Ação'));const localSearchPlay=await call(oldLocal);assert.ok(localSearchPlay.items[0].action.startsWith('video:https://'));const localSearchBack=action(named(localSearchPlay.items,'Voltar'));const localSearchReturn=await call(localSearchBack);grid(localSearchReturn);assert.deepEqual(Array.from(localSearchReturn.pages[0].items.filter(i=>i.focus===true),i=>i.title),['Ação']);
  await call('sclear');responseOverride={path:'/api/device/catalog/page',body:{version:revM,items:[{kind:'movie',category:'Filmes',seq:1,name:'Ação'}],next:1}};const localCursor=await call('sk0');grid(localCursor);assert.ok(named(localCursor.pages[0].items,'Continuar busca'));const localRepeated=await call('snext');assert.ok(localRepeated.pages[0].items.some(i=>i.title.includes('Falha ao buscar')));responseOverride=null;await call('snext');
  const mFirst=await call(oldLocal),mSecond=await call(oldLocal);assert.notEqual(mFirst.items[0].properties['wv:playback'],mSecond.items[0].properties['wv:playback']);handler.handleData({video:{info:{properties:mSecond.items[0].properties},data:{position:180,duration:3600}}});handler.handleData({video:{info:{properties:mFirst.items[0].properties},data:{position:3599,duration:3600,ended:true}}});assert.ok((await call('hist0')).items.some(i=>i.title==='Ação · 3 min'));
  const priorPlays=requests.filter(([u])=>u.endsWith('/play')).length;revM='rev-m-next';let stale=await call(oldLocal);assert.ok(stale.items.some(i=>i.title.includes('expirou')));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,priorPlays);
  const switchBack=await call('lists');await call(action(switchBack.items.find(i=>i.title==='Xtream | Disponível')));assert.equal(mode,'xtream');
  search=await call('sk0');grid(search);const fresh=action(search.pages[0].items.find(i=>i.title==='Ação'));assert.notEqual(fresh,oldDirect);stale=await call(oldDirect);assert.ok(stale.items.some(i=>i.title.includes('expirou')));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,priorPlays);
  assert.ok((await call(fresh)).items[0].action.startsWith('video:https://'));
  // A same-revision change of device or selected list must redraw the visible Home.
  handler.ready();let changeActions=actions.length;
  deviceCode='POLL-OTHER';poll();assert.equal(actions.length,changeActions+1);assert.ok(actions[actions.length-1].includes('interaction:home@'));
  deviceCode='TEST';poll();assert.equal(actions.length,changeActions+2);
  statusOverride={status:200,body:{status:'active',catalog_v3:true,catalog_mode:'xtream',revision:'rev-x',playlist_id:'alternate-x',code:'TEST'}};
  poll();assert.equal(actions.length,changeActions+3);
  statusOverride=null;poll();assert.equal(actions.length,changeActions+4);
  await call('home');
  // Transient background failure and recovery must not navigate away.
  const stableActions=actions.length;
  statusOverride={status:503,body:{error:'synthetic temporary failure'}};
  poll();assert.equal(actions.length,stableActions);
  statusOverride=null;poll();assert.equal(actions.length,stableActions);
  // A periodic check must not reject an action arriving while the network is slow.
  handler.ready();holdStatus=true;poll();assert.equal(held.length,1);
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
  assert.ok((await failed).headline.includes('Conexão'));assert.equal(completions,1);
  assert.ok((await recovery).items.some(i=>i.title==='Minhas listas'));
  // Malformed success and generic 401 must neither authorize a play nor erase the device token.
  statusOverride={status:200,body:{status:'active'}};assert.ok((await call('home')).headline.includes('Conexão'));
  statusOverride={status:401,body:{error:'Falha temporária'}};assert.ok((await call('home')).headline.includes('Conexão'));assert.equal(storage.wv_native_token,'device-token');
  statusOverride=null;assert.ok((await call('home')).pages[0].items.some(i=>i.id==='wv_nav_search'&&action(i)==='search'));
  // A pending device must be able to enter after release without cached content or token loss.
  statusOverride={status:200,body:{status:'pending',code:'TEST',mac:'02:00:00:00:00:01',revision:'',pairing_pin:'123456'}};
  const awaiting=await call('home');assert.equal(awaiting.cache,false);assert.equal(awaiting.reuse,false);assert.ok(awaiting.items.some(i=>i.title==='Bem-vindo ao WhoVision'));assert.ok(awaiting.items.some(i=>i.id==='wv_cinema_setup'&&i.title==='Abrir login e ativação'&&i.focus===true&&i.action==='link:https://example.invalid/tv?from=msx'));assert.ok(awaiting.items.some(i=>i.id==='wv_activation_mac_value'&&i.title==='02:00:00:00:00:01'));assert.equal(awaiting.action,undefined);assert.ok(awaiting.items.some(i=>i.title==='Ativar por MAC'&&action(i)==='activate'));assert.equal(awaiting.items.filter(i=>i.focus===true).length,1);assert.ok(!awaiting.items.some(i=>String(i.title).includes('123456')));visual('activation-welcome',awaiting);
  const macScreen=await call('activate');assert.ok(macScreen.items.some(i=>i.title==='Identificação: TEST'));assert.ok(macScreen.items.some(i=>i.title==='02:00:00:00:00:01'));assert.equal(macScreen.items.find(i=>i.title==='02:00:00:00:00:01').layout,'6,3,9,1');assert.ok(macScreen.items.some(i=>i.title==='123456'));assert.ok(macScreen.items.some(i=>i.title==='Verificar ativação'&&action(i)==='home'&&i.focus===true));assert.equal(macScreen.items.filter(i=>i.focus===true).length,1);visual('activation-mac',macScreen);
  assert.ok((await call('home')).items.some(i=>i.title==='Ativar por MAC'));
  statusOverride={status:200,body:{status:'blocked',code:'TEST',mac:'02:00:00:00:00:01',revision:''}};
  const blockedScreen=await call('activate');assert.ok(blockedScreen.items.some(i=>i.title==='Acesso bloqueado'));assert.ok(!blockedScreen.items.some(i=>i.title==='Ativar por MAC'));
  statusOverride={status:200,body:{status:'pending',code:'TEST',mac:'02:00:00:00:00:01',revision:'',pairing_pin:'123456'}};await call('home');
  console.log('WV_MSX_ACTIVATION_PREMIUM PASS');
  handler.ready();const priorActions=actions.length;statusOverride=null;fastPoll();assert.ok(actions.length>priorActions);assert.ok(actions[actions.length-1].includes('interaction:home@'));
  const released=await call('home');assert.equal(released.cache,false);assert.equal(released.reuse,false);assert.ok(released.pages[0].items.some(i=>i.title==='TV ao vivo'));assert.equal(storage.wv_native_token,'device-token');
  setupFailure=true;assert.ok((await call('home')).headline.includes('Conexão'));assert.ok((await call('home')).pages[0].items.some(i=>i.id==='wv_nav_search'&&action(i)==='search'));assert.equal(storage.wv_native_token,'device-token');
  // The MSX search keeps a bounded working set; users can refine a broad search.
  await call('sclear');searchBulk=true;let broad=await call('sk0');const secondResults=await call('sr1');grid(secondResults);assert.deepEqual(Array.from(secondResults.pages[0].items.filter(i=>i.focus===true),i=>i.title),['Ação 5']);const selectedResult=await call(action(named(secondResults.pages[0].items,'Ação 8')));const selectedBack=action(named(selectedResult.items,'Voltar'));const beforeReturnSearch=requests.filter(([u])=>u.endsWith('/xtream/search')).length;const secondReturn=await call(selectedBack);assert.deepEqual(Array.from(secondReturn.pages[0].items.filter(i=>i.focus===true),i=>i.title),['Ação 8']);assert.equal(requests.filter(([u])=>u.endsWith('/xtream/search')).length,beforeReturnSearch);responseOverride={path:'/api/device/xtream/search',status:503,body:{error:'fixture offline'}};const searchFailure=await call('snext');grid(searchFailure);assert.ok(named(searchFailure.pages[0].items,'Ação 8'));assert.deepEqual(Array.from(searchFailure.pages[0].items.filter(i=>i.focus===true),i=>i.title),['Continuar busca']);responseOverride=null;
  searchOverride={version:'rev-x',items:[{kind:'movie',category:'7',id:'999999',name:'Cursor repetido'}],next:{kind:1,category:0,offset:60}};
  const repeated=await call('snext');grid(repeated);assert.ok(named(repeated.pages[0].items,'Ação 8'));assert.ok(repeated.pages[0].items.some(i=>i.title.includes('Falha ao buscar')));
  searchOverride={...searchOverride,next:{kind:0,category:0,offset:100}};
  const regressed=await call('snext');assert.ok(regressed.pages[0].items.some(i=>i.title.includes('Falha ao buscar')));searchOverride=null;
  broad=await call('snext');grid(broad);assert.deepEqual(Array.from(broad.pages[0].items.filter(i=>i.focus===true),i=>i.title),['Ação 60']);for(let n=1;n<9;n++)broad=await call('snext');grid(broad);assert.ok(broad.pages[0].items.some(i=>i.title.includes('600 resultados · refine a busca')));assert.ok(!broad.pages[0].items.some(i=>i.title==='Continuar busca'));const beforeLimit=requests.filter(([u])=>u.endsWith('/xtream/search')).length;await call('snext');assert.equal(requests.filter(([u])=>u.endsWith('/xtream/search')).length,beforeLimit);searchBulk=false;await call('sclear');
  // Bound the waiting queue: no unbounded remote-key backlog.
  holdStatus=true;const active=call('home');const waiting=Array.from({length:4},()=>call('settings'));
  const overflow=await call('home');assert.ok(overflow.items[0].title.includes('solicitações em andamento'));
  assert.equal(held.length,1);holdStatus=false;held.shift().onload();await active;await Promise.all(waiting);
  const seriesCats=await call('xseriesp0'),seriesPage=await call(action(seriesCats.items[1]));
  await call(action(seriesPage.items.find(i=>i.title==='Recém-adicionados · 30 dias')));assert.equal(requests.filter(([u])=>u.endsWith('/xtream/page')).at(-1)[1].order,'recent');
  const series=await call(action(seriesPage.items[1]));assert.equal(series.items[1].title,'Temporada 1 (45 episódios)');assert.equal(series.items[2].title,'Temporada 2 (1 episódios)');assert.deepEqual(Array.from(series.items.filter(i=>i.focus===true),i=>i.title),['Temporada 1 (45 episódios)']);const secondSeason=await call(action(series.items[2]));grid(secondSeason);const backSeasons=await call(action(named(secondSeason.items,'Voltar às temporadas')));grid(backSeasons);assert.deepEqual(Array.from(backSeasons.items.filter(i=>i.focus===true),i=>i.title),['Temporada 2 (1 episódios)']);
  const season1=await call(action(series.items[1]));assert.equal(season1.items[1].title,'E1 | Piloto 1');assert.equal(season1.items.filter(i=>/^E\d+ \|/.test(i.title)).length,12);
  const season2page=await call(action(season1.items.find(i=>i.title==='Próximos episódios')));assert.equal(season2page.items[1].title,'E13 | Piloto 13');assert.equal(season2page.items.filter(i=>/^E\d+ \|/.test(i.title)).length,12);
  assert.deepEqual(Array.from(season2page.items.filter(i=>i.focus===true),i=>i.title),['E13 | Piloto 13']);const oldEpisode=action(season2page.items[6]),generationBefore=episodeGeneration;
  responseOverride={path:'/api/device/xtream/play',status:503,body:{error:'fixture failure'}};const episodeError=await call(oldEpisode);grid(episodeError);assert.equal(episodeError.pages[0].items[0].headline,'Piloto 18');const failedEpisodeBack=action(named(episodeError.pages[0].items,'Voltar'));assert.equal(failedEpisodeBack,action(season1.items.find(i=>i.title==='Próximos episódios'))+'f17');responseOverride=null;const restoredEpisode=await call(failedEpisodeBack);grid(restoredEpisode);assert.deepEqual(Array.from(restoredEpisode.items.filter(i=>i.focus===true),i=>i.title),['E18 | Piloto 18']);
  const episodePlay=await call(action(named(episodeError.pages[0].items,'Tentar novamente')));assert.ok(episodePlay.items[0].action.startsWith('video:https://'));assert.equal(episodeGeneration,generationBefore+2);
  assert.equal(requests.filter(([u])=>u.endsWith('/play')).at(-1)[1].item_token,'episode-'+episodeGeneration+'-117');
  const renewedEpisode=await call(action(named(episodePlay.items,'Reconectar vídeo')));assert.equal(renewedEpisode.items[0].properties['resume:key'],episodePlay.items[0].properties['resume:key']);assert.notEqual(renewedEpisode.items[0].properties['wv:playback'],episodePlay.items[0].properties['wv:playback']);const returned=await call(action(renewedEpisode.items[1]));assert.equal(returned.items[1].title,'E13 | Piloto 13');assert.deepEqual(Array.from(returned.items.filter(i=>i.focus===true),i=>i.title),['E18 | Piloto 18']);const invalidFocus=await call(failedEpisodeBack.replace(/f17$/,'f99999'));assert.deepEqual(Array.from(invalidFocus.items.filter(i=>i.focus===true),i=>i.title),['E13 | Piloto 13']);
  await call(action(seriesPage.items[1]));const expiredEpisode=await call(oldEpisode);assert.ok(expiredEpisode.items.some(i=>i.title.includes('expirou')));assert.ok((await call(failedEpisodeBack)).items.some(i=>i.title.includes('expirou')));
  responseOverride={path:'/api/device/xtream/episodes',body:Array.from({length:25},(_,n)=>({id:String(2000+n),season:String(n+1),episode:'1',name:'Capítulo '+(n+1),token:'fixture-token-'+n}))};
  const manySeasons=await call(action(seriesPage.items[1]));grid(manySeasons);
  const seasonsPageTwo=await call(action(named(manySeasons.items,'Próximas temporadas')));grid(seasonsPageTwo);
  const season18=await call(action(named(seasonsPageTwo.items,'Temporada 18 (1 episódios)')));grid(season18);
  const seasonsRestored=await call(action(named(season18.items,'Voltar às temporadas')));grid(seasonsRestored);
  assert.deepEqual(Array.from(seasonsRestored.items.filter(i=>i.focus===true),i=>i.title),['Temporada 18 (1 episódios)']);const beforeSeasonSave=requests.filter(([u])=>u.endsWith('/episodes')).length;const seasonSaved=await call(action(named(seasonsRestored.items,'♡ Favoritar')));grid(seasonSaved);assert.ok(named(seasonSaved.items,'Temporada 18 (1 episódios)'));assert.deepEqual(Array.from(seasonSaved.items.filter(i=>i.focus===true),i=>i.title),['♥ Remover favorito']);assert.equal(requests.filter(([u])=>u.endsWith('/episodes')).length,beforeSeasonSave);const seasonRemoved=await call(action(named(seasonSaved.items,'♥ Remover favorito')));assert.ok(named(seasonRemoved.items,'♡ Favoritar'));
  responseOverride={path:'/api/device/xtream/episodes',body:[]};const noSeasons=await call(action(seriesPage.items[1]));grid(noSeasons);assert.deepEqual(Array.from(noSeasons.items.filter(i=>i.focus===true),i=>i.title),['Voltar ao catálogo']);responseOverride=null;
  // Local favorites store identifiers only; never playback URLs or bearer tokens.
  const movieList=await call('xmoviep0'),movies=await call(action(movieList.items[1]));
  const movie=await call(action(movies.items[1]));const beforeFavoritePlay=requests.filter(([u])=>u.endsWith('/play')).length;failSave=true;const failedFavorite=await call(action(named(movie.items,'♡ Favoritar')));failSave=false;assert.ok(actions.includes('error:Não foi possível salvar no aparelho.'));assert.ok(named(failedFavorite.items,'♡ Favoritar').focus);const added=await call(action(named(failedFavorite.items,'♡ Favoritar')));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeFavoritePlay);assert.equal(added.items[0].properties['wv:playback'],movie.items[0].properties['wv:playback']);
  assert.equal(added.headline,'Ação');assert.ok(actions.includes('success:Favorito salvo.'));assert.ok(added.items[0].action.startsWith('video:https://'));assert.deepEqual(Array.from(added.items.filter(i=>i.focus===true),i=>i.title),['♥ Remover favorito']);assert.equal(action(named(added.items,'Voltar')),action(named(movie.items,'Voltar')));
  assert.ok(!storage.wv_native_favorites_v1.includes('private-ref')&&!storage.wv_native_favorites_v1.includes('https://')&&!storage.wv_native_favorites_v1.includes('device-token'));
  let favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title==='Ação'));
  deviceCode='OTHER';favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title.includes('Nenhum favorito')));
  deviceCode='TEST';favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title==='Ação'));
  let listMenu=await call('lists');await call(action(listMenu.items.find(i=>i.title==='M3U | Disponível')));favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title.includes('Nenhum favorito')));
  let local=await call('kindmoviep0'),localPage=await call(action(local.items.find(i=>i.title.includes('Filmes')))),localMovie=await call(action(localPage.items.find(i=>i.title==='Ação')));grid(localPage);assert.equal(localPage.pages[0].items.find(i=>i.title==='Ação').layout,'0,1,2,3');const localGridBack=await call(action(named(localMovie.items,'Voltar')));grid(localGridBack);assert.deepEqual(Array.from(localGridBack.pages.flatMap(p=>p.items).filter(i=>i.focus===true),i=>i.title),['Ação']);const localBack=await call(action(named(localPage.pages[0].items,'Categorias')));grid(localBack);assert.deepEqual(Array.from(localBack.items.filter(i=>i.focus===true),i=>i.title),['Filmes (1)']);await call(action(localMovie.items.find(i=>i.title==='♡ Favoritar')));
  favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title==='Ação'));revM='new-favorites-revision';favorites=await call('fav0');assert.ok(favorites.items.some(i=>i.title.includes('Nenhum favorito')));
  listMenu=await call('lists');await call(action(listMenu.items.find(i=>i.title==='Xtream | Disponível')));favorites=await call('fav0');const favoritePlay=await call(action(favorites.items.find(i=>i.title==='Ação')));await call(action(favoritePlay.items.find(i=>i.title==='♥ Remover favorito')));assert.ok((await call('fav0')).items.some(i=>i.title.includes('Nenhum favorito')));
  // MSX owns the actual resume position; history requires an attached playback observation.
  const hm=await call('xmoviep0'),hmp=await call(action(hm.items[1])),hp=await call(action(hmp.items[1]));
  const props=hp.items[0].properties;assert.ok(props['resume:key'].startsWith('wv:'));assert.equal(props['trigger:pause'],'interaction:commit:video');
  assert.ok((await call('hist0')).items.some(i=>i.title.includes('Nenhuma reprodução')));
  const viewsBefore=viewCalls;handler.handleData({video:{info:{properties:props},data:{position:5,duration:3600}}});assert.equal(viewCalls,viewsBefore);
  handler.handleData({video:{info:{properties:props},data:{position:125,duration:3600,ended:false}}});
  handler.handleData({video:{info:{properties:props},data:{position:126,duration:3600,ended:false}}});assert.equal(viewCalls,viewsBefore+1);
  const writesBefore=historyWrites;
  for(let n=0;n<50;n++)handler.handleData({video:{info:{properties:props},data:{position:126.1,duration:3600,ended:false}}});
  assert.equal(historyWrites,writesBefore);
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
  let pm=await call('profiles');assert.ok(pm.items.some(i=>i.title==='Principal | Em uso'));grid(pm);assert.equal(action(named(pm.items,'♡ Favoritos')),'fav0');assert.equal(action(named(pm.items,'Vistos por último')),'recent0');assert.ok(!homeItems.some(i=>i.title==='Favoritos'||i.title==='Vistos por último'));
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
  const detail=await call(action(secondSurprise.items.find(i=>i.title==='Ação'||i.title==='Novo filme')));assert.ok(detail.pages.length>=2);grid(detail);assert.ok(detail.pages[0].items.some(i=>String(i.text).includes('Sinopse real do provedor')));assert.ok(detail.pages[0].items.some(i=>String(i.text).includes('Duração: 90 min')));assert.ok(!JSON.stringify(detail).includes('{untrusted}'));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeSurprise);
  const beforeDetailSave=requests.filter(([u])=>u.endsWith('/details')).length;const detailSaved=await call(action(named(detail.pages[1].items,'♡ Favoritar')));grid(detailSaved);assert.deepEqual(Array.from(detailSaved.pages.flatMap(p=>p.items).filter(i=>i.focus===true),i=>i.title),['♥ Remover favorito']);assert.ok(named(detailSaved.pages[1].items,'♥ Remover favorito').focus);assert.equal(requests.filter(([u])=>u.endsWith('/details')).length,beforeDetailSave);const detailRemoved=await call(action(named(detailSaved.pages[1].items,'♥ Remover favorito')));assert.ok(named(detailRemoved.pages[1].items,'♡ Favoritar'));const backSurprise=await call(action(detail.pages[0].items.find(i=>i.title==='Voltar')));assert.ok(backSurprise.items.some(i=>i.title!==chosen.title&&(i.title==='Ação'||i.title==='Novo filme')));
  const playDetail=await call(action(detail.pages[0].items.find(i=>i.title==='Assistir')));assert.ok(playDetail.items[0].action.startsWith('video:https://'));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeSurprise+1);
  const savedLater=await call(action(playDetail.items.find(i=>i.title==='＋ Assistir mais tarde')));assert.equal(savedLater.items[0].properties['wv:playback'],playDetail.items[0].properties['wv:playback']);assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeSurprise+1);assert.ok(actions.includes('success:Título salvo para assistir mais tarde.'));assert.ok(savedLater.items[0].action.startsWith('video:https://'));assert.deepEqual(Array.from(savedLater.items.filter(i=>i.focus===true),i=>i.title),['Remover de Assistir mais tarde']);assert.ok(!storage.wv_native_later_v1.includes('signed-view')&&!storage.wv_native_later_v1.includes('https://'));
  assert.ok((await call('fav0')).items.some(i=>i.title.includes('Nenhum favorito')));
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='Principal')));assert.ok((await call('later0')).items.some(i=>i.title.includes('Nenhum título salvo')));
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='B')));let later=await call('later0');assert.ok(later.items.some(i=>i.title.startsWith('Remover: ')));await call(action(later.items.find(i=>i.title.startsWith('Remover: '))));assert.ok((await call('later0')).items.some(i=>i.title.includes('Nenhum título salvo')));
  // Personal lists preserve the item and clamp the page after removing its last entry.
  {
    const keys=['wv_native_favorites_v1','wv_native_later_v1','wv_native_history_v1','wv_native_recent_v1'];
    const saved=Object.fromEntries(keys.map(k=>[k,storage[k]]));
    const activeProfile=JSON.parse(storage['wv_native_profiles_v1:TEST']).selected;assert.notEqual(activeProfile,'principal');const personalScope=JSON.stringify(['TEST','test-x','rev-x','xtream',activeProfile]);
    const rows=Array.from({length:41},(_,j)=>({key:'movie|7|'+(1000+j),kind:'movie',category:'7',id:String(1000+j),name:'Título pessoal '+j}));
    const observed=rows.map(r=>({...r,position:120,duration:3600,completed:false}));
    const focusNames=result=>Array.from(result.items.filter(i=>i.focus===true),i=>i.title);
    try{
      storage[keys[0]]=JSON.stringify([{scope:personalScope,rows}]);
      storage[keys[1]]=JSON.stringify([{scope:personalScope,rows}]);
      storage[keys[2]]=JSON.stringify([{scope:personalScope,rows:observed}]);
      storage[keys[3]]=JSON.stringify([{scope:personalScope,rows:observed}]);
      const homeBefore=requests.filter(([u])=>u.endsWith('/resolve')).length;
      const personalHome=await call('home');grid(personalHome);
      const watchRail=personalHome.pages.find(p=>p.items.some(i=>i.headline==='Continuar assistindo'));
      assert.ok(watchRail);assert.ok(watchRail.items.some(i=>i.headline==='Assistir mais tarde'));
      assert.equal(watchRail.items.filter(i=>i.title==='Ver todos').length,2);
      assert.deepEqual(Array.from(watchRail.items.filter(i=>i.title==='Ver todos'),action),['hist0','later0']);
      assert.equal(watchRail.items.filter(i=>i.title==='Título pessoal 0').length,2);
      assert.ok(requests.filter(([u])=>u.endsWith('/resolve')).length-homeBefore<=16);
      const focusedHome=result=>Array.from(result.pages.flatMap(p=>p.items).filter(i=>i.focus===true),i=>i.title);
      const watchingCard=watchRail.items.find(i=>i.title==='Título pessoal 3'&&i.stamp==='2 min'&&i.progress>0);
      const watchingPrepared=await call(action(watchingCard));
      const watchingBack=action(named(watchingPrepared.items,'Voltar'));
      assert.ok(watchingBack.startsWith('homeback'));
      const beforeHomeReturn=requests.filter(([u])=>u.endsWith('/top')).length;
      const watchingReturn=await call(watchingBack);grid(watchingReturn);
      assert.deepEqual(focusedHome(watchingReturn),['Título pessoal 3']);
      assert.equal(requests.filter(([u])=>u.endsWith('/top')).length,beforeHomeReturn);
      storage[keys[2]]=JSON.stringify([{scope:personalScope,rows:[observed[3],...observed.filter((_,j)=>j!==3)]}]);
      const movedHome=await call(watchingBack);assert.deepEqual(focusedHome(movedHome),['Título pessoal 3']);
      assert.equal(movedHome.pages.flatMap(p=>p.items).find(i=>i.focus===true).layout,'0,1,2,3');
      storage[keys[2]]=JSON.stringify([{scope:personalScope,rows:observed.filter((_,j)=>j!==3)}]);
      assert.deepEqual(focusedHome(await call(watchingBack)),['Título pessoal 4']);
      storage[keys[2]]=JSON.stringify([{scope:personalScope,rows:[]}]);
      assert.deepEqual(focusedHome(await call(watchingBack)),['Ver todos']);
      storage[keys[2]]=JSON.stringify([{scope:personalScope,rows:observed}]);
      const previousHomeDevice=deviceCode;deviceCode='HOME-OTHER';
      assert.ok((await call(watchingBack)).items.some(i=>i.title.includes('expirou')));
      deviceCode=previousHomeDevice;await call('home');
      const laterSecond=await call('later1');
      assert.deepEqual(focusNames(laterSecond),['Título pessoal 40']);
      assert.ok(named(laterSecond.items,'Página 2 de 2'));
      const removeLast=action(named(laterSecond.items,'Remover: Título pessoal 40'));
      failSave=true;const failedRemove=await call(removeLast);failSave=false;
      assert.deepEqual(focusNames(failedRemove),['Título pessoal 40']);
      assert.ok(named(failedRemove.items,'Não foi possível salvar no aparelho.'));
      assert.equal(JSON.parse(storage[keys[1]])[0].rows.length,41);
      const removedLast=await call(removeLast);
      assert.deepEqual(focusNames(removedLast),['Título pessoal 39']);
      assert.ok(!named(removedLast.items,'Próxima página'));
      assert.equal(JSON.parse(storage[keys[1]])[0].rows.length,40);
      const repeatedRemove=await call(removeLast);
      assert.deepEqual(focusNames(repeatedRemove),['Título pessoal 39']);
      assert.equal(JSON.parse(storage[keys[1]])[0].rows.length,40);
      const favSecond=await call('fav1');
      const favPrepared=await call(action(named(favSecond.items,'Título pessoal 40')));
      const favBack=action(named(favPrepared.items,'Voltar'));
      const favRemoved=await call(action(named(favPrepared.items,'♥ Remover favorito')));
      assert.ok(named(favRemoved.items,'♡ Favoritar'));
      const favReturn=await call(favBack);
      assert.deepEqual(focusNames(favReturn),['Título pessoal 39']);
      assert.equal(JSON.parse(storage[keys[0]])[0].rows.length,40);
      assert.deepEqual(focusNames(await call('fav4')),['Título pessoal 0']);
      const historySecond=await call('hist1');
      const historyPrepared=await call(action(named(historySecond.items,'Título pessoal 40 · 2 min')));
      const historyBack=action(named(historyPrepared.items,'Voltar'));
      storage[keys[2]]=JSON.stringify([{scope:personalScope,rows:[observed[40],...observed.slice(0,40)]}]);
      const historyReturn=await call(historyBack);
      assert.deepEqual(focusNames(historyReturn),['Título pessoal 40 · 2 min']);
      assert.ok(named(historyReturn.items,'Página 1 de 2'));
      const recentSecond=await call('recent1');
      const recentPrepared=await call(action(named(recentSecond.items,'Título pessoal 40 · 2 min')));
      const recentBack=action(named(recentPrepared.items,'Voltar'));
      assert.deepEqual(focusNames(await call(recentBack)),['Título pessoal 40 · 2 min']);
      const previousDevice=deviceCode;deviceCode='PERSONAL-OTHER';
      assert.ok((await call(recentBack)).items.some(i=>i.title.includes('expirou')));
      deviceCode=previousDevice;await call('home');
    }finally{failSave=false;for(const k of keys){if(saved[k]===undefined)delete storage[k];else storage[k]=saved[k]}}
  }
  // Episode badges are scoped to the active profile and reflect real playback events.
  const badgeCats=await call('xseriesp0'),badgeCatalog=await call(action(badgeCats.items[1])),badgeSeasons=await call(action(badgeCatalog.items[1]));
  let badgeEpisodes=await call(action(badgeSeasons.items[1]));
  const firstEpisode=()=>badgeEpisodes.items.find(i=>i.title==='E1 | Piloto 1');
  assert.equal(firstEpisode().badge,undefined);
  const badgePlayer=await call(action(firstEpisode())),badgeProps=badgePlayer.items[0].properties;
  handler.handleData({video:{info:{properties:badgeProps},data:{position:185,duration:2400}}});
  badgeEpisodes=await call(action(badgePlayer.items[1]));assert.equal(firstEpisode().badge,'3 min');
  rankFixture=true;const episodeHome=await call('home');grid(episodeHome);rankFixture=false;
  const personalRail=episodeHome.pages.find(p=>p.items.some(i=>i.headline==='Visto por último'));assert.ok(personalRail);assert.ok(personalRail.items.some(i=>i.headline==='Meus favoritos'));const personalEpisode=personalRail.items.find(i=>i.title==='Série teste'&&i.stamp==='T1 · E1');
  const watchingRail=episodeHome.pages.find(p=>p.items.some(i=>i.headline==='Continuar assistindo'));visual('personal-recent',episodeHome,episodeHome.pages.indexOf(personalRail));visual('personal-watching',episodeHome,episodeHome.pages.indexOf(watchingRail));
  assert.ok(watchingRail);const watchingEpisode=watchingRail.items.find(i=>i.title==='Série teste'&&i.stamp==='T1 · E1');
  assert.ok(watchingEpisode);assert.equal(watchingEpisode.progress,0.07);
  assert.ok(personalEpisode);assert.equal(personalEpisode.image,'https://example.invalid/cover.jpg');assert.equal(personalEpisode.stamp,'T1 · E1');assert.equal(personalEpisode.text,undefined);assert.equal(personalEpisode.badge,'7%');assert.equal(personalEpisode.progress,0.07);
  rankFixture=false;const resolvedHome=await call('home');const resolvedEpisode=resolvedHome.pages.flatMap(p=>p.items).find(i=>i.title==='Série teste'&&i.stamp==='T1 · E1');assert.ok(resolvedEpisode);assert.equal(resolvedEpisode.image,'https://example.invalid/resolved-8.jpg');assert.ok(!storage.wv_native_recent_v1.includes('https://'));
  assert.ok(!storage.wv_native_history_v1.includes('https://')&&!storage.wv_native_history_v1.includes('private-ref'));
  handler.handleData({video:{info:{properties:badgeProps},data:{position:2399,duration:2400,ended:true}}});
  badgeEpisodes=await call(action(badgePlayer.items[1]));assert.equal(firstEpisode().badge,'Visto');
  rankFixture=true;const completedHome=await call('home');grid(completedHome);const completedCard=completedHome.pages.flatMap(p=>p.items).find(i=>i.title==='Série teste'&&i.stamp==='Visto');assert.ok(completedCard);assert.equal(completedCard.progress,1);const completedWatching=completedHome.pages.find(p=>p.items.some(i=>i.headline==='Continuar assistindo'));assert.ok(!completedWatching||!completedWatching.items.some(i=>i.title==='Série teste'&&i.stamp==='Visto'));rankFixture=false;
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='ANA')));
  const otherCats=await call('xseriesp0'),otherCatalog=await call(action(otherCats.items[1])),otherSeasons=await call(action(otherCatalog.items[1]));
  badgeEpisodes=await call(action(otherSeasons.items[1]));assert.equal(firstEpisode().badge,undefined);
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='B')));
  const ownCats=await call('xseriesp0'),ownCatalog=await call(action(ownCats.items[1])),ownSeasons=await call(action(ownCatalog.items[1]));
  badgeEpisodes=await call(action(ownSeasons.items[1]));assert.equal(firstEpisode().badge,'Visto');
  // Retry is bound to the original profile, playlist and licensed device.
  const retryCats=await call('xmoviep0'),retryGrid=await call(action(retryCats.items[1])),retryMovie=action(retryGrid.items.find(i=>i.title==='Ação'));
  responseOverride={path:'/api/device/xtream/play',status:503,body:{error:'fixture failure'}};const retryScreen=await call(retryMovie);grid(retryScreen);const staleRetry=action(named(retryScreen.pages[0].items,'Tentar novamente'));responseOverride=null;
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='ANA')));
  const beforeStaleRetry=requests.filter(([u])=>u.endsWith('/play')).length;
  assert.ok((await call(staleRetry)).items.some(i=>i.title.includes('expirou')));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeStaleRetry);
  pm=await call('profiles');await call(action(pm.items.find(i=>i.title==='B')));
  const finalCats=await call('xmoviep0'),finalGrid=await call(action(finalCats.items[1]));
  responseOverride={path:'/api/device/xtream/play',status:503,body:{error:'fixture failure'}};const finalError=await call(action(finalGrid.items.find(i=>i.title==='Ação')));responseOverride=null;
  const blockedRetry=action(named(finalError.pages[0].items,'Tentar novamente')),beforeBlocked=requests.filter(([u])=>u.endsWith('/play')).length;
  blocked=true;const denial=await call(blockedRetry);assert.ok(denial.items.some(i=>i.title==='Acesso bloqueado'));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,beforeBlocked);
  if(process.env.WV_MSX_VISUAL_JSON){
    blocked=false;
    responseOverride={path:'/api/device/xtream/top',body:[{kind:'movie',category:'7',id:'123',name:'Uma História Cinematográfica com um Título Excepcionalmente Longo (2026)',logo:'https://example.invalid/cover.jpg'}]};
    const longHome=await call('home');grid(longHome);visual('home-long-title',longHome);
    responseOverride=null;
  }
  console.log('MSX search, layout, playback, selection and blocked-license checks passed');
})().catch(e=>{console.error(e);process.exitCode=1});

// Cinema resume must fail closed for ambiguous native history buckets.
{
 const {historyCheckpoint}=require('./experimental/msx_cinema_native_launch.cjs');
 const scope=JSON.stringify(['device','list','rev','m3u']);
 const item={kind:'movie',seq:1,name:'Teste'},row={key:'m|1',kind:'movie',position:40,duration:100};
 const read=buckets=>historyCheckpoint({getItem:()=>JSON.stringify(buckets)},scope,'m3u',item);
 assert.equal(read([{scope,rows:[row]}]),40);
 assert.equal(read([{scope,rows:[row]},{scope,rows:[{...row,position:60}]}]),0);
 assert.equal(read([{scope,rows:[row]},{scope:JSON.stringify(['device','list','rev','m3u','other']),rows:[row]}]),40);
 assert.equal(read([{scope,rows:[row]},{scope,rows:null}]),0);
}

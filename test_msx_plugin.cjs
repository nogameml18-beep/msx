const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const server=fs.readFileSync('server.py','utf8');
const line=server.split('\n').find(l=>l.startsWith("ASSETS['plugin.html'] = "));
const html=JSON.parse(line.slice("ASSETS['plugin.html'] = ".length));
const script=html.split('<script>')[1].split('</script>')[0];
let handler, poll, blocked=false, mode='xtream', lastQuery, requests=[], refreshState='running', revM='rev-m', holdStatus=false, held=[], actions=[];
class XHR {
  open(method,url){this.url=url;}
  setRequestHeader(){}
  send(body){
    const d=JSON.parse(body);requests.push([this.url,d]);let result;
    this.status=200;
    switch(this.url){
      case '/api/device/status':result={status:blocked?'blocked':'active',catalog_v3:true,catalog_mode:mode,revision:mode==='xtream'?'rev-x':revM,code:'TEST',mac:'02:00:00:00:00:01'};break;
      case '/api/device/xtream/categories':result=[{id:'7',name:'Ação'}];break;
      case '/api/device/xtream/page':result={count:1,next:null,items:[{kind:'movie',category:'7',id:'123',name:'Ação',token:'private-ref'}]};break;
      case '/api/device/xtream/search':lastQuery=d.query;result={items:[{kind:'movie',category:'7',id:'123',name:'Ação',category_name:'Filmes'}],next:null};break;
      case '/api/device/xtream/resolve':result={token:'private-ref'};break;
      case '/api/device/xtream/play':result={url:'https://example.invalid/movie/test/123.mp4'};break;
      case '/api/device/playlists':result=[{id:'test-x',name:'Xtream',ready:true,selected:mode==='xtream'},{id:'test-m',name:'M3U',ready:true,selected:mode==='m3u'}];break;
      case '/api/device/playlists/refresh':result=mode==='xtream'?{state:'ready',mode:'xtream'}:{state:'queued',id:'job-1',playlist:'test-m'};break;
      case '/api/device/playlists/refresh-status':result={state:refreshState,count:refreshState==='running'?12:1};break;
      case '/api/device/playlists/select':mode=d.playlist==='test-m'?'m3u':'xtream';result=[];break;
      case '/api/device/catalog/summary':result={version:revM,groups:[{kind:'movie',category:'Filmes',count:1}]};break;
      case '/api/device/catalog/page':result={items:[{kind:'movie',category:'Filmes',seq:1,name:'Ação'}],next:null};break;
      case '/api/device/catalog/play':result={url:'https://example.invalid/movie/m3u/1.mp4'};break;
      default:throw Error(this.url);
    }
    this.responseText=JSON.stringify(result);if(holdStatus&&this.url.endsWith('/status'))held.push(this);else this.onload();
  }
}
vm.runInNewContext(script,{location:{protocol:'https:',host:'example.invalid'},localStorage:{getItem:()=> 'device-token',setItem(){},removeItem(){}},XMLHttpRequest:XHR,TVXPluginTools:{onReady:f=>f()},TVXInteractionPlugin:{setupHandler:h=>handler=h,init(){},executeAction(a){actions.push(a)}},setInterval:f=>{poll=f;return 1}});
function call(id){return new Promise(resolve=>handler.handleRequest(id,{},resolve));}
function action(item){return item.action.split(':interaction:')[1].split('@')[0];}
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
  let home=await call('home');assert.ok(home.items.some(i=>i.title==='Pesquisar'));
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
  refreshed=await call('refreshList');assert.ok(refreshed.items.some(i=>i.title.includes('12 itens')));assert.equal(mode,'m3u');
  refreshState='failed';refreshed=await call('refreshProgress');assert.ok(refreshed.items.some(i=>i.title.includes('preservado')));assert.equal(mode,'m3u');assert.equal(revM,'rev-m');
  refreshState='running';await call('refreshList');refreshState='ready';revM='rev-m-new';refreshed=await call('refreshProgress');assert.ok(refreshed.items.some(i=>i.title.includes('sucesso')));assert.equal(mode,'m3u');
  assert.ok(!requests.some(([url])=>url.includes('provider/connect')));

  search=await call('sk0');grid(search);assert.ok(requests.some(([url,d])=>url.endsWith('catalog/page')&&d.query==='A'));
  const oldLocal=action(search.pages[0].items.find(i=>i.title==='Ação'));assert.ok((await call(oldLocal)).items[0].action.startsWith('video:https://'));
  const priorPlays=requests.filter(([u])=>u.endsWith('/play')).length;revM='rev-m-next';let stale=await call(oldLocal);assert.ok(stale.items.some(i=>i.title.includes('expirou')));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,priorPlays);
  const switchBack=await call('lists');await call(action(switchBack.items.find(i=>i.title==='Xtream | Disponível')));assert.equal(mode,'xtream');
  search=await call('sk0');grid(search);const fresh=action(search.pages[0].items.find(i=>i.title==='Ação'));assert.notEqual(fresh,oldDirect);stale=await call(oldDirect);assert.ok(stale.items.some(i=>i.title.includes('expirou')));assert.equal(requests.filter(([u])=>u.endsWith('/play')).length,priorPlays);
  assert.ok((await call(fresh)).items[0].action.startsWith('video:https://'));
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
  // Bound the waiting queue: no unbounded remote-key backlog.
  holdStatus=true;const active=call('home');const waiting=Array.from({length:4},()=>call('settings'));
  const overflow=await call('home');assert.ok(overflow.items[0].title.includes('solicitações em andamento'));
  assert.equal(held.length,1);holdStatus=false;held.shift().onload();await active;await Promise.all(waiting);
  blocked=true;const denial=await call('search');assert.ok(denial.items.some(i=>i.title==='TV bloqueada'));
  console.log('MSX search, layout, playback, selection and blocked-license checks passed');
})().catch(e=>{console.error(e);process.exitCode=1});

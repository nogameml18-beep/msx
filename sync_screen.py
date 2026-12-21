"""Opaque, ES5-compatible progress view for authenticated catalogue synchronization."""

CSS = r"""
.wvCatalogSync{position:fixed;z-index:2147483000;top:0;right:0;bottom:0;left:0;
 display:flex;align-items:center;justify-content:center;overflow:auto;
 box-sizing:border-box;padding:12px 0;background:#080a12;color:#f5f2ff;font-family:Arial,sans-serif}
.wvCatalogSync[hidden],.wvCatalogSync [hidden]{display:none!important}
.wvCatalogSyncPanel{position:relative;display:block;flex:0 0 auto;box-sizing:border-box;
 width:560px;max-width:92%;margin:auto;padding:28px 24px;
 background:#151121;border:1px solid #3f2d59;border-radius:16px}
.wvCatalogSyncBrand{font-weight:bold;font-size:23px;color:#ede4ff;margin:0 0 18px}
.wvCatalogSyncPanel .wvCatalogSyncTitle{position:static;display:block;box-sizing:border-box;
 padding:0;margin:0 0 12px;line-height:1.23;font-size:26px;font-weight:bold;
 word-wrap:break-word}
.wvCatalogSyncStatus{font-size:16px;line-height:1.4;min-height:1.4em;margin:0 0 16px;color:#e4d9fb;word-wrap:break-word}
.wvCatalogSyncMeter{height:10px;border-radius:10px;overflow:hidden;background:#34284a}
.wvCatalogSyncBar{width:0;height:100%;background:#ae8aff}
.wvCatalogSyncPercent{display:block;height:20px;line-height:20px;margin:4px 0 14px;color:#dfcbff;text-align:right}
.wvCatalogSyncCounts{display:flex;margin:0 -4px 18px}
.wvCatalogSyncCount{flex:1 1 0;min-width:0;margin:0 4px;padding:10px 3px;
 font-size:14px;text-align:center;background:#221a34;border-radius:6px}
.wvCatalogSyncCount strong{display:block;font-size:20px;margin-bottom:4px;color:#f7efff}
.wvCatalogSyncActions{display:flex;flex-wrap:wrap;margin:-4px}
.wvCatalogSyncActions button{min-width:110px;min-height:48px;margin:4px;padding:8px 14px;
 border:1px solid #685487;border-radius:7px;background:#241a38;color:#fff;
 font:600 15px Arial,sans-serif;cursor:pointer}
.wvCatalogSyncActions button.wvCatalogSyncRetry{background:#6845ad;border-color:#9f7de7}
.wvCatalogSyncActions button:disabled{opacity:.55;cursor:default}
.wvCatalogSyncActions button:focus{outline:3px solid #fff;outline-offset:2px}
@media(max-width:420px){.wvCatalogSyncPanel{padding:20px 15px}.wvCatalogSyncPanel .wvCatalogSyncTitle{font-size:22px}
 .wvCatalogSyncCount{font-size:13px}.wvCatalogSyncCount strong{font-size:18px}}
@media(max-height:500px){.wvCatalogSyncPanel{padding-top:14px;padding-bottom:14px}
 .wvCatalogSyncBrand,.wvCatalogSyncStatus,.wvCatalogSyncCounts{margin-bottom:10px}}
"""

JS = r"""
(function(win,doc){'use strict';
var stages={
 idle:'Aguardando início da sincronização…',queued:'Aguardando sincronização…',
 checking:'Conectando ao provedor…',connecting:'Conectando ao provedor…',
 downloading:'Baixando a lista…',processing:'Organizando a lista…',
 indexing_live:'Organizando os canais ao vivo…',indexing_movies:'Organizando os filmes…',
 indexing_series:'Organizando as séries…',committing:'Finalizando a sincronização…',
 finalizing:'Finalizando a sincronização…',ready:'Lista sincronizada.',
 waiting_rate_limit:'Provedor ocupado (429). A sincronização será retomada automaticamente.',
 error:'Não foi possível sincronizar a lista.',failed:'Não foi possível sincronizar a lista.'
};
var backCodes={4:true,8:true,27:true,166:true,461:true,10009:true};
function text(value){return typeof value==='string'?value.slice(0,180):''}
function node(tag,cls,value){
 var el=doc.createElement(tag);if(cls)el.className=cls;if(value)el.textContent=value;return el
}
function finite(value){return typeof value==='number'&&isFinite(value)}
function create(opts){
 var root,panel,status,meter,bar,percent,retry,back,counters=[],previous,
   generation=0,run=null,delay=Math.max(400,Number(opts.pollMs)||1000);
 var later=opts.setTimer||win.setTimeout.bind(win),clear=opts.clearTimer||win.clearTimeout.bind(win);
 var now=opts.now||Date.now;
 function build(){
  if(root)return;
  root=node('section','wvCatalogSync');root.id='wvCatalogSync';root.hidden=true;
  root.setAttribute('role','dialog');root.setAttribute('aria-modal','true');
  root.setAttribute('aria-labelledby','wvCatalogSyncTitle');
  panel=node('div','wvCatalogSyncPanel');root.appendChild(panel);
  panel.appendChild(node('p','wvCatalogSyncBrand','WhoVision'));
  // Keep the title in normal flow, independent of the route's heading styles.
  var title=node('div','wvCatalogSyncTitle','Sincronizando lista');title.id='wvCatalogSyncTitle';
  title.setAttribute('role','heading');title.setAttribute('aria-level','1');panel.appendChild(title);
  status=node('p','wvCatalogSyncStatus');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
  panel.appendChild(status);meter=node('div','wvCatalogSyncMeter');meter.setAttribute('role','progressbar');
  meter.setAttribute('aria-label','Progresso da sincronização');meter.setAttribute('aria-valuemin','0');meter.setAttribute('aria-valuemax','100');
  bar=node('div','wvCatalogSyncBar');meter.appendChild(bar);panel.appendChild(meter);
  percent=node('span','wvCatalogSyncPercent');percent.setAttribute('aria-hidden','true');panel.appendChild(percent);
  var counts=node('div','wvCatalogSyncCounts');panel.appendChild(counts);
  ['Ao vivo','Filmes','Séries','Categorias'].forEach(function(label){
   var group=node('div','wvCatalogSyncCount'),number=node('strong','', '—');group.appendChild(number);
   group.appendChild(node('span','',label));counts.appendChild(group);counters.push(number)
  });
  var actions=node('div','wvCatalogSyncActions');panel.appendChild(actions);
  retry=node('button','wvCatalogSyncRetry','Tentar novamente');retry.type='button';retry.hidden=true;
  retry.onclick=function(){if(run&&run.failed&&!retry.disabled&&remaining(run)===0){
   var current=run;current.failed=false;current.failures=0;
   current.id='';current.revision=null;current.progress=null;current.counts={};
   current.last=null;current.retry=true;show(current,null);issue(current,'start')}};
  actions.appendChild(retry);
  back=node('button','','Voltar');back.type='button';back.onclick=onBack;actions.appendChild(back);
  (opts.mount||doc.body).appendChild(root);
  if(opts.captureKeys!==false)win.addEventListener('keydown',key,true)
 }
 function focus(target){try{target.focus({preventScroll:true})}catch(e){target.focus()}}
 function key(e){
  if(!run||!root||root.hidden)return;
  var k=e.key,code=e.keyCode||e.which,controls=root.contains(doc.activeElement);
  var goBack=backCodes[code]||k==='Escape'||k==='BrowserBack'||k==='GoBack'||k==='Backspace';
  var change=/^Arrow(Up|Down|Left|Right)$/.test(k||'')||code>=37&&code<=40||k==='Tab'||code===9;
  var accept=k==='Enter'||code===13;
  if(goBack||change||accept||!controls){
   e.preventDefault();e.stopImmediatePropagation();
   if(goBack){if(!e.repeat)onBack();return}
   if(change){focus(!retry.hidden&&!retry.disabled&&doc.activeElement!==retry?retry:back);return}
   if(accept&&!e.repeat){if(!retry.hidden&&doc.activeElement===retry){if(!retry.disabled)retry.click()}else back.click()}
  }
 }
 function clearCountdown(current){
  if(current.countdown!=null){clear(current.countdown);current.countdown=null}
 }
 function remaining(current){return Math.max(0,Math.ceil(((current.deadline||0)-now())/1000))}
 function updateCountdown(current,stage,label){
  clearCountdown(current);
  function refresh(){
   current.countdown=null;
   if(!isCurrent(current)||root.hidden)return;
   var left=remaining(current),next=label;
   if(stage==='waiting_rate_limit'){
    next=left?'Provedor ocupado (429). Retomando automaticamente em '+left+' s…':
      'Provedor ocupado (429). Retomando a sincronização…'
   }else if(left){next=label+' Próxima tentativa em '+left+' s.'}
   if(status.textContent!==next)status.textContent=next;
   retry.disabled=!retry.hidden&&left>0;
   if(retry.disabled&&doc.activeElement===retry)focus(back);
   if(left)current.countdown=later(refresh,Math.max(1,Math.min(1000,current.deadline-now()-(left-1)*1000)))
  }
  refresh()
 }
 function show(current,result){
  var first=!root||root.hidden;build();
  if(first){previous=doc.activeElement;root.hidden=false}
  var stage=result&&result.stage||'connecting',counts=result&&result.counts||{};
  var error=stage==='error'||stage==='failed',waiting=stage==='waiting_rate_limit';
  var label=error?(text(result.error_message)||stages.error):(text(result&&result.stage_label)||stages[stage]||stages.connecting);
  var fallback=error&&text(result.fallback_revision)&&(result.error_code==='storage'||result.error_code==='catalog_capacity');
  if(fallback){
   counts=result.fallback_counts||{};
   label=(result.error_code==='storage'?'Não houve espaço para atualizar.':'A lista excedeu o limite de sincronização.')+
     ' A lista anterior continua disponível.'
  }else if(error&&(result.error_code==='http_429'||result.error_code==='upstream_429')){
   // The backend label is usable alone by legacy callers; this view owns its
   // live countdown and must not append it to a stale server countdown.
   label='O provedor limitou os pedidos (429).'
  }
  var seconds=result&&result.retry_after_seconds;
  if(error||waiting){
   if(finite(seconds))current.deadline=now()+Math.max(0,Math.ceil(seconds))*1000;
  }else current.deadline=0;
  var requested=result&&result.progress;
  if(stage==='ready')current.progress=100;
  else if(finite(requested))current.progress=Math.max(current.progress||0,Math.max(0,Math.min(99,Math.floor(requested))));
  var shown=finite(current.progress)?current.progress:null;
  if(shown===null){meter.removeAttribute('aria-valuenow');meter.setAttribute('aria-valuetext','Em andamento')}
  else {meter.setAttribute('aria-valuenow',String(shown));meter.removeAttribute('aria-valuetext')}
  bar.style.width=(shown===null?0:shown)+'%';percent.textContent=shown===null?'':shown+'%';
  ['live','movies','series','categories'].forEach(function(key,index){
   var value=counts[key];
   if(!fallback){
    if(!finite(value)&&finite(result&&result[key]))value=result[key];
    if(finite(value)&&value>=0)current.counts[key]=value;
    value=current.counts[key]
   }
   // Fallback counts only belong to the previous published revision, never
   // fill blanks with the failed job's partial counters (or mutate them).
   counters[index].textContent=finite(value)&&value>=0?String(Math.floor(value)):'—'
  });
  var hadRetry=!retry.hidden;
  retry.hidden=!error;updateCountdown(current,stage,label);
  if(error&&(!hadRetry||first))focus(retry.disabled?back:retry);
  else if(first||hadRetry&&!error)focus(back)
 }
 function settle(current,outcome,result){
  clearCountdown(current);
  if(current.paint!=null){clear(current.paint);current.paint=null}
  if(current.timer!=null){clear(current.timer);current.timer=null}
  if(run===current){
   run=null;
   if(root){root.hidden=true;if(previous&&doc.documentElement.contains(previous)&&previous!==doc.body)focus(previous)}
   previous=null
  }
  current.resolve({outcome:outcome,status:result||null})
 }
 function onBack(){
  if(!run)return false;
  settle(run,'back',run.last);if(opts.onBack)opts.onBack();return true
 }
 function isCurrent(current){return run===current&&current.generation===generation}
 function schedule(current,kind){
  if(!isCurrent(current))return;
  current.timer=later(function(){current.timer=null;issue(current,kind)},delay)
 }
 function issue(current,kind){
  if(!isCurrent(current))return;
  var payload={},base=current.payload;
  Object.keys(base).forEach(function(k){payload[k]=base[k]});
  if(kind==='start'&&current.retry)payload.refresh=true;
  if(kind==='status')delete payload.refresh;
  Promise.resolve().then(function(){if(isCurrent(current))return opts.request(kind,payload)}).then(function(result){
   if(!isCurrent(current))return;
   if(!result||typeof result!=='object')throw Error('Invalid sync status');
   var id=text(result.sync_id)||(finite(result.sync_id)?String(result.sync_id):''),revision=result.sync_revision;
   var changedJob=!!(current.id&&id&&current.id!==id);
   if(!changedJob&&kind==='status'&&finite(current.revision)&&finite(revision)&&revision<current.revision){
    if(++current.stale>=4)throw Error('Stale sync status');
    schedule(current,'status');return
   }
   if(result.managed===false){settle(current,'unmanaged',result);return}
   var stage=result.stage||result.state;
   if(typeof stage!=='string'||!Object.prototype.hasOwnProperty.call(stages,stage))throw Error('Unknown sync stage');
   if(!result.stage){
    var normalized={};Object.keys(result).forEach(function(k){normalized[k]=result[k]});normalized.stage=stage;result=normalized
   }
   // Status describes the server's current authorized selection. A new
   // job is not stale solely because its identifier differs.
   if(changedJob){current.progress=null;current.revision=null;current.counts={};current.deadline=0}
   current.id=id||current.id;if(finite(revision)||typeof revision==='string')current.revision=revision;
   current.failures=0;current.stale=0;current.last=result;
   if(stage==='ready'){if(root&&!root.hidden)show(current,result);settle(current,'ready',result);return}
   show(current,result);
   if(stage==='error'||stage==='failed'){current.failed=true;return}
   schedule(current,'status')
  }).catch(function(error){
   if(!isCurrent(current))return;
   var code=error&&(error.status||error.code),last=current.last||{};
   if((!code||code===429||code>=500)&&++current.failures<3&&current.stale<4){
    if(last.stage!=='waiting_rate_limit')show(current,{stage:last.stage||'connecting',stage_label:'Conexão instável. Tentando novamente…',counts:last.counts});
    schedule(current,kind);return
   }
   current.failed=true;
   show(current,{stage:'error',counts:last.counts,error_message:code===401||code===403?
    'Sessão indisponível. Volte e verifique a conexão do aparelho.':'Não foi possível consultar a sincronização. Tente novamente.'})
  })
 }
 function start(payload){
  if(run)settle(run,'superseded',run.last);
  var prior=++generation;
  return new Promise(function(resolve){
   var current={generation:prior,payload:payload||{},resolve:resolve,progress:null,counts:{},failures:0,stale:0,last:null};
   run=current;
   // Delay painting the initial lookup to avoid flashing a screen over warm
   // boots or legacy sources. Pending jobs themselves display immediately.
   current.paint=later(function(){current.paint=null;if(isCurrent(current)&&!current.last)show(current,null)},220);
   issue(current,'start')
  })
 }
 return {start:start,back:onBack,active:function(){return !!run},
  cancel:function(){if(run)settle(run,'superseded',run.last)},
  destroy:function(){if(run)settle(run,'superseded');if(root&&root.parentNode)root.parentNode.removeChild(root);
   if(root&&opts.captureKeys!==false)win.removeEventListener('keydown',key,true);root=null;counters=[]}}
}
win.WvSyncScreen={create:create};
})(window,document);
"""


def apply(html):
    """Load before entry/Back handlers and share the same UI across TV and Mobile."""
    if html.count("</head>") != 1:
        raise ValueError("Sync screen HTML head anchor changed")
    return html.replace("</head>", "<style>" + CSS + "</style><script>" + JS + "</script></head>", 1)

"""Opaque, ES5-compatible progress view for authenticated catalogue synchronization."""

CSS = r"""
.wvEntryPreview{box-sizing:border-box;margin:0 auto;padding:8px 2% 30px;
 color:#f7f2ff;background:#070910;border:0;min-height:260px}
.wvEntryPreviewStatus{display:flex;align-items:center;min-height:40px;margin:0 0 6px;
 color:#cfcae1;font-size:13px;line-height:1.4}
.wvPreviewSignal{width:7px;height:7px;flex:0 0 7px;background:#b88cff;border-radius:50%;margin-right:8px}
.wvEntryPreviewStatus>span:nth-child(2){flex:1 1 auto}
.wvEntryPreviewStatus button{flex:0 0 auto;margin-left:8px;padding:6px 10px;min-height:36px;
 background:#171324;border:1px solid #49405f;color:#e9ddff;border-radius:6px;font-size:13px}
.wvPreviewHero{position:relative;display:flex;align-items:flex-end;isolation:isolate;box-sizing:border-box;
 min-height:220px;overflow:hidden;padding:24px 18px;margin:0 0 20px;
 background:#101019;background:linear-gradient(105deg,#141022 0%,#0b0d18 70%,#251b3c 100%)}
.wvPreviewHeroCopy{position:relative;z-index:1;width:72%;text-shadow:0 2px 8px #070910}
.wvPreviewEyebrow{font-size:11px;font-weight:bold;letter-spacing:2px;color:#c6a6fa;margin-bottom:8px}
.wvEntryPreview .wvPreviewHero h1{position:static;font-size:30px;line-height:1.1;margin:0 0 8px;
 padding:0;white-space:normal;word-wrap:break-word;color:#fff}
.wvPreviewHero p{font-size:14px;color:#ded6eb;line-height:1.4;margin:0}
.wvPreviewHeroArt{position:absolute;right:0;top:0;width:65%;height:100%;object-fit:cover;opacity:.85}
.wvPreviewHero:after{position:absolute;content:'';top:0;right:0;bottom:0;left:0;
 background:linear-gradient(90deg,#101019 12%,rgba(16,16,25,.97) 35%,rgba(16,16,25,.12) 100%),linear-gradient(0deg,rgba(7,9,16,.75),transparent 50%);
 pointer-events:none;z-index:0}
.wvEntryPreviewSection{margin:0 0 20px;position:relative}
.wvEntryPreviewSection h2{font-size:20px;margin:0 0 10px;color:#f5f1fc;position:static}
.wvPreviewRail{display:flex;overflow-x:auto;overflow-y:hidden;list-style:none;padding:4px 4px 10px;margin:0;
 -webkit-overflow-scrolling:touch;scrollbar-width:thin}
.wvPreviewRail li{flex:0 0 140px;width:140px;margin:0 12px 0 0;min-width:0;box-sizing:border-box}
.wvPreviewPosterFace{position:relative;width:140px;height:210px;overflow:hidden;
 background:#171525;border-radius:7px;display:flex;align-items:center;justify-content:center}
.wvPreviewPosterFace img{display:block;position:absolute;top:0;left:0;width:140px;height:210px;object-fit:cover}
.wvPreviewTitleText{padding:12px;font-size:15px;text-align:center;color:#d9cfee;word-wrap:break-word}
.wvPreviewTitleOnly .wvPreviewPosterFace{background:linear-gradient(150deg,#211a32,#10101a)}
.wvPreviewCaption{display:block;margin:7px 0 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
 font-size:13px;color:#d8d4e2}
.wvPreviewRail:focus,.wvEntryPreviewStatus button:focus{outline:4px solid #b88cff;outline-offset:2px}
body.wv-entry-preview #searchShortcut,body.wv-entry-preview #profileShortcut{display:none!important}
body.wv-entry-preview #topNav [data-nav=sport],body.wv-entry-preview #mobileNav [data-nav=sport]{
 opacity:.5;pointer-events:none}
@media(min-width:900px){.wvPreviewHero{min-height:245px;padding:28px 24px;}
 .wvEntryPreview .wvPreviewHero h1{font-size:38px}.wvPreviewHeroCopy{width:64%}}
@media(max-width:600px){.wvEntryPreview{padding:6px 0 24px}
 .wvPreviewHero{min-height:205px;padding:18px 12px}.wvPreviewHeroCopy{width:76%}
 .wvEntryPreview .wvPreviewHero h1{font-size:24px}.wvEntryPreviewSection h2{font-size:17px}
 .wvPreviewRail li{flex:0 0 98px;width:98px;margin-right:9px}
 .wvPreviewPosterFace,.wvPreviewPosterFace img{width:98px;height:147px}
 .wvPreviewTitleText{font-size:12px;padding:8px}.wvPreviewCaption{font-size:12px}}
.wvCatalogSync{position:fixed;z-index:2147483000;top:0;right:0;bottom:0;left:0;
 display:flex;align-items:center;justify-content:center;overflow:auto;
 box-sizing:border-box;padding:16px 0;background:#080a12;
 background:#080a12 radial-gradient(ellipse at 50% 45%,#241636 0%,#110c1c 48%,#080a12 78%);
 color:#f7f2ff;font-family:Arial,sans-serif}
.wvCatalogSync[hidden],.wvCatalogSync [hidden]{display:none!important}
.wvCatalogSync:focus{outline:none}
.wvCatalogSyncPanel{position:relative;display:block;flex:0 0 auto;box-sizing:border-box;
 width:460px;max-width:92%;margin:auto;padding:24px 26px;text-align:center;
 border:1px solid transparent;border-radius:0;background:transparent}
.wvCatalogSyncPanel:before{content:"WhoVision";display:block;margin:0 auto 30px;font-size:38px;font-weight:bold;font-style:italic;letter-spacing:-2px;color:#e6d5ff}
.wvCatalogSyncHeader{position:static;display:block;box-sizing:border-box;width:100%;margin:0 0 10px}
.wvCatalogSyncAvatar{display:block;box-sizing:border-box;width:38px;height:38px;
 margin:0 auto 8px;border-radius:50%;border:1px solid #b882ff;
 background:#302046;font:bold 16px/36px Arial,sans-serif;color:#fff;text-align:center}
.wvCatalogSyncBrand{font-weight:bold;font-size:15px;line-height:1.2;color:#f5eeff;
 margin:0 0 12px;word-wrap:break-word}
.wvCatalogSyncHeader .wvCatalogSyncTitle{position:static;display:block;box-sizing:border-box;
 padding:0;margin:0;font-size:21px;line-height:1.25;font-weight:bold;word-wrap:break-word}
.wvCatalogSyncSpinner{display:block;width:18px;height:18px;box-sizing:border-box;margin:0 auto 8px;
 border:2px solid #51406a;border-top-color:#d0a9ff;border-radius:50%;animation:wvCatalogSpin 1s linear infinite}
@keyframes wvCatalogSpin{to{transform:rotate(360deg)}}
.wvCatalogSyncError .wvCatalogSyncSpinner{display:none}
body.perf-lite .wvCatalogSyncSpinner,body.wv-light-motion .wvCatalogSyncSpinner{animation:none}
.wvCatalogSyncStatus{font-size:15px;line-height:1.4;min-height:1.4em;margin:0 0 12px;
 color:#e2d5f6;word-wrap:break-word}
.wvCatalogSyncMeter{position:relative;width:260px;max-width:100%;height:3px;margin:auto;
 border-radius:3px;overflow:hidden;background:#3b2f52;text-align:left}
.wvCatalogSyncBar{height:100%;background:#b88cff}
.wvCatalogSyncIndeterminate .wvCatalogSyncBar{width:28%;transform:translateX(0);
 animation:wvCatalogSweep 1.5s ease-in-out infinite alternate}
.wvCatalogSyncMeter:not(.wvCatalogSyncIndeterminate) .wvCatalogSyncBar{transition:width .18s ease}
@keyframes wvCatalogSweep{from{transform:translateX(0)}to{transform:translateX(257%)}}
.wvCatalogSyncPercent{display:block;min-height:16px;margin:6px 0 0;
 color:#cfb7f0;font-size:12px;line-height:16px;font-variant-numeric:tabular-nums}
.wvCatalogSyncSession{display:inline-block;max-width:100%;box-sizing:border-box;
 margin:8px auto 0;padding:5px 10px;border:1px solid #51406b;border-radius:24px;
 background:#241831;color:#eadcfb;font-size:12px;line-height:1.25;word-wrap:break-word}
.wvCatalogSyncCounts{position:absolute;overflow:hidden;width:1px;height:1px;
 margin:-1px;padding:0;border:0;clip:rect(0,0,0,0);white-space:nowrap}
.wvCatalogSyncActions{display:flex;justify-content:center;flex-wrap:wrap;margin:12px -4px -4px}
.wvCatalogSyncActions button{min-width:110px;min-height:44px;margin:4px;padding:8px 14px;
 border:1px solid #685487;border-radius:7px;background:#241a38;color:#fff;
 font:600 15px Arial,sans-serif;cursor:pointer}
.wvCatalogSyncActions button.wvCatalogSyncRetry{background:#6845ad;border-color:#9f7de7}
.wvCatalogSyncActions button:disabled{opacity:.55;cursor:default}
.wvCatalogSyncActions button:focus{outline:3px solid #fff;outline-offset:2px}
.wvCatalogSyncError .wvCatalogSyncIndeterminate .wvCatalogSyncBar{display:none}
@media(max-width:420px),(max-height:500px){.wvCatalogSyncPanel{padding:16px 14px}
 .wvCatalogSyncAvatar{width:38px;height:38px;font-size:16px;line-height:36px;margin-bottom:8px}
 .wvCatalogSyncBrand{font-size:15px;margin-bottom:12px}}
@media(prefers-reduced-motion:reduce){
 .wvCatalogSyncSpinner,.wvCatalogSyncIndeterminate .wvCatalogSyncBar{animation:none}
 .wvCatalogSyncMeter:not(.wvCatalogSyncIndeterminate) .wvCatalogSyncBar{transition:none}}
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
 var root,panel,avatar,brand,status,meter,bar,percent,session,actions,retry,back,counters=[],previous,
   generation=0,run=null,delay=Math.max(400,Number(opts.pollMs)||1000);
 var later=opts.setTimer||win.setTimeout.bind(win),clear=opts.clearTimer||win.clearTimeout.bind(win);
 var now=opts.now||Date.now;
 function build(){
  if(root)return;
  root=node('section','wvCatalogSync');root.id='wvCatalogSync';root.hidden=true;
  root.setAttribute('role','dialog');root.setAttribute('aria-modal','true');root.tabIndex=-1;
  root.setAttribute('aria-labelledby','wvCatalogSyncTitle');
  panel=node('div','wvCatalogSyncPanel');root.appendChild(panel);
  avatar=node('span','wvCatalogSyncAvatar','W');avatar.setAttribute('aria-hidden','true');panel.appendChild(avatar);
  var header=node('div','wvCatalogSyncHeader');panel.appendChild(header);
  brand=node('div','wvCatalogSyncBrand','WhoVision');header.appendChild(brand);
  // Keep the title in normal flow, independent of the route's heading styles.
  var title=node('div','wvCatalogSyncTitle','Sincronizando lista');title.id='wvCatalogSyncTitle';
  title.setAttribute('role','heading');title.setAttribute('aria-level','1');header.appendChild(title);
  var spinner=node('span','wvCatalogSyncSpinner');spinner.setAttribute('aria-hidden','true');panel.appendChild(spinner);
  status=node('p','wvCatalogSyncStatus');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
  panel.appendChild(status);meter=node('div','wvCatalogSyncMeter');meter.setAttribute('role','progressbar');
  meter.setAttribute('aria-label','Progresso da sincronização');meter.setAttribute('aria-valuemin','0');meter.setAttribute('aria-valuemax','100');
  bar=node('div','wvCatalogSyncBar');meter.appendChild(bar);panel.appendChild(meter);
  percent=node('span','wvCatalogSyncPercent');percent.setAttribute('aria-hidden','true');panel.appendChild(percent);
  session=node('p','wvCatalogSyncSession');session.hidden=true;panel.appendChild(session);
  var counts=node('div','wvCatalogSyncCounts');counts.setAttribute('aria-label','Itens da lista');panel.appendChild(counts);
  ['Ao vivo','Filmes','Séries','Categorias'].forEach(function(label){
   var group=node('div','wvCatalogSyncCount'),number=node('strong','', '—');
   group.appendChild(node('span','',label+': '));group.appendChild(number);counts.appendChild(group);counters.push(number)
  });
  actions=node('div','wvCatalogSyncActions');actions.hidden=true;panel.appendChild(actions);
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
   if(actions.hidden){focus(root);return}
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
 function updatePresentation(){
  var info={};
  try{if(typeof opts.presentation==='function')info=opts.presentation()||{}}catch(ignore){}
  var profile=text(info.profileName).trim().slice(0,48),label=text(info.sessionLabel).trim().slice(0,64);
  var mark=profile?profile.split(/\s+/).slice(0,2).map(function(word){
   // Avoid drawing half of a UTF-16 surrogate pair as a profile monogram.
   return /^[\uD800-\uDBFF][\uDC00-\uDFFF]/.test(word)?word.slice(0,2):word.charAt(0)
  }).join('').toUpperCase():'W';
  var index=info.profileAvatar,icon=profile&&typeof index==='number'&&index%1===0&&index>=0&&index<6;
  if(icon)mark=['✦','●','◆','▲','♥','★'][index];
  if(avatar.textContent!==mark)avatar.textContent=mark;
  avatar.style.backgroundColor=icon?['#7442ba','#286f9b','#ad4279','#258678','#aa6a28','#5a58b6'][index]:'';
  if(brand.textContent!==(profile||'WhoVision'))brand.textContent=profile||'WhoVision';
  if(session.textContent!==label)session.textContent=label;
  session.hidden=!label
 }
 function show(current,result){
  var first=!root||root.hidden;build();
  if(first){previous=doc.activeElement;root.hidden=false}
  updatePresentation();
  var stage=result&&result.stage||'connecting',counts=result&&result.counts||{};
  var error=stage==='error'||stage==='failed',waiting=stage==='waiting_rate_limit';
  var label=error?(text(result.error_message)||stages.error):(text(result&&result.stage_label)||stages[stage]||stages.connecting);
  if(error&&/\(429\)/.test(label))label=label.replace(/\s*Tente novamente em \d+\s*s\.?$/,'');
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
  meter.className='wvCatalogSyncMeter'+(shown===null?' wvCatalogSyncIndeterminate':'');
  root.className='wvCatalogSync'+(error?' wvCatalogSyncError':'');
  bar.style.width=shown===null?'':shown+'%';percent.textContent=shown===null?'':shown+'%';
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
  var hadActions=!actions.hidden;
  actions.hidden=!error;retry.hidden=!error;updateCountdown(current,stage,label);
  if(error&&(!hadActions||first))focus(retry.disabled?back:retry);
  else if(first||hadActions&&!error)focus(root)
 }
 function settle(current,outcome,result){
  clearCountdown(current);
  if(current.paint!=null){clear(current.paint);current.paint=null}
  if(current.timer!=null){clear(current.timer);current.timer=null}
  if(current.entryTimer!=null){clear(current.entryTimer);current.entryTimer=null}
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
   if(stage==='error'||stage==='failed'){
    if(current.settleFailure||current.silent&&(result.error_code==='http_429'||result.error_code==='upstream_429')){settle(current,'error',result);return}
    show(current,result);current.failed=true;return
   }
   if(!current.silent)show(current,result);
   schedule(current,'status')
  }).catch(function(error){
   if(!isCurrent(current))return;
   var code=error&&(error.status||error.code),last=current.last||{};
   if((!code||code===429||code>=500)&&++current.failures<3&&current.stale<4){
    if(!current.silent&&last.stage!=='waiting_rate_limit')show(current,{stage:last.stage||'connecting',stage_label:'Conexão instável. Tentando novamente…',counts:last.counts});
    schedule(current,kind);return
   }
   var failure={stage:'error',counts:last.counts,error_message:code===401||code===403?
    'Sessão indisponível. Volte e verifique a conexão do aparelho.':'Não foi possível consultar a sincronização. Tente novamente.'};
   if(current.silent){settle(current,'error',failure);return}
   current.failed=true;show(current,failure)
  })
 }
 function start(payload,options){
  if(run)settle(run,'superseded',run.last);
  var prior=++generation;
  return new Promise(function(resolve){
   var current={generation:prior,payload:payload||{},resolve:resolve,silent:!!(options&&options.silent),settleFailure:!!(options&&options.settleFailure),progress:null,counts:{},failures:0,stale:0,last:null};
   run=current;
   if(options&&finite(options.timeoutMs)){
    current.entryTimer=later(function(){
     if(!isCurrent(current))return;
     var result=current.last;
     if(result&&current.deadline&&finite(result.retry_after_seconds)){
      var adjusted={};Object.keys(result).forEach(function(k){adjusted[k]=result[k]});
      adjusted.retry_after_seconds=remaining(current);result=adjusted
     }
     settle(current,'deadline',result)
    },Math.max(0,Math.min(7000,options.timeoutMs)))
   }
   // Delay painting the initial lookup to avoid flashing a screen over warm
   // boots or legacy sources. Pending jobs themselves display immediately.
   if(!current.silent)current.paint=later(function(){current.paint=null;if(isCurrent(current)&&!current.last)show(current,null)},220);
   issue(current,'start')
  })
 }
 return {start:start,back:onBack,active:function(){return !!run},
  background:function(){return !!(run&&run.silent&&(!root||root.hidden))},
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

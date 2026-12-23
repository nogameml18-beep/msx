"""The server's /tv OTA UI, activated only by a direct Android build."""

STYLE = """
#wvAndroidUpdate [hidden]{display:none!important}
#wvAndroidUpdateStatus{color:#ded1ff;overflow-wrap:break-word}
#wvAndroidUpdateProgress{width:100%;accent-color:#9858ff}
#wvAndroidUpdateInstall{min-height:48px;text-align:center;font-weight:700}
#wvAndroidUpdateInstall:focus{outline:3px solid white;outline-offset:3px}
#wvOtaPrompt{position:fixed;top:0;right:0;bottom:0;left:0;z-index:250000;
 display:flex;align-items:center;justify-content:center;padding:20px;background:rgba(5,4,10,.82)}
#wvOtaPrompt .wvOtaCard{box-sizing:border-box;width:100%;max-width:440px;max-height:90%;
 overflow-y:auto;background:#191322;color:#f7f5fd;border:1px solid #594478;
 border-radius:18px;padding:24px;font-size:15px;box-shadow:0 14px 40px rgba(0,0,0,.4)}
#wvOtaPrompt h2{font-size:24px;line-height:1.2;margin:12px 0;color:#fff}
#wvOtaPrompt p{white-space:pre-wrap;overflow-wrap:break-word;color:#d7c9e9;line-height:1.45}
#wvOtaPrompt .wvOtaActions{display:flex;flex-wrap:wrap;margin-top:16px}
#wvOtaPrompt .wvOtaActions button{flex:1 1 110px;min-height:46px;margin:4px;border-radius:10px;font-size:14px}
#wvOtaPrompt button:focus{outline:3px solid #d6b7ff;outline-offset:2px}
#wvOtaPrompt progress{width:100%;accent-color:#ad77ff}
#wvOtaPrompt [hidden]{display:none!important}
#wvOtaPrompt .wvOtaBadge{color:#cfa7ff;font-size:13px;font-weight:bold;letter-spacing:.06em}

"""

SCRIPT = r"""
/* BEGIN ANDROID OTA */
window.WhoVisionServerUpdateUi=true;
var wvOta={busy:false,release:null,message:'',progress:null,watching:false,installing:false,
 lastAuto:0,prompted:0,autoPending:false,focus:null,autoTimer:0,watchdog:0};
function wvOtaArmWatchdog(ms){
 if(typeof setTimeout!=='function')return;
 if(typeof clearTimeout==='function')clearTimeout(wvOta.watchdog);
 wvOta.watchdog=setTimeout(function(){
  if(!wvOta.installing)return;
  // Native callback never arrived: free busy so the user can retry
  // instead of leaving the update wedged until the app restarts.
  wvOta.busy=wvOta.installing=false;wvOta.progress=null;
  wvOta.message='A atualização não respondeu. Confira a conexão e tente novamente.';
  wvOtaPaint()
 },ms)
}
function wvOtaCode(value){
 return typeof value==='number'&&isFinite(value)&&Math.floor(value)===value&&value>0&&value<=2100000000
}
function wvOtaVersion(){
 if(wvMsxHost||window!==window.top)return null;
 try{
  var bridge=window.WhoVisionNative,info=bridge&&bridge.getAppVersion();
  if(info&&info.selfUpdateEnabled===true&&wvOtaCode(info.versionCode)&&
    typeof info.versionName==='string'&&info.versionName&&info.versionName.length<=80)return info
 }catch(ignore){}
 return null
}
function wvOtaRelease(data,installed){
 if(!data||data.available!==true||typeof data.updateAvailable!=='boolean'||
    !wvOtaCode(data.latestVersionCode))throw Error('version');
 if(!data.updateAvailable&&data.latestVersionCode<=installed)return null;
 var url=data.apkUrl,sha=data.sha256,name=data.latestVersionName;
 if(!data.updateAvailable||data.latestVersionCode<=installed||typeof url!=='string'||url.length>4096||
    !/^https:\/\//.test(url)||/[\s\\]/.test(url)||typeof sha!=='string'||
    (sha&&!/^[a-f0-9]{64}$/i.test(sha))||typeof name!=='string'||!name||name.length>80)throw Error('release');
 var parsed=new URL(url);
 if(parsed.username||parsed.password||parsed.hash||!parsed.hostname)throw Error('release url');
 return {url:url,sha:sha,name:name,code:data.latestVersionCode,notes:typeof data.notes==='string'?data.notes.slice(0,4000):''}
}
function wvOtaPaint(){
 var prompt=$('wvOtaPrompt');
 if(prompt){
  $('wvOtaPromptStatus').textContent=wvOta.message;
  var pbar=$('wvOtaPromptProgress');pbar.hidden=wvOta.progress===null;
  if(wvOta.progress===null)pbar.removeAttribute('value');else pbar.value=wvOta.progress;
  $('wvOtaPromptInstall').disabled=wvOta.busy;
  $('wvOtaPromptLater').textContent=wvOta.installing?'Fechar':'Agora não';
 }
 var status=$('wvAndroidUpdateStatus'),notes=$('wvAndroidUpdateNotes'),bar=$('wvAndroidUpdateProgress');
 if(!status)return;
 status.textContent=wvOta.message;
 notes.textContent=wvOta.release?wvOta.release.notes:'';
 notes.hidden=!notes.textContent;
 bar.hidden=wvOta.progress===null;
 if(wvOta.progress===null)bar.removeAttribute('value');else bar.value=wvOta.progress;
 $('wvAndroidUpdateCheck').setAttribute('aria-disabled',String(wvOta.busy));
 var install=$('wvAndroidUpdateInstall');install.hidden=!wvOta.release;
 install.setAttribute('aria-disabled',String(wvOta.busy))
}
function wvOtaCheck(versionCode,automatic){
 if(wvOta.busy)return;
 wvOta.busy=true;wvOta.release=null;wvOta.progress=null;
 wvOta.message='Buscando atualizações…';wvOtaPaint();
 var finished=false;
 function finish(body){
  if(finished)return;finished=true;wvOta.busy=false;
  try{
   wvOta.release=wvOtaRelease(body,versionCode);
   wvOta.message=wvOta.release?'Nova versão disponível: '+wvOta.release.name:
     'Seu aplicativo já está na versão mais recente';
  }catch(ignore){
   wvOta.release=null;wvOta.message='Não foi possível buscar atualizações. Tente novamente.'
  }
  wvOtaPaint();
  if(automatic&&wvOta.release)wvOtaMaybePrompt()
 }
 try{
  var request=new XMLHttpRequest();
  request.open('GET','/api/android/version?versionCode='+versionCode,true);
  request.timeout=6500;
  request.onload=function(){
   var data=null;
   if(request.status===200)try{data=JSON.parse(request.responseText)}catch(ignore){}
   finish(data)
  };
  request.onerror=request.onabort=request.ontimeout=function(){finish(null)};
  request.send()
 }catch(ignore){finish(null)}
}
function wvOtaListen(){
 if(!wvOta.watching&&typeof document!=='undefined'){
  wvOta.watching=true;document.addEventListener('whovision-update-status',wvOtaStatus)
 }
}
function wvOtaClose(){
 var modal=$('wvOtaPrompt');
 if(!modal)return false;
 if(modal.parentNode)modal.parentNode.removeChild(modal);
 if(wvOta.focus&&wvOta.focus.isConnected&&typeof wvOta.focus.focus==='function'){
  try{wvOta.focus.focus({preventScroll:true})}catch(ignore){wvOta.focus.focus()}
 }
 wvOta.focus=null;
 return true
}
function wvOtaMaybePrompt(){
 var release=wvOta.release;
 if(!release||wvOta.prompted===release.code||$('wvOtaPrompt')||!wvOtaVersion())return;
 // Never interrupt an active film or full-screen live stream.
 if(typeof playing!=='undefined'&&playing){
  clearTimeout(wvOta.autoTimer);wvOta.autoTimer=setTimeout(wvOtaMaybePrompt,2000);return
 }
 wvOta.prompted=release.code;wvOta.focus=document.activeElement;
 wvOtaListen();
 var overlay=el('div','');overlay.id='wvOtaPrompt';
 var card=el('section','wvOtaCard');card.setAttribute('role','dialog');
 card.setAttribute('aria-modal','true');card.setAttribute('aria-labelledby','wvOtaPromptTitle');
 card.appendChild(el('div','wvOtaBadge','WHOVISION · ATUALIZAÇÃO'));
 var title=el('h2','','Nova versão disponível');title.id='wvOtaPromptTitle';card.appendChild(title);
 card.appendChild(el('p','','A versão '+release.name+' está pronta. Deseja atualizar agora?'));
 if(release.notes)card.appendChild(el('p','',release.notes.slice(0,600)));
 var status=el('p','');status.id='wvOtaPromptStatus';status.setAttribute('role','status');card.appendChild(status);
 var bar=el('progress','');bar.id='wvOtaPromptProgress';bar.max=100;bar.hidden=true;
 bar.setAttribute('aria-label','Progresso da atualização');card.appendChild(bar);
 var actions=el('div','wvOtaActions');
 var later=btn('Agora não',wvOtaClose);later.id='wvOtaPromptLater';actions.appendChild(later);
 var update=btn('Atualizar agora',wvOtaInstall,'primary');update.id='wvOtaPromptInstall';actions.appendChild(update);
 card.appendChild(actions);overlay.appendChild(card);document.body.appendChild(overlay);
 later.focus();wvOtaPaint()
}
function wvOtaAutoStart(){
 var installed=wvOtaVersion();
 if(!installed||installed.serverUpdateUi!==true||
    typeof window.WhoVisionNative.downloadAndInstallUpdate!=='function'||wvOta.busy||$('wvOtaPrompt'))return;
 var now=Date.now();
 if(wvOta.lastAuto&&now-wvOta.lastAuto<120000)return;
 wvOta.lastAuto=now;wvOtaListen();wvOtaCheck(installed.versionCode,true)
}
function wvOtaInstall(){
 if(wvOta.busy||!wvOta.release||!wvOtaVersion())return;
 wvOta.busy=wvOta.installing=true;wvOta.progress=0;wvOta.message='Iniciando download…';wvOtaPaint();
 wvOtaArmWatchdog(90000);
 try{
  if(window.WhoVisionNative.downloadAndInstallUpdate(wvOta.release.url,wvOta.release.sha)!==true)throw Error('installer')
 }catch(ignore){wvOtaStatus({detail:{state:'error'}})}
}
function wvOtaStatus(event){
 if(!wvOta.installing||!event||!event.detail)return;
 var detail=event.detail,state=detail.state;
 if(state==='downloading'){
  wvOtaArmWatchdog(90000);
  var progress=typeof detail.progress==='number'&&isFinite(detail.progress)?
    Math.max(0,Math.min(100,Math.round(detail.progress))):null;
  wvOta.progress=progress;wvOta.message=progress===null?'Baixando atualização…':'Baixando atualização… '+progress+'%'
 }else if(state==='permission_required'){
  wvOtaArmWatchdog(300000);
  wvOta.progress=100;wvOta.message='Autorize a instalação nas configurações do Android e volte ao WhoVision.'
 }else if(state==='installing'){
  wvOtaArmWatchdog(300000);
  wvOta.progress=100;wvOta.message='Confirme a instalação no Android.'
 }else if(state==='error'||state==='invalid'||state==='denied'||state==='cancelled'){
  if(typeof clearTimeout==='function')clearTimeout(wvOta.watchdog);
  wvOta.busy=wvOta.installing=false;wvOta.progress=null;
  wvOta.message=state==='denied'?'Permita instalar apps desta fonte no Android e tente novamente.':
   state==='invalid'?'O pacote da atualização não pôde ser verificado.':
   state==='cancelled'?'Instalação não concluída.':
   'Não foi possível baixar ou instalar a atualização. Confira a conexão e tente novamente.'
 }else return;
 wvOtaPaint()
}
function wvAndroidUpdateSettings(container){
 var installed=wvOtaVersion();
 if(!installed)return;
 if(installed.serverUpdateUi!==true){
  container.appendChild(el('p','caption',
   'Versões antigas podem precisar da instalação manual do APK quando o download usar redirecionamento.'));
  return
 }
 if(typeof window.WhoVisionNative.downloadAndInstallUpdate!=='function')return;
 wvOtaListen()
 var section=el('section','settingsSection');section.id='wvAndroidUpdate';
 section.appendChild(el('h3','','Atualização do aplicativo'));
 var options=el('div','settingsOptions');
 var check=settingsButton('↓','Buscar atualizações','Versão instalada '+installed.versionName,
  function(){wvOtaCheck(installed.versionCode)});check.id='wvAndroidUpdateCheck';options.appendChild(check);
 var install=btn('Baixar e instalar atualização',wvOtaInstall,'primary');
 install.id='wvAndroidUpdateInstall';options.appendChild(install);section.appendChild(options);
 var status=el('p','caption');status.id='wvAndroidUpdateStatus';status.setAttribute('role','status');section.appendChild(status);
 var notes=el('p','caption');notes.id='wvAndroidUpdateNotes';section.appendChild(notes);
 var bar=el('progress');bar.id='wvAndroidUpdateProgress';bar.max=100;
 bar.setAttribute('aria-label','Progresso do download');section.appendChild(bar);
 container.appendChild(section);wvOtaPaint()
}
if(typeof document!=='undefined'&&typeof setTimeout==='function'){
 setTimeout(wvOtaAutoStart,120);
 setInterval(function(){if(!document.hidden)wvOtaAutoStart()},120000);
 document.addEventListener('visibilitychange',function(){if(!document.hidden)wvOtaAutoStart()});
 document.addEventListener('keydown',function(e){
  if(!$('wvOtaPrompt'))return;
  var key=e.key||'',code=e.keyCode;
  if(key==='Escape'||key==='BrowserBack'||code===461||code===10009||code===27){
   e.preventDefault();e.stopImmediatePropagation();wvOtaClose();return
  }
  if(/^Arrow/.test(key)||key==='Tab'||code>=37&&code<=40){
   e.preventDefault();e.stopImmediatePropagation();
   var later=$('wvOtaPromptLater'),update=$('wvOtaPromptInstall');
   (document.activeElement===later&&!update.disabled?update:later).focus();return
  }
  if(key==='Enter'||code===13){
   e.preventDefault();e.stopImmediatePropagation();
   var target=document.activeElement;if(!e.repeat&&target&&target.id.indexOf('wvOtaPrompt')===0)target.click()
  }
 },true)
}
/* END ANDROID OTA */
"""


def apply(html):
    fn = 'function settingsScreen(){'
    section = "section('Aplicativo',appOptions);"
    if html.count(fn) != 1 or html.count(section) != 1:
        raise ValueError('Usable /tv Settings anchors not found')
    html=html.replace('function wvBackHandle(){','function wvBackHandle(){if(wvOtaClose())return "handled";',1)
    html=html.replace('function cinemaBack(){','function cinemaBack(){if(wvOtaClose())return;',1)
    return (html.replace('</head>', '<style>'+STYLE+'</style></head>', 1)
            .replace(fn, SCRIPT+fn, 1)
            .replace(section, section+'\nwvAndroidUpdateSettings(options);', 1))

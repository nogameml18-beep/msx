"""The server's /tv OTA UI, activated only by a direct Android build."""

STYLE = """
#wvAndroidUpdate [hidden]{display:none!important}
#wvAndroidUpdateStatus{color:#ded1ff;overflow-wrap:break-word}
#wvAndroidUpdateProgress{width:100%;accent-color:#9858ff}
#wvAndroidUpdateInstall{min-height:48px;text-align:center;font-weight:700}
#wvAndroidUpdateInstall:focus{outline:3px solid white;outline-offset:3px}
"""

SCRIPT = r"""
/* BEGIN ANDROID OTA */
window.WhoVisionServerUpdateUi=true;
var wvOta={busy:false,release:null,message:'',progress:null,watching:false,installing:false};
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
 return {url:url,sha:sha,name:name,notes:typeof data.notes==='string'?data.notes.slice(0,4000):''}
}
function wvOtaPaint(){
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
function wvOtaCheck(versionCode){
 if(wvOta.busy)return;
 wvOta.busy=true;wvOta.release=null;wvOta.progress=null;
 wvOta.message='Buscando atualizações…';wvOtaPaint();
 function finish(body){
  wvOta.busy=false;
  try{
   wvOta.release=wvOtaRelease(body,versionCode);
   wvOta.message=wvOta.release?'Nova versão disponível: '+wvOta.release.name:
     'Seu aplicativo já está na versão mais recente';
  }catch(ignore){
   wvOta.release=null;wvOta.message='Não foi possível buscar atualizações. Tente novamente.'
  }
  wvOtaPaint()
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
function wvOtaInstall(){
 if(wvOta.busy||!wvOta.release||!wvOtaVersion())return;
 wvOta.busy=wvOta.installing=true;wvOta.progress=0;wvOta.message='Iniciando download…';wvOtaPaint();
 try{
  if(window.WhoVisionNative.downloadAndInstallUpdate(wvOta.release.url,wvOta.release.sha)!==true)throw Error('installer')
 }catch(ignore){wvOtaStatus({detail:{state:'error'}})}
}
function wvOtaStatus(event){
 if(!wvOta.installing||!event||!event.detail)return;
 var detail=event.detail,state=detail.state;
 if(state==='downloading'){
  var progress=typeof detail.progress==='number'&&isFinite(detail.progress)?
    Math.max(0,Math.min(100,Math.round(detail.progress))):null;
  wvOta.progress=progress;wvOta.message=progress===null?'Baixando atualização…':'Baixando atualização… '+progress+'%'
 }else if(state==='permission_required'){
  wvOta.progress=100;wvOta.message='Autorize a instalação nas configurações do Android e volte ao WhoVision.'
 }else if(state==='installing'){
  wvOta.progress=100;wvOta.message='Confirme a instalação no Android.'
 }else if(state==='error'||state==='invalid'||state==='denied'||state==='cancelled'){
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
 if(!wvOta.watching){wvOta.watching=true;document.addEventListener('whovision-update-status',wvOtaStatus)}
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
/* END ANDROID OTA */
"""


def apply(html):
    fn = 'function settingsScreen(){'
    section = "section('Aplicativo',appOptions);"
    if html.count(fn) != 1 or html.count(section) != 1:
        raise ValueError('Usable /tv Settings anchors not found')
    return (html.replace('</head>', '<style>'+STYLE+'</style></head>', 1)
            .replace(fn, SCRIPT+fn, 1)
            .replace(section, section+'\nwvAndroidUpdateSettings(options);', 1))

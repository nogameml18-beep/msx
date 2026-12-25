"""Layout de login em dois cards (referência enviada por Kauan).

Só reorganiza/apresenta a entrada existente: autenticação, MAC fixo,
polling, login tradicional/novo e sub-dispositivos continuam nos fluxos
atuais. O botão de ativação é o próprio #check, que já chama sync(true).
"""

MARKER = "wv-login-reference"

CSS = """
body.wv-login-reference #activation.entry{box-sizing:border-box;width:100%;max-width:none;min-height:100vh;min-height:100dvh;overflow-y:auto;padding:18px 16px calc(20px + env(safe-area-inset-bottom));flex-direction:column!important;align-items:stretch;justify-content:flex-start!important;background:radial-gradient(900px 520px at 50% -10%,#2b1547 0,transparent 62%),#07060c}
body.wv-login-reference #activation .entryBrand{position:static!important;width:100%;display:flex!important;align-items:center;justify-content:center;margin:2px auto 16px;text-align:center}
body.wv-login-reference #activation .entryBrand .brand{display:flex!important;align-items:center;gap:10px;font-size:34px;letter-spacing:-.04em}
body.wv-login-reference #activation .entryBrand .brandMark{width:42px;height:42px}
body.wv-login-reference #activation #entryClock{display:none}
body.wv-login-reference #activation .entryGrid{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;width:min(560px,100%);margin:0 auto;align-items:stretch}
body.wv-login-reference #activation .wvEntryEdition{display:none!important}
body.wv-login-reference #activation .entryLogin,body.wv-login-reference #activation .entryRight{box-sizing:border-box;min-width:0;padding:26px;background:linear-gradient(160deg,#1a1426,#120e1b 72%);border:1px solid #3d2c55;border-radius:24px;box-shadow:0 18px 48px rgba(0,0,0,.34)}
body.wv-login-reference #activation .entryLogin .entryTag,body.wv-login-reference #activation .entryRight .entryTag,body.wv-login-reference #activation .entryQrRow,body.wv-login-reference #activation .entrySteps{display:none!important}
body.wv-login-reference #activation .entryLogin h1,body.wv-login-reference #activation .entryRight h1{font-size:34px;line-height:1.08;margin:0 0 8px;color:#fff}
body.wv-login-reference #activation .entryLogin>p.caption,body.wv-login-reference #activation #wvActivationHelp{display:block!important;font-size:16px;line-height:1.45;color:#c9bdd9;margin:0 0 8px}
body.wv-login-reference #activation #providerLoginForm,body.wv-login-reference #activation #entryLoginMount .emptyCard{background:none;border:0;padding:0;margin:0;box-shadow:none}
body.wv-login-reference #activation #providerLoginForm h2{display:none}
body.wv-login-reference #activation #entryLoginMount label{position:relative;display:block;margin:20px 0 0;color:#e9ddf7;font-size:13px;font-weight:750}
body.wv-login-reference #activation .wvFieldLabel{position:absolute;top:-9px;left:14px;z-index:2;padding:0 7px;background:#171221;color:#d9c6f2;line-height:18px}
body.wv-login-reference #activation #entryLoginMount input{box-sizing:border-box;width:100%;height:64px;margin:0;padding:0 18px;background:#0f0b17;border:1px solid #4b3768;border-radius:14px!important;color:#fff;font-size:18px;outline:none}
body.wv-login-reference #activation #entryLoginMount input::placeholder{color:#8f84a3}
body.wv-login-reference #activation #entryLoginMount input:focus{border-color:#a762ff;box-shadow:0 0 0 3px rgba(167,98,255,.28)}
body.wv-login-reference #activation #entryLoginMount button.primary,body.wv-login-reference #activation #entryLoginMount>button{box-sizing:border-box;width:100%;min-height:62px;margin-top:22px;border:0;border-radius:14px;background:linear-gradient(105deg,#6d28d9,#a855f7);color:#fff;font-size:20px;font-weight:850;box-shadow:0 10px 28px rgba(124,58,237,.34);cursor:pointer}
body.wv-login-reference #activation #entryLoginMount button:disabled{opacity:.55;box-shadow:none}
body.wv-login-reference #activation #entryLoginNotice{font-size:14px;color:#c9bdd9;margin:14px 0 0}
body.wv-login-reference #activation .wvLoginDivider{display:flex;background:transparent;align-items:center;gap:14px;color:#a99abd;font-size:15px;font-weight:700;text-transform:lowercase}
body.wv-login-reference #activation .wvLoginDivider:before,body.wv-login-reference #activation .wvLoginDivider:after{content:"";flex:1;height:1px;background:#37294d}
body.wv-login-reference #activation .entryInfo{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;margin-top:18px}
body.wv-login-reference #activation .macPanel{position:relative;box-sizing:border-box;margin:0;padding:18px;background:#0f0b17;border:1px solid #4b3768;border-radius:16px;min-width:0}
body.wv-login-reference #activation .macPanel small{letter-spacing:1.6px;color:#c9a8ff;font-size:12px;font-weight:800}
body.wv-login-reference #activation .macValue{margin-top:8px;color:#fff;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:clamp(24px,6vw,34px);font-weight:850;letter-spacing:.04em;white-space:normal;overflow-wrap:anywhere}
body.wv-login-reference #activation #pairing{letter-spacing:.22em}
body.wv-login-reference .wvActivationQr{display:block;margin:14px auto 4px;width:132px;height:132px;background:#fff;border-radius:14px;padding:6px}
body.wv-login-reference .wvActivationQrHint{text-align:center;color:#cbb8e8;font-size:13px;margin:4px 0 8px}
body.wv-login-reference #activation .wvMobileCopy{min-height:36px;padding:6px 11px;border:1px solid #5b4390;border-radius:999px;background:#241536;color:#eadfff;font-size:13px;font-weight:750;cursor:pointer}
body.wv-login-reference #activation .entryState{position:relative;padding-left:24px;margin:16px 0 0;color:#d9cdea;font-size:16px}
body.wv-login-reference #activation .wvCinemaEntryActions,body.wv-login-reference #activation #wvDirectEntryActions{display:grid;grid-template-columns:minmax(0,1fr);gap:10px;margin-top:16px}
body.wv-login-reference #activation #check{box-sizing:border-box;width:100%;min-height:58px;display:flex;align-items:center;justify-content:center;gap:11px;padding:12px 20px;border:1px solid #8b5cf6;border-radius:999px;background:linear-gradient(105deg,#2a1747,#3b1d63)!important;color:#fff!important;font-size:18px;font-weight:850;cursor:pointer;box-shadow:0 0 0 rgba(167,98,255,0)}
body.wv-login-reference #activation #check .wvActivationDot{width:11px;height:11px;flex:none;border-radius:50%;background:#c084fc;box-shadow:0 0 0 0 rgba(192,132,252,.55)}
body.wv-login-reference #activation #check[data-state="waiting"]{animation:wvActivationPulse 1.8s ease-in-out infinite}
body.wv-login-reference #activation #check[data-state="waiting"] .wvActivationDot{animation:wvActivationDot 1.8s ease-in-out infinite}
body.wv-login-reference #activation #check[data-state="checking"] .wvActivationDot{background:#facc15}
body.wv-login-reference #activation #check[data-state="active"]{border-color:#34d399;background:linear-gradient(105deg,#12352a,#174534)}
body.wv-login-reference #activation #check[data-state="active"] .wvActivationDot{background:#34d399}
body.wv-login-reference #activation #check[data-state="error"]{border-color:#fb7185;background:linear-gradient(105deg,#3a1622,#4a1d2d)}
body.wv-login-reference #activation #check[data-state="error"] .wvActivationDot{background:#fb7185}
body.wv-login-reference #activation #check:disabled{opacity:.65;animation:none;cursor:default}
body.wv-login-reference #activation #wvCinemaMacHelp,body.wv-login-reference #activation #wvDirectEntrySettings{min-height:44px;border:1px solid #45335f;border-radius:999px;background:transparent;color:#d9cdea;cursor:pointer}
body.wv-login-reference #activation .entryFooter{box-sizing:border-box;width:min(560px,100%);padding:0 8px;margin:16px auto 0;text-align:center;color:#8f84a3;font-size:13px}
body.wv-login-reference #activation button:focus-visible,body.wv-login-reference #activation input:focus-visible{outline:3px solid #d1a2ff;outline-offset:3px}
@keyframes wvActivationPulse{0%,100%{box-shadow:0 0 0 0 rgba(167,98,255,0)}50%{box-shadow:0 0 26px 3px rgba(167,98,255,.42)}}
@keyframes wvActivationDot{0%,100%{opacity:.55;box-shadow:0 0 0 0 rgba(192,132,252,.45)}50%{opacity:1;box-shadow:0 0 0 8px rgba(192,132,252,0)}}
@media (orientation:landscape) and (min-width:760px) and (min-height:500px){
 body.wv-login-reference #activation.entry{padding-top:12px;padding-bottom:12px}
 body.wv-login-reference #activation .entryBrand{margin-bottom:8px}
 body.wv-login-reference #activation .entryLogin,body.wv-login-reference #activation .entryRight{padding:22px}
 body.wv-login-reference #activation .entryFooter{margin-top:8px}
}
@media (orientation:landscape) and (min-width:760px){
 body.wv-login-reference #activation .entryLogin,body.wv-login-reference #activation .entryRight{display:flex;flex-direction:column;justify-content:center}
 body.wv-login-reference #activation .entryGrid{width:min(1180px,100%);grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:18px}
 body.wv-login-reference #activation .wvLoginDivider{flex-direction:column}
 body.wv-login-reference #activation .wvLoginDivider:before,body.wv-login-reference #activation .wvLoginDivider:after{width:1px;height:auto}
 body.wv-login-reference #activation .entryFooter{width:min(1180px,100%)}
 body.wv-login-reference #activation .macValue{font-size:clamp(22px,3vw,32px)}
}
@media (max-width:420px){
 body.wv-login-reference #activation.entry{padding-left:12px;padding-right:12px}
 body.wv-login-reference #activation .entryLogin,body.wv-login-reference #activation .entryRight{padding:22px 18px;border-radius:20px}
 body.wv-login-reference #activation .entryLogin h1,body.wv-login-reference #activation .entryRight h1{font-size:30px}
}
@media (prefers-reduced-motion:reduce){
 body.wv-login-reference #activation #check,body.wv-login-reference #activation #check .wvActivationDot{animation:none!important}
}
/* Android WebView mínimo: mesmos campos/botão, sem trocar o fluxo. */
body.wv-login-reference #activation.wv-android-minimal .wvAndroidForm{box-sizing:border-box;padding:26px;background:linear-gradient(160deg,#1a1426,#120e1b 72%);border:1px solid #3d2c55;border-radius:24px}
body.wv-login-reference #activation.wv-android-minimal .wvAndroidField label{position:relative}
body.wv-login-reference #activation.wv-android-minimal .wvAndroidField input{height:64px;border-radius:14px;font-size:18px}
body.wv-login-reference #activation.wv-android-minimal .wvAndroidForm button.primary{min-height:62px;border-radius:14px;background:linear-gradient(105deg,#6d28d9,#a855f7);font-size:20px;font-weight:850}
"""

SCRIPT = """
<script>
(function(){
 var painting=false,checkingUntil=0,observer=null,initialTop=false;
 function $(id){return document.getElementById(id)}
 function text(node,value){if(node&&node.textContent!==value)node.textContent=value}
 function isTv(){
  return /(?:[?&])from=msx(?:&|$)/.test(location.search)||
   /(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|\\bAFT\\w*)/i.test(navigator.userAgent||'');
 }
 function wrapLabel(label,name){
  var span=label.querySelector('.wvFieldLabel');
  if(!span){
   span=document.createElement('span');span.className='wvFieldLabel';
   var first=label.firstChild;
   if(first&&first.nodeType===3)label.removeChild(first);
   label.insertBefore(span,label.firstChild);
  }
  text(span,name);
 }
 function paintFields(root){
  if(!root)return;
  var specs=[['provider','Provedor','Código ou nome do provedor','username'],
             ['username','Usuário','Seu usuário','username'],
             ['password','Senha','Sua senha','current-password']];
  var labels=root.getElementsByTagName('label');
  for(var i=0;i<labels.length&&i<specs.length;i++){
   var input=labels[i].getElementsByTagName('input')[0];
   wrapLabel(labels[i],specs[i][1]);
   if(input){
    if(!input.id)input.id='connect-'+specs[i][0];
    labels[i].htmlFor=input.id;
    input.placeholder=specs[i][2];
    input.autocomplete=specs[i][3];
    input.spellcheck=false;input.autocapitalize='off';
   }
  }
 }
 function paintCheck(){
  var check=$('check');if(!check)return;
  var stateNode=$('state'),stateText=stateNode?(stateNode.textContent||''):'';
  var state='waiting',label='Aguardando ativação';
  if(check.disabled){state='error';label='Ativação indisponível'}
  else if(/confirmado|ativado|preparando a lista|carregando/i.test(stateText)){
   state='active';label='Ativado';
  }else if(Date.now()<checkingUntil||/verificando o dispositivo/i.test(stateText)){
   state='checking';label='Verificando ativação…';
  }else if(/falha|erro|bloqueado|vencida|indisponível|não foi possível|sem conexão/i.test(stateText)){
   state='error';label='Verificar novamente';
  }
  if(check.getAttribute('data-state')!==state)check.setAttribute('data-state',state);
  var dot=check.querySelector('.wvActivationDot'),labelNode=check.querySelector('.wvActivationLabel');
  if(!dot||!labelNode){
   check.textContent='';
   dot=document.createElement('span');dot.className='wvActivationDot';
   dot.setAttribute('aria-hidden','true');
   labelNode=document.createElement('span');labelNode.className='wvActivationLabel';
   check.appendChild(dot);check.appendChild(labelNode);
  }
  text(labelNode,label);
  check.setAttribute('aria-label',label+'. Verificar ativação agora');
  check.setAttribute('aria-live','polite');
 }

 function paintQr(){
  var pairing=$('pairing'),macNode=$('mac');if(!pairing||!macNode)return;
  var pin=(pairing.textContent||'').replace(/\\D/g,'');
  var mac=(macNode.textContent||'').trim();
  var img=$('wvActivationQr'),hint=$('wvActivationQrHint');
  if(!/^\\d{8}$/.test(pin)||mac.length<12){if(img)img.hidden=true;if(hint)hint.hidden=true;return}
  if(!img){
   img=document.createElement('img');img.id='wvActivationQr';img.className='wvActivationQr';
   img.alt='QR Code para ativar em painel.whovision.online/ativar';
   hint=document.createElement('div');hint.id='wvActivationQrHint';hint.className='wvActivationQrHint';
   hint.textContent='Leia o QR com o celular ou abra painel.whovision.online/ativar';
   pairing.parentNode.insertBefore(img,pairing.nextSibling);
   img.parentNode.insertBefore(hint,img.nextSibling);
  }
  var src='/api/public/activation-qr?mac='+encodeURIComponent(mac)+'&pin='+pin;
  if(img.getAttribute('src')!==src)img.setAttribute('src',src);
  img.hidden=false;if(hint)hint.hidden=false;
 }
 function paint(){
  if(painting)return;painting=true;
  try{
   document.body.classList.add('wv-login-reference');
   var activation=$('activation');if(!activation)return;
   var android=$('wvAndroidEntryForm');
   if(android){
    paintFields(android);
    var submit=android.querySelector('button.primary');
    if(submit&&!/tentar novamente/i.test(submit.textContent))text(submit,'Entrar');
    return;
   }
   if($('wvCompactLink')){paintCheck();return}
   var grid=activation.querySelector('.entryGrid'),
       left=activation.querySelector('.entryLogin'),
       right=activation.querySelector('.entryRight'),
       intro=activation.querySelector('.wvEntryInstructions'),
       edition=activation.querySelector('.wvEntryEdition');
   if(!grid||!right)return;
   var focused=document.activeElement;
   if(intro&&intro.parentNode!==right)right.insertBefore(intro,right.firstChild);
   if(edition)edition.hidden=true;
   var divider=activation.querySelector('.wvLoginDivider');
   if(!divider){
    divider=document.createElement('div');divider.className='wvLoginDivider';
    divider.setAttribute('aria-hidden','true');
    var word=document.createElement('span');word.textContent='ou';
    divider.appendChild(word);
   }
   if(left){
    if(left.parentNode!==grid)grid.insertBefore(left,grid.firstChild);
    if(divider.parentNode!==grid)grid.insertBefore(divider,right);
    else if(divider.nextSibling!==right)grid.insertBefore(divider,right);
   }
   if(focused&&document.activeElement!==focused&&focused.focus&&
      activation.contains(focused))focused.focus();
   if(left){
    text(left.querySelector('h1'),'Entrar');
    var caption=left.querySelector('p.caption');
    text(caption,'Use os dados que o seu revendedor enviou.');
    paintFields($('entryLoginMount'));
    var notice=$('entryLoginNotice');
    if(notice){
     var locked=$('entryLoginMount')&&$('entryLoginMount').dataset.mode==='locked';
     text(notice,locked?'Entre pelo card de ativação ou peça a liberação ao revendedor.':'');
     notice.hidden=!locked;
    }
   }
   var title=$('wvActivationTitle'),help=$('wvActivationHelp');
   if(title&&/vincular lista de reprodução/i.test(title.textContent))
    text(title,'Ativar este aparelho');
   if(help&&/associar sua própria lista|dados abaixo/i.test(help.textContent))
    text(help,'Abra Ativar TV em outro aparelho ou passe o MAC e o código de vínculo ao seu revendedor.');
   paintCheck();paintQr();
   if(!initialTop&&!activation.classList.contains('hidden')){
    initialTop=true;
    if((window.innerWidth<760||window.innerHeight<500)&&document.activeElement===$('check'))
     $('check').blur();
    if((window.innerWidth<760||window.innerHeight<500))window.scrollTo(0,0);
   }
  }finally{painting=false}
 }
 function start(){
  paint();
  var activation=$('activation');
  if(activation&&window.MutationObserver&&!observer){
   var queued=false;
   observer=new MutationObserver(function(){
    if(queued||painting)return;queued=true;
    setTimeout(function(){queued=false;paint()},0);
   });
   observer.observe(activation,{childList:true,subtree:true,characterData:true});
  }
  var check=$('check');
  if(check&&!check._wvLoginReference){
   check._wvLoginReference=true;
   check.addEventListener('click',function(){
    checkingUntil=Date.now()+8000;paintCheck();
    setTimeout(paintCheck,8200);
   },true);
  }
  setInterval(paintCheck,1000);
 }
 if(document.readyState==='loading')
  document.addEventListener('DOMContentLoaded',start);
 else start();
})();
</script>
"""


def apply(html):
    if MARKER in html:
        return html
    if "</head>" not in html or "</body>" not in html:
        return html
    html = html.replace("</head>", f"<style>{CSS}</style></head>", 1)
    return html.replace("</body>", SCRIPT + "</body>", 1)

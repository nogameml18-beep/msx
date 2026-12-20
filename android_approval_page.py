"""Render the authenticated panel's explicit Android approval UI."""
import re

STYLE = """<style>
#wvAndroidApproval{width:min(92vw,540px);max-height:88vh;overflow:auto;padding:20px;
 background:#17121e;color:#f8f2ff;border:1px solid #8058a7;border-radius:14px}
#wvAndroidApproval::backdrop{background:rgba(8,5,12,.78)}
#wvAndroidApproval h2{margin-top:0}
#wvAndroidApproval :is(button,input,select){font:inherit;min-height:44px}
#wvAndroidApproval input[type=checkbox]{min-height:0}
#wvAndroidApproval :is(input:not([type=checkbox]),select){width:100%;margin:6px 0 10px}
#wvAndroidApproval .wvApprovalActions{display:flex;flex-wrap:wrap;gap:8px}
#wvAndroidApproval .wvApprovalFeedback{min-height:1.25em;line-height:1.4}
</style>"""

SCRIPT = r"""
(function(){
'use strict';
const path='/api/admin/android-pairing';
function canonicalMac(value){
 const s=String(value||'').trim().toUpperCase();
 if(!/^(?:[A-F0-9]{12}|[A-F0-9]{2}(?:[-:\s]+[A-F0-9]{2}){5})$/.test(s))return '';
 return s.replace(/[-:\s]/g,'').match(/../g).join(':');
}
function canApprove(row,selected,confirmed,now){
 return !!(row&&selected&&row.request_id===selected&&confirmed&&row.identified===true&&
     Number.isFinite(row.identify_until)&&row.identify_until>now);
}
function make(tag,value){
 const el=document.createElement(tag);if(value)el.textContent=value;return el;
}
function button(value){
 const el=make('button',value);el.type='button';return el;
}
async function api(body){
 // Reuse the existing authenticated #108 challenge, never a credential in a URL.
 const r=await wvMacPasswordFetch(path,{method:'POST',headers:{'Content-Type':'application/json'},
   cache:'no-store',credentials:'same-origin',body:JSON.stringify(body)});
 const result=await r.json();
 if(!r.ok)throw Error(result.error||'Não foi possível consultar o aparelho.');
 return result;
}
function open(trigger){
 if(document.getElementById('wvAndroidApproval'))return;
 const dialog=make('dialog');dialog.id='wvAndroidApproval';
 const title=make('h2','Aprovar / Reconectar aparelho');title.id='wvAndroidApprovalTitle';
 dialog.setAttribute('aria-labelledby',title.id);
 const inputLabel=make('label','MAC mostrado no aparelho');
 const input=make('input');input.id='wvApprovalMac';input.spellcheck=false;input.maxLength=64;input.autocomplete='off';
 inputLabel.htmlFor=input.id;
 const intro=make('p','Abra o WhoVision no aparelho. Escolha um pedido e toque em Identificar. Só aprove se a logomarca brilhar no aparelho que você tem à sua frente.');
 const lookup=button('Buscar pedidos'),identify=button('Identificar aparelho'),approve=button('Aprovar aparelho');
 const close=button('Fechar'),selectLabel=make('label','Pedido da instalação');
 const select=make('select');select.id='wvApprovalRequest';selectLabel.htmlFor=select.id;
 const confirm=make('input');confirm.type='checkbox';confirm.id='wvApprovalSeen';
 const confirmLabel=make('label');confirmLabel.append(confirm,document.createTextNode(' Vi a logomarca brilhar neste aparelho.'));
 const notice=make('p');notice.className='wvApprovalFeedback';notice.setAttribute('role','status');
 const actions=make('div');actions.className='wvApprovalActions';actions.append(lookup,identify,approve,close);
 dialog.append(title,inputLabel,input,intro,selectLabel,select,confirmLabel,notice,actions);
 document.body.append(dialog);
 if(typeof dialog.showModal!=='function'){
  dialog.remove();window.alert('Abra o painel em um navegador atualizado para aprovar aparelhos.');return;
 }
 const target=trigger.dataset.wvAndroidApproval==='activation'?
   document.getElementById('activationCode')||document.getElementById('deviceMac'):null;
 input.value=canonicalMac(trigger.dataset.wvMac||(target&&target.value));
 if(trigger.dataset.wvMac&&input.value)input.readOnly=true;
 let currentMac='',rows=[],busy=false,timer=0,closed=false,existing=false,identifiedId='';
 const row=()=>rows.find(x=>x.request_id===select.value);
 function sync(){
  const r=row(),fresh=!!(r&&r.request_id===identifiedId&&r.identify_until>Date.now());
  select.disabled=busy||!rows.length;
  input.disabled=busy;
  lookup.disabled=busy||!canonicalMac(input.value);
  identify.disabled=busy||!r||input.value!==currentMac;
  confirm.disabled=busy||!fresh||!r.identified;
  if(confirm.disabled)confirm.checked=false;
  approve.disabled=busy||input.value!==currentMac||!fresh||!canApprove(r,select.value,confirm.checked,Date.now());
 }
 function installRows(data){
  const picked=select.value;
  rows=Array.isArray(data.requests)?data.requests.filter(x=>x&&typeof x.request_id==='string'):[];existing=data.existing===true;
  select.replaceChildren();
  const hint=make('option','Selecione o pedido');hint.value='';select.append(hint);
  for(const [i,item] of rows.entries()){
   const date=new Date(Number(item.created_at)*1000);
   const name=Number.isFinite(date.getTime())?date.toLocaleString('pt-BR'):'Horário indisponível';
   const option=make('option','Pedido '+(i+1)+' · '+name);option.value=item.request_id;select.append(option);
  }
  select.value=rows.some(x=>x.request_id===picked)?picked:'';
  if(identifiedId&&!rows.some(x=>x.request_id===identifiedId)){identifiedId='';confirm.checked=false}
 }
 function arm(){
  clearTimeout(timer);
  if(!closed&&identifiedId)timer=setTimeout(async()=>{
   if(closed||!identifiedId)return;
   if(busy){arm();return}
   const r=row();
   if(!r||r.request_id!==identifiedId||r.identify_until<=Date.now()){
    identifiedId='';notice.textContent='A identificação expirou. Identifique o aparelho novamente.';sync();return;
   }
   const polled=identifiedId,mac=currentMac;
   try{
    const data=await api({action:'list',native_mac:mac});
    if(closed||busy||polled!==identifiedId||mac!==currentMac){arm();return}
    installRows(data);
    if(row()&&row().identified){
     notice.textContent='Confirme que viu o brilho na logomarca deste aparelho antes de aprovar.'+
       (existing?' Reconectar encerra a sessão da instalação anterior.':'');
    }
   }catch(e){if(!closed&&polled===identifiedId)notice.textContent=e.message}
   sync();arm();
  },1700);
 }
 async function mutate(fn){
  if(busy||closed)return;
  busy=true;sync();
  try{await fn()}catch(e){if(!closed)notice.textContent=e.message}
  finally{busy=false;if(!closed){sync();arm()}}
 }
 lookup.onclick=()=>mutate(async()=>{
  const mac=canonicalMac(input.value);
  if(!mac)return;
  input.value=mac;currentMac=mac;rows=[];identifiedId='';confirm.checked=false;
  notice.textContent='Buscando pedidos…';sync();
  const data=await api({action:'list',native_mac:mac});
  if(closed||input.value!==mac)return;
  installRows(data);
  notice.textContent=rows.length?'Selecione o pedido do aparelho.':'Nenhum pedido pendente. Mantenha o WhoVision aberto no aparelho e busque novamente.';
 });
 input.oninput=()=>{currentMac='';rows=[];identifiedId='';confirm.checked=false;select.replaceChildren();notice.textContent='';sync();arm()};
 select.onchange=()=>{identifiedId='';confirm.checked=false;notice.textContent='Use Identificar antes de aprovar.';sync();arm()};
 confirm.onchange=sync;
 identify.onclick=()=>mutate(async()=>{
  const id=select.value,mac=currentMac;
  if(!id||input.value!==mac)return;
  confirm.checked=false;identifiedId='';notice.textContent='Sinalizando o aparelho…';
  const data=await api({action:'identify',native_mac:mac,request_id:id});
  if(closed||input.value!==mac||select.value!==id)return;
  const r=row();
  if(r&&Number.isFinite(data.identify_until)){r.identify_until=data.identify_until;r.identified=false;identifiedId=id}
  notice.textContent='Observe se a logomarca do WhoVision brilha no aparelho certo.';
 });
 approve.onclick=()=>{
  const id=select.value,mac=currentMac,confirmed=confirm.checked,isReconnect=existing;
  if(!canApprove(row(),id,confirmed,Date.now())||identifiedId!==id||mac!==input.value)return;
  mutate(async()=>{
   const data=await api({action:'approve',native_mac:mac,request_id:id,identified:true,reconnect:isReconnect});
   if(closed)return;
   if(target)target.value=mac; // Don't dispatch input: the typed M3U must survive.
   if(trigger.dataset.wvAndroidApproval==='annual'&&typeof data.code==='string'&&/^[A-F0-9]{10}$/.test(data.code)){
    const device=document.getElementById('device'),activate=document.getElementById('activate');
    const opt=make('option','Aparelho Android · '+mac);opt.value=data.code;device.append(opt);device.value=data.code;
    activate.disabled=false;
   }else if(target&&target.id==='deviceMac'){
    document.getElementById('device').required=false;document.getElementById('activate').disabled=false;
   }
   installRows({requests:[],existing:true});identifiedId='';confirm.checked=false;
   notice.textContent=isReconnect?'Aparelho reconectado. Ele entra sozinho quando a lista estiver ativa.':
      'Pedido aprovado. Agora conclua a ativação ou o teste grátis no formulário do painel.';
  })
 };
 close.onclick=()=>dialog.close();
 dialog.addEventListener('close',()=>{closed=true;clearTimeout(timer);dialog.remove();trigger.focus()},{once:true});
 sync();dialog.showModal();(input.readOnly?lookup:input).focus();
 if(input.value)lookup.click();
}
window.WvAndroidApprovalPanel={canonicalMac,canApprove};
document.addEventListener('click',event=>{
 const trigger=event.target.closest&&event.target.closest('[data-wv-android-approval]');
 if(trigger){event.preventDefault();open(trigger)}
});
})();
"""

def apply(html, kind):
    trigger = '<button type="button" data-wv-android-approval="activation">Aprovar aparelho Android</button>'
    if kind == 'main':
        # Approval must not add a second action inside the existing activation
        # form or interfere with the default submit/validation path.
        anchor = '<form id="activateForm">'
        html = html.replace(anchor, trigger + anchor, 1)
        anchor = "+card('Proteção do MAC'"
        client_card = """+(d.native_mac?card('Acesso Android','<button type="button" data-wv-android-approval="client" data-wv-mac="'+esc(d.native_mac)+'">Aprovar / Reconectar aparelho</button>'):'')"""
        html = html.replace(anchor, client_card + anchor, 1)
    elif kind in ('monthly', 'trial'):
        html = re.sub(r'(<form id="form"(?: hidden)?>)', lambda match: trigger + match[0], html, count=1)
    elif kind == 'annual':
        html = html.replace('<select id="device"></select>', '<select id="device"></select>' + trigger.replace('="activation"', '="annual"'), 1)
    return html.replace('</head>', STYLE + '</head>', 1).replace('</body>', '<script>' + SCRIPT + '</script></body>', 1)

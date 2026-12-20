"""Small adapter for the existing admin forms, not for the TV/app entry."""
FIELD = ('<label for="newMacPassword">Senha do MAC (opcional)</label>'
         '<input id="newMacPassword" type="password" minlength="8" maxlength="128" '
         'autocomplete="new-password" aria-describedby="macPasswordHint">'
         '<small id="macPasswordHint">Protege alterações no painel. A TV não pede esta senha.</small>')

SCRIPT = r"""
function wvReadNewMacPassword(body){
 const input=document.getElementById('newMacPassword');
 return input&&input.value?{...body,new_mac_password:input.value}:body;
}
function wvRequestMacPassword(){
 return new Promise(resolve=>{
  const dialog=document.createElement('dialog');
  if(typeof dialog.showModal!=='function'){resolve(null);return}
  const form=document.createElement('form');
  const title=document.createElement('h2');title.id='wvMacPasswordTitle';title.textContent='MAC protegido por senha';
  dialog.setAttribute('aria-labelledby',title.id);
  const label=document.createElement('label');label.textContent='Senha do MAC';
  const input=document.createElement('input');input.type='password';input.required=true;input.minLength=8;
  input.maxLength=128;input.autocomplete='off';label.append(input);
  const ok=document.createElement('button');ok.type='submit';ok.textContent='Confirmar';
  const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancelar';
  cancel.onclick=()=>dialog.close();
  let password=null;
  form.onsubmit=e=>{e.preventDefault();password=input.value;dialog.close()};
  dialog.addEventListener('close',()=>{input.value='';dialog.remove();resolve(password)},{once:true});
  form.append(title,label,ok,cancel);dialog.append(form);document.body.append(dialog);dialog.showModal();input.focus();
 });
}
async function wvMacPasswordFetch(path,options){
 let response=await fetch(path,options);
 if(!options||options.method!=='POST'||typeof options.body!=='string')return response;
 let body,proofs=Object.create(null);
 for(let i=0;i<10&&response.status===403;i++){
  let error;
  try{error=await response.clone().json()}catch(_){return response}
  if(!error||error.error_code!=='mac_password_required'||!/^[A-F0-9]{10}$/.test(error.device)||proofs[error.device])return response;
  const password=await wvRequestMacPassword();
  if(!password)return response;
  proofs[error.device]=password;
  body=body||JSON.parse(options.body);
  response=await fetch(path,{...options,body:JSON.stringify({...body,mac_passwords:proofs})});
 }
 return response;
}
"""


def apply(html, kind):
    if kind=='provider':
        html=html.replace("await fetch('/api/admin/dns-migration", "await wvMacPasswordFetch('/api/admin/dns-migration",1)
    else:
        html=html.replace("async function api(path,data){const r=await fetch(", "async function api(path,data){const r=await wvMacPasswordFetch(",1)
        html=html.replace("async function api(path,body){let r=await fetch(", "async function api(path,body){let r=await wvMacPasswordFetch(",1)
        html=html.replace("async function api(path,body){\n const response=await fetch(", "async function api(path,body){\n const response=await wvMacPasswordFetch(",1)
        html=html.replace("async function api(body){const r=await fetch(", "async function api(body){const r=await wvMacPasswordFetch(",1)
    if kind=='main':
        html=html.replace('<label for="m3uUrl">',FIELD+'<label for="m3uUrl">',1)
        html=html.replace("save({action:'activate',code,name:$('customer').value,category:'annual',days:365,m3u_url:$('m3uUrl').value.trim(),customer_whatsapp:$('activationWhatsApp').value})",
                          "save(wvReadNewMacPassword({action:'activate',code,name:$('customer').value,category:'annual',days:365,m3u_url:$('m3uUrl').value.trim(),customer_whatsapp:$('activationWhatsApp').value}))",1)
        protection = '''<form id="macPasswordForm"><p>Proteção de alterações no painel, sem mudar o acesso da TV.</p>'''+FIELD+'''<button class="primary full">Salvar senha do MAC</button><button type="button" id="removeMacPassword">Remover senha</button></form>'''
        html=html.replace("+card('Licença e listas'", "+card('Proteção do MAC','"+protection+"')+card('Licença e listas'",1)
        html=html.replace("if($('clientEdit'))", r"""
if($('macPasswordForm')){
 const device=allDevices.find(row=>row.code===selected);
 $('newMacPassword').required=true;
 $('removeMacPassword').hidden=!(device&&device.mac_password_protected);
 $('macPasswordForm').onsubmit=e=>{
  e.preventDefault();
  const data=wvReadNewMacPassword({action:'mac_password',code:selected});
  $('newMacPassword').value='';
  clientChange(data);
 };
 $('removeMacPassword').onclick=()=>{
  if(confirm('Remover a proteção por senha deste MAC?'))clientChange({action:'mac_password',code:selected,remove_mac_password:true});
 };
}
if($('clientEdit'))""",1)
    elif kind=='trial':
        html=html.replace('<label for="customerWhatsApp">',FIELD+'<label for="customerWhatsApp">',1)
        html=html.replace('await api(pending);pending=null','await api(wvReadNewMacPassword(pending));pending=null',1)
    elif kind=='monthly':
        html=html.replace('<label for="m3uUrl">',FIELD+'<label for="m3uUrl">',1)
        html=html.replace("await api('/api/admin/monthly',pending);pending=null","await api('/api/admin/monthly',wvReadNewMacPassword(pending));pending=null",1)
    elif kind=='annual':
        html=html.replace('<label for="m3uUrl">',FIELD+'<label for="m3uUrl">',1)
        html=html.replace("await api('/api/admin/credits',licensePending);licensePending=null","await api('/api/admin/credits',wvReadNewMacPassword(licensePending));licensePending=null",1)
    return html.replace('<script>','<script>'+SCRIPT+'</script><script>',1)

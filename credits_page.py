HTML = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>WhoVision | Créditos</title>
<style>
:root{color-scheme:dark;--bg:#0b0a0f;--panel:#15131b;--line:#2b2735;--accent:#b879ff;--muted:#a5a0ae}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f6f2fa;font:16px system-ui}main{max-width:950px;margin:auto;padding:20px}a{color:var(--accent)}h1{font-size:26px;margin:16px 0}h2{font-size:18px;margin:0 0 12px}.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;margin:14px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:12px}.wallet{padding:14px;border:1px solid var(--line);border-radius:10px}.balance{font-size:26px;font-weight:700;color:var(--accent);margin-top:8px}label{display:block;margin:12px 0 5px}input,select,button{font:inherit;color:inherit;border:1px solid var(--line);border-radius:8px;padding:12px;background:#201b2a;width:100%}button{background:#7540ba;border:0;font-weight:600;margin-top:16px}button:disabled{opacity:.5}small{color:var(--muted)}.entry{border-top:1px solid var(--line);padding:12px 0;overflow-wrap:anywhere}.positive{color:#44d69c}.negative{color:#ff9baf}#status{min-height:24px} [hidden]{display:none!important}
</style></head><body><main><a href="/admin">← Voltar ao painel</a><h1>Créditos e saldo</h1>
<p><small>Créditos de licença WhoVision. Consulte os saldos e as últimas 100 movimentações.</small></p>
<div id="status" role="status" aria-live="polite"></div>
<section class="panel" id="principal" hidden><h2>Seu saldo principal</h2><div class="balance" id="rootBalance"></div><p><small>1 crédito = 1 TV por 365 dias. Transferências saem deste saldo; recolhimentos retornam a ele.</small></p><div id="rootHistory"></div></section>
<section class="panel"><h2>Carteiras</h2><div id="wallets" class="grid"></div></section>
<section class="panel" id="adjust" hidden><h2>Movimentar créditos</h2><form id="form">
<label for="group">Revenda</label><select id="group" required></select>
<label for="kind">Operação</label><select id="kind"><option value="transfer">Passar créditos</option><option value="collect">Recolher créditos</option><option value="fund">Registrar recarga do saldo principal</option></select>
<label for="qty">Quantidade</label><input id="qty" type="number" min="1" max="1000000000" step="1" required>
<label for="reason">Justificativa</label><input id="reason" minlength="3" maxlength="250" required>
<button id="submit">Confirmar movimentação</button></form></section>
<section class="panel" id="license" hidden><h2>Ativação / renovação anual</h2><p>1 crédito por TV. A validade ativa será prorrogada por 365 dias.</p><label for="device">Cliente atribuído</label><select id="device"></select><button id="activate">Ativar / renovar com 1 crédito</button></section>
<section class="panel"><h2>Extrato recente</h2><div id="entries"></div></section>
</main><script>
const $=id=>document.getElementById(id);
let role='', pending=null, licensePending=null, ownGroup=null;
const msg=s=>$('status').textContent=s;
async function api(path,body){
 const response=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const data=await response.json();
 if(!response.ok){let error=new Error(data.error||'Falha na operação');error.definite=response.status>=400&&response.status<500;throw error}
 return data;
}
function node(tag,value,cls){const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e}
async function load(){
 const data=await api('/api/admin/credits');
 $('wallets').replaceChildren();$('entries').replaceChildren();
 if(!data.wallets.length)$('wallets').append(node('p','Nenhuma carteira disponível.'));
 const selected=$('group').value;$('group').replaceChildren();
 for(const w of data.wallets){
  const card=node('div','','wallet');
  card.append(node('strong',w.name),node('div',w.balance.toLocaleString('pt-BR')+' créditos','balance'),node('small',w.enabled?'Ativa':'Suspensa'));
  $('wallets').append(card);
  const opt=node('option',w.name);opt.value=w.group_id;$('group').append(opt);
 }
 if(selected)$('group').value=selected;
 if(!$('group').value&&data.wallets.length)$('group').selectedIndex=0;
 $('adjust').hidden=role!=='admin';
 $('principal').hidden=role!=='admin';
 if(role==='admin'){
  $('rootBalance').textContent=data.root_balance+' créditos';
  $('rootHistory').replaceChildren();
  for(const x of data.root_history.slice(0,10))$('rootHistory').append(node('div',(x.kind==='fund'?'Recarga':x.kind==='transfer'?'Transferência':'Recolhimento')+' · '+x.reason+' · Saldo principal: '+x.root_after,'entry'));
  $('group').required=$('kind').value!=='fund';$('group').disabled=$('kind').value==='fund';
 }else{
  ownGroup=data.wallets[0]?.group_id;
  const devices=await api('/api/admin/devices');
  $('device').replaceChildren();
  for(const d of devices.filter(d=>!d.archived&&!d.blocked)){
   const opt=node('option',(d.name||d.mac)+' · '+d.mac);opt.value=d.code;$('device').append(opt);
  }
  $('license').hidden=false;$('activate').disabled=!$('device').value;
 }
 if(!data.entries.length)$('entries').append(node('p','Nenhuma movimentação registrada.'));
 for(const e of data.entries){
  const row=node('div','','entry');
  row.append(node('strong',(e.delta>0?'+':'')+e.delta+' créditos',e.delta>0?'positive':'negative'),
   node('div',e.name+' · Saldo após operação: '+e.balance_after),
   node('div',e.reason),node('small',new Date(e.created_at*1000).toLocaleString('pt-BR')));
  $('entries').append(row);
 }
}
$('kind').addEventListener('change',()=>{$('group').required=$('kind').value!=='fund';$('group').disabled=$('kind').value==='fund'});
function requestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}
$('activate').addEventListener('click',async()=>{
 if(!licensePending){
  if(!$('device').value||!confirm('Consumir 1 crédito anual para '+$('device').selectedOptions[0].textContent+'?'))return;
  licensePending={action:'annual',group_id:ownGroup,code:$('device').value,reason:'Ativação ou renovação anual',request_id:requestId()};
 }
 $('activate').disabled=true;$('device').disabled=true;
 try{
  const r=await api('/api/admin/credits',licensePending);licensePending=null;
  try{await load()}catch(e){}
  msg('Licença registrada. Validade: '+new Date(r.expires*1000).toLocaleDateString('pt-BR'));
 }catch(e){if(e.definite)licensePending=null;msg(e.definite?e.message:'Resultado incerto. Use Tentar novamente para repetir sem nova cobrança.')}
 finally{$('device').disabled=!!licensePending;$('activate').disabled=!licensePending&&!$('device').value;$('activate').textContent=licensePending?'Tentar novamente':'Ativar / renovar com 1 crédito'}
});
$('form').addEventListener('submit',async event=>{
 event.preventDefault();
 if(!pending){
  const action=$('kind').value,group_id=action==='fund'?0:Number($('group').value),quantity=Number($('qty').value),reason=$('reason').value.trim();
  const target=action==='fund'?'saldo principal':$('group').selectedOptions[0]?.textContent;
  if(!target||!confirm('Confirmar '+$('kind').selectedOptions[0].textContent+': '+quantity+' créditos · '+target+'?'))return;
  pending={action,group_id,quantity,reason,request_id:requestId()};
 }
 $('submit').disabled=true;
 for(const id of ['group','kind','qty','reason'])$(id).disabled=true;
 try{
  await api('/api/admin/credits',pending);
  pending=null;$('qty').value='';$('reason').value='';
  try{await load();msg('Movimentação registrada com sucesso.')}catch(e){msg('Movimentação registrada. Atualize a página para consultar o saldo.')}
 }catch(e){if(e.definite){pending=null;msg(e.message)}else msg('Não foi possível confirmar o resultado. Use Tentar novamente para repetir a mesma operação sem duplicá-la.')}
 finally{
  $('submit').disabled=false;$('submit').textContent=pending?'Tentar novamente':'Confirmar movimentação';
  for(const id of ['group','kind','qty','reason'])$(id).disabled=!!pending;
  $('group').disabled=!!pending||$('kind').value==='fund';
 }
});
(async()=>{try{const account=await api('/api/admin/account');role=account.role;await load()}catch(e){msg('Não foi possível carregar os créditos. Entre novamente no painel.')}})();
</script></body></html>'''

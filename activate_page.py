"""Página canônica /ativar: ativação paga, teste grátis sem dono e revenda."""
import brand_assets

def html():
    return """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Ativar TV — WhoVision</title><meta name="description" content="Ative sua TV no WhoVision ou teste grátis por 7 dias com a sua própria lista.">
""" + brand_assets.HEAD + brand_assets.social_head("painel.whovision.online", "Ativar TV — WhoVision", "Ative sua TV ou teste grátis por 7 dias com a sua própria lista.", "https://painel.whovision.online/ativar") + """
<style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:radial-gradient(900px 500px at 80% -10%,#3b1666,transparent),#0d0716;color:#f5efff;min-height:100vh}
a{color:#cfa8ff}header{display:flex;align-items:center;gap:10px;padding:16px 22px}header img{width:40px;height:40px;border-radius:10px}header b{font-size:22px}
main{max-width:1080px;margin:0 auto;padding:10px 18px 30px;display:grid;grid-template-columns:minmax(0,1.25fr) minmax(260px,.75fr);gap:22px;align-items:start}
.card{background:linear-gradient(180deg,#1c112e,#140b22);border:1px solid #3d2560;border-radius:20px;padding:24px;box-shadow:0 18px 50px #0009}
h1{margin:0 0 8px;font-size:30px}h2{margin:0 0 10px;font-size:21px}.sub{color:#cbb8e8;line-height:1.5;margin:0 0 18px}
label{display:block;font-size:13px;color:#cbb8e8;margin:14px 0 6px}
input{width:100%;padding:14px;border-radius:12px;border:1px solid #4a2f73;background:#0f0819;color:#fff;font-size:16px}
input:focus{outline:2px solid #a762ff;border-color:#a762ff}
button{cursor:pointer;border:0;border-radius:12px;padding:14px 18px;font-size:16px;font-weight:700}
.primary{width:100%;margin-top:18px;color:#fff;background:linear-gradient(90deg,#7b2ff7,#a762ff);box-shadow:0 8px 24px #7b2ff766}
.ghost{background:#24153d;color:#e9dcff;border:1px solid #4a2f73}
.divider{display:flex;align-items:center;gap:12px;color:#a98fd0;margin:20px 0}.divider:before,.divider:after{content:"";height:1px;background:#3d2560;flex:1}
.qr{text-align:center;color:#cbb8e8;line-height:1.5}.qr b{color:#fff}
.steps{counter-reset:passo}.step{display:flex;gap:14px;margin:18px 0;line-height:1.5;color:#d9c9f2}
.step i{counter-increment:passo;font-style:normal;flex:none;width:34px;height:34px;border-radius:50%;background:#7b2ff7;color:#fff;display:grid;place-items:center;font-weight:800}
.step i:before{content:counter(passo)}
.macbox{display:flex;justify-content:space-between;gap:12px;align-items:center;background:#0f0819;border:1px solid #3d2560;border-radius:14px;padding:14px;margin-bottom:14px;flex-wrap:wrap}
.macbox code{font-size:18px;letter-spacing:1px;color:#fff}
.state{border-radius:12px;padding:12px 14px;background:#24153d;color:#e9dcff;line-height:1.5;margin-bottom:14px}
details{border:1px solid #3d2560;border-radius:16px;margin:12px 0;background:#150c24;overflow:hidden}
summary{cursor:pointer;padding:17px;font-weight:800;font-size:17px;list-style:none}
summary::-webkit-details-marker{display:none}summary:after{content:"▾";float:right;color:#a762ff}
details[open] summary:after{content:"▴"}.body{padding:0 17px 18px;color:#d9c9f2;line-height:1.55}
.tabs{display:flex;gap:8px;margin:6px 0 4px}.tabs button{flex:1;background:#24153d;color:#cbb8e8;border:1px solid #4a2f73}
.tabs button[aria-selected=true]{background:#7b2ff7;color:#fff}
.row{display:flex;gap:8px}.row input{flex:1}.check{display:flex;gap:10px;align-items:flex-start;margin-top:16px;color:#d9c9f2;line-height:1.45}
.check input{width:auto;margin-top:3px}.msg{min-height:1.4em;margin-top:14px;line-height:1.5}.msg.erro{color:#ffb4b4}.msg.ok{color:#9df0b7}
.actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px}.actions button{flex:1;min-width:180px}
footer{text-align:center;padding:22px;color:#a98fd0}footer a{margin:0 10px}
[hidden]{display:none!important}
@media(max-width:820px){main{grid-template-columns:1fr;padding:6px 14px 24px}.card{padding:20px}h1{font-size:26px}}
</style></head><body>
<header><img class="brandMark" src="/brand/whovision-icon-192.png?v=""" + brand_assets.VERSION + """" alt=""><b>WhoVision</b></header>
<main>
<section class="card" aria-live="polite">
<div id="etapa1">
<h1>Ative sua TV</h1>
<p class="sub">Digite o MAC e o código de vínculo de 8 dígitos exibidos na tela de login da TV ou do aplicativo.</p>
<form id="formMac">
<label for="mac">MAC da TV</label><input id="mac" autocomplete="off" placeholder="AA:BB:CC:DD:EE:FF" required>
<label for="pin">Código de vínculo (8 dígitos)</label><input id="pin" inputmode="numeric" autocomplete="one-time-code" maxlength="8" placeholder="00000000" required>
<button class="primary" type="submit">Continuar</button>
</form>
<div class="divider">ou</div>
<div class="qr"><b>Leia o QR Code da TV</b><br>Aponte a câmera do celular para o QR exibido na tela de login do aplicativo. Esta página reconhece o aparelho automaticamente, sem digitar o MAC.</div>
</div>

<div id="etapa2" hidden>
<h1>Sua TV</h1>
<div class="macbox"><div>MAC<br><code id="macAtual"></code></div><button class="ghost" id="outraTv" type="button">Outra TV</button></div>
<div class="state" id="estadoTv">Conferindo o estado do aparelho…</div>
<h2>Como você quer ativar?</h2>

<details id="accLogin" open>
<summary>Tenho usuário e senha</summary>
<div class="body">
<p>Use o provedor, usuário e senha que a sua revenda enviou. Ao confirmar, a TV libera sozinha e fica vinculada ao painel da revenda no plano mensal de 30 dias.</p>
<form id="formLogin">
<label for="provedor">Provedor</label><input id="provedor" autocomplete="off" placeholder="Código ou nome do provedor" required>
<label for="usuario">Usuário</label><input id="usuario" autocomplete="username" placeholder="Seu usuário" required>
<label for="senha">Senha</label>
<div class="row"><input id="senha" type="password" autocomplete="current-password" placeholder="Sua senha" required><button class="ghost" type="button" id="mostrarSenha">Mostrar</button></div>
<button class="primary" type="submit">Ativar a TV</button>
</form>
</div></details>

<details id="accTrial">
<summary>Testar grátis por 7 dias — Com a sua própria lista</summary>
<div class="body">
<p>Teste o aplicativo completo por 7 dias corridos com a sua própria lista. Durante o teste, o aparelho <b>não fica vinculado a nenhum painel</b> (administrador, master ou revenda) e não consome crédito. O vínculo só acontece se você ativar o plano mensal depois.</p>
<div class="tabs" role="tablist">
<button type="button" id="tabXtream" role="tab" aria-selected="true">Xtream</button>
<button type="button" id="tabM3u" role="tab" aria-selected="false">Link M3U</button>
</div>
<form id="formTrial">
<div id="camposXtream">
<label for="servidor">Servidor</label><input id="servidor" autocomplete="off" placeholder="http://servidor.exemplo.com:8080">
<label for="trialUsuario">Usuário</label><input id="trialUsuario" autocomplete="username" placeholder="Usuário da sua lista">
<label for="trialSenha">Senha</label><input id="trialSenha" type="password" autocomplete="current-password" placeholder="Senha da sua lista">
</div>
<div id="camposM3u" hidden>
<label for="m3u">Link M3U</label><input id="m3u" autocomplete="off" placeholder="http://servidor.exemplo.com/get.php?...">
</div>
<label class="check"><input type="checkbox" id="aceite" required><span>Li e aceito os <a href="/termos" target="_blank" rel="noopener">Termos de uso</a> e a <a href="/privacidade" target="_blank" rel="noopener">Política de Privacidade</a>, incluindo um teste por aparelho/lista e a exclusão dos dados do teste após o período de graça.</span></label>
<button class="primary" type="submit">Começar o teste</button>
</form>
</div></details>

<details id="accRevenda">
<summary>Comprar com uma revenda</summary>
<div class="body">
<p>Envie o MAC e o código de vínculo para a sua revenda. Ela ativa o plano mensal de 30 dias no painel e o aparelho libera sozinho, sem você digitar mais nada na TV.</p>
<div class="actions">
<button class="ghost" type="button" id="copiarMac">Copiar o MAC</button>
<button class="ghost" type="button" id="whats">Mandar pelo WhatsApp</button>
</div>
</div></details>
</div>
<p class="msg" id="msg" role="status"></p>
</section>

<aside class="card steps">
<h2>Como funciona</h2>
<div class="step"><i></i><div><b>Abra o aplicativo na TV</b><br>Na tela de login aparecem o MAC, o código de vínculo e o QR Code do aparelho.</div></div>
<div class="step"><i></i><div><b>Escolha como ativar</b><br>Entre com os dados da revenda, teste grátis por 7 dias com a sua própria lista ou compre com uma revenda.</div></div>
<div class="step"><i></i><div><b>A TV libera sozinha</b><br>Volte para a TV: ela prepara a lista automaticamente. Listas grandes podem levar alguns minutos na primeira sincronização.</div></div>
</aside>
</main>
<footer><a href="/termos">Termos de uso</a><a href="/privacidade">Privacidade</a></footer>
<script>
(function(){
var $=function(id){return document.getElementById(id)};
var token=new URLSearchParams(location.search).get('t')||'';
var mac='',pin='',modo='xtream';
function msg(texto,classe){var m=$('msg');m.textContent=texto||'';m.className='msg '+(classe||'')}
function payload(extra){var p=Object.assign({},extra||{});if(token)p.token=token;else{p.mac=mac;p.pin=pin}return p}
function post(url,body){return fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(function(r){return r.json().catch(function(){return{}}).then(function(d){if(!r.ok)throw new Error(d.error||'Não foi possível concluir agora. Tente novamente.');return d})})}
function fmtData(ts){return new Date(ts*1000).toLocaleString('pt-BR')}
function mostrarEstado(d){
 mac=d.mac||mac;$('macAtual').textContent=mac;
 $('etapa1').hidden=true;$('etapa2').hidden=false;
 var e=$('estadoTv');
 if(d.state==='free_trial_active'){e.textContent='Teste grátis ativo neste aparelho até '+fmtData(d.free_trial.expires_at)+'. Sem vínculo com nenhum painel. Para continuar depois, ative o plano mensal com uma revenda.'}
 else if(d.state==='free_trial_expired'){e.textContent='O teste grátis deste aparelho terminou em '+fmtData(d.free_trial.expires_at)+'. Ative o plano mensal com uma revenda para continuar com os mesmos perfis.'}
 else if(d.state==='active'){e.textContent='Esta TV já está ativada até '+fmtData(d.expires)+'. É só abrir o aplicativo.'}
 else if(d.state==='trial_used'){e.textContent='Este aparelho já utilizou o teste grátis. Ative o plano mensal com uma revenda para continuar.'}
 else{e.textContent='TV ainda não ativada. Escolha uma opção abaixo.'}
}
function consultar(){msg('Conferindo o aparelho…');return post('/api/public/activate-state',payload()).then(function(d){msg('');mostrarEstado(d)}).catch(function(err){msg(err.message,'erro')})}
$('formMac').addEventListener('submit',function(ev){ev.preventDefault();mac=$('mac').value.trim();pin=$('pin').value.trim();token='';consultar()});
$('outraTv').addEventListener('click',function(){token='';mac='';pin='';history.replaceState(null,'','/ativar');$('etapa2').hidden=true;$('etapa1').hidden=false;msg('')});
$('mostrarSenha').addEventListener('click',function(){var s=$('senha');s.type=s.type==='password'?'text':'password';this.textContent=s.type==='password'?'Mostrar':'Ocultar'});
$('formLogin').addEventListener('submit',function(ev){ev.preventDefault();msg('Ativando a TV…');
 post('/api/public/activate-tv',payload({provider:$('provedor').value.trim(),username:$('usuario').value.trim(),password:$('senha').value}))
 .then(function(d){msg(d.message||'Ativação enviada. Volte para a TV.','ok');consultar()})
 .catch(function(err){msg(err.message,'erro')})});
function aba(m){modo=m;$('tabXtream').setAttribute('aria-selected',m==='xtream');$('tabM3u').setAttribute('aria-selected',m==='m3u');$('camposXtream').hidden=m!=='xtream';$('camposM3u').hidden=m!=='m3u'}
$('tabXtream').addEventListener('click',function(){aba('xtream')});
$('tabM3u').addEventListener('click',function(){aba('m3u')});
$('formTrial').addEventListener('submit',function(ev){ev.preventDefault();msg('Validando a sua lista…');
 var body=modo==='xtream'?{mode:'xtream',server:$('servidor').value.trim(),username:$('trialUsuario').value.trim(),password:$('trialSenha').value,accept:true}
 :{mode:'m3u',url:$('m3u').value.trim(),accept:true};
 post('/api/public/free-trial',payload(body)).then(function(d){
   msg('Teste grátis ativado até '+fmtData(d.expires)+'. Volte para a TV: ela prepara a sua lista automaticamente; listas grandes podem levar alguns minutos.','ok');consultar()})
 .catch(function(err){msg(err.message,'erro')})});
function textoRevenda(){return 'Olá! Quero ativar minha TV no WhoVision. MAC: '+mac+(pin?' Código de vínculo: '+pin:'')}
$('copiarMac').addEventListener('click',function(){
 var t=textoRevenda();
 if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t).then(function(){msg('MAC e código copiados.','ok')},function(){msg(t)})}
 else msg(t)});
$('whats').addEventListener('click',function(){
 var t=textoRevenda();
 if(navigator.share){navigator.share({text:t}).catch(function(){})}
 else window.open('https://wa.me/?text='+encodeURIComponent(t),'_blank','noopener')});
if(token)consultar();
})();
</script></body></html>"""

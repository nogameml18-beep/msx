"""Admin-only WhatsApp contact and draft helpers. No outbound messages are sent."""
import re
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode


def migrate(db):
    # Startup is restart-safe and existing contacts are not treated as phone numbers.
    if not any(row[1] == 'customer_whatsapp' for row in db.execute('PRAGMA table_info(client_meta)')):
        db.execute("ALTER TABLE client_meta ADD COLUMN customer_whatsapp TEXT NOT NULL DEFAULT ''")


def normalize(value):
    message = 'Informe um WhatsApp válido com DDI e DDD (ex.: 55 71 99999-9999).'
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError(message)
    value = re.sub(r'\s+', ' ', value).strip()
    if not value:
        return ''
    if not re.fullmatch(r'\+?[0-9( )-]+', value):
        raise ValueError(message)
    number = re.sub(r'[^0-9]', '', value)
    if not value.startswith('+') and len(number) in (10, 11):
        if not re.fullmatch(r'[1-9]{2}[2-9][0-9]{7,8}', number):
            raise ValueError(message)
        number = '55' + number
    if not re.fullmatch(r'[1-9][0-9]{7,14}', number):
        raise ValueError(message)
    if number.startswith('55') and not re.fullmatch(r'55[1-9]{2}[2-9][0-9]{7,8}', number):
        raise ValueError(message)
    return number


def save(db, code, number):
    db.execute("""INSERT INTO client_meta(code,customer_whatsapp) VALUES (?,?)
                  ON CONFLICT(code) DO UPDATE SET customer_whatsapp=excluded.customer_whatsapp""", (code, number))


def draft(name, expires, blocked, number, now):
    name = (name or '').strip() or 'tudo bem?'
    prefix = f"Olá {name}, " if name != 'tudo bem?' else 'Olá, tudo bem? '
    if not expires or blocked and expires > now:
        msg = 'Aqui é da WhoVision. Qualquer dúvida sobre seu acesso, estamos por aqui.'
    else:
        # Bahia/Brasília production dates, independent of the Railway container timezone.
        date = datetime.fromtimestamp(expires, timezone(timedelta(hours=-3))).strftime('%d/%m/%Y')
        remaining = expires-now
        if remaining <= 0:
            msg = f'seu acesso WhoVision venceu em {date}. Assim que quiser reativar, é só me chamar aqui.'
        elif (expires-10800)//86400-(now-10800)//86400 == 3:
            msg = f'passando para avisar que seu acesso WhoVision vence em 3 dias ({date}). Quer já garantir a renovação?'
        elif (expires-10800)//86400-(now-10800)//86400 <= 2:
            msg = f'seu acesso WhoVision vence em breve ({date}). Me avise por aqui para renovarmos sem interromper seu uso.'
        else:
            msg = f'seu acesso WhoVision foi ativado com sucesso! Validade até {date}. Qualquer dúvida, estamos por aqui.'
    message = prefix+msg
    url = 'https://wa.me/'+number+'?'+urlencode({'text':message}) if re.fullmatch(r'[1-9][0-9]{7,14}', number) else None
    return {'message':message,'url':url}


def replace_once(src, old, new):
    if old not in src:
        raise RuntimeError('Formulário administrativo incompatível com o módulo WhatsApp')
    return src.replace(old, new, 1)


def phone_input(ident, value=''):
    return (f'<label for="{ident}">WhatsApp do cliente (opcional)</label>'
            f'<input id="{ident}" name="customer_whatsapp" type="tel" autocomplete="tel" '
            f'inputmode="tel" maxlength="40" placeholder="+55 71 99999-9999" value="{value}">')


def activation_page(html, kind):
    if kind == 'trial':
        marker = '<button id="activate">Liberar 7 dias'
        html = replace_once(html, marker, phone_input('customerWhatsApp')+marker)
        html = replace_once(html, "$('name').value=devices.find(d=>d.code===$('device').value)?.name||''",
                            "const d=devices.find(d=>d.code===$('device').value);$('name').value=d?.name||'';$('customerWhatsApp').value=d?.customer_whatsapp||''")
        marker = "pending={code:$('device').value,name:$('name').value,request_id:"
        html = replace_once(html, marker, marker.replace('request_id:',"customer_whatsapp:$('customerWhatsApp').value,request_id:"))
    else:
        marker = '<label for="m3uUrl">'
        html = replace_once(html, marker, phone_input('customerWhatsApp')+marker)
        marker = "function bindPlaylist(device){"
        html = replace_once(html, marker, marker+"\n $('customerWhatsApp').value=device?.customer_whatsapp||'';")
        marker = "m3u_url:$('m3uUrl').value.trim(),"
        html = replace_once(html, marker, marker+"customer_whatsapp:$('customerWhatsApp').value,")
    return html


_DIALOG = '''<dialog id="waDialog" aria-labelledby="waDialogTitle" style="width:min(420px,92vw);padding:20px;background:var(--panel);color:inherit;border:1px solid var(--line);border-radius:14px">
<h2 id="waDialogTitle">WhatsApp do cliente</h2>
<p>Salve o contato para abrir o rascunho. Nenhuma mensagem será enviada automaticamente.</p>
<form id="waQuickForm">
'''+phone_input('waQuickNumber').replace(' (opcional)','').replace('type="tel"','required type="tel"')+'''
<p id="waFeedback" role="status"></p>
<div class="row"><button id="waCancel" type="button">Cancelar</button><button class="primary" id="waSubmit">Salvar e abrir WhatsApp</button></div>
<a id="waManualLink" hidden target="_blank" rel="noopener noreferrer">Abrir WhatsApp</a>
</form></dialog>
'''

_SCRIPT = r"""
function waDueTomorrow(d){
 return status(d)==='Ativa'&&Math.floor((d.expires-10800)/86400)-Math.floor((now()-10800)/86400)<=1;
}
function waPhoneButtons(d){
 if(d.archived)return '';
 const key=esc(d.code);
 return '<div class="row" style="gap:8px;grid-column:1/-1"><button style="min-height:42px" data-wa-action="open" data-wa-code="'+key+'">WhatsApp</button><button style="min-height:42px" data-wa-action="copy" data-wa-code="'+key+'">Copiar mensagem</button></div>';
}
document.addEventListener('click', async event=>{
 const trigger=event.target.closest('[data-wa-action]');
 if(!trigger)return;
 event.preventDefault();
 const d=allDevices.find(x=>x.code===trigger.dataset.waCode);
 if(!d||d.archived||!d.whatsapp_draft)return;
 if(trigger.dataset.waAction==='copy'){
  if(navigator.clipboard&&navigator.clipboard.writeText){
   try{await navigator.clipboard.writeText(d.whatsapp_draft.message);tell('Mensagem copiada.');return;}catch(_){}
  }
  const manual=document.createElement('textarea');
  manual.value=d.whatsapp_draft.message;
  manual.readOnly=true;
  manual.setAttribute('aria-label','Mensagem para copiar');
  trigger.parentNode.append(manual);
  manual.focus();manual.select();
  const copied=document.execCommand&&document.execCommand('copy');
  if(copied){manual.remove();trigger.focus();tell('Mensagem copiada.');}
  else{manual.onblur=()=>manual.remove();tell('Selecione e copie a mensagem manualmente.');}
  return;
 }
 if(d.whatsapp_draft.url){window.open(d.whatsapp_draft.url,'_blank','noopener,noreferrer');return;}
 const modal=$('waDialog'),field=$('waQuickNumber'),form=$('waQuickForm');
 const feedback=$('waFeedback'),manualLink=$('waManualLink'),button=$('waSubmit'),cancel=$('waCancel');
 field.value='';feedback.textContent='';manualLink.hidden=true;manualLink.removeAttribute('href');
 cancel.onclick=()=>modal.close();
 modal.onclose=()=>{if(trigger.isConnected)trigger.focus();};
 modal.oncancel=e=>{if(button.disabled)e.preventDefault();};
 form.onsubmit=async e=>{
  e.preventDefault();if(button.disabled)return;
  // Open within the touch/click gesture; navigate only to the authorized URL after saving.
  const popup=window.open('about:blank','_blank');
  if(popup)popup.opener=null;
  button.disabled=true;cancel.disabled=true;feedback.textContent='Salvando…';
  try{
   const data=await api('clients',{action:'whatsapp',code:d.code,customer_whatsapp:field.value});
   d.customer_whatsapp=data.customer_whatsapp;d.whatsapp_draft=data.whatsapp_draft;
   if(popup&&!popup.closed){popup.location.replace(d.whatsapp_draft.url);modal.close();}
   else{manualLink.href=d.whatsapp_draft.url;manualLink.hidden=false;manualLink.focus();feedback.textContent='Contato salvo. Abra o WhatsApp pelo link abaixo.';}
  } catch(error){
   if(popup&&!popup.closed)popup.close();
   feedback.textContent=error.message;
  } finally {button.disabled=false;cancel.disabled=false;}
 };
 modal.showModal();field.focus();
});
"""


def admin_page(html):
    html = replace_once(html, '<dialog id="deviceModal"', _DIALOG+'<dialog id="deviceModal"')
    marker = '<input id="editContact" maxlength="100" value="\'+esc(d.contact)+\'">'
    html = replace_once(html, marker, marker+phone_input('editWhatsApp',"'+esc(d.customer_whatsapp||'')+'"))
    marker = '<label for="m3uUrl">'
    html = replace_once(html, marker, phone_input('activationWhatsApp',"'+esc((devices.find(d=>d.code===selected)||{}).customer_whatsapp||'')+'")+marker)
    marker = 'id="claimContact"'
    # This form is generated from an HTML string. Insert immediately before its optional contact.
    if marker in html:
        html = replace_once(html, 'WhatsApp ou contato (opcional)', 'Outro contato (opcional)')
        marker = '<input id="claimContact" maxlength="100">'
        html = replace_once(html, marker, marker+phone_input('claimWhatsApp'))
        marker = "contact:$('claimContact').value"
        html = replace_once(html, marker, marker+",customer_whatsapp:$('claimWhatsApp').value")
    marker = "contact:$('editContact').value"
    html = replace_once(html, marker, marker+",customer_whatsapp:$('editWhatsApp').value")
    marker = "$('customer').value=d&&d.name||'';"
    html = replace_once(html, marker, marker+"$('activationWhatsApp').value=d&&d.customer_whatsapp||'';")
    marker = "days:365,m3u_url:$('m3uUrl').value.trim()"
    html = replace_once(html, marker, marker+",customer_whatsapp:$('activationWhatsApp').value")
    marker = "'+remoteActions(d)+'</div>'"
    html = replace_once(html, marker, "'+waPhoneButtons(d)+remoteActions(d)+'</div>'")
    # Existing "A vencer" filter/category IDs stay compatible with bookmarked URLs.
    html = replace_once(html, "filter==='A vencer'&&near3(d)||status(d)===filter",
                        "filter==='A vencer'&&near3(d)||filter==='Hoje/amanhã'&&waDueTomorrow(d)||status(d)===filter")
    html = replace_once(html, "['Todas','Ativa','A vencer','Vencida','Pendente','Bloqueada']",
                        "['Todas','Ativa','A vencer','Hoje/amanhã','Vencida','Pendente','Bloqueada']")
    html = replace_once(html, "+x+' '+(x==='Todas'?devices.length:x==='A vencer'?soon:devices.filter(d=>status(d)===x).length)",
                        "+(x==='A vencer'?'Vencendo em 3 dias':x)+' '+(x==='Todas'?devices.length:x==='A vencer'?devices.filter(near3).length:x==='Hoje/amanhã'?devices.filter(waDueTomorrow).length:devices.filter(d=>status(d)===x).length)")
    return replace_once(html, '</script></body></html>', _SCRIPT+'</script></body></html>')

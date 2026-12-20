// Packaged only in the Android app. Register keyboard capture before /tv starts.
(function () {
  'use strict';
  if (window !== top || location.pathname !== '/tv' ||
      new URLSearchParams(location.search).get('from') === 'msx') return;
  let dialog, primary, later, previous, progress, status, bridge, installed;
  let downloading = false, checking = false, mandatory = false;

  function close() {
    if (!dialog || mandatory || downloading) return;
    dialog.close();
    dialog.remove();
    dialog = null;
    if (previous && previous.isConnected) previous.focus();
  }

  function key(e) {
    if (!dialog) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    if (e.type !== 'keydown') return;
    if (['Escape','GoBack','Backspace','BrowserBack'].includes(e.key) ||
        [4,461,10009].includes(e.keyCode)) return close();
    if (downloading) return;
    if (e.key === 'Enter' || e.keyCode === 23 || e.keyCode === 66 || e.key === ' ') {
      if (!e.repeat) (document.activeElement === later ? later : primary).click();
    } else if (e.key.startsWith('Arrow') || e.key === 'Tab') {
      if (!mandatory && document.activeElement === primary) later.focus();
      else primary.focus();
    }
  }

  function render(info) {
    previous = document.activeElement;
    mandatory = info.mandatory === true;
    dialog = document.createElement('dialog');
    dialog.id = 'wvUpdateDialog';
    dialog.setAttribute('aria-labelledby', 'wvUpdateTitle');
    dialog.innerHTML = `
      <h2 id="wvUpdateTitle">Nova atualização disponível</h2>
      <p class="versions"></p><div class="notes"></div>
      <progress max="100" value="0" hidden></progress>
      <p role="status" aria-live="polite"></p>
      <div class="actions"><button>Atualizar agora</button><button>Mais tarde</button></div>`;
    dialog.querySelector('.versions').textContent =
      'Versão atual ' + installed.versionName + '  →  Nova versão ' + info.versionName;
    dialog.querySelector('.notes').textContent = info.changelog || '';
    progress = dialog.querySelector('progress');
    status = dialog.querySelector('[role=status]');
    [primary, later] = dialog.querySelectorAll('button');
    if (mandatory) later.remove();
    later.onclick = close;
    dialog.oncancel = e => { e.preventDefault(); close(); };
    primary.onclick = () => {
      if (downloading) return;
      downloading = true;
      primary.disabled = later.disabled = true;
      update({percent: 0});
      try {
        if (bridge.downloadAndInstallUpdate(info.apkUrl, info.sha256 || '') === false) fail('error');
      } catch (_) { fail('error'); }
    };
    document.body.appendChild(dialog);
    dialog.showModal();
    primary.focus();
  }

  function fail(reason) {
    downloading = false;
    progress.hidden = true;
    status.textContent = ({
      denied: 'Permita instalar apps desta fonte para continuar.',
      invalid: 'O pacote, a versão ou a assinatura do APK não corresponde ao aplicativo.',
      cancelled: 'Instalação não concluída.'
    })[reason] || 'Não foi possível atualizar. Tente novamente.';
    primary.disabled = later.disabled = false;
    primary.focus();
  }

  function update(detail) {
    if (!dialog || !downloading || !detail) return;
    if (['error','denied','invalid','cancelled'].includes(detail.status)) return fail(detail.status);
    progress.hidden = false;
    progress.value = Math.min(100, Math.max(0, Number(detail.percent) || 0));
    status.textContent = ({
      ready: 'Download concluído. Preparando instalação…',
      permission: 'Autorize a instalação nas configurações do Android.',
      installing: 'Confirme a instalação no Android.'
    })[detail.status] || 'Baixando atualização... ' + progress.value + '%';
  }

  async function check(label) {
    if (checking || dialog) return;
    checking = true;
    if (label) label.textContent = 'Buscando atualizações…';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch('/api/android/version?versionCode=' + encodeURIComponent(installed.versionCode), {cache:'no-store', signal:controller.signal});
      if (!response.ok) throw Error();
      const info = await response.json();
      if (!Number.isInteger(info.versionCode)) throw Error();
      if (info.versionCode > installed.versionCode) {
        if (!info.versionName || new URL(info.apkUrl).protocol !== 'https:') throw Error();
        if (label) label.textContent = '';
        render(info);
      } else if (label) label.textContent = 'Seu aplicativo já está na versão mais recente';
    } catch (_) {
      if (label) label.textContent = 'Não foi possível buscar atualizações. Tente novamente.';
    } finally {
      clearTimeout(timeout);
      checking = false;
    }
  }

  function settings() {
    const options = document.querySelector('.settingsScreen .settingsLayout > div:last-child');
    if (!options || options.querySelector('#wvAppUpdate')) return;
    const section = document.createElement('section');
    section.id = 'wvAppUpdate';
    section.className = 'settingsSection';
    section.innerHTML = `<h3>Atualização do aplicativo</h3>
      <div class="settingsOptions"><button class="settingsButton">
      <span class="settingsIcon">↓</span><span class="settingsText">
      <strong>Buscar atualizações</strong><small></small></span></button></div>
      <div role="status" aria-live="polite"></div>`;
    section.querySelector('small').textContent = 'Versão instalada ' + installed.versionName;
    section.querySelector('button').onclick = () => check(section.querySelector('[role=status]'));
    options.appendChild(section);
  }

  document.addEventListener('DOMContentLoaded', () => {
    bridge = window.WhoVisionNative;
    if (!bridge || typeof bridge.getAppVersion !== 'function') return;
    installed = bridge.getAppVersion();
    if (!installed || installed.selfUpdateEnabled !== true || window.WhoVisionServerUpdateUi === true) return;
    if (!bridge.downloadAndInstallUpdate && window.wvUpdate) {
      bridge.downloadAndInstallUpdate = url => { window.wvUpdate.postMessage(url); return true; };
    }
    if (typeof bridge.downloadAndInstallUpdate !== 'function') return;
    window.addEventListener('whovision-update-progress', e => update(e.detail));
    const style = document.createElement('style');
    style.textContent = `
      #wvUpdateDialog::backdrop{background:rgba(0,0,0,.85)}
      #wvUpdateDialog{position:fixed;inset:0;margin:auto;box-sizing:border-box;width:min(92vw,620px);
        max-height:92vh;overflow:auto;padding:clamp(18px,4vh,36px);background:#11101a;color:white;
        border:1px solid #8045d3;border-radius:20px;font:clamp(16px,2.3vh,21px)/1.4 system-ui}
      #wvUpdateDialog h2{font-size:1.35em;margin:0}
      #wvUpdateDialog p{margin:12px 0;color:#dac6ff;overflow-wrap:anywhere}
      #wvUpdateDialog .notes{white-space:pre-wrap;overflow-wrap:anywhere;max-height:28vh;overflow:auto}
      #wvUpdateDialog progress{width:100%;accent-color:#9858ff;margin-top:16px}
      #wvUpdateDialog .actions{display:flex;gap:14px;flex-wrap:wrap;margin-top:20px}
      #wvUpdateDialog button{flex:1 0 auto;font:inherit;font-weight:600;padding:12px 16px;
        background:#302939;color:white;border:0;border-radius:10px}
      #wvUpdateDialog button:first-child{background:#6d28d9}
      #wvUpdateDialog button:focus,#wvAppUpdate button:focus{outline:3px solid white!important;outline-offset:3px}
      #wvUpdateDialog button:disabled{opacity:.55}
      #wvAppUpdate [role=status]{color:#ded1ff;white-space:normal}
      @media(orientation:portrait){#wvUpdateDialog .actions{flex-direction:column}}`;
    document.head.appendChild(style);
    const content = document.getElementById('content');
    if (content) new MutationObserver(settings).observe(content, {childList:true});
    settings();
    check();
  }, {once:true});
  window.addEventListener('keydown', key, true);
  window.addEventListener('keyup', key, true);
})();

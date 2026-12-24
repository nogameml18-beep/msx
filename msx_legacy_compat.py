"""Compatibilidade MSX TVs antigas: polyfills ES6 + fallback TVX.

Plugin/cinema rodam em Samsung/LG antigas sem Object.assign etc.
Injeta polyfills antes de qualquer script e, se tvx-plugin externo
não carregar, define shim mínimo postMessage para callback chegar.
"""
POLYFILL = """<script>
(function(){'use strict';
if(!Object.assign){Object.assign=function(t){if(t==null)throw new TypeError('assign');var o=Object(t);for(var i=1;i<arguments.length;i++){var s=arguments[i];if(s==null)continue;for(var k in s){if(Object.prototype.hasOwnProperty.call(s,k))o[k]=s[k]}}return o}}
if(!Array.prototype.includes){Array.prototype.includes=function(v){return this.indexOf(v)!==-1}}
if(!String.prototype.includes){String.prototype.includes=function(v){return this.indexOf(v)!==-1}}
if(!String.prototype.startsWith){String.prototype.startsWith=function(v){return this.slice(0,String(v).length)===String(v)}}
if(!String.prototype.endsWith){String.prototype.endsWith=function(v){var s=String(v);return this.slice(this.length-s.length)===s}}
if(!Array.from){Array.from=function(a){var r=[];if(a==null)return r;for(var i=0;i<a.length;i++)r.push(a[i]);return r}}
if(!Number.isFinite){Number.isFinite=function(v){return typeof v==='number'&&isFinite(v)}}
if(!String.prototype.padStart){String.prototype.padStart=function(n,c){var s=String(this);c=c?String(c):' ';while(s.length<n)s=c+s;return s.slice(0,Math.max(n,s.length))}}
})();
</script>"""

FALLBACK = """<script>
(function(){'use strict';
if(window.TVXPluginTools&&window.TVXInteractionPlugin)return;
var handler=null;
window.TVXInteractionPlugin={
 setupHandler:function(h){handler=h},
 init:function(){try{if(handler&&handler.init)handler.init()}catch(e){}
   try{if(handler&&handler.ready)handler.ready()}catch(e){}
   try{parent.postMessage(JSON.stringify({type:'interaction',action:'init'}),'*')}catch(e){}},
 executeAction:function(a){try{parent.postMessage(JSON.stringify({type:'interaction',action:a}),'*')}catch(e){}}
};
window.TVXPluginTools={onReady:function(cb){try{cb()}catch(e){
  try{document.body.innerHTML='<div style="color:#fff;font:28px Arial;padding:60px">WhoVision: erro ao iniciar na TV ('+(e&&e.message||e)+'). Feche e abra novamente.</div>'}catch(_){}}}};
window.addEventListener('message',function(ev){
 var d=ev.data;try{if(typeof d==='string')d=JSON.parse(d)}catch(e){return}
 if(!d||!handler||!handler.handleRequest)return;
 var id=d.id||d.requestId||d.action||'home';
 handler.handleRequest(id,d.data||{},function(content){
   try{parent.postMessage(JSON.stringify({type:'interaction',id:id,content:content}),'*')}catch(e){}
 });
});
})();
</script>"""


def with_legacy_compat(html):
    if 'wv-legacy-compat' in html:
        return html
    marker = '<!--wv-legacy-compat-->'
    if '<head>' in html:
        html = html.replace('<head>', '<head>' + marker + POLYFILL, 1)
    else:
        html = marker + POLYFILL + html
    # fallback logo após script externo tvx (ou antes do fechamento head)
    idx = html.find('tvx-plugin.min.js')
    if idx != -1:
        end = html.find('</script>', idx)
        if end != -1:
            html = html[:end + 9] + FALLBACK + html[end + 9:]
            return html
    return html.replace('</head>', FALLBACK + '</head>', 1)

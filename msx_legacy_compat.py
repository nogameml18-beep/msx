"""Polyfills das TVs antigas e comunicação local do plugin com o MSX."""
POLYFILL = """<script type="text/javascript">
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

SDK_TAG = '<script src="https://msx.benzac.de/js/tvx-plugin.min.js"></script>'

# The interaction iframe only needs init, data, requests and executeAction.
# Keep these local so a CDN outage cannot block the very first MSX request.
FALLBACK = r"""<script type="text/javascript">
(function(){
 'use strict';
 if(window.TVXPluginTools&&window.TVXInteractionPlugin)return;
 if(window.parent===window){
  // Standalone SDK host, outside the interaction iframe.
  window.TVXPluginTools={onReady:function(cb){
   var sdk=document.createElement('script');
   sdk.src='https://msx.benzac.de/js/tvx-plugin.min.js';
   sdk.onload=function(){if(window.TVXInteractionPlugin)cb()};
   document.head.appendChild(sdk)
  }};
  return
 }
 var host=window.parent,origin='',handler=null,started=false;
 function allowed(value){
  // The embedded Android and TV apps can run from a local document.
  return value==='null'||value==='file://'||value==='https://appassets.androidplatform.net'||
   /^https?:\/\/(?:msx\.benzac\.de|msxapp\.de|localhost(?::[0-9]+)?)$/.test(value)
 }
 function send(action,data){
  var target=!origin||origin==='null'||origin==='file://'?'*':origin;
  host.postMessage({type:'interactionPlugin',sender:'plugin',target:'app',
   action:action,data:data==null?null:data},target)
 }
 function deliver(item){
  if(!item||typeof item!=='object')return;
  if(typeof item.requestId==='string'&&item.requestId&&typeof item.dataId==='string'&&item.dataId){
   var replied=false;
   handler.handleRequest(item.dataId,item.data,function(content){
    if(replied)return;
    replied=true;
    send('response:'+item.requestId,content)
   })
  }else if(item.event){handler.handleEvent(item)}
  else{handler.handleData(item)}
 }
 function receive(event){
  if(event.source!==host||!allowed(event.origin)||(origin&&event.origin!==origin))return;
  var msg=event.data;
  if(!msg||msg.type!=='interactionPlugin')return;
  if(msg.init===1){
   if(origin)return;
   origin=event.origin;
   handler.ready();
   if(Array.isArray(msg.data))msg.data.forEach(deliver);
   else deliver(msg.data)
  }else if(origin)deliver(msg.data)
 }
 window.TVXPluginTools={onReady:function(cb){cb()}};
 window.TVXInteractionPlugin={
  setupHandler:function(h){handler=h},
  init:function(){
   if(started||!handler)return;
   started=true;
   handler.init();
   window.addEventListener('message',receive,false);
   send('interaction:init')
  },
  isReady:function(){return !!origin},
  executeAction:function(action,data){if(!origin)return false;send(action,data);return true}
 };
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
    # Never impersonate a ready interaction plugin on /tv or /msx/cinema.
    return html.replace(SDK_TAG, FALLBACK, 1)

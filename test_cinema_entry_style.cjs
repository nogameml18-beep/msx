'use strict';
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const python = fs.readFileSync('server.py','utf8');
const entry = python.slice(python.indexOf('function wvCinemaEntryQr(){'),python.indexOf('function androidEntryInit(){'));
assert.ok(entry.includes('function wvCinemaAndroidHeading('));
assert.doesNotMatch(entry,/=>|\?\.|\b(?:let|const)\s/,'activation helper remains suitable for legacy Chromium');
assert.match(python,/'WV_ENTRY_PORTAL_QR', pix_payload\.qr_svg_base64\('https:\/\/tv\.whovision\.online\/admin'\)/);
function node(tag,cls,value) {
  return {tag,cls,value,children:[],attr:{},
    appendChild(child){this.children.push(child);return child},
    setAttribute(k,v){this.attr[k]=v}};
}
const dialog = node('dialog');
let body;
const ctx=vm.createContext({el:node,
   $:id=>{assert.equal(id,'settingsModal');return dialog},
   btn:(name,fn)=>({name,fn,attrs:{},setAttribute(k,v){this.attrs[k]=v}}),
   settingsModal:(title,build)=>{dialog.title=title;body=node('section');build(body)}});
vm.runInContext(entry,ctx);
const heading = ctx.wvCinemaAndroidHeading(node('h1'));
const qr=heading.children[1].children[1].children[0];
assert.equal(qr.src,'data:image/svg+xml;base64,WV_ENTRY_PORTAL_QR');
assert.equal(heading.children[1].children[1].children[1].children.length,3);
const secret=ctx.wvCinemaEntrySecret();
secret.fn();
assert.equal(ctx.modalReturn,secret,'Back restores the invoking control');
assert.equal(dialog.attr['aria-label'],'Senha do MAC');
assert.equal(body.children.some(n=>n.tag==='input'),false,'no password disclosure or insecure device-side mutation form');
console.log('Cinema entry: local fixed-URL QR, three instructions and safe password dialog passed');

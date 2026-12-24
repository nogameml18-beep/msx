'use strict';
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');
const html = execFileSync(process.env.PYTHON || 'python', ['-c','from admin_v2_page import render; print(render())'], {encoding:'utf8'});
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
const now = Math.floor(Date.now()/1000);
const fixtures = [
 {code:'active', name:'Cliente ativo', expires:now+500000, platform:'android_tv', platform_observed_at:now},
 {code:'soon', name:'Cliente a vencer', expires:now+10000, platform:'android_tv', platform_observed_at:now},
 {code:'expired', name:'Cliente vencido', expires:now-10000, platform:'msx_lg', platform_observed_at:now},
 {code:'blocked', name:'Cliente bloqueado', expires:now+500000, blocked:true, platform:'msx_generic', platform_observed_at:now},
 {code:'pending', name:'Cliente pendente', expires:0},
];
const nodes = new Map();
const ctx = vm.createContext({URLSearchParams,window:{addEventListener(){}},history:{replaceState(){},pushState(){},back(){}}, location:{pathname:'/admin',search:''}, document:{getElementById(id){if(!nodes.has(id))nodes.set(id,{});return nodes.get(id)}, addEventListener(){}}, fixtures, setTimeout, clearTimeout, setInterval:()=>0, clearInterval(){}});
// Render the real UI with the authenticated, already-scoped device list. No backend calls.
vm.runInContext(script.replace(/load\(\)\.catch\(\(\)=>\{\}\);\s*$/, ''),ctx);
vm.runInContext("account={role:'reseller'}; devices=fixtures; summary={credits:7}; drawHome()",ctx);
const home=nodes.get('page').innerHTML;
for(const [filter,count] of [['all',5],['active',2],['soon',1],['expired',1],['blocked',1],['pending',1]]) {
 const card=home.match(new RegExp('<button[^>]*data-filter="'+filter+'"[^>]*>[\\s\\S]*?<\\/button>'));
 assert.ok(card, 'Home must expose a real metric for '+filter);
 assert.match(card[0], new RegExp('<strong[^>]*>'+count+'</strong>'),filter);
 vm.runInContext(`filter=${JSON.stringify(filter)}; query=''; groupFilter='';`,ctx);
 assert.equal(vm.runInContext('visibleClients().length',ctx),count,filter+' opens the matching client list');
}
assert.match(home, /<h2>Plataformas<\/h2>/);
assert.match(home, /data-platform-count="2"[^>]*>[\s\S]*?Android TV/);
assert.match(home, /data-platform-count="1"[^>]*>[\s\S]*?LG/);
assert.match(home, /data-platform-count="1"[^>]*>[\s\S]*?Cliente genérico/);
assert.match(home, /data-platform-count="1"[^>]*>[\s\S]*?Não identificado/);
assert.match(home, /Saldo de créditos/);
assert.match(home, /<strong>7<\/strong>/);
assert.doesNotMatch(home, /Incluídos nos ativos|Com validade vigente|Todos os aparelhos/, 'Metric cards stay title + number only');
vm.runInContext('drawClients()',ctx);
assert.match(nodes.get('page').innerHTML, /data-filter="pending" aria-pressed="true"/);
assert.match(nodes.get('rows').innerHTML,/Cliente pendente/);
assert.doesNotMatch(nodes.get('rows').innerHTML,/Cliente bloqueado/);
console.log('Dashboard and filters: real scoped counts, balance and matching pending client');

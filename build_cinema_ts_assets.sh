#!/bin/sh
set -eu
# Local candidate package only. Reviewed CI evidence: run 48192409351, job 147923374966.
# Retain exact upstream archive (including source files and license) with the bundle.
# Do not enable distribution or alter the production build with this script.
dest="${1:-vendor/cinema-ts}"
mkdir -p "$dest"
dest="$(cd "$dest" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
export npm_config_registry=https://registry.npmjs.org/
npm pack --ignore-scripts --silent mediabunny@1.66.5 >/dev/null
npm view mediabunny@1.66.5 dist.integrity --json > registry-integrity.json
node - <<'NODE'
const fs=require('node:fs'),crypto=require('node:crypto');
const expected='sha512-g2H+TdA0cKszM4ZKae9JszxWKLUpmte1Je/F9TY5Et0uO9a6k82V7HGrI3X9RT6ILFOK3Vi2nB9SjifWn5yyPw==';
const actual='sha512-'+crypto.createHash('sha512').update(fs.readFileSync('mediabunny-1.66.5.tgz')).digest('base64');
if(actual!==expected||JSON.parse(fs.readFileSync('registry-integrity.json','utf8'))!==expected)throw Error('Pinned Mediabunny archive integrity mismatch');
NODE
tar -xOzf mediabunny-1.66.5.tgz package/dist/bundles/mediabunny.mjs > mediabunny.mjs
tar -xOzf mediabunny-1.66.5.tgz package/LICENSE > mediabunny.LICENSE
tar -tzf mediabunny-1.66.5.tgz > files.txt
node --input-type=module - <<'NODE'
import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import * as engine from './mediabunny.mjs';
const sha=file=>createHash('sha256').update(readFileSync(file)).digest('hex');
const bundle='10d057e8c1083f9bcdbf7e7bd3a4bc48f71484c199574aabf8eaa60d9efd6b66';
const license='3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04';
if(sha('mediabunny.mjs')!==bundle||sha('mediabunny.LICENSE')!==license)throw Error('Pinned extracted asset integrity mismatch');
const sources=readFileSync('files.txt','utf8').split('\n').filter(x=>x.startsWith('package/src/')&&/\.tsx?$/.test(x));
if(sources.length!==67)throw Error('Unexpected upstream source inventory');
for(const api of ['Input','CustomSource','VideoSampleSink','AudioSampleSink','MpegTsInputFormat']){
 if(typeof engine[api]!=='function')throw Error('Missing API '+api);
}
writeFileSync('NOTICE.txt','Mediabunny 1.66.5 — MPL-2.0\nUnmodified upstream bundle. See mediabunny.LICENSE.\nExact upstream package with source: mediabunny-1.66.5.tgz\nUpstream: https://github.com/Vanilagy/mediabunny/tree/52ca0157194bad6ae3f2a4238cf7cffaa7b8449a\nLocal qualification only; public distribution requires separate review.\n');
console.log('WV_TS_PINNED_PACKAGE '+JSON.stringify({bundleSha256:bundle,licenseSha256:license,sourceFiles:sources.length,api:'PASS'}));
NODE
for file in mediabunny.mjs mediabunny.LICENSE mediabunny-1.66.5.tgz NOTICE.txt; do
  cp "$file" "$dest/$file"
done

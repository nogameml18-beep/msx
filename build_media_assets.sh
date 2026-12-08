#!/bin/sh
set -eu
# Fetch exact releases at build time; no third-party CDN at runtime.
dest="${1:-vendor}"
mkdir -p "$dest"
dest="$(cd "$dest" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
# Force the public registry for these public packages. Validate each downloaded
# tarball before extracting anything, and record the verified SHA-512.
export npm_config_registry=https://registry.npmjs.org/
verify_package() {
  package="$1"
  archive="$2"
  expected="$(npm view "$package" dist.integrity --json)"
  node - "$archive" "$expected" <<'NODE'
const fs = require('node:fs');
const crypto = require('node:crypto');
const [archive, metadata] = process.argv.slice(2);
const expected = JSON.parse(metadata);
if (typeof expected !== 'string' || !/^sha512-[A-Za-z0-9+/]{86}==$/.test(expected)) {
  throw new Error('Missing or invalid SHA-512 registry integrity');
}
const actual = 'sha512-' + crypto.createHash('sha512').update(fs.readFileSync(archive)).digest('base64');
if (actual !== expected) throw new Error('Media package integrity mismatch: ' + archive);
console.log(archive + ' ' + actual);
NODE
}
npm pack --ignore-scripts --silent hls.js@1.7.4 >/dev/null
npm pack --ignore-scripts --silent mpegts.js@1.8.2 >/dev/null
verify_package hls.js@1.7.4 hls.js-1.7.4.tgz
verify_package mpegts.js@1.8.2 mpegts.js-1.8.2.tgz
tar -xOzf hls.js-1.7.4.tgz package/dist/hls.min.js > "$dest/hls.min.js"
# The published npm tarball uses dist/mpegts.js as its main bundle.
tar -xOzf mpegts.js-1.8.2.tgz package/dist/mpegts.js > "$dest/mpegts.min.js"
tar -xOzf hls.js-1.7.4.tgz package/LICENSE > "$dest/hls.LICENSE"
tar -xOzf mpegts.js-1.8.2.tgz package/LICENSE > "$dest/mpegts.LICENSE"
test -s "$dest/hls.min.js"
test -s "$dest/mpegts.min.js"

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
# tarball against the committed SHA-512 before extracting anything.
# Digests recorded by successful CI run 48100568705, job 147598456586.
# Updating a player version requires independently reviewing its new digest.
export npm_config_registry=https://registry.npmjs.org/
verify_package() {
  package="$1"
  archive="$2"
  expected="$3"
  metadata="$(npm view "$package" dist.integrity --json)"
  node - "$archive" "$expected" "$metadata" <<'NODE'
const fs = require('node:fs');
const crypto = require('node:crypto');
const [archive, expected, metadata] = process.argv.slice(2);
if (typeof expected !== 'string' || !/^sha512-[A-Za-z0-9+/]{86}==$/.test(expected)) {
  throw new Error('Missing or invalid pinned SHA-512 integrity');
}
if (JSON.parse(metadata) !== expected) throw new Error('Registry integrity differs from pinned digest: ' + archive);
const actual = 'sha512-' + crypto.createHash('sha512').update(fs.readFileSync(archive)).digest('base64');
if (actual !== expected) throw new Error('Media package integrity mismatch: ' + archive);
console.log(archive + ' ' + actual);
NODE
}
npm pack --ignore-scripts --silent hls.js@1.7.4 >/dev/null
npm pack --ignore-scripts --silent mpegts.js@1.8.2 >/dev/null
verify_package hls.js@1.7.4 hls.js-1.7.4.tgz 'sha512-3GlxGdPvT2YHvQYOt+yOzT/DEior/qJVNIylHA77kgeoBTdQQqi70GwefNEUmHQeNGyjC8U62+bruqW/Tpm+tg=='
verify_package mpegts.js@1.8.2 mpegts.js-1.8.2.tgz 'sha512-cZYMa5muASH55wrS6JK5IGkUqnCA96c0f+WdnW91jIK9s/N6NzjmTQDJNYg9A5u/G2Q5nj2b3w1Zwzze/9guxA=='
tar -xOzf hls.js-1.7.4.tgz package/dist/hls.min.js > "$dest/hls.min.js"
# The published npm tarball uses dist/mpegts.js as its main bundle.
tar -xOzf mpegts.js-1.8.2.tgz package/dist/mpegts.js > "$dest/mpegts.min.js"
tar -xOzf hls.js-1.7.4.tgz package/LICENSE > "$dest/hls.LICENSE"
tar -xOzf mpegts.js-1.8.2.tgz package/LICENSE > "$dest/mpegts.LICENSE"
test -s "$dest/hls.min.js"
test -s "$dest/mpegts.min.js"

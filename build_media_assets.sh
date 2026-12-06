#!/bin/sh
set -eu
# Fetch exact releases at build time; no third-party CDN at runtime.
dest="${1:-vendor}"
mkdir -p "$dest"
dest="$(cd "$dest" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
npm pack --ignore-scripts --silent hls.js@1.6.13 >/dev/null
npm pack --ignore-scripts --silent mpegts.js@1.8.2 >/dev/null
tar -xOzf hls.js-1.6.13.tgz package/dist/hls.min.js > "$dest/hls.min.js"
# The published npm tarball uses dist/mpegts.js as its main bundle.
tar -xOzf mpegts.js-1.8.2.tgz package/dist/mpegts.js > "$dest/mpegts.min.js"
tar -xOzf hls.js-1.6.13.tgz package/LICENSE > "$dest/hls.LICENSE"
tar -xOzf mpegts.js-1.8.2.tgz package/LICENSE > "$dest/mpegts.LICENSE"
test -s "$dest/hls.min.js"
test -s "$dest/mpegts.min.js"

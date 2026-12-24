"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { spawnSync } = require("node:child_process");
const root = path.resolve(__dirname, "..");
const cli = process.env.WV_BRS_PATH || require.resolve("brs/bin/cli.js");
// The off-device interpreter scans components recursively by default; after
// npm ci it trips on XML fixtures inside dependencies. Pure contract tests
// do not require SceneGraph components. Isolate the pkg filesystem root.
const pkgRoot = fs.mkdtempSync(path.join(os.tmpdir(), "wv-roku-contract-"));
let result;
try {
  result = spawnSync(process.execPath, [cli, "-r", pkgRoot, path.join(root, "source/ApiContract.brs"), path.join(root, "tests/contract.brs")], {cwd: pkgRoot, encoding: "utf8"});
} finally {
  fs.rmSync(pkgRoot, {recursive: true, force: true});
}
assert.equal(result.status, 0, result.stderr);
assert.match(result.stdout, /CONTRACT PASS/, result.stdout);
assert.doesNotMatch(result.stdout, /FAIL:/, result.stdout);
const task = fs.readFileSync(path.join(root,"components/ApiTask.brs"),"utf8");
assert.match(task,/https:\/\/tv\.whovision\.online\/api\/device\//);
assert.match(task,/EnablePeerVerification\(true\)/);
assert.match(task,/EnableHostVerification\(true\)/);
assert.match(task,/post\("register", \{\}\)/);
assert.match(task,/registry\.Flush\(\)/);
assert.doesNotMatch(task,/native_mac|parental_grant|adult_category|\bprint\b/i);
assert.match(task,/force_logout_at/);
const cloudTransport = task.slice(task.indexOf("function cloudExchange"), task.indexOf("function getCloud"));
assert.match(cloudTransport, /transfer\.SetRequest\("PUT"\)\s*started=transfer\.AsyncPostFromString\(FormatJson\(body\)\)/);
assert.match(cloudTransport, /transfer\.AsyncGetToString\(\)/);
const presenceTransport = task.slice(task.indexOf("function presenceExchange"));
assert.match(presenceTransport, /profile-cloud\/presence/);
assert.match(presenceTransport, /AsyncPostFromString\(FormatJson\(body\)\)/);
assert.doesNotMatch(presenceTransport, /SetRequest\("PUT"\)/);
const ui = fs.readFileSync(path.join(root,"components/WhoVisionScene.xml"),"utf8");
assert.match(ui,/<Video id="video"/);
assert.match(ui,/<MarkupGrid id="titles"/);
assert.match(ui,/<LabelList id="categories"/);
// FHD bounds: rank grid has two rows of 5, with 10 real card slots.
assert.match(ui, /<MarkupGrid id="homeRanks"[^>]*translation="\[0,304\]"[^>]*itemSize="\[254,173\]"[^>]*itemSpacing="\[18,12\]"[^>]*numColumns="5" numRows="2"/);
assert.ok(86+330+5*254+4*18 <= 1920-86, "rank grid honors horizontal overscan");
assert.ok(167+122+304+2*173+12 <= 1080-86, "rank grid honors vertical overscan");
const rankTile = fs.readFileSync(path.join(root,"components/RankTile.xml"),"utf8");
assert.match(rankTile, /<Rectangle id="outline" width="254" height="173"/);
const scene = fs.readFileSync(path.join(root,"components/WhoVisionScene.brs"),"utf8");
assert.match(scene,/m\.homeRanks\.jumpToItem=m\.homeFocus/);
assert.match(scene,/m\.pageHint\.visible=false/);
assert.match(task,/post\(query\.endpoint,query\.body\)/);
console.log(result.stdout.trim());
console.log("NATIVE CONTRACT + STATIC SECURITY PASS");

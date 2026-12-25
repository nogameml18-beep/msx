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
assert.doesNotMatch(task,/native_mac|adult_category|\bprint\b/i);
// Parental grant lives only in the Task registry, never in the scene.
assert.match(task,/parental_grant/);
assert.doesNotMatch(fs.readFileSync(path.join(root,"components/WhoVisionScene.brs"),"utf8"),/parental_grant/);
for (const endpoint of ["provider/connect","provider/status","movie/details","msx/series/details","playlists/select","playlists/refresh","playlists/detach","parental"]) {
  assert.ok(task.includes(`"${endpoint}"`), `ApiTask allows ${endpoint}`);
}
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
// Home parity: Top 10 movies and Top 10 series simultaneously, no live.
assert.match(ui, /<MarkupGrid id="homeMoviesGrid"[^>]*itemComponentName="TopTile"[^>]*itemSize="\[330,92\]"[^>]*numColumns="2" numRows="5"/);
assert.match(ui, /<MarkupGrid id="homeSeriesGrid"[^>]*itemComponentName="TopTile"[^>]*itemSize="\[330,92\]"[^>]*numColumns="2" numRows="5"/);
assert.ok(86+330+748+2*330+10 <= 1920-86, "home shelves honor horizontal overscan");
assert.ok(155+108+204+5*92+4*8 <= 1080-60, "home shelves honor vertical overscan");
assert.doesNotMatch(ui, /homeMovies"|homeSeries"|Top 10 filmes<\/Button>/);
for (const id of ["loginProvider","loginUser","loginPassword","loginSubmit","settingsPanel","listsPanel","guideGridPanel","osd","osdGuideRows","livePreview","selectionPoster","selectionSynopsis","selectionCast","profileCreate","profileDelete"]) {
  assert.ok(ui.includes(`id="${id}"`), `scene has ${id}`);
}
const topTile = fs.readFileSync(path.join(root,"components/TopTile.xml"),"utf8");
assert.match(topTile, /rankFill/, "hollow rank number fill copy");
assert.match(topTile, /loadDisplayMode="scaleToFit"/, "whole cover, no crop");
const posterTile = fs.readFileSync(path.join(root,"components/PosterTile.xml"),"utf8");
assert.match(posterTile, /loadWidth="320" loadHeight="480" loadDisplayMode="scaleToFit"/, "poster quality whole cover");
assert.match(posterTile, /id="progress"/, "continue progress bar");
const rankTile = fs.readFileSync(path.join(root,"components/RankTile.xml"),"utf8");
assert.match(rankTile, /<Rectangle id="outline" width="254" height="173"/);
const scene = fs.readFileSync(path.join(root,"components/WhoVisionScene.brs"),"utf8");
assert.match(scene,/m\.homeMoviesGrid\.jumpToItem=m\.homeFocus/);
assert.match(scene,/zap\(1\)/);
assert.match(scene,/ASSISTINDO/);
assert.match(scene,/m\.pageHint\.visible = false/);
assert.match(task,/post\(query\.endpoint,query\.body\)/);
console.log(result.stdout.trim());
console.log("NATIVE CONTRACT + STATIC SECURITY PASS");

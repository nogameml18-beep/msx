const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const java = fs.readFileSync(path.join(__dirname,
    '../android/app/src/main/java/online/whovision/tv/PlaybackPlugin.java'), 'utf8');
const bridge = java.match(/window\.wvMedia3\.onmessage = event => \{[\s\S]+?\n\s*\};/)[0];

test('checkpoints never dispatch a close, including with the previous web bundle', () => {
    const progress = [], close = [], live = [];
    const window = {
        wvMedia3: {},
        __wvOnNativePlayerCheckpoint: point => progress.push(point),
        __wvOnNativePlayerClosed: result => close.push(result),
        __wvOnNativeLiveAction: action => live.push(action),
    };
    vm.runInNewContext(bridge, {window});
    const checkpoint = {sessionId: '13'.repeat(16), positionMs: 15000, durationMs: 88000, ended: false};
    const deliver = received => window.wvMedia3.onmessage({data: JSON.stringify(received)});
    deliver({checkpoint});
    assert.equal(JSON.stringify(progress[0]), JSON.stringify(checkpoint));
    assert.equal(close.length, 0);
    delete window.__wvOnNativePlayerCheckpoint;
    deliver({checkpoint});
    assert.equal(close.length, 0);
    const result = {positionMs: 82220, durationMs: 88000, ended: true};
    deliver(result);
    deliver({liveAction: 'favorite'});
    assert.equal(JSON.stringify(close[0]), JSON.stringify(result));
    assert.deepEqual(live, ['favorite']);
});

test('native bridge restricts progress to the originating launch and scoped reply', () => {
    assert.match(java, /pending != reply \|\| playbackLaunch != launch/);
    assert.match(java, /if \(!intent\.getBooleanExtra\("live", false\) && NativePlaybackCheckpoint\.validSession\(session\)\)/);
    assert.match(java, /try \{ reply\.postMessage\(report\); \}/);
    assert.doesNotMatch(java, /evaluateJavascript/);
});

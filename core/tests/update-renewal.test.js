const { test } = require('node:test');
const assert = require('node:assert/strict');
const { once } = require('node:events');
const os = require('node:os');
const path = require('node:path');
const { serveRenewal, requestRenewal } = require('../dist/runtime/update-renewal');

test('本地续期通道只接受明确成功，异常、超时及并发请求均拒绝放行', async t => {
    const name = 'farm-renew-' + process.pid;
    const address = process.platform === 'win32' ? '\\\\.\\pipe\\' + name : path.join(os.tmpdir(), name + '.sock');
    let run = async () => 'ok';
    const server = serveRenewal(address, () => run());
    t.after(() => server.close());
    await once(server, 'listening');
    assert.equal(await requestRenewal(address), 'ok');
    run = async () => { throw new Error('private'); };
    assert.equal(await requestRenewal(address), 'failed');
    run = async () => 'unknown';
    assert.equal(await requestRenewal(address), 'failed');
    let release;
    run = () => new Promise(resolve => { release = resolve; });
    assert.equal(await requestRenewal(address, 150), 'failed');
    assert.equal(await requestRenewal(address), 'busy');
    release('ok');
});

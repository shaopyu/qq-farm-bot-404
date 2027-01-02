const { test } = require('node:test');
const assert = require('node:assert/strict');
const { bootstrap } = require('./bootstrap-renew.cjs');

test('过渡检查：暂停账号必须换到新票据，失败只保留令牌检查点，不能改变暂停状态', async () => {
    for (const reject of [true, false]) {
        const account = { id: '1', autoStart: false, platform: 'wx' };
        let data = { provider: 'appstore2', fingerprint: 'old', openid: 'test', refreshToken: 'rt',
            loginBuffer: 'old', expiresAt: 8000000, lastSuccessAt: 1 };
        const result = await bootstrap({
            getAccounts: () => [account], paused: true, now: () => 2000,
            openStore: () => ({
                get: () => ({ ...data }),
                update: (_, patch) => (data = { ...data, ...patch, fingerprint: 'updated' }),
            }),
            definitive: () => false,
            refresh: async (_, options) => {
                options.onCredentialsRefreshed({ ...data, observedAt: 2000, refreshToken: 'new', accessToken: 'at' });
                if (reject) throw Object.assign(new Error(), { wxStage: 'login_buffer', wxCode: -101 });
                return { ...data, loginBuffer: 'fresh' };
            },
        });
        assert.equal(result, reject ? 'ticket' : 'ok');
        assert.equal(data.lastSuccessAt, reject ? 1 : 2000);
        assert.equal(data.loginBuffer, reject ? 'old' : 'fresh');
        assert.equal(data.refreshToken, 'new');
        assert.equal(account.autoStart, false);
    }
});

test('旧版升级只允许单个应用宝2账号，拒绝并发覆盖，明确失效时停止', async () => {
    for (const mode of ['ok', 'blocked', 'near', 'changed', 'rejected', 'network', 'multiple']) {
        const account = { id: '1', autoStart: true, platform: 'wx' };
        const record = {
            provider: 'appstore2', fingerprint: 'before', openid: 'fixture',
            refreshToken: 'old', loginBuffer: 'old-buffer', expiresAt: mode === 'near' ? 1000 : 7500000,
            blocked: mode === 'blocked',
        };
        let calls = 0;
        const result = await bootstrap({
            getAccounts: () => mode === 'multiple' ? [account, account] : [account],
            openStore: () => ({
                get: () => ({ ...record }),
                update: (_, patch) => Object.assign(record, patch, { fingerprint: 'after' }),
                markBlocked: () => { record.blocked = true; },
            }),
            now: () => 1234,
            definitive: () => mode === 'rejected',
            refresh: async (_, options) => {
                calls++;
                if (mode === 'changed') record.fingerprint = 'other';
                if (mode === 'rejected' || mode === 'network') throw new Error();
                options.onCredentialsRefreshed({ ...record, observedAt: 1234, refreshToken: 'new', accessToken: 'new' });
            },
        });
        assert.equal(result === 'ok', mode === 'ok');
        assert.equal(record.refreshToken, mode === 'ok' ? 'new' : 'old');
        assert.equal(record.blocked, ['blocked', 'rejected'].includes(mode));
        assert.equal(calls, ['near', 'blocked', 'multiple'].includes(mode) ? 0 : 1);
    }
});

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { bootstrap } = require('./bootstrap-renew.cjs');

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

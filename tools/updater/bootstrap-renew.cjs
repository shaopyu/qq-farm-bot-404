// One-time bridge for the legacy image only. Run as the app user via docker exec -i ... node -.
// Do not use this path for images with the in-process renewal service.
async function bootstrap({ getAccounts, openStore, refresh, definitive, now = Date.now, paused = false }) {
    const accounts = getAccounts().filter(a => a.autoStart === !paused && ['wx', 'wechat'].includes(a.platform));
    if (!accounts.length) return paused ? 'busy' : 'ok';
    // The old process cannot coordinate token writes. Restrict this bridge to the single
    // appstore2 account, outside its 5-minute renewal window, and reread before writing.
    if (accounts.length !== 1) return 'busy';
    const id = String(accounts[0].id);
    const record = openStore().get(id);
    if (!record || record.blocked || !record.refreshToken || !record.loginBuffer) return 'blocked';
    if (record.provider !== 'appstore2' || record.expiresAt <= now() + 10 * 60_000) return 'busy';
    const unchanged = () => {
        if (paused && !getAccounts().some(a => String(a.id) === id && a.autoStart === false)) return null;
        const store = openStore();
        const current = store.get(id);
        if (!current || current.blocked || current.fingerprint !== record.fingerprint
            || current.accessToken !== record.accessToken || current.lastSuccessAt !== record.lastSuccessAt) return null;
        return store;
    };
    const start = now();
    let saved;
    try {
        const nextRecord = await refresh(record, {
            timeoutMs: 12_000,
            onCredentialsRefreshed(next) {
                const store = unchanged();
                if (!store || next.openid !== record.openid || !next.refreshToken || !next.accessToken) return;
                saved = store.update(id, {
                    refreshToken: next.refreshToken, accessToken: next.accessToken,
                    observedAt: next.observedAt, expiresAt: next.expiresAt,
                    expiresIn: next.expiresIn, lastSuccessAt: paused ? record.lastSuccessAt : now(),
                });
            },
        });
        if (paused) {
            // Paused accounts also need a fresh login ticket. Never issue a game Code.
            const store = openStore();
            const current = store.get(id);
            if (!saved || !nextRecord?.loginBuffer || nextRecord.openid !== record.openid
                || current?.blocked || current?.fingerprint !== saved.fingerprint
                || current?.accessToken !== saved.accessToken
                || !getAccounts().some(a => String(a.id) === id && a.autoStart === false)) return 'busy';
            saved = store.update(id, { loginBuffer: nextRecord.loginBuffer, lastSuccessAt: now() });
        }
    } catch (error) {
        if (error.wxStage === 'login_buffer' && error.wxCode === -101) return 'ticket';
        if (definitive(error)) {
            unchanged()?.markBlocked(id);
            return error.wxCode === -109 ? 'revoked' : 'blocked';
        }
        return 'failed';
    }
    if (!saved || saved.observedAt < start || saved.expiresAt <= now() + 180_000) return 'failed';
    const disk = openStore().get(id);
    return disk && !disk.blocked && disk.fingerprint === saved.fingerprint
        && disk.accessToken === saved.accessToken ? 'ok' : 'failed';
}

async function main() {
    const { readFileSync } = require('node:fs');
    const { getDataFile } = require('./dist/config/runtime-paths');
    const { createWxCredentialStore } = require('./dist/services/wx-login/credential-store');
    const { WxLoginService } = require('./dist/services/wx-login/service');
    const { classifyProtocolError } = require('./dist/services/wx-login/appstore2/recovery-policy');
    const service = new WxLoginService();
    const paused = process.argv.includes('--paused');
    return bootstrap({
        paused,
        getAccounts: () => JSON.parse(readFileSync(getDataFile('accounts.json'), 'utf8')).accounts,
        openStore: createWxCredentialStore,
        refresh: (record, options) => paused
            ? service.refreshLoginBuffer(record, options)
            : service.refreshOAuthToken(record, options),
        definitive: error => classifyProtocolError(error).definitive,
    });
}

module.exports = { bootstrap };
if (require.main === module || __filename === '[stdin]') {
    main().catch(() => 'failed').then(result => {
        console.log(result);
        process.exitCode = result === 'ok' ? 0 : 1;
    });
}

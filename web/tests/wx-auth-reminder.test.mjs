import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const read = name => readFileSync(new URL('../src/' + name, import.meta.url), 'utf8')

test('微信授权提醒展示失效和更新暂缓状态，并使用现有推送配置中的 SendKey', () => {
    const settings = read('views/Settings.vue')
    assert.match(settings, /微信授权失效或重新扫码恢复授权/)
    assert.match(settings, /自动重连成功或最终失败/)
    assert.match(settings, /wxKickoutReloginStatus\?\.blocked/)
    assert.match(read('utils/push-channels.ts'), /path: 'token', label: 'Server 酱 SendKey', type: 'password'/)
    assert.match(read('components/UpdateModal.vue'), /status.step === 'auth_guard'/)
})

test('暂停说明和启动请求区分授权维护与农场运行，失败时不把账号标记为在线', () => {
    assert.match(read('components/settings/WxKickoutReloginCard.vue'), /手动暂停后不会自动启动农场/)
    const store = read('stores/account.ts')
    assert.match(store, /action === 'start' \? \{ timeout: 90000, skipErrorToast: true \}/)
    assert.match(store, /if \(data\?\.ok === false\)\s+throw new Error\(data.error[\s\S]*?setLocalAccountRunning\(key/)
})

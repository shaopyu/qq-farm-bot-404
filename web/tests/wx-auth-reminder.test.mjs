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

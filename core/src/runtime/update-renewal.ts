import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';

// 只允许容器内的应用用户请求续期，不开放 HTTP 路由，也不传输任何账号或凭据。
const directory = '/tmp/qq-farm-updater';
const socketPath = path.join(directory, 'renew.sock');
const request = 'renew-before-update-v1';
const outcomes = ['ok', 'blocked', 'failed', 'busy', 'ticket', 'revoked'];

export function serveRenewal(address: string, renew: () => Promise<string>) {
    let running = false;
    const server = net.createServer(client => {
        client.on('error', () => client.destroy());
        client.setTimeout(90_000, () => client.destroy());
        client.once('data', async data => {
            if (data.toString() !== request || running) {
                client.end('busy');
                return;
            }
            running = true;
            try {
                const result = await renew();
                client.end(outcomes.includes(result) ? result : 'failed');
            } catch {
                client.end('failed');
            } finally {
                running = false;
            }
        });
    });
    server.on('error', () => console.warn('更新前续期服务不可用，宿主机将暂缓更新'));
    server.listen(address);
    server.unref();
    return server;
}

export function startContainerRenewal(renew: () => Promise<string>) {
    if (process.platform !== 'linux' || !fs.existsSync('/.dockerenv')) return;
    try {
        fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
        const stat = fs.lstatSync(directory);
        if (!stat.isDirectory() || stat.uid !== process.getuid?.() || (stat.mode & 0o077)) throw new Error();
        return serveRenewal(socketPath, renew);
    } catch {
        console.warn('无法初始化更新前续期服务，宿主机将暂缓更新');
    }
}

export function requestRenewal(address: string, timeoutMs = 90_000): Promise<string> {
    return new Promise(resolve => {
        const client = net.createConnection(address);
        const timer = setTimeout(() => client.destroy(), timeoutMs);
        let response = '';
        client.once('connect', () => client.write(request));
        client.on('data', data => {
            response += data.toString();
            if (response.length > 16) client.destroy();
        });
        client.on('error', () => client.destroy());
        client.once('end', () => resolve(outcomes.includes(response) ? response : 'failed'));
        client.once('close', () => {
            clearTimeout(timer);
            resolve('failed');
        });
    });
}

if (require.main === module) {
    requestRenewal(socketPath).then(result => {
        console.log(result);
        process.exitCode = result === 'ok' ? 0 : 1;
    });
}

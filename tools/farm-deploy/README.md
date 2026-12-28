# 农场镜像部署

本目录用于单机 Linux amd64 部署。部署仓库的 main 收到推送时构建，定时任务每 15 分钟检查一次上游 main。GitHub 可能延迟定时任务。遇到合并冲突或上游工作流变化时，先人工检查并合并。可从 Actions 手动运行 Farm image 重建当前 main。

流水线执行前端类型检查、生产构建、平台版本测试和空数据启动检查。通过后将提交号和加密归档的 SHA256 发布至 farm-channel 预发布页，镜像使用完整提交号标记。宿主机每 5 分钟读取版本文件，先按提交号从 GHCR 拉取，失败时验证并解密备用归档。归档密钥由 Actions Secret `FARM_ARCHIVE_KEY` 和服务器 `state/archive-key` 分别保管。迁移时需安全复制该文件。不要将账号文件、密钥、备份或运维机器地址提交到仓库。

## 部署与迁移

主机需要 Docker Compose v2、systemd、Python 3、curl、GnuPG、zstd、util-linux、tar 和 logrotate。固定工作目录为 `/data/qq-farm-bot`，由 root 持有，权限 0700。容器以 UID/GID 39107 运行，需确认该编号空闲。

GHCR 拉取超过 180 秒后，更新器调用 `fetch-archive.sh` 分段下载备用包。最多并行 4 个连接，每个连接限制 512 KiB/s。已完成的分段可以在下一轮复用，只有摘要与发布记录相符的完整文件才能解密。

1. 将 compose.yaml 放在工作目录，创建 ops、state、backups、logs 和 data 子目录。logs 和 data 的所有者为 39107:39107，目录权限 0700。
2. 复制本目录的脚本、单元文件、轮转配置以及 tools/updater 中的 notify.py 和 update-status.py 到 ops。将归档密钥以 0600 权限放在 state/archive-key。首次空数据启动前在工作目录运行 `python3 ops/init-admin.py`，改密后移除 state/initial-password。
3. 迁移时先停止旧机的定时器和农场服务，再离线复制整个工作目录并保留文件权限。已有数据时跳过初始化。避免两台机器同时启动同一组账号。
4. 在工作目录执行下列命令。应用更新只替换镜像，宿主机脚本与单元文件单独管理。

```sh
install -m 644 ops/qq-farm-image.{service,timer} /etc/systemd/system/
install -m 644 ops/farm.logrotate /etc/logrotate.d/qq-farm-bot
systemctl daemon-reload
systemctl start qq-farm-image.service
systemctl enable --now qq-farm-image.timer
docker compose ps
curl -fsS http://127.0.0.1:3007/api/game-version
```

## 运维

- 面板通过 SSH 本地转发访问。线上端口只绑定 127.0.0.1，未配置外部域名。
- 使用 `journalctl -u qq-farm-image.service -n 50` 查看更新日志。使用 `systemctl start qq-farm-image.service` 立即检查，或等待下一次定时检查。面板请求也在下一轮处理。
- 每天和每次切换前备份 data，保留约 7 天。切换前停止本项目容器，健康检查失败时自动恢复上一镜像和数据。失败版本不会反复尝试，可从面板请求重试。日志独立轮转。
- 暂停自动更新时创建 state/paused 文件，移除后恢复。回滚前先暂停，确认服务已结束，将 qq-farm-local:previous 重新标记为 qq-farm-local:current，必要时恢复对应备份，再运行 `docker compose up -d --no-build farm`。

#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
cd /data/qq-farm-bot
exec 9>state/update.lock
flock -n 9 || exit 0
repo=ghcr.io/shaopyu/qq-farm-bot-404
current=qq-farm-local:current
previous=qq-farm-local:previous
compose=(docker compose -f compose.yaml)
old=$(docker image inspect "$current" --format '{{.Id}}' 2>/dev/null || :)
revision() { docker image inspect "$1" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'; }
deployed=""
if [[ -n "$old" ]]; then deployed=$(revision "$old"); fi
latest=$deployed
panel() {
    # Never follow paths controlled by the application as root.
    local script=$1
    shift
    (cd data && DATA_DIR=. setpriv --reuid 39107 --regid 39107 --clear-groups \
        python3 -I - "$@") < "ops/$script.py"
}
status() {
    local changed=false
    if [[ "$deployed" != "$latest" ]]; then changed=true; fi
    panel update-status --state "$1" --step "$2" --message "$3" \
        --checked-at "$(date +%s%3N)" --deployed "$deployed" --deployed-short "${deployed:0:7}" \
        --latest "$latest" --latest-short "${latest:0:7}" --has-update "$changed" || :
}
notify() { panel notify "$1" "$2" || :; }
healthy() {
    local end=$((SECONDS + 150))
    until (( SECONDS >= end )); do
        if [[ $(docker inspect -f '{{.State.Health.Status}}' qq-farm-bot 2>/dev/null) == healthy ]] &&
            curl --max-time 4 -fsS http://127.0.0.1:3007/api/game-version | grep -q '"ok":true'; then
            return 0
        fi
        sleep 5
    done
    return 1
}
backup() {
    local dest="backups/$1.tar.gz"
    tar -czf "$dest.tmp" --exclude=data/logs --exclude=data/update-request.json --exclude=data/update-check-request data &&
        gzip -t "$dest.tmp" && mv "$dest.tmp" "$dest"
}
[[ -s data/admin.json ]] || { echo 'Initialize or restore admin first'; exit 1; }
if [[ -e state/paused ]]; then echo 'Updates paused'; exit 0; fi
if [[ ! -e backups/daily-$(date +%F).tar.gz ]]; then
    backup "daily-$(date +%F)"
    find backups -maxdepth 1 -type f \( -name 'daily-*.tar.gz' -o -name 'before-*.tar.gz' \) -mtime +6 -delete
fi
if [[ $(df -Pm /var/lib/docker | awk 'END {print $4}') -lt 2048 ||
      $(df -Pm . | awk 'END {print $4}') -lt 1024 ||
      $(awk '/^MemAvailable:/ {print $2}' /proc/meminfo) -lt 350000 ]]; then
    status failed prepare '资源不足，已延后更新'
    exit 1
fi
manual=false
if [[ -f data/update-request.json ]]; then manual=true; fi
rm -f -- data/update-check-request data/update-request.json
channel=https://github.com/shaopyu/qq-farm-bot-404/releases/download/farm-channel
download=(curl -fsSL --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 10)
if ! "${download[@]}" --max-time 30 --max-filesize 1024 "$channel/farm.version?check=$(date +%s)" -o state/version ||
   ! read -r latest checksum <state/version || [[ ! "$latest" =~ ^[0-9a-f]{40}$ || ! "$checksum" =~ ^[0-9a-f]{64}$ ]]; then
    latest=$deployed
    status failed check '无法核验发布版本，暂缓更新'
    exit 1
fi
if [[ "$latest" == "$deployed" ]] && [[ $(docker inspect -f '{{.Image}}' qq-farm-bot 2>/dev/null) == "$old" ]]; then
    status idle done '已是最新镜像'
    exit 0
fi
if [[ $(cat state/failed 2>/dev/null || :) == "$latest" && "$manual" == false ]]; then
    status failed health '该镜像曾启动失败，等待新版本或手动重试'
    exit 0
fi
ref="$repo:sha-$latest"
load_archive() {
    local archive=state/farm.tar.zst.gpg
    if [[ ! -f "$archive" ]] || ! echo "$checksum  $archive" | sha256sum --check --status; then
        timeout 1050 "${download[@]}" --max-time 1000 --max-filesize 536870912 --limit-rate 3M "$channel/farm.tar.zst.gpg?revision=$latest" -o "$archive" || return 1
    fi
    echo "$checksum  $archive" | sha256sum --check || return 1
    mkdir -m 700 -p state/gnupg || return 1
    gpg --homedir "$PWD/state/gnupg" --batch --pinentry-mode loopback --passphrase-file state/archive-key \
        --output - --decrypt "$archive" >state/farm.tar.zst || return 1
    zstd -dc state/farm.tar.zst | docker load || return 1
    rm -f state/farm.tar.zst "$archive"
}
status running prepare '正在获取已验证的镜像'
if ! docker image inspect "$ref" >/dev/null 2>&1 && ! timeout 900 docker pull -q "$ref"; then
    echo 'Using encrypted release'
    if ! load_archive; then
        status failed prepare '镜像下载或校验失败，保留现有版本'
        exit 1
    fi
fi
new=$(docker image inspect "$ref" --format '{{.Id}}')
[[ $(revision "$new") == "$latest" ]] || exit 1
status running restart '正在备份并切换镜像'
snapshot="before-$(date +%Y%m%d-%H%M%S)"
stale=$(docker image inspect "$previous" --format '{{.Id}}' 2>/dev/null || :)
if [[ -n "$old" ]]; then
    docker tag "$old" "$previous"
    "${compose[@]}" stop -t 20 farm
fi
if ! backup "$snapshot"; then
    if [[ -n "$old" ]]; then "${compose[@]}" start farm; fi
    status failed prepare '备份失败，取消更新'
    exit 1
fi
if docker tag "$new" "$current" && "${compose[@]}" up -d --no-build --no-deps farm && healthy; then
    deployed=$latest
    rm -f state/failed
    status success done '新镜像已通过健康检查'
    echo "Deployed $deployed"
    docker image rm "$ref" || :
    notify 'QQ农场已更新' "版本 ${deployed:0:7} 已上线"
    if [[ -n "$stale" && "$stale" != "$old" && "$stale" != "$new" ]]; then
        # Only remove the retired farm image if it has no remaining tags.
        if [[ $(docker image inspect "$stale" --format '{{len .RepoTags}}' 2>/dev/null) == 0 ]]; then
            docker image rm "$stale" || :
        fi
    fi
else
    echo "$latest" >state/failed
    "${compose[@]}" stop -t 10 farm || :
    if [[ -n "$old" ]]; then
        mkdir -m 700 "state/$snapshot"
        tar -xzf "backups/$snapshot.tar.gz" -C "state/$snapshot"
        mv data "state/$snapshot/failed-data"
        mv "state/$snapshot/data" data
        docker tag "$old" "$current"
        "${compose[@]}" up -d --no-build --force-recreate --no-deps farm
        healthy || { notify 'QQ农场回滚失败' '请检查容器健康状态'; exit 1; }
        status failed health '新镜像检查失败，已恢复原镜像和数据'
    fi
    notify 'QQ农场更新失败' "镜像 ${latest:0:7} 未通过健康检查"
    exit 1
fi

#!/usr/bin/env bash
# Source from the host image updater, under its update lock.
# The caller supplies panel(), status(), deployed and the data/ops/state directories.
defer_authorization() {
    local cause=$1 reason=$2 message rc=0
    message="已暂缓更新，保留当前容器。$reason。下一轮将自动复查。"
    status failed auth_guard "$message"
    echo "$message"
    # Only a successful renewal clears an incident. A successful static check does not.
    if [[ $(cat state/auth-guard-notified 2>/dev/null || :) != "$cause" ]]; then
        panel notify 'QQ农场更新暂缓' "$message" --auth-guard || rc=$?
        if [[ "$rc" == 0 ]]; then
            printf '%s\n' "$cause" >state/auth-guard-notified
        elif [[ "$rc" != 2 ]]; then
            echo '更新暂缓通知发送失败，下轮重试' >&2
        fi
    fi
    exit 0
}

check_authorization() {
    local reason
    if ! reason=$(panel auth-guard --prepare); then
        defer_authorization blocked "${reason:-无法确认微信授权状态，请检查更新器}"
    fi
}

renew_before_update() {
    local since result rc=0 reason
    check_authorization
    status running prepare '正在验证微信授权续期，当前连接保持不变'
    since=$(date +%s%3N)
    # The first upgrade from this exact legacy image has no in-process socket.
    if [[ "$deployed" == a0576fe7642131eb48866e3c8fd8297e1cd424d3 ]]; then
        result=$(timeout 95 docker exec -i qq-farm-bot node - <ops/bootstrap-renew.cjs) || rc=$?
    elif [[ "$deployed" == 23190d172a5877ed0237c7cf1a0fa52b98b742f4 && $(panel auth-guard --paused-bridge) == paused ]]; then
        result=$(timeout 95 docker exec -i qq-farm-bot node - --paused <ops/bootstrap-renew.cjs) || rc=$?
    else
        result=$(timeout 95 docker exec qq-farm-bot node dist/runtime/update-renewal.js) || rc=$?
    fi
    case "$rc:$result" in
        0:ok) ;;
        *:ticket) defer_authorization ticket '微信登录票据被拒（-101），请关闭微信中的农场后稍候重试，仍失败请重新扫码' ;;
        *:revoked) defer_authorization blocked '微信长期授权被拒（-109），请重新扫码' ;;
        *:blocked) defer_authorization blocked '微信授权失效或不可用，请重新扫码' ;;
        *:busy) defer_authorization busy '账号正在重连、续期或等待重试，请稍后查看' ;;
        *) defer_authorization failed '微信主动续期失败或超时，请检查网络和账号授权' ;;
    esac
    if ! reason=$(panel auth-guard --renewed-since "$since"); then
        defer_authorization verification "${reason:-无法确认本轮授权已保存}"
    fi
    rm -f -- state/auth-guard-notified
    echo '微信主动续期验证通过，已核实本轮写入'
}

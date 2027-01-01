#!/usr/bin/env python3
"""Offline preflight for the host updater. Emit only fixed messages, never account data."""
import json
import os
from pathlib import Path
import time


def check(data, now_ms):
    accounts = json.loads((data / "accounts.json").read_text(encoding="utf-8"))["accounts"]
    if not isinstance(accounts, list):
        raise ValueError()
    records = None
    for account in accounts:
        if account.get("autoStart") is False:
            continue
        platform = str(account.get("platform", "")).strip().lower()
        if platform == "qq":
            continue
        if platform not in ("wx", "wechat") or account.get("autoStart") is not True:
            raise ValueError()
        if records is None:
            path = data / "wx-credentials.json"
            records = json.loads(path.read_text(encoding="utf-8"))["accounts"]
        record = records.get(str(account["id"]))
        if not record or record.get("blocked"):
            return "微信授权缺失或已失效，请重新扫码"
        if not all(isinstance(record.get(k), str) and record[k].strip()
                   for k in ("openid", "loginBuffer", "refreshToken")):
            return "微信授权信息不完整，请重新扫码"
        if record.get("provider") not in ("appstore", "appstore2", "gameassist", "qbbrowser", "pcmgr"):
            return "微信登录渠道无法确认可自动续期，请检查账号"
        # 给重启、健康检查和启动前重新换码留出余量，临近到期先等现有进程续期。
        expires = record.get("expiresAt")
        if not isinstance(expires, int) or expires <= now_ms + 180_000:
            return "微信授权已过期或即将到期，请等待续期或重新扫码"
    return ""


def main():
    try:
        reason = check(Path(os.environ.get("DATA_DIR", ".")), int(time.time() * 1000))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        reason = "无法核实账号或微信授权状态，请检查数据文件"
    if reason:
        print(reason)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Offline preflight for the host updater. Emit only fixed messages, never account data."""
import json
import os
import sys
from pathlib import Path
import time


def check(data, now_ms, *, prepare=False, renewed_since=None):
    accounts = json.loads((data / "accounts.json").read_text(encoding="utf-8"))["accounts"]
    if not isinstance(accounts, list):
        raise ValueError()
    records = None
    for account in accounts:
        paused = account.get("autoStart") is False
        platform = str(account.get("platform", "")).strip().lower()
        if platform == "qq":
            continue
        if platform not in ("wx", "wechat") or type(account.get("autoStart")) is not bool:
            raise ValueError()
        if records is None:
            path = data / "wx-credentials.json"
            records = json.loads(path.read_text(encoding="utf-8"))["accounts"] if path.exists() else {}
        record = records.get(str(account["id"]))
        if paused and (record is None or record.get("provider") == "ldplayer"):
            continue
        if paused and not record.get("refreshToken") and not record.get("blocked"):
            continue
        if not record or record.get("blocked"):
            return "微信授权缺失或已失效，请重新扫码"
        if not all(isinstance(record.get(k), str) and record[k].strip()
                   for k in ("openid", "loginBuffer", "refreshToken")):
            return "微信授权信息不完整，请重新扫码"
        if record.get("provider") not in ("appstore", "appstore2", "gameassist", "qbbrowser", "pcmgr"):
            return "微信登录渠道无法确认可自动续期，请检查账号"
        # 下载前只做静态检查。临近过期时仍允许主进程尝试续期。
        if prepare:
            continue
        if renewed_since is not None:
            for field in ("observedAt", "lastSuccessAt"):
                ts = record.get(field)
                if type(ts) is not int or not renewed_since <= ts <= now_ms:
                    return "本轮微信续期结果未写入，请检查账号状态"
        expires = record.get("expiresAt")
        if not isinstance(expires, int) or expires <= now_ms + 180_000:
            return "微信授权已过期或即将到期，请等待续期或重新扫码"
    return ""


def main():
    try:
        args = sys.argv[1:]
        since = None
        if args == ["--paused-bridge"]:
            # Only the old image needs help renewing one stopped appstore2 account.
            data = Path(os.environ.get("DATA_DIR", "."))
            accounts = json.loads((data / "accounts.json").read_text(encoding="utf-8"))["accounts"]
            if len(accounts) == 1 and accounts[0].get("autoStart") is False and str(accounts[0].get("platform")).lower() in ("wx", "wechat"):
                path = data / "wx-credentials.json"
                if path.exists():
                    record = json.loads(path.read_text(encoding="utf-8"))["accounts"].get(str(accounts[0]["id"]))
                    if record and record.get("provider") == "appstore2" and record.get("refreshToken"):
                        print("paused")
            return 0
        if args and args != ["--prepare"]:
            if len(args) != 2 or args[0] != "--renewed-since" or int(args[1]) <= 0:
                raise ValueError()
            since = int(args[1])
        reason = check(Path(os.environ.get("DATA_DIR", ".")), int(time.time() * 1000),
                       prepare=args == ["--prepare"], renewed_since=since)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        reason = "无法核实账号或微信授权状态，请检查数据文件"
    if reason:
        print(reason)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

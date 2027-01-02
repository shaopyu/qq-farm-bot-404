import json
import os
import subprocess
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs

HERE = Path(__file__).parent
check = runpy.run_path(str(HERE / "auth-guard.py"))["check"]
notify = runpy.run_path(str(HERE / "notify.py"))


class GuardTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.wx = {"id": "1", "platform": "wx", "autoStart": True}
        self.good = dict(openid="fixture", loginBuffer="buffer", refreshToken="refresh",
                         expiresAt=500000, provider="appstore2", blocked=False)
        self.write("accounts", [self.wx])

    def write(self, name, accounts):
        (self.data / (name + ".json")).write_text(json.dumps({"accounts": accounts}), encoding="utf-8")

    def test_all_auto_accounts(self):
        self.write("accounts", [dict(self.wx, platform="qq"), dict(self.wx, autoStart=False)])
        self.assertFalse(check(self.data, 1000))
        self.write("accounts", [self.wx, dict(self.wx, platform="wechat", id=2)])
        self.write("wx-credentials", {"1": self.good})
        self.assertTrue(check(self.data, 1000))
        self.write("wx-credentials", {"1": self.good, "2": self.good})
        self.assertFalse(check(self.data, 1000))

    def test_recheck(self):
        for changed in (dict(blocked=True), dict(provider="ldplayer"), dict(expiresAt=181000),
                        dict(expiresAt=0), dict(refreshToken=""), dict(loginBuffer=" ")):
            self.write("wx-credentials", {"1": dict(self.good, **changed)})
            self.assertTrue(check(self.data, 1000))
        self.write("wx-credentials", {"1": self.good})
        self.assertFalse(check(self.data, 1000))

    def test_paused(self):
        self.write("accounts", [dict(self.wx, autoStart=False)])
        self.write("wx-credentials", {"1": self.good})
        self.assertFalse(check(self.data, 1000, prepare=True))
        self.assertTrue(check(self.data, 1000, renewed_since=900))
        self.write("wx-credentials", {"1": dict(self.good, blocked=True)})
        self.assertTrue(check(self.data, 1000, prepare=True))
        self.write("wx-credentials", {"1": dict(self.good, observedAt=950, lastSuccessAt=951)})
        self.assertFalse(check(self.data, 1000, renewed_since=900))
        self.write("wx-credentials", {"1": dict(self.good, provider="ldplayer", refreshToken="")})
        self.assertFalse(check(self.data, 1000, renewed_since=900))

    def test_requires_this_renewal(self):
        for observed, success in [(900, 990), (990, 900), (1200, 990), (990, 990)]:
            self.write("wx-credentials", {"1": dict(self.good, observedAt=observed, lastSuccessAt=success)})
            self.assertEqual(not check(self.data, 1000, renewed_since=950), observed == success == 990)
        self.write("wx-credentials", {"1": dict(self.good, expiresAt=100)})
        self.assertFalse(check(self.data, 1000, prepare=True))
        self.assertTrue(check(self.data, 1000, renewed_since=950))
        self.write("wx-credentials", {"1": dict(self.good, blocked=True)})
        self.assertTrue(check(self.data, 1000, prepare=True))

    def test_missing_and_malformed(self):
        with patch.dict("os.environ", DATA_DIR=str(self.data)), patch("builtins.print") as message:
            for value in (None, "", "not-json", '{"accounts": []}'):
                if value is not None:
                    (self.data / "wx-credentials.json").write_text(value, encoding="utf-8")
                self.assertEqual(runpy.run_path(str(HERE / "auth-guard.py"))["main"](), 1)
                self.assertNotIn("not-json", str(message.call_args))

    def test_serverchan(self):
        build = notify["build_request"]
        for key, host in (("SCTfixture", "sctapi.ftqq.com"), ("sctp123tfixture", "123.push.ft07.com")):
            req = build("serverchan", key, "授权", "已恢复")
            self.assertEqual(req.host, host)
            self.assertEqual(parse_qs(req.data.decode()), {"title": ["授权"], "desp": ["已恢复"]})
        for bad in ("", "https://example.invalid", "sctp42/other"):
            self.assertIsNone(build("serverchan", bad, "a", "b"))
        self.assertEqual(build("bark", "fixture", "a", "b").host, "api.day.app")

    @unittest.skipUnless(os.name == "posix", "宿主机使用 Bash")
    def test_host_gate(self):
        (self.data / "state").mkdir()
        script = r'''
set -eu
source "$1"
deployed=fixture
status() { echo "$1 $2"; }
panel() {
  if [[ "$1" == notify ]]; then echo notified; return 0; fi
  if [[ "$2" == --renewed-since && "$mode" == stale ]]; then return 1; fi
  return 0
}
timeout() {
  case "$mode" in
    timeout) return 124 ;;
    failure) echo ok; return 1 ;;
    blocked) echo blocked; return 1 ;;
    stale|success) echo ok ;;
    *) echo unknown ;;
  esac
}
renew_before_update
echo stop
'''
        for mode, sent in [("timeout", True), ("timeout", False), ("failure", False),
                           ("unknown", False), ("blocked", True), ("stale", True),
                           ("success", False), ("timeout", True)]:
            result = subprocess.run(["bash", "-c", script, "_", str(HERE.resolve() / "renew-before-update.sh")],
                                    cwd=self.data, env={**os.environ, "mode": mode}, capture_output=True,
                                    check=True, text=True)
            lines = result.stdout.splitlines()
            self.assertEqual("stop" in lines, mode == "success")
            self.assertEqual("failed auth_guard" in lines, mode != "success")
            self.assertEqual("notified" in lines, sent)

    def test_send_and_opt_out(self):
        path = self.data / "store.json"
        cfg = {"channel": "serverchan", "token": "SCTfixture", "notificationTypes": {"offline": False}}
        with patch.dict("os.environ", STORE_FILE=str(path)), patch("sys.argv", ["notify", "a", "b", "--auth-guard"]), \
                patch("urllib.request.urlopen") as request:
            main = runpy.run_path(str(HERE / "notify.py"))["main"]
            path.write_text(json.dumps({"offlineReminder": cfg}), encoding="utf-8")
            self.assertEqual(main(), 2)
            request.assert_not_called()
            cfg["notificationTypes"]["offline"] = True
            path.write_text(json.dumps({"offlineReminder": cfg}), encoding="utf-8")
            request.return_value.__enter__.return_value.read.side_effect = [b'{"code":0}', b'{"code":400}']
            self.assertEqual(main(), 0)
            self.assertEqual(main(), 3)


if __name__ == "__main__":
    unittest.main()

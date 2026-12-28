"""Run once from the private deployment directory before the first start."""
import hashlib
import json
import os
import secrets
import time
from pathlib import Path

os.umask(0o077)
if any(Path("data").iterdir()):
    raise SystemExit("Refusing to initialize over existing data")
password = secrets.token_urlsafe(24)
salt = secrets.token_hex(32)
digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt.encode(), 100000).hex()
record = dict(username="admin", password=salt + ":" + digest,
              createdAt=int(time.time() * 1000), mustChangePassword=True)
with open("state/initial-password", "x") as f:
    f.write(password + "\n")
with open("data/admin.json", "x") as f:
    json.dump({"admin": record}, f)
    os.fchown(f.fileno(), 39107, 39107)

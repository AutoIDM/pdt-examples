#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pdt-cli[apps]==0.1.16"]
# ///
"""tap-salesforce refresh_token_store_hook: writes the token into the app's pdt storage.

Writes `salesforce_refresh_token` at the top of the app's storage folder
(the app's cloud storage folder in a deployed run, `.pdt/storage/<app>/`
when the app runs on this computer). run.py passes that copy to the next
run as TAP_SALESFORCE_REFRESH_TOKEN. On this computer the hook then runs
`pdt storage <app> put`, so the deployed job's next login works too. No
argv; the tap sends the new token on stdin with no trailing newline.
"""

from __future__ import annotations

import os
import subprocess
import sys

from pdt import config
from pdt.utils import storage
from pdt.utils.log import log

REFRESH_TOKEN_FILE = "salesforce_refresh_token"


def main() -> int:
    token = sys.stdin.read().strip()
    if not token:
        print("refusing to store an empty refresh token", file=sys.stderr)
        return 2
    with storage.store().open(REFRESH_TOKEN_FILE, "wb") as f:
        f.write(token.encode("utf-8"))
    log("info", "refresh token stored", target=storage.root() + REFRESH_TOKEN_FILE)
    if os.environ.get("PDT_STORAGE_URL", "").strip() != "":
        return 0
    app = config.running_app_dir().name
    command = [sys.executable, "-m", "pdt.cli", "storage", app, "put", REFRESH_TOKEN_FILE, "-", "--yes"]
    done = subprocess.run(command, input=token, capture_output=True, text=True,
                          cwd=config.find_project(), env=dict(os.environ, NO_COLOR="1"))
    for line in (done.stdout + done.stderr).splitlines():
        if line.strip():
            log("info", line.strip())
    if done.returncode != 0:
        print(f"pdt storage {app} put {REFRESH_TOKEN_FILE} failed with exit code {done.returncode}", file=sys.stderr)
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())

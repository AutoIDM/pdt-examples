#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pdt-cli[apps]==0.1.19", "meltano==4.4.1"]
# ///
"""Load customers from a CSV file into DuckDB and count them by email domain.

This folder is a complete Meltano project with mock data, so it needs no
credentials. tap-mock reads data/customers.csv and keeps `updated_at` as
its bookmark, target-duckdb stages the rows, and dbt builds the counts.
The `load` job writes the counts to outbox/, which stands in for another
system.

Exit codes: 0 ok, 1 bad config, 2 meltano install failure, 3 meltano run
failure.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pdt.config import ConfigError, load_env, merged_app, missing_env
from pdt.utils.log import die, log

EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_INSTALL = 2
EXIT_RUN = 3

MELTANO = shutil.which("meltano", path=str(Path(sys.executable).parent)) or "meltano"
INSTALL_ARGS = ["install"]
TEST_STEPS = ["extract", "transform"]


def meltano(app_dir: Path, args: list[str], environment: str, run_env: dict[str, str] | None = None) -> int:
    child_env = dict(os.environ)
    child_env["MELTANO_ENVIRONMENT"] = environment
    if run_env:
        child_env.update(run_env)
    log("info", "starting meltano", args=" ".join(args), environment=environment)
    finished = subprocess.run([MELTANO, *args], cwd=app_dir, env=child_env, check=False)
    return finished.returncode


def main() -> int:
    install_only = "--install-only" in sys.argv[1:]
    app_dir = Path(__file__).resolve().parent

    if not install_only:
        try:
            env_files = load_env(app_dir)
        except ConfigError as e:
            die(EXIT_CONFIG, "bad env", error=str(e))
        for path in env_files:
            log("info", "loaded env file", path=str(path))

    try:
        app = merged_app(app_dir.name)
    except ConfigError as e:
        die(EXIT_CONFIG, "config error", error=str(e))
    missing = "" if install_only else missing_env(app)
    if missing != "":
        die(EXIT_CONFIG, f"env vars missing: {missing}")
    environment = str(app["config"].get("meltano_environment", "") or "").strip()
    if environment == "":
        die(EXIT_CONFIG, "pdt.yml missing key", key="meltano_environment")

    # The Dockerfile runs `--install-only` at image build time, so a
    # deployed job starts with every plugin installed.
    if install_only:
        code = meltano(app_dir, INSTALL_ARGS, environment)
        if code != 0:
            die(EXIT_INSTALL, "meltano install failed", exit_code=code)
        return EXIT_OK

    try:
        from pdt.utils import storage
    except ImportError as e:
        die(EXIT_CONFIG, "storage support unavailable", error="install pdt-cli with storage support", detail=str(e))

    run_parent = app_dir / ".pdt" / "runs"
    run_parent.mkdir(parents=True, exist_ok=True)
    run_root = Path(tempfile.mkdtemp(prefix="run-", dir=run_parent))
    state_dir = run_root / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    outbox_dir = app_dir / "outbox"
    outbox_dir.mkdir(exist_ok=True)
    steps = os.environ.get("PDT_STEPS", "").split()
    test_run = not steps
    if test_run:
        steps = TEST_STEPS
        log("info", "no PDT_STEPS, so this test run writes nothing to outbox/ and does not push state/")
    store = storage.store()
    lease = store.pull("state/", state_dir)
    run_env = {
        "DUCKDB_PATH": str(state_dir / "sync.duckdb"),
        "OUTBOX_PATH": str(outbox_dir) + os.sep,
        # Meltano keeps the bookmarks in its system database. A file state
        # backend fails on Windows, so the database file lives in state/.
        "MELTANO_DATABASE_URI": "sqlite:///" + (state_dir / "meltano.db").as_posix(),
    }

    code = meltano(app_dir, ["run", "--force", *steps], environment, run_env)

    if test_run:
        store.abort(lease)
    else:
        # Push state after a failure too, so the state lock is released for the next run.
        store.push(state_dir, "state/", lease)
    if code != 0:
        die(EXIT_RUN, "meltano run failed", exit_code=code)

    log("info", "run complete", environment=environment)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())

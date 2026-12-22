#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pdt-cli[apps]==0.1.20", "meltano==4.4.1"]
# ///
"""Copy Salesforce accounts and contacts into NetSuite customers and contacts.

This folder is a complete Meltano project. tap-salesforce reads Account and
Contact, target-duckdb stages them, dbt and autoidm-transform build the
desired NetSuite state, and target-netsuite writes the difference back.
README.md describes the four Meltano jobs and how to run them by hand.

Needs a Salesforce user with API access, a NetSuite integration record with
REST Web Services and OAuth 2.0 client credentials, and a DuckDB file
for the staging tables.

Credentials come from .env at this folder or any parent. pdt.yml lists
the names, and env.template describes each one.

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
TEST_STEPS = ["extract", "transform", "artifacts"]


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
    artifacts_dir = run_root / "artifacts"
    duckdb_path = state_dir / "sync.duckdb"
    state_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    steps = os.environ.get("PDT_STEPS", "").split()
    test_run = not steps
    if test_run:
        steps = TEST_STEPS
        log("info", "no PDT_STEPS, so this test run writes nothing to NetSuite and does not push state/")
    store = storage.store()
    lease = store.pull("state/", state_dir)
    run_env = {
        "DUCKDB_PATH": str(duckdb_path),
        "ARTIFACTS_PATH": str(artifacts_dir) + os.sep,
        # Meltano keeps the bookmarks in its system database. A file state
        # backend fails on Windows, so the database file lives in state/.
        "MELTANO_DATABASE_URI": "sqlite:///" + (state_dir / "meltano.db").as_posix(),
    }
    # tap-salesforce keeps the rotating refresh token in the user's data
    # folder, which a container discards. The hook writes it into the app's
    # deployed secret (or the .env file here), so the next run starts from
    # it, unless the operator picked a hook of their own.
    if "TAP_SALESFORCE_REFRESH_TOKEN_STORE_HOOK" not in os.environ:
        run_env["TAP_SALESFORCE_REFRESH_TOKEN_STORE_HOOK"] = str(app_dir / "scripts" / "sf-refresh-token-keyvault.py")

    code = meltano(app_dir, ["run", "--force", *steps], environment, run_env)
    try:
        artifact_remote = store.run_folder() + "artifacts/"
        store.fs().makedirs(artifact_remote, exist_ok=True)
        store.push(artifacts_dir, artifact_remote)
    except Exception as e:
        log("error", "artifact upload failed", error=str(e))
        if code == 0:
            code = EXIT_RUN

    if test_run:
        store.abort(lease)
    else:
        # Push state after a failure too, so the state lock is released for the next run.
        store.push(state_dir, "state/", lease)
    if code != 0:
        die(EXIT_RUN, "meltano run failed", exit_code=code)

    log("info", "sync complete", environment=environment)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())

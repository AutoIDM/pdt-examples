#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pdt-cli[apps]==0.1.19"]
# ///
"""License waste dashboard.

Serves dashboard.html and a small JSON API:

  GET  /api/me        the signed-in visitor, and whether they are an admin
  GET  /api/data      the newest license-data.json of the azure-license-waste job
  GET  /api/actions   unassign requests, each with its outcome once the job ran it
  POST /api/unassign  an admin asks for a license to be taken off an account
  POST /api/cancel    an admin withdraws a request the job has not run yet

An unassign request is a file, requests/<id>.json, in this app's own storage.
The azure-license-waste job reads them at the start of its next run, removes the
licenses, and records each outcome in its saved state (license-actions.json),
which this app reads back. Admins are members of the Entra group whose object
ID is in LICENSE_DASHBOARD_ADMIN_GROUP, read from the sign-in claims that Azure
Container Apps sets; anywhere else nobody is an admin. A local `pdt run` has no
sign-in, so it listens on 127.0.0.1 only and its visitor is an admin.
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pdt import config
from pdt.utils import storage
from pdt.utils.auth import current_user
from pdt.utils.log import log

SOURCE_APP = "azure-license-waste"
DATA_FILE = "license-data.json"
RESULTS_FILE = "state/license-actions.json"
CACHE_SECONDS = 60
PAGE = Path(__file__).parent / "dashboard.html"
# A deployed web app gets its .env values as one secret, PDT_ENV_JSON; a job's
# runner unpacks it, but a web app must do it itself.
config.load_env_json()
ADMIN_GROUP = os.environ.get("LICENSE_DASHBOARD_ADMIN_GROUP", "").strip().lower()
# Azure Container Apps sets CONTAINER_APP_NAME and removes a claims header that
# the visitor sends; only there are the claims trustworthy.
AZURE = bool(os.environ.get("CONTAINER_APP_NAME"))
# A local `pdt run` gives the app this URL; a deploy gives it the app's https URL.
LOCAL = not AZURE and os.environ.get("PDT_URL", "").startswith("http://127.0.0.1:")
ID_PATTERN = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")

_cache: dict = {}
_lock = threading.Lock()


def cached(key: str, load):
    with _lock:
        at, value = _cache.get(key, (0.0, None))
        if value is None or time.time() - at > CACHE_SECONDS:
            value = load()
            _cache[key] = (time.time(), value)
        return value


def forget(key: str) -> None:
    with _lock:
        _cache.pop(key, None)


def newest_data() -> dict | None:
    """The newest run's license-data.json, or None when no run has written one."""
    store = storage.read_only(SOURCE_APP)
    try:
        runs = store.ls("runs/")
    except FileNotFoundError:
        return None
    # Run folders start with their UTC start time, so names sort by age.
    for name in sorted({entry.rstrip("/").rsplit("/", 1)[-1] for entry in runs}, reverse=True):
        try:
            with store.open(f"runs/{name}/output/{DATA_FILE}") as f:
                data = json.loads(f.read().decode("utf-8-sig"))
        except FileNotFoundError:
            continue
        data["run"] = name
        return data
    return None


def job_results() -> dict:
    """Request id -> what the job did with it."""
    try:
        with storage.read_only(SOURCE_APP).open(RESULTS_FILE) as f:
            return json.loads(f.read().decode("utf-8-sig")) or {}
    except FileNotFoundError:
        return {}


def requests() -> list[dict]:
    own = storage.store()
    try:
        names = own.ls("requests/")
    except FileNotFoundError:
        return []
    found = []
    for name in names:
        if not name.endswith(".json"):
            continue
        with own.open("requests/" + name.rstrip("/").rsplit("/", 1)[-1]) as f:
            found.append(json.loads(f.read().decode("utf-8")))
    return found


def actions() -> list[dict]:
    results = cached("results", job_results)
    merged = []
    for request in requests():
        result = results.get(request["id"]) or {}
        merged.append({**request, "status": result.get("status", "pending"),
                       "completedAt": result.get("at"), "message": result.get("message")})
    return sorted(merged, key=lambda a: a["requestedAt"], reverse=True)


def visitor(headers) -> dict:
    """Name, sign-in name, and admin flag of whoever sent this request."""
    if LOCAL:
        return {"name": "Local visitor", "upn": "", "admin": True, "local": True}
    claims: list[dict] = []
    raw = headers.get("X-MS-CLIENT-PRINCIPAL", "") if AZURE else ""
    if raw:
        try:
            claims = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4))).get("claims", [])
        except (ValueError, json.JSONDecodeError):
            claims = []
    groups = {c.get("val", "").lower() for c in claims if c.get("typ") == "groups"}
    name = next((c.get("val") for c in claims if c.get("typ") == "name"), "")
    upn = current_user(headers)
    return {"name": name or upn, "upn": upn, "admin": bool(ADMIN_GROUP) and ADMIN_GROUP in groups,
            "local": False}


def stop(_signum, _frame) -> None:
    raise KeyboardInterrupt


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            return self.send_body(b"ok", "text/plain; charset=utf-8")
        if path in ("/", "/index.html"):
            log("info", "page served", user=current_user(self.headers) or "visitor")
            return self.send_body(PAGE.read_bytes(), "text/html; charset=utf-8")
        try:
            if path == "/api/me":
                return self.send_json(visitor(self.headers))
            if path == "/api/data":
                data = cached("data", newest_data)
                if data is None:
                    return self.send_json({"error": "The azure-license-waste job has not written "
                                           "license-data.json yet. Run it, then reload."},
                                          HTTPStatus.NOT_FOUND)
                return self.send_json(data)
            if path == "/api/actions":
                return self.send_json(actions())
        except Exception as e:  # noqa: BLE001 - show the reason on the page, keep serving
            log("error", "reading data failed", path=path, error=str(e))
            return self.send_json({"error": str(e)}, HTTPStatus.BAD_GATEWAY)
        self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        # A cross-site form cannot set this header, and a cross-site script that
        # sets it is stopped by the browser's CORS preflight.
        if self.headers.get("X-Requested-With") != "license-dashboard":
            return self.send_json({"error": "missing X-Requested-With"}, HTTPStatus.FORBIDDEN)
        who = visitor(self.headers)
        if not who["admin"]:
            return self.send_json({"error": "Only License Dashboard Admins can change licenses."},
                                  HTTPStatus.FORBIDDEN)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if path == "/api/unassign":
                return self.unassign(body, who)
            if path == "/api/cancel":
                return self.cancel(body, who)
        except Exception as e:  # noqa: BLE001
            log("error", "request failed", path=path, error=str(e))
            return self.send_json({"error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
        self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def unassign(self, body: dict, who: dict) -> None:
        upn = str(body.get("userPrincipalName", "")).strip()
        sku = str(body.get("skuPartNumber", "")).strip()
        data = cached("data", newest_data) or {}
        account = next((a for a in data.get("accounts", [])
                        if a["userPrincipalName"].lower() == upn.lower()), None)
        if not account or sku not in account.get("licenses", []):
            return self.send_json({"error": f"{upn} does not hold {sku} in the newest report."},
                                  HTTPStatus.BAD_REQUEST)
        for existing in actions():
            if (existing["userPrincipalName"].lower() == upn.lower()
                    and existing["skuPartNumber"] == sku and existing["status"] == "pending"):
                return self.send_json(existing)
        license_name = next((l["name"] for l in data.get("licenses", [])
                             if l["skuPartNumber"] == sku), sku)
        now = datetime.now(timezone.utc)
        request = {
            "id": f"{now:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}",
            "action": "unassign",
            "userPrincipalName": account["userPrincipalName"],
            "displayName": account.get("displayName"),
            "skuPartNumber": sku,
            "licenseName": license_name,
            "requestedBy": who["upn"] or who["name"],
            "requestedAt": now.isoformat(),
        }
        with storage.store().open(f"requests/{request['id']}.json", "wb") as f:
            f.write(json.dumps(request, indent=2).encode())
        log("info", "unassign requested", user=request["requestedBy"],
            account=request["userPrincipalName"], license=sku)
        self.send_json({**request, "status": "pending"}, HTTPStatus.CREATED)

    def cancel(self, body: dict, who: dict) -> None:
        request_id = str(body.get("id", ""))
        if not ID_PATTERN.match(request_id):
            return self.send_json({"error": "bad request id"}, HTTPStatus.BAD_REQUEST)
        forget("results")
        if request_id in cached("results", job_results):
            return self.send_json({"error": "The job already ran this request."}, HTTPStatus.CONFLICT)
        own = storage.store()
        path = f"requests/{request_id}.json"
        try:
            own.fs().rm(path)
        except FileNotFoundError:
            return self.send_json({"error": "no such request"}, HTTPStatus.NOT_FOUND)
        log("info", "unassign cancelled", user=who["upn"] or who["name"], id=request_id)
        self.send_json({"id": request_id, "status": "cancelled"})

    def send_json(self, value, status: HTTPStatus = HTTPStatus.OK) -> None:
        self.send_body(json.dumps(value).encode(), "application/json", status)

    def send_body(self, body: bytes, content_type: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        pass


def main() -> int:
    port = int(os.environ["PDT_PORT"])
    server = ThreadingHTTPServer(("127.0.0.1" if LOCAL else "0.0.0.0", port), Handler)
    signal.signal(signal.SIGTERM, stop)
    log("info", "serving", port=port, admin_group=bool(ADMIN_GROUP))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    log("info", "stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())

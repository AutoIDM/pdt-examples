#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pdt-cli==0.1.20"]
# ///
"""Kit store: shows which equipment is in stock and what to reorder.

It reads the list from Kit Store, a made-up internal system, each time someone opens the page:

  GET <KIT_STORE_URL>/api/items   with the header "Authorization: Bearer <KIT_STORE_API_KEY>"

The key comes from the env var KIT_STORE_API_KEY. The app never shows it or logs it. When the key
is missing or refused, or Kit Store does not answer, the page says so. pretend_kit_store.py
stands in for Kit Store on your own computer.
"""

from __future__ import annotations

import html
import json
import os
import signal
import sys
import urllib.error
import urllib.request
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from pdt import config
from pdt.utils.auth import current_user, sign_out_url
from pdt.utils.log import log

# A made-up address. Set KIT_STORE_URL to use another one.
DEFAULT_URL = "https://kit-store.example.com"
TIMEOUT_SECONDS = 10

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Kit store</title>
<link rel="icon" href="data:,">
<style>
* { box-sizing: border-box; }
body { margin: 0; background: #eef3f6; color: #16262f; font: 16px/1.5 system-ui, sans-serif; }
header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 16px;
  padding: 10px 16px; background: #12465e; color: #fff; font-size: 14px; }
header a { color: inherit; }
header span { overflow-wrap: anywhere; }
main { max-width: 720px; margin: 0 auto; padding: 24px 16px 48px; }
h1 { margin: 0 0 12px; font-size: 28px; }
h2 { margin: 0; font-size: 19px; }
.problem { padding: 16px; border: 1px solid #c5d2d9; border-left: 6px solid #a3231b; border-radius: 10px;
  background: #fff; }
.problem p { margin: 8px 0 0; }
code { overflow-wrap: anywhere; }
.scroll { overflow-x: auto; background: #fff; border: 1px solid #c5d2d9; border-radius: 10px; }
table { width: 100%%; border-collapse: collapse; }
th, td { padding: 10px 12px; border-bottom: 1px solid #dbe4e9; text-align: left; vertical-align: top; }
tbody tr:last-child > * { border-bottom: 0; }
.place { display: block; color: #4c616c; font-size: 14px; font-weight: 400; }
.number { text-align: right; font-variant-numeric: tabular-nums; }
.low { color: #a3231b; font-weight: 600; }
a.again { display: inline-block; margin-top: 16px; padding: 9px 16px; border-radius: 6px;
  background: #12465e; color: #fff; font-weight: 600; text-decoration: none; }
:focus-visible { outline: 3px solid #d98200; outline-offset: 2px; }
</style>
</head>
<body>
<header>%(account)s</header>
<main>
<h1>Kit store</h1>
%(content)s
<a class="again" href="/">Check again</a>
</main>
</body>
</html>
"""


class Problem(Exception):
    """Why there is no stock list: a heading and what to do, in words for the visitor."""

    def __init__(self, heading: str, *what_to_do: str):
        super().__init__(heading)
        self.heading, self.what_to_do = heading, what_to_do


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Python would send the key along to the address that a redirect names."""

    def redirect_request(self, *_args):
        return None


def settings() -> tuple[str, str]:
    """The address of Kit Store and the key for it."""
    key = os.environ.get("KIT_STORE_API_KEY", "").strip()
    url = (os.environ.get("KIT_STORE_URL", "").strip() or DEFAULT_URL).rstrip("/")
    if not key:
        raise Problem("The API key for Kit Store is missing",
                      "Ask the person who looks after Kit Store for a key.",
                      "Then add a line that starts with KIT_STORE_API_KEY= to the file named .env in "
                      "the folder of this app, and start or deploy the app again.")
    if not (key.isascii() and key.isprintable()):
        raise Problem("The API key for Kit Store is not complete or has extra characters",
                      "Copy the key again into KIT_STORE_API_KEY, then start or deploy the app again.")
    address = urlsplit(url)
    if address.scheme != "https" and not (
            address.scheme == "http" and address.hostname in ("127.0.0.1", "localhost")):
        raise Problem("The address of Kit Store is not safe to use",
                      "KIT_STORE_URL must start with https://, so that nobody can read the key on its way.")
    return url, key


def items() -> list[dict]:
    url, key = settings()
    request = urllib.request.Request(f"{url}/api/items", headers={
        "Authorization": f"Bearer {key}", "Accept": "application/json"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as answer:
            listed = json.load(answer)["items"]
        return [{"name": str(item["name"]), "place": str(item["place"]),
                 "in_stock": int(item["in_stock"]), "reorder_at": int(item["reorder_at"])}
                for item in listed]
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Problem("Kit Store did not accept the API key",
                          "The key may be old or mistyped. Ask the person who looks after Kit Store for "
                          "a new one, and put it in KIT_STORE_API_KEY.") from None
        raise Problem(f"Kit Store answered with an error ({error.code})",
                      "Wait a few minutes, then check again.") from None
    except (OSError, HTTPException):
        raise Problem("Kit Store did not answer",
                      f"The app asked {urlsplit(url).hostname}. Check that this address is right and that Kit Store "
                      "is running, then check again.") from None
    except (ValueError, KeyError, TypeError):
        raise Problem("Kit Store sent an answer that this app cannot read",
                      "Kit Store may have changed. Tell the person who made this app.") from None


def stock_table(stock: list[dict]) -> str:
    if not stock:
        return "<p>Kit Store has no items.</p>"
    lines = []
    # What to reorder comes first.
    for item in sorted(stock, key=lambda item: (item["in_stock"] >= item["reorder_at"], item["name"])):
        low = item["in_stock"] < item["reorder_at"]
        state = "None left" if item["in_stock"] <= 0 else "Reorder" if low else "Enough"
        lines.append(f'<tr><th scope="row">{html.escape(item["name"])}'
                     f'<span class="place">{html.escape(item["place"])}</span></th>'
                     f'<td class="number">{item["in_stock"]}</td>'
                     f'<td{" class=low" if low else ""}>{state}</td></tr>')
    count = sum(item["in_stock"] < item["reorder_at"] for item in stock)
    return (f"<p>{count} of {len(stock)} items to reorder.</p>"
            '<div class="scroll"><table><thead><tr><th scope="col">Item</th>'
            '<th scope="col" class="number">In stock</th><th scope="col">Status</th></tr></thead>'
            f"<tbody>{''.join(lines)}</tbody></table></div>")


def account(email: str) -> str:
    """The signed-in visitor and a Sign out link, or a note on a local run."""
    if not email:
        return "<span>Local run, no sign-in</span>"
    return f'<span>{html.escape(email)}</span><a href="{html.escape(sign_out_url())}">Sign out</a>'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        if path == "/healthz":
            return self.reply(200, "ok", "text/plain")
        if path != "/":
            return self.reply(404, "There is no such page.", "text/plain")
        try:
            stock = items()
            log("info", "stock list read", items=len(stock))
            content = stock_table(stock)
        except Problem as problem:
            log("warning", problem.heading)
            content = (f'<section class="problem" role="alert"><h2>{html.escape(problem.heading)}</h2>'
                       + "".join(f"<p>{html.escape(line)}</p>" for line in problem.what_to_do) + "</section>")
        self.reply(200, PAGE % {"account": account(current_user(self.headers)), "content": content}, "text/html")

    def reply(self, status: int, text: str, kind: str) -> None:
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # The page needs no script and no other address.
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                         "img-src data:; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        pass


def stop(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main() -> int:
    # A deployed web app gets the values of .env as one secret; this unpacks it.
    config.load_env_json()
    port = int(os.environ.get("PDT_PORT") or "8080")
    # A local `pdt run` has no sign-in, so only this computer may open the app. Deployed, the
    # platform's sign-in stands in front of it, and the app listens on every interface.
    local = os.environ.get("PDT_URL", "").startswith("http://127.0.0.1:")
    server = ThreadingHTTPServer(("127.0.0.1" if local else "0.0.0.0", port), Handler)
    signal.signal(signal.SIGTERM, stop)
    log("info", "serving", port=port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    log("info", "stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())

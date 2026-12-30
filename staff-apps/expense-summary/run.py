#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pdt-cli==0.1.20"]
# ///
"""Expense summary: adds up a CSV file of expenses.

  GET  /   the summary of sample-expenses.csv, whose data is invented
  POST /   the summary of the CSV file that the visitor picked

The file needs the columns date, person, team, category, and amount. A row with an amount that
is not a number is left out of the totals, and the page says which row it was. The app keeps no
file and logs only how many rows it read. Run it with `pdt run expense-summary`.
"""

from __future__ import annotations

import csv
import html
import io
import os
import re
import signal
import sys
from decimal import Decimal
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pdt.utils.auth import current_user, sign_out_url
from pdt.utils.log import log

SAMPLE = Path(__file__).resolve().parent / "sample-expenses.csv"
COLUMNS = ["date", "person", "team", "category", "amount"]
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
# 1150, 1150.00, 1,150.00, 1.150,00, and 1 150,00. Without cents, 1,150 and 1.150 are 1150.
AMOUNT = re.compile(r"(-?)(\d{1,3}(?:([., ])\d{3})(?:\3\d{3})*|\d+)(?:[.,](\d{1,2}))?")

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Expense summary</title>
<link rel="icon" href="data:,">
<style>
* { box-sizing: border-box; }
body { margin: 0; background: #f6f4ef; color: #2a2520; font: 16px/1.5 system-ui, sans-serif; }
header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 16px;
  padding: 10px 16px; background: #2a2520; color: #fff; font-size: 14px; }
header a { color: inherit; }
header span { overflow-wrap: anywhere; }
main { max-width: 860px; margin: 0 auto; padding: 24px 16px 48px; }
h1 { margin: 0; font-size: 28px; overflow-wrap: anywhere; }
h2 { margin: 28px 0 8px; font-size: 19px; }
.total { margin: 4px 0 0; font-size: 19px; }
.total strong { font-size: 32px; }
form, .panel { background: #fff; border: 1px solid #d8d1c5; border-radius: 10px; padding: 16px; }
form { margin-top: 20px; }
label { font-weight: 600; }
input[type=file] { display: block; width: 100%%; margin: 8px 0; padding: 8px 0; font: inherit; }
button { min-height: 44px; padding: 8px 16px; border: 0; border-radius: 6px; background: #8a3b12;
  color: #fff; font: inherit; font-weight: 600; cursor: pointer; }
:focus-visible { outline: 3px solid #1c6dd0; outline-offset: 2px; }
.hint { margin: 8px 0 0; color: #635a50; font-size: 14px; }
.problem { border-left: 6px solid #a3231b; }
.problem { margin-top: 12px; }
.problem p, .problem ul { margin: 0; }
.problem ul { padding-left: 20px; }
.groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 16px; }
.groups h2 { margin-top: 20px; }
.scroll { overflow-x: auto; background: #fff; border: 1px solid #d8d1c5; border-radius: 10px; }
table { width: 100%%; border-collapse: collapse; }
th, td { padding: 8px 12px; border-bottom: 1px solid #e6e0d6; text-align: left; vertical-align: top; }
tbody tr:last-child > * { border-bottom: 0; }
tbody th { font-weight: 400; }
.number { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.rows td:first-child { white-space: nowrap; }
</style>
</head>
<body>
<header>%(account)s</header>
<main>
<h1>Expense summary</h1>
%(result)s
<form method="post" action="/" enctype="multipart/form-data">
<label for="file">Open your own file</label>
<input type="file" id="file" name="file" accept=".csv,text/csv" required>
<button>Add it up</button>
<p class="hint">Use a CSV file with the columns date, person, team, category, and amount.
In Excel, choose Save As and then CSV. Use one currency per file. The app does not keep your file.</p>
</form>
%(details)s
</main>
</body>
</html>
"""


class FileProblem(Exception):
    """Why the file cannot be read, in words for the visitor."""


def amount(text: str) -> Decimal | None:
    match = AMOUNT.fullmatch(text.strip().replace("\u00a0", " "))
    if match is None:
        return None
    sign, whole, _separator, cents = match.groups()
    return Decimal(f"{sign}{re.sub('[., ]', '', whole)}.{cents or '0'}")


def read_csv(data: bytes) -> tuple[list[dict], list[str]]:
    """The rows with an amount, and a sentence for each row that is left out."""
    if not data.strip():
        raise FileProblem("The file is empty.")
    if b"\0" in data:
        raise FileProblem("This is not a CSV file. In Excel, choose Save As and then CSV.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # what Excel on Windows writes
    first = text.split("\n", 1)[0]
    # Excel puts a semicolon between columns where a comma marks the cents.
    reader = csv.DictReader(io.StringIO(text, newline=""),
                            delimiter=";" if first.count(";") > first.count(",") else ",")
    rows, left_out = [], []
    try:
        names = [(name or "").strip().lower() for name in reader.fieldnames or []]
        missing = [name for name in COLUMNS if name not in names]
        if missing:
            raise FileProblem(f"The first line of the file has no column named {', '.join(missing)}.")
        reader.fieldnames = names
        for record in reader:
            row = {name: (record.get(name) or "").strip() for name in COLUMNS}
            if not any(row.values()):
                continue
            row["amount"] = amount(row["amount"])
            if row["amount"] is None:
                left_out.append(f"Line {reader.line_num} is left out: its amount is not a number.")
                continue
            rows.append(row)
            if len(rows) > MAX_ROWS:
                raise FileProblem(f"The file has more than {MAX_ROWS} rows. Split it into smaller files.")
    except csv.Error:
        raise FileProblem("This file is not a CSV file that the app can read.") from None
    if not rows:
        raise FileProblem("The file has no rows with an amount.")
    return rows, left_out


def uploaded_file(content_type: str, body: bytes) -> tuple[str, bytes]:
    """The name and bytes of the file in a posted form."""
    head = f"Content-Type: {content_type}\r\n\r\n".encode("latin-1", errors="replace")
    for part in BytesParser(policy=HTTP).parsebytes(head + body).iter_parts():
        if part.get_param("name", header="content-disposition") == "file" and part.get_filename():
            return part.get_filename(), part.get_payload(decode=True) or b""
    raise FileProblem("Choose a file first.")


def money(value: Decimal) -> str:
    return f"{value:,.2f}"


def totals(rows: list[dict], column: str) -> str:
    sums: dict[str, Decimal] = {}
    for row in rows:
        name = row[column] or "Not filled in"
        sums[name] = sums.get(name, Decimal()) + row["amount"]
    lines = "".join(f'<tr><th scope="row">{html.escape(name)}</th>'
                    f'<td class="number">{money(value)}</td></tr>'
                    for name, value in sorted(sums.items(), key=lambda item: -item[1]))
    return (f'<section><h2 id="by-{column}">By {column}</h2><div class="scroll">'
            f'<table aria-labelledby="by-{column}"><tbody>{lines}</tbody></table></div></section>')


def summary(name: str, data: bytes) -> dict[str, str]:
    rows, left_out = read_csv(data)
    log("info", "file added up", rows=len(rows), left_out=len(left_out))
    result = (f'<p class="total"><strong>{money(sum(row["amount"] for row in rows))}</strong> '
              f'in {len(rows)} {"expense" if len(rows) == 1 else "expenses"}</p>'
              f'<p class="hint">From {html.escape(name)}</p>')
    if left_out:
        shown = left_out[:20] + ([f"And {len(left_out) - 20} more."] if len(left_out) > 20 else [])
        result += ('<div class="panel problem" role="alert"><ul>'
                   + "".join(f"<li>{html.escape(line)}</li>" for line in shown) + "</ul></div>")
    head = "".join(f'<th scope="col"{" class=number" if name == "amount" else ""}>{name.capitalize()}</th>'
                   for name in COLUMNS)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(row[name])}</td>" for name in COLUMNS[:-1])
                   + f'<td class="number">{money(row["amount"])}</td></tr>' for row in rows)
    details = ('<div class="groups">' + "".join(totals(rows, name) for name in ("category", "team", "person"))
               + '</div><h2 id="all">All expenses</h2>'
               '<div class="scroll" role="region" aria-labelledby="all" tabindex="0">'
               f'<table class="rows"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
    return {"result": result, "details": details}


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
        self.show(200, summary("the sample file, with invented data", SAMPLE.read_bytes()))

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or "")
        except ValueError:
            length = -1
        if length < 0:
            self.close_connection = True
            return self.reply(411, "The size of the file is missing.", "text/plain")
        try:
            if length > MAX_BYTES:
                self.skip(length)
                raise FileProblem("The file is larger than 2 MB. Split it into smaller files.")
            body = self.rfile.read(length)
            page = summary(*uploaded_file(self.headers.get("Content-Type", ""), body))
        except FileProblem as problem:
            message = f'<div class="panel problem" role="alert"><p>{html.escape(str(problem))}</p></div>'
            return self.show(400, {"result": message, "details": ""})
        self.show(200, page)

    def skip(self, length: int) -> None:
        """Read a file that is too large and drop it, so the browser shows the answer. A file
        many times too large is not worth the wait."""
        self.close_connection = True
        left = min(length, 20 * MAX_BYTES)
        while left > 0 and (chunk := self.rfile.read(min(left, 65536))):
            left -= len(chunk)

    def show(self, status: int, parts: dict[str, str]) -> None:
        self.reply(status, PAGE % {"account": account(current_user(self.headers)), **parts}, "text/html")

    def reply(self, status: int, text: str, kind: str) -> None:
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        # The page can hold a visitor's own data, so no shared cache may keep it.
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # The page needs no script and no other address.
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                         "img-src data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        pass


def stop(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main() -> int:
    port = int(os.environ.get("PDT_PORT") or "8080")
    # PDT_HOST is 127.0.0.1 when `pdt run` signs visitors in in front of the app; deployed, it
    # is unset and the app listens on every interface.
    server = ThreadingHTTPServer((os.environ.get("PDT_HOST") or "0.0.0.0", port), Handler)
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

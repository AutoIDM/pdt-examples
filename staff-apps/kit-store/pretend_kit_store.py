#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""A stand-in for Kit Store, so you can try the kit-store app. The kit is invented.

It runs only on this computer and takes any key. Start it with
`uv run kit-store/pretend_kit_store.py`, and stop it with Ctrl+C.
"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer

ITEMS = [
    {"name": "Laptop, 14 inch", "place": "Shelf A1", "in_stock": 6, "reorder_at": 4},
    {"name": "Monitor, 27 inch", "place": "Shelf A3", "in_stock": 2, "reorder_at": 3},
    {"name": "USB-C dock", "place": "Shelf B1", "in_stock": 11, "reorder_at": 5},
    {"name": "Headset", "place": "Shelf B2", "in_stock": 0, "reorder_at": 6},
    {"name": "Wireless mouse", "place": "Shelf B4", "in_stock": 19, "reorder_at": 8},
    {"name": "Keyboard", "place": "Shelf B5", "in_stock": 7, "reorder_at": 8},
    {"name": "Visitor badge", "place": "Front desk", "in_stock": 40, "reorder_at": 15},
]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if not self.headers.get("Authorization", "").removeprefix("Bearer ").strip():
            status, answer = 401, {"error": "no key"}
        elif self.path == "/api/items":
            status, answer = 200, {"items": ITEMS}
        else:
            status, answer = 404, {"error": "no such page"}
        body = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("The pretend Kit Store runs at http://127.0.0.1:8099. Press Ctrl+C to stop it.", flush=True)
    try:
        HTTPServer(("127.0.0.1", 8099), Handler).serve_forever()
    except KeyboardInterrupt:
        pass

#!/usr/bin/env python3
"""Local HTTP relay for saving AI-generated images from browser tabs (bypasses page CSP blocking fetch to localhost).

Author: shiliyu (https://github.com/shiliyu1991-lang/gameskills)
License: MIT

Usage:
  python img_receiver.py --out art_raw --port 8765

From the web app tab (via user gesture), open http://127.0.0.1:8765 and postMessage:
  relayWin.postMessage({ name: "hero_walk", data: "data:image/png;base64,..." }, "*");
"""
import argparse
import base64
import json
import os
import re
from http.server import BaseHTTPRequestHandler, HTTPServer


def make_handler(out_dir: str):
    class RelayHandler(BaseHTTPRequestHandler):
        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            html = b"""<!doctype html><meta charset=utf-8><title>Art Relay</title>
<body style="font-family:monospace;padding:16px"><h3>Art Relay Ready</h3><pre id=log></pre><script>
window.addEventListener('message', async e => {
  const r = await fetch('/save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(e.data)
  });
  const t = await r.text();
  document.getElementById('log').textContent += t + '\\n';
  if (e.source) e.source.postMessage({saved: e.data.name, resp: t}, '*');
});
</script>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            name = re.sub(r"[^\w\-]", "_", str(body["name"]))
            data = body["data"].split(",", 1)[1]
            path = os.path.join(out_dir, name + ".png")
            with open(path, "wb") as f:
                f.write(base64.b64decode(data))
            self.send_response(200)
            self._cors()
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True, "path": path}).encode("utf-8"))

        def log_message(self, *args):
            pass

    return RelayHandler


def main():
    ap = argparse.ArgumentParser(description="Local CSP-bypass image receiver for web AI art tools")
    ap.add_argument("--out", default="art_raw", help="Output directory (default: art_raw)")
    ap.add_argument("--port", type=int, default=8765, help="Port on 127.0.0.1 (default: 8765)")
    a = ap.parse_args()
    out_dir = os.path.abspath(a.out)
    os.makedirs(out_dir, exist_ok=True)
    print(f"Art relay listening on http://127.0.0.1:{a.port} -> {out_dir}")
    HTTPServer(("127.0.0.1", a.port), make_handler(out_dir)).serve_forever()


if __name__ == "__main__":
    main()

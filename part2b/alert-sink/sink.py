#!/usr/bin/env python3
"""A minimal webhook receiver for Alertmanager notifications.

POST /alerts  -> prints the notification JSON to stdout (one line, so it is easy to read in
                 `kubectl logs`) and returns 200.
GET  /healthz -> 200, so the Pod can be probed.
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body=b"ok", ctype="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            self._send(200, b'{"status":"ok"}', "application/json")
        else:
            self._send(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw)
            alerts = payload.get("alerts", [])
            print(f"NOTIFICATION received: status={payload.get('status')} alerts={len(alerts)}", flush=True)
            for a in alerts:
                print(
                    f"  {a.get('status','?').upper():8} {a.get('labels',{}).get('alertname','?')} "
                    f"severity={a.get('labels',{}).get('severity','?')} "
                    f"summary={a.get('annotations',{}).get('summary','')!r}",
                    flush=True,
                )
        except Exception as e:
            print(f"NOTIFICATION (unparsed): {raw[:400]!r} error={e}", flush=True)
        self._send(200)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("alert-sink listening on :8080", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()

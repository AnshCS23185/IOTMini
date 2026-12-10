"""
PanelIQ Hardware Simulator Web Server
------------------------------------
Serves the standalone Pico W Hardware Twin website and proxies `/api/*` requests
to the PanelIQ FastAPI backend so there are zero CORS issues and zero Node/npm
build dependencies.

Usage:
    python simulator/server.py
    python simulator/server.py --port 5174 --backend http://127.0.0.1:8000
"""

import argparse
import functools
import http.server
import json
import os
import socketserver
import urllib.error
import urllib.request
from pathlib import Path


SIMULATOR_DIR = Path(__file__).resolve().parent


class SimulatorHandler(http.server.SimpleHTTPRequestHandler):
    backend_url = "http://127.0.0.1:8000"

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if self.path.startswith("/api/"):
            self._proxy_request("GET")
        elif self.path == "/sim-config.json":
            payload = json.dumps({"backend_url": self.backend_url}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            if self.path == "/" or self.path == "":
                self.path = "/index.html"
            super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/"):
            self._proxy_request("POST")
        else:
            self.send_error(405, "Method Not Allowed")

    def do_PUT(self):
        if self.path.startswith("/api/"):
            self._proxy_request("PUT")
        else:
            self.send_error(405, "Method Not Allowed")

    def do_PATCH(self):
        if self.path.startswith("/api/"):
            self._proxy_request("PATCH")
        else:
            self.send_error(405, "Method Not Allowed")

    def do_DELETE(self):
        if self.path.startswith("/api/"):
            self._proxy_request("DELETE")
        else:
            self.send_error(405, "Method Not Allowed")

    def _proxy_request(self, method: str):
        target_override = self.headers.get("X-Target-Backend")
        base = (target_override or self.backend_url).rstrip("/")
        target_url = f"{base}{self.path}"

        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length) if content_length > 0 else None

        forward_headers = {}
        for h in ("Content-Type", "X-Device-Token", "Authorization", "Accept"):
            val = self.headers.get(h)
            if val:
                forward_headers[h] = val

        req = urllib.request.Request(
            target_url,
            data=body,
            headers=forward_headers,
            method=method,
        )

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp_body = resp.read()
                self.send_response(resp.status)
                self.send_header(
                    "Content-Type",
                    resp.headers.get("Content-Type", "application/json"),
                )
                self.send_header("Content-Length", str(len(resp_body)))
                self.end_headers()
                self.wfile.write(resp_body)
        except urllib.error.HTTPError as e:
            err_body = e.read()
            self.send_response(e.code)
            self.send_header(
                "Content-Type",
                e.headers.get("Content-Type", "application/json"),
            )
            self.send_header("Content-Length", str(len(err_body)))
            self.end_headers()
            self.wfile.write(err_body)
        except Exception as e:
            err_payload = json.dumps({"detail": f"Simulator proxy error: {e}"}).encode("utf-8")
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_payload)))
            self.end_headers()
            self.wfile.write(err_payload)

    def log_message(self, format, *args):
        # Keep terminal output clean; only log errors or startup
        pass


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main():
    parser = argparse.ArgumentParser(description="Serve the PanelIQ Pico W Hardware Simulator website.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5174, help="Web UI port (default: 5174)")
    parser.add_argument("--backend", default="http://127.0.0.1:8000", help="PanelIQ backend URL (default: http://127.0.0.1:8000)")
    args = parser.parse_args()

    SimulatorHandler.backend_url = args.backend.rstrip("/")
    handler_cls = functools.partial(SimulatorHandler, directory=str(SIMULATOR_DIR))

    with ThreadingHTTPServer((args.host, args.port), handler_cls) as httpd:
        print("======================================================")
        print("   PANELIQ HARDWARE DIGITAL TWIN SIMULATOR WEBSITE")
        print("======================================================")
        print(f" Simulator UI : http://{args.host}:{args.port}")
        print(f" Proxied API  : {SimulatorHandler.backend_url}/api/v1")
        print(" Press Ctrl+C to stop.")
        print("======================================================")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nSimulator web server stopped.")


if __name__ == "__main__":
    main()

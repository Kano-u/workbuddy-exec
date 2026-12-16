#!/usr/bin/env python3
"""Combined workbuddy-exec + reverse proxy to local wb2api gateway (127.0.0.1:7863).

Control endpoints (/__exec, /__upload, /__download and aliases, /healthz) keep
working; every other path is proxied to the local wb2api panel/gateway so the
same WorkBuddy share link exposes the panel, /v1/* API and /mcp.
"""
import http.client
import json
import logging
import os
import sys
from urllib.parse import urlsplit

import wbexec_server as wb

UPSTREAM_HOST = os.environ.get("WB_PROXY_HOST", "127.0.0.1")
UPSTREAM_PORT = int(os.environ.get("WB_PROXY_PORT", "7863"))
WB_CONFIG = os.environ.get("WB2API_CONFIG", "/workspace/wb2api/config.json")
HOP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade",
}
CONTROL_GET = {"/__status", "/healthz", "/__download", "/download"}
CONTROL_POST = {"/__exec", "/exec", "/__upload", "/upload"}
LOG = logging.getLogger("workbuddy-exec")


def _read_chunked(rfile):
    chunks = []
    while True:
        line = rfile.readline()
        if not line:
            break
        size = int(line.split(b";", 1)[0].strip() or b"0", 16)
        if size == 0:
            while True:
                trailer = rfile.readline()
                if trailer in (b"\r\n", b"\n", b""):
                    break
            break
        chunks.append(rfile.read(size))
        rfile.readline()
    return b"".join(chunks)


class Handler(wb.Handler):
    server_version = "WorkBuddyExec/" + wb.VERSION + " +wb2api-proxy"

    def _is_control(self):
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if self.command in ("GET", "HEAD"):
            return path in CONTROL_GET
        if self.command == "POST":
            return path in CONTROL_POST
        return False

    def _proxy(self):
        parts = urlsplit(self.path)
        path = parts.path or "/"
        if path in ("/", "/panel"):
            # redirect (not rewrite): panel HTML loads app.js/theme.js relatively,
            # so the browser must be under /panel/ for assets to resolve.
            loc = "/panel/" + (("?" + parts.query) if parts.query else "")
            self.send_response(302)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        conn = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=None)
        try:
            body = None
            te = (self.headers.get("Transfer-Encoding") or "").lower()
            if "chunked" in te:
                body = _read_chunked(self.rfile)
            else:
                raw_len = self.headers.get("Content-Length")
                if raw_len:
                    body = self.rfile.read(int(raw_len))
            headers = {}
            for k, v in self.headers.items():
                lk = k.lower()
                if lk in HOP_HEADERS or lk in ("content-length", "host"):
                    continue
                headers[k] = v
            headers["Host"] = "%s:%d" % (UPSTREAM_HOST, UPSTREAM_PORT)
            # WorkBuddy share-link gateway rewrites/strips Authorization; always
            # authenticate to the local gateway with its configured API key.
            headers = {k: v for k, v in headers.items() if k.lower() != "authorization"}
            try:
                with open(WB_CONFIG, "r", encoding="utf-8") as cf:
                    key = json.load(cf).get("api_key") or ""
                if key:
                    headers["Authorization"] = "Bearer " + key
            except Exception as exc:
                LOG.warning("cannot read api_key from %s: %s", WB_CONFIG, exc)
            peer = self.client_address[0] if self.client_address else ""
            prior = self.headers.get("X-Forwarded-For")
            headers["X-Forwarded-For"] = (prior + ", " + peer) if prior else peer
            headers["X-Forwarded-Proto"] = "https"
            if body is not None:
                headers["Content-Length"] = str(len(body))
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            self.send_response_only(resp.status, resp.reason)
            has_len = False
            for k, v in resp.getheaders():
                lk = k.lower()
                if lk in HOP_HEADERS:
                    continue
                if lk == "content-length":
                    has_len = True
                self.send_header(k, v)
            if not has_len:
                pass
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                while True:
                    chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            conn.close()
        except Exception as exc:
            LOG.warning("proxy error for %s %s: %s", self.command, self.path, exc)
            try:
                self._send_json(502, {"ok": False, "error": "upstream proxy error: %s" % exc})
            except Exception:
                pass
        finally:
            self.close_connection = True

    def _dispatch(self):
        if self._is_control():
            return getattr(super(), {"GET": "do_GET", "HEAD": "do_GET", "POST": "do_POST"}.get(self.command, "do_GET"))()
        return self._proxy()

    def do_GET(self):
        if self.command in ("GET", "HEAD") and self._is_control():
            return super().do_GET()
        return self._proxy()

    def do_POST(self):
        if self._is_control():
            return super().do_POST()
        return self._proxy()

    def do_PUT(self):
        return self._proxy()

    do_PATCH = do_PUT
    do_DELETE = do_PUT
    do_OPTIONS = do_PUT

    def log_message(self, fmt, *args):
        LOG.info("%s %s", self.address_string(), fmt % args)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        server = wb.ExecHTTPServer((wb.BIND, wb.PORT), Handler)
    except OSError as exc:
        LOG.error("failed to bind %s:%s: %s", wb.BIND, wb.PORT, exc)
        return 1
    LOG.info("workbuddy-exec + wb2api proxy listening on http://%s:%s (upstream %s:%d)",
             wb.BIND, wb.PORT, UPSTREAM_HOST, UPSTREAM_PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

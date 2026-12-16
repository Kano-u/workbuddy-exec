#!/usr/bin/env python3
"""Local OpenAI-compatible bridge for a WorkBuddy share link.

Some API clients cannot set custom request headers. This tiny local proxy
forwards every request to the WorkBuddy share gateway and injects the
`X-Share-Code` header required by that gateway, so the client only needs a
plain Base URL such as http://127.0.0.1:8787/v1 (no custom headers).

Usage:
  python local_bridge.py --link "https://<sandbox>.app.workbuddy.host/?sharecode=XXXX"
  python local_bridge.py --base "https://<sandbox>.app.workbuddy.host" --sharecode XXXX
  python local_bridge.py --link "..." --listen 127.0.0.1 --port 8787

Requires only Python 3 standard library. Defaults to localhost only; do not
expose publicly without adding your own access control.
"""
import argparse
import http.client
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HOP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "host",
}


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--link", help="WorkBuddy share link, including ?sharecode=...")
    src.add_argument("--base", help="WorkBuddy sandbox base URL, e.g. https://xxx.app.workbuddy.host")
    p.add_argument("--sharecode", help="sharecode value (when using --base)")
    p.add_argument("--listen", default="127.0.0.1", help="listen address (default 127.0.0.1)")
    p.add_argument("--port", type=int, default=8787, help="listen port (default 8787)")
    a = p.parse_args()
    if a.link:
        u = urlsplit(a.link)
        a.sharecode = (parse_qs(u.query).get("sharecode") or [""])[0]
        a.base = f"{u.scheme}://{u.netloc}"
    if not a.sharecode:
        p.error("no sharecode found; pass --link with ?sharecode=... or --sharecode")
    if not a.base:
        p.error("--base is required with --sharecode")
    return a


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "wb2api-local-bridge"
    target = None  # set in main()

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def _read_body(self):
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            chunks = []
            while True:
                line = self.rfile.readline()
                if not line:
                    break
                size = int(line.split(b";", 1)[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline() not in (b"\r\n", b"\n", b""):
                        pass
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.readline()
            return b"".join(chunks)
        n = self.headers.get("Content-Length")
        return self.rfile.read(int(n)) if n else None

    def _send_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS, HEAD")

    def _proxy(self):
        target = self.target
        parts = urlsplit(self.path)
        self.headers.get_all("Host")
        headers = {}
        for k, v in self.headers.items():
            if k.lower() in HOP_HEADERS or k.lower() in ("content-length", "accept-encoding"):
                continue
            headers[k] = v
        headers["X-Share-Code"] = target["sharecode"]
        headers["Host"] = target["netloc"]
        headers["Accept-Encoding"] = "identity"
        body = self._read_body()
        if body is not None:
            headers["Content-Length"] = str(len(body))
        conn = http.client.HTTPSConnection(target["hostname"], target["port"] or 443, timeout=600)
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            self.send_response(resp.status, resp.reason)
            drop = {"transfer-encoding", "content-length", "connection", "keep-alive"}
            for k, v in resp.getheaders():
                if k.lower() in drop:
                    continue
                self.send_header(k, v)
            self._send_cors()
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            if self.command == "HEAD":
                conn.close()
                return
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                self.wfile.write(("%x\r\n" % len(chunk)).encode() + chunk + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except Exception as exc:
            try:
                payload = json.dumps({"error": {"message": f"local bridge error: {exc}", "type": "bridge_error"}}).encode()
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self._send_cors()
                self.end_headers()
                self.wfile.write(payload)
            except Exception:
                pass
        finally:
            try:
                conn.close()
            except Exception:
                pass
            self.close_connection = True

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self._send_cors()
        self.end_headers()

    def do_GET(self):
        self._proxy()

    def do_HEAD(self):
        self._proxy()

    def do_POST(self):
        self._proxy()

    def do_PUT(self):
        self._proxy()

    def do_PATCH(self):
        self._proxy()

    def do_DELETE(self):
        self._proxy()


def main():
    a = parse_args()
    u = urlsplit(a.base)
    if u.scheme != "https":
        sys.exit("only https sandbox base URLs are supported")
    Handler.target = {"hostname": u.hostname, "port": u.port, "netloc": u.netloc, "sharecode": a.sharecode}
    srv = ThreadingHTTPServer((a.listen, a.port), Handler)
    print(f"WorkBuddy2API local bridge: http://{a.listen}:{a.port}/v1  ->  {a.base}/v1")
    print("Configure your client with that Base URL (API key can be any non-empty value).")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()

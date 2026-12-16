#!/usr/bin/env python3
"""Combined workbuddy-exec + reverse proxy to local wb2api and NextTodo.

Control endpoints (/__exec, /__upload, /__download and aliases, /healthz) keep
working. /v1/* and /panel/* go to wb2api (127.0.0.1:7863); dedicated
nexttodo.kanou.ccwu.cc goes to NextTodo (127.0.0.1:8080); other hosts keep the
legacy fallback where everything else, including /mcp and /api/*, goes to NextTodo.
"""
import base64
import hashlib
import http.client
import json
import logging
import os
import select
import socket
import subprocess
import threading
import time
import sys
from urllib.parse import urlsplit

import wbexec_server as wb

WB_HOST = os.environ.get("WB_PROXY_HOST", "127.0.0.1")
WB_PORT = int(os.environ.get("WB_PROXY_PORT", "7863"))
NEXT_HOST = os.environ.get("NEXTTODO_HOST", "127.0.0.1")
NEXT_PORT = int(os.environ.get("NEXTTODO_PORT", "8080"))
DSH_HOST = os.environ.get("DSH_PROXY_HOST", "127.0.0.1")
DSH_PORT = int(os.environ.get("DSH_PROXY_PORT", "3080"))
DSH_TOKEN_FILE = os.environ.get("DSH_TOKEN_FILE", "/workspace/dsh/web.token")
DSH_HOST_HEADER = os.environ.get("DSH_HOST_HEADER", "")  # 为空时用请求的有效 Host（保证 Origin 与 Host 一致）
DSH_ONLY_HOSTS = set(h.strip().lower() for h in os.environ.get("DSH_ONLY_HOSTS", "dsh.kanou.ccwu.cc").split(",") if h.strip())
NEXTTODO_ONLY_HOSTS = set(h.strip().lower() for h in os.environ.get("NEXTTODO_ONLY_HOSTS", "nexttodo.kanou.ccwu.cc").split(",") if h.strip())
WB_ONLY_HOSTS = set(h.strip().lower() for h in os.environ.get("WB_ONLY_HOSTS", "wb2api.kanou.ccwu.cc").split(",") if h.strip())
DSH_DIRECT_HOSTS = set(h.strip().lower() for h in os.environ.get("DSH_DIRECT_HOSTS", "ddsh.kanou.ccwu.cc").split(",") if h.strip())
DSH_DIRECT_URL = os.environ.get("DSH_DIRECT_URL", "")
DSH_DIRECT_URL_FILE = os.environ.get("DSH_DIRECT_URL_FILE", "/workspace/workbuddy-exec/dsh-direct-url.txt")
WB_CONFIG = os.environ.get("WB2API_CONFIG", "/workspace/wb2api/config.json")
_CONTROL_ROOTS = {"/"}
HOP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade",
}
CONTROL_GET = {"/__status", "/healthz", "/__download", "/download"}
CONTROL_POST = {"/__exec", "/exec", "/__upload", "/upload"}
LOG = logging.getLogger("workbuddy-exec")


def _dsh_direct_url():
    url = DSH_DIRECT_URL.strip()
    if not url:
        try:
            with open(DSH_DIRECT_URL_FILE, "r", encoding="utf-8") as f:
                url = f.read().strip()
        except OSError:
            return ""
    return url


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


def _is_wb2api(path):
    return (
        path == "/v1" or path.startswith("/v1/")
        or path == "/panel" or path.startswith("/panel/")
    )


def _is_dsh(path):
    return path == "/dsh" or path.startswith("/dsh/")


def _is_nexttodo(path):
    return path == "/nexttodo" or path.startswith("/nexttodo/")


class Handler(wb.Handler):
    server_version = "WorkBuddyExec/" + wb.VERSION + " +wb2api+nexttodo-proxy"

    def _is_control(self):
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if self.command in ("GET", "HEAD"):
            return path in CONTROL_GET
        if self.command == "POST":
            return path in CONTROL_POST
        return False

    def _websocket_proxy(self, host, port, original_host, upstream_path=None, host_header=None):
        conn = socket.create_connection((host, port), timeout=None)
        try:
            lines = ["GET %s HTTP/1.1" % (upstream_path or self.path)]
            for k, v in self.headers.items():
                lk = k.lower()
                # WorkBuddy 分享网关把 Host 改写成 127.0.0.1，浏览器仍发外部 Origin；dsh 会按 Origin!=Host 返回 403，这里去掉 Origin。
                if _is_ip_or_loopback(host_header) and lk == "origin":
                    continue
                if lk in ("host", "x-forwarded-host", "x-forwarded-proto", "x-nexttodo-host",
                          "x-forwarded-for", "authorization",
                          "x-nexttodo-authorization", "cookie", "x-nexttodo-cookie"):
                    continue
                lines.append("%s: %s" % (k, v))
            lines.append("Host: " + (host_header or original_host or ("%s:%d" % (host, port))))
            if original_host:
                lines.append("X-Forwarded-Host: " + original_host)
            lines.append("X-Forwarded-Proto: https")
            peer = self.client_address[0] if self.client_address else ""
            prior = self.headers.get("X-Forwarded-For")
            lines.append("X-Forwarded-For: " + ((prior + ", " + peer) if prior else peer))
            auth = self.headers.get("X-NextTodo-Authorization") or self.headers.get("Authorization")
            if auth:
                lines.append("Authorization: " + auth)
            cookie = self.headers.get("X-NextTodo-Cookie") or self.headers.get("Cookie")
            if cookie:
                lines.append("Cookie: " + cookie)
            conn.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
            head, sep, rest = buf.partition(b"\r\n\r\n")
            self.connection.sendall(head + sep)
            if rest:
                self.connection.sendall(rest)
            client = self.connection
            while True:
                readable, _, _ = select.select([client, conn], [], [], 60)
                for sock in readable:
                    data = sock.recv(65536)
                    if not data:
                        return
                    (conn if sock is client else client).sendall(data)
        finally:
            try:
                conn.close()
            except Exception:
                pass
            self.close_connection = True

    def _proxy(self):
        parts = urlsplit(self.path)
        path = parts.path or "/"
        req_host = (self.headers.get("X-NextTodo-Host") or self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").split(":")[0].strip().lower()
        if req_host in DSH_DIRECT_HOSTS:
            target = _dsh_direct_url()
            if target:
                self.send_response(302)
                self.send_header("Location", target)
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
        is_generic_host = req_host not in NEXTTODO_ONLY_HOSTS and req_host not in DSH_ONLY_HOSTS and req_host not in WB_ONLY_HOSTS
        if path == "/sw.js" and req_host not in NEXTTODO_ONLY_HOSTS:
            # A root-scope NextTodo service worker can survive on a host after the
            # app moves away and hijack /panel/ and /dsh/ navigations. Serve a
            # self-destructing worker so browsers update + unregister the old one.
            body = (
                b'self.addEventListener("install",()=>self.skipWaiting());'
                b'self.addEventListener("activate",e=>{e.waitUntil((async()=>{'
                b'for(const k of await caches.keys())await caches.delete(k);'
                b'await self.registration.unregister()})())});'
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return
        if is_generic_host and path == "/nexttodo":
            loc = "/nexttodo/" + (("?" + parts.query) if parts.query else "")
            self.send_response(302)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if path == "/panel" and req_host not in NEXTTODO_ONLY_HOSTS:
            # redirect (not rewrite): panel HTML loads app.js/theme.js relatively,
            # so the browser must be under /panel/ for assets to resolve.
            loc = "/panel/" + (("?" + parts.query) if parts.query else "")
            self.send_response(302)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            return

        if path == "/dsh" and req_host not in NEXTTODO_ONLY_HOSTS:
            loc = "/dsh/" + (("?" + parts.query) if parts.query else "")
            self.send_response(302)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        # Keep the dedicated dsh hostname from ever serving NextTodo at "/" (the
        # NextTodo PWA registers a root-scope service worker that would hijack /dsh/).
        if path == "/" and req_host in DSH_ONLY_HOSTS:
            self.send_response(302)
            self.send_header("Location", "/dsh/")
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        if path == "/" and req_host in WB_ONLY_HOSTS:
            loc = "/panel/" + (("?" + parts.query) if parts.query else "")
            self.send_response(302)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        if _is_dsh(path) and (req_host in DSH_ONLY_HOSTS or is_generic_host) and self.command == "GET" and path == "/dsh/":
            cookie = self.headers.get("Cookie") or ""
            auth_host = DSH_HOST_HEADER or req_host
            cookie_name = "dsh-auth-" + base64.urlsafe_b64encode(hashlib.sha256(auth_host.encode("utf-8")).digest()).decode("ascii").rstrip("=")
            if cookie_name not in cookie and "token=" not in parts.query:
                try:
                    with open(DSH_TOKEN_FILE, "r", encoding="utf-8") as tf:
                        tok = tf.read().strip()
                except OSError:
                    tok = ""
                if tok:
                    loc = path + "?token=" + tok + (("&" + parts.query) if parts.query else "")
                    self.send_response(302)
                    self.send_header("Location", loc)
                    self.send_header("Content-Length", "0")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return

        if req_host in NEXTTODO_ONLY_HOSTS:
            is_wb = False
            is_dsh = False
            is_next = True
        elif req_host in DSH_ONLY_HOSTS:
            is_wb = False
            is_dsh = _is_dsh(path)
            is_next = False
            if not is_dsh:
                self._send_json(404, {"ok": False, "error": "not found"})
                return
        elif req_host in WB_ONLY_HOSTS:
            is_wb = _is_wb2api(path)
            is_dsh = False
            is_next = False
            if not is_wb:
                self._send_json(404, {"ok": False, "error": "not found"})
                return
        else:
            # IP/generic hosts use path-prefix routing: /dsh -> dsh,
            # /nexttodo -> NextTodo, /v1 + /panel -> wb2api, everything else -> NextTodo.
            is_wb = _is_wb2api(path)
            is_dsh = _is_dsh(path)
            is_next = _is_nexttodo(path) or (not is_wb and not is_dsh)
        if is_wb:
            up_host, up_port = WB_HOST, WB_PORT
        elif is_dsh:
            up_host, up_port = DSH_HOST, DSH_PORT
        else:
            up_host, up_port = NEXT_HOST, NEXT_PORT
        if is_dsh:
            up_path = path[len("/dsh"):] or "/"
        elif is_generic_host and not is_wb and _is_nexttodo(path):
            up_path = path[len("/nexttodo"):] or "/"
        else:
            up_path = path
        if parts.query:
            up_path += "?" + parts.query
        original_host = self.headers.get("X-NextTodo-Host") or self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""

        if not is_wb and "websocket" in (self.headers.get("Upgrade") or "").lower():
            try:
                self._websocket_proxy(up_host, up_port, original_host, up_path, (DSH_HOST_HEADER or req_host) if is_dsh else None)
            except Exception as exc:
                LOG.warning("websocket proxy error for %s: %s", self.path, exc)
            return

        conn = http.client.HTTPConnection(up_host, up_port, timeout=None)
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
                if is_wb and lk == "authorization":
                    continue
                if not is_wb and lk in ("x-nexttodo-authorization", "x-nexttodo-cookie"):
                    continue
                # WorkBuddy 分享网关把 Host 改写成 127.0.0.1，浏览器仍发外部 Origin；dsh 会按 Origin!=Host 返回 403，这里去掉 Origin。
                if is_dsh and _is_ip_or_loopback(req_host) and lk == "origin":
                    continue
                headers[k] = v
            if is_wb:
                headers["Host"] = "%s:%d" % (up_host, up_port)
                # WorkBuddy share-link gateway rewrites/strips Authorization;
                # always authenticate to the local gateway with its API key.
                headers = {k: v for k, v in headers.items() if k.lower() != "authorization"}
                try:
                    with open(WB_CONFIG, "r", encoding="utf-8") as cf:
                        key = json.load(cf).get("api_key") or ""
                    if key:
                        headers["Authorization"] = "Bearer " + key
                except Exception as exc:
                    LOG.warning("cannot read api_key from %s: %s", WB_CONFIG, exc)
            else:
                nt_auth = self.headers.get("X-NextTodo-Authorization")
                if nt_auth:
                    headers = {k: v for k, v in headers.items() if k.lower() != "authorization"}
                    headers["Authorization"] = nt_auth
                nt_cookie = self.headers.get("X-NextTodo-Cookie")
                if nt_cookie:
                    headers = {k: v for k, v in headers.items() if k.lower() != "cookie"}
                    headers["Cookie"] = nt_cookie
                if is_dsh:
                    headers["Host"] = DSH_HOST_HEADER or req_host
                else:
                    headers["Host"] = original_host or ("%s:%d" % (up_host, up_port))
                if original_host:
                    headers["X-Forwarded-Host"] = original_host
            peer = self.client_address[0] if self.client_address else ""
            prior = self.headers.get("X-Forwarded-For")
            headers["X-Forwarded-For"] = (prior + ", " + peer) if prior else peer
            headers["X-Forwarded-Proto"] = "https"
            if body is not None:
                headers["Content-Length"] = str(len(body))
            conn.request(self.command, up_path, body=body, headers=headers)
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


def _port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _ensure_nexttodo():
    if _port_open(NEXT_HOST, NEXT_PORT):
        return
    binary = "/workspace/nexttodo/nexttodo-server"
    data = "/workspace/nexttodo/data"
    web = "/workspace/nexttodo/web"
    log_path = "/workspace/nexttodo/server.log"
    if not os.path.exists(binary):
        LOG.warning("nexttodo binary not found at %s; skip auto-start", binary)
        return
    env = dict(os.environ)
    env.setdefault("NEXTTODO_DATA", data)
    env.setdefault("NEXTTODO_WEB", web)
    env.setdefault("NEXTTODO_LISTEN", "%s:%d" % (NEXT_HOST, NEXT_PORT))
    try:
        os.makedirs(data, exist_ok=True)
        log = open(log_path, "ab", buffering=0)
        subprocess.Popen(
            [binary, "serve"], env=env, stdout=log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, start_new_session=True, close_fds=True,
            cwd="/workspace/nexttodo",
        )
        log.close()
    except OSError as exc:
        LOG.warning("failed to start nexttodo: %s", exc)
        return
    for _ in range(30):
        if _port_open(NEXT_HOST, NEXT_PORT):
            LOG.info("auto-started nexttodo on %s:%d", NEXT_HOST, NEXT_PORT)
            return
        time.sleep(0.2)
    LOG.warning("nexttodo did not open %s:%d after auto-start", NEXT_HOST, NEXT_PORT)


BOOT_SCRIPT = "/workspace/boot-services.sh"


def _is_ip_or_loopback(host):
    host = (host or "").lower()
    return host in ("127.0.0.1", "localhost", "::1") or (host[:1].isdigit() and host.replace(".", "").isdigit())


def _run_boot_services():
    if not os.path.exists(BOOT_SCRIPT):
        return
    try:
        subprocess.Popen(["bash", BOOT_SCRIPT], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
    except OSError as exc:
        LOG.warning("failed to run boot services: %s", exc)


def _service_watchdog():
    while True:
        time.sleep(30)
        try:
            _run_boot_services()
        except Exception as exc:
            LOG.warning("service watchdog error: %s", exc)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    _ensure_nexttodo()
    try:
        server = wb.ExecHTTPServer((wb.BIND, wb.PORT), Handler)
    except OSError as exc:
        LOG.error("failed to bind %s:%s: %s", wb.BIND, wb.PORT, exc)
        return 1
    LOG.info("workbuddy-exec + wb2api(%s:%d) + nexttodo(%s:%d) listening on http://%s:%s",
             WB_HOST, WB_PORT, NEXT_HOST, NEXT_PORT, wb.BIND, wb.PORT)
    _run_boot_services()
    threading.Thread(target=_service_watchdog, name="service-watchdog", daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

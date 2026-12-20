#!/usr/bin/env python3
"""WebSocket<->TCP bridge for RustDesk direct-IP access over the WorkBuddy share gateway.

Sandbox (server) mode, started by services/rustdesk/start.sh:
  python3 rd_ws_bridge.py server --host 127.0.0.1 --port 21120 \
      --target-host 127.0.0.1 --target-port 21118

Local (client) mode:
  python3 rd_ws_bridge.py client --url "https://<sandbox>.app.workbuddy.host/?sharecode=..." \
      --path /rustdesk-ws --listen-host 127.0.0.1 --listen-port 21118
  # or read RUSTDESK_SHARE_URL / RUSTDESK_LOCAL_PORT from --env-file / environment

The client opens the share link once for the __wb_rsc cookie, then exposes a
local TCP listener. Every accepted local connection becomes a WSS connection
(/rustdesk-ws) through the gateway; the sandbox side bridges it to the RustDesk
direct server on 127.0.0.1:21118. Point RustDesk at 127.0.0.1:21118 (direct IP).
"""

import argparse
import base64
import hashlib
import http.cookiejar
import os
import socket
import ssl
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
CHUNK = 65536
USER_AGENT = "wbexec-rdbridge/1.0"


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("socket closed")
        buf.extend(chunk)
    return bytes(buf)


def xor_mask(data, mask, offset):
    n = len(data)
    if n == 0:
        return data
    if offset % 4 == 0:
        key = mask * (n // 4) + mask[: n % 4]
    else:
        key = bytes(mask[(offset + i) & 3] for i in range(n))
    return (int.from_bytes(data, "big") ^ int.from_bytes(key, "big")).to_bytes(n, "big")


def ws_send_frame(sock, lock, opcode, payload, masked):
    n = len(payload)
    if n < 126:
        hdr = bytes([0x80 | opcode, (0x80 if masked else 0) | n])
    elif n < 65536:
        hdr = bytes([0x80 | opcode, (0x80 if masked else 0) | 126]) + struct.pack(">H", n)
    else:
        hdr = bytes([0x80 | opcode, (0x80 if masked else 0) | 127]) + struct.pack(">Q", n)
    if masked:
        mask = os.urandom(4)
        payload = xor_mask(payload, mask, 0)
        hdr += mask
    with lock:
        sock.sendall(hdr + payload)


def ws_read_loop(sock, send_frame, on_data):
    """Read WS frames and call on_data(payload_bytes). Returns on close."""
    while True:
        b1, b2 = recv_exact(sock, 2)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack(">H", recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack(">Q", recv_exact(sock, 8))[0]
        mask = recv_exact(sock, 4) if masked else None

        if opcode in (0x8, 0x9, 0xA):
            payload = recv_exact(sock, length) if length else b""
            if opcode == 0x8:
                try:
                    send_frame(0x8, b"")
                except OSError:
                    pass
                return
            if opcode == 0x9:
                try:
                    send_frame(0xA, payload)
                except OSError:
                    return
            continue

        remaining = length
        offset = 0
        while remaining > 0:
            piece = recv_exact(sock, min(CHUNK, remaining))
            if mask:
                piece = xor_mask(piece, mask, offset)
            on_data(piece)
            offset += len(piece)
            remaining -= len(piece)


def read_http_head(sock):
    data = b""
    sock.settimeout(15)
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            raise EOFError("no http headers")
        data += chunk
        if len(data) > 32768:
            raise ValueError("http headers too large")
    head, _, rest = data.partition(b"\r\n\r\n")
    return head.decode("latin-1"), rest


def parse_headers(head):
    lines = head.split("\r\n")
    request_line = lines[0] if lines else ""
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    return request_line, headers


def pipe_ws_tcp(ws_sock, tcp_sock, send_frame):
    """Pump WS<->TCP until either side closes."""
    done = threading.Event()

    def on_ws_data(piece):
        tcp_sock.sendall(piece)

    def ws_reader():
        try:
            ws_read_loop(ws_sock, send_frame, on_ws_data)
        except Exception:
            pass
        finally:
            done.set()
            try:
                tcp_sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def tcp_reader():
        try:
            while True:
                data = tcp_sock.recv(CHUNK)
                if not data:
                    break
                send_frame(0x2, data)
        except Exception:
            pass
        finally:
            done.set()
            try:
                ws_sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    t1 = threading.Thread(target=ws_reader, daemon=True)
    t2 = threading.Thread(target=tcp_reader, daemon=True)
    t1.start()
    t2.start()
    done.wait()
    t1.join(timeout=2)
    t2.join(timeout=2)
    for sock in (ws_sock, tcp_sock):
        try:
            sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Server mode (sandbox): accepts WS upgrades and bridges to the local target
# ---------------------------------------------------------------------------

def handle_server_conn(conn, addr, target_host, target_port):
    tcp = None
    try:
        head, _ = read_http_head(conn)
        request_line, headers = parse_headers(head)
        key = headers.get("sec-websocket-key", "")
        if "websocket" not in headers.get("upgrade", "").lower() or not key:
            conn.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            conn.close()
            return
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        conn.sendall(
            (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                "Sec-WebSocket-Accept: %s\r\n\r\n" % accept
            ).encode()
        )
        conn.settimeout(None)
        tcp = socket.create_connection((target_host, target_port), timeout=10)
        tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        log("ws %s -> tcp %s:%d" % (addr[0], target_host, target_port))
        send_lock = threading.Lock()

        def send_frame(opcode, payload):
            ws_send_frame(conn, send_lock, opcode, payload, masked=False)

        pipe_ws_tcp(conn, tcp, send_frame)
        log("ws %s closed" % (addr[0],))
    except Exception as exc:
        log("server conn %s error: %r" % (addr[0], exc))
        try:
            conn.close()
        except OSError:
            pass
        if tcp is not None:
            try:
                tcp.close()
            except OSError:
                pass


def run_server(args):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.host, args.port))
    srv.listen(16)
    log("ws bridge server listening %s:%d -> %s:%d" % (args.host, args.port, args.target_host, args.target_port))
    while True:
        conn, addr = srv.accept()
        threading.Thread(
            target=handle_server_conn,
            args=(conn, addr, args.target_host, args.target_port),
            daemon=True,
        ).start()


# ---------------------------------------------------------------------------
# Client mode (local machine): exposes a local TCP port over WSS to the gateway
# ---------------------------------------------------------------------------

def share_cookie_header(share_url):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    req = urllib.request.Request(share_url, headers={"User-Agent": USER_AGENT}, method="GET")
    try:
        with opener.open(req, timeout=30) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        exc.read()
    cookies = ["%s=%s" % (c.name, c.value) for c in jar]
    if not cookies:
        raise RuntimeError("share link returned no cookies")
    return "; ".join(cookies)


class WsTarget:
    def __init__(self, share_url, path):
        parts = urllib.parse.urlsplit(share_url)
        if parts.scheme not in ("http", "https"):
            raise ValueError("unsupported URL scheme: %s" % parts.scheme)
        self.share_url = share_url
        self.scheme = parts.scheme
        self.host = parts.hostname
        self.port = parts.port or (443 if parts.scheme == "https" else 80)
        self.path = path if path.startswith("/") else "/" + path
        self.cookie = None

    def refresh_cookie(self):
        self.cookie = share_cookie_header(self.share_url)
        log("opened share link, got %d cookie(s)" % len(self.cookie.split("; ")))

    def connect_ws(self):
        if not self.cookie:
            self.refresh_cookie()
        for attempt in (1, 2):
            sock = socket.create_connection((self.host, self.port), timeout=15)
            if self.scheme == "https":
                ctx = ssl.create_default_context()
                sock = ctx.wrap_socket(sock, server_hostname=self.host)
            key = base64.b64encode(os.urandom(16)).decode()
            host_header = self.host if self.port in (80, 443) else "%s:%d" % (self.host, self.port)
            req = (
                "GET %s HTTP/1.1\r\n"
                "Host: %s\r\n"
                "User-Agent: %s\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                "Sec-WebSocket-Key: %s\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                "Origin: %s://%s\r\n"
                "Cookie: %s\r\n\r\n"
                % (self.path, host_header, USER_AGENT, key, self.scheme, host_header, self.cookie)
            ).encode()
            try:
                sock.sendall(req)
                head, _ = read_http_head(sock)
            except Exception:
                sock.close()
                raise
            status = head.split("\r\n", 1)[0]
            status_parts = status.split(" ")
            code = int(status_parts[1]) if len(status_parts) > 2 and status_parts[1].isdigit() else 0
            if code == 101:
                sock.settimeout(None)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                return sock
            sock.close()
            if code in (401, 403) and attempt == 1:
                log("ws handshake HTTP %d, refreshing cookie" % code)
                self.refresh_cookie()
                continue
            raise RuntimeError("ws handshake failed: %s" % status)


def handle_client_conn(local_conn, peer, target):
    ws = None
    try:
        local_conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        ws = target.connect_ws()
        log("local %s -> wss %s%s" % (peer, target.host, target.path))
        send_lock = threading.Lock()

        def send_frame(opcode, payload):
            ws_send_frame(ws, send_lock, opcode, payload, masked=True)

        pipe_ws_tcp(ws, local_conn, send_frame)
        log("local %s closed" % (peer,))
    except Exception as exc:
        log("client conn %s error: %r" % (peer, exc))
        try:
            local_conn.close()
        except OSError:
            pass
        if ws is not None:
            try:
                ws.close()
            except OSError:
                pass


def load_env_file(path):
    values = {}
    if not path:
        return values
    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[key.strip()] = value
    return values


def run_client(args):
    values = load_env_file(args.env_file)
    url = args.url or os.environ.get("RUSTDESK_SHARE_URL") or values.get("RUSTDESK_SHARE_URL")
    if not url:
        raise SystemExit("client mode needs --url or RUSTDESK_SHARE_URL (env/--env-file)")
    listen_port = args.listen_port
    if listen_port is None:
        raw = os.environ.get("RUSTDESK_LOCAL_PORT") or values.get("RUSTDESK_LOCAL_PORT") or "21118"
        listen_port = int(raw)
    path = args.path or os.environ.get("RUSTDESK_WS_PATH") or values.get("RUSTDESK_WS_PATH") or "/rustdesk-ws"
    target = WsTarget(url, path)
    target.refresh_cookie()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.listen_host, listen_port))
    srv.listen(16)
    log(
        "rustdesk bridge listening %s:%d -> wss://%s%s"
        % (args.listen_host, listen_port, target.host, target.path)
    )
    log("point RustDesk at %s:%d (direct IP access)" % (args.listen_host, listen_port))
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_client_conn, args=(conn, addr, target), daemon=True).start()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)

    srv = sub.add_parser("server", help="sandbox-side bridge (WS -> TCP)")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=21120)
    srv.add_argument("--target-host", default="127.0.0.1")
    srv.add_argument("--target-port", type=int, default=21118)
    srv.set_defaults(func=run_server)

    cli = sub.add_parser("client", help="local bridge (TCP -> WSS)")
    cli.add_argument("--url", default="", help="WorkBuddy share link with ?sharecode=...")
    cli.add_argument("--env-file", default="", help="KEY=VALUE file with RUSTDESK_SHARE_URL / RUSTDESK_LOCAL_PORT")
    cli.add_argument("--path", default="")
    cli.add_argument("--listen-host", default="127.0.0.1")
    cli.add_argument("--listen-port", type=int, default=None)
    cli.set_defaults(func=run_client)

    args = parser.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

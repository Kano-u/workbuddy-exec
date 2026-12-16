#!/usr/bin/env python3
"""workbuddy-exec: a tiny HTTP exec bridge for disposable WorkBuddy sandboxes.

Deploy on port 3000 behind the WorkBuddy share-link gateway. Any Agent that
holds the share link can POST a shell command to /__exec and receive structured
stdout, stderr, and exit_code as JSON. No SSH, keys, ttyd, or other clients are
required.
"""

import hmac
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

VERSION = "0.2.0"
SERVICE = "workbuddy-exec"


def _env_int(name, default):
    try:
        value = int(os.environ.get(name, ""))
        return value if value > 0 else default
    except ValueError:
        return default


def _env_float(name, default):
    try:
        value = float(os.environ.get(name, ""))
        return value if value > 0 else default
    except ValueError:
        return default


def _find_shell():
    override = os.environ.get("WB_SHELL")
    if override:
        return override
    for candidate in ("/bin/bash", "/usr/bin/bash", "/bin/sh"):
        if os.path.exists(candidate):
            return candidate
    return shutil.which("bash") or shutil.which("sh") or "sh"


BIND = os.environ.get("WB_BIND", "0.0.0.0")
PORT = _env_int("WB_PORT", 3000)
DEFAULT_CWD = os.environ.get("WB_WORKDIR") or (
    "/workspace" if os.path.isdir("/workspace") else os.getcwd()
)
if not os.path.isdir(DEFAULT_CWD):
    DEFAULT_CWD = os.getcwd()
DEFAULT_TIMEOUT = _env_float("WB_TIMEOUT", 120.0)
MAX_TIMEOUT = _env_float("WB_MAX_TIMEOUT", 600.0)
if MAX_TIMEOUT < DEFAULT_TIMEOUT:
    MAX_TIMEOUT = DEFAULT_TIMEOUT
MAX_OUTPUT = _env_int("WB_MAX_OUTPUT", 262144)
MAX_BODY = _env_int("WB_MAX_BODY", 1024 * 1024)
MAX_UPLOAD = _env_int("WB_MAX_UPLOAD", 64 * 1024 * 1024)
TOKEN = os.environ.get("WB_EXEC_TOKEN", "")
SHELL_BIN = _find_shell()
PROCESS_START = time.monotonic()
LOG = logging.getLogger("workbuddy-exec")


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _read_limited(fileobj, limit):
    fileobj.seek(0)
    data = fileobj.read(limit + 1)
    truncated = len(data) > limit
    if truncated:
        data = data[:limit]
    return data.decode("utf-8", errors="replace"), truncated


def _kill_tree(proc):
    if proc.poll() is not None:
        return
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        proc.kill()
    except OSError:
        pass


def _resolve_cwd(requested):
    if requested is None or requested == "":
        return DEFAULT_CWD
    if not isinstance(requested, str):
        raise ApiError(400, "'cwd' must be a string")
    path = os.path.expanduser(requested)
    if not os.path.isabs(path):
        path = os.path.join(DEFAULT_CWD, path)
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        raise ApiError(400, "'cwd' does not exist or is not a directory: %s" % path)
    return path


def _resolve_path(requested):
    if not isinstance(requested, str) or not requested:
        raise ApiError(400, "'path' must be a non-empty string")
    if "\x00" in requested:
        raise ApiError(400, "'path' must not contain NUL bytes")
    path = os.path.expanduser(requested)
    if not os.path.isabs(path):
        path = os.path.join(DEFAULT_CWD, path)
    return os.path.abspath(path)


def _query_path(query):
    params = parse_qs(query, keep_blank_values=True)
    values = params.get("path")
    if not values or not values[0].strip():
        raise ApiError(400, "'path' query parameter is required")
    return _resolve_path(values[0])


def _run_command(cmd, cwd, timeout, env_extra):
    env = os.environ.copy()
    env.setdefault("TERM", "dumb")
    if env_extra:
        env.update(env_extra)

    started = time.monotonic()
    timed_out = False
    with tempfile.TemporaryFile() as out_f, tempfile.TemporaryFile() as err_f:
        kwargs = {
            "cwd": cwd,
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": out_f,
            "stderr": err_f,
        }
        if os.name == "posix":
            kwargs["start_new_session"] = True

        proc = subprocess.Popen([SHELL_BIN, "-lc", cmd], **kwargs)
        try:
            exit_code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(proc)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
            exit_code = 124

        stdout, stdout_truncated = _read_limited(out_f, MAX_OUTPUT)
        stderr, stderr_truncated = _read_limited(err_f, MAX_OUTPUT)

    if exit_code < 0:
        exit_code = 128 + abs(exit_code)

    return {
        "ok": (not timed_out and exit_code == 0),
        "exit_code": 124 if timed_out else exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "timed_out": timed_out,
        "truncated": {
            "stdout": stdout_truncated,
            "stderr": stderr_truncated,
        },
        "cwd": cwd,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "WorkBuddyExec/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        LOG.info("%s %s", self.address_string(), fmt % args)

    def _send_json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self.close_connection = True

    def do_GET(self):
        parts = urlsplit(self.path)
        path = parts.path.rstrip("/") or "/"
        if path == "/":
            self._send_json(
                200,
                {
                    "ok": True,
                    "service": SERVICE,
                    "version": VERSION,
                    "message": 'POST /__exec with JSON {"cmd": "..."} to run a command.',
                    "exec": "/__exec",
                    "upload": "/__upload?path=<remote>",
                    "download": "/__download?path=<remote>",
                    "health": "/healthz",
                },
            )
        elif path == "/healthz":
            self._send_json(
                200,
                {
                    "ok": True,
                    "service": SERVICE,
                    "version": VERSION,
                    "uptime_s": int(time.monotonic() - PROCESS_START),
                    "default_cwd": DEFAULT_CWD,
                    "max_timeout_s": MAX_TIMEOUT,
                    "max_output_bytes": MAX_OUTPUT,
                    "max_upload_bytes": MAX_UPLOAD,
                },
            )
        elif path in ("/__download", "/download"):
            try:
                self._check_token()
                self._handle_download(parts.query)
            except ApiError as exc:
                self._send_json(exc.status, {"ok": False, "error": str(exc)})
            except Exception:
                LOG.exception("unexpected error while handling download")
                self._send_json(500, {"ok": False, "error": "internal server error"})
        else:
            self._send_json(404, {"ok": False, "error": "not found"})

    do_HEAD = do_GET

    def do_POST(self):
        parts = urlsplit(self.path)
        path = parts.path.rstrip("/") or "/"
        try:
            if path in ("/__exec", "/exec"):
                result = self._handle_exec()
            elif path in ("/__upload", "/upload"):
                result = self._handle_upload(parts.query)
            else:
                self._send_json(
                    404,
                    {"ok": False, "error": "not found; POST /__exec or /__upload"},
                )
                return
        except ApiError as exc:
            self._send_json(exc.status, {"ok": False, "error": str(exc)})
        except Exception:
            LOG.exception("unexpected error while handling %s", path)
            self._send_json(500, {"ok": False, "error": "internal server error"})
        else:
            self._send_json(200, result)
    def _check_token(self):
        if TOKEN:
            provided = self.headers.get("X-Exec-Token", "").encode("utf-8")
            if not hmac.compare_digest(provided, TOKEN.encode("utf-8")):
                raise ApiError(401, "missing or invalid X-Exec-Token")

    def _handle_download(self, query):
        path = _query_path(query)
        if not os.path.exists(path):
            raise ApiError(404, "file not found: %s" % path)
        if not os.path.isfile(path):
            raise ApiError(400, "not a regular file: %s" % path)
        size = os.path.getsize(path)
        name = os.path.basename(path) or "download"
        ascii_name = "".join(
            ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in name
        )
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header(
            "Content-Disposition",
            "attachment; filename=\"%s\"; filename*=UTF-8''%s"
            % (ascii_name, quote(name)),
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if self.command == "HEAD":
            return
        try:
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _handle_upload(self, query):
        self._check_token()
        path = _query_path(query)
        if os.path.isdir(path):
            raise ApiError(400, "destination is a directory: %s" % path)
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            raise ApiError(411, "Content-Length required")
        try:
            length = int(raw_len)
        except ValueError:
            raise ApiError(400, "invalid Content-Length")
        if length < 0:
            raise ApiError(400, "invalid Content-Length")
        if length > MAX_UPLOAD:
            raise ApiError(413, "upload too large (max %d bytes)" % MAX_UPLOAD)
        parent = os.path.dirname(path) or "."
        try:
            os.makedirs(parent, exist_ok=True)
        except OSError as exc:
            raise ApiError(400, "cannot create parent directory: %s" % exc)
        started = time.monotonic()
        tmp_path = None
        try:
            fd, tmp_path = tempfile.mkstemp(prefix=".wbupload.", dir=parent)
            with os.fdopen(fd, "wb") as f:
                remaining = length
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    f.write(chunk)
                    remaining -= len(chunk)
            if remaining != 0:
                raise ApiError(
                    400, "request body truncated (%d bytes missing)" % remaining
                )
            os.replace(tmp_path, path)
            tmp_path = None
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        return {
            "ok": True,
            "path": path,
            "size": length,
            "duration_ms": int((time.monotonic() - started) * 1000),
        }

    def _handle_exec(self):
        self._check_token()
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            raise ApiError(411, "Content-Length required")
        try:
            length = int(raw_len)
        except ValueError:
            raise ApiError(400, "invalid Content-Length")
        if length <= 0:
            raise ApiError(400, "request body is empty")
        if length > MAX_BODY:
            raise ApiError(413, "request body too large (max %d bytes)" % MAX_BODY)

        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(400, "invalid JSON: %s" % exc)
        if not isinstance(data, dict):
            raise ApiError(400, "JSON body must be an object")

        cmd = data.get("cmd")
        if not isinstance(cmd, str) or not cmd.strip():
            raise ApiError(400, "'cmd' must be a non-empty string")

        cwd = _resolve_cwd(data.get("cwd"))

        timeout = data.get("timeout", DEFAULT_TIMEOUT)
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or timeout <= 0
        ):
            raise ApiError(400, "'timeout' must be a positive number of seconds")
        timeout = float(timeout)
        if timeout > MAX_TIMEOUT:
            raise ApiError(400, "'timeout' exceeds max %g seconds" % MAX_TIMEOUT)

        env_extra = data.get("env")
        if env_extra is not None:
            if not isinstance(env_extra, dict):
                raise ApiError(400, "'env' must be an object of string values")
            if len(env_extra) > 100:
                raise ApiError(400, "'env' has too many entries")
            clean_env = {}
            for key, value in env_extra.items():
                if (
                    not isinstance(key, str)
                    or not key
                    or "=" in key
                    or "\x00" in key
                    or not isinstance(value, str)
                    or "\x00" in value
                ):
                    raise ApiError(
                        400,
                        "'env' keys must be non-empty strings and values must be strings (no NUL bytes)",
                    )
                clean_env[key] = value
            env_extra = clean_env

        return _run_command(cmd, cwd, timeout, env_extra)


class ExecHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        server = ExecHTTPServer((BIND, PORT), Handler)
    except OSError as exc:
        LOG.error("failed to bind %s:%s: %s", BIND, PORT, exc)
        return 1
    LOG.info(
        "%s %s listening on http://%s:%s (default_cwd=%s, max_timeout=%gs)",
        SERVICE,
        VERSION,
        BIND,
        PORT,
        DEFAULT_CWD,
        MAX_TIMEOUT,
    )
    if TOKEN:
        LOG.info("X-Exec-Token is required for POST /__exec")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

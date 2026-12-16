#!/usr/bin/env python3
"""Interactive terminal for workbuddy-exec (standalone test client).

Usage:
    python test_console.py --url "$LINK"
    WB_SHARE_URL="$LINK" python test_console.py

Inside the console type a shell command and press Enter.
Special commands start with ':' :
    :help                 show help
    :cd <dir>             set remote working directory (no arg -> reset)
    :timeout <seconds>    set remote timeout (no arg -> 120)
    :env KEY=VALUE        add an environment variable
    :env -KEY             remove an environment variable
    :env                  list environment variables
    :json                 toggle raw JSON output
    :clear                clear screen
    :put <local> [remote] upload a local file to the sandbox
    :get <remote> [local] download a sandbox file to the local machine
    :exit / :quit         leave the console

Requires only the Python 3 standard library.
"""

import argparse
import http.cookiejar
import json
import base64
import os
import shlex
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_TIMEOUT = 120.0
DEFAULT_CWD = "/workspace"
USER_AGENT = "wbexec/0.1"
CHUNK_SIZE = 6000  # raw bytes per chunk (8 KiB base64; fits Windows/MSYS argv limits)


class Session:
    def __init__(self, link, token=None):
        self.link = link
        self.token = token
        self.cwd = DEFAULT_CWD
        self.timeout = DEFAULT_TIMEOUT
        self.env = {}
        self.show_json = False
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.origin = self._origin(link)

    @staticmethod
    def _origin(url):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("share URL must start with http:// or https://")
        return "%s://%s" % (parts.scheme, parts.netloc)

    @staticmethod
    def _decode_body(raw):
        return raw.decode("utf-8", errors="replace").strip()

    def open_link(self):
        """Open the share link once to obtain the __wb_rsc cookie."""
        req = urllib.request.Request(
            self.link, headers={"User-Agent": USER_AGENT}, method="GET"
        )
        try:
            with self.opener.open(req, timeout=30) as resp:
                resp.read()
        except urllib.error.HTTPError as exc:
            body = self._decode_body(exc.read(4096))
            if not len(self.jar):
                raise RuntimeError(
                    "opening share link failed: HTTP %s %s"
                    % (exc.code, body[:300])
                )
        # Other exceptions propagate to the caller.

    def execute(self, command):
        payload = {"cmd": command, "timeout": self.timeout}
        if self.cwd:
            payload["cwd"] = self.cwd
        if self.env:
            payload["env"] = dict(self.env)

        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if self.token:
            headers["X-Exec-Token"] = self.token

        req = urllib.request.Request(
            self.origin + "/__exec", data=data, headers=headers, method="POST"
        )
        try:
            with self.opener.open(req, timeout=self.timeout + 15) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = self._decode_body(exc.read(8192))
            try:
                parsed = json.loads(body)
                message = parsed.get("error", body)
            except Exception:
                message = body[:500]
            raise RuntimeError("HTTP %s: %s" % (exc.code, message))
        return json.loads(raw)


def print_response(response, show_json):
    if show_json:
        print(json.dumps(response, ensure_ascii=False, indent=2))
        return
    if response.get("stdout"):
        sys.stdout.write(response["stdout"])
        if not response["stdout"].endswith("\n"):
            sys.stdout.write("\n")
    if response.get("stderr"):
        sys.stderr.write(response["stderr"])
        if not response["stderr"].endswith("\n"):
            sys.stderr.write("\n")
    truncated = response.get("truncated") or {}
    if truncated.get("stdout"):
        print("[console] stdout truncated", file=sys.stderr)
    if truncated.get("stderr"):
        print("[console] stderr truncated", file=sys.stderr)
    if response.get("timed_out"):
        print("[console] remote command timed out", file=sys.stderr)
    if not response.get("ok", True):
        print(
            "[console] exit_code=%s" % response.get("exit_code"),
            file=sys.stderr,
        )

def _require_ok(response, what):
    if not response.get("ok", False):
        detail = (response.get("stderr") or response.get("stdout") or "").strip()
        raise RuntimeError(
            "%s failed (exit_code=%s): %s"
            % (what, response.get("exit_code"), detail[:300])
        )
    return response.get("stdout", "")


def _split_paths(arg, maxsplit=1):
    # posix=False keeps Windows backslashes intact; strip surrounding quotes.
    parts = shlex.split(arg, posix=False) if arg else []
    parts = [p for p in parts if p != ""]
    if maxsplit is not None and len(parts) > maxsplit:
        parts = parts[:maxsplit] + [" ".join(parts[maxsplit:])]

    def clean(p):
        if len(p) >= 2 and p[0] == p[-1] and p[0] in ("'", '"'):
            return p[1:-1]
        return p

    return [clean(p) for p in parts]


def _upload_legacy(session, local, remote):
    with open(local, "rb") as f:
        data = f.read()
    if not data:
        _require_ok(
            session.execute(": > %s" % shlex.quote(remote)), "upload"
        )
        print("[console] uploaded 0 bytes ->", remote)
        return
    total = len(data)
    chunks = (total + CHUNK_SIZE - 1) // CHUNK_SIZE
    for index in range(chunks):
        chunk = data[index * CHUNK_SIZE : (index + 1) * CHUNK_SIZE]
        b64 = base64.b64encode(chunk).decode("ascii")
        op = ">" if index == 0 else ">>"
        cmd = "printf '%%s' '%s' | base64 -d %s %s" % (
            b64,
            op,
            shlex.quote(remote),
        )
        _require_ok(session.execute(cmd), "upload chunk %d/%d" % (index + 1, chunks))
        print(
            "[console] uploading %d/%d (%d%%)"
            % (index + 1, chunks, (index + 1) * 100 // chunks)
        )
    print("[console] uploaded %d bytes -> %s" % (total, remote))


def _download_legacy(session, remote, local):
    q = shlex.quote(remote)
    out = _require_ok(session.execute("wc -c < %s" % q), "stat")
    try:
        size = int(out.strip().split()[0])
    except (ValueError, IndexError):
        raise RuntimeError("cannot determine remote file size: %r" % out[:200])
    tmp = local + ".part"
    parent = os.path.dirname(os.path.abspath(local))
    if parent:
        os.makedirs(parent, exist_ok=True)
    chunks = (size + CHUNK_SIZE - 1) // CHUNK_SIZE
    with open(tmp, "wb") as f:
        for index in range(chunks):
            cmd = (
                "dd if=%s bs=%d skip=%d count=1 2>/dev/null | base64 | tr -d '\\n'"
                % (q, CHUNK_SIZE, index)
            )
            b64 = _require_ok(
                session.execute(cmd), "download chunk %d/%d" % (index + 1, chunks)
            )
            b64 = "".join(b64.split())
            try:
                chunk = base64.b64decode(b64, validate=True) if b64 else b""
            except Exception as exc:
                raise RuntimeError("invalid base64 in chunk %d: %s" % (index + 1, exc))
            f.write(chunk)
            print(
                "[console] downloading %d/%d (%d%%)"
                % (index + 1, chunks, (index + 1) * 100 // chunks)
            )
    os.replace(tmp, local)
    print("[console] downloaded %d bytes -> %s" % (size, local))


def _http_error_parts(exc):
    try:
        body = exc.read(8192).decode("utf-8", errors="replace")
    except Exception:
        body = ""
    try:
        message = json.loads(body).get("error", body)
    except Exception:
        message = body[:500]
    return body, message


def _is_missing_endpoint(exc, body):
    if exc.code != 404:
        return False
    try:
        return json.loads(body).get("error") == "not found"
    except Exception:
        return False


def _upload_native(session, local, remote):
    with open(local, "rb") as f:
        data = f.read()
    url = session.origin + "/__upload?path=" + urllib.parse.quote(remote, safe="")
    headers = {
        "Content-Type": "application/octet-stream",
        "User-Agent": USER_AGENT,
        "Content-Length": str(len(data)),
    }
    if session.token:
        headers["X-Exec-Token"] = session.token
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with session.opener.open(req, timeout=session.timeout + 15) as resp:
            json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body, message = _http_error_parts(exc)
        if _is_missing_endpoint(exc, body):
            return None  # caller falls back to legacy exec transfer
        raise RuntimeError("upload failed: HTTP %s: %s" % (exc.code, message))
    print("[console] uploaded %d bytes -> %s" % (len(data), remote))
    return True


def _download_native(session, remote, local):
    url = session.origin + "/__download?path=" + urllib.parse.quote(remote, safe="")
    headers = {"User-Agent": USER_AGENT}
    if session.token:
        headers["X-Exec-Token"] = session.token
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        resp = session.opener.open(req, timeout=session.timeout + 15)
    except urllib.error.HTTPError as exc:
        body, message = _http_error_parts(exc)
        if _is_missing_endpoint(exc, body):
            return None
        raise RuntimeError("download failed: HTTP %s: %s" % (exc.code, message))
    tmp = local + ".part"
    parent = os.path.dirname(os.path.abspath(local))
    if parent:
        os.makedirs(parent, exist_ok=True)
    total = 0
    try:
        with resp, open(tmp, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                total += len(chunk)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, local)
    print("[console] downloaded %d bytes -> %s" % (total, local))
    return True


def upload_file(session, local, remote):
    if _upload_native(session, local, remote):
        return
    return _upload_legacy(session, local, remote)


def download_file(session, remote, local):
    if _download_native(session, remote, local):
        return
    return _download_legacy(session, remote, local)



HELP = """\
Special commands:
  :help                 show this help
  :cd <dir>             set remote working directory (no arg -> /workspace)
  :timeout <seconds>    set remote timeout (no arg -> 120)
  :env KEY=VALUE        set an environment variable
  :env -KEY             remove an environment variable
  :env                  list environment variables
  :json                 toggle raw JSON output
  :clear                clear screen
  :put <local> [remote] upload a local file to the sandbox
  :get <remote> [local] download a sandbox file to the local machine
  :exit / :quit         leave the console

Anything else is sent to the sandbox and run with `bash -lc`.
"""


def handle_special(session, line):
    """Handle a ':command'. Return True to keep running, False to exit."""
    parts = line.strip().split(None, 1)
    name = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if name in (":exit", ":quit"):
        return False
    if name in (":help", ":h", ":?"):
        print(HELP)
        return True
    if name == ":clear":
        os.system("cls" if os.name == "nt" else "clear")
        return True
    if name == ":json":
        session.show_json = not session.show_json
        print("[console] json output =", session.show_json)
        return True
    if name == ":cd":
        session.cwd = arg or DEFAULT_CWD
        print("[console] cwd =", session.cwd)
        return True
    if name == ":timeout":
        if not arg:
            session.timeout = DEFAULT_TIMEOUT
        else:
            try:
                value = float(arg)
            except ValueError:
                print("[console] invalid timeout:", arg, file=sys.stderr)
                return True
            if value <= 0:
                print("[console] timeout must be positive", file=sys.stderr)
                return True
            session.timeout = value
        print("[console] timeout = %ss" % session.timeout)
        return True
    if name == ":put":
        paths = _split_paths(arg, 1)
        if not paths:
            print("[console] usage: :put <local> [remote]", file=sys.stderr)
            return True
        local = paths[0]
        remote = paths[1] if len(paths) > 1 else os.path.basename(local)
        if remote.endswith("/"):
            remote = remote + os.path.basename(local)
        try:
            upload_file(session, local, remote)
        except Exception as exc:
            print("[console] upload error:", exc, file=sys.stderr)
        return True
    if name == ":get":
        paths = _split_paths(arg, 1)
        if not paths:
            print("[console] usage: :get <remote> [local]", file=sys.stderr)
            return True
        remote = paths[0]
        local = paths[1] if len(paths) > 1 else os.path.basename(remote)
        if local.endswith("/") or os.path.isdir(local):
            local = os.path.join(local, os.path.basename(remote))
        try:
            download_file(session, remote, local)
        except Exception as exc:
            print("[console] download error:", exc, file=sys.stderr)
        return True
    if name == ":env":
        if not arg:
            if session.env:
                for key, value in session.env.items():
                    print("%s=%s" % (key, value))
            else:
                print("[console] no environment variables set")
            return True
        if arg.startswith("-"):
            key = arg[1:].strip()
            if key in session.env:
                del session.env[key]
                print("[console] removed", key)
            else:
                print("[console] not set:", key)
            return True
        if "=" not in arg:
            print("[console] usage: :env KEY=VALUE", file=sys.stderr)
            return True
        key, value = arg.split("=", 1)
        key = key.strip()
        if not key:
            print("[console] key must not be empty", file=sys.stderr)
            return True
        session.env[key] = value
        print("[console] %s=%s" % (key, value))
        return True

    print("[console] unknown command:", name, "(try :help)", file=sys.stderr)
    return True


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="Interactive terminal for workbuddy-exec."
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("WB_SHARE_URL"),
        help="WorkBuddy share link (default: $WB_SHARE_URL)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("WB_EXEC_TOKEN"),
        help="optional X-Exec-Token (default: $WB_EXEC_TOKEN)",
    )
    parser.add_argument("--cwd", default=DEFAULT_CWD, help="initial remote cwd")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="initial remote timeout in seconds (default: 120)",
    )
    args = parser.parse_args(argv)

    if not args.url:
        parser.error("--url or WB_SHARE_URL is required")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    try:
        session = Session(args.url, token=args.token)
    except ValueError as exc:
        print("console: %s" % exc, file=sys.stderr)
        return 2
    session.cwd = args.cwd or DEFAULT_CWD
    session.timeout = args.timeout

    print("workbuddy-exec console — connecting to", session.origin)
    try:
        session.open_link()
    except Exception as exc:
        print("console: failed to open share link: %s" % exc, file=sys.stderr)
        return 1
    print("connected. type :help for special commands, :exit to quit.")

    while True:
        prompt = "wbexec:%s> " % session.cwd
        try:
            line = input(prompt)
        except EOFError:
            print()
            break
        except KeyboardInterrupt:
            print("^C")
            continue

        line = line.strip()
        if not line:
            continue
        if line.startswith(":"):
            try:
                if not handle_special(session, line):
                    break
            except Exception as exc:
                print("[console] error:", exc, file=sys.stderr)
            continue

        try:
            response = session.execute(line)
        except KeyboardInterrupt:
            print("\n[console] interrupted (request may still be running)", file=sys.stderr)
            continue
        except Exception as exc:
            print("[console] error:", exc, file=sys.stderr)
            continue

        if not isinstance(response, dict):
            print("[console] unexpected response", file=sys.stderr)
            continue
        print_response(response, session.show_json)

    print("bye.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

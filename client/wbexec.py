#!/usr/bin/env python3
"""Run a shell command in a WorkBuddy sandbox using only its share link.

Usage:
    python wbexec.py --url "$LINK" -- "uname -a && ls -la /workspace"
    python wbexec.py --url "$LINK" --cwd /workspace --timeout 60 --json -- "ls -la"

The share link is opened once to obtain the WorkBuddy gateway cookie
(__wb_rsc), then a JSON request is POSTed to /__exec on the same host.
"""

import argparse
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_TIMEOUT = 120.0


def _origin(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("share URL must start with http:// or https://")
    return "%s://%s" % (parts.scheme, parts.netloc)


def _decode_body(raw):
    return raw.decode("utf-8", errors="replace").strip()


def _post_json(opener, url, payload, timeout, token=None):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "wbexec/0.1",
    }
    if token:
        headers["X-Exec-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="Execute a shell command in a WorkBuddy sandbox via its share link."
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("WB_SHARE_URL"),
        help="WorkBuddy share link (default: $WB_SHARE_URL)",
    )
    parser.add_argument("--cwd", default=None, help="remote working directory")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="remote command timeout in seconds (default: 120)",
    )
    parser.add_argument(
        "--env",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="extra remote environment variable (repeatable)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("WB_EXEC_TOKEN"),
        help="optional X-Exec-Token (default: $WB_EXEC_TOKEN)",
    )
    parser.add_argument("--json", action="store_true", help="print raw JSON response")
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help='shell command string, e.g. -- "ls -la /workspace"',
    )
    args = parser.parse_args(argv)

    if not args.url:
        parser.error("--url or WB_SHARE_URL is required")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    cmd_args = args.command
    if cmd_args and cmd_args[0] == "--":
        cmd_args = cmd_args[1:]
    command = " ".join(cmd_args).strip()
    if not command:
        parser.error("a command is required after --")

    env_extra = {}
    for item in args.env:
        if "=" not in item:
            parser.error("--env must be KEY=VALUE")
        key, value = item.split("=", 1)
        if not key:
            parser.error("--env key must not be empty")
        env_extra[key] = value

    try:
        origin = _origin(args.url)
    except ValueError as exc:
        print("wbexec: %s" % exc, file=sys.stderr)
        return 2

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    base_headers = {"User-Agent": "wbexec/0.1"}

    # First request: the WorkBuddy gateway validates ?sharecode=... and sets
    # the __wb_rsc cookie. Even a 4xx from the app is fine if the cookie exists.
    try:
        req = urllib.request.Request(args.url, headers=base_headers, method="GET")
        with opener.open(req, timeout=30) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        body = _decode_body(exc.read(4096))
        if not len(jar):
            print(
                "wbexec: opening share link failed: HTTP %s %s" % (exc.code, body[:300]),
                file=sys.stderr,
            )
            return 1
    except Exception as exc:
        print("wbexec: opening share link failed: %s" % exc, file=sys.stderr)
        return 1

    payload = {"cmd": command, "timeout": args.timeout}
    if args.cwd:
        payload["cwd"] = args.cwd
    if env_extra:
        payload["env"] = env_extra

    try:
        response = _post_json(
            opener,
            origin + "/__exec",
            payload,
            timeout=args.timeout + 15,
            token=args.token,
        )
    except urllib.error.HTTPError as exc:
        body = _decode_body(exc.read(8192))
        try:
            parsed = json.loads(body)
            message = parsed.get("error", body)
        except Exception:
            message = body[:500]
        print("wbexec: HTTP %s: %s" % (exc.code, message), file=sys.stderr)
        return 1
    except Exception as exc:
        print("wbexec: request failed: %s" % exc, file=sys.stderr)
        return 1

    if not isinstance(response, dict):
        print("wbexec: unexpected response", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(response, ensure_ascii=False, indent=2))
    else:
        if response.get("stdout"):
            sys.stdout.write(response["stdout"])
        if response.get("stderr"):
            sys.stderr.write(response["stderr"])
        truncated = response.get("truncated") or {}
        if truncated.get("stdout"):
            print("\n[wbexec] stdout truncated", file=sys.stderr)
        if truncated.get("stderr"):
            print("\n[wbexec] stderr truncated", file=sys.stderr)
        if response.get("timed_out"):
            print(
                "\n[wbexec] remote command timed out after %ss" % args.timeout,
                file=sys.stderr,
            )

    exit_code = response.get("exit_code", 1)
    if not isinstance(exit_code, int):
        return 1
    if exit_code < 0:
        exit_code = 128 + abs(exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())

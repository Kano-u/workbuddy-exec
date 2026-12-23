#!/usr/bin/env python3
"""Refresh WeRead web login token (wr_skey via /web/login/renewal) in the cloud sandbox.

Run inside /workspace/we-mp-rss:
    venv/bin/python scripts/refresh_weread_token.py

Reads weread_data.accounts[].cookie from data/wx.lic, calls WeRead renewal,
verifies the new cookie against real WeRead APIs, and writes it back atomically
(backup at data/wx.lic.bak). Exit code 0 + "REFRESH_OK" on success.
"""
import os
import sys
import shutil
import tempfile

import yaml

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)
LIC_PATH = os.path.join(APP_DIR, "data", "wx.lic")


def _cookie_dict(cookie_str):
    out = {}
    for item in (cookie_str or "").split(";"):
        item = item.strip()
        if "=" in item:
            k, v = item.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def main():
    from driver.weread_qr import WereadQRLogin

    with open(LIC_PATH, "r", encoding="utf-8") as f:
        doc = yaml.safe_load(f) or {}
    wd = doc.get("weread_data") or {}
    accounts = wd.get("accounts") or []
    if not accounts:
        print("REFRESH_FAILED: no weread_data.accounts in wx.lic")
        return 1

    qr = WereadQRLogin()
    updated_any = False
    for idx, acc in enumerate(accounts):
        cookie = (acc.get("cookie") or "").strip()
        vid = str(acc.get("vid") or "")
        if not cookie:
            print(f"[{idx}] skip: empty cookie")
            continue
        old = _cookie_dict(cookie)
        renewed = qr._renew_cookie(old)
        if not renewed:
            print(f"[{idx}] vid={vid} renewal failed")
            continue
        ok = qr._verify_cookies(renewed, vid)
        print(f"[{idx}] vid={vid} renewed={bool(renewed)} verify={ok}")
        if not ok:
            continue
        new_cookie = "; ".join(f"{k}={v}" for k, v in renewed.items())
        acc["cookie"] = new_cookie
        if renewed.get("wr_vid"):
            acc["vid"] = str(renewed["wr_vid"])
        updated_any = True

    if not updated_any:
        print("REFRESH_FAILED: no WeRead account could be renewed/verified")
        return 1

    shutil.copy2(LIC_PATH, LIC_PATH + ".bak")
    fd, tmp = tempfile.mkstemp(prefix="wx.lic.", dir=os.path.dirname(LIC_PATH))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False)
        os.replace(tmp, LIC_PATH)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

    print(f"REFRESH_OK: updated {sum(1 for a in accounts if a.get('cookie'))} account(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

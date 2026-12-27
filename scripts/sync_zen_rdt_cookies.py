#!/usr/bin/env python3
"""Sync Reddit cookies from Zen Browser into rdt-cli's credential.json.

``browser-cookie3`` only scans standard Firefox/Chrome directories and misses
Zen Browser profiles (``~/.zen/`` and ``~/.config/zen/``). This script copies
the newest Zen ``cookies.sqlite`` that contains a Reddit session cookie into
a temp file, extracts ``*.reddit.com`` cookies safely (never printing values),
and writes ``~/.config/rdt-cli/credential.json`` with ``0600`` permissions.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path


def find_zen_cookie_dbs() -> list[Path]:
    home = Path.home()
    roots = [
        home / ".zen",
        home / ".config" / "zen",
        home / ".var" / "app" / "io.github.zen_browser.zen" / ".zen",
    ]
    found: list[Path] = []
    for root in roots:
        if root.exists():
            found.extend(root.rglob("cookies.sqlite"))
    return found


def sync() -> int:
    candidates = find_zen_cookie_dbs()
    best: tuple[float, dict[str, str], Path] | None = None

    for src in candidates:
        tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        tmp.close()
        try:
            shutil.copy2(src, tmp.name)
            conn = sqlite3.connect(tmp.name)
            rows = conn.execute(
                "SELECT name, value FROM moz_cookies WHERE host LIKE '%reddit.com' ORDER BY lastAccessed ASC"
            ).fetchall()
            conn.close()
            cookies = {name: val for name, val in rows if val}
            has_session = "reddit_session" in cookies or "token_v2" in cookies
            mtime = src.stat().st_mtime
            if has_session and (best is None or mtime > best[0]):
                best = (mtime, cookies, src)
            elif best is None and cookies:
                best = (mtime, cookies, src)
        finally:
            os.unlink(tmp.name)

    if not best:
        print("No Reddit cookies found in any Zen Browser profile.")
        return 1

    _, cookies, src = best
    cfg = Path.home() / ".config" / "rdt-cli"
    cfg.mkdir(parents=True, exist_ok=True)
    cred_file = cfg / "credential.json"
    payload = {
        "cookies": cookies,
        "source": "zen-browser",
        "username": None,
        "modhash": None,
        "saved_at": time.time(),
        "last_verified_at": None,
    }
    cred_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.chmod(cred_file, 0o600)
    print(f"Synced {len(cookies)} Reddit cookies from {src.parent.name} -> {cred_file} (0600)")
    return 0


if __name__ == "__main__":
    raise SystemExit(sync())

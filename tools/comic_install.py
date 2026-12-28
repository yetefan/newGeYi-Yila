"""Install a verified comic/card release offline. No service control or live restore."""

import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time
import zipfile


def sha(content):
    return hashlib.sha256(content).hexdigest()


def check_idle(state):
    """Secondary guard only. The operator must stop the host and all other writers."""
    for folder in (state, state / "daily_reports", state / "cards", state / "comics"):
        if not folder.is_dir():
            continue
        if folder.resolve() != folder:
            raise ValueError("unexpected data redirection")
        if os.name != "nt":
            if any(folder.glob("*-shm")):
                raise ValueError("check writers before offline upgrade")
            continue
        for path in folder.iterdir():
            if path.name.lower().endswith((".sqlite3", ".db", ".sqlite", "-shm", "-wal", "-journal")):
                if path.resolve(strict=True) != path:
                    raise ValueError("unexpected database redirection")
                check_closed_windows(path)


def check_closed_windows(path):
    # A read-only SQLite connection can leave -wal and -shm files after close.
    # Require exclusive read access to existing files. Never delete or truncate them.
    import ctypes
    from ctypes import wintypes as w

    win = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = win.CreateFileW
    open_file.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    open_file.restype = w.HANDLE
    win.CloseHandle.argtypes = [w.HANDLE]
    win.CloseHandle.restype = w.BOOL
    handle = open_file(str(path), 0x80000000, 0, None, 3, 0x80, None)
    if handle == w.HANDLE(-1).value:
        raise ValueError("check writers before offline upgrade") from ctypes.WinError(ctypes.get_last_error())
    if not win.CloseHandle(handle):
        raise ctypes.WinError(ctypes.get_last_error())


def validate(host, package, expected):
    host = Path(host).resolve(strict=True)
    app = host / "plugin/app/newGeYi"
    state = host / "plugin/data/newGeYi"
    if any(not p.is_dir() or p.resolve() != p for p in (app, state)):
        raise ValueError("host layout")
    if sha(package.read_bytes()) != expected:
        raise ValueError("release digest")
    files = {}
    with zipfile.ZipFile(package) as z:
        manifest = json.loads(z.read("manifest.json"))
        if not manifest or len(set(z.namelist())) != len(z.namelist()) or set(z.namelist()) != {"manifest.json", "comic_install.py"} | {
            "newGeYi/" + name for name in manifest
        }:
            raise ValueError("unexpected inventory")
        allowed_assets = {
            "cards/ui.js", "cards/assets/menu-collection.png",
            "cards/assets/menu-duel.png", "cards/assets/discovery-words.json",
        }
        for name, meta in manifest.items():
            dest = app / name
            if (
                not dest.resolve().is_relative_to(app)
                or dest.resolve() != dest
                or ":" in name
                or (dest.suffix not in {".py", ".txt", ".html"} and name not in allowed_assets)
                or dest.relative_to(app).as_posix() != name
                or "\\" in name
            ):
                raise ValueError("target")
            before = sha(dest.read_bytes()) if dest.exists() else None
            raw = z.read("newGeYi/" + name)
            if before != meta["before"] or sha(raw) != meta["after"]:
                raise ValueError("version mismatch: " + name)
            if name.endswith(".py"):
                compile(raw, name, "exec")
            elif name.endswith(".json"):
                json.loads(raw)
            elif name.endswith(".png") and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("menu image")
            files[name] = raw
    fp = state / "instance.json"
    if fp.is_file():
        cfg = json.loads(fp.read_text("utf-8-sig"))
        if cfg["id"] != "yila" or ("features" in cfg and "comics" not in cfg["features"]):
            raise ValueError("check instance feature list")
    if not (state / "geyi.sqlite3").is_file():
        raise ValueError("missing instance database")
    path = state / "daily_reports/daily_reports.sqlite3"
    if path.exists():
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            if db.execute("pragma user_version").fetchone()[0] > 2:
                raise ValueError("newer daily schema")
            if db.execute(
                "SELECT COUNT(*) FROM reports WHERE state IN ('sending','processing','generated')"
            ).fetchone()[0]:
                raise ValueError("pending daily deliveries")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pending_rewards'").fetchone():
                if db.execute("SELECT 1 FROM pending_rewards LIMIT 1").fetchone():
                    raise ValueError("pending daily rewards")
        finally:
            db.close()
    return app, state, files


def rename_offline(src, dst):
    """Wait briefly for transient Windows handles. Never replace an existing target."""
    for attempt in range(21):
        if os.path.lexists(dst):
            raise FileExistsError(dst)
        try:
            src.rename(dst)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 20:
                raise
            time.sleep(0.5)


def switch_offline(app, ready, original):
    rename_offline(app, original)
    try:
        rename_offline(ready, app)
    except BaseException:
        rename_offline(original, app)
        raise


def install(host, package, expected, offline=False):
    app, state, files = validate(host, package, expected)
    if not offline:
        return "preflight OK"
    check_idle(state)
    spec = importlib.util.spec_from_file_location("offline_snapshots", app / "storage/snapshots.py")
    snapshots = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(snapshots)
    data = snapshots.create(state, "yila", automatic=False)
    manifest = json.loads((data / "manifest.json").read_text("utf8"))
    for name in snapshots.DATABASES:
        if not (state / name).is_file():
            continue
        if name not in manifest["versions"] or snapshots.digest(data / name) != manifest["files"][name]:
            raise ValueError("incomplete database backup")
        with closing(sqlite3.connect((data / name).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("pragma integrity_check").fetchall() != [("ok",)]:
                raise ValueError("backup integrity")
    recovery = (
        data.parent.parent.parent
        / "comic-maintenance"
        / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + str(time.time_ns()))
    )
    recovery.mkdir(parents=True, exist_ok=False)
    (recovery / "snapshot.txt").write_text(str(data), "utf8")
    for file in app.rglob("*"):
        if file.is_symlink() or file.resolve() != file:
            raise ValueError("unexpected redirection")
    stage = recovery / "candidate"
    shutil.copytree(
        app, stage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache")
    )
    for name, raw in files.items():
        dest = stage / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        if sha(dest.read_bytes()) != sha(raw):
            raise OSError("staging verification")
    # Verify the completed candidate can move before taking the live name away.
    ready = recovery / "ready"
    rename_offline(stage, ready)
    check_idle(state)
    switch_offline(app, ready, recovery / "original")
    return "installed offline. recovery: " + str(recovery)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("host", type=Path)
    parser.add_argument("package", type=Path)
    parser.add_argument("sha256")
    parser.add_argument(
        "--offline", action="store_true", help="Only after stopping inbound traffic and all instance writers"
    )
    args = parser.parse_args()
    print(install(args.host, args.package, args.sha256, args.offline))

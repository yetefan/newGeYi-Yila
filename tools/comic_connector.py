"""Windows per-user connector. Requires an independently approved, pinned forwarding account."""

import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "YilaComicConnector"
CONFIG = HOME / "connection.json"
STATE = HOME / "state.json"
STOP = HOME / "stop"
HIDE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NAME = "YilaComicTunnel"


def health():
    try:
        with build_opener(ProxyHandler({})).open("http://127.0.0.1:8188/system_stats", timeout=4) as response:
            return bool(json.load(response).get("devices"))
    except Exception:
        return False


def options(cfg):
    identity = Path(cfg["identity"]).resolve(strict=True)
    known = Path(cfg["known"]).resolve(strict=True)
    host, user = cfg["host"], cfg["user"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host) or not re.fullmatch(
        r"[a-zA-Z0-9_][a-zA-Z0-9_-]*", user
    ):
        raise ValueError("invalid endpoint")
    if not 1024 <= int(cfg["port"]) <= 65535:
        raise ValueError("invalid port")
    if not any(row.startswith(host + " ssh-ed25519 ") for row in known.read_text("ascii").splitlines()):
        raise ValueError("host not pinned")
    return [
        "ssh.exe",
        "-F",
        "NUL",
        "-N",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "GlobalKnownHostsFile=NUL",
        "-o",
        "HostKeyAlgorithms=ssh-ed25519",
        "-o",
        "UserKnownHostsFile=" + known.as_posix(),
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ConnectTimeout=12",
        "-o",
        "ServerAliveInterval=30",
        "-o",
        "ServerAliveCountMax=3",
        "-i",
        str(identity),
        "-R",
        "127.0.0.1:" + str(int(cfg["port"])) + ":127.0.0.1:8188",
        user + "@" + host,
    ]


def read_state():
    try:
        status = json.loads(STATE.read_text("utf8"))
        if time.time() - status["time"] < 30:
            return status
    except (OSError, ValueError, KeyError):
        pass
    return {"ssh": "offline"}


def publish(state, local):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(time=time.time(), ssh=state, comfy=local)), "utf8")
    tmp.replace(STATE)


def wait(seconds):
    for _ in range(seconds):
        if STOP.exists():
            return
        time.sleep(1)


def run(args):
    import msvcrt

    delay = 5
    with (HOME / "connector.lock").open("ab") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        try:
            while not STOP.exists():
                local = health()
                if not local:
                    publish("waiting for ComfyUI", False)
                    wait(10)
                    continue
                publish("connecting", True)
                with subprocess.Popen(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    creationflags=HIDE,
                ) as process:
                    try:
                        while process.poll() is None and not STOP.exists():
                            wait(10)
                            if process.poll() is None:
                                local = health()
                                publish("running (remote check required)", local)
                                delay = 5
                        if STOP.exists():
                            return
                        err = process.stderr.read().lower()
                        if any(
                            v in err
                            for v in (
                                b"permission denied",
                                b"host key verification failed",
                                b"remote port forwarding failed",
                                b"identification has changed",
                            )
                        ):
                            publish("blocked", local)
                            return
                    finally:
                        if process.poll() is None:
                            process.terminate()
                            process.wait(10)
                publish("reconnecting", local)
                wait(delay)
                delay = min(20, delay * 2)
        finally:
            if STOP.exists():
                publish("stopped", health())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["configure", "status", "install", "uninstall", "start", "stop", "run", "check"]
    )
    parser.add_argument("--host")
    parser.add_argument("--user")
    parser.add_argument("--known")
    parser.add_argument("--identity")
    parser.add_argument("--port", type=int, default=18188)
    a = parser.parse_args()
    HOME.mkdir(parents=True, exist_ok=True)
    if a.action == "status":
        print(json.dumps(read_state() | dict(comfy=health(), configured=CONFIG.exists())))
        return
    if a.action == "configure":
        cfg = dict(
            host=a.host,
            user=a.user,
            identity=str(Path(a.identity).resolve()),
            known=str(Path(a.known).resolve()),
            port=a.port,
        )
        options(cfg)
        CONFIG.write_text(json.dumps(cfg), "utf8")
        return
    if a.action in ("stop", "uninstall"):
        STOP.touch()
        if a.action == "stop":
            return
    else:
        if not CONFIG.exists():
            raise SystemExit("Configure a forwarding-only account first.")
        args = options(json.loads(CONFIG.read_text("utf8")))
    command = [str(Path(sys.executable).with_name("pythonw.exe")), str(Path(__file__).resolve()), "run"]
    if a.action in ("install", "uninstall"):
        import winreg

        with winreg.CreateKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
        ) as key:
            if a.action == "install":
                STOP.unlink(missing_ok=True)
                winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(command))
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(key, NAME)
    elif a.action == "start":
        STOP.unlink(missing_ok=True)
        subprocess.Popen(command, creationflags=HIDE)
    elif a.action == "run":
        run(args)
    elif a.action == "check":
        print("Local ComfyUI", health())
        with subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=HIDE,
        ) as process:
            try:
                process.wait(timeout=20)
                raise SystemExit("SSH forwarding unavailable")
            except subprocess.TimeoutExpired:
                print("Session running. Verify /system_stats from the server.")
            finally:
                if process.poll() is None:
                    process.terminate()


if __name__ == "__main__":
    main()

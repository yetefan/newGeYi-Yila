import os
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import requests

from .drawing import Comfy, DEFAULT, n_body, unpack, save_image, shape


def retry_wait(value, attempt):
    try:
        delay = float(value)
    except (ValueError, TypeError):
        try:
            delay = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, AttributeError):
            delay = 2 ** (attempt + 1)
    if delay > 180:
        raise TimeoutError("retry window")
    return max(0, delay)


class Backend:
    def __init__(self, db, notify):
        self.db = db
        self.notify = notify

    def alert(self, text):
        try:
            if not self.notify(text):
                self.db.fault(0, "N notice unavailable")
        except Exception:
            self.db.fault(0, "N notice failed")

    def key(self):
        path = self.db.home / "n.private"
        if os.getenv("GEYI_COMIC_N_KEY"):
            return os.environ["GEYI_COMIC_N_KEY"].strip()
        if path.is_file():
            from .private import decrypt

            return decrypt(path.read_bytes())
        return ""

    def n(self, cfg, dest, seed, prompt, negative, size, *, tries=3, test=False):
        if cfg["n_url"] != DEFAULT["n_url"]:
            raise ValueError("endpoint not approved")
        if self.db.config().get("n_paused") and not test:
            raise RuntimeError("N paused")
        secret = self.key()
        if not secret:
            raise RuntimeError("N not configured")
        payload = n_body(cfg, seed, prompt, negative, size)
        for attempt in range(tries):
            ident, alert, count = self.db.begin_n(self.db.config()["threshold"])
            code = "network"
            cost = None
            retry = False
            wait = 0
            try:
                r = requests.post(
                    cfg["n_url"],
                    json=payload,
                    timeout=(10, 200),
                    allow_redirects=False,
                    headers={"Authorization": "Bearer " + secret},
                )
                code = str(r.status_code)
                raw = r.headers.get("X-Request-Cost", "")
                if raw.replace(".", "", 1).isdigit() and len(raw) < 24:
                    cost = raw
                if r.status_code == 200:
                    checksum = save_image(unpack(r), dest)
                    code = "ok"
                    if test:
                        self.db.set(n_paused=False)
                    return checksum
                if r.status_code in (401, 402, 403) or any(
                    t in r.content[:1500].lower()
                    for t in ("余额不足".encode(), b"insufficient balance", b"insufficient credits")
                ):
                    self.db.set(n_paused=True)
                    self.alert("漫画社备用绘图已暂停，请核对鉴权与余额。")
                elif r.status_code == 429 or r.status_code >= 500:
                    retry = True
                    wait = retry_wait(r.headers.get("Retry-After"), attempt)
            finally:
                self.db.end_n(ident, code, cost)
                if alert:
                    self.alert(f"漫画社本期备用绘图已请求 {count} 次，仍会继续使用。")
            if not retry or attempt + 1 == tries:
                raise RuntimeError("N " + code)
            time.sleep(wait)

    def draw(self, j, cfg, dest, frame, ratio, people, repair=None, seed=None):
        seed = seed or random.SystemRandom().randint(1, 4294967294)
        size = shape(ratio, cfg["pixels"])
        start = time.monotonic()
        tags = ", ".join(x[0] for x in people)
        for attempt in range(2):
            try:
                digest = Comfy(cfg).render(
                    dest, seed, frame["c"] + ", " + tags, frame["negative"], size, people, repair
                )
                backend = "C"
                break
            except Exception as exc:
                self.db.fault(j, "C " + type(exc).__name__)
                if not attempt:
                    if isinstance(exc, RuntimeError):
                        try:
                            # Only release idle allocations after an execution failure.
                            c = Comfy(cfg)
                            queue = c.request("queue").json()
                            if not queue["queue_running"] and not queue["queue_pending"]:
                                c.request("free", json={"unload_models": True, "free_memory": True})
                        except Exception:
                            pass
                    time.sleep(2)
        else:
            digest = self.n(cfg, dest, seed, frame["n"] + ", " + tags, frame["negative"], size)
            backend = "N"
        return seed, backend, digest, round(time.monotonic() - start, 2)

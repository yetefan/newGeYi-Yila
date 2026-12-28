"""A single worker yields at panel boundaries. Resumption keys are (book, panel, attempt)."""

import hashlib
import json
import re
import random
import shutil
import threading
import time
from .director import Director, actor_checks, match_solo_traits, yila_profile
from .backend import Backend
from .ledger import Ledger, dump
from .layout import render


def panels(plan):
    return [f for p in plan["pages"] for f in p["panels"]] + [plan["cover"]]


def current_review(row, cfg, characters=()):
    if not row.get("review") or row.get("backend") == "actor_pending":
        return {}
    result = json.loads(row["review"])
    # A resumed pre-upgrade frame only has prose in hint. Review the image before
    # spending its next authorized revision, never use that prose as conditioning.
    if result["result"] in ("local", "redraw"):
        has_edit = result.get("actor_checks") or (result.get("positive") and result.get("negative"))
        legacy_group = len(characters) > 1 and not result.get("checked_cast") and not result.get("actor_checks")
        if (not has_edit or legacy_group) and row["version"] < cfg.get("rework", {}).get(row["pid"], cfg["refine"]):
            return {}
    return result


BASE_PANEL_SECONDS = 60
ESTIMATED_PANEL_SECONDS = round(BASE_PANEL_SECONDS * 1.5)
MAX_SEED = 2**32 - 2


def eta(count):
    minutes, seconds = divmod(max(0, count) * ESTIMATED_PANEL_SECONDS, 60)
    if not minutes:
        return f"{seconds} 秒"
    return f"{minutes} 分钟" + (f" {seconds} 秒" if seconds else "")


class ReviewExhausted(ValueError):
    def __init__(self, pid, limit):
        super().__init__("review exhausted")
        subject = f"第 {pid} 格" if pid.isdigit() else "封面" if pid == "cover" else "人物参考图"
        self.notice = f"{subject}审稿未通过，已用完 {limit} 次修订机会。已通过的分镜保留，可由管理员继续返工。"


class Production:
    def __init__(self, runtime, root):
        self.r = runtime
        self.db = Ledger(root)
        self.director = Director(runtime)
        self.backend = Backend(self.db, runtime._notify_owner)
        self.halt = threading.Event()
        self.lock = threading.Lock()
        self.threads = []

    def start(self):
        if self.threads:
            return
        with self.db.tx() as c:
            c.execute("UPDATE jobs SET status='uncertain' WHERE status='sending'")
            c.execute(
                "UPDATE jobs SET status='failed',charged=0,error='素材写入中断' WHERE status='preparing'"
            )
            c.execute("UPDATE jobs SET status='queued' WHERE status IN ('planning','drawing')")
        for target in (self.work, self.schedule, self.deliver):
            thread = threading.Thread(
                target=self.loop, args=(target,), name="comic-" + target.__name__, daemon=True
            )
            self.threads.append(thread)
            thread.start()

    def loop(self, fn):
        while not self.halt.is_set():
            try:
                delay = fn()
            except Exception as exc:
                delay = 10
                self.db.fault(0, fn.__name__ + " " + type(exc).__name__)
            self.halt.wait(delay or 0.1)

    def advance(self, i, state, **values):
        with self.db.tx() as c:
            old = c.execute("SELECT status FROM jobs WHERE id=?", (i,)).fetchone()[0]
            if old in ("cancelled", "deleted"):
                return False
            if old != "paused":
                values["status"] = state
            if values:
                c.execute(
                    "UPDATE jobs SET " + ",".join(k + "=?" for k in values) + " WHERE id=?",
                    (*values.values(), i),
                )
            return old != "paused"

    def work(self):
        j = self.db.one("""SELECT * FROM jobs WHERE status IN ('queued','planning','drawing')
          ORDER BY priority DESC,id LIMIT 1""")
        if not j:
            return 2
        i = j["id"]
        try:
            with self.lock:
                self.step(j)
        except Exception as exc:
            if self.db.get(i)["status"] in ("cancelled", "paused", "deleted"):
                return
            self.db.fault(i, "production " + type(exc).__name__)
            self.db.update(i, status="failed", charged=0, error=type(exc).__name__)
            self.cleanup(i)
            if j["kind"] != "每日":
                self.tell(
                    j,
                    (exc.notice if isinstance(exc, ReviewExhausted) else "漫画制作失败。")
                    + ("本次投稿次数已返还。" if j["charged"] else "未扣除次数。"),
                )
            else:
                self.db.fault(i, "daily fallback")

    def cleanup(self, i):
        folder = self.db.folder(i)
        for f in folder.glob("input-*.png"):
            f.unlink(missing_ok=True)
        for f in folder.glob("*.part-*"):
            f.unlink(missing_ok=True)

    def prepare(self, j, cfg):
        i = j["id"]
        folder = self.db.folder(i)
        src = json.loads(j["source"])
        original = self.db.get(j["parent"]) if j["parent"] else {}
        prior = json.loads(original["plan"]) if original else {}
        if j["parent"] and not prior:
            raise ValueError("missing parent")
        if j["redraw"]:
            plan = prior
            require_ids = {f["id"] for f in panels(plan)}
            if j["redraw"] not in require_ids:
                raise ValueError("panel")
            for pid in require_ids - {j["redraw"]}:
                prev = self.latest(j["parent"], pid)
                target = self.path(i, pid, 0)
                if not target.exists():
                    shutil.copyfile(self.path(j["parent"], pid, prev["version"]), target)
                with self.db.tx() as c:
                    c.execute(
                        "INSERT OR IGNORE INTO frames VALUES(?,?,?,?,?,?,?,0)",
                        (i, pid, prev["seed"], prev["backend"], prev["checksum"], 0, prev["review"]),
                    )
            return plan
        accounts = src.pop("accounts", {})
        if prior:
            # The same alias must not silently switch accounts between episodes.
            inherited = prior.get("accounts", {})
            replacements = {}
            for key, uid in accounts.items():
                target = next((k for k, v in inherited.items() if v == uid), None)
                if not target:
                    target = key if key not in inherited else "N" + str(len(inherited) + 1)
                    inherited[target] = uid
                replacements[key] = target
            src["records"] = [
                replacements.get(line.partition(" ")[0], line.partition(" ")[0])
                + " "
                + line.partition(" ")[2]
                for line in src.get("records", [])
            ]
            src["requester"] = replacements.get("A", "")
            accounts = inherited
        known = {k: self.db.profile(uid) for k, uid in accounts.items()}
        prior = {k: v for k, v in prior.items() if k in ("title", "cast", "continuity", "pages")}
        role = self.r.load_role_prompt() if hasattr(self.r, "load_role_prompt") else ""
        identity = yila_profile(role)
        known["Y"] = {"detail": identity}
        if "Y" in prior.get("cast", {}):
            prior["cast"]["Y"] = identity
        src["角色约束"] = "伊菈代号 Y，沿用提供的 Y 档案。"
        src.setdefault("requester", "A" if "A" in accounts else "")
        plan = self.director.plan(j, cfg, src, known, prior, sorted(folder.glob("input-*.png")))
        plan.update(accounts={}, versions={}, refs={})
        for alias, detail in plan["cast"].items():
            uid = accounts.get(alias)
            if alias == "Y":
                plan["cast"]["Y"] = identity
                standard = self.db.home.parent / "portraits" / "standard.jpg"
                if standard.is_file():
                    # Match the artwork and the cast to the same edition for later reviews.
                    reference = folder / "standard-Y.jpg"
                    shutil.copyfile(standard, reference)
                    plan["refs"]["Y"] = reference.relative_to(self.db.home.parent).as_posix()
            elif uid:
                entry = known[alias] or self.db.profile(uid, detail, auto=True)
                plan["accounts"][alias] = uid
                plan["versions"][alias] = entry["version"]
                plan["cast"][alias] = entry["detail"]
                if entry["ref"]:
                    plan["refs"][alias] = entry["ref"]
        return plan

    def path(self, i, pid, version):
        return self.db.folder(i) / f"frame-{pid}-{version}.png"

    def latest(self, i, pid):
        return self.db.one("SELECT * FROM frames WHERE job=? AND pid=? ORDER BY version DESC LIMIT 1", i, pid)

    def acquire(self, i):
        with self.db.tx() as c:
            return c.execute(
                """UPDATE jobs SET status='drawing',started=coalesce(started,?)
               WHERE id=? AND status IN ('queued','planning','drawing')""",
                (time.time(), i),
            ).rowcount

    def reference(self, j, cfg, plan, alias):
        detail = plan["cast"][alias]
        uid = plan["accounts"].get(alias)
        if uid:
            code = hashlib.sha256(uid.encode()).hexdigest()[:24] + "-" + str(plan["versions"][alias])
            rel = "comics/people/" + code + ".png"
        else:
            rel = f"comics/books/{j['id']}/portrait-{alias}.png"
        dest = self.db.home.parent / rel
        if not dest.exists():
            description = (
                "solo, simple background, character portrait, "
                + detail["prompt"]
                + ", "
                + detail["reference"]
            )
            pid = "ref-" + alias
            frame = dict(
                id=pid,
                c=description,
                n=description,
                negative="crowd, multiple views",
                ratio=0.72,
                characters=[],
                dialogue=[],
                scene="标准人物参考图，核对 " + detail["features"],
            )
            # Commit a shared reference only after visual review.
            row = self.latest(j["id"], pid)
            result = current_review(row, cfg)
            if not row or not row["checksum"] or (result and result["result"] != "pass"):
                return self.paint(j, cfg, plan, frame, row)
            src = self.path(j["id"], pid, row["version"])
            if not result:
                answer = self.director.check(j, cfg, [frame], [src], {})[pid]
                with self.db.tx() as c:
                    c.execute(
                        "UPDATE frames SET review=? WHERE job=? AND pid=? AND version=?",
                        (dump(answer), j["id"], pid, row["version"]),
                    )
                return
            dest.parent.mkdir(parents=True, exist_ok=True)
            temp = dest.with_suffix(".part")
            shutil.copyfile(src, temp)
            temp.replace(dest)
        if uid:
            with self.db.tx() as c:
                c.execute(
                    "UPDATE profiles SET ref=? WHERE user=? AND version=?",
                    (rel, uid, plan["versions"][alias]),
                )
        plan["refs"][alias] = rel
        self.db.update(j["id"], plan=dump(plan))

    def paint_actor(self, j, cfg, plan, frame, last, version):
        """One masked draw per worker step. Only a complete round becomes a frame."""
        i, pid = j["id"], frame["id"]
        pending = last.get("backend") == "actor_pending"
        previous = self.db.one(
            "SELECT * FROM frames WHERE job=? AND pid=? AND version=?", i, pid, version - 1
        ) if pending else last
        verdict = json.loads(previous["review"])
        checks = actor_checks(verdict["actor_checks"], frame["characters"])
        edits = [row for row in checks if row["result"] == "local"]
        progress = json.loads(last["review"]) if pending else {
            "index": 0, "source": previous["checksum"], "inflight": False
        }
        index = progress["index"]
        edit = edits[index]
        seed = last["seed"] if pending else random.randint(1, MAX_SEED)
        dest = self.path(i, pid, version)

        def stage(n):
            return dest.with_suffix(f".part-actor-{n}")

        source = stage(index) if index else self.path(i, pid, version - 1)
        if hashlib.sha256(source.read_bytes()).hexdigest() != progress["source"]:
            raise ValueError("actor repair source changed")
        final = index + 1 == len(edits)
        target = dest if final else stage(index + 1)
        elapsed = last["elapsed"] if pending else 0
        if progress["inflight"]:
            # Comfy saves via atomic rename. Never resubmit an unconfirmed request.
            if not target.is_file():
                raise RuntimeError("unconfirmed actor draw")
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
        else:
            if target.exists():
                raise ValueError("unexpected actor repair output")
            progress["inflight"] = True
            with self.db.tx() as c:
                if pending:
                    c.execute("UPDATE frames SET review=? WHERE job=? AND pid=? AND version=?",
                              (dump(progress), i, pid, version))
                else:
                    c.execute("INSERT INTO frames VALUES(?,?,?,'actor_pending','',0,?,?)",
                              (i, pid, seed, dump(progress), version))
            positive = edit["positive"]
            if edit["actor"] == "Y":
                positive = match_solo_traits(positive, plan["cast"]["Y"]["prompt"])
            local = dict(id=pid, c=positive, negative=edit["negative"], characters=[edit["actor"]])
            guards = [row["region"] for row in checks if row["result"] == "pass"]
            guards.extend(row["region"] for row in edits[:index])
            part_seed = (seed - 1 + index) % MAX_SEED + 1
            _, _, digest, duration = self.backend.draw(
                i, cfg, target, local, frame["ratio"], [], (source, edit["region"], guards), part_seed
            )
            elapsed += duration
        if not digest or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError("actor repair output changed")
        checkpoint = "" if final else dump(dict(index=index + 1, source=digest, inflight=False))
        with self.db.tx() as c:
            c.execute("""UPDATE frames SET backend=?,checksum=?,elapsed=?,review=?
                         WHERE job=? AND pid=? AND version=?""",
                      ("C" if final else "actor_pending", digest if final else "", elapsed, checkpoint,
                       i, pid, version))

    def paint(self, j, cfg, plan, f, last):
        i, pid = j["id"], f["id"]
        version = last["version"] + 1 if last and last["checksum"] else last.get("version", 0)
        limit = cfg.get("rework", {}).get(pid, cfg["refine"])
        if version > limit:
            raise ReviewExhausted(pid, limit)
        if last and (last.get("backend") == "actor_pending" or
                     (last["checksum"] and json.loads(last["review"]).get("actor_checks"))):
            return self.paint_actor(j, cfg, plan, f, last, version)
        dest = self.path(i, pid, version)
        seed = random.randint(1, MAX_SEED)
        people = [(plan["cast"][k]["prompt"], self.db.home.parent / plan["refs"][k]) for k in f["characters"]]
        repair = None
        if last and not last["checksum"]:
            if not dest.is_file():
                raise RuntimeError("unconfirmed draw")
            result = (last["seed"], "recovered", hashlib.sha256(dest.read_bytes()).hexdigest(), 0)
        else:
            if last:
                verdict = json.loads(last["review"])
                if verdict["result"] in ("local", "redraw"):
                    prompt = verdict["positive"]
                    if f["characters"] == ["Y"]:
                        prompt = match_solo_traits(prompt, plan["cast"]["Y"]["prompt"])
                    f = f | {"c": prompt, "negative": verdict["negative"]}
                if verdict["result"] == "local":
                    if not verdict.get("region"):
                        raise ValueError("missing repair region")
                    repair = (self.path(i, pid, last["version"]), verdict["region"])
                if verdict["result"] == "redraw":
                    # Do not reintroduce a superseded action from the original shot.
                    f = f | {"redraw": True, "actors": verdict.get("actors", {}),
                             "poses": verdict.get("poses", f.get("poses", []))}
                if (
                    verdict["result"] == "redraw"
                    and len(f["characters"]) < 2
                    and pid.isdigit()
                    and int(pid) > 1
                    and re.search(
                        "连续性|同一[座间栋]|same (?:building|scene)|architectural continuity",
                        verdict["reason"] + " " + verdict["instruction"],
                        re.I,
                    )
                ):
                    prev = str(int(pid) - 1)
                    repair = (self.path(i, prev, self.latest(i, prev)["version"]), None)
            with self.db.tx() as c:
                c.execute("INSERT INTO frames VALUES(?,?,?,'pending','',0,'',?)", (i, pid, seed, version))
            result = self.backend.draw(i, cfg, dest, f, f["ratio"], people, repair, seed)
        with self.db.tx() as c:
            c.execute(
                """UPDATE frames SET seed=?,backend=?,checksum=?,elapsed=?
                WHERE job=? AND pid=? AND version=?""",
                (*result, i, pid, version),
            )

    def step(self, j):
        i = j["id"]
        folder = self.db.folder(i)
        folder.mkdir(parents=True, exist_ok=True)
        cfg = json.loads(j["options"])
        plan = json.loads(j["plan"])
        if not plan:
            if not self.advance(i, "planning"):
                return
            plan = self.prepare(j, cfg)
            n = len(panels(plan)) - 1
            if self.advance(
                i, "queued", title=plan["title"], plan=dump(plan), pages=len(plan["pages"]), total=n
            ):
                if j["kind"] != "每日":
                    self.tell(
                        j,
                        f"《{plan['title']}》正文 {len(plan['pages'])} 页 · {n} 格，预计制作 {eta(n)}，已排队 {(time.time() - j['created']) / 60:.1f} 分钟。",
                    )
            return
        if not self.acquire(i):
            return
        frames = panels(plan)
        images = {}
        reviews = {}
        batch = []
        for f in frames:
            pid = f["id"]
            row = self.latest(i, pid)
            result = current_review(row, cfg, f["characters"])
            if not row or not row["checksum"] or (result and result["result"] != "pass"):
                if batch and (len(batch) >= 4 or pid == "cover" or row):
                    break
                for alias in f["characters"]:
                    if alias not in plan["refs"]:
                        return self.reference(j, cfg, plan, alias)
                self.paint(j, cfg, plan, f, row)
                self.db.update(
                    i,
                    done=self.db.one(
                        "SELECT count(distinct pid) n FROM frames WHERE job=? AND pid!='cover' AND pid NOT LIKE 'ref-%' AND checksum!=''",
                        i,
                    )["n"],
                )
                return
            images[pid] = self.path(i, pid, row["version"])
            if not result:
                batch.append(f)
                if len(batch) >= 4 or row["version"]:
                    break
            else:
                reviews[pid] = result
        if batch:
            previous = list(reviews)[-1:]
            context = {"前格 " + p: images[p] for p in previous}
            for f in batch:
                for alias in f["characters"]:
                    context["参考 " + alias] = self.db.home.parent / plan["refs"][alias]
            checked = self.director.check(j, cfg, batch, [images[f["id"]] for f in batch], context)
            for pid, item in checked.items():
                row = self.latest(i, pid)
                with self.db.tx() as c:
                    c.execute(
                        "UPDATE frames SET review=? WHERE job=? AND pid=? AND version=?",
                        (dump(item), i, pid, row["version"]),
                    )
            return
        for pid, path in images.items():
            if hashlib.sha256(path.read_bytes()).hexdigest() != self.latest(i, pid)["checksum"]:
                raise ValueError("frame integrity")
        render(folder / "pages", j, plan, images, reviews)
        self.cleanup(i)
        self.advance(i, "ready", done=j["total"])

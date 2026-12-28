"""Actions reachable only through Panel's authenticated bridge."""

import hashlib
import json
import re
import shutil
import threading
import time
from uuid import uuid4

from .drawing import DEFAULT, Comfy
from .director import data_url, profile
from .ledger import PROMPTS, Refused, dump, cycle
from .private import store_key
from .service import STATUS
from .production import eta, panels

RANGES = {
    "weight": (0.1, 1.5),
    "pixels": (512, 1024),
    "steps": (4, 45),
    "cfg": (1, 10),
    "refine": (0, 2),
    "threshold": (1, 999999),
    "priority": (1, 99),
    "n_steps": (1, 50),
    "scale": (1, 10),
}


def revision(cfg):
    return hashlib.sha256(dump(sorted(cfg.items())).encode()).hexdigest()[:20]


def settings(patch):
    for k, value in patch.items():
        if k in RANGES:
            lo, hi = RANGES[k]
            if (
                type(value) not in ((float, int) if k in ("weight", "cfg", "scale") else (int,))
                or not lo <= value <= hi
            ):
                raise Refused("参数超出范围")
        elif k in ("daily", "highres", "n_paused"):
            if type(value) != bool:
                raise ValueError()
        elif k in ("writer", "vision", "lora", "model", "emoji") or re.fullmatch("p[0-6]", k):
            if not isinstance(value, str) or len(value) > (8000 if len(k) == 2 else 300):
                raise ValueError()
            if k == "emoji" and not value.isdecimal():
                raise ValueError()
            if k in ("lora", "model") and (
                ".." in value
                or ":" in value
                or value.startswith(("/", "\\"))
                or not value.endswith(".safetensors")
            ):
                raise ValueError()
            if len(k) == 2 and not value.strip():
                raise ValueError()
        else:
            raise ValueError()
    return patch


def diagnostic(studio, op, cfg, idx):
    db = studio.db
    file = db.home / "diagnostic.png"
    try:
        with studio.lock:
            if op in ("test_c", "test_n"):
                draw = (
                    Comfy(cfg).render
                    if op == "test_c"
                    else lambda *a: studio.backend.n(cfg, *a, test=True, tries=1)
                )
                draw(
                    file,
                    764830,
                    "a paper boat on rain water, street lights, no humans",
                    "letters",
                    (768, 768),
                )
                result = "出图成功"
            else:
                images = []
                if idx == 6:
                    if not file.exists():
                        raise Refused("请先完成绘图测试")
                    images = [file]
                result = studio.director.request(
                    cfg,
                    "comic-preview",
                    [idx],
                    '试运行此提示词。仅返回 JSON {"sample":"80字内给出一项真实示例或对图像的观察"}',
                    dict(text="雨后巷口的纸船"),
                    images,
                    lambda obj: str(obj["sample"])[:180],
                )
        db.set(diagnostic=result)
    except Exception as exc:
        db.set(diagnostic=str(exc) if isinstance(exc, Refused) else "测试失败 · " + type(exc).__name__)
        db.fault(0, op + " " + type(exc).__name__)


def handle(studio, p, write):
    db = studio.db
    cfg = db.config()
    op = p.get("op", "")
    ident = int(p.get("id", 0))
    if write:
        if p.get("revision") != revision(cfg):
            raise Refused("设置已更新，请刷新后再试。")
        if op == "save":
            patch = settings(p.get("patch", {}))
            if p.get("secret"):
                store_key(db.home, p["secret"])
            db.set(**patch)
        elif op == "reset":
            if ident not in range(7):
                raise ValueError()
            db.set(**{"p" + str(ident): PROMPTS[ident].read_text("utf-8-sig")})
        elif op in ("test_c", "test_n", "test_prompt"):
            if op == "test_prompt" and ident not in range(7):
                raise ValueError()
            if cfg.get("diagnostic") == "测试中" and time.time() - cfg.get("tested", 0) < 900:
                raise Refused("已有测试正在进行。")
            db.set(diagnostic="测试中", tested=time.time())
            threading.Thread(target=diagnostic, args=(studio, op, cfg, ident), daemon=True).start()
        elif op == "profile":
            uid = str(p["user"])
            if not re.fullmatch(r"\d{1,14}", uid):
                raise ValueError()
            prev = db.one("SELECT ref FROM profiles WHERE user=? AND version=?", uid, ident)
            db.profile(uid, profile(p["detail"]), prev.get("ref", "") if p.get("reuse") else "")
        elif op == "retry_frame":
            db.retry_panel(ident, str(p.get("pid", "")))
        elif op == "redraw":
            j = db.get(ident)
            pid = str(p.get("pid", ""))
            if j.get("status") != "published" or pid not in [f["id"] for f in panels(json.loads(j["plan"]))]:
                raise Refused("作品或分镜编号有误")
            db.submit(
                "edit|" + uuid4().hex,
                j["scope"],
                j["user"],
                j["author"],
                {},
                j["mode"],
                j["pages"],
                "重绘",
                ident,
                master=True,
                redraw=pid,
            )
        else:
            db.command(ident, op)
            if op == "delete":
                directory = db.folder(ident)
                base = db.home / "books"
                if (
                    directory.exists()
                    and directory.resolve() == base.resolve() / str(ident)
                    and base.resolve() == db.home.resolve() / "books"
                ):
                    shutil.rmtree(directory)
            if op == "cancel":
                studio.cleanup(ident)
        cfg = db.config()
    elif op == "image":
        part = p.get("part", "page")
        if part == "ref":
            r = db.one("SELECT ref FROM profiles WHERE user=? AND version=?", str(p["user"]), ident)
            file = db.home.parent / r["ref"]
        elif part == "test":
            file = db.home / "diagnostic.png"
        else:
            page = int(p.get("page", 0))
            file = db.folder(ident) / "pages" / f"{page:03d}.png"
        if not file.is_file() or db.home.resolve() not in file.resolve().parents:
            raise Refused("图片尚未生成")
        return dict(image=data_url(file, 1080))
    offset = max(0, min(100000, int(p.get("offset", 0))))
    jobs = db.rows(
        """SELECT id,title,status,kind,author,created,mode,pages,total,done,episode,priority,started,
           error,parent,attempt,
           (SELECT number FROM issues WHERE job=jobs.id) AS number,
           (SELECT number FROM issues WHERE job=jobs.parent) AS parent_number
           FROM jobs WHERE status NOT IN ('deleted','cancelled') ORDER BY id DESC LIMIT 20 OFFSET ?""",
        offset,
    )
    people = db.rows("SELECT * FROM profiles ORDER BY created DESC LIMIT 20 OFFSET ?", offset)
    for job in jobs:
        if job["status"] == "failed":
            job["retry_pid"] = db.retryable(job["id"])
    queue = db.rows("""SELECT id,title,status,kind,done,total,priority,started FROM jobs
          WHERE status IN ('queued','planning','drawing','paused','ready','sending','uncertain','rejected')
          ORDER BY priority DESC,id LIMIT 80""")
    for job in queue:
        job["eta"] = eta(job["total"] - job["done"]) if job["total"] else ""
    config = {k: cfg.get(k) for k in list(DEFAULT) + ["diagnostic"] if k != "c_url"}
    config["drawing"] = "C"
    try:
        configured = bool(studio.backend.key())
    except OSError:
        configured = False
    return dict(
        revision=revision(cfg),
        options=config,
        configured=configured,
        stats=db.stats(),
        period=cycle(),
        prompts=[dict(name=f.stem, text=cfg["p" + str(i)]) for i, f in enumerate(PROMPTS)],
        models=studio.r.gateway.background.provider_names(),
        queue=queue,
        jobs=jobs,
        people=people,
        status=STATUS,
        errors=db.rows("SELECT * FROM faults ORDER BY stamp DESC LIMIT 20"),
        books=db.one("SELECT count(*) n FROM jobs WHERE status='published'")["n"],
        profiles=db.one("SELECT count(distinct user) n FROM profiles")["n"],
    )

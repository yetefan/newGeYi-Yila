"""Local-only launch, ephemeral browser credential. No network resources."""

import base64
import io
import logging
import os
import sys
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "cards"
from . import battle, v2
from .admin import (
    art,
    backup,
    config,
    holidays,
    operate,
    restore,
    save,
    snapshot,
    upload,
)
from .commands import dispatch, parse
from .core import Rule, check, defaults, dump, game, json, secrets, uid
from .render import face


def encoded(data):
    return base64.b64encode(data).decode()


def picture(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return encoded(b.getvalue())


def cardpack(g, ids):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        cards = [g.cards[c] for c in ids]
        z.writestr(
            "cards.json",
            dump(
                dict(
                    cards=cards,
                    tags=g.cfg["battle"]["tags"],
                    tokens=g.cfg["battle"]["tokens"],
                    statuses=g.cfg["battle"]["statuses"],
                    **{k: g.cfg[k] for k in ("series", "dlc", "pools")},
                )
            ),
        )
        assets = {
            a.get("art") for a in cards + list(g.cfg["battle"]["tokens"].values())
        }
        assets.update(d.get("icon") for d in g.cfg["battle"]["statuses"].values())
        assets.update(d.get("cover") for d in g.cfg["series"].values())
        assets.add(g.cfg["layout"].get("template"))
        assets.update(l.get("template") for l in g.cfg["levels"])
        for k in filter(None, assets):
            z.writestr(k, art(g, k))
    return encoded(out.getvalue())


def unpack(g, data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        check(sum(i.file_size for i in z.infolist()) <= 256 * 1024**2, "卡包过大")
        pack = json.loads(z.read("cards.json"))
        cfg = json.loads(dump(g.cfg))
        for k in ("series", "dlc", "pools"):
            for key, d in pack[k].items():
                check(
                    key not in cfg[k] or cfg[k][key] == d,
                    "分组配置冲突，请检查后重新导入",
                )
                cfg[k][key] = d
        for key in ("tags", "tokens", "statuses"):
            for id_, obj in pack.get(key, {}).items():
                check(
                    id_ not in cfg["battle"][key] or cfg["battle"][key][id_] == obj,
                    "战斗标签或衍生随从冲突",
                )
                cfg["battle"][key][id_] = obj
        for key in z.namelist():
            if key != "cards.json":
                check(upload(g, z.read(key)) == key, "图片校验失败")
        config(g, cfg, g.version)
        for a in pack["cards"]:
            a.pop("id", None)
            a["state"] = "草稿"
            if a.get("art"):
                a["art"] = upload(g, z.read(a["art"]))
            save(g, a)


def api(base, d):
    op = d["op"]
    if op == "manualTrial":
        from .manual_sandbox import trial
        return trial(d)
    s = d.get("s", "共享")
    test = d.get("test", False)
    root = base / "lab" if test else base
    if op == "resources":
        from .artwork import ROOT

        return [encoded((ROOT / f"{i:02}.webp").read_bytes()) for i in range(1, 22)]
    if op == "lab":
        check(test)
        with game(base, server=s) as prod:
            pack = cardpack(prod, list(prod.cards))
            cfg = prod.cfg
        with game(root) as g:
            # Fresh sandbox server, never copy production account data.
            lab = "试验-" + uid()[:8]
            g.q("insert into servers values(?,?,0)", lab, dump(defaults()))
        with game(root, server=lab) as g:
            import zipfile

            with zipfile.ZipFile(io.BytesIO(base64.b64decode(pack))) as z:
                g.q("update servers set config=? where s=?", dump(cfg), lab)
                for key in z.namelist():
                    if key != "cards.json":
                        upload(g, z.read(key))
                for a in json.loads(z.read("cards.json"))["cards"]:
                    g.q(
                        "insert into cards values(?,?,?,?)",
                        lab,
                        a["id"],
                        a["num"],
                        dump(a),
                    )
        return lab
    if op == "simulate":
        with game(root, server=s) as g:
            b = g.cfg["battle"]
            cards = g.cards
            ready = {c for c in cards if g.available(c)}
        return battle.simulate(cards, b, d, ready)
    if op == "replay":
        with game(root, server=s) as g:
            r = g.seen("战斗:" + d["id"])
        check(r, "没有这场战斗")
        return dict(same=battle.Battle(r["snapshot"]).play() == r["result"], **r)
    if op == "backup":
        return backup(root).name
    if op == "restore":
        return restore(root, d["name"], d.get("apply", False))
    if (
        op in ["assign", "import"]
        or op == "operate"
        and d.get("action") == "撤回管理发卡"
    ):
        backup(root)
    with game(root, server=s) as g:
        if op == "history":
            return [
                json.loads(r[0])["card"]
                for r in g.q(
                    "select body from events where s=? and kind='修订' order by id desc",
                    s,
                )
                if json.loads(r[0])["card"]["id"] == d["id"]
            ]
        if op == "clear" and test:
            for table in (
                "market",
                "trades",
                "items",
                "found",
                "players",
                "once",
                "events",
            ):
                g.q("delete from " + table + " where s=?", s)
            return True
        if op == "state":
            return dict(
                **snapshot(g),
                engine={
                    "effects": battle.EFFECTS,
                    "v2": v2.schema(),
                    "triggers": battle.TRIGGERS,
                    "targets": battle.TARGETS,
                    "orders": battle.ORDERS,
                    "durations": battle.DURATIONS,
                },
                backups=sorted(
                    [p.name for p in (root / "backups").glob("*.zip")], reverse=True
                ),
            )
        if op == "upload":
            return upload(g, base64.b64decode(d["data"], validate=True))
        if op == "art":
            return encoded(art(g, d["key"]))
        if op == "preview":
            a = d["card"]
            cfg = d.get("cfg", g.cfg)
            check(
                1 <= cfg["layout"]["width"] <= 1800
                and 1 <= cfg["layout"]["height"] <= 2600
            )
            im = face(
                a,
                cfg,
                art(g, a.get("art")),
                battle=bool(d.get("battle")),
                code=g.index["cards"].get(a.get("id"), d.get("code", "")),
                badge=d.get("badge", ""),
                template=art(
                    g,
                    cfg["levels"][a["star"] - 1].get("template")
                    or cfg["layout"].get("template"),
                ),
                compact=d.get("thumbnail", False),
            )
            if d.get("thumbnail"):
                from PIL import Image

                im.thumbnail((460, 460), Image.Resampling.LANCZOS)
            return picture(im)
        if op in ("draft", "resume", "save"):
            key = "暂存:" + str(d["card"].get("id") or "new")
            if op == "resume":
                return g.seen(key)
            if op == "draft":
                g.record(key, d["card"])
                return True
            saved = save(g, d["card"])
            g.q("delete from once where s=? and k=?", s, key)
            return dict(saved, displayCode=g.index["cards"].get(saved["id"], ""))
        if op == "batch":
            errors = []
            for a in d["cards"]:
                try:
                    save(g, a)
                except Rule as exc:
                    errors.append(a.get("name", "") + " · " + str(exc))
            check(not errors, "\n".join(errors))
            return True
        if op == "config":
            config(g, d["cfg"], d["version"])
            return True
        if op == "operate":
            operate(g, d)
            return True
        if op == "user":
            u = d["user"]
            return {
                "items": g.items(u),
                "trades": [
                    dict(r)
                    for r in g.q(
                        "select * from trades where s=? and (a=? or b=?)", s, u, u
                    )
                ],
            }
        if op == "logs":
            return [
                dict(dict(r), body=json.loads(r["body"]))
                for r in g.q(
                    'select * from events where s=? and (?="" or u=?) and (?="" or kind=?) and id<? order by id desc limit 60',
                    s,
                    d.get("user", ""),
                    d.get("user", ""),
                    d.get("kind", ""),
                    d.get("kind", ""),
                    d.get("before") or 2**60,
                )
            ]
        if op == "create":
            name = d["name"].strip()
            check(
                0 < len(name) <= 32
                and not g.one("select 1 from servers where s=?", name),
                "名称为空或重复",
            )
            g.q("insert into servers values(?,?,0)", name, dump(defaults()))
            g.log("管理员", "新服务器", name=name)
            return name
        if op == "assign":
            group = d["group"]
            check(group.isdigit())
            old = g.one("select s from groups where g=?", group)
            g.q("insert or replace into groups values(?,?)", group, s)
            g.log(
                "管理员", "分群", group=group, before=old[0] if old else "共享", after=s
            )
            return True
        if op == "export":
            return cardpack(g, d["ids"])
        if op == "import":
            unpack(g, base64.b64decode(d["data"]))
            return True
        if test:
            if op == "run":
                parts = parse(d["text"])
                return (
                    dispatch(g, d["user"], parts, d["text"], "测试用户")
                    or "已记录活跃，未发现新卡"
                )
            if op == "holiday":
                holidays(g)
                return True
            if op == "rank":
                g.rank(
                    g.day,
                    {
                        k: [{"sender_id": u} for u in row.split()]
                        for k, row in d["boards"].items()
                    },
                )
                return True
            if op == "sample":
                import random

                n = int(d["n"])
                check(0 < n <= 1000000)
                sample = random.Random().choices(
                    range(6), [v["chance"] for v in g.cfg["levels"]], k=n
                )
                return [sample.count(j) for j in range(6)]
        raise Rule("此操作不可用")


class Panel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, data, mime="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src data: blob:; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in (
            "/",
            "/ui.js",
        ):
            return self.send(404, b"")
        js = self.path == "/ui.js"
        self.send(
            200,
            Path(__file__).with_name("ui.js" if js else "index.html").read_bytes(),
            "text/javascript; charset=utf-8" if js else "text/html; charset=utf-8",
        )

    def do_POST(self):
        if (
            self.path != "/api"
            or self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or not secrets.compare_digest(
                self.headers.get("X-Admin", ""), self.server.token
            )
        ):
            return self.send(403, b"{}")
        try:
            n = int(self.headers.get("Content-Length", "0"))
            check(0 < n <= 128 * 1024**2, "请求过大")
            d = json.loads(self.rfile.read(n))
            if d.get("op") == "manualBalance" and getattr(self.server,"balance",None):
                result = self.server.balance.request(d)
                return self.send(200, dump({"result":result}).encode())
            if self.server.root is None and d.get("op") != "manualTrial":
                return self.send(403, b"{}")
            result = api(self.server.root, d)
            self.send(200, dump({"result": result}).encode())
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            return
        except Exception as e:
            logging.getLogger(__name__).exception("卡牌面板请求失败")
            self.send(400, dump({"error": str(e) or "操作失败"}).encode())


def serve(root):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Panel)
    server.root = root
    server.host = "127.0.0.1:" + str(server.server_port)
    server.token = secrets.token_urlsafe(36)
    return server


if __name__ == "__main__":
    path = Path(__file__).resolve()
    root = (
        Path(os.environ["GEYI_DATA_DIR"])
        if os.environ.get("GEYI_DATA_DIR")
        else (
            path.parents[3] / "data" / "newGeYi"
            if path.parents[2].name == "app"
            else path.parents[2] / "OlivOS/plugin/data/newGeYi"
        )
    )
    review = "--manual-balance" in sys.argv
    server = serve(None if review or "--manual-trial" in sys.argv else root / "cards")
    if review:
        from .manual_balance import workspace
        server.balance = workspace(path.parents[2])
    print("伊菈卡牌管理已启动。关闭本窗口即停止服务。")
    prefix = "review:" if review else "trial:" if server.root is None else ""
    webbrowser.open("http://" + server.host + "/#" + prefix + server.token)
    server.serve_forever()

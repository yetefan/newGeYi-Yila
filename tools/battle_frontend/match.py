"""阶段 199 本机两席试验。仅绑定回环，不加载机器人或收藏。"""
import json
import mimetypes
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "newGeYi"))
from cards.manual import Match, Illegal
from cards.manual_web import MUSIC

# 隔离样例牌，名称仅用于复用原画。此处不定义正式卡属性或禁限规则。
def sample(home):
    cards = [dict(name=home, type="场地")]
    for name, kind, cost, atk, hp, guard, count in [
        ("附魔蚂蚁", "常规", 1, 2, 2, False, 4),
        ("回血之喵", "常规", 1, 1, 3, True, 4),
        ("鸽子信使", "狙击", 2, 2, 3, False, 4),
        ("一盆橘猫", "常规", 2, 2, 4, True, 4),
        ("跳舞的「水」", "突击", 2, 3, 4, False, 4),
        ("伊尔达青蛙", "远程", 3, 4, 3, False, 3),
        ("奶蛙", "突击", 1, 2, 1, False, 3),
        ("圣光龙神", "远程", 5, 5, 6, True, 3),
    ]:
        for _ in range(count):
            cards.append(dict(name=name, type=kind, cost=cost, atk=atk, hp=hp, guard=guard))
    return cards


def effect_sample(home):
    from cards.manual_sandbox import FIELD, read_card
    cards = sample(home)
    if home == "静谧之森":
        cards[0] = read_card(FIELD)
    else:
        cards[0].update(text="主动对指定敌方随从造成 2 点伤害。",
                        skills=["主动｜随从伤害｜敌方随从｜选择=指定｜数值=2｜费用=2｜每回合上限=1"])
    # 从重复随从中留出九个位置，保留每一种试战随从。
    for index in (29, 26, 23, 20, 16, 12, 8, 4, 3):
        cards.pop(index)
    cards.extend([
        dict(name="告解钟声", type="反制", cost=1, text="取消敌方下一张事件。",
             skills=["行动前｜取消行动｜敌方行动｜响应=事件"]),
        dict(name="苦命鸳鸯", type="反制", cost=1, text="取消敌方下一张反制。",
             skills=["行动前｜取消行动｜敌方行动｜响应=反制"]),
        dict(name="捕猎之时", type="事件", cost=2, text="对指定敌方随从造成 2 点伤害。",
             skills=["打出时｜随从伤害｜敌方随从｜选择=指定｜数值=2"]),
        dict(name="猫进歌伊被窝", type="事件", cost=1, text="对敌方场地造成 1 点伤害。",
             skills=["打出时｜玩家伤害｜敌方玩家｜数值=1"]),
    ] * 2 + [dict(name="教堂午茶时光", type="事件", cost=1, text="为指定友方随从恢复 3 点生命。",
                 skills=["打出时｜治疗｜己方随从｜选择=指定｜数值=3"])])
    return cards


BASE = "/preview/board/"
FILES = {BASE + name: HERE / name for name in (
    *MUSIC, "scene.css", "hud.css", "match.css", "astral.png", "art.js", "audio.js", "demo.js", "match.js",
    "fx/vendor/runtime.js", "fx/shaders.js", "fx/effects.js", "fx/board.js",
)}
ART = ROOT / "群友系列_全部卡牌立绘"
for rel in json.loads((HERE / "art.js").read_text(encoding="utf-8-sig").split("=", 1)[1]).values():
    path = (HERE / rel).resolve()
    if path.parent == ART and path.suffix == ".png":
        FILES["/" + ART.name + "/" + path.name] = path

PAGE = (HERE / "index.html").read_text(encoding="utf-8-sig").replace(
    '<script src="demo.js"></script>',
    '<link rel="stylesheet" href="match.css"><script src="demo.js" data-match></script>'
    '<script src="match.js"></script>'
).encode()


class Table(ThreadingHTTPServer):
    def __init__(self, chain=False, tactics=False, *, bind="127.0.0.1", handler=None):
        self.tactics = tactics
        self.chain = chain
        super().__init__((bind, 0), handler or Handler)
        self.host = bind + ":" + str(self.server_port)
        self.keys = [secrets.token_urlsafe(32) for _ in range(2)]
        self.lock = threading.Lock()
        self.connected = set()
        self.game = None

    def service_actions(self):
        with self.lock:
            if self.game:
                self.game.tick()

    def api(self, seat, body):
        if not isinstance(body, dict):
            raise Illegal("请求无效")
        with self.lock:
            self.connected.add(seat)
            if len(self.connected) < 2:
                return dict(phase="waiting", seat=seat)
            if not self.game and self.tactics:
                from time import monotonic
                from cards.manual_sandbox import build, FIELD, TACTICS
                self.game = build(TACTICS, FIELD, 1, monotonic)
            if not self.game and self.chain:
                from time import monotonic
                from cards.manual_sandbox import build, SCENE, EXAMPLE
                self.game = build(SCENE, EXAMPLE, 1, monotonic)
            if not self.game:
                self.game = Match([effect_sample("静谧之森"), effect_sample("那破旧的绞型架")])
            since = body.get("since", 0)
            if type(since) is not int or not 0 <= since <= len(self.game.events):
                raise Illegal("日志位置无效")
            error = None
            if "command" in body:
                try:
                    self.game.submit(seat, body["command"])
                except Illegal as exc:
                    error = str(exc)
            return dict(self.game.view(seat, since), error=error)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, payload=b"", mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "private, max-age=3600" if mime.startswith("image/") else "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; script-src 'self' 'unsafe-eval'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.send(403)
        if getattr(self.server, "trial", None):
            asset = self.server.trial.asset(self.path)
            if asset:
                return self.send(200, *asset)
        if self.path in getattr(self.server, "pages", {}):
            return self.send(200, self.server.pages[self.path], "text/html; charset=utf-8")
        if self.path == BASE:
            return self.send(200, PAGE, "text/html; charset=utf-8")
        path = FILES.get(unquote(self.path))
        if not path or not path.is_file():
            return self.send(404)
        mime = "text/javascript" if path.suffix == ".js" else mimetypes.guess_type(path.name)[0]
        self.send(200, path.read_bytes(), mime or "application/octet-stream")

    def send_lobby(self, data):
        self.send(200, json.dumps(data, ensure_ascii=False).encode())

    def do_POST(self):
        if (self.path != "/api" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host):
            return self.send(403)
        key = self.headers.get("X-Seat", "")
        if not key.isascii():
            return self.send(403)
        if hasattr(self.server, "hub"):
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 20000:
                    return self.send(400)
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    return self.send(400)
                data = self.server.request(key, self.headers.get("X-Device", ""), body, self.client_address[0])
                return self.send_lobby(data)
            except (ValueError, RecursionError):
                return self.send(400)
        seat = next((i for i,k in enumerate(self.server.keys) if secrets.compare_digest(key,k)), None)
        if seat is None:
            return self.send(403)
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 4096:
                return self.send(400)
            data = self.server.api(seat, json.loads(self.rfile.read(n)))
        except (ValueError, RecursionError):
            return self.send(400)
        self.send(200, json.dumps(data, ensure_ascii=False).encode())


if __name__ == "__main__":
    with Table(chain="--chain" in sys.argv, tactics="--tactics" in sys.argv) as table:
        print("本机手动战斗测试。浏览器中切换两个席位，关闭本窗口结束本局。")
        for key in table.keys:
            webbrowser.open_new_tab("http://" + table.host + BASE + "#" + key)
        try:
            table.serve_forever(poll_interval=.1)
        except KeyboardInterrupt:
            pass

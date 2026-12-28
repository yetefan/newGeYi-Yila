"""Isolated phase-two acceptance tests. No network or production writes."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from newGeYi.cards.admin import art
from newGeYi.cards.collection import NAMES, letter, migrate
from newGeYi.cards.commands import dispatch, parse
from newGeYi.cards.core import Rule, connect, dump, game
from newGeYi.cards.render import face, sheet
from newGeYi.cards.service import Cards
from newGeYi.tests import test_cards as fixtures


def ask(g, u, line):
    return dispatch(g, u, parse(line))


class PhaseTwo(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "cards"
        with game(self.path) as g:
            self.ids = fixtures.Cards().fill(g)
            for i, c in enumerate(self.ids):
                k = str(i // 4)
                g.cfg["series"][k] = {"name": "系列" + k, "enabled": True, "amount": 0}
                g.cards[c]["series"] = [k]
                g.q(
                    "update cards set body=? where s=? and c=?",
                    dump(g.cards[c]),
                    g.s,
                    c,
                )
            g.q("update servers set config=? where s=?", dump(g.cfg), g.s)

    def test_book(self):
        with game(self.path) as g:
            for i in [3, 0, 4, 0]:
                g.receive("1", self.ids[i], "抽卡")
            for i in [4, 0]:
                g.receive("2", self.ids[i], "管理员")
            self.assertEqual(
                list(g.player("1")["book"]["codes"].values()), ["004", "001", "005"]
            )
            self.assertEqual(ask(g, "2", "卡牌包 001")["entries"][0][0], self.ids[0])
            self.assertFalse(ask(g, "2", "卡牌包 @1 004")["entries"])
            ask(g, "1", "展示卡牌 004")
            series = g.index["series"]["0"]
            self.assertEqual(ask(g, "2", "卡牌包 @1 " + series)["entries"][0][0], self.ids[3])
            self.assertTrue(ask(g, "2", "卡牌包 @1 004")["public"])
            ask(g, "1", "卡牌隐私 开")
            self.assertFalse(ask(g, "2", "卡牌包 @1 004")["entries"])
            self.assertEqual(ask(g, "1", "卡牌原图 004")["original"], self.ids[3])
            self.assertIn("统一数字编号", ask(g, "1", "卡牌包 A1")["text"])
            for name in ["999", "A100", "@1 004"]:
                self.assertFalse(ask(g, "1", "卡牌原图 " + name).get("original"))
            for i in range(3, 28):
                g.cfg["series"][str(i)] = {"enabled": True, "name": str(i)}
                c = self.ids[0] + "-" + str(i)
                g.cards[c] = dict(
                    g.cards[self.ids[0]], id=c, series=[str(i)], num=str(i)
                )
                g.q(
                    "insert into cards values(?,?,?,?)",
                    g.s,
                    c,
                    str(i),
                    dump(g.cards[c]),
                )
                g.receive("1", c, "管理员")
            self.assertEqual(letter(27), "AA")
            code = g.index["cards"][c]
            self.assertTrue(code.isdecimal())
            self.assertEqual(ask(g, "1", "卡牌包 " + code)["entries"][0][0], c)
            self.assertEqual(ask(g, "1", "卡牌包 " + g.index["series"]["27"])["entries"][0][0], c)
        with game(self.path) as g:
            self.assertEqual(g.player("1")["book"]["codes"][c], code)

    def test_lock_trade_and_history(self):
        with game(self.path) as g:
            x = g.receive("1", self.ids[0], "抽卡")
            g.receive("1", self.ids[1], "抽卡")
            g.receive("2", self.ids[5], "抽卡")
            ask(g, "1", "卡牌锁定 001,999")
            self.assertFalse(any(t["locked"] for t in g.items("1")))
            req = ask(g, "1", "卡牌交换 001 @2 006")
            self.assertIn("测试0 起点 ×1 首现", req["text"])
            self.assertIn("测试5 奇点 ×1", req["text"])
            key = req["text"].split("确认交换 ")[1][:10]
            ask(g, "1", "卡牌锁定 001")
            self.assertFalse(ask(g, "1", "卡牌赠送 001 @2")["entries"])
            self.assertFalse(ask(g, "1", "卡牌交换 001 @2 006")["entries"])
            self.assertIn("解锁", ask(g, "1", "市场登记 001 换 002")["text"])
            with self.assertRaises(Rule):
                g.confirm("2", key, True, "交换")
            ask(g, "1", "创建卡组 测试")
            ask(g, "1", "卡组添加 001,002")
            self.assertEqual(len(g.player("1")["decks"]["测试"]), 2)
            ask(g, "1", "卡组删除 002,333")
            self.assertEqual(len(g.player("1")["decks"]["测试"]), 2)
            self.assertTrue(ask(g, "1", "卡牌属性 001")["entries"])
            ask(g, "1", "卡牌解锁 001")
            g.confirm("2", key, True, "交换")
            self.assertEqual(g.items("2")[0]["mark"], x["mark"])
            self.assertEqual(g.player("2")["book"]["codes"][self.ids[0]], "001")
            for cmd in [
                "卡牌包 001",
                "卡牌属性 001",
                "卡牌原图 001",
                "卡牌 测试0",
                "卡牌原图 测试0",
            ]:
                r = ask(g, "1", cmd)
                self.assertFalse(r["entries"] or r.get("original"))
            self.assertEqual(g.player("1")["decks"]["测试"], [self.ids[1]])
            g.receive("1", self.ids[2], "管理员")
            g.receive("1", self.ids[0], "管理员")
            self.assertEqual(g.player("1")["book"]["codes"][self.ids[2]], "003")
            self.assertEqual(g.player("1")["book"]["codes"][self.ids[0]], "001")
            self.assertTrue(ask(g, "1", "卡牌包 001")["entries"])

    def test_market_and_gift(self):
        with game(self.path) as g:
            x = g.receive("1", self.ids[0], "发现")
            g.receive("1", self.ids[0], "抽卡")
            g.receive("1", self.ids[2], "管理员")
            g.player("2")
            ask(g, "1", "卡牌锁定 001/首次发现")
            self.assertEqual(sum(r["locked"] for r in g.items("1")), 1)
            ask(g, "1", "市场登记 001 换 003")
            self.assertEqual(len(ask(g, "2", "卡牌市场")["entries"]), 1)
            ask(g, "1", "卡牌锁定 001")
            self.assertFalse(ask(g, "2", "卡牌市场")["entries"])
            ask(g, "1", "卡牌解锁 001/普通")
            res = ask(g, "1", "卡牌赠送 001 @2")
            key = res["text"].split("确认赠送 ")[1][:10]
            self.assertIn("完成", ask(g, "2", "确认赠送 " + key)["text"])
            self.assertTrue(any(r["i"] == x["i"] and r["locked"] for r in g.items("1")))
            self.assertFalse(g.items("2")[0]["mark"])

    def test_parallel_and_migrate(self):
        def receive(c):
            with game(self.path) as g:
                g.receive("9", c, "抽卡")

        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(receive, self.ids * 2))
        with game(self.path) as g:
            before = g.player("9").pop("book")
            self.assertEqual(len(set(before["codes"].values())), 12)
            g.q("delete from items where u='9' and c=?", self.ids[2])
        db = connect(self.path)
        try:
            db.execute("begin immediate")
            self.assertEqual(migrate(db)["changed"], 1)
            self.assertEqual(migrate(db)["changed"], 0)
            db.commit()
        finally:
            db.close()
        with game(self.path) as g:
            self.assertEqual(g.player("9")["book"], before)

    def test_battle_menu_actions_and_login(self):
        with game(self.path) as g:
            for enabled in ("0", "1"):
                with patch.dict("os.environ", GEYI_MANUAL_LOGIN=enabled, GEYI_GROUP_LOGIN="0"):
                    menu = ask(g, "1", "战斗菜单")
                self.assertEqual(menu["title"], "战斗菜单")
                text = menu["text"]
                for phrase in ("星海对决", "好友约战", "人机练习", "随机匹配", "自定义房间",
                               "我的卡组 → 新建", "复制邀请链接", "加入房间", "延迟观战",
                               "对战档案 → 战斗记录 → 回放", "群聊组卡", "群聊对战"):
                    self.assertIn(phrase, text)
                for private in ("伊菈对战登录", "伊菈对战卡组"):
                    self.assertEqual(private in text, enabled == "1")
                for group in text.split("\n\n"):
                    if group.startswith(("群聊组卡", "群聊对战")):
                        for row in group.splitlines()[1:]:
                            for cmd in row.split("　"):
                                self.assertTrue(parse(cmd), cmd)
                self.assertEqual(sheet(g.cfg, menu["title"], text).size, (2880, 1840))
                for phrase in ("自动出牌", "30～40", "起手", "场地生命", "手牌上限", "主阵营"):
                    self.assertNotIn(phrase, text)
            with patch.dict("os.environ", GEYI_GROUP_LOGIN="1"):
                group_menu = ask(g, "1", "战斗菜单")["text"]
                self.assertIn("6 分钟内将指令发到本群", group_menu)
                self.assertNotIn("私聊", group_menu)
            cards = ask(g, "1", "卡牌菜单")["text"]
            for phrase in ("卡牌赠送 001 @群友", "许愿 033", "市场登记 001 换 033"):
                self.assertIn(phrase, cards)

    def test_images(self):
        with game(self.path) as g:
            self.assertEqual(tuple(d["name"] for d in g.cfg["levels"]), NAMES)
            for c in self.ids[:6]:
                a = g.cards[c]
                data = art(g, a["art"])
                for battle in (True, False):
                    im = face(a, g.cfg, data, battle=battle, code="Z12")
                    self.assertEqual(
                        im.size, (1536, 1024) if a["star"] == 6 else (1024, 1536)
                    )
                    self.assertEqual(im.getpixel((im.width // 2, 0))[3], 255)
                self.assertEqual(art(g, a["art"]), data)
            for cmd in ("卡牌菜单", "战斗菜单", "卡牌包"):
                r = ask(g, "1", cmd)
                im = sheet(g.cfg, r["title"], r["text"])
                self.assertGreater(im.width, im.height)

    def test_locked_deck_vs_unowned_field(self):
        with game(self.path) as g:
            for c in self.ids[:10]:
                g.receive("1", c, "管理员")
            codes = ",".join(g.player("1")["book"]["codes"].values())
            ask(g, "1", "卡牌锁定 " + codes)
            ask(g, "1", "创建卡组 测试")
            ask(g, "1", "卡组添加 " + codes)
            self.assertTrue(all(x["locked"] for x in g.items("1")))
            enemy = self.ids[10]
            g.cfg["battle"]["stages"]["field"] = {
                "enabled": True,
                "name": "异界",
                "deck": self.ids[:9] + [enemy],
                "amount": 0,
                "power": 100,
            }
            res = ask(g, "1", "挑战关卡 异界")
            self.assertIn("战斗详情", res["text"])
            self.assertIn(enemy, [c for c, _ in res["entries"]])
            self.assertNotIn(enemy, g.player("1")["book"]["codes"])
            self.assertFalse(
                ask(g, "1", "卡牌属性 " + g.cards[enemy]["name"])["entries"]
            )
            self.assertEqual(len(g.items("1")), 10)

    def test_delivery(self):
        sent = []
        runtime = SimpleNamespace(
            press=SimpleNamespace(
                image=lambda msg, path, **kwargs: sent.append(path),
                say=lambda msg, text: sent.append(text),
            )
        )
        service = Cards(runtime, self.root)

        def run(text, chat=False):
            sent.clear()
            service.route(
                SimpleNamespace(
                    is_group=True,
                    sender_is_bot=False,
                    raw_text=text,
                    sender_id="77",
                    sender_name="测试",
                    message_id="",
                    session=SimpleNamespace(target_id="9"),
                ),
                chat,
            )
            return [Image.open(path).size for path in sent if isinstance(path, Path)]

        self.assertEqual(run("词0!", True), [(1024, 1536)])
        with game(self.path) as g:
            number = g.player("77")["book"]["codes"][self.ids[0]]
        self.assertEqual(run("卡牌原图 " + number), [(16, 20)])
        with game(self.path) as g:
            self.assertEqual(sent[0].read_bytes(), art(g, g.cards[self.ids[0]]["art"]))
            last = [g.receive("77", self.ids[i], "抽卡") for i in [0, 1, 1, 4, 4, 5, 5]]
            for e in last:
                if e["star"] >= 5:
                    e["new"] = False
            g.record("last:77", last)
        sizes = run("抽卡结果")
        self.assertEqual(len(sizes), 1)  # 多连抽使用单张横版总览
        self.assertGreater(sizes[0][0], sizes[0][1])
        self.assertEqual(len(run("抽卡 1")), 1)
        self.assertEqual(len(run("卡牌属性 " + number)), 1)

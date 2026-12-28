"""Use only synthetic cards and isolated ledgers."""

import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from newGeYi.cards.commands import dispatch, parse
from newGeYi.cards.core import dump, game
from newGeYi.cards.service import Cards
from newGeYi.runtime.media import MediaSender, UploadRejected

from . import test_cards as fixtures


class Recycle(unittest.TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.path = Path(area.name) / "cards"
        with game(self.path) as g:
            self.ids = fixtures.Cards().fill(g)
            self.codes = [g.index["cards"][c] for c in self.ids]
            g.player("1", use=True)

    def add(self, i, count=2, source="管理员"):
        with game(self.path) as g:
            return [g.receive("1", self.ids[i], source)["i"] for _ in range(count)]

    def ask(self, line, mid="", u="1"):
        with game(self.path) as g:
            r = dispatch(g, u, parse(line), message=mid)
            return r and r["text"]

    def preview(self, what="全部"):
        text = self.ask("分解卡牌 " + what)
        token = re.search("确认分解 [a-f0-9]{8}", text)
        self.assertIsNotNone(token, text)
        return token[0]

    def test_all_stars_and_once(self):
        for i in range(6):
            self.add(i)
        self.assertIn("85 碎片", self.ask("查看重复卡"))
        with game(self.path) as g:
            before = g.player("1")["permanent"]
            g.player("1")["manualDecks"] = {"x": {"ids": self.ids[:6]}}
        token = self.preview()
        with game(self.path) as g:
            self.assertEqual(len(g.items("1")), 12)
        self.assertIn("确认码", self.ask(token, u="2"))
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(lambda i: self.ask(token, str(i)), range(2)))
        self.assertEqual(sum("已分解 6 张" in r for r in replies), 1)
        with game(self.path) as g:
            p = g.player("1")
            self.assertEqual((p["shards"], p["permanent"]), (5, before + 8))
            self.assertEqual(len(g.items("1")), 6)
            self.assertEqual(len(p["known"]), 6)
            self.assertEqual(len(g.found), 6)
            self.assertEqual(p["manualDecks"]["x"]["ids"], self.ids[:6])
            self.assertEqual(
                g.one("select count(*) from events where kind='分解'")[0], 1
            )
        self.assertIn("5 碎片", self.ask("卡牌碎片"))
        self.assertIn("没有可分解", self.ask("分解卡牌 全部"))

    def test_marked_locked_and_reserved(self):
        first = self.add(0, 2, "抽卡")[0]
        secret = self.add(1, 2, "发现")[0]
        self.add(2)
        self.add(3)
        self.add(4)
        self.add(5)
        self.add(6)
        with game(self.path) as g:
            g.cards[self.ids[2]]["commemorative"] = True
            g.q(
                "update cards set body=? where c=?",
                dump(g.cards[self.ids[2]]),
                self.ids[2],
            )
            g.player("2")
        for cmd, i in (
            ("卡牌锁定", 3),
            ("展示卡牌", 4),
            ("市场登记", 5),
            ("卡牌赠送", 6),
        ):
            tail = {"市场登记": " 换 " + self.codes[0], "卡牌赠送": " @2"}.get(cmd, "")
            self.ask(cmd + " " + self.codes[i] + tail)
        with game(self.path) as g:
            protected = {
                first,
                secret,
                *g.player("1")["show"],
                g.one("select i from market")[0],
                g.one("select ia from trades")[0],
            }
            protected.update(
                x["i"] for x in g.items("1") if x["locked"] or x["c"] == self.ids[2]
            )
            self.assertEqual(len(protected), 9)
        # A displayed, listed or offered copy stays; the spare ordinary copy can go.
        self.assertIn("可分解 5 张", self.ask("重复卡"))
        self.ask(self.preview())
        with game(self.path) as g:
            held = g.items("1")
            self.assertEqual({x["i"] for x in held}, protected)

    def test_last_and_credit_carry(self):
        self.add(0, 4)
        self.add(3, 2)
        c, d = self.codes[0], self.codes[3]
        self.assertIn("仅可分解 3", self.ask(f"卡牌分解 {c}×4"))
        self.assertIn("仅可分解 1", self.ask(f"卡牌分解 {c},{d},{d}"))
        self.assertIn("余 1 碎片", self.ask(self.preview(c)))
        action = self.preview(f"{c}×2，{d}")
        self.assertIn("兑换 1 次永久抽卡，余 1 碎片", self.ask(action, "one"))
        self.assertIsNone(self.ask(action, "one"))
        self.assertIn("仅可分解 0", self.ask("卡牌分解 " + d))

    def test_revalidate_and_expire(self):
        self.add(1)
        self.add(5)
        token = self.preview()
        self.ask("锁定卡牌 " + self.codes[1])
        self.assertIn("未扣卡", self.ask(token))
        token = self.preview()
        with game(self.path) as g:
            plan = g.seen("recycle:1")
            plan["expiry"] = g.ts
            g.record("recycle:1", plan)
        self.assertIn("过期", self.ask(token))
        with game(self.path) as g:
            self.assertEqual(len(g.items("1")), 4)
            self.assertEqual(g.player("1").get("shards", 0), 0)

    def test_batch_summary_and_price_change(self):
        for i in range(12):
            self.add(i)
        preview = self.ask("分解卡牌 全部")
        self.assertIn("6★ ×2", preview)
        self.assertIn("170 碎片", preview)
        with game(self.path) as g:
            c = self.ids[0]
            g.cards[c]["star"] = 2
            g.q("update cards set body=? where c=?", dump(g.cards[c]), c)
        self.assertIn("未扣卡", self.ask(re.search("确认分解 [a-f0-9]{8}", preview)[0]))
        with game(self.path) as g:
            self.assertEqual(len(g.items("1")), 24)

    def test_non_card_upload_policy_unchanged(self):
        sender = MediaSender(SimpleNamespace())
        sender.send_images = Mock(side_effect=[UploadRejected, None])
        msg = SimpleNamespace(is_group=True, session=SimpleNamespace(target_id="22"))
        path = self.path / "page.png"
        path.write_bytes(b"synthetic upload")
        with patch("newGeYi.runtime.media.sleep"):
            sender.image(msg, path)
        self.assertEqual(sender.send_images.call_count, 2)

    def test_receipt_recovery(self):
        runtime = SimpleNamespace(reply=Mock())
        runtime.press = MediaSender(runtime)
        sender = runtime.press
        sender.send_images = Mock(side_effect=UploadRejected)
        sender.llbot = Mock(return_value={"messages": []})
        service = Cards(runtime, self.path.parent)
        msg = SimpleNamespace(
            sender_id="1",
            sender_name="test",
            raw_text="抽卡 1",
            message_id="unique",
            is_group=True,
            sender_is_bot=False,
            session=SimpleNamespace(target_id="22"),
            event=SimpleNamespace(bot_info=SimpleNamespace(id=13)),
        )
        with patch("newGeYi.runtime.media.sleep"):
            service.route(msg)
            service.route(msg)
        self.assertEqual(sender.send_images.call_count, 1)
        runtime.reply.assert_called_once()
        self.assertIn("已抽 1 张", runtime.reply.call_args.args[1])
        self.assertIn("抽卡结果", runtime.reply.call_args.args[1])
        sender.send_images = Mock()
        msg.message_id = "read"
        msg.raw_text = "抽卡结果"
        service.route(msg)
        sender.send_images.assert_called_once()
        with game(self.path) as g:
            self.assertEqual(len(g.items("1")), 1)
            self.assertEqual(
                g.one("select count(*) from events where kind='抽卡'")[0], 1
            )
            self.assertEqual(g.player("1")["permanent"] + g.player("1")["temp"], 10)

    def test_group_reasons_and_rollback(self):
        for i in (0, 1, 10, 11):
            self.add(i, 1)
        self.assertIn("请输入卡组名称", self.ask("创建卡组"))
        self.ask("创建卡组 月亮")
        self.assertIn("同名卡组", self.ask("创建卡组 月亮"))
        self.assertIn("还差", self.ask("设置防守卡组"))
        self.ask("卡组添加 " + self.codes[0])
        self.assertIn(
            "同名只能带", self.ask("卡组添加 " + self.codes[1] + "," + self.codes[0])
        )
        self.assertIn(
            "场地最多", self.ask("卡组添加 " + self.codes[10] + "," + self.codes[11])
        )
        self.assertIn("999999", self.ask("卡组添加 999999"))
        with game(self.path) as g:
            self.assertEqual(g.player("1")["decks"]["月亮"], [self.ids[0]])

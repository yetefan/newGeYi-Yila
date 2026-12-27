"""Use synthetic players, cards and messages only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "newGeYi"))
from cards.commands import dispatch, parse
from cards.core import game, dump
from cards.service import Cards


class Transfers(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=ROOT / "_tmp_tests")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        with game(self.path) as g:
            for i, name in enumerate(("甲", "乙", "夜 光", "底稿"), 1):
                card = dict(name=name, type="角色", star=1, series=[], state="草稿" if i==4 else "发布")
                g.q("insert into cards values(?,?,?,?)", g.s, name, str(i), dump(card))
        with game(self.path) as g:
            self.code = g.index["cards"]
            g.receive("100001", "甲", "抽卡")
            g.player("100002")
            g.player("100003")

    def ask(self, line, u="100001", mid=""):
        with game(self.path) as g:
            return dispatch(g, u, parse(line), message=mid)

    def test_wish(self):
        for name in ("甲", "乙", "夜 光"):
            self.assertIn("已许愿", self.ask("许愿 "+name)["text"])
            self.assertIn("已在", self.ask("许愿 "+self.code[name])["text"])
        self.assertIn("未找到", self.ask("许愿 底稿")["text"])
        self.assertNotIn("底稿", self.ask("查询许愿")["text"])
        self.assertFalse(self.ask("卡牌包 "+self.code["乙"])["entries"])
        with game(self.path) as g:
            self.assertNotIn("乙", g.player("100001")["known"])
            self.assertNotIn("乙", g.found)
            g.receive("100001", "乙", "抽卡")
            self.assertNotIn("乙", g.player("100001")["wish"])
            g.cards["甲"]["state"] = "停用"
            g.q("update cards set body=? where s=? and c=?", dump(g.cards["甲"]),g.s,"甲")
        self.assertIn("已取消", self.ask("取消许愿 甲")["text"])
        self.assertIn("没有", self.ask("取消许愿 甲")["text"])
        self.ask("卡牌隐私 开")
        self.assertIn("暂无公开", self.ask("查询许愿 [CQ:at,qq=100001]","100002")["text"])

    def test_listing(self):
        c = self.code["甲"]
        self.assertIn("登记成功", self.ask("市场登记 "+c+" 换 夜 光")["text"])
        self.assertIn("夜 光", self.ask("卡牌市场","100002")["entries"][0][1])
        self.assertIn("未找到", self.ask("市场登记 "+c+" 换 底稿")["text"])
        self.assertIn("夜 光", self.ask("卡牌市场")["entries"][0][1])
        self.assertIn("已撤销", self.ask("市场撤销 "+c)["text"])
        self.assertIn("没有", self.ask("市场撤销 "+c)["text"])
        self.ask("市场登记 "+c+" 换 "+self.code["乙"])
        self.ask("卡牌锁定 "+c)
        self.assertFalse(self.ask("卡牌市场")["entries"])
        self.assertIn("解锁", self.ask("市场登记 "+c+" 换 乙")["text"])

    def test_confirmation(self):
        c = self.code["甲"]
        self.ask("许愿 "+c, "100002")
        self.ask("市场登记 "+c+" 换 乙")
        req = "卡牌赠送 "+c+"[OP:at,id=100002]"
        gift = self.ask(req, mid="one")
        self.assertIsNone(self.ask(req, mid="one"))
        key = re.search("确认赠送 ([a-f0-9]{10})",gift["text"])[1]
        cmd = "[CQ:reply,id=42][CQ:at,qq=100001] 确认赠送 "+key.upper()
        self.assertNotIn("完成",self.ask(cmd, "100003")["text"])
        self.assertNotIn("完成",self.ask(cmd)["text"])
        self.assertIn("完成",self.ask(cmd,"100002")["text"])
        self.assertNotIn("完成",self.ask(cmd,"100002")["text"])
        with game(self.path) as g:
            self.assertFalse(g.items("100001"))
            self.assertEqual(len(g.items("100002")),1)
            self.assertFalse(g.player("100002")["wish"])
            self.assertFalse(g.one("select 1 from market"))

    def test_expired(self):
        req = self.ask("赠送卡牌 @100002 "+self.code["甲"])
        key = req["text"].split("确认赠送 ")[1][:10]
        with game(self.path) as g:
            g.q("update trades set expiry=?",g.ts)
        self.assertIn("过期",self.ask("确认赠送 "+key,"100002")["text"])
        with game(self.path) as g:
            self.assertEqual(len(g.items("100001")),1)
            self.assertFalse(g.items("100002"))

    def test_private_market_swap(self):
        with game(self.path) as g:
            g.receive("100002","乙","抽卡")
            g.receive("100002","夜 光","抽卡")
        a,b,c = (self.code[x] for x in ("甲","乙","夜 光"))
        self.ask("卡牌隐私 开","100002")
        self.ask(f"市场登记 {b} 换 {a}", "100002")
        swap = f"卡牌交换 {a} @100002 "
        self.assertEqual(self.ask(swap+c)["text"], self.ask(swap+"999")["text"])
        offer = self.ask(swap+b)
        key = offer["text"].split("确认交换 ")[1][:10]
        self.assertIn("完成",self.ask("确认交换 "+key,"100002")["text"])
        with game(self.path) as g:
            self.assertEqual([x["c"] for x in g.items("100001")], ["乙"])
            self.assertEqual({x["c"] for x in g.items("100002")}, {"甲","夜 光"})
            self.assertFalse(g.one("select 1 from market"))

    def test_locked_after_offer(self):
        c = self.code["甲"]
        req = self.ask("卡牌赠送 "+c+" @100002")
        key = req["text"].split("确认赠送 ")[1][:10]
        self.ask("卡牌锁定 "+c)
        self.assertIn("锁定",self.ask("确认赠送 "+key,"100002")["text"])
        with game(self.path) as g:
            self.assertTrue(g.items("100001")[0]["locked"])
            self.assertFalse(g.items("100002"))
            self.assertEqual(sum(g.player("100002")["limits"]),0)

    def test_copyable_receipt_without_network(self):
        response = self.ask("卡牌赠送 "+self.code["甲"]+" @100002")
        bot = Cards.__new__(Cards)
        bot.root,bot.media = self.path,Mock()
        bot.media.image.side_effect = OSError("offline")
        with patch("cards.render.sheet"), self.assertLogs("cards.service",level="WARNING"):
            bot.deliver(None,{"fullArt":{"compression":3}},response,
                        [(None,None,"","","")],None,None,12,{})
        bot.media.say.assert_called_once_with(None,response["text"])
        bot.media.image.assert_called_once()

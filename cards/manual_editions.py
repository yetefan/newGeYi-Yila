"""用原卡 ID 关联独立的战斗规则版本。仅读取明确启用的版本。"""
from hashlib import sha256
import json

from .battle import playable
from .manual import require


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def fingerprint(text):
    return sha256(text.encode()).hexdigest()


def legacy(card):
    # 试验库只需要可公开的卡牌与战斗字段，不复制制作记录、备注或玩家资料。
    keys = ("name", "rev", "series", "tags", "star", "state", "type", "atk", "hp",
            "art", "effects", "noArena", "published")
    require(playable(card), "旧卡已停用，请复审")
    return {k:card[k] for k in keys if k in card}


def binding(num, code, card):
    return [num, code, fingerprint(encode(legacy(card)))]


def verify(db, server, version, body):
    require(fingerprint(body) == version, "战斗规则版本校验失败")
    data = json.loads(body)
    expected = data["bindings"]
    index = db.execute("select body from once where s=? and k='统一图鉴编号'", (server,)).fetchone()
    require(index, "缺少原图鉴编号")
    codes = json.loads(index[0])["cards"]
    seen = set()
    for cid, num, raw in db.execute("select c,num,body from cards where s=?", (server,)):
        if cid in expected:
            require(binding(num, codes.get(cid), json.loads(raw)) == expected[cid],
                    "旧卡或编号已变化，请复审 "+num)
            seen.add(cid)
        else:
            require(cid not in data["cards"], "衍生卡与收藏 ID 冲突")
    require(seen == expected.keys(), "战斗版本引用的旧卡缺失")
    return data["cards"]


def active_catalog(db, server):
    if not db.execute("select 1 from sqlite_master where type='table' and name='manual_editions'").fetchone():
        return None
    row = db.execute("select version,body from manual_editions where s=? and active=1", (server,)).fetchone()
    return verify(db, server, *row) if row else None


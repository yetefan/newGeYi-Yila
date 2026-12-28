"""仅供房间服务抽取和恢复胜出的人机。选择过程不接收玩家、卡组或对局。"""
from collections import Counter
from copy import deepcopy
import secrets

from .manual import Illegal, require
from .manual_accounts import validate
from .manual_editions import encode, fingerprint


ORIGINAL = (136, 130, 141, 131, 89)
SERIES = ("星穹秘法学院", "庙堂风云", "白金圣廷", "长夜守望", "诸神黄昏", "黄粱一梦")
PER_SERIES = 5
COUNT = len(ORIGINAL) + len(SERIES) * PER_SERIES


def _edition(new=False):
    # 未安装人机数据时仍允许其他模式独立运行。
    try:
        if new:
            from . import manual_challengers as edition
            from .manual_tactics import Tactics, opening
            require(callable(Tactics) and callable(opening), "缺少高难人机策略")
        else:
            from . import manual_champions as edition
        from .manual_bot_view import command
    except ImportError as exc:
        raise Illegal("缺少高难人机模块，请核对服务版本") from exc
    require(callable(command) and getattr(edition, "RULES", "")
            and getattr(edition, "REVISION", ""), "高难人机版本信息不完整")
    return edition


def _roster(edition, new=False):
    roster = getattr(edition, "CHAMPIONS", None)
    require(isinstance(roster, list) and all(
        isinstance(c, dict) and type(c.get("id")) is int and isinstance(c.get("profile"), dict)
        and isinstance(c.get("ids"), list) and all(isinstance(k, str) for k in c["ids"])
        for c in roster), "高难人机名单不完整")
    numbers = {c["id"] for c in roster}
    require(len(numbers) == len(roster), "高难人机编号重复")
    if new:
        groups = Counter(n // 1000 for n in numbers)
        require(groups == {i: PER_SERIES for i in range(1, len(SERIES)+1)}
                and all(1 <= n % 1000 <= 156 for n in numbers), "高难人机分组名单不完整")
        require(all(c["profile"].get("series") == c["id"] // 1000 and c["profile"].get("route")
                    and c["profile"].get("wing") for c in roster), "高难人机战术分组不符")
    else:
        require(numbers == set(ORIGINAL), "首届高难人机名单不完整")
    return roster


def draw_champion(champions):
    return secrets.choice(champions)


def choose(catalog, *, draw=None):
    original, newcomers = _edition(), _edition(True)
    require(original.RULES == newcomers.RULES == fingerprint(encode(catalog)),
            "高难人机与当前卡池版本不兼容，请核对规则版本")
    require(original.REVISION != newcomers.REVISION, "高难人机策略版本冲突")
    champions = _roster(original) + _roster(newcomers, True)
    # 使用标准构筑规则和完整开放池。任一牌组失效即拒绝开局，不能剔除后重抽。
    decks = set()
    for candidate in champions:
        ids = candidate["ids"]
        require(not validate(ids, catalog, catalog)["errors"], "高难人机卡组未通过标准构筑校验")
        for cid in set(ids):
            entry = catalog[cid]
            require(not {"群友系列", "圣夜颂歌"}.intersection(entry["series"])
                    and "圣诞" not in entry["definition"].get("tags", ()), "高难人机卡组含禁用卡")
            if candidate["id"] not in ORIGINAL and entry["type"] == "场地":
                require(entry["series"][0] == SERIES[candidate["id"] // 1000 - 1],
                        "高难人机分组与场地系列不符")
        decks.add(tuple(sorted(catalog[cid]["name"] for cid in ids)))
    require(len(decks) == len(champions), "高难人机卡组重复")
    chosen = (draw or draw_champion)(champions)
    require(chosen in champions, "抽签结果不在高难人机名单内")
    edition = original if chosen["id"] in ORIGINAL else newcomers
    deck = [catalog[cid]["definition"] for cid in chosen["ids"]]
    return chosen["id"], edition.REVISION, edition.RULES, deepcopy(chosen["profile"]), deck


def restore(bot_id, revision, rules):
    # 先按编号定位原届次，只核验该届，缺少新人资源也能继续首届旧局。
    require(type(bot_id) is int, "人机存档编号无效")
    new = bot_id not in ORIGINAL
    edition = _edition(new)
    require(revision == edition.REVISION and rules == edition.RULES,
            "存在旧版或不兼容的人机对局，请先用原服务完成对战")
    chosen = next((c for c in _roster(edition, new) if c["id"] == bot_id), None)
    require(chosen is not None, "人机存档与胜出名单不符，请先用原服务完成对战")
    return deepcopy(chosen["profile"])

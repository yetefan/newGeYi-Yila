"""仅供房间服务抽取和恢复胜出的人机。选择过程不接收玩家、卡组或对局。"""
from copy import deepcopy
import secrets

from .manual import Illegal, require
from .manual_accounts import validate
from .manual_editions import encode, fingerprint


def _edition():
    # 未安装人机数据时仍允许其他模式独立运行。
    try:
        from . import manual_champions as edition
        from .manual_bot_view import command
    except ImportError as exc:
        raise Illegal("缺少高难人机模块，请核对服务版本") from exc
    require(callable(command) and getattr(edition, "RULES", "")
            and getattr(edition, "REVISION", ""), "高难人机版本信息不完整")
    return edition


def _roster(edition):
    roster = getattr(edition, "CHAMPIONS", None)
    require(isinstance(roster, list) and len(roster) == 5 and all(
        isinstance(c, dict) and type(c.get("id")) is int and isinstance(c.get("profile"), dict)
        and isinstance(c.get("ids"), list) and all(isinstance(k, str) for k in c["ids"])
        for c in roster) and len({c["id"] for c in roster}) == 5, "高难人机名单不完整")
    return roster


def draw_champion(champions):
    return secrets.choice(champions)


def choose(catalog):
    edition = _edition()
    require(edition.RULES == fingerprint(encode(catalog)), "高难人机与当前卡池版本不兼容，请核对规则版本")
    champions = _roster(edition)
    # 使用标准构筑规则和完整开放池。任一牌组失效即拒绝开局，不能剔除后重抽。
    decks = set()
    for candidate in champions:
        ids = candidate["ids"]
        require(not validate(ids, catalog, catalog)["errors"], "高难人机卡组未通过标准构筑校验")
        for cid in set(ids):
            entry = catalog[cid]
            require(not {"群友系列", "圣夜颂歌"}.intersection(entry["series"])
                    and "圣诞" not in entry["definition"].get("tags", ()), "高难人机卡组含禁用卡")
        decks.add(tuple(sorted(catalog[cid]["name"] for cid in ids)))
    require(len(decks) == 5, "高难人机卡组重复")
    chosen = draw_champion(champions)
    deck = [catalog[cid]["definition"] for cid in chosen["ids"]]
    return chosen["id"], edition.REVISION, edition.RULES, deepcopy(chosen["profile"]), deck


def restore(bot_id, revision, rules):
    # 沿用开局保存的牌组和卡池快照，不查询当前收藏或重新抽签。
    edition = _edition()
    require(type(bot_id) is int and revision == edition.REVISION and rules == edition.RULES,
            "存在旧版或不兼容的人机对局，请先用原服务完成对战")
    chosen = next((c for c in _roster(edition) if c["id"] == bot_id), None)
    require(chosen is not None, "人机存档与胜出名单不符，请先用原服务完成对战")
    return deepcopy(chosen["profile"])

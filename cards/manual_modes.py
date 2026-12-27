"""对局模式。仅房间服务创建和应用设置，观战仅取延迟的公开帧。"""
import json
import secrets

from .manual import Illegal, require


def custom(data):
    require(isinstance(data,dict), "缺少自定义规则")
    rules = dict(health=30,mana=1,timed=True,budget=True,faction=True,limits=True)
    require(set(data)<=rules.keys(), "未知房间设置")
    rules.update(data)
    for k, upper in (("health",99), ("mana",12)):
        require(type(rules[k]) is int and int(k=="health")<=rules[k]<=upper, "初始生命或费用越界")
    require(all(type(rules[k]) is bool for k in ("timed","budget","faction","limits")), "开关设置无效")
    return rules


def strength(db, who, mode):
    if not db.execute("select 1 from sqlite_master where type='table' and name='manual_records'").fetchone():
        return 0
    score = {"胜":1,"平":0,"负":-1}
    return sum(score[json.loads(r[0])["outcome"]] for r in db.execute(
        "select summary from manual_records where s=? and u=? and mode=? order by rowid desc limit 30", (*who,mode)))


def play_bot(room, now):
    g = room.game
    if g.result or now < room.bot_at:
        return
    seat = room.bot_seat
    if not ((g.phase == "mulligan" and not g.sides[seat].ready)
            or (g.phase == "play" and g.active == seat)):
        return
    # 每轮调度最多执行一步。策略只拿裁剪后的可见信息，提交版本和请求号由房间补齐。
    from .manual_bot_view import command
    version = g.version + g.private[seat]
    action = command(g, seat, room.bot_profile)
    try:
        g.submit(seat, dict(action, version=version, request=secrets.token_hex(8)))
    except Illegal:
        # submit 会先推进时钟。仅忽略思考期间已因超时失效的旧局面。
        if g.version + g.private[seat] == version:
            raise
    room.bot_at = now + .7


def spectate(room, who, since, match_id):
    require(room and room.game and room.kind in ("friend","custom") and
            room.members[0]["who"][0]==who[0] and all(m["who"]!=who for m in room.members),
            "无法观战此房间")
    g,rec = room.game,room.record
    require(not match_id or match_id==room.match_id, "本场观战已结束")
    step = (g.turn-1)*2+int(g.active!=g.first)
    pos = next((p for p in reversed(rec.public) if g.result or p[0]<=step-3),None)
    if pos is None:
        return dict(waiting=True,matchId=room.match_id)
    _,index,version=pos
    frame=rec.frames[0][index]
    require(type(since) is int and 0<=since<=frame["cursor"], "请刷新观战")
    if version==0 or frame["phase"]=="mulligan":
        return dict(waiting=True,matchId=room.match_id)
    cards=list(rec.cards[0])
    def decode(rows):
        return [[json.loads(cards[j]) for j in row] for row in rows]
    # 绝不返回录像卡面索引、手牌、实际剩余费用、隐藏操作版本号或未来日志。
    public={k:frame[k] for k in ("rules","phase","active","turn","first","result","handCount",
                                  "cap","enemyCap","counts","reveal","cursor")}
    return dict(public, seat=0,version=version,matchId=room.match_id, viewer=True,
                hand=[],ownCount=len(frame["hand"]),mana=frame["cap"],timed=False,seconds=0,
                options={},rows=decode(frame["rows"]),discard=decode(frame["discard"]),
                events=g.events[since:frame["cursor"]])


import logging
import os
import re
import threading
import time
from pathlib import Path

from .admin import art, holidays
from .artwork import COMMANDS
from .commands import dispatch, parse
from .core import connect, game, uid

log = logging.getLogger(__name__)


class Cards:
    def __init__(self, runtime, root):
        from ..runtime.media import MediaSender
        self.r = runtime
        self.media = getattr(runtime, "press", None) or MediaSender(runtime)
        self.root = Path(root) / "cards"
        self.stop = threading.Event()
        self._star_lock = threading.Lock()
        self._starred = {}

    def start(self):
        threading.Thread(target=self.worker, name="yila-cards", daemon=True).start()

    def worker(self):
        while not self.stop.is_set():
            try:
                db = connect(self.root)
                try:
                    servers = [r[0] for r in db.execute("select s from servers")]
                finally:
                    db.close()
                for s in servers:
                    with game(self.root, server=s) as g:
                        holidays(g)
                        from .modes import season
                        if g.sw["系统"] and g.cfg["battle"]["switches"]["竞技场"]:
                            season(g)

                for p in (self.root / "out").glob("*"):
                    if p.suffix.lower() not in (".png", ".jpg", ".webp"):
                        continue
                    if time.time() - p.stat().st_mtime > 86400:
                        p.unlink(missing_ok=True)
            except Exception:
                log.exception("卡牌定时任务失败")
            self.stop.wait(60)

    def report(self, session, day, boards):
        try:
            with game(self.root, str(session.target_id)) as g:
                key = "日报结算:" + str(session.target_id) + ":" + day
                if not g.seen(key) and g.sw["系统"] and g.sw["日报"]:
                    g.rank(day, boards)
                    g.record(key)
            return True
        except Exception:
            log.exception("卡牌日报结算失败")
            return False

    def _star(self, msg):
        client = getattr(self.r, "reactions", None)
        if not client or not msg.message_id:
            return
        key = (msg.session.target_id, str(msg.message_id))
        with self._star_lock:
            if key in self._starred:
                return
            self._starred[key] = None
            if len(self._starred) > 8192:
                self._starred.pop(next(iter(self._starred)))
        try:
            client.react_async(msg, "卡牌指令", emoji_id="11088")
        except Exception:  # noqa: BLE001 - 表情服务不可影响卡牌指令
            log.warning("未能启动卡牌星星回应")

    def route(self, msg, chat=False):
        if (not chat and not msg.is_group and not msg.sender_is_bot
                and os.environ.get("GEYI_MANUAL_LOGIN") == "1"
                and (msg.raw_text or "").split()[:1] in (["伊菈对战登录"], ["伊菈对战卡组"])):
            # 验证码不得写入对话历史、回复缓存、公开群聊或异常日志。
            try:
                from .manual_accounts import private_command
                from .manual import Illegal
                try:
                    origin = os.environ.get("GEYI_BATTLE_ORIGIN","").strip()
                    if origin:
                        from .manual_web import origin_host
                        origin_host(origin)
                    result = private_command(self.root, msg.sender_id, msg.raw_text)
                    if origin and result.startswith("星海对决登录码"):
                        result = "星海对决 · "+origin+"\n"+result
                except Illegal as exc:
                    result = str(exc)
                from ..presentation.renderer import escape_message_text
                msg.event.send("private", msg.sender_id, escape_message_text(result))
            except Exception:
                log.warning("卡牌私聊入口暂不可用")
            return True
        if not msg.is_group or msg.sender_is_bot:
            return False
        raw = msg.raw_text or ""
        if not chat and os.getenv("GEYI_GROUP_LOGIN") == "1":
            match = re.fullmatch(r"伊菈登录 +([0-9]{6})", raw.strip())
            if match:
                # 不回显指令或玩家状态，也不进入聊天、奖励和记忆流程。
                try:
                    from .manual_accounts import Accounts
                    from .manual import Illegal
                    try:
                        Accounts(self.root).confirm_group_login(str(msg.session.target_id), str(msg.sender_id), match[1])
                    except Illegal:
                        pass
                except Exception:
                    log.warning("群聊登录暂不可用")
                return True
        parts = parse(raw)
        if bool(parts) == chat:
            return False
        if parts:
            self._star(msg)
        if chat and re.search(
            r"\[(?:OP|CQ):(?:reply|forward|node|json|xml)\b", raw, re.IGNORECASE
        ):
            return False
        text = re.sub(r"\[(?:OP|CQ):[^\]]*\]", "\x00", raw)
        if chat and not text.strip("\x00 \r\n\t"):
            return False
        group = str(msg.session.target_id)
        user = str(msg.sender_id)
        try:
            with game(self.root, group) as g:
                res = dispatch(
                    g,
                    user,
                    parts,
                    text,
                    msg.sender_name,
                    group + ":" + str(msg.message_id) if msg.message_id else "",
                )
                if chat and not res and g.sw["系统"] and not g.player(user)["ban"]:
                    announcement = g.notice(group)
                    if announcement:
                        res = {"text": announcement, "title": "", "entries": []}
                if not res:
                    return bool(parts)
                cfg = g.cfg
                scene = COMMANDS.get(parts[0]) if parts else None
                if res["title"].endswith(" · 左方胜"):
                    scene = 16
                elif res["title"].endswith(" · 右方胜"):
                    scene = 17
                elif res["title"].endswith(" · 平局"):
                    scene = 18
                if scene and not res["title"]:
                    res["title"] = parts[0]
                from .collection import mark

                header = art(g, res.get("cover"))
                raw = (
                    art(g, g.cards[res["original"]]["art"])
                    if res.get("original")
                    else None
                )
                templates = {}
                entries = []
                ownership = {}
                sources = {}
                for idx, (c, label) in enumerate(res["entries"]):
                    owner = (
                        res["owners"][idx]
                        if res.get("owners")
                        else res.get("owner", user)
                    )
                    if owner not in ownership:
                        ownership[owner] = {
                            x["c"]: mark(g, x)
                            for x in sorted(
                                g.items(owner), key=lambda x: bool(x["mark"])
                            )
                        }
                    held = ownership[owner]
                    a = (
                        cfg["battle"]["tokens"].get(c[6:])
                        if c.startswith("token:")
                        else g.cards.get(c)
                    )
                    if a and "num" in a and a["star"] not in templates:
                        templates[a["star"]] = art(
                            g,
                            cfg["levels"][a["star"] - 1].get("template")
                            or cfg["layout"].get("template"),
                        )
                    key = a.get("art") if a else None
                    if key not in sources:
                        sources[key] = art(g, key)
                    code = (
                        g.player(owner)["book"]["codes"].get(c, "") if c in held else ""
                    )
                    badge = res["marks"][idx] if res.get("marks") else held.get(c, "")
                    if res.get("public") and not res.get("marks"):
                        badge = ""
                    entries.append((a, sources[key], label, code, badge))
            try:
                self.deliver(msg, cfg, res, entries, raw, header, scene, templates)
            except OSError:
                if not (parts and parts[0] in ("抽卡", "十连抽", "全部抽卡") and res.get("draw")):
                    raise
                # The draw committed before rendering. Never repeat the draw or its upload.
                log.warning("抽卡已结算，图片未确认送达，改发文字结果")
                names = "、".join(a["name"] for a, *_ in entries[:10])
                more = "等" if len(entries) > 10 else ""
                self.media.say(msg, f"已抽 {len(entries)} 张，获得 {names}{more}。\n"
                               "图片未确认送达，可发「抽卡结果」重看，不再扣次数。")
        except Exception:
            log.exception("卡牌处理失败")
            if parts:
                try:
                    self.media.say(
                        msg,
                        "卡牌处理或发送失败。请先查「抽卡记录」「卡牌包」或「抽卡结果」，避免重复操作。",
                    )
                except Exception:
                    log.exception("卡牌回复失败")
        return bool(parts)

    def deliver(self, msg, cfg, res, entries, raw, header, scene, templates):
        from io import BytesIO

        from PIL import Image

        from .render import decode, face, sheet, token_face

        out = self.root / "out"
        out.mkdir(exist_ok=True, parents=True)
        press = self.media
        # 申请已在事务内保存。图片上传慢或失败时，接收人仍能复制申请号。
        trade_notice = res["title"] in ("赠送卡牌", "交换卡牌") and bool(entries)
        if trade_notice:
            try:
                press.say(msg, res["text"])
            except Exception:
                log.warning("交易文字回执未确认，继续发送原图")
                trade_notice = False

        def send(dest):
            press.image(msg, dest, preserve=True, mention_sender=True)

        def output(im):
            dest = out / (uid() + ".png")
            im.save(dest, compress_level=cfg["fullArt"]["compression"])
            send(dest)

        if raw:
            with Image.open(BytesIO(raw)) as im:
                ext = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}[im.format]
            dest = out / (uid() + ext)
            dest.write_bytes(raw)
            send(dest)
            return
        from .catalog import overview, table

        if res.get("tables"):
            for name, rows, notice in res["tables"]:
                output(table(name, rows, notice))
            return
        if res.get("draw") and not res.get("single"):
            output(overview(cfg, res, entries))
            return
        title = res["title"]
        fight = title in ("我的卡组", "战斗信息") or scene in (16, 17, 18)

        def display(i, compact=False):
            a, data, _, code, badge = entries[i]
            if not a:
                return None
            if "num" not in a:
                return token_face(a, cfg, data)
            note = res["notes"][i] if res.get("notes") and not compact else ""
            return face(
                a,
                cfg,
                data,
                template=templates.get(a["star"]),
                battle=fight,
                code=code,
                badge=badge,
                compact=compact,
                note=note,
            )

        if not title and not entries:
            press.say(msg, res["text"])
            return
        if title in ("收藏卡面", "战斗信息") and entries and not res.get("public"):
            output(display(0))
            if len(entries) > 1:
                output(
                    sheet(
                        cfg,
                        "关联衍生随从",
                        "",
                        [(display(i), entries[i][2]) for i in range(1, len(entries))],
                    )
                )
            return
        draw = res.get("draw", [])
        if not res.get("single"):
            size = 10 if draw else 12
            pages = max(1, (len(entries) + size - 1) // size)
            for page in range(pages):
                pics = []
                if header and not page:
                    pics.append((decode(header), "系列封面"))
                for i in range(page * size, min(len(entries), (page + 1) * size)):
                    pics.append((display(i, compact=not fight), entries[i][2]))
                heading = title + (f"    {page + 1} / {pages}" if pages > 1 else "")
                try:
                    output(sheet(cfg, heading, res["text"], pics, scene=scene))
                except Exception:
                    if not trade_notice:
                        raise
                    log.warning("交易申请已发文字，附图发送失败，请勿重复提交")
        if draw:
            for i in dict.fromkeys(e["c"] for e in draw):
                output(display(next(j for j, e in enumerate(draw) if e["c"] == i)))

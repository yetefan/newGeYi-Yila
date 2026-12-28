import base64
from datetime import datetime
from pathlib import Path
import re
import threading
import time
from uuid import uuid4

from ..context.forwards import segments, row, reply_id
from ..presentation.report_card import render_reports, MAX_PAGES
from ..runtime.media import MediaSender, UploadRejected
from ..runtime.reactions import ReactionClient
from .director import PROFILE, profile
from .drawing import save_image
from .ledger import BJ, Refused
from .layout import menu
from .production import Production, eta

COMMAND = re.compile(
    r"^(?:伊菈)?(漫画社作品|漫画社队列|漫画社额度|漫画社菜单|漫画社|我的漫画形象|修改漫画形象|我的漫画|取消漫画|画漫画|漫画续作|漫画重制|续作|重制)(.*)$",
    re.S,
)
STATUS = dict(
    queued="排队中",
    planning="规划中",
    drawing="制作中",
    ready="待发布",
    paused="暂停",
    sending="发送中",
    published="已发布",
    failed="失败",
    cancelled="已取消",
    rejected="投递被拒",
    uncertain="投递待核对",
    preparing="保存素材",
)
WAITING = "('queued','planning','drawing','paused','preparing')"


def parse(msg):
    raw = msg.raw_text
    plain = "".join(str(d.get("text", "")) for k, d in segments(raw) if k == "text").strip()
    match = COMMAND.fullmatch(plain)
    if not match:
        return
    cmd, arg = match.groups()
    if cmd == "画漫画" and not plain.startswith("伊菈"):
        return
    if cmd in ("续作", "重制") and not reply_id(raw) and not re.match(r"\s*(?:作品)?#?\d+", arg):
        return
    return cmd, arg.strip(" \n：:")


def options(s):
    mode = ""
    count = 0
    while s:
        if s.startswith("+") and not re.match(r"\+\d+\s*页", s):
            s = s[1:].lstrip()
            continue
        if re.match(r"[+\-]?\d+\.\d+\s*页", s):
            raise Refused("正文页数应为整数。")
        m = re.match(r"(日常|写实|脑洞|[+-]?\d+\s*页)\s*[ +：:，,]*", s)
        if not m:
            break
        if m[1].endswith("页"):
            if count or len(m[1]) > 8 or not 1 <= int(m[1][:-1]) <= MAX_PAGES:
                raise Refused(f"请指定 1 至 {MAX_PAGES} 页正文，或省略页数。")
            count = int(m[1][:-1])
        else:
            if mode:
                raise Refused("请选择一种创作模式。")
            mode = m[1]
        s = s[m.end() :]
    return mode or "日常", count, s


def queue_text(rows):
    result = ["【漫画社队列】"]
    for n, item in enumerate(rows, 1):
        left = eta(max(0, item["total"] - item["done"])) if item["total"] else "分镜待定"
        result.append(
            f"{n:02d}   任务 T{item['id']:03d}  {item['title'] or '尚未定稿'} · {STATUS[item['status']]}"
        )
        result.append(f"完成 {item['done']}/{item['total'] or '—'} 格    ·    预计剩余 {left}")
    return "\n".join(result) if rows else "【漫画社队列】\n暂无排队中的作品。"


def catalog(rows, mine, page):
    out = [f"【{'我的漫画' if mine else '漫画社作品'}】", f"第 {page} 页    ·    发「漫画社作品 编号」阅读"]
    for item in rows:
        out.append(f"#{item['number']:03d}   {item['title']}    ·    第 {item['episode']} 话")
        out.append(f"{item['mode']}    /    {item['pages']} 页    /    {item['author']}")
    return "\n".join(out + ([] if rows else ["本页暂无作品。"]))


def profile_text(item):
    d = item["detail"]
    return "\n".join(
        [
            "【我的漫画形象】",
            f"{d['name']}    ·    第 {item['version']} 版",
            "发型与发色   " + d["hair"],
            "瞳色   " + d["eyes"],
            "体型   " + d["build"],
            "衣着   " + d["outfit"],
            "特征   " + d["features"],
            "修改漫画形象 + 新设定，可附参考图",
        ]
    )


def material(rows, user, bot_id=""):
    accounts = {"A": user} if user else {}
    lines = []
    for r in rows:
        uid = r["uid"]
        who = ""
        if uid and uid == bot_id and not r.get("forwarded"):
            who = "Y"
        elif uid and r.get("trusted") and not r.get("forwarded"):
            who = next((k for k, v in accounts.items() if v == uid), "")
            if not who and len(accounts) < 24:
                who = "U" + str(len(accounts) + 1)
                accounts[who] = uid
        lines.append((who or "访客") + " " + r["text"][:600])
    return dict(accounts=accounts, records=lines)


class Studio(Production, MediaSender):
    def route(self, msg):
        parsed = parse(msg)
        if not parsed:
            return False
        key = msg.session.as_text()
        mid = str(msg.message_id or uuid4().hex)
        try:
            with self.db.tx() as c:
                if not c.execute(
                    "INSERT OR IGNORE INTO reactions VALUES(?,?,?)", (key, mid, time.time())
                ).rowcount:
                    return True
            if msg.is_group:
                client = self.r.reactions
                if not client.enabled():
                    client = ReactionClient(self.r.config | {"reaction_enabled": True})
                try:
                    threading.Thread(
                        target=client.react,
                        args=(msg, "漫画社"),
                        kwargs={"emoji_id": self.db.config()["emoji"]},
                        daemon=True,
                    ).start()
                except Exception:
                    self.db.fault(0, "reaction unavailable")
            self.handle(msg, *parsed)
        except Refused as exc:
            self.say(msg, str(exc))
        except Exception as exc:
            self.db.fault(0, "route " + type(exc).__name__)
            self.say(msg, "漫画社暂时无法处理这条指令，请稍后查看队列或作品目录。")
        return True

    def card(self, msg, body=None, left=""):
        p = self.db.home / f"card-{uuid4().hex}.png"
        files = []
        try:
            files = [Path(x) for x in render_reports(body, p)] if body else [Path(menu(p, left))]
            if not files:
                raise ValueError()
            self.image(msg, *files)
        except TimeoutError:
            self.db.fault(0, "menu timeout")
        except Exception:
            self.say(
                msg,
                body
                or f"伊菈画漫画 [模式] [页数] 内容\n漫画社作品 · 我的漫画 · 我的漫画形象 · 漫画社队列\n剩余 {left}",
            )
        finally:
            for path in files:
                path.unlink(missing_ok=True)

    def inputs(self, msg, mid):
        current = row("", msg.sender_id, "", 0, msg.raw_text)
        evidence = []
        if mid:
            item = self.r.records.lookup(msg, mid)
            if not item:
                raise Refused("找不到引用消息，请重新引用或转发。")
            evidence.append(item)
        if current["forwards"]:
            evidence.append(current)
        records = []
        for item in evidence:
            try:
                records.extend(self.r.records.expand(msg, item))
            except ValueError:
                raise Refused("引用或聊天记录无法完整读取，请重新转发。") from None
        if any(r.get("origin_group") and r["origin_group"] != msg.session.target_id for r in records):
            raise Refused("无法使用其他群的聊天记录。")
        urls = current["images"] + [url for item in records for url in item["images"]]
        if any("【图片或表情包】" in a["text"] and not a["images"] for a in records + [current]):
            raise Refused("图片已过期或无法读取，请重新上传。")
        if len(urls) > 5:
            raise Refused("这次图片过多，请选取至多 5 张作为参考。")
        images = []
        for url in urls:
            value = self.r.images._to_data_url(url)
            if not value:
                raise Refused("图片已过期或无法读取，请重新上传。")
            images.append(base64.b64decode(value.partition(",")[2], validate=True))
        return material(
            records, msg.sender_id, str(getattr(getattr(msg.event, "bot_info", None), "id", ""))
        ), images

    def handle(self, msg, cmd, arg):
        scope = msg.session.as_text()
        master = self.r.permissions.is_master(msg)
        user = msg.sender_id
        left = lambda: "不限" if master else f"{self.db.remaining(user)} / 5"
        mid = reply_id(msg.raw_text)
        if cmd in ("漫画社", "漫画社菜单", "漫画社额度", "漫画社队列", "我的漫画形象") and arg:
            raise Refused("发「伊菈漫画社」查看指令示例。")
        if cmd in ("漫画社", "漫画社菜单"):
            return self.card(msg, left=left())
        if cmd == "漫画社额度":
            return self.say(msg, f"本期剩余 {left()}，北京时间 18:00 更新。")
        if cmd == "漫画社队列":
            rows = self.db.rows(
                f"SELECT * FROM jobs WHERE scope=? AND status IN {WAITING} ORDER BY priority DESC,id", scope
            )
            body = queue_text(rows)
            pending = self.db.rows(
                f"SELECT id,scope,total,done,status FROM jobs WHERE status IN {WAITING} AND status!='paused' ORDER BY priority DESC,id"
            )
            own = next((k for k, x in enumerate(pending) if x["scope"] == scope), None)
            if own is not None:
                before = pending[:own]
                wait = (
                    "待分镜"
                    if any(not x["total"] for x in before)
                    else eta(sum(x["total"] - x["done"] for x in before))
                )
                body += f"\n本群首部作品前方 {own} 部，预计排队 {wait}。"
            return self.card(msg, body)
        if cmd in ("漫画社作品", "我的漫画"):
            if cmd == "漫画社作品" and re.fullmatch(r"#?[0-9]{1,12}", arg):
                item = self.db.published(int(arg.lstrip("#")), scope)
                if item.get("scope") != scope or item["status"] != "published":
                    raise Refused("没有找到本群的这部作品。")
                try:
                    return self.send_book(item)
                except TimeoutError:
                    raise Refused("发送回执尚未确认，请先检查聊天记录。") from None
            match = re.fullmatch(r"第?([1-9]\d{0,4})页", arg or "1页")
            if not match:
                raise Refused("发「漫画社作品 001」阅读，或加「第2页」翻页。")
            page = int(match[1])
            mine = cmd == "我的漫画"
            rows = self.db.rows(
                """SELECT j.*, e.number FROM jobs j JOIN issues e ON e.job=j.id
                   WHERE j.scope=? AND j.status='published' AND (?=0 OR j.user=?)
                   ORDER BY e.number DESC LIMIT 10 OFFSET ?""",
                scope,
                int(mine),
                user,
                (page - 1) * 10,
            )
            return self.card(msg, catalog(rows, mine, page))
        if cmd == "取消漫画":
            if not re.fullmatch(r"[Tt#]?\d{1,12}", arg):
                raise Refused("请发「取消漫画 任务编号」。")
            i = int(arg.lstrip("Tt#"))
            self.db.command(i, "cancel", user, scope)
            self.cleanup(i)
            return self.say(msg, f"已取消任务 T{i:03d}，本期剩余 {left()}。")
        if cmd == "我的漫画形象":
            p = self.db.profile(user)
            if not p:
                raise Refused("还没有形象。可发「修改漫画形象 + 设定」，或在首次出场时自动建档。")
            self.card(msg, profile_text(p))
            if p["ref"]:
                self.image(msg, self.db.home.parent / p["ref"])
            return
        if cmd == "修改漫画形象":
            _, images = self.inputs(msg, mid)
            if not arg and not images:
                raise Refused("请附上外貌设定或参考图。")
            if len(images) > 1:
                raise Refused("请提供一张标准参考图。")
            return self.edit(user, scope, arg, images)
        parent = 0
        kind = "投稿"
        if cmd in ("续作", "重制", "漫画续作", "漫画重制"):
            kind = cmd[-2:]
            number = re.match(r"(?:作品)?#?(\d{1,12})(?!\d)\s*", arg)
            quoted = self.db.one("SELECT job FROM receipts WHERE scope=? AND mid=?", scope, mid)
            if quoted:
                parent = quoted["job"]
                mid = ""
            elif number:
                parent = self.db.published(int(number[1]), scope).get("id")
                if not parent:
                    raise Refused("未找到本群已发布的原作。")
                arg = arg[number.end() :]
            if not parent:
                raise Refused("请引用本群漫画，或提供原作编号。")
        mode, count, s = options(arg)
        if len(s) > 8000:
            raise Refused("单次素材请控制在 8000 字内。")
        if not parent and mid:
            cited = self.db.one("SELECT job FROM receipts WHERE scope=? AND mid=?", scope, mid)
            if cited:
                ref = self.db.get(cited["job"])
                if ref["scope"] != scope or ref["status"] != "published":
                    raise Refused("原作不可用。")
                parent = cited["job"]
                mid = ""
        if parent:
            ref = self.db.get(parent)
            if ref.get("scope") != scope or ref["status"] != "published":
                raise Refused("未找到本群已发布的原作。")
            if not any(arg.startswith(label) for label in ("日常", "写实", "脑洞")) and not re.match(
                r"\d+\s*页\s*(日常|写实|脑洞)", arg
            ):
                mode = ref["mode"]
        source, images = self.inputs(msg, mid)
        source["text"] = s[:8000] or ("改编所附素材" if images or source["records"] else "自由创作")
        token = scope + "|" + (msg.message_id or uuid4().hex)
        i, fresh = self.db.submit(
            token,
            scope,
            user,
            msg.sender_name[:32],
            source,
            mode,
            count,
            kind,
            parent,
            master=master,
            prepared=bool(images),
        )
        if not fresh:
            return
        if images:
            try:
                for k, raw in enumerate(images):
                    save_image(raw, self.db.folder(i) / f"input-{k}.png")
                self.db.update(i, status="queued")
            except Exception:
                self.db.update(i, status="failed", charged=0)
                self.cleanup(i)
                raise Refused("无法保存参考图，已返还次数。") from None
        ahead = self.db.rows(
            f"SELECT total,done FROM jobs WHERE id<? AND status IN {WAITING} AND status!='paused'", i
        )
        wait = (
            "分镜待定"
            if any(not x["total"] for x in ahead)
            else eta(sum(x["total"] - x["done"] for x in ahead))
        )
        self.say(
            msg,
            f"投稿已受理 · 前方 {len(ahead)} 部 · 预计排队 {wait} · 本期剩余 {left()}。定稿后告知制作时间。",
        )

    def edit(self, user, scope, arg, images):
        ref = ""
        if images:
            ref = "comics/people/" + uuid4().hex + ".png"
            save_image(images[0], self.db.home.parent / ref)
        try:
            detail = self.director.request(
                self.db.config(),
                scope,
                [0, 3],
                PROFILE,
                dict(settings=arg[:2400]),
                [self.db.home.parent / ref] if ref else [],
                profile,
            )
            item = self.db.profile(user, detail, ref)
        except Exception:
            if ref:
                (self.db.home.parent / ref).unlink(missing_ok=True)
            raise Refused("未能生成形象，原档案已保留。") from None
        self.message(scope, f"漫画形象已更新至第 {item['version']} 版，今后的新作品将使用此版本。")

    def message(self, scope, text):
        bot, _, _, kind, host, target = scope.split(":")
        event = self.r.make_proactive_event(bot)
        if event:
            from ..presentation.renderer import escape_message_text

            event.send(kind, target, escape_message_text(text), **({"host_id": host} if host != "-" else {}))

    def tell(self, j, text):
        try:
            self.message(j["scope"], text)
        except Exception:
            self.db.fault(j["id"], "notice")

    def daily_card(self, scope, day, path):
        item = self.db.one(
            "SELECT * FROM jobs WHERE scope=? AND day=? AND kind='每日' AND status='ready'", scope, day
        )
        if not item:
            return path
        from PIL import Image, ImageDraw
        from ..presentation import theme as t
        from .layout import fit

        dest = path.with_name(path.stem + "-comic.png")
        with Image.open(path) as src:
            w, h = src.size
            page = t.background(w, h + 348)
            page.paste(src, (0, 0))
        with Image.open(self.db.folder(item["id"]) / "pages" / "000.png") as cover:
            cover.thumbnail((194, 278))
            page.paste(cover, (85, h + 32))
        d = ImageDraw.Draw(page)
        d.text((324, h + 57), "伊菈漫画社     /     每日连载", font=t.font(26), fill=t.SILVER)
        d.text((324, h + 115), item["title"], font=fit(item["title"], w - 390, 54, 22, True), fill=t.CREAM)
        d.text(
            (324, h + 223),
            f"正文 {item['pages']} 页     ·     随报附送",
            font=t.font(24),
            fill=t.SILVER,
        )
        page.convert("RGB").save(dest)
        return dest

    def schedule(self, now=None):
        daily = self.r.daily_report
        if not daily or not self.db.config()["daily"] or not daily.enabled():
            return 15
        stamp = time.time() if now is None else now
        clock = datetime.fromtimestamp(stamp, BJ)
        end = clock.replace(hour=17, minute=0, second=0, microsecond=0)
        if clock < end:
            return min(30, (end - clock).total_seconds())
        day = end.date().isoformat()
        with self.db.tx() as c:
            c.execute("DELETE FROM reactions WHERE stamp<?", (stamp - 3 * 86400,))
        with daily.store._connection() as c:
            params = (end.timestamp() - 86400, end.timestamp())
            keys = c.execute(
                "SELECT DISTINCT session_key FROM messages WHERE occurred_at>=? AND occurred_at<?", params
            ).fetchall()
            for item in keys:
                scope = item[0]
                session = daily._session(scope)
                token = "daily|" + day + "|" + scope
                if (
                    not session
                    or not daily.enabled(scope, session.target_id)
                    or self.db.one("SELECT id FROM jobs WHERE token=?", token)
                ):
                    continue
                if scope not in daily._joined_groups.get(session.bot_hash, {scope}):
                    continue
                rows = c.execute(
                    """SELECT sender_id,text FROM messages WHERE session_key=? AND occurred_at>=?
                    AND occurred_at<? ORDER BY occurred_at,id""",
                    (scope, *params),
                ).fetchall()
                stride = max(1, (len(rows) + 119) // 120)
                bots = (getattr(getattr(self.r, "proc", None), "Proc_data", {}) or {}).get(
                    "bot_info_dict", {}
                )
                bot_id = str(getattr(bots.get(session.bot_hash), "id", ""))
                source = material(
                    [dict(uid=x[0], text=x[1][:160], trusted=True) for x in rows[::stride]], "", bot_id
                )
                self.db.submit(token, scope, "", "伊菈漫画社", source, kind="每日", day=day, now=stamp)
        return 30

    def deliver(self, now=None):
        stamp = time.time() if now is None else now
        for j in self.db.rows(
            "SELECT * FROM jobs WHERE status='ready' AND due<=? ORDER BY priority DESC,id", stamp
        ):
            bot = j["scope"].split(":")[0]
            bots = (getattr(getattr(self.r, "proc", None), "Proc_data", {}) or {}).get("bot_info_dict", {})
            if bot not in bots:
                continue
            if j["kind"] == "每日":
                daily = self.r.daily_report
                if not self.db.config()["daily"]:
                    continue
                publish = datetime.fromisoformat(j["day"]).replace(hour=18, tzinfo=BJ)
                if (
                    stamp < publish.timestamp()
                    or not daily
                    or not daily.enabled(j["scope"], j["scope"].split(":")[-1])
                ):
                    continue
                if j["scope"] not in daily._joined_groups.get(bot, {j["scope"]}):
                    continue
                report = daily.store.get_report(j["scope"], j["day"]) or {}
                if report.get("state") != "sent" and stamp < publish.timestamp() + 300:
                    continue
            with self.db.tx() as c:
                if not c.execute(
                    "UPDATE jobs SET status='sending' WHERE id=? AND status='ready'", (j["id"],)
                ).rowcount:
                    continue
            try:
                self.send_book(j, record=True)
                j["number"] = self.db.publish(j["id"])
            except UploadRejected:
                n = j["retries"] + 1
                if n < 3:
                    self.db.update(j["id"], status="ready", retries=n, due=stamp + 30 * n)
                elif j["error"] == "reprint":
                    self.db.update(j["id"], status="published", error="", retries=n)
                else:
                    self.db.update(j["id"], status="rejected", charged=0, retries=n)
                    if j["kind"] != "每日":
                        self.tell(
                            j,
                            f"漫画未能送达，成品已保留。"
                            + ("本次投稿次数已返还。" if j["charged"] else "未扣除次数。"),
                        )
                self.db.fault(j["id"], "adapter rejected")
            except Exception as exc:
                self.db.update(j["id"], status="uncertain")
                self.db.fault(j["id"], "send " + type(exc).__name__)
            else:
                # The book is already published. A failed ping must never requeue it.
                self.notify_author(j)
        return 2

    def notify_author(self, j):
        _, _, _, kind, _, target = j["scope"].split(":")
        if (kind != "group" or j["kind"] not in ("投稿", "续作", "重制")
                or j["error"] == "reprint" or not re.fullmatch(r"[1-9][0-9]*", j["user"] or "")):
            return
        # A mention inside a forwarded node is only part of the chat history.
        message = [
            {"type": "at", "data": {"qq": j["user"]}},
            {"type": "text", "data": {"text": f" 你的漫画 #{j['number']:03d} 已出刊，点开上面的消息就能看啦。"}},
        ]
        try:
            data = self.llbot("send_group_msg", {"group_id": int(target), "message": message}, 15)
            self.save_receipt(j, data)
        except Exception as exc:
            self.db.fault(j["id"], "notice " + type(exc).__name__)

    def save_receipt(self, j, data, sent=None):
        mid = data.get("message_id") if isinstance(data, dict) else None
        if not mid or mid == "0":
            raise TimeoutError("no receipt")
        with self.db.tx() as c:
            c.execute("INSERT OR REPLACE INTO receipts VALUES(?,?,?)", (j["scope"], str(mid), j["id"]))
            if sent is not None:
                c.execute("UPDATE jobs SET sent=? WHERE id=?", (sent, j["id"]))

    def send_book(self, j, record=False):
        bot, _, _, kind, _, target = j["scope"].split(":")
        info = (self.r.proc.Proc_data["bot_info_dict"])[bot]
        paths = sorted((self.db.folder(j["id"]) / "pages").glob("*.png"))
        if len(paths) != j["pages"] + 1 or any(
            p.name != f"{i:03d}.png" or not p.is_file() or not p.stat().st_size for i, p in enumerate(paths)
        ):
            raise OSError("incomplete")
        # An older release may have acknowledged the first eight pages already.
        cursor = j["sent"] if record else 0
        if cursor == len(paths):
            return
        if not 0 <= cursor < len(paths):
            raise OSError("invalid delivery cursor")
        recipient = {"group_id" if kind == "group" else "user_id": int(target)}
        images = [dict(type="image", data=dict(file=p.resolve().as_uri())) for p in paths[cursor:]]
        nodes = [
            dict(type="node", data=dict(name="伊菈漫画社", uin=str(info.id), content=[image]))
            for image in images
        ]
        try:
            data = self.llbot("send_" + kind + "_forward_msg", dict(recipient, messages=nodes), 120)
        except UploadRejected:
            # Same single multi-image message as the press. Never retry on ambiguous delivery.
            data = self.llbot("send_" + kind + "_msg", dict(recipient, message=images), 120)
        self.save_receipt(j, data, len(paths) if record else None)

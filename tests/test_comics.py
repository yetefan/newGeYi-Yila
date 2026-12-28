"""Isolated production ledger, adapter, model and calendar integration."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch
import pytest
from PIL import Image
from newGeYi.comics.ledger import cycle, Refused, BJ, dump
from newGeYi.comics.drawing import DEFAULT, PREFIX, n_body
from newGeYi.comics.director import validate, review
from newGeYi.comics.production import eta
from newGeYi.comics.service import Studio, options, parse
from newGeYi.comics.admin import handle
from newGeYi.runtime.daily_report import DailyReportService
from newGeYi.models import IncomingMessage, SessionKey
from newGeYi.runtime.media import UploadRejected
from newGeYi.context.forwards import Records
from newGeYi.routing.permissions import Permissions


def at(h, m=0):
    return datetime(2026, 12, 28, h, m, tzinfo=BJ).timestamp()


@pytest.fixture
def studio(tmp_path):
    r = Mock(config={}, permissions=Permissions({}))
    r.store.get_setting.side_effect = lambda key, *a: "1" if "daily_report.enabled:" in key else ""
    r.proc = SimpleNamespace(Proc_data={"bot_info_dict": {"a": SimpleNamespace(id=22222)}})
    r.gateway.background.provider_names.return_value = ["demo"]
    r.daily_report = DailyReportService(r, tmp_path)
    r.records = Records(r)
    r.reactions.enabled.return_value = True
    r.comics = Studio(r, tmp_path)
    return r.comics


def message(text, mid="1", group="30001", stamp=None):
    session = SessionKey("a", "qq", "onebot", "group", "", group)
    return IncomingMessage(
        session,
        mid,
        "10001",
        "小雨",
        text,
        text,
        True,
        False,
        SimpleNamespace(data=SimpleNamespace(sender={"role": "admin"})),
        None,
        received_at=stamp or at(16),
    )


def test_atomic_limit_replay_and_refund(studio):
    db = studio.db

    def add(i):
        try:
            return db.submit(str(i), "a", "u", "a", {}, now=at(17))[1]
        except Refused:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(add, [1] * 10)) == 1
        assert sum(pool.map(add, range(2, 15))) == 4
    assert db.remaining("u", at(17)) == 0
    assert db.remaining("u", at(18)) == 5
    db.command(1, "cancel", "u", "a")
    assert db.remaining("u", at(17)) == 1
    assert db.remaining("u", at(18)) == 5
    db.submit("m", "a", "u", "a", {}, master=True, now=at(17))
    assert db.remaining("u", at(17)) == 1
    assert cycle(at(17, 59)) != cycle(at(18))


def test_comic_estimate_includes_margin_once():
    assert eta(-1) == eta(0) == "0 秒"
    assert eta(1) == "1 分钟 30 秒"
    assert eta(2) == "3 分钟"
    assert eta(7) == "10 分钟 30 秒"
    assert eta(24) == "36 分钟"


def test_queue_estimate_matches_panel(studio):
    db = studio.db
    i = db.submit("eta", "s", "u", "author", {})[0]
    assert handle(studio, {}, False)["queue"][0]["eta"] == ""
    db.update(i, total=7, done=4)
    assert handle(studio, {}, False)["queue"][0]["eta"] == "4 分钟 30 秒"
    msg = message("漫画社队列")
    own = db.submit("eta-own", msg.session.as_text(), "v", "author", {})[0]
    db.update(own, total=7, done=2)
    studio.card = Mock()
    studio.handle(msg, "漫画社队列", "")
    body = studio.card.call_args.args[1]
    assert "预计剩余 7 分钟 30 秒" in body
    assert "前方 1 部，预计排队 4 分钟 30 秒" in body


def test_threshold_once(studio):
    db = studio.db
    with ThreadPoolExecutor(max_workers=6) as pool:
        values = list(pool.map(lambda _: db.begin_n(56, at(17)), range(58)))
    assert sum(x[1] for x in values) == 1
    assert db.stats(at(17))["calls"] == 58 and db.stats(at(18))["calls"] == 0


def test_n_protocol_and_pause(studio, tmp_path):
    bk = studio.backend
    bk.key = lambda: "private"
    args = (DEFAULT, tmp_path / "sample.png", 123, "rain", "text", (768, 768))
    body = n_body(DEFAULT, 123, PREFIX + " rain", "text", (768, 768))
    assert body["input"].count(PREFIX) == 1
    assert body["parameters"]["qualityToggle"] is False
    with patch("newGeYi.comics.backend.requests.post") as send, patch("newGeYi.comics.backend.time.sleep"):
        send.side_effect = [
            SimpleNamespace(status_code=n, headers={"Retry-After": "0"}, content=b"") for n in (429, 503, 403)
        ]
        with pytest.raises(RuntimeError):
            bk.n(*args)
        with pytest.raises(RuntimeError):
            bk.n(*args)
        assert send.call_count == 3
        assert studio.db.stats()["calls"] == 3
        assert studio.db.config()["n_paused"]
        studio.r._notify_owner.assert_called_once()


def test_scheduler_and_cutoff(studio, tmp_path):
    daily = studio.r.daily_report
    for g in ("30001", "30002"):
        for i, stamp in enumerate([at(17) - 86400, at(17) - 1, at(17), at(17, 30)]):
            daily.record(message(g + str(i), str(i), g, stamp))
    studio.schedule(at(16, 59))
    assert not studio.db.rows("SELECT id FROM jobs")
    studio.schedule(at(17))
    Studio(studio.r, tmp_path).schedule(at(17, 45))
    jobs = studio.db.rows("SELECT * FROM jobs")
    assert len(jobs) == 2
    for j in jobs:
        assert j["charged"] == 0 and j["mode"] == "日常"
        group = j["scope"].split(":")[-1]
        assert json.loads(j["source"])["records"] == ["U1 " + group + "0", "U1 " + group + "1"]
        assert len(daily.store.day_messages(j["scope"], "2026-12-28")) == 2
        assert len(daily.store.day_messages(j["scope"], "2026-12-27")) == 1
        assert len(daily.store.day_messages(j["scope"], "2026-12-29")) == 1
        studio.db.update(j["id"], status="ready")
    studio.send_book = Mock()
    daily.store.get_report = Mock(return_value={"state": "sent"})
    studio.deliver(at(17, 59))
    studio.send_book.assert_not_called()
    studio.deliver(at(18))
    studio.deliver(at(18, 1))
    assert studio.send_book.call_count == 2


@pytest.mark.parametrize(
    "text",
    [
        "伊菈漫画社",
        "伊菈画漫画",
        "伊菈画漫画 脑洞 6页 梦",
        "漫画社作品 001",
        "我的漫画",
        "我的漫画形象",
        "修改漫画形象 绿眼睛",
        "漫画社队列",
        "取消漫画 12",
        "漫画社额度",
        "漫画社错误",
        "[OP:reply,id=334]续作",
        "重制 12 小船",
    ],
)
def test_all_react_only_once(studio, text):
    with patch("newGeYi.comics.service.threading.Thread") as thread:
        studio.handle = Mock()
        assert studio.route(message(text)) and studio.route(message(text))
        assert not studio.route(message("普通聊天", "22"))
        assert thread.call_count == 1 and thread.call_args.kwargs["kwargs"]["emoji_id"] == "127878"


def test_commands(studio):
    assert options("6页 脑洞 太空歌剧") == ("脑洞", 6, "太空歌剧")
    assert options("") == ("日常", 0, "")
    with pytest.raises(Refused):
        options("21页")
    assert not parse(message("画漫画"))
    studio.say = Mock()
    for i in range(6):
        studio.route(message("伊菈画漫画 写实 1页 留下原始配置", str(i)))
    assert studio.db.remaining("10001") == 0
    assert studio.db.config()["threshold"] == 56
    assert len(studio.db.rows("SELECT id FROM jobs")) == 5
    studio.route(message("取消漫画 1", "10"))
    assert studio.db.remaining("10001") == 1


def test_sources(studio):
    original = message("被引用的素材", "42")
    studio.r.records.recent(original, add=True)
    src, images = studio.inputs(message("伊菈画漫画"), "42")
    assert "被引用的素材" in str(src)
    studio.r.images._to_data_url.return_value = ""
    with pytest.raises(Refused):
        studio.inputs(message("[CQ:image,url=https://invalid.example/x]伊菈画漫画"), "")
    with patch("newGeYi.context.forwards.api", return_value={}):
        with pytest.raises(Refused):
            studio.inputs(message("伊菈画漫画"), "444")
    with patch(
        "newGeYi.context.forwards.api",
        return_value={
            "messages": [
                {"sender": {"user_id": "10001"}, "content": [{"type": "text", "data": {"text": "转发片段"}}]}
            ]
        },
    ):
        src, _ = studio.inputs(message("伊菈画漫画[CQ:forward,id=x]"), "")
        assert "转发片段" in str(src)


def test_scope_parent_permissions_versions(studio):
    db = studio.db
    i = db.submit("a", "g", "u", "a", {})[0]
    db.command(i, "pause")
    db.command(i, "top")
    db.command(i, "resume")
    with pytest.raises(Refused):
        db.command(i, "delete", "u", "g")
    with pytest.raises(Refused):
        db.command(i, "cancel", "other", "g")
    db.update(i, status="published")
    with pytest.raises(Refused):
        db.submit("b", "x", "u", "a", {}, parent=i)
    k = db.submit("c", "g", "u", "a", {}, parent=i, kind="续作")[0]
    l = db.submit("d", "g", "u", "a", {}, parent=i, kind="重制")[0]
    assert db.get(k)["episode"] == 2 and db.get(l)["episode"] == 1
    db.command(i, "delete")
    assert db.submit("e", "g", "u", "a", {})[0] > l
    assert db.profile("u", {"name": "雨"})["version"] == 1
    assert db.profile("u", {"name": "光"})["version"] == 2
    assert db.profile("u", {}, auto=True)["detail"]["name"] == "光"


def test_dual_failure(studio):
    db = studio.db
    studio.tell = Mock()
    for daily in (True, False):
        i = db.submit(str(daily), "g", "u", "a", {}, kind="每日" if daily else "投稿")[0]
        studio.step = Mock(side_effect=RuntimeError("test"))
        studio.work()
        assert db.get(i)["status"] == "failed" and db.remaining("u") == 5
    studio.tell.assert_called_once()


def ready_book(studio, pages=2, *, scope=None, kind="投稿", user="10001"):
    db = studio.db
    scope = scope or message("").session.as_text()
    i = db.submit("x", scope, user, "a", {}, kind=kind)[0]
    db.update(i, status="ready", pages=pages)
    path = db.folder(i) / "pages"
    path.mkdir(parents=True)
    for k in range(pages + 1):
        Image.new("RGB", (128, 128)).save(path / f"{k:03d}.png")
    return i


def test_directory_lists_enabled_comic_command():
    from newGeYi.presentation.departments import sections
    for features, expected in [(("comics",), True), (("cards", "daily"), False)]:
        rows = sections("", {"features": features})
        assert ("伊菈漫画社" in [cmd for _, _, commands in rows for cmd in commands]) == expected
    commands = next(row for title, _, row in sections("", {}) if title == "业务部门")
    assert commands == ["伊菈出版社", "伊菈卡牌社", "伊菈统计社", "伊菈漫画社"]
    assert parse(message(commands[-1])) == ("漫画社", "")


@pytest.mark.parametrize("pages", [1, 8, 20])
def test_whole_book_then_one_group_mention(studio, pages):
    i = ready_book(studio, pages)
    studio.llbot = Mock(side_effect=[{"message_id": 41}, {"message_id": 42}])
    studio.deliver(at(18))
    studio.deliver(at(18, 1))
    book, ping = studio.llbot.call_args_list
    assert book.args[0] == "send_group_forward_msg"
    assert book.args[1]["group_id"] == ping.args[1]["group_id"] == 30001
    nodes = book.args[1]["messages"]
    assert [n["data"]["content"][0]["data"]["file"].rsplit("/", 1)[-1] for n in nodes] == [
        f"{k:03d}.png" for k in range(pages + 1)
    ]
    assert ping.args[0] == "send_group_msg"
    assert ping.args[1]["message"][0] == {"type": "at", "data": {"qq": "10001"}}
    assert f"#{i:03d}" in ping.args[1]["message"][1]["data"]["text"]
    assert {r["mid"] for r in studio.db.rows("SELECT mid FROM receipts WHERE job=?", i)} == {"41", "42"}
    assert studio.db.get(i)["sent"] == pages + 1
    assert studio.db.get(i)["status"] == "published"


def test_mention_timeout_cannot_replay_or_refund_book(studio):
    i = ready_book(studio)
    studio.llbot = Mock(side_effect=[{"message_id": 41}, TimeoutError(), {"message_id": 43}, {"message_id": 44}])
    studio.deliver(at(18))
    studio.deliver(at(18, 1))
    assert studio.db.get(i)["status"] == "published" and studio.db.get(i)["charged"]
    assert studio.llbot.call_count == 2
    studio.handle(message("漫画社作品 001"), "漫画社作品", str(i))
    studio.db.command(i, "resend")
    studio.deliver(at(18, 2))
    assert [entry.args[0] for entry in studio.llbot.call_args_list[2:]] == ["send_group_forward_msg"] * 2


def test_single_message_fallback_and_private_read(studio):
    i = ready_book(studio, 12, scope="a:qq:onebot:private:-:10001")
    studio.llbot = Mock(side_effect=[UploadRejected(), {"message_id": 41}])
    studio.deliver(at(18))
    first, fallback = studio.llbot.call_args_list
    assert first.args[0] == "send_private_forward_msg"
    assert fallback.args[0] == "send_private_msg" and fallback.args[1]["user_id"] == 10001
    assert [m["type"] for m in fallback.args[1]["message"]] == ["image"] * 13
    assert studio.db.get(i)["status"] == "published"


@pytest.mark.parametrize("result", [TimeoutError(), {}, {"message_id": "0"}])
def test_unconfirmed_forward_never_resends_or_pings(studio, result):
    i = ready_book(studio)
    studio.llbot = Mock(side_effect=[result])
    studio.deliver(at(18))
    studio.deliver(at(18, 1))
    assert studio.llbot.call_count == 1
    assert studio.db.get(i)["status"] == "uncertain" and not studio.db.get(i)["sent"]
    assert not studio.db.rows("SELECT * FROM issues")


def test_retry_retains_pages(studio):
    db = studio.db
    i = ready_book(studio, 8, user="u")
    db.update(i, sent=8)  # Previous version already sent the first batch.
    studio.llbot = Mock(side_effect=[UploadRejected(), UploadRejected(), {"message_id": "2"}])
    studio.deliver(at(18))
    assert db.get(i)["sent"] == 8
    studio.deliver(at(18, 1))
    assert db.get(i)["status"] == "published"
    assert len(studio.llbot.call_args.args[1]["messages"]) == 1
    db.command(i, "resend")
    studio.llbot.side_effect = TimeoutError()
    studio.deliver(at(18, 2))
    assert db.get(i)["status"] == "uncertain"


def test_terminal_rejection_refunds_original_period(studio):
    db = studio.db
    i = db.submit("first", message("").session.as_text(), "u", "雨", {}, now=at(17))[0]
    studio.send_book = Mock(side_effect=UploadRejected())
    studio.tell = Mock()
    db.update(i, status="ready")
    for minute in range(3):
        studio.deliver(at(18, minute))
    assert db.get(i)["status"] == "rejected"
    assert db.remaining("u", at(17)) == 5 and db.remaining("u", at(18)) == 5
    studio.tell.assert_called_once()
    db.update(i, status="published", charged=1)
    db.command(i, "resend")
    for minute in range(3):
        studio.deliver(at(18, minute))
    assert db.get(i)["status"] == "published" and db.remaining("u", at(17)) == 4


@pytest.mark.parametrize("legacy", [{}, {"n_first": False}, {"n_first": True}])
def test_draw_only_c_even_for_old_jobs(studio, tmp_path, legacy):
    frame = dict(c="local", n="remote", negative="bad")
    repair = (tmp_path / "source.png", [0.1, 0.3, 0.7, 0.9])
    with (
        patch("newGeYi.comics.drawing.Comfy.render", side_effect=["digest", TimeoutError()]) as local,
        patch.object(studio.backend, "n", side_effect=AssertionError) as remote,
    ):
        args = (1, DEFAULT | legacy, tmp_path / "panel.png", frame, 1, [("blue eyes", None)])
        assert studio.backend.draw(*args, repair=repair, seed=45)[:3] == (45, "C", "digest")
        assert local.call_args.args[2] == "local"
        assert local.call_args.args[-1] == repair
        frame.pop("c")
        with pytest.raises(TimeoutError):
            studio.backend.draw(*args, seed=46)
        assert local.call_args.args[2] == "remote, blue eyes"
        remote.assert_not_called()


@pytest.mark.parametrize("failure", [ConnectionError(), TimeoutError(), ValueError("node unavailable")])
def test_c_failure_refunds_and_never_uses_n(studio, failure):
    db = studio.db
    i = db.submit("demo", "s", "u", "author", {})[0]
    assert db.remaining("u") == 4
    frame = dict(id="1", n="night", negative="text", ratio=1, characters=[])
    db.update(i, plan=dump(dict(pages=[dict(panels=[frame])], cover=frame | dict(id="cover"))))
    studio.tell = Mock()
    with (
        patch("newGeYi.comics.drawing.Comfy.render", side_effect=failure) as local,
        patch.object(studio.backend, "n", side_effect=AssertionError) as remote,
    ):
        studio.work()
        studio.work()
        local.assert_called_once()
        remote.assert_not_called()
    assert db.get(i)["status"] == "failed" and db.remaining("u") == 5
    assert db.get(i)["charged"] == 0
    studio.tell.assert_called_once()


def test_panel_c_settings_and_diagnostic(studio):
    from newGeYi.comics.admin import diagnostic
    data = handle(studio, {}, False)
    assert data["options"]["drawing"] == "C"
    assert not {"c_url", "n_first"}.intersection(data["options"])
    for change in ({"c_url": "https://example.com"}, {"n_first": False}, {"lora": "../a.safetensors"},
                   {"weight": 4}, {"steps": 1}, {"highres": 1}):
        with pytest.raises((Refused, ValueError)):
            handle(studio, dict(op="save", patch=change, revision=data["revision"]), True)
    patch_c = dict(pixels=832, refine=2, highres=True, steps=18, weight=0.9, cfg=4.5)
    new = handle(studio, dict(op="save", revision=data["revision"], patch=patch_c), True)
    assert patch_c.items() <= new["options"].items()
    with patch("newGeYi.comics.drawing.Comfy.render") as local, patch.object(studio.backend, "n") as remote:
        diagnostic(studio, "test_c", studio.db.config(), 0)
        local.assert_called_once()
        remote.assert_not_called()


def test_director_uses_c_for_storyboard_and_review(studio):
    cfg = studio.db.config()
    request = studio.director.request = Mock()
    job = dict(scope="s", mode="日常", pages=1, kind="投稿")
    studio.director.plan(job, cfg, {}, {}, {}, [])
    assert request.call_args.args[4]["model"] == cfg["model"]
    assert 4 in request.call_args.args[2] and 5 not in request.call_args.args[2]
    frame = dict(id="1", scene="snow", characters=[], dialogue=[], n="legacy", c="snowing", negative="rain")
    studio.director.check(job, cfg, [frame], [], {})
    check = request.call_args.args[4]["review"][0]
    assert check["c"] == "snowing" and "n" not in check and check["negative"] == "rain"


@pytest.mark.parametrize("region", [None, [], [0, 0, 1, 1], [1, 0, 0, 1], [-1, 0, 0.3, 1]])
def test_local_review_rejects_missing_or_full_region(region):
    item = dict(id="1", result="local", region=region, reason="hand", avoid=[])
    with pytest.raises(ValueError):
        review(dict(items=[item]), ["1"])


def ruler_review(result="local"):
    return dict(id="2", result=result, reason="手边有悬浮木尺", instruction="移除木尺，让双手接住纸袋",
                positive="open palms receiving a paper bag", negative="wooden ruler, extra fingers, watermark",
                region=[0.1, 0.3, 0.7, 0.8], avoid=[])


@pytest.mark.parametrize("result", ["local", "redraw"])
def test_one_visual_call_supplies_both_comfy_prompts(studio, result):
    from newGeYi.comics.drawing import graph

    db = studio.db
    i = db.submit("ruler", "s", "10001", "a", {})[0]
    db.folder(i).mkdir(parents=True, exist_ok=True)
    frame = dict(id="2", scene="接纸袋", characters=["F1", "F2"], dialogue=[], ratio=1,
                 c="old scene, wooden ruler", negative="old constraint")
    plan = dict(cast={"F1": dict(prompt="dark hair, holding wooden_ruler, green eyes"),
                      "F2": dict(prompt="blue hair")}, refs={"F1": "a.png", "F2": "b.png"})
    j = db.get(i) | {"plan": dump(plan)}
    cfg = db.config()
    src = studio.path(i, "2", 0)
    Image.new("RGB", (192, 192), "white").save(src)
    answer = ruler_review(result) | {"hint": "Remove the wooden ruler"}
    chat = studio.r.gateway.chat
    chat.return_value = SimpleNamespace(ok=True, text=dump(dict(items=[answer])))
    verdict = studio.director.check(j, cfg, [frame], [src], {})["2"]
    assert verdict["instruction"] == answer["instruction"] and "hint" not in verdict
    with patch("newGeYi.comics.drawing.Comfy.render", return_value="digest") as draw:
        studio.paint(j, cfg, plan, frame, dict(version=0, checksum="original", review=dump(verdict)))
    chat.assert_called_once()
    assert chat.call_args.args[0].vision_required
    assert chat.call_args.kwargs["kind"] == "comic"
    draw.assert_called_once()
    _, seed, positive, negative, size, people, repair = draw.call_args.args
    assert answer["positive"] in positive and answer["negative"] in negative
    assert "old constraint" not in negative and "old scene" not in positive
    if result == "local":
        assert positive == answer["positive"] and people == [] and repair == (src, answer["region"])
    else:
        assert repair is None and people[0][0] == "dark hair, green eyes"
        assert "holding wooden_ruler" in plan["cast"]["F1"]["prompt"]
    nodes = graph(cfg, seed, positive, negative, size, people, repair)
    encoded = [n["inputs"]["text"] for n in nodes.values() if n["class_type"] == "CLIPTextEncode"]
    assert "wooden ruler" in encoded[1]
    assert all("ruler" not in s.lower() for s in encoded[:1] + encoded[2:])
    for s in encoded:
        assert all(answer[k] not in s for k in ("instruction", "reason", "hint"))


@pytest.mark.parametrize("bad", [
    {"positive": "Remove the ruler and fix the hands"}, {"positive": "open palms without props"},
    {"positive": "hands holding a Wooden_Ruler"}, {"negative": "  "}, {"instruction": None},
    {"positive": None, "hint": "Remove the wooden ruler"},
])
def test_review_does_not_send_malformed_edits_to_drawer(bad):
    with pytest.raises(ValueError):
        review(dict(items=[ruler_review() | bad]), ["2"])


def test_review_corrects_invalid_hint_once_for_the_whole_batch(studio):
    edit = ruler_review()
    passed = dict(id="1", result="pass", reason="ok", avoid=[])
    frames = [dict(id=pid, scene="shop", c="counter", characters=[], dialogue=[]) for pid in ("1", "2")]
    bad = SimpleNamespace(ok=True, text=dump(dict(items=[passed, edit | {"positive": "Remove ruler"}])))
    good = SimpleNamespace(ok=True, text=dump(dict(items=[passed, edit])))
    chat = studio.r.gateway.chat
    chat.side_effect = [bad, good, bad, bad]
    args = (dict(scope="s"), studio.db.config(), frames, [], {})
    checked = studio.director.check(*args)
    assert chat.call_count == 2 and "positive" not in checked["1"]
    assert checked["2"]["negative"] == edit["negative"]
    with pytest.raises(ValueError, match="invalid model JSON"):
        studio.director.check(*args)
    assert chat.call_count == 4


def test_old_hint_rechecked_only_on_authorized_rework():
    from newGeYi.comics.production import current_review

    old = dict(result="local", hint="remove the wooden ruler", region=[0.1, 0.3, 0.7, 0.8])
    row = dict(pid="2", version=1, review=dump(old))
    assert current_review(row, {"refine": 1}) == old
    assert current_review(row, {"refine": 1, "rework": {"2": 2}}) == {}
    passed = dict(result="pass", reason="ok")
    assert current_review(row | {"review": dump(passed)}, {"refine": 2}) == passed


def test_comfy_highres_repair_preserves_outside_box(tmp_path):
    import io
    from newGeYi.comics.drawing import Comfy, save_image

    src, dest = tmp_path / "source.png", tmp_path / "result.png"
    Image.new("RGB", (192, 192), "green").save(src)
    raw = io.BytesIO()
    Image.new("RGB", (192, 192), "blue").save(raw, "PNG")
    api = Comfy(DEFAULT | dict(highres=True))
    api.upload = Mock(return_value="source.png")
    sent = {}

    def request(path, **kw):
        if path == "prompt":
            sent.update(kw["json"]["prompt"])
            return Mock(json=lambda: {"prompt_id": "job"})
        if path == "history/job":
            row = dict(status=dict(status_str="success"), outputs={str(len(sent)): dict(images=[{}])})
            return Mock(json=lambda: {"job": row})
        if path == "queue":
            return Mock(json=lambda: dict(queue_running=[], queue_pending=[]))
        return Mock(content=raw.getvalue())

    class AnyNode:
        def __contains__(self, value):
            return True

    api.request = request
    api._node_cache = {api.base: (float("inf"), AnyNode())}
    region = [0.25, 0.125, 0.75, 0.5]
    api.render(dest, 57, "a hand", "letters", (128, 128), [("blue", src)], (src, region))
    api.upload.assert_called_once_with(src)
    classes = [n["class_type"] for n in sent.values()]
    assert "SetLatentNoiseMask" in classes and "LatentUpscaleBy" not in classes
    mask = next(n["inputs"] for n in sent.values() if n["class_type"] == "MaskComposite")
    assert (mask["x"], mask["y"]) == (48, 24)
    assert sent[mask["source"][0]]["inputs"] == dict(width=96, height=72, value=1.0)
    with Image.open(src) as original, Image.open(dest) as result:
        expected = original.copy()
        expected.paste("blue", (48, 24, 144, 96))
        assert result.size == original.size and result.tobytes() == expected.tobytes()
    Image.new("RGB", (128, 128)).save(src)
    with pytest.raises(ValueError, match="size"):
        save_image(raw.getvalue(), dest, (src, region))


def test_only_delivered_books_get_numbers(studio, tmp_path):
    db = studio.db
    for i in range(4):
        job = db.submit(f"failed-{i}", "g", "u", "author", {})[0]
        db.update(job, status="failed", charged=0)
    issue = ready_book(studio)
    assert issue == 5 and not db.rows("SELECT * FROM issues")
    with pytest.raises(Refused):
        db.publish(issue)
    studio.llbot = Mock(side_effect=[{"message_id": n} for n in range(61, 70)])
    studio.deliver(at(18))
    assert "#001" in studio.llbot.call_args.args[1]["message"][1]["data"]["text"]
    assert db.publish(issue) == 1
    assert db.remaining("u") == 5
    scope = message("").session.as_text()
    assert db.published(1, scope)["id"] == issue
    assert not db.published(5, scope) and not db.published(1, "other")
    studio.card = Mock()
    studio.handle(message("漫画社作品"), "漫画社作品", "")
    assert "#001" in studio.card.call_args.args[1] and "#005" not in studio.card.call_args.args[1]
    studio.handle(message("漫画社作品 001"), "漫画社作品", "001")
    assert "/5/pages/" in studio.llbot.call_args.args[1]["messages"][0]["data"]["content"][0]["data"]["file"]
    with pytest.raises(Refused):
        studio.handle(message("", group="30002"), "漫画社作品", "001")
    studio.say = Mock()
    for k, kind in enumerate(("续作", "重制")):
        studio.handle(message("", mid=str(80 + k)), kind, "001 雨过天晴")
        assert db.get(6 + k)["parent"] == issue
        assert "#" not in studio.say.call_args.args[1]
    studio.handle(message(""), "取消漫画", "T006")
    assert db.get(6)["status"] == "cancelled"
    db.command(issue, "resend")
    studio.deliver(at(18, 1))
    assert db.rows("SELECT * FROM issues") == [dict(job=5, number=1)]
    db.command(issue, "delete")
    db = Studio(studio.r, tmp_path).db
    assert not db.published(1, scope)
    assert not db.rows("SELECT * FROM issues WHERE job < 5")
    k = db.submit("other", scope, "u", "a", {})[0]
    db.update(k, status="sending", sent=2, pages=1)
    assert db.publish(k) == 2


def test_legacy_number_bootstrap_and_unknown_delivery(studio, tmp_path):
    db = studio.db
    with db.tx() as c:
        c.execute("DROP TABLE issues")
    for n, state in enumerate(("failed", "cancelled", "published", "rejected", "uncertain")):
        i = db.submit(str(n), "s", "u", "a", {})[0]
        db.update(i, status=state)
    db = Studio(studio.r, tmp_path).db
    assert db.rows("SELECT * FROM issues") == [dict(job=3, number=3)]
    db.update(4, status="sending", sent=2, pages=1)
    assert db.publish(4) == 4


def test_publish_is_serial_and_idempotent(studio):
    db = studio.db
    for n in range(3):
        i = db.submit(str(n), "s", "u", "a", {})[0]
        db.update(i, status="sending", sent=2, pages=1)
    with ThreadPoolExecutor(max_workers=4) as pool:
        numbers = list(pool.map(db.publish, [1, 2, 1, 3]))
    assert numbers[0] == numbers[2] and set(numbers) == {1, 2, 3}


def test_only_failed_frame_can_be_resumed_by_panel(studio, tmp_path):
    import hashlib

    db = studio.db
    i = db.submit("partial", message("").session.as_text(), "10001", "a", {})[0]
    f = dict(n="sky", negative="text", ratio=1, characters=[], dialogue=[])
    plan = dict(pages=[dict(panels=[dict(f, id="1"), dict(f, id="2")])],
                cover=dict(f, id="cover"), refs={}, cast={})
    db.update(i, plan=dump(plan), total=2, pages=1)
    studio.tell = Mock()
    draws = []

    def draw(_job, cfg, dest, frame, *args):
        draws.append(frame["id"])
        Image.new("RGB", (192, 192), "green").save(dest)
        return 2, "C", hashlib.sha256(dest.read_bytes()).hexdigest(), 1

    def check(j, cfg, frames, images, context):
        return {f["id"]: dict(result="redraw" if f["id"] == "2" and not j["attempt"] else "pass",
                              instruction="补上云朵", positive="a cloud", negative="rain", reason="sky") for f in frames}

    studio.backend.draw = draw
    studio.director.check = check
    for _ in range(12):
        studio.work()
        if db.get(i)["status"] == "failed":
            break
    assert draws == ["1", "2", "2"] and db.get(i)["status"] == "failed"
    assert db.remaining("10001") == 5 and db.retryable(i) == "2"
    assert "第 2 格" in studio.tell.call_args.args[1]
    assert not db.rows("SELECT * FROM issues")
    panel = handle(studio, {}, False)
    assert panel["jobs"][0]["retry_pid"] == "2"
    request = dict(op="retry_frame", revision=panel["revision"], id=i, pid="2")
    with pytest.raises(Refused):
        handle(studio, request | {"pid": "1"}, True)
    handle(studio, request, True)
    with pytest.raises(Refused):
        handle(studio, request, True)
    # Older failed tasks contain a prose hint, even after the code is upgraded.
    with db.tx() as c:
        c.execute("UPDATE frames SET review=? WHERE job=? AND pid='2' AND version=1",
                  (dump(dict(result="redraw", reason="sky", hint="Remove the ruler")), i))
    revised = ruler_review("redraw")
    studio.director.check = Mock(return_value={"2": revised})
    studio.work()
    studio.director.check.assert_called_once()
    assert [f["id"] for f in studio.director.check.call_args.args[2]] == ["2"]
    assert draws == ["1", "2", "2"] and studio.latest(i, "2")["version"] == 1
    studio.director.check = check
    with patch("newGeYi.comics.production.render") as render:
        for _ in range(10):
            studio.work()
        render.assert_called_once()
    assert draws == ["1", "2", "2", "2", "cover"]
    assert db.get(i)["status"] == "ready" and db.remaining("10001") == 5
    assert not db.rows("SELECT * FROM issues")


def test_multi_actor_pose_never_stitches_portraits():
    from newGeYi.comics.director import poses
    from newGeYi.comics.drawing import graph, pose_map, POSE_MODEL
    import io

    bodies = [["right", "reach", "waist"], ["left", "take", "waist"]]
    assert poses(bodies, 2) == bodies
    assert not poses(bodies, 3) and not poses([["invalid", "down", "full"]], 1)
    data = pose_map((832, 704), bodies)
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (832, 704) and img.getbbox()
    people = [("one", "portrait1.png"), ("two", "portrait2.png")]
    for guide in (None, "skeleton.png"):
        nodes = graph(DEFAULT, 1, "one room", "split", (832, 704), people, guide=guide)
        types = [n["class_type"] for n in nodes.values()]
        assert types.count("ConditioningSetMask") == 2
        assert "ImageCompositeMasked" not in types and "VAEEncode" not in types
        assert "portrait" not in dump(nodes)
        assert ("AnimaLLLiteApply" in types) == bool(guide)
        assert (POSE_MODEL in dump(nodes)) == bool(guide)
    local = graph(DEFAULT, 1, "hand", "extra fingers", (832, 704), people,
                  repair=("original.png", [0.2, 0.1, 0.5, 0.4]), guide="pose.png")
    assert "SetLatentNoiseMask" in dump(local) and "AnimaLLLiteApply" not in dump(local)


def test_actor_masks_follow_character_ids_and_keep_shared_props(studio):
    from newGeYi.comics.drawing import graph

    chars = ["F1", "A", "F2"]
    cues = {"A": dict(action="holding a long broom", negative="hands in pockets"),
            "F2": dict(action="gripping another broom"),
            "F1": dict(action="pointing a wooden ruler downward", negative="broom")}
    cast = dict(name="角色", hair="短发", eyes="黑", build="高", outfit="长袖", features="笑脸",
                prompt="brown hair", reference="portrait")
    frame = dict(scene="院子", characters=chars, dialogue=[], actors=cues,
                 c="three people, one ruler and two brooms", negative="extra fingers, watermark")
    plan = validate(dict(title="庭院", continuity="早晨", pages=[dict(layout="整页", panels=[frame])],
                         cover=frame, cast={k: cast for k in chars}), 1, {"A": {}})
    f = plan["pages"][0]["panels"][0]
    assert f["actors"] == plan["cover"]["actors"] and list(f["actors"]) == chars
    people = [("nun, holding broom", ""), ("gray hoodie", ""), ("glasses", "")]
    with patch("newGeYi.comics.drawing.Comfy.render") as draw:
        studio.backend.draw(1, DEFAULT, None, f, 1, people)
    _, seed, positive, negative, size, regions, _ = draw.call_args.args
    restricted = draw.call_args.kwargs["actor_negatives"]
    assert restricted == ["broom", "hands in pockets", ""]
    assert "nun, holding broom" not in positive and "holding broom" in people[0][0]
    assert "broom" not in negative and "extra fingers" in negative
    assert all(cues[key]["action"] in regions[i][0] for i, key in enumerate(chars))
    nodes = graph(DEFAULT, seed, positive, negative, size, regions, actor_negatives=restricted)

    def inputs(link):
        return nodes[link[0]]["inputs"]

    sampler = next(node["inputs"] for node in nodes.values() if node["class_type"] == "KSampler")
    branch = sampler["negative"]
    for i in (1, 0):
        local = inputs(inputs(branch)["conditioning_2"])
        assert inputs(local["conditioning"])["text"] == restricted[i]
        area = inputs(local["mask"])
        width = inputs(inputs(area["source"])["mask"])["width"]
        assert area["x"] == round(i * size[0] / 3)
        assert area["x"] + width == round((i + 1) * size[0] / 3)
        branch = inputs(branch)["conditioning_1"]
    assert "broom" not in inputs(branch)["text"]
    with pytest.raises(ValueError):
        graph(DEFAULT, seed, positive, negative, size, regions, actor_negatives=["wrong"])


def test_redraw_replaces_all_actor_actions_and_poses_in_one_call(studio):
    from newGeYi.comics.ledger import dump
    db = studio.db
    i = db.submit("actors", "s", "u", "a", {})[0]
    db.folder(i).mkdir(parents=True, exist_ok=True)
    j = db.get(i)
    actors = {"A": dict(action="pointing a ruler", negative="broom"),
              "F1": dict(action="both hands gripping broom", negative="ruler")}
    frame = dict(id="2", characters=list(actors), scene="院子", dialogue=[], ratio=1,
                 c="old scene", negative="old ban", poses=[["right", "hold", "full"]] * 2,
                 actors={"A": dict(action="old action"), "F1": dict(action="old gesture")})
    plan = dict(cast={k: dict(prompt="dark hair") for k in actors}, refs={k: "a.png" for k in actors})
    poses = [["right", "point_down", "full"], ["left", "grip", "full"]]
    answer = ruler_review("redraw") | dict(actors=actors, poses=poses, positive="a ruler and a broom",
                                           negative="watermark")
    src = studio.path(i, "2", 0)
    Image.new("RGB", (192, 192), "green").save(src)
    studio.r.gateway.chat.return_value = SimpleNamespace(ok=True, text=dump(dict(items=[answer])))
    verdict = studio.director.check(j, db.config(), [frame], [src], {})["2"]
    studio.r.gateway.chat.assert_called_once()
    with patch("newGeYi.comics.drawing.Comfy.render", return_value="digest") as draw:
        studio.paint(j, db.config(), plan, frame, dict(version=0, checksum="old", review=dump(verdict)))
    assert draw.call_args.kwargs == dict(poses=poses, actor_negatives=["broom", "ruler"])
    assert "old" not in str(draw.call_args.args[2:6])
    assert "gripping broom" in draw.call_args.args[5][1][0]
    assert frame["actors"]["A"]["action"] == "old action"
    for bad in ({"F3": actors["A"]}, actors | {"A": dict(action="remove ruler")},
                actors | {"A": dict(action="holding a watermark")},
                actors | {"A": dict(action="holding broom", negative="broom")}):
        with pytest.raises(ValueError):
            review(dict(items=[answer | dict(actors=bad)]), {"2": list(actors)})


def test_legacy_group_separates_prop_bans_without_guessing():
    from newGeYi.comics.backend import group_conditions
    scene = ("One courtyard. On the left, a nun pointing a ruler. In the center, a boy holding a broom. "
             "On the right, a boy holding another broom.")
    people = [("nun", ""), ("boy, glasses", ""), ("boy", "")]
    frame = dict(negative="nun holding broom, leaning broom, boy holding ruler, fused hands, watermark")
    _, shared, regions, bans = group_conditions(frame, scene, people)
    assert shared == "fused hands, watermark" and bans == ["broom", "", ""]
    assert ["broom" in x[0] for x in regions] == [False, True, True]
    _, _, old, _ = group_conditions(frame, "On the left, a nun. One other person.", people)
    assert old == people


def group_verdict():
    return dict(id="1", result="local", reason="两个人的道具错了", avoid=[], actor_checks=[
        dict(actor="F2", result="local", region=[0.6, 0.1, 0.95, 0.8], instruction="握扫帚",
             positive="fingers wrapped around a broom handle", negative="ruler"),
        dict(actor="A", result="pass", region=[0.3, 0.1, 0.7, 0.9]),
        dict(actor="F1", result="local", region=[0.05, 0.1, 0.4, 0.8], instruction="换成木尺",
             positive="a hand holding a flat ruler", negative="broom"),
    ])


@pytest.mark.parametrize("bad", [
    {"actor": "F3"}, {"actor": "A"}, {"result": "redraw"}, {"region": [0, 0, 1, 1]},
    {"region": [0.2, 0.3, 0.82, 0.7]}, {"region": [0.42, 0.1, 0.58, 0.7]},
    {"positive": "remove the ruler"}, {"negative": "broom handle"}, {"instruction": ""},
])
def test_actor_repairs_reject_unsafe_edits(bad):
    item = group_verdict()
    item["actor_checks"][0].update(bad)
    with pytest.raises(ValueError):
        review(dict(items=[item]), {"1": ["F1", "A", "F2"]})


def test_empty_actor_checks_cannot_fall_back_to_unprotected_repair():
    item = ruler_review("local") | dict(id="1", actor_checks=[])
    with pytest.raises(ValueError, match="逐人审稿"):
        review(dict(items=[item]), {"1": ["F1", "A", "F2"]})


@pytest.mark.parametrize("interrupt", ["never", "before_save", "after_save"])
def test_group_repair_uses_masks_and_resumes_before_full_review(studio, tmp_path, interrupt):
    import hashlib
    import io
    import json
    from newGeYi.comics.drawing import graph, save_image
    from newGeYi.comics.ledger import dump

    chars = ["F1", "A", "F2"]
    db = studio.db
    job = db.submit("per-role", "s", "u", "author", {})[0]
    original = studio.path(job, "1", 0)
    original.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 200), "white").save(original)
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    frame = dict(id="1", characters=chars, ratio=1, dialogue=[], scene="三个人", c="courtyard",
                 negative="old ban", poses=[["right", "hold", "full"]] * 3)
    plan = dict(pages=[dict(panels=[frame])], cover=frame | dict(id="cover"),
                refs={key: str(original.relative_to(tmp_path)) for key in chars},
                cast={key: dict(prompt="dark hair") for key in chars})
    db.update(job, plan=dump(plan), pages=1, total=1)
    with db.tx() as c:
        c.execute("INSERT INTO frames VALUES(?,?,?,?,?,?,?,0)", (job, "1", 1, "C", digest, 1, ""))
    chat = studio.r.gateway.chat
    chat.side_effect = [
        SimpleNamespace(ok=True, text=dump(dict(items=[group_verdict()]))),
        SimpleNamespace(ok=True, text=dump(dict(items=[dict(id="1", result="pass", reason="正确", avoid=[])]))),
    ]
    studio.step(db.get(job))
    assert chat.call_count == 1 and "actor_checks" in chat.call_args.args[0].messages[0]["content"]
    assert [r["actor"] for r in json.loads(studio.latest(job, "1")["review"])["actor_checks"]] == chars
    draws = []

    def local(dest, seed, prompt, negative, size, people, repair, poses=()):
        assert not people and not poses and "courtyard" not in prompt
        assert (prompt, negative) == [
            ("a hand holding a flat ruler", "broom"), ("fingers wrapped around a broom handle", "ruler")
        ][len(draws)]
        if draws:
            with Image.open(repair[0]) as src:
                assert src.getpixel((40, 100)) == (255, 0, 0)
        nodes = graph(DEFAULT, seed, prompt, negative, (200, 200), repair=("previous.png", *repair[1:]))
        assert any(n["inputs"].get("operation") == "subtract" for n in nodes.values())
        raw = io.BytesIO()
        Image.new("RGB", (200, 200), "blue" if draws else "red").save(raw, "PNG")
        draws.append(seed)
        if interrupt == "before_save" and len(draws) == 1:
            raise RuntimeError("interrupted")
        digest = save_image(raw.getvalue(), dest, repair)
        if interrupt == "after_save" and len(draws) == 1:
            raise RuntimeError("interrupted")
        return digest

    with patch("newGeYi.comics.drawing.Comfy.render", side_effect=local):
        if interrupt != "never":
            with pytest.raises(RuntimeError, match="interrupted"):
                studio.step(db.get(job))
            studio = Studio(studio.r, tmp_path)
            if interrupt == "before_save":
                with pytest.raises(RuntimeError, match="unconfirmed actor draw"):
                    studio.step(db.get(job))
                assert len(draws) == 1 and not studio.latest(job, "1")["checksum"]
                return
        studio.step(db.get(job))
        partial = studio.latest(job, "1")
        assert partial["version"] == 1 and not partial["checksum"]
        assert not studio.path(job, "1", 1).exists() and len(draws) == 1 and chat.call_count == 1
        resumed = Studio(studio.r, tmp_path)
        resumed.step(db.get(job))
        assert len(set(draws)) == 2 and chat.call_count == 1
    final = resumed.latest(job, "1")
    assert final["version"] == 1 and final["checksum"] and not final["review"]
    assert db.get(job)["status"] == "drawing" and db.get(job)["charged"] == 1
    assert hashlib.sha256(original.read_bytes()).hexdigest() == digest
    with Image.open(studio.path(job, "1", 1)) as repaired:
        assert repaired.getpixel((40, 100)) == (255, 0, 0)
        assert repaired.getpixel((160, 100)) == (0, 0, 255)
        for box in [(60, 20, 140, 180), (0, 0, 200, 20), (0, 160, 200, 200),
                    (0, 0, 10, 200), (190, 0, 200, 200)]:
            assert repaired.crop(box).getextrema() == ((255, 255),) * 3
    resumed.step(db.get(job))
    assert chat.call_count == 2 and json.loads(resumed.latest(job, "1")["review"])["result"] == "pass"
    assert db.get(job)["sent"] == 0


def test_legacy_group_rechecked_only_when_revision_is_available():
    from newGeYi.comics.ledger import dump
    from newGeYi.comics.production import current_review
    chars = ["F1", "A", "F2"]
    old = ruler_review("redraw") | dict(id="1")
    row = dict(pid="1", version=1, review=dump(old))
    assert current_review(row, {"refine": 1}, chars) == old
    cfg = {"refine": 1, "rework": {"1": 2}}
    assert current_review(row, cfg, chars) == {}
    new = review(dict(items=[old]), {"1": chars})["1"]
    assert current_review(row | dict(review=dump(new)), cfg, chars) == new


def test_admin(studio):
    data = handle(studio, {}, False)
    patch = dict(op="save", revision=data["revision"], patch={"threshold": 60, "p2": "新提示"})
    updated = handle(studio, patch, True)
    assert updated["options"]["threshold"] == 60 and updated["prompts"][2]["text"] == "新提示"
    with pytest.raises(Refused):
        handle(studio, patch, True)
    with pytest.raises(ValueError):
        handle(
            studio,
            dict(op="save", revision=updated["revision"], patch={"n_url": "https://example.com"}),
            True,
        )
    assert "private" not in dump(updated)
    assert (
        handle(studio, dict(op="reset", id=2, revision=updated["revision"]), True)["prompts"][2]["text"]
        != "新提示"
    )


def test_generated_input_validation():
    with pytest.raises(ValueError):
        review(dict(items=[dict(id="12", result="pass")]), ["1"])
    with pytest.raises(ValueError):
        validate(dict(pages=[]), 0, {})


def test_yila_visual_profile_limits_role_data():
    from newGeYi.comics.director import yila_profile, match_solo_traits

    current = yila_profile("白发红瞳。白色长发及腰。不要发送此段私人背景。")
    assert current == yila_profile("")
    assert "私人" not in dump(current)
    assert "white hair" in current["prompt"] and "red eyes" in current["prompt"]
    assert "ruby pendant" in current["prompt"] and "black crown" in current["prompt"]
    other = yila_profile("银色短发，紫色眼睛。")
    assert "silver hair, short hair, purple eyes" in other["prompt"]
    assert match_solo_traits("blue_hair, green eyes, blue sky", other["prompt"]) == (
        "silver hair, purple eyes, blue sky"
    )


@pytest.mark.parametrize("size", [7, 10])
def test_yila_uses_same_identity_in_plan_draw_repair_cover_review(studio, tmp_path, size, monkeypatch):
    import hashlib

    db = studio.db
    standard = tmp_path / "portraits/standard.jpg"
    standard.parent.mkdir(exist_ok=True)
    Image.new("RGB", (192, 192), "white").save(standard)
    snapshot = standard.read_bytes()
    studio.r.load_role_prompt.return_value = "白发红瞳。白色长发及腰。私人内容不可外发。"
    studio.tell = Mock()
    actor = dict(name="小雨", hair="蓝", eyes="绿", outfit="雨衣", features="十字架", build="匀称",
                 prompt="blue hair, green eyes, silver cross", reference="raincoat")
    member_ref = tmp_path / "comics/people/a.png"
    member_ref.parent.mkdir(exist_ok=True)
    Image.new("RGB", (192, 192), "navy").save(member_ref)
    db.profile("10001", actor, "comics/people/a.png")
    job = db.submit("book", "s", "10001", "小雨", {"accounts": {"A": "10001"}})[0]
    requests = []
    calls = []

    def frame(cast, positive):
        return dict(scene="窗边", characters=cast, dialogue=[], c=positive, negative="text")

    solo = frame(["Y"], "blue hair, green eyes, blue sky")
    group = frame(["A", "Y", "F1"], "a study, left character has blue hair, green eyes")
    layouts = [3, 2, 2] if size == 7 else [3, 3, 4]
    pages = []
    from newGeYi.comics.layout import LAYOUTS
    for layout in layouts:
        name = next(k for k, count in LAYOUTS.items() if count == layout)
        pages.append(dict(layout=name, panels=[solo] * LAYOUTS[name]))
    pages[0]["panels"][0] = group

    def request(cfg, scope, roles, schema, data, images, check):
        requests.append(data)
        if "review" not in data:
            assert "私人" not in dump(data)
            assert "white hair" in data["characters"]["Y"]["prompt"]
            return check(dict(
                title="窗边", continuity="室内", pages=pages, cover=solo,
                cast={"A": actor, "Y": actor, "F1": actor | {"prompt": "brown hair, gold eyes"}},
            ))
        if "参考 Y" in data["context"]:
            assert images[data["context"].index("参考 Y")].read_bytes() == snapshot
            assert data["appearances"]["Y"] == identity
        return check(dict(items=[
            dict(id=f["id"], region=[0.1, 0.2, 0.6, 0.7],
                 result=("local" if f["id"] == "3" else "redraw") if f["id"] in ("1", "3") and not db.one(
                "select 1 from frames where job=? and pid=? and version=1", job, f["id"]
            ) else "pass", reason="pose", instruction="修复手部", positive="open palms",
                 negative="extra fingers", avoid=[], bubbles=[])
            for f in data["review"]
        ]))

    def local(dest, seed, prompt, negative, dimensions, people, repair, poses=()):
        if dest.name == "frame-3-1.png":
            assert repair == (dest.with_name("frame-3-0.png"), [0.1, 0.2, 0.6, 0.7])
        else:
            assert repair is None
        calls.append((dest.name, prompt))
        Image.new("RGB", (192, 192), "white").save(dest)
        return hashlib.sha256(dest.read_bytes()).hexdigest()

    studio.director.request = request
    studio.backend.n = Mock(side_effect=AssertionError)
    monkeypatch.setattr("newGeYi.comics.drawing.Comfy.render", staticmethod(local))
    studio.work()
    plan = json.loads(db.get(job)["plan"])
    identity = plan["cast"]["Y"]["prompt"]
    assert identity == requests[0]["characters"]["Y"]["prompt"]
    assert plan["cast"]["A"] == actor
    assert "blue hair" not in identity
    assert db.get(job)["total"] == size
    studio.r.load_role_prompt.return_value = "紫发金瞳"
    Image.new("RGB", (192, 192), "red").save(standard)
    with patch("newGeYi.comics.production.render") as render:
        for _ in range(40):
            studio.work()
            if db.get(job)["status"] in ("failed", "ready"):
                break
        assert db.get(job)["status"] == "ready"
        render.assert_called_once()
    draws = dict(calls)
    for version in (0, 1):
        group_prompt = draws[f"frame-1-{version}.png"]
        assert "left character: blue hair, green eyes, silver cross" in group_prompt
        assert "center character: " + identity in group_prompt
        assert "right character: brown hair, gold eyes" in group_prompt
        single = draws[f"frame-3-{version}.png"]
        assert "blue hair" not in single and "green eyes" not in single
        if version == 0:
            assert identity in single and "blue sky" in single
        else:
            assert single == "open palms"
    assert identity in draws["frame-cover-0.png"]
    assert not db.profile("Y")


def test_end_to_end_resume_repair_and_redraw(studio, tmp_path):
    import hashlib
    from newGeYi.comics.director import validate

    src = {"accounts": {"A": "10001"}, "text": "小雨"}
    i = studio.db.submit("line", message("").session.as_text(), "10001", "小雨", src)[0]
    detail = dict(
        name="小雨",
        hair="蓝",
        eyes="绿",
        build="匀称",
        outfit="雨衣",
        features="猫耳",
        prompt="blue hair",
        reference="raincoat",
    )

    def frame():
        return dict(scene="星夜", characters=["A"], dialogue=[], c="star", n="sky", negative="text")

    plan = validate(
        dict(
            title="星夜",
            continuity="海边",
            cast={"A": detail},
            pages=[dict(layout="双格", panels=[frame(), frame()])],
            cover=frame(),
        ),
        1,
        {"A": {}},
    )

    def paint(job, cfg, dest, f, *args):
        dest.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (480, 480), "navy").save(dest)
        return 1, "C", hashlib.sha256(dest.read_bytes()).hexdigest(), 1

    originals = []

    def check(j, cfg, frames, images, context):
        out = {}
        for f in frames:
            pid = f["id"]
            out[pid] = dict(
                result="redraw" if pid == "2" and pid not in originals else "pass",
                instruction="补充星星", positive="stars", negative="clouds",
                reason="diff",
            )
            originals.append(pid)
        return out

    def connect(worker):
        worker.director.plan = Mock(return_value=plan)
        worker.director.check = check
        worker.backend.draw = paint
        worker.tell = Mock()

    connect(studio)
    for k in range(20):
        if k == 6:
            assert studio.latest(i, "1")["checksum"]
            studio = Studio(studio.r, tmp_path)
            connect(studio)
        if studio.db.get(i)["status"] == "ready":
            break
        studio.work()
    assert studio.db.get(i)["status"] == "ready"
    assert studio.latest(i, "1")["version"] == 0 and studio.latest(i, "2")["version"] == 1
    assert len(list((studio.db.folder(i) / "pages").glob("*.png"))) == 2
    assert studio.db.profile("10001")["ref"]
    studio.db.update(i, status="published")
    cfg = handle(studio, {}, False)
    handle(studio, dict(op="redraw", id=i, pid="2", revision=cfg["revision"]), True)
    for _ in range(8):
        if studio.db.get(i + 1)["status"] == "ready":
            break
        studio.work()
    assert studio.db.get(i + 1)["status"] == "ready"
    assert studio.db.get(i)["status"] == "published"
    assert studio.latest(i + 1, "1")["elapsed"] == 0


def test_integrated_daily_fallback_late_and_ready(studio, tmp_path):
    from newGeYi.tests.test_daily_report_service import Gateway

    daily = studio.r.daily_report
    studio.r.gateway = Gateway()
    studio.r.load_role_prompt.return_value = "伊菈"
    daily.avatars.get = Mock(return_value="")
    adapter = studio.r.make_proactive_event.return_value
    adapter.send.return_value = {"status": "ok", "retcode": 0}
    daily._refresh_groups = Mock()
    for group in ("30001", "30002", "30003"):
        daily.record(message("雨中的纸船", group=group))
    studio.schedule(at(17))
    jobs = studio.db.rows("SELECT * FROM jobs ORDER BY scope")
    for j, status in zip(jobs, ("ready", "drawing", "failed")):
        studio.db.update(j["id"], status=status, title="纸船", pages=1)
        p = studio.db.folder(j["id"]) / "pages"
        p.mkdir(parents=True)
        Image.new("RGB", (200, 320), "maroon").save(p / "000.png")
    daily.tick(at(17, 30))
    daily.tick(at(17, 59))
    assert adapter.send.call_count == 0
    daily.tick(at(18))
    assert adapter.send.call_count == 3
    assert sum("-comic.png" in x.args[2] for x in adapter.send.call_args_list) == 1
    studio.send_book = Mock(side_effect=lambda job, record: studio.db.update(job["id"], sent=job["pages"] + 1))
    studio.deliver(at(18))
    assert studio.send_book.call_count == 1
    studio.db.update(jobs[1]["id"], status="ready")
    studio.deliver(at(18, 30))
    daily.tick(at(18, 33))
    assert studio.send_book.call_count == 2 and adapter.send.call_count == 3


def test_backup_restore_and_daily_migration(studio, tmp_path):
    import sqlite3
    from newGeYi.storage.snapshots import create, restore
    from newGeYi.storage.daily_report_store import DailyReportStore

    db = studio.db
    with sqlite3.connect(tmp_path / "geyi.sqlite3") as c:
        c.execute("create table ok(id integer)")
    (db.home / "n.private").write_bytes(b"test-never-export")
    i = db.submit("test", "a", "u", "a", {})[0]
    directory = db.folder(i) / "pages"
    directory.mkdir(parents=True)
    (directory / "000.png").write_bytes(b"example")
    source = create(tmp_path, "yila")
    assert not (source / "comics/n.private").exists()
    target = tmp_path / "restore"
    restore(source, target, "yila")
    assert (target / "comics/books/1/pages/000.png").read_bytes() == b"example"
    path = studio.r.daily_report.store.path
    today = datetime.now(BJ).replace(hour=18, minute=0, second=0, microsecond=0)
    studio.r.daily_report.record(message("切换日", stamp=today.timestamp()))
    with sqlite3.connect(path) as c:
        c.execute("PRAGMA user_version=1")
        c.execute("UPDATE messages SET day=?", (today.date().isoformat(),))
    store = DailyReportStore(path)
    assert not store.day_messages(message("").session.as_text(), today.date().isoformat())
    DailyReportStore(path)
    assert len(list((tmp_path / "daily_reports").glob("*.before-1730-*"))) == 1


@pytest.mark.parametrize("failures", [2, 21])
def test_install_retries_transient_handle_and_restores_original(tmp_path, failures):
    from pathlib import Path
    from newGeYi.tools import comic_install

    live, ready, original = [tmp_path / name for name in ("app", "ready", "original")]
    for folder, text in ((live, "old"), (ready, "new")):
        folder.mkdir()
        (folder / "version").write_text(text)
    rename = Path.rename
    attempts = []

    def interrupted(src, dst):
        if src == ready:
            attempts.append(1)
            if len(attempts) <= failures:
                error = PermissionError("test lock")
                error.winerror = 5
                raise error
        return rename(src, dst)

    with patch.object(Path, "rename", interrupted), patch.object(comic_install.time, "sleep") as sleep:
        if failures == 21:
            with pytest.raises(PermissionError):
                comic_install.switch_offline(live, ready, original)
            assert not original.exists() and (ready / "version").read_text() == "new"
            assert (live / "version").read_text() == "old"
        else:
            comic_install.switch_offline(live, ready, original)
            assert (live / "version").read_text() == "new"
            assert (original / "version").read_text() == "old"
            with pytest.raises(FileExistsError):
                comic_install.rename_offline(live, original)
        assert sleep.call_count == min(failures, 20)

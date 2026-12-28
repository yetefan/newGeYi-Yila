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
    assert eta(24) == "36 分钟"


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


def test_retry_retains_pages(studio):
    db = studio.db
    scope = message("").session.as_text()
    i = db.submit("x", scope, "u", "a", {})[0]
    db.update(i, status="ready", pages=8)
    path = db.folder(i) / "pages"
    path.mkdir(parents=True)
    for k in range(9):
        Image.new("RGB", (128, 128)).save(path / f"{k:03d}.png")
    studio.llbot = Mock(
        side_effect=[{"message_id": "1"}, UploadRejected(), UploadRejected(), {"message_id": "2"}]
    )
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


def test_backend_preference(studio, tmp_path):
    f = dict(c="c", n="n", negative="bad")
    bk = studio.backend
    with (
        patch("newGeYi.comics.backend.Comfy.render", side_effect=["c", OSError(), OSError(), "c"]),
        patch.object(bk, "n", return_value="n") as fallback,
        patch("newGeYi.comics.backend.time.sleep"),
    ):
        assert [bk.draw(1, DEFAULT, tmp_path / "a.png", f, 1, [])[1] for _ in range(3)] == ["C", "N", "C"]
        assert fallback.call_count == 1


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
                hint="stars",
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
    studio.send_book = Mock()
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

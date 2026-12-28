# -*- encoding: utf-8 -*-
"""Independent, restart-safe daily group report journal (no runtime/config imports).

Periods end at 17:30 Beijing time. ``sending`` is deliberately terminal for
automatic work: a crash there leaves delivery uncertain and requires review.
Every connection is short lived; BEGIN IMMEDIATE serializes leases even across
store instances/processes. No network or media access takes place here.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, time as daytime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
import time
import uuid

_TAG = re.compile(r'\[(?:CQ|OP):([A-Za-z_][A-Za-z_0-9]*)(?:,[^\]]*)?\]', re.I)
BJ = timezone(timedelta(hours=8))
RETRY_MINUTES = (1, 2, 15, 30, 60, 120, 240, 360)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS summary_parts (
 session_key TEXT NOT NULL, day TEXT NOT NULL, phase TEXT NOT NULL,
 fingerprint TEXT NOT NULL, note TEXT NOT NULL,
 PRIMARY KEY(session_key, day, phase)
);

CREATE TABLE IF NOT EXISTS messages (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 session_key TEXT NOT NULL, group_id TEXT NOT NULL, host_id TEXT NOT NULL,
 bot_hash TEXT NOT NULL, platform TEXT NOT NULL, sdk TEXT NOT NULL,
 sender_id TEXT NOT NULL, sender_name TEXT NOT NULL,
 message_id TEXT NOT NULL, occurred_at REAL NOT NULL, day TEXT NOT NULL,
 text TEXT NOT NULL, image_count INTEGER NOT NULL, face_count INTEGER NOT NULL,
 UNIQUE(session_key, message_id)
);
CREATE INDEX IF NOT EXISTS daily_messages_day ON messages(day, session_key);
CREATE INDEX IF NOT EXISTS daily_messages_time ON messages(session_key, occurred_at, id);
CREATE TABLE IF NOT EXISTS pending_rewards (
 session_key TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(session_key,day)
);
CREATE TABLE IF NOT EXISTS reports (
 session_key TEXT NOT NULL, day TEXT NOT NULL, state TEXT NOT NULL,
 attempts INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
 lease_until REAL NOT NULL DEFAULT 0, next_attempt_at REAL NOT NULL DEFAULT 0,
 report_json TEXT, image_path TEXT NOT NULL DEFAULT '',
 error TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL,
 sent_at REAL, PRIMARY KEY(session_key, day)
);
"""


def _day(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError('day must be YYYY-MM-DD')
    return parsed


def _stamp(value=None) -> float:
    if value is None:
        return time.time()
    result = value.timestamp() if isinstance(value, datetime) else float(value)
    if not math.isfinite(result):
        raise ValueError('timestamp must be finite')
    return result


def _clean(text: str) -> str:
    # Drop all action parameters, including signed media URLs, tokens and paths.
    # Ordinary text (including ordinary links) is kept verbatim.
    def replace(match):
        kind = match.group(1).lower()
        return {'image': '[图片]', 'face': '[表情]', 'record': '[语音]',
                'video': '[视频]', 'at': '[提及]', 'reply': '[回复]'}.get(kind, '[消息段]')
    return _TAG.sub(replace, text)


class DailyReportStore:
    def __init__(self, path):
        self.path = str(Path(path).resolve())
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        existing = Path(self.path).is_file() and Path(self.path).stat().st_size
        with self._connection() as conn:
            version = conn.execute('PRAGMA user_version').fetchone()[0]
            if version > 2:
                raise ValueError('不支持的日报数据库版本')
            if existing and version < 2:
                from .snapshots import online
                online(Path(self.path), Path(self.path + '.before-1730-' + uuid.uuid4().hex))
            conn.execute('PRAGMA journal_mode=WAL')
            conn.executescript(_SCHEMA)
        with self._transaction() as conn:
            if 'char_count' not in {r[1] for r in conn.execute('PRAGMA table_info(messages)')}:
                conn.execute('ALTER TABLE messages ADD COLUMN char_count INTEGER')
            if conn.execute('PRAGMA user_version').fetchone()[0] < 2:
                self._switch_periods(conn, datetime.now(BJ).date())
                conn.execute('PRAGMA user_version=2')

    @staticmethod
    def _switch_periods(conn, today):
        """Rebucket the first full 17:30 window without changing a published report."""
        count = conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0]
        # v1 tagged 17:30–23:30 with the calendar day, and 23:30–00:00
        # with tomorrow. Only move rows still carrying the old date. The
        # previous report may already be sent; its ledger must remain final.
        for source in (today, today - timedelta(days=1)):
            target = source + timedelta(days=1)
            start = datetime.combine(source, daytime(17, 30), BJ).timestamp()
            end = datetime.combine(target, daytime.min, BJ).timestamp()
            conn.execute('''UPDATE messages SET day=?
                WHERE day=? AND occurred_at>=? AND occurred_at<?
                AND NOT EXISTS (SELECT 1 FROM reports r WHERE r.session_key=messages.session_key
                    AND r.day=? AND r.state IN ('generated','sending','sent'))''',
                (target.isoformat(), source.isoformat(), start, end, target.isoformat()))
        if (conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0] != count
                or [row[0] for row in conn.execute('PRAGMA quick_check')] != ['ok']):
            raise RuntimeError('日报换期完整性检查失败，已回滚')

    @contextmanager
    def _connection(self):
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=10000')
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _transaction(self):
        with self._connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    def record(self, msg, now=None) -> bool:
        """Insert a group message; return False for private messages or ID replay.

        Missing IDs get ``fallback:<uuid>``; repeated text remains separate.
        received_at accepts epoch seconds, milliseconds or datetime; nonpositive
        or invalid received_at falls back to now. Routing and timestamps are frozen.
        """
        session = msg.session
        if not msg.is_group or session.session_type != 'group':
            return False
        try:
            stamp = _stamp(getattr(msg, 'received_at', 0))
            if stamp > 100_000_000_000:  # epoch milliseconds from adapters
                stamp /= 1000
            if stamp <= 0:
                raise ValueError('unset received_at')
            day = (datetime.fromtimestamp(stamp, BJ) + timedelta(hours=6, minutes=30)).date().isoformat()
        except (ValueError, TypeError, OverflowError, OSError):
            stamp = _stamp(now)
            day = (datetime.fromtimestamp(stamp, BJ) + timedelta(hours=6, minutes=30)).date().isoformat()
        raw = str(getattr(msg, 'raw_text', '') or msg.text or '')
        kinds = [m.group(1).lower() for m in _TAG.finditer(raw)]
        message_id = str(msg.message_id or '').strip() or 'fallback:' + uuid.uuid4().hex
        values = (session.as_text(), str(session.target_id), str(session.host_id),
                  str(session.bot_hash), str(session.platform), str(session.sdk),
                  str(msg.sender_id), str(msg.sender_name), message_id, stamp, day,
                  _clean(str(msg.text or '')), kinds.count('image') + kinds.count('mface'), kinds.count('face'),
                  sum(c.isalnum() for c in _TAG.sub('', raw)))
        with self._transaction() as conn:
            cur = conn.execute('INSERT OR IGNORE INTO messages '
                               '(session_key,group_id,host_id,bot_hash,platform,sdk,sender_id,'
                               'sender_name,message_id,occurred_at,day,text,image_count,face_count,char_count) '
                               'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', values)
            return cur.rowcount == 1

    def day_messages(self, session_key, day: str) -> list[dict]:

        _day(day)
        with self._connection() as conn:
            return [dict(row) for row in conn.execute(
                'SELECT * FROM messages WHERE session_key=? AND day=? ORDER BY occurred_at,id',
                (session_key, day))]

    def ready(self, today):
        with self._connection() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT session_key, day FROM reports WHERE day<? AND state IN ('generated','failed','pending','processing') "
                "AND image_path<>'' ORDER BY day", (today,))]

    def trend_rows(self, key, uid, first, last):
        """Pass uid=None for group-wide daily maxima. Older rows still need the text fallback."""
        with self._connection() as conn:
            conn.execute('BEGIN')
            days = {row[0] for row in conn.execute(
                'SELECT DISTINCT day FROM messages WHERE session_key=? AND day BETWEEN ? AND ?',
                (key, first, last))}
            rows = conn.execute(
                'SELECT day, sender_id, sender_name, image_count, char_count, '
                'CASE WHEN char_count IS NULL THEN text END AS text FROM messages '
                'WHERE session_key=? AND day BETWEEN ? AND ? '
                + ('AND sender_id=? ' if uid is not None else '') + 'ORDER BY occurred_at,id',
                (key, first, last) + ((uid,) if uid is not None else ()))
            return days, [dict(row) for row in rows]

    def pending_days(self, before_day: str, oldest_day=None) -> list[dict]:
        """Message-bearing group days before an exclusive upper bound.

        oldest_day is inclusive. Includes leased/backoff days (claim decides
        eligibility), excludes sent/sending. Metadata is
        sufficient to reconstruct a SessionKey without loading message bodies.
        """
        _day(before_day)
        if oldest_day is not None:
            _day(oldest_day)
        with self._connection() as conn:
            return [dict(row) for row in conn.execute('''
                SELECT m.session_key,m.day,m.group_id,m.host_id,m.bot_hash,m.platform,m.sdk,
                       COUNT(*) AS message_count,MIN(m.occurred_at) AS first_at,
                       MAX(m.occurred_at) AS last_at
                FROM messages m LEFT JOIN reports r
                    ON r.session_key=m.session_key AND r.day=m.day
                WHERE m.day<? AND (? IS NULL OR m.day>=?)
                    AND (r.state IS NULL OR r.state NOT IN ('sent','sending'))
                GROUP BY m.session_key,m.day ORDER BY m.day,m.session_key
                ''', (before_day, oldest_day, oldest_day))]

    def claim(self, session_key, day: str, now=None, lease_seconds=900) -> bool:
        _day(day)
        stamp = _stamp(now)
        lease = float(lease_seconds)
        if not math.isfinite(lease) or lease <= 0:
            raise ValueError('lease_seconds must be positive')
        with self._transaction() as conn:
            conn.execute("INSERT OR IGNORE INTO reports(session_key,day,state,updated_at) "
                         "VALUES(?,?,'pending',?)", (session_key, day, stamp))
            cur = conn.execute('''UPDATE reports SET state='processing',attempts=attempts+1,
                lease_until=?,next_attempt_at=0,updated_at=?
                WHERE session_key=? AND day=? AND
                (state='pending' OR
                 (state IN ('generated','processing') AND lease_until<=?) OR
                 (state='failed' AND next_attempt_at<=?))''',
                (stamp+lease, stamp, session_key, day, stamp, stamp))
            return cur.rowcount == 1

    def mark_generated(self, session_key, day, report_json, image_path, *, attempt=None, ready_at=None):
        """Persist result only for the owner of the current claim generation."""
        value = json.loads(report_json) if isinstance(report_json, str) else report_json
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        with self._transaction() as conn:
            cur = conn.execute("UPDATE reports SET state='generated',report_json=?,image_path=?,"
                               "lease_until=COALESCE(?,lease_until),updated_at=? WHERE session_key=? AND day=? AND state='processing' "
                               "AND (? IS NULL OR attempts=?)",
                               (encoded, str(image_path), ready_at, time.time(), session_key, day, attempt, attempt))
            if cur.rowcount == 1:
                conn.execute('DELETE FROM summary_parts WHERE session_key=? AND day=?', (session_key, day))
                return True
            return False

    def get_report(self, session_key, day) -> dict | None:
        _day(day)
        with self._connection() as conn:
            row = conn.execute('SELECT * FROM reports WHERE session_key=? AND day=?',
                               (session_key, day)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result['report_json'] = json.loads(result['report_json']) if result['report_json'] else None
        return result

    def pending_rewards(self):
        with self._connection() as conn:
            return conn.execute('SELECT session_key,day FROM pending_rewards').fetchall()

    def settled(self, key, day):
        with self._transaction() as conn:
            conn.execute('DELETE FROM pending_rewards WHERE session_key=? AND day=?', (key, day))

    def mark_sending(self, session_key, day, *, attempt=None, reward=False):
        """Commit before send; uncertain deliveries are never automatically retried."""
        with self._transaction() as conn:
            cur = conn.execute("UPDATE reports SET state='sending',lease_until=0,updated_at=? "
                               "WHERE session_key=? AND day=? AND state='generated' "
                               "AND (? IS NULL OR attempts=?)",
                               (time.time(), session_key, day, attempt, attempt))
            if cur.rowcount and reward:
                conn.execute('INSERT OR IGNORE INTO pending_rewards VALUES(?,?)', (session_key, day))
            return cur.rowcount == 1

    def mark_sent(self, session_key, day, now=None, *, attempt=None):
        stamp = _stamp(now)
        with self._transaction() as conn:
            cur = conn.execute("UPDATE reports SET state='sent',sent_at=?,updated_at=?,error='' "
                               "WHERE session_key=? AND day=? AND state='sending' "
                               "AND (? IS NULL OR attempts=?)",
                               (stamp, stamp, session_key, day, attempt, attempt))
            return cur.rowcount == 1

    def mark_failed(self, session_key, day, error, now=None, *, attempt=None, rejected=False):
        """Bounded retry before send, or after an explicit adapter rejection.

        Without rejected=True, a sending row stays uncertain even on exception.
        attempt fences off stale workers whose processing lease was reclaimed.
        """
        stamp = _stamp(now)
        with self._transaction() as conn:
            row = conn.execute('SELECT state,failures,attempts FROM reports WHERE session_key=? AND day=?',
                               (session_key, day)).fetchone()
            if row is None or row['state'] == 'sent' or (attempt is not None and row['attempts'] != attempt):
                return False
            if row['state'] == 'sending' and not rejected:
                conn.execute('UPDATE reports SET error=?,updated_at=? WHERE session_key=? AND day=?',
                             (str(error)[:2000], stamp, session_key, day))
                return False
            if row['state'] not in ('processing', 'generated', 'sending'):
                return False
            failures = row['failures'] + 1
            conn.execute("UPDATE reports SET state='failed',failures=?,lease_until=0,"
                         "next_attempt_at=?,error=?,updated_at=? WHERE session_key=? AND day=?",
                         (failures, stamp + 60 * RETRY_MINUTES[min(failures, len(RETRY_MINUTES)) - 1], str(error)[:2000], stamp,
                          session_key, day))
            return True

    def read_part(self, key, day, phase, fingerprint):
        with self._connection() as conn:
            row = conn.execute('SELECT note FROM summary_parts WHERE session_key=? AND day=? '
                               'AND phase=? AND fingerprint=?', (key, day, phase, fingerprint)).fetchone()
            return json.loads(row[0]) if row else None

    def save_part(self, key, day, phase, fingerprint, note, attempt):
        with self._transaction() as conn:
            cur = conn.execute("INSERT OR REPLACE INTO summary_parts SELECT session_key,day,?,?,? "
                               "FROM reports WHERE session_key=? AND day=? AND state='processing' AND attempts=?",
                               (phase, fingerprint, json.dumps(note, ensure_ascii=False), key, day, attempt))
            return cur.rowcount == 1

    def recover_unsent(self):
        """Single plugin worker startup: resume interrupted pre-send jobs, never sent/sending."""
        with self._transaction() as conn:
            return conn.execute("UPDATE reports SET state='pending',lease_until=0,"
                                "next_attempt_at=0 WHERE state='processing'").rowcount

    def prune(self, before_day):
        """Delete only raw messages before the exclusive bound; retain report ledger."""
        _day(before_day)
        with self._transaction() as conn:
            conn.execute('DELETE FROM summary_parts WHERE day<?', (before_day,))
            return conn.execute('DELETE FROM messages WHERE day<?', (before_day,)).rowcount

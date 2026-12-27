"""Group-local event ledger with cross-group QQ profiles."""

import hashlib
import json
import sqlite3
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone

BJ = timezone(timedelta(hours=8))
WEEK = 604800
PERSONAL = '@qq'
PERIODS = {
    '虾头榜': 'day',
    '今日虾头榜': 'day',
    '本周虾头榜': 'week',
    '月度虾头榜': 'month',
    '历史虾头榜': 'all',
}


def start(now, period='week'):
    if period == 'all':
        return 0
    day = (datetime.fromtimestamp(now, BJ) - timedelta(hours=12)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    if period == 'week':
        day -= timedelta(days=day.weekday())
    elif period == 'month':
        day = day.replace(day=1)
    return int(day.timestamp())


def keys(r):
    if r['mid'] and (not r.get('forwarded') or r['trusted']):
        yield 'm:' + r['mid']
    if r.get('uid') and r.get('ts') and r.get('text') and (r.get('forwarded') or not r.get('mid')):
        content = [r['uid'], r['ts'], r['text'], r['trusted']]
        yield 't:' + hashlib.sha256(json.dumps(content).encode()).hexdigest()


def forward_keys(room, r):
    prefix = room.rsplit(':', 1)[0] + ':forward'
    for key in keys(r):
        if key.startswith('m:') and r.get('origin_group'):
            yield room.rsplit(':', 1)[0] + ':' + r['origin_group'], key
        else:
            yield prefix, key


def encode(obj):
    return json.dumps(obj, ensure_ascii=False)


class Ledger:
    def __init__(self, path):
        self.path = str(path)
        with self.open() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS events(
              id INTEGER PRIMARY KEY, room TEXT, stamp INTEGER, body TEXT);
            CREATE INDEX IF NOT EXISTS by_room ON events(room,stamp);
            CREATE TABLE IF NOT EXISTS refs(room TEXT, ref TEXT, event INTEGER, PRIMARY KEY(room,ref));
            CREATE TABLE IF NOT EXISTS scores(event INTEGER, uid TEXT, name TEXT, points INTEGER,
              PRIMARY KEY(event,uid), CHECK(points BETWEEN 0 AND 100));
            CREATE INDEX IF NOT EXISTS by_member ON scores(uid,event);
            CREATE TABLE IF NOT EXISTS changes(event INTEGER, stamp INTEGER, actor TEXT, action TEXT, prior TEXT);
            CREATE TABLE IF NOT EXISTS awards(room TEXT, uid TEXT, title TEXT, stamp INTEGER,
              PRIMARY KEY(room,uid,title));
            CREATE TABLE IF NOT EXISTS rooms(room TEXT PRIMARY KEY, next_week INTEGER);
            CREATE TABLE IF NOT EXISTS enabled_rooms(room TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS weeks(room TEXT, stamp INTEGER, top TEXT, PRIMARY KEY(room,stamp));
            CREATE TABLE IF NOT EXISTS reports(first_event INTEGER PRIMARY KEY, ids TEXT, count INTEGER, comment TEXT);
            CREATE TABLE IF NOT EXISTS scenes(event INTEGER PRIMARY KEY, transcript TEXT);
            CREATE TABLE IF NOT EXISTS public_numbers(last_number INTEGER NOT NULL);
            """)
            # Preserve earned titles even after a later correction. Backfill silently once.
            with db:
                db.execute('BEGIN IMMEDIATE')
                if 'board' not in {r[1] for r in db.execute('PRAGMA table_info(scores)')}:
                    db.execute('ALTER TABLE scores ADD COLUMN board TEXT')
                    db.execute('UPDATE scores SET board=(SELECT room FROM events WHERE id=event)')
                    db.execute('CREATE INDEX by_board ON scores(board,uid,event)')
                # The internal key remains stable for refs, revisions and zero-point decisions.
                if 'public_no' not in {r[1] for r in db.execute('PRAGMA table_info(events)')}:
                    db.execute('ALTER TABLE events ADD COLUMN public_no INTEGER')
                    db.execute('CREATE UNIQUE INDEX public_events ON events(public_no)')
                    db.execute('INSERT INTO public_numbers SELECT COALESCE(MAX(id),0) FROM events')
                    db.execute(
                        'UPDATE events SET public_no=id WHERE id IN (SELECT event FROM scores WHERE points>0)'
                    )
                if db.execute('PRAGMA user_version').fetchone()[0] == 0:
                    db.execute(
                        """INSERT OR IGNORE INTO awards
                        SELECT ?,uid,title,MIN(stamp) FROM awards
                        WHERE title IN ('一虾惊人','深海霸主') GROUP BY uid,title""",
                        (PERSONAL,),
                    )
                    db.execute(
                        """INSERT OR IGNORE INTO awards
                        SELECT ?,uid,'深海霸主',MAX(stamp) FROM scores JOIN events ON id=event
                        GROUP BY uid HAVING SUM(points)>=1000""",
                        (PERSONAL,),
                    )
                    db.execute('PRAGMA user_version=1')

    @contextmanager
    def open(self, write=False):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            with db:
                if write:
                    db.execute('BEGIN IMMEDIATE')
                yield db
        finally:
            db.close()

    def enabled(self, room, db=None):
        if db is None:
            with self.open() as conn:
                return self.enabled(room, conn)
        return db.execute('SELECT 1 FROM enabled_rooms WHERE room=?', (room,)).fetchone() is not None

    def set_enabled(self, room, enabled, now):
        with self.open(True) as db:
            if enabled:
                added = db.execute('INSERT OR IGNORE INTO enabled_rooms VALUES(?)', (room,)).rowcount
                if added:
                    # Do not deliver missed weekly notices after an intentional pause.
                    db.execute(
                        'UPDATE rooms SET next_week=MAX(next_week,?) WHERE room=?', (start(now), room)
                    )
            else:
                db.execute('DELETE FROM enabled_rooms WHERE room=?', (room,))

    @staticmethod
    def find(db, room, refs):
        for ref in refs:
            hit = db.execute('SELECT event FROM refs WHERE room=? AND ref=?', (room, ref)).fetchone()
            if hit:
                return hit[0]

    @staticmethod
    def event(db, room, eid):
        hit = db.execute('SELECT body,public_no FROM events WHERE room=? AND id=?', (room, eid)).fetchone()
        return dict(json.loads(hit[0]), number=hit[1]) if hit else None

    def numbered(self, db, room, number, *, admin=False):
        hit = db.execute('SELECT id FROM events WHERE room=? AND public_no=?', (room, number)).fetchone()
        e = self.event(db, room, hit[0]) if hit else None
        if e and (admin or max(e['scores'].values(), default=0) > 0):
            return e

    @staticmethod
    def named(db, room, title):
        rows = db.execute(
            """SELECT public_no,body FROM events WHERE room=? AND public_no IS NOT NULL
            AND EXISTS(SELECT 1 FROM scores WHERE event=id AND points>0) ORDER BY public_no DESC""",
            (room,),
        )
        matches = []
        for number, body in rows:
            e = json.loads(body)
            if e['title'].strip('《》 ') == title:
                matches.append(dict(e, number=number))
                if len(matches) == 10:
                    break
        return matches

    @staticmethod
    def scene(db, eid):
        hit = db.execute('SELECT transcript FROM scenes WHERE event=?', (eid,)).fetchone()
        return json.loads(hit[0]) if hit else []

    def append_scene(self, room, eid, item):
        with self.open(True) as db:
            if not self.enabled(room, db):
                return False
            event = self.event(db, room, eid)
            if not event or not any(event['scores'].values()):
                return False
            rows = self.scene(db, eid)
            if not rows or any(r['mid'] == item['mid'] for r in rows):
                return False
            db.execute('UPDATE scenes SET transcript=? WHERE event=?', (encode(rows + [item]), eid))
            return True

    @staticmethod
    def profile(db, uid, room, now):
        """Only numbers leave the source group. Include the local share for comparison."""
        sql = """WITH periods(label,since) AS (VALUES ('今日',?),('本周',?),('本月',?),('历史',?)),
                 personal AS (SELECT stamp,board AS room,points FROM scores JOIN events ON event=id
                              WHERE uid=? AND points>0)
                 SELECT label,COALESCE(SUM(points),0),COUNT(points),COALESCE(MAX(points),0),
                        SUM(CASE WHEN room=? THEN points ELSE 0 END)
                 FROM periods LEFT JOIN personal ON stamp>=since GROUP BY label"""
        bounds = [start(now, p) for p in ('day', 'week', 'month', 'all')]
        return {label: stats for label, *stats in db.execute(sql, (*bounds, uid, room))}

    @staticmethod
    def ranks(db, room, since=0, until=2**40):
        sql = """WITH history AS (
          SELECT uid, MAX(points) peak, MAX(event) last_id FROM scores JOIN events ON id=event
          WHERE board=? GROUP BY uid)
          SELECT a.uid, SUM(a.points),COUNT(*),h.peak,last.name
          FROM scores a JOIN events b ON b.id=a.event JOIN history h ON h.uid=a.uid
          JOIN scores last ON last.uid=h.uid AND last.event=h.last_id
          WHERE a.board=? AND b.stamp>=? AND b.stamp<? AND a.points>0
          GROUP BY a.uid ORDER BY SUM(a.points) DESC, MAX(a.points) DESC, a.uid"""
        return db.execute(sql, (room, room, since, until)).fetchall()

    @staticmethod
    def history(db, room, uid, page, by_score):
        # Only the queried member's positive share counts, even for joint events.
        base = """ FROM events JOIN scores ON event=id
                 WHERE room=? AND uid=? AND points>0 AND public_no IS NOT NULL """
        total, count, peak = db.execute(
            'SELECT SUM(points),COUNT(*),MAX(points)' + base, (room, uid)
        ).fetchone()
        if not count:
            return None
        name = db.execute(
            'SELECT name' + base + 'ORDER BY stamp DESC,id DESC LIMIT 1', (room, uid)
        ).fetchone()[0]
        order = 'points DESC,' if by_score else ''
        sql = (
            'SELECT body,public_no,points'
            + base
            + 'ORDER BY '
            + order
            + "COALESCE(NULLIF(json_extract(body,'$.time'),0),stamp) DESC,id DESC LIMIT 10 OFFSET ?"
        )
        events = [
            dict(json.loads(body), number=num, points=points)
            for body, num, points in db.execute(sql, (room, uid, (page - 1) * 10))
        ]
        return dict(
            uid=uid,
            name=name,
            total=total,
            count=count,
            peak=peak,
            events=events,
            page=page,
            pages=(count + 9) // 10,
            by_score=by_score,
        )

    @staticmethod
    def highlights(db, room, since=0, until=2**40, uid='', offset=0, board_only=False):
        sql = """SELECT body,public_no,MAX(points) FROM events JOIN scores ON event=id
                 WHERE room=? AND stamp>=? AND stamp<? AND points>0 AND public_no IS NOT NULL """
        if board_only:
            sql += 'AND board=room '
        sql += (
            'AND uid=? GROUP BY id ORDER BY stamp DESC,id DESC'
            if uid
            else 'GROUP BY id ORDER BY MAX(points) DESC,id'
        )
        params = [room, since, until] + ([uid] if uid else []) + [offset]
        events = []
        for body, number, _ in db.execute(sql + ' LIMIT 10 OFFSET ?', params):
            event = dict(json.loads(body), number=number)
            if board_only:
                event['scores'] = {
                    u: v for u, v in event['scores'].items() if event.get('boards', {}).get(u, room) == room
                }
            events.append(event)
        return events

    @staticmethod
    def grant(db, room, uid, title, now, notices):
        if db.execute('INSERT OR IGNORE INTO awards VALUES(?,?,?,?)', (room, uid, title, now)).rowcount:
            notices.append(f'{uid} 获得「{title}」')

    def milestone(self, db, room, now):
        notices = []
        boards = [self.ranks(db, room, start(now, p)) for p in set(PERIODS.values())]
        if all(boards) and len({b[0][0] for b in boards}) == 1:
            self.grant(db, room, boards[0][0][0], '虾头大满贯', now, notices)
        return notices

    def save(self, room, body, actor, action, now, refs, eid=None, scene=None, *, conn=None):
        with self.open(True) if conn is None else nullcontext(conn) as db:
            if not self.enabled(room, db):
                raise ValueError('本群虾头榜已关闭')
            old = self.event(db, room, eid)
            if eid and (not old or old['revision'] != body['revision']):
                raise ValueError('事件已经变更，请重新查询。')
            refs = set(refs)
            for ref in refs:
                hit = self.find(db, room, [ref])
                if hit and hit != eid:
                    if eid:
                        raise ValueError('补充内容属于其他已评分事件。')
                    return self.event(db, room, hit), ['已评分，本次未重复累计。']
            boards = body.setdefault('boards', {})
            for uid in body['scores']:
                if uid in boards:
                    continue
                group = next(
                    (r.get('origin_group') for r in body['rows'] if r['uid'] == uid and r.get('scoring')),
                    '',
                )
                origin = room.rsplit(':', 1)[0] + ':' + group if group else ''
                boards[uid] = origin if origin and self.enabled(origin, db) else room
            if old:
                for r in body['rows']:
                    if r.get('forwarded') and r.get('scoring'):
                        for scope, key in forward_keys(room, r):
                            hit = self.find(db, scope, [key])
                            if hit and hit != eid:
                                raise ValueError('补充内容属于其他已评分事件。')
                            db.execute('INSERT OR IGNORE INTO refs VALUES(?,?,?)', (scope, key, eid))
            peak = (
                db.execute(
                    'SELECT MAX(points) FROM scores JOIN events ON id=event WHERE board=?', (room,)
                ).fetchone()[0]
                or 0
            )
            if old:
                db.execute('INSERT INTO changes VALUES(?,?,?,?,?)', (eid, now, actor, action, encode(old)))
                db.execute('DELETE FROM scores WHERE event=?', (eid,))
            else:
                eid = db.execute(
                    "INSERT INTO events(room,stamp,body) VALUES(?,?,'')", (room, now)
                ).lastrowid
                db.execute('INSERT OR IGNORE INTO rooms VALUES(?,?)', (room, start(now)))
                body.update(stamp=now, source=action, actor=actor)
            body.update(id=eid, revision=body.get('revision', 0) + 1)
            number = old and old['number']
            if any(body['scores'].values()):
                if number is None:
                    db.execute('UPDATE public_numbers SET last_number=last_number+1')
                    number = db.execute('SELECT last_number FROM public_numbers').fetchone()[0]
                if scene:
                    db.execute('INSERT OR IGNORE INTO scenes VALUES(?,?)', (eid, encode(scene)))
            body['number'] = number
            db.execute('UPDATE events SET body=?,public_no=? WHERE id=?', (encode(body), number, eid))
            db.executemany('INSERT OR IGNORE INTO refs VALUES(?,?,?)', ((room, k, eid) for k in refs))
            db.executemany(
                'INSERT INTO scores(event,uid,name,points,board) VALUES(?,?,?,?,?)',
                ((eid, u, body['names'][u], v, boards[u]) for u, v in body['scores'].items()),
            )
            notices = []
            affected = set(boards.values()) | set((old or {}).get('boards', {}).values())
            if number:
                for target in affected or {room}:
                    db.execute('INSERT OR IGNORE INTO rooms VALUES(?,?)', (target, start(now)))
                    earned = self.milestone(db, target, now)
                    if target == room:
                        notices.extend(earned)
            for uid, points in body['scores'].items():
                if not points:
                    continue
                if points >= 90:
                    self.grant(db, PERSONAL, uid, '一虾惊人', now, notices)
                total = db.execute('SELECT SUM(points) FROM scores WHERE uid=?', (uid,)).fetchone()[0]
                if total >= 1000:
                    self.grant(db, PERSONAL, uid, '深海霸主', now, notices)
            if max((v for u, v in body['scores'].items() if boards[u] == room), default=0) > peak:
                notices.insert(0, '刷新本群单次最高纪录！')
            if old:
                for u in sorted(set(old['scores']) | set(body['scores'])):
                    delta = body['scores'].get(u, 0) - old['scores'].get(u, 0)
                    notices.append(f'{u} 实际变动 {delta:+d}')
            return body, notices

    def settle(self, room, now):
        with self.open(True) as db:
            if not self.enabled(room, db):
                return
            since = db.execute('SELECT next_week FROM rooms WHERE room=?', (room,)).fetchone()[0]
            if since >= start(now):
                return
            end = since + WEEK
            ranks = self.ranks(db, room, since, end)
            db.execute('UPDATE rooms SET next_week=? WHERE room=?', (end, room))
            if not ranks:
                return ()
            db.execute('INSERT INTO weeks VALUES(?,?,?)', (room, since, encode(ranks[:3])))
            notices = []
            winner = ranks[0][0]
            wins = {
                t
                for t, top in db.execute('SELECT stamp,top FROM weeks WHERE room=?', (room,))
                if json.loads(top)[0][0] == winner
            }
            for title, condition in [
                ('本周虾王', True),
                ('世袭虾王', {since - WEEK, since - 2 * WEEK} <= wins),
                ('虾头活化石', len(wins) >= 10),
            ]:
                if condition:
                    self.grant(db, room, winner, title, now, notices)
            past = {r[0] for r in self.ranks(db, room, 0, since)}
            for u, *_ in ranks[:3]:
                if u not in past:
                    self.grant(db, room, u, '后起之虾', now, notices)
            notices += self.milestone(db, room, now)
            return since, ranks[:10], self.highlights(db, room, since, end, board_only=True)[:1], notices

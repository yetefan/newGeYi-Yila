"""伊菈的固定 UTC 生活日历。SQLite 中的预约先于模型请求提交。"""
from __future__ import annotations

import json
import logging
import random
import re
import sqlite3
import threading
import time
from contextlib import closing, contextmanager

from ..context.character_time import character_datetime
from ..models import ModelRequest
from ..presentation.renderer import audit_reply, escape_message_text
from ..routing.private_active import KEY_CONSENT, PrivateActivePlanner

log = logging.getLogger('newGeYi.life')
DAY = 86400
INTERESTS = ('阅读', '茶点', '骑马', '园艺', '学业', '散步')
FIELDS = ('经历', '心情', '持续事件', '目标', '人物关系', '记忆', '成长', '分享')


def due(last, now, hours):
    """只产出已经过去的窗口。长停机保留一个合并窗口和最近三个日期。"""
    if last is None:
        return [(now, '初次开局')]
    if last >= now:
        return []
    today = now // DAY * DAY
    if now - last < DAY:
        slots = [d + h * 3600 for d in (today - DAY, today) for h in hours
                 if last < d + h * 3600 <= now]
        return [(slots[-1], '日常' if len(slots) == 1 else '合并补算')] if slots else []
    first = last // DAY * DAY
    days = list(range(max(first, today - 7 * DAY), today + 1, DAY))
    items = []
    if now - last > 7 * DAY:
        cutoff = today - 2 * DAY
        items.append((cutoff - 1, '较早经历摘要'))
        days = [d for d in days if d >= cutoff]
    for day in days:
        eligible = [day + h * 3600 for h in hours if last < day + h * 3600 <= now]
        if eligible:
            items.append((eligible[-1], '逐日补算'))
    return items


class Life:
    def __init__(self, runtime, path):
        self.r = runtime
        self.path = str(path)
        self.stop_event = threading.Event()
        self.worker = None
        self.lock = threading.RLock()

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            with db:
                db.execute('BEGIN IMMEDIATE')
                yield db

    def setup(self):
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS journal(t INTEGER PRIMARY KEY,stage INTEGER,kind TEXT,body TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS calls(t INTEGER PRIMARY KEY, stamp INTEGER, status TEXT, tokens INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS traits(t INTEGER PRIMARY KEY, value TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS contacts(uid TEXT PRIMARY KEY,bot TEXT,last INTEGER DEFAULT 0,enabled INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS deliveries(t INTEGER,uid TEXT,status TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS interests(uid TEXT PRIMARY KEY,topic TEXT,day INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS memories(day INTEGER,stage INTEGER,summary TEXT,PRIMARY KEY(day,stage))')
            db.execute('CREATE TABLE IF NOT EXISTS ongoing(stage INTEGER,field TEXT,value TEXT,t INTEGER,PRIMARY KEY(stage,field))')

    @staticmethod
    def get(db, key, default=''):
        row = db.execute('SELECT v FROM settings WHERE k=?', (key,)).fetchone()
        return row[0] if row else default

    @staticmethod
    def put(db, key, val):
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, str(val)))

    def start(self):
        self.setup()
        if self.worker and self.worker.is_alive():
            return
        self.stop_event.clear()
        self.worker = threading.Thread(target=self.run, name='yila-life', daemon=True)
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        if self.worker:
            self.worker.join(timeout=3)

    def run(self):
        while not self.stop_event.is_set():
            try:
                self.tick(int(time.time()))
            except Exception:
                log.exception('生活推演巡检失败')
            self.stop_event.wait(45)

    @staticmethod
    def history(db, stage, n=4):
        rows = db.execute('SELECT * FROM journal WHERE stage<=? ORDER BY t DESC LIMIT ?', (stage,n))
        return [(r['t'], json.loads(r['body'])) for r in rows]

    def reserve(self, now):
        with self.db() as db:
            if self.get(db, 'paused') == '1':
                return
            raw = self.get(db, 'cursor')
            hours = json.loads(self.get(db, 'hours', '[8,12,17,22]'))
            plan = due(int(raw) if raw else None, now, hours)
            # 保存整个补算计划，中途重启不会把余下的逐日窗口拆回正常窗口。
            pending = json.loads(self.get(db, 'pending', '[]'))
            if not pending:
                pending = plan
            manual = self.get(db, 'manual') == '1'
            if not pending and manual:
                pending = [(now, '手动')]
            if not pending:
                return
            stamp, kind = pending[0]
            lease = db.execute('SELECT * FROM calls WHERE t=?', (stamp,)).fetchone()
            if lease and now - lease['stamp'] < 600:
                return
            if lease:
                # 请求可能已付费；恢复游标但不重发。
                db.execute("UPDATE calls SET status='中断' WHERE t=?", (stamp,))
                self.finish(db, stamp, pending[1:])
                return
            day = now // DAY
            count = db.execute('SELECT count(*) FROM calls WHERE stamp>=?', (day*DAY,)).fetchone()[0]
            if count >= int(self.get(db, 'budget', '5')):
                return
            self.put(db, 'pending', json.dumps(pending))
            self.put(db, 'manual', 0)
            db.execute("INSERT INTO calls VALUES(?,?,'请求中',0)", (stamp,now))
            history = self.history(db, 0)
            # 私密推演只读该层及公开信息，绝不向下转用模型输出。
            sequence = (0, 2, 0, 3, 0, 1, 0, 4, 0, 5)
            index = db.execute('SELECT count(*) FROM calls').fetchone()[0] - 1
            stage = sequence[index % len(sequence)]
            if stage:
                history = self.history(db, stage)
            topics = [r[0] for r in db.execute('SELECT DISTINCT topic FROM interests WHERE day>=?', (day-1,))]
            trait = db.execute('SELECT value FROM traits ORDER BY t DESC LIMIT 1').fetchone()
            memories = [row[0] for row in db.execute(
                'SELECT summary FROM memories WHERE stage<=? ORDER BY day DESC LIMIT 3', (stage,))]
            memories.extend(row['field']+'：'+row['value'] for row in db.execute(
                'SELECT field,value FROM ongoing WHERE stage<=? ORDER BY t', (stage,)))
            return stamp, kind, stage, history, topics, trait[0] if trait else '', self.get(db, 'model'), pending[1:], memories

    def finish(self, db, stamp, remaining):
        self.put(db, 'cursor', stamp)
        self.put(db, 'pending', json.dumps(remaining))

    def tick(self, now):
        job = self.reserve(now)
        if not job:
            return
        stamp, kind, stage, history, topics, trait, model, remaining, memories = job
        scope = 'private' if stage else 'group'
        book = self.r.worldbook
        ids = {'daily-study','place-manor','place-garden','daily-tea','friend-clara','staff-beatrice'}
        refs = [e['content'][:300] for e in book.entries if e['id'] in ids
                and e['scope'] in ('both',scope) and (e['min_stage'] or 0) <= stage
                and e['max_stage'] is None]
        if stage:
            bounded = {e['id'] for e in book.entries if e['max_stage'] is not None}
            pool = [e for e in book.topics(stage=stage, scope=scope) if e['id'] not in bounded]
            if pool:
                refs.append(random.Random(stamp).choice(pool)['content'])
        context = dict(当地日期=character_datetime(stamp).isoformat(), 推演类型=kind,
                       世界书=refs, 近期日记=history, 旧日记摘要=memories, 兴趣建议=topics, 习惯=trait)
        instruction = ('你为伊菈推演日常。依据给定世界书、日期、先前经历，自主决定下一步。'
                       '普通日子可以无事发生。延续或结束目标，记录具体变化。建议只是可忽略的兴趣。'
                       '较早经历摘要只写一段时间内的概况。只输出JSON，各值为简短纯文本，'
                       '字段为经历、心情、持续事件、目标、人物关系、记忆、成长、分享。经历必填；其余无变化可留空。'
                       '成长只写逐渐形成的小习惯，不能改写身份或世界设定。分享只在有值得主动联系的事时写一句第一人称消息。'
                       + ('只写可对全群公开的普通日常。' if not stage else '这次只供私聊。'))
        req = ModelRequest(messages=[{'role':'system','content':instruction},
                                     {'role':'user','content':json.dumps(context,ensure_ascii=False)}],
                           model=model, temperature=0.7, max_tokens=550, cancel_event=self.stop_event)
        tokens = 0
        body = None
        try:
            result = self.r.gateway.chat(req, kind='scene', session_key='yila-life')
            tokens = result.input_tokens + result.output_tokens
            status = '完成' if result.ok else str(result.error_code or '接口失败')[:50]
            if result.ok:
                data = json.loads(re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', result.text.strip()))
                body = {k:data[k].strip()[:220] for k in FIELDS if isinstance(data.get(k),str) and data[k].strip()}
                if not body.get('经历') or any(audit_reply(v) for v in body.values()):
                    raise ValueError('empty event')
        except (ValueError, AttributeError, TypeError):
            status, body = '模型格式无效', None
        except Exception:
            status = '请求异常'
            log.exception('生活模型调用失败')
        with self.db() as db:
            if self.get(db, 'paused') == '1' or self.stop_event.is_set():
                body, status = None, '已停止'
            if db.execute("UPDATE calls SET status=?,tokens=? WHERE t=? AND status='请求中'",
                          (status,tokens,stamp)).rowcount != 1:
                return
            self.finish(db, stamp, remaining)
            if not body:
                return
            db.execute('INSERT INTO journal VALUES(?,?,?,?)',(stamp,stage,kind,json.dumps(body,ensure_ascii=False)))
            for field in ('持续事件','目标','人物关系','心情'):
                if body.get(field):
                    db.execute('INSERT OR REPLACE INTO ongoing VALUES(?,?,?,?)',(stage,field,body[field],stamp))
            latest = int(self.get(db, 'last_growth', '0'))
            if not stage and body.get('成长') and stamp-latest >= 7*DAY:
                db.execute('INSERT INTO traits VALUES(?,?)',(stamp,body['成长']))
                self.put(db, 'last_growth', stamp)
                db.execute('DELETE FROM traits WHERE t NOT IN (SELECT t FROM traits ORDER BY t DESC LIMIT 4)')
            old = db.execute('SELECT * FROM journal WHERE t<? ORDER BY t', (stamp-30*DAY,)).fetchall()
            for row in old:
                item = json.loads(row['body'])
                day = row['t']//DAY
                prev = db.execute('SELECT summary FROM memories WHERE day=? AND stage=?',(day,row['stage'])).fetchone()
                summary = ((prev[0]+'；') if prev else '') + (item.get('记忆') or item['经历'])
                db.execute('INSERT OR REPLACE INTO memories VALUES(?,?,?)',(day,row['stage'],summary[-400:]))
                db.execute('DELETE FROM journal WHERE t=?',(row['t'],))
        if not stage and kind == '日常' and body.get('分享'):
            self.share(now, body['分享'])

    def share(self, now, text):
        # 仅分发公开经历。先占用发送名额，重启或传输结果不明都不重发。
        planner = PrivateActivePlanner(self.r.store, self.r.config)
        if (not self.r.config.get('private_enabled') or planner._in_quiet(now)
                or self.r.sleep.phase() == 'asleep'):
            return
        with self.lock, self.db() as db:
            if self.get(db, 'paused') == '1' or self.stop_event.is_set():
                return
            used = db.execute('SELECT count(*) FROM deliveries WHERE t>=?',(now//DAY*DAY,)).fetchone()[0]
            if used >= 3:
                return
            rows = db.execute('SELECT * FROM contacts WHERE enabled=1 AND last<=? ORDER BY last,uid', (now-DAY,))
            row = next((item for item in rows if self.contact_available(item['bot'])), None)
            if not row:
                return
            event = self.r.make_proactive_event(row['bot'].split(':')[0])
            if event is None:
                return
            db.execute('UPDATE contacts SET last=? WHERE uid=?',(now,row['uid']))
            db.execute("INSERT INTO deliveries VALUES(?,?,'待发送')",(now,row['uid']))
        with self.lock:
            with self.db() as db:
                enabled = db.execute('SELECT enabled FROM contacts WHERE uid=?',(row['uid'],)).fetchone()
                allowed = enabled and enabled[0] and self.get(db,'paused') != '1' and not self.stop_event.is_set()
            status = '已取消'
            if allowed and self.contact_available(row['bot']):
                try:
                    response = event.send('private', row['uid'], escape_message_text(text))
                    failed = response is False or (isinstance(response, dict) and (
                        response.get('active') is False or response.get('status') == 'failed'
                        or response.get('retcode', 0) != 0))
                    status = '失败' if failed else '已提交'
                except Exception:
                    status = '结果未知'
            with self.db() as db:
                db.execute('UPDATE deliveries SET status=? WHERE uid=? AND t=?',(status,row['uid'],now))

    def contact_available(self, session):
        return (not self.r.is_resting(session)
                and self.r.store.get_setting('private_companion:quiet:'+session) != '1'
                and self.r.store.get_setting(KEY_CONSENT+session) != '0')

    def topics(self, stage):
        if not self.worker:
            return []
        with self.db() as db:
            return [dict(id='life-'+str(t),content=b['经历']) for t,b in self.history(db,stage,3)]

    def visible(self, msg):
        if not self.worker:
            return ''
        stage = 0 if msg.is_group else self.r.relationship.stage_for(msg) or 0
        with self.db() as db:
            rows = self.history(db, stage, 3)
            trait = db.execute('SELECT value FROM traits ORDER BY t DESC LIMIT 1').fetchone()
        lines = [character_datetime(t).strftime('%Y-%m-%d %H:%M')+' '+b['经历'] for t,b in rows]
        if trait:
            lines.append('近来的习惯：'+trait[0])
        return '\n'.join(lines)

    def observe_group(self, msg):
        if (not self.worker or not msg.is_group or getattr(msg, 'sender_is_bot', False)
                or getattr(msg, 'memory_space_id', '') != 'chat'):
            return
        topic = next((t for t in INTERESTS if t in msg.text), None)
        if topic:
            # 只保留话题分类；推演不会拿到发言原文、群号或姓名。
            with self.db() as db:
                db.execute('INSERT OR REPLACE INTO interests VALUES(?,?,?)',
                           (msg.sender_id,topic,int(time.time())//DAY))

    def command(self, msg, arg):
        if arg in ('', '近况'):
            return self.visible(msg) or '还没有写下第一条生活记录。'
        if arg.startswith('建议'):
            topic = arg[2:].strip()
            if topic not in INTERESTS:
                return '可以建议我试试：'+'、'.join(INTERESTS)
            with self.db() as db:
                db.execute('INSERT OR REPLACE INTO interests VALUES(?,?,?)',(msg.sender_id,topic,int(time.time())//DAY))
            return '我记下啦，之后想做什么我自己挑。'
        if arg in ('允许联系','取消联系'):
            if msg.is_group or msg.sender_is_bot or msg.sender_id != msg.session.target_id:
                return '请到私聊里告诉我你的联系偏好。'
            with self.lock, self.db() as db:
                db.execute('INSERT INTO contacts(uid,bot,enabled) VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET '
                           'enabled=excluded.enabled,bot=excluded.bot',
                           (msg.sender_id,msg.session.as_text(),int(arg=='允许联系')))
            return '已更新你的生活分享偏好。'
        if msg.is_group or not self.r.permissions.is_owner(msg):
            return '发「伊菈生活」看近况，或发「伊菈生活建议」选一个兴趣。生活管理请主人在私聊里使用。'
        with self.db() as db:
            if arg in ('暂停','恢复','推演'):
                self.put(db, 'manual' if arg=='推演' else 'paused', int(arg!='恢复'))
                return {'暂停':'生活推演已暂停。','恢复':'生活推演已恢复。','推演':'已登记，下次巡检在预算内处理。'}[arg]
            if arg.startswith('时段 '):
                parts = arg.split()[1:]
                if not 3 <= len(parts) <= 5 or not all(v.isdigit() and 0<=int(v)<24 for v in parts) or len(set(map(int,parts)))!=len(parts):
                    return '请给出 3 至 5 个不同的 UTC 整点，例如「伊菈生活时段 8 12 17 22」。'
                self.put(db,'hours',json.dumps(sorted(map(int,parts))))
                return '已保存推演时间。'
            if arg.startswith('预算 ') and arg[3:].isdigit() and 0 <= int(arg[3:]) <= 20:
                self.put(db,'budget',int(arg[3:]))
                return '已保存每日模型请求上限。'
            if arg.startswith('模型 '):
                self.put(db,'model',arg[3:].strip()[:100] if arg[3:].strip()!='默认' else '')
                return '已保存生活推演模型。'
            if arg == '回滚':
                versions = db.execute('SELECT t FROM traits ORDER BY t DESC LIMIT 2').fetchall()
                if len(versions)<2:
                    return '还没有上一版习惯记录。'
                db.execute('DELETE FROM traits WHERE t=?',(versions[0][0],))
                return '已恢复上一版习惯记录。'
            if arg.startswith('修正 '):
                parts = arg.split(maxsplit=2)
                if len(parts)!=3 or not parts[1].isdigit() or len(parts[2])>220:
                    return '格式：伊菈生活修正 记录编号 新经历（最多220字）。'
                row = db.execute('SELECT body FROM journal WHERE t=?',(parts[1],)).fetchone()
                if not row:
                    return '找不到这个记录编号。'
                body = json.loads(row[0])
                field, sep, value = parts[2].partition('=')
                if not sep:
                    field, value = '经历', parts[2]
                if field not in FIELDS or not value.strip() or audit_reply(value):
                    return '请填写有效字段和普通文本，例如「修正 编号 心情=放松」。'
                body[field] = value.strip()
                db.execute('UPDATE journal SET body=? WHERE t=?',(json.dumps(body,ensure_ascii=False),parts[1]))
                db.execute('UPDATE ongoing SET value=? WHERE t=? AND field=?',(value.strip(),parts[1],field))
                return '已修正'+field+'。'
            if arg in ('档案','记忆','日志','版本','联系记录'):
                if arg=='档案':
                    rows = [f"{t} "+' / '.join(k+'：'+v for k,v in b.items()) for t,b in self.history(db,5,10)]
                else:
                    sql = {'日志':'SELECT t,status,tokens FROM calls ORDER BY t DESC LIMIT 12',
                           '记忆':'SELECT day,stage,summary FROM memories ORDER BY day DESC LIMIT 20',
                           '版本':'SELECT t,value FROM traits ORDER BY t DESC',
                           '联系记录':'SELECT t,uid,status FROM deliveries ORDER BY t DESC LIMIT 10'}[arg]
                    rows = [' '.join(map(str,row)) for row in db.execute(sql)]
                return '\n'.join(rows) or '暂无记录。'
            return ('伊菈生活管理（主人私聊）\n时段 UTC '+self.get(db,'hours','[8,12,17,22]')+
                    '；每日预算 '+self.get(db,'budget','5')+'；'+('已暂停' if self.get(db,'paused')=='1' else '运行中')+
                    '\n在「伊菈生活」后接：档案、记忆、日志、版本、回滚、暂停、恢复、推演、修正 编号 新经历、'
                    '时段 8 12 17 22、预算 5、模型 默认、联系记录。')

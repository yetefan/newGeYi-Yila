"""Confirmation-only memory correction and owner-only emote preview."""
import re
import threading
import time

class ExtraCommands:
    def __init__(self, router):
        self.router = router
        self.pending = {}
        self.preview_at = {}
        self.lock = threading.RLock()

    def visible(self, msg, fid, old):
        rows = self.router.r.memory.visible_user_facts(msg, limit=100000)
        return any(x['id'] == fid and x['fact'] == old and str(x['user_id']) == str(msg.sender_id) for x in rows)

    def status_reason(self, msg):
        renderer = self.router.r.renderer
        if not self.router.r.config.get('emote_enabled', True):
            return '现在自动表情：关着呢。'
        session, now = msg.session.as_text(), time.time()
        if renderer._emote_allowed(session, now):
            return '现在自动表情：额度够，能发（用不用还看我心情啦）。'
        reasons = []
        gap = renderer._cfg_num('emote_min_gap_seconds', 180)
        cap = renderer._cfg_num('emote_hourly_cap', 6)
        window = renderer._cfg_num('emote_window_replies', 5)
        with renderer._lock:
            stamps = list(renderer._emote_at.get(session, []))
            recent = list(renderer._recent_replies.get(session, []))
        if stamps and now-stamps[-1] < gap:
            reasons.append('还在歇着')
        if sum(now-stamp < 3600 for stamp in stamps) >= cap:
            reasons.append('这小时的额度用满了')
        if any(recent[-window:]):
            reasons.append('刚回话时已经发过表情了')
        return '现在自动表情被拦着了：' + '、'.join(reasons or ['这会话发得太勤']) + '。'

    def handle(self, msg, text):
        # text is normalized by CommandRouter; require the original message too.
        if not str(getattr(msg, 'text', '') or '').strip().startswith(getattr(getattr(self.router.r, 'instance', None), 'prefix', '伊菈')):
            return None
        key = self.router._memory_page_key(msg)
        r = self.router.r
        if text.startswith('修正记忆') or text in ('确认修正', '取消修正'):
            with self.lock:
                if text == '取消修正':
                    self.pending.pop(key, None)
                    return '好，这次不改了哦。'
                if text == '确认修正':
                    item = self.pending.pop(key, None)
                    if not item or time.time()-item[0] > 300:
                        return '没有等着确认的，或者已经过了 5 分钟啦。你再看一眼记忆，重新跟我说要改哪条嘛。'
                    _, snapshot, new = item
                    status = r.memory.confirm_user_fact_correction(msg, snapshot, new)
                    if status != 'ok':
                        return '那条记忆变了、或者没了、或者这儿看不到啦，这次我没改。你再看看记忆嘛。'
                    self.router._memory_pages.pop(key, None)
                    return '✅ 好，改过来啦：' + new
                match = re.fullmatch(r'修正记忆\s+(\d+)\s+([\s\S]+)', text)
                if not match:
                    return '格式是「伊菈修正记忆 编号 新内容」哦。只能改记忆页上带编号的那些，印象和总结改不了的。'
                page = self.router._memory_page(msg)
                n, new = int(match[1]), match[2].strip()
                if not page or not 1 <= n <= len(page):
                    return '这编号对不上或者过期啦，先发「伊菈记忆」看看嘛。印象和总结是没法按编号改的哦。'
                if not new or len(new) > 500 or '[' in new or '【' in new:
                    return '新的内容写 1 到 500 字的普通文本就好，别夹控制标记哦。'
                fid, old = page[n-1]
                snapshot = r.memory.snapshot_user_fact_correction(msg, fid)
                if not snapshot or not self.visible(msg, fid, old):
                    return '我只能改这儿看得到、而且是你自己那些记忆哦，你再看一眼嘛。'
                now = time.time()
                self.pending = {k:v for k,v in self.pending.items() if now-v[0] <= 300}
                self.pending[key] = (now, snapshot, new)
                return f'等你点头我才改哦（现在还没动）：\n原来是：{old}\n想改成：{new}\n5 分钟内发「伊菈确认修正」或者「伊菈取消修正」跟我说一声嘛。'
        if text == '表情列表' or text.startswith('预览表情'):
            if not r.permissions.is_master(msg):
                return '这个呀，只有我家主人和骰主能动哦～'
            if text == '表情列表':
                available = {n for n,_ in r.renderer.available_emotes()}
                lines = ['--- 我的表情都在这儿 ---']
                lines += [f'{name}：{entry.get("desc", "")}'+('（缺图）' if name not in available else '') for name,entry in r.renderer.emote_table.items()]
                return '\n'.join(lines + ['预览：伊菈预览表情 名称', self.router._cmd_emote_status(msg)])
            name = text[len('预览表情'):].strip()
            if name not in r.renderer.emote_table:
                return '没这个表情名呀，先发「伊菈表情列表」看看嘛。'
            path = r.renderer._find_emote(name)
            if path is None:
                return '这张的图丢了呢，暂时给你看不了。'
            with self.lock:
                session = msg.session.as_text()
                if time.time()-self.preview_at.get(session, 0) < 15:
                    return '哎呀太急啦，等 15 秒再看嘛。'
                self.preview_at[session] = time.time()
            from ..presentation.renderer import SEND_IMAGE, escape_message_text
            return SEND_IMAGE % escape_message_text('file:///' + path.resolve().as_posix(), parameter=True)
        return None

"""Conversation-local quote lookup and bounded, in-memory reply diagnostics."""
from collections import OrderedDict
from dataclasses import replace
from ..presentation.renderer import op_codes_to_plain
import re
import threading
import time

_REPLY = re.compile(r'\[(?:OP|CQ):reply,([^\]]{1,512})\]', re.I)


class MessageActivity:
    def __init__(self):
        self.lock = threading.Lock()
        self.quotes = OrderedDict()
        self.rows = OrderedDict()

    @staticmethod
    def _key(msg, mid):
        return (msg.session.as_text(), msg.memory_space_id, msg.space_generation, str(mid))

    def remember(self, msg, mid, speaker, text):
        if not mid or not text:
            return
        with self.lock:
            key = self._key(msg, mid)
            self.quotes[key] = f'{str(speaker)[:64]}：{str(text)[:1000]}'
            self.quotes.move_to_end(key)
            if len(self.quotes) > 2048:
                self.quotes.popitem(last=False)

    def resolve(self, msg, store):
        match = _REPLY.search(msg.raw_text)
        if match:
            params = dict(part.split('=', 1) for part in match[1].split(',') if '=' in part)
            mid = params.get('id', '')
            with self.lock:
                quote = self.quotes.get(self._key(msg, mid))
            if mid and not quote:
                for row in reversed(store.recent_turns(msg.session.as_text(), limit=100)):
                    meta = row.get('metadata') or {}
                    if (mid in (meta.get('platform_id'), meta.get('message_id')) and meta.get('space_id') == msg.memory_space_id
                            and meta.get('space_generation') == msg.space_generation):
                        speaker = row.get('sender_name') if row['role'] == 'user' else '伊菈'
                        quote = f'{speaker or "用户"}：{row["content"][:1000]}'
                        break
            msg = replace(msg, quote_context=quote or '引用的原文不可用，请勿猜测内容。')
        self.remember(msg, msg.message_id, msg.sender_name, msg.text)
        return msg

    def adapter_quote(self, msg, store):
        """Adapters sometimes omit sent IDs. Match their lookup against this space's history."""
        if not msg.quote_context.startswith('引用的原文不可用'):
            return msg
        match = _REPLY.search(msg.raw_text)
        lookup = getattr(msg.event, 'get_msg', None)
        if not match or not callable(lookup):
            return msg
        mid = dict(p.split('=', 1) for p in match[1].split(',') if '=' in p).get('id')
        if not mid:
            return msg
        try:
            result = lookup(message_id=mid)
            if not isinstance(result, dict) or result.get('active') is False:
                return msg
            data = result.get('data') or {}
            if str(data.get('message_id', mid)) != mid:
                return msg
            if msg.is_group and data.get('group_id') and str(data['group_id']) != msg.session.target_id:
                return msg
            body = data.get('message') or data.get('raw_message')
            if not isinstance(body, str) and hasattr(body, 'get'):
                body = body.get('olivos_string')
            if not isinstance(body, str):
                return msg
            text = op_codes_to_plain(body)
            sender = str((data.get('sender') or {}).get('user_id') or data.get('user_id') or '')
            bot_id = str((getattr(msg.event, 'base_info', {}) or {}).get('self_id') or
                         getattr(getattr(msg.event, 'bot_info', None), 'id', ''))
            for row in reversed(store.recent_turns(msg.session.as_text(), limit=100)):
                meta = row.get('metadata') or {}
                if (meta.get('space_id') != msg.memory_space_id or meta.get('space_generation') != msg.space_generation
                        or not sender or row['content'] != text):
                    continue
                expected = bot_id if row['role'] == 'assistant' else str(row['sender_id'])
                if sender == expected:
                    name = '伊菈' if row['role'] == 'assistant' else row['sender_name']
                    self.remember(msg, mid, name, text)
                    return replace(msg, quote_context=f'{name}：{text[:1000]}')
        except Exception:
            # A quote lookup is optional; the normal reply must still run.
            pass
        return msg

    def clear(self, session):
        with self.lock:
            for cache in (self.quotes, self.rows):
                for key in [k for k in cache if k[0] == session]:
                    del cache[key]

    def record(self, msg, reason):
        with self.lock:
            for original in getattr(msg, 'coalesced_messages', ()) or (msg,):
                key = (original.session.as_text(), original.arrival_seq, original.message_id)
                row = self.rows.get(key)
                if row is None:
                    row = {'key': str(original.arrival_seq) + ':' + str(original.message_id),
                           'id': str(original.message_id), 'scope': '群' if original.is_group else '私聊',
                           'target': original.session.target_id, 'sender': original.sender_name[:48],
                           'time': time.strftime('%H:%M:%S'),
                           'steps': []}
                    self.rows[key] = row
                if not row['steps'] or row['steps'][-1] != reason:
                    row['steps'] = (row['steps'] + [reason])[-10:]
                if len(self.rows) > 200:
                    self.rows.popitem(last=False)

    def snapshot(self):
        with self.lock:
            return [dict(row, steps=list(row['steps'])) for row in reversed(self.rows.values())]


def note(runtime, msg, reason):
    activity = getattr(runtime, 'message_activity', None)
    if isinstance(activity, MessageActivity):
        activity.record(msg, reason)

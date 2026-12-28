"""One OlivOS process and one state directory per connected account."""
from dataclasses import dataclass
import json
import re

BUSINESS = frozenset(('press', 'cards', 'daily', 'shrimp', 'life', 'comics'))


@dataclass(frozen=True)
class Instance:
    key: str = 'yila'
    account: str = ''
    prefix: str = '伊菈'
    peers: tuple = ()
    features: frozenset = BUSINESS

    @classmethod
    def load(cls, root):
        path = root / 'instance.json'
        if not path.exists():
            return cls()
        data = json.loads(path.read_text('utf-8-sig'))
        key, account, prefix = data['id'], str(data['account']), data['prefix'].strip()
        features = frozenset(data.get('features', BUSINESS if key == 'yila' else ()))
        peers = tuple((str(k), str(v).strip()) for k, v in data.get('peers', {}).items())
        if (not re.fullmatch('[a-z0-9_-]{1,48}', key) or not account.isdecimal()
                or not prefix or not features <= BUSINESS or any(
                    not uid.isdecimal() or uid == account or not name or name.startswith(prefix)
                    or prefix.startswith(name) for uid, name in peers)):
            raise ValueError('实例身份、指令前缀或功能配置冲突')
        return cls(key, account, prefix, peers, features)

    def valid_host(self, proc):
        bots = (getattr(proc, 'Proc_data', {}) or {}).get('bot_info_dict') or {}
        if not bots:
            return not self.account
        return len(bots) == 1 and (not self.account or
            str(getattr(next(iter(bots.values())), 'id', '')) == self.account)

    def accepts(self, event, raw, mentions):
        bot = getattr(event, 'bot_info', None)
        current = str(getattr(bot, 'id', '') or '')
        base = str((getattr(event, 'base_info', {}) or {}).get('self_id') or '')
        if self.account and (self.account not in (base, current)
                             or any(x and x != self.account for x in (base, current))):
            return False
        sender = str(getattr(event.data, 'user_id', ''))
        return not any(uid == sender or uid in mentions or raw.lstrip().startswith(name)
                       for uid, name in self.peers)

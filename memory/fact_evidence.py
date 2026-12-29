"""自动事实的发言归属、改口与替代校验。原话只在本轮事务使用。"""
from __future__ import annotations

import re
from collections import defaultdict

from ..storage.database import normalize_fact

_CHANGE = re.compile(
    r'不再|再也不|改(?:成|为|到|名|叫|喝|吃|用|学|练|行|去|主意|喜欢)|换(?:了|成|到|工作|用|喝|吃)|'
    r'搬到|搬去|调到|转到|转学|变成|升到|降到|戒了|辞职|毕业|上岸|现在|以前.+(?:但|如今)|其实|纠正|说错')
_NEGATIVE = re.compile(r'不(?:再|是|爱|喜|会|想|吃|喝|能|用|去|养|在|要|对|喜欢)|没(?:有|养|吃|喝|去)|讨厌|戒掉|戒了|拒绝')
_THIRD_PARTY = re.compile(r'我(?:的)?(?:朋友|家人|爸爸|妈妈|同事|同学|同桌|室友|队友|对象|哥|弟|姐|妹)|'
                          r'^(?:朋友|同事|同学|室友|他|她|别人|他们|她们|你|据说|听说)')
_AMOUNT = re.compile(r'[0-9]+(?:\.[0-9]+)?|[零〇一二两三四五六七八九十百千万]+(?=[点只个岁年时号月天次本])')
_FILLER = re.compile(r'最喜欢|喜欢|很爱|爱好|热爱|平时|现在|曾经|以前|目前|非常|比较|已经|每天|有一|自己|本人|用户|群友|经常|通常|是个|我是|正在|[我的了呀啊呢]')
_SPLIT = re.compile(r'[，,。！？!？?；;\n]|但是|不过|而是|改成|改为|换成|改喝|改吃|改叫|改用')


_SENTENCE = re.compile(r'[。！？!?\n]+')


def _terms(text: str) -> set[str]:
    return set(_FILLER.sub('', normalize_fact(text)))


def _has_change(old: str, new: str) -> bool:
    if normalize_fact(old) == normalize_fact(new):
        return False
    if bool(_NEGATIVE.search(old)) != bool(_NEGATIVE.search(new)):
        return True
    if _AMOUNT.findall(new) and _AMOUNT.findall(old) != _AMOUNT.findall(new):
        return True
    return bool(_terms(new) - _terms(old))


def _supports(fact: str, quote: str) -> bool:
    """核对内容词与肯否。逐分句比对，避免把前半句的否定套在改口后的新值。"""
    if _THIRD_PARTY.search(quote.strip()):
        return False
    parts = [part.strip() for part in _SPLIT.split(quote) if part.strip()]
    change = _CHANGE.search(quote)
    if change and len(parts) > 1:
        # 允许改口后的结果跨短分句，例如「现在考研上岸，正在读研一」。
        tail = re.split(r'现在|如今|改成|改为|换成|改喝|改吃|改叫|改用|而是|但是|不过', quote)[-1]
        parts = [tail] if tail != quote else parts[-1:]
    needed = _terms(fact)
    for part in parts:
        if _THIRD_PARTY.search(part) or bool(_NEGATIVE.search(fact)) != bool(_NEGATIVE.search(part)):
            continue
        if not set(_AMOUNT.findall(fact)).issubset(_AMOUNT.findall(part)):
            continue
        if normalize_fact(fact) in normalize_fact(part):
            return True
        if needed and len(needed & _terms(part)) / len(needed) >= 0.6:
            return True
    return False


class FactEvidence:
    def __init__(self, rows):
        self.by_id = {}
        self.by_sender = defaultdict(list)
        for row in rows or ():
            meta = row.get('metadata') or {}
            if (row.get('role') != 'user' or row.get('fragment') or not isinstance(meta, dict)
                    or meta.get('fragment') or meta.get('space_id', 'chat') != 'chat'):
                continue
            uid = str(row.get('sender_id') or '').strip()
            if not uid or str(meta.get('sender_id', uid)) != uid:
                continue
            content = str(row.get('content') or '')
            if meta:  # 旧版纯文本行没有向模型展示 record_id。
                self.by_id[row['id']] = (uid, content)
            self.by_sender[uid].append(content)

    def verify(self, item, uid, fact):
        """返回有效引文，空串表示兼容无引文的旧格式，None 表示拒绝。"""
        if 'source_record_id' not in item and 'quote' not in item:
            if uid not in self.by_sender:
                return None
            # 旧模型没有来源字段时，多人批次至少要能在本人原话中唯一定位事实。
            key = normalize_fact(fact)
            if len(self.by_sender) == 1:
                # 旧格式允许归纳，但原话明确否定或在说别人时不能省掉主语和否定词。
                literal = [sentence for line in self.by_sender[uid] for sentence in _SENTENCE.split(line)
                           if key and key in normalize_fact(sentence)]
                if literal and not any(_supports(fact, sentence) for sentence in literal):
                    return None
                return ''
            owners = {sender for sender, lines in self.by_sender.items()
                      if any(key in normalize_fact(line) and _supports(fact, line) for line in lines)}
            return '' if key and owners == {uid} else None
        rid, quote = item.get('source_record_id'), item.get('quote')
        if type(rid) is not int or rid <= 0 or not isinstance(quote, str) or not quote.strip():
            return None
        sender, line = self.by_id.get(rid, (None, ''))
        quote = quote.strip()
        if sender != uid or quote not in line:
            return None
        # 摘录与所在原句必须同时支持事实。引文可以包含句末标点或横跨多句，
        # 但不能用别的句子的改口词使旧事实失效。
        sentences = _SENTENCE.split(line)
        for part in _SENTENCE.split(quote):
            if part and _supports(fact, part) and any(
                    part in sentence and _supports(fact, sentence) for sentence in sentences):
                return part
        return None


def changed_value(old, fact, quote):
    """相似事实中，数字、肯否和具体值改变时不可直接按重复吞掉。"""
    return _has_change(old, fact) and (bool(quote) or bool(_CHANGE.search(fact))
                                       or _AMOUNT.findall(old) != _AMOUNT.findall(fact)
                                       or bool(_NEGATIVE.search(old)) != bool(_NEGATIVE.search(fact)))


def can_replace(old, fact, quote):
    if not quote or not _has_change(old, fact):
        return False
    if not _CHANGE.search(quote):
        # 「我不喜欢咖啡」也能纠正「喜欢咖啡」，不必刻意再说一遍「改了」。
        if not (_NEGATIVE.search(quote) and _NEGATIVE.search(fact) and not _NEGATIVE.search(old)):
            return False
        return bool(_terms(old)) and _terms(old) <= _terms(fact)
    # 明确提及原值，或两条有同一个具体主题。不靠「喜欢」「现在」等泛词跨主题失效。
    prior = _terms(old)
    if prior and prior <= set(normalize_fact(quote)):
        return True
    shared = prior & _terms(fact)
    if shared and re.search(r'改喜欢|改成喜欢', quote) and '喜欢' in old and '喜欢' in fact:
        # 相同的短偏好表达显式换值，至少还要有共同的内容词。
        return bool(shared & set(normalize_fact(quote)))
    return len(shared) >= 2 and shared <= set(normalize_fact(quote))

"""在现有记忆候选中按话题排序。仅在短追问时补查同一人的上一问。"""
from __future__ import annotations

import math
import re
from collections import Counter

from .worldbook import BM25_B, BM25_K1, tokenize

_CONTINUE = re.compile(r'然后呢|后来呢|接下来呢|还有吗|再后来|那个呢|它呢|刚才|刚刚|上面说|接着说|这件事|那件事')
_QUESTION = re.compile(r'[?？]|[嘛呢吗么][。！!]*$|怎么|谁|哪|什么|多少|几点|几号|能否|要不要')
_ONLY_CUE = re.compile(r'^(?:那|然后|后来|还有|那个|这个|接下来|再|刚才|刚刚|它|呢|吗|呀|啊|[，。？！!?~\s])+$')


def previous_question(store, msg, now):
    text = (msg.text or '').strip()
    if len(text) > 40 or not _CONTINUE.search(text):
        return '', 0.0
    session = msg.session.as_text()
    uid = str(msg.sender_id or '')
    if not uid:
        return '', 0.0
    generation = getattr(msg, 'space_generation', 0)
    before = int(getattr(msg, 'memory_record_id', 0) or 0)
    cutoff = float(getattr(msg, 'received_at', 0) or now)
    if msg.is_group:
        rows = store.buffer_fetch(session, after_id=store.forget_watermark(session, uid),
                                  limit=100, newest=True, before_id=before)
    else:
        before = int(getattr(msg, 'history_start_seq', 0) or 0)
        rows = store.recent_turns(session, limit=40, before_seq=before)
    interruptions = 0
    for row in reversed(rows):
        if row.get('role') != 'user':
            continue
        meta = row.get('metadata') or {}
        if meta.get('space_id', 'chat') != 'chat' or meta.get('space_generation', 0) != generation:
            continue
        stamp = float(row.get('created_at') or 0)
        if stamp > cutoff:
            continue
        sender = str(row.get('sender_id') or '')
        if sender != uid and (msg.is_group or sender):
            interruptions += 1
            continue
        prior = (row.get('content') or '').strip()
        if not prior or _ONLY_CUE.fullmatch(prior) or (not before and prior == text):
            continue
        age = cutoff - stamp
        if not _QUESTION.search(prior) or age > 7200:
            break
        # 本轮原话权重最高。中间插话越多、隔得越久，上一问占比越低。
        weight = 0.9 / ((1 + age / 1800) * (1 + interruptions * 0.4))
        return prior[:300], weight
    return '', 0.0


def topic_scores(rows, query, previous, weight):
    """复用世界书的中文切词与 BM25 参数，分数归一化后仅占原相关度预算的一部分。"""
    terms = {term: weight for term in tokenize(previous) if weight}
    terms.update(dict.fromkeys(tokenize(query), 1.0))
    if not terms:
        return [0.0] * len(rows)
    documents, frequency = [], Counter()
    for row in rows:
        text = row.get('fact') or row.get('content') or ''
        words = tokenize(text + ' ' + (row.get('keywords') or ''))
        hits = Counter(w for w in words if w in terms)
        frequency.update(hits.keys())
        documents.append((len(words), hits))
    mean = sum(size for size, _ in documents) / max(1, len(rows)) or 1
    idf = {term: math.log((len(rows) + 1) / (count + 0.5)) * terms[term]
           for term, count in frequency.items()}
    scores = []
    for size, hits in documents:
        norm = BM25_K1 * (1 - BM25_B + BM25_B * size / mean)
        scores.append(sum(idf[t] * count / (norm + count) for t, count in hits.items()))
    # 只有上一问命中时仍保留时间和插话造成的衰减。
    scale = max(scores, default=0.0)
    if scale and not any(terms[t] == 1 for t in frequency):
        scale /= weight
    return [s / scale for s in scores] if scale else scores

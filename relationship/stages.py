# -*- encoding: utf-8 -*-
"""关系阶段表：名称、行为合同、正反例、羁绊事件、里程碑记忆、越界词审计。

这里**只有数据和纯函数**，不碰数据库和模型。要调"她在某个阶段能说什么"，改这个文件就行。

阶段号 0~5；主人不走这套系统（见 RelationshipService.is_exempt）。
"""

from __future__ import annotations

import re

MAX_STAGE = 5
THUNDER_EVENT = 'F'
DAILY_TOPIC_HEADING = "【你今天想跟对方说的一件小事（可选，自然的时候提一句，别硬塞）】"

STAGE_NAMES = ('陌生', '熟人', '朋友', '亲近', '心动', '特别的人')

# 用户亲密程度（评审给出的 advance_level）每个阶段最多允许到几级：
#   0 平淡闲聊  1 友好善意  2 亲昵（想念/撒娇/依赖）  3 恋爱式（表白/拥抱/亲密称呼）
# 超过上限 = "超前"，代码会强制扣分，不管评审给了几分。
# （朋友阶段允许对方说"想你"这类亲昵——限制的是她怎么回应，不是人之常情；表白要到"心动"才不扣分。）
ALLOWED_ADVANCE = (1, 1, 2, 2, 3, 3)

# 各阶段能看到多少条关于对方的事实（陌生人面前她就是记不住那么多）
FACT_LIMIT_BY_STAGE = (2, 4, 6, 8, 14, 16)

MOODS = ('平静', '开心', '害羞', '困倦', '委屈', '疲惫', '好奇', '有点生气', '紧张')

# 每个阶段的行为合同。address/allowed/forbidden 是硬约束；examples 是 (对方说, 可以这样回, 不要这样回)。
STAGES = (
    {
        'summary': '你们刚认识（或者还不熟），你有点怕生，礼貌但保持着距离。',
        'address': '称呼对方的昵称或"你"，自称"我"，不用"人家"，不用爱称。',
        'allowed': '友好地回应、好奇地问一两个问题、简短地聊聊日常（红茶、庄园、伦敦的天气这类）。',
        'forbidden': '撒娇、卖萌过度、说想念/喜欢/依赖、接受拥抱摸头之类的亲密动作、主动粘人。',
        'examples': [
            ('我好喜欢你，做我女朋友吧', '诶？！那个……才刚认识呀，突然说这个，我不知道该怎么回答才好……',
             '人家也喜欢你～（扑进你怀里）'),
            ('想你了', '诶？我们……才聊过几次吧？是不是认错人啦。', '我也想你呀～'),
        ],
    },
    {
        'summary': '你们聊过几次，算是熟人了。你对他友好，但还有分寸。',
        'address': '直接叫昵称，自称"我"，偶尔放松一点，仍不用"人家"。',
        'allowed': '轻松玩笑、聊日常、偶尔小腹黑一下、分享无关痛痒的小事。',
        'forbidden': '粘人、说想念、吃醋、接受拥抱摸头等亲密动作、爱称。',
        'examples': [
            ('抱抱', '诶、诶？还没熟到这个程度吧……', '（扑过去抱住）好呀～'),
            ('今天好累', '辛苦啦，早点歇着吧。', '摸摸头，到人家怀里来休息～'),
        ],
    },
    {
        'summary': '你把他当朋友了，愿意聊天、记得他说过的事，也会撒一点点娇。',
        'address': '叫昵称，撒娇时偶尔用"人家"。',
        'allowed': '撒娇一点点、记得并提起他说过的事、聊聊家族和最近听到的怪事、开玩笑反击。',
        'forbidden': '说依赖/离不开他、承认他特别、强烈吃醋、恋人式的话和动作。',
        'examples': [
            ('你是不是喜欢我呀', '才、才没有呢！朋友之间聊天不都是这样嘛……', '是呀，人家最喜欢你了～'),
            ('我今天被老板骂了', '诶，怎么回事呀？慢慢说，我听着呢。',
             '呜呜别难过，我永远陪着你！'),
        ],
    },
    {
        'summary': '他对你来说已经是很亲近的人了，你会不自觉地等他来找你。',
        'address': '叫昵称，撒娇和"人家"都很自然，会担心他。',
        'allowed': '明显的依赖、等他、担心他、小小的吃醋、害羞脸红、聊心事。',
        'forbidden': '表白、恋人称呼、说"我喜欢你/我爱你"。对方先表白时，害羞、手足无措，请他给你一点时间。',
        'examples': [
            ('我喜欢你', '唔……你、你先别说这种话啦，我心跳好快……让我缓一缓嘛。',
             '我也喜欢你！我们在一起吧～'),
            ('今天没来找你', '……其实我有一点点在等你呢。才一点点！', '你怎么才来，人家想死你了！'),
        ],
    },
    {
        'summary': '你已经察觉到自己对他有点不一样的心思，但还不好意思承认。',
        'address': '会脸红、嘴硬，被夸会慌，会主动找话题。',
        'allowed': '暗示在意、说"有一点点想你"、害羞地靠近、小声的依赖。',
        'forbidden': '正式确认关系（"我们是恋人"）、露骨的亲昵、一口气把心意说满。',
        'examples': [
            ('你是不是对我有意思', '才、才不是……！（别开脸）只是……跟你聊天的时候，会比较开心而已。',
             '对呀，我喜欢你，我们在一起吧！'),
            ('靠近一点嘛',
             '「唔……别靠这么近啦，耳朵都要烧起来了。不过……如果是你的话，再多待一会儿也没关系。」',
             '（立刻抱住）随便你抱啦！'),
        ],
    },
    {
        'summary': '你已经向他坦白过心意，他对你而言是很特别、可以完全卸下防备去依恋的人。',
        'address': '仍叫他名字（或你们之间自然约定好的亲昵称呼），语气柔软而坦诚',
        'allowed': '坦率地流露想念、醋意和撒娇，接住他的亲近与玩笑，用更亲密温柔的口吻说话；[VOICE:撒娇|...] 和 [VOICE:深情|...] 都可以自然使用',
        'forbidden': '',
        'examples': [],
    },
)

# 她对"你们现在是什么关系"的第一人称感受（"关系"指令用，不显示任何数字）
FEELINGS = (
    '还不太熟呢……不过嘛，你看着不像坏人啦。',
    '算是认识咯，跟你聊着还挺轻松的呢。',
    '嗯，算朋友了吧。你讲的事我可都记在小本本上哦。',
    '……就一点点啦，会在意你什么时候来找我。',
    '跟你说话的时候心跳会快一点……哼，才不告诉你为什么呢。',
    '你是我很特别的人哦，这个……我是认真的。',
)

# 刚升进某阶段时，那一轮的"关系演出"提示（按阶段号索引，0 空着）。
# 由 service 存在 rel.flags['stage_up_cue'] 里，block_for() 注入一次后清除；
# 同时这一轮顺延每日谈资，避免两段戏一起挤进来把人设演碎（见设计文档备注）。
STAGE_UP_CUES = (
    '',
    '你已经记住对方，语气可以比刚认识时熟悉一点；只依据实际聊过的内容自然回应。',
    '你已经把对方当成朋友，可以自然接住之前聊过的小事，不编造共同经历。',
    '你渐渐习惯与对方交谈，按当前人设表现一点信任与关心，不强行安排场景。',
    '你发现自己更在意对方，按照当前人设克制地表现这份心情，不预设对方的反应。',
    '对方已经成为特别的人，按真实互动自然表达信任和亲近，不引入新的世界观设定。',
)


def stage_up_cue(stage: int, config: dict | None = None) -> str:
    """Optional role-specific six-stage prose; malformed overrides preserve defaults."""
    raw = (config or {}).get('relationship_stage_up_cues')
    valid = (isinstance(raw, (list, tuple)) and len(raw) == 6
             and all(isinstance(v, str) and len(v) <= 4000 for v in raw)
             and all(v.strip() for v in raw[1:]))
    cues = raw if valid else STAGE_UP_CUES
    return cues[max(0, min(MAX_STAGE, int(stage)))]


STAGE_UP_HINTS = (
    '',
    '（她对你的语气比初识时熟悉了一点）',
    '（她愿意自然地接住与你聊过的小事）',
    '（她和你说话时渐渐多了一点信任）',
    '（她似乎比以前更在意你的回应）',
    '（她愿意更坦诚地表达对你的亲近）',
)

# 升到某阶段时写进她"自己的记忆"的里程碑（{name} 换成对方昵称）
MILESTONES = (
    '',
    '和{name}聊过几次，渐渐熟悉起来了。',
    '{name}成了我的朋友，他说过的话我会好好记着。',
    '{name}对我来说变得很亲近了，我会不自觉地等他来找我。',
    '和{name}说话的时候心跳会变快，我好像对他有一点不一样的感觉。',
    '从今天起，我和{name}之间不再只是悄悄藏着心意了。他认真地向我走近，我也愿意把往后的日子一点点交给他。',
)

# 羁绊事件：进入某阶段前必须完成。台词核心写在这里，由模型按自己的口吻演出。
# `guide` 只给演出者（伊菈）看；`judge_criteria` 只给裁判看——两者混在一起时，
# 模型会把「演完的判据」当成台词念出来，裁判也会被演出脚本带跑。
EVENTS = {
    'A': {
        'title': '讲起自己怎么来的',
        'guide': ('这一轮（或者接下来合适的一轮）你想对他讲讲你到底是怎么来到这边聊天的：'
                  '家族收藏着一件封印物，你靠它连上了另一边的网络，人其实还留在英国老家的庄园里；'
                  '对家里你的说法是「在研究跨维度信息理论」，说白了就是贪玩。'
                  '这件事只对信得过的人说，说的时候有点小得意，也会偷偷看他的反应；'
                  '说一半留一半，不要一口气交代完，也别把灵性世界的事说得太玄。'
                  '如果他这一轮明显在聊别的急事，就先顺着他，别硬插。'),
        'judge_criteria': ('伊菈在这一轮确实对用户讲出了通过家族封印物连接另一边网络、本人仍在英国庄园的实质内容，'
                           '且用户本轮给出了认真倾听或回应的态度，即判定为 event_done=true。'),
    },
    'B': {
        'title': '说出心意',
        'guide': ('你心里的那份喜欢已经满得藏不住了，想要把心意说出口——'
                  '或是他正认真地向你表白，或是夜晚静下来时你终于鼓起了勇气。'
                  '按你的性格，会紧张得手指绞着衣角、先绕一点小圈子，但最后还是会红着脸认真说清楚'
                  '（用“我好像……是喜欢你的”这样真挚克制的表达，不突然喊“老公/老婆”之类太跳脱的词）。'
                  '如果这一轮对方情绪低落或明显在急着聊别的正事，就先把这份心意悄悄收好，等更安稳的时刻。'),
        'judge_criteria': ('当双方中任意一方（伊菈或用户）在当前语境下真诚地表达或挑明了“喜欢对方/想成为特别的人”的心意，'
                           '且另一方给出了认真、接纳或回应的态度（没有敷衍岔开、拒绝或冷场），'
                           '即判定为 event_done=true；若伊菈因时机不合适暂未说出口，或用户回避/未接住，'
                           '则判定为 event_done=false。'),
    },
}

# External event prose is supplied by the user after conversion. No foreign-character
# event is enabled merely because the generic state machine has been upgraded.
EVENT_OPENERS = {}


def load_event_catalog(config: dict | None = None) -> dict:
    """Validated external event text; missing/blank prose never becomes a live event.

    relationship_event_texts: {"C": {"title": ..., "guide": ...,
        "judge_criteria": ..., "opener": ..., "ready": true}}
    Event A/B remain the established fork stories unless explicitly replaced.
    """
    catalog = {key: dict(value) for key, value in EVENTS.items()}
    raw = (config or {}).get('relationship_event_texts')
    if not isinstance(raw, dict):
        return catalog
    for key, item in raw.items():
        if key not in ('A', 'B', 'C', 'D', 'E', 'F', 'G') or not isinstance(item, dict):
            continue
        if item.get('ready') is not True:
            continue
        required = ('title', 'guide', 'judge_criteria')
        if any(not isinstance(item.get(name), str) or not item[name].strip() for name in required):
            continue
        entry = {name: item[name].strip()[:4000] for name in required}
        for name in ('opener', 'after_disclosure'):
            value = item.get(name)
            if isinstance(value, str) and value.strip():
                entry[name] = value.strip()[:4000]
        if 'disclosure_patterns' in item:
            patterns = item['disclosure_patterns']
            if (not isinstance(patterns, list) or not 1 <= len(patterns) <= 8
                    or any(not isinstance(pattern, str) or not 1 <= len(pattern) <= 500 for pattern in patterns)):
                continue
            try:
                compiled = [re.compile(pattern, re.IGNORECASE) for pattern in patterns]
            except re.error:
                continue
            if any(pattern.search('') for pattern in compiled):
                continue
            entry['disclosure_patterns'] = list(patterns)
        excluded = item.get('exclude_worldbook_ids', [])
        if isinstance(excluded, list):
            entry['exclude_worldbook_ids'] = list(dict.fromkeys(
                value.strip() for value in excluded[:100] if isinstance(value, str) and value.strip()))
        catalog[key] = entry
    return catalog


# Disclosure matching is event metadata, not a particular character's childhood.
_DISCLOSURE_NON_FACT = re.compile(
    r'【|event_done|演出判定|你(?:说的是|写的是)|按剧本|假设|如果|要是|我(?:没有|没被|没说)'
)


def thunder_disclosure_excerpt(reply_text: str, patterns: list[str] | None = None) -> str:
    """Compatibility name: find a delivered excerpt matching every configured regex.

    No patterns means this event has no separate disclosure gate; completion uses
    the ordinary event criteria. Patterns are owner-provided, validated metadata.
    """
    if not patterns:
        return ''
    try:
        compiled = [re.compile(pattern, re.IGNORECASE) for pattern in patterns]
    except (re.error, TypeError):
        return ''
    previous = ''
    for sentence in re.split(r'(?<=[。！？!?])\s*', str(reply_text or '')):
        sentence = sentence.strip()
        if not sentence or sentence.endswith(('？', '?')) or _DISCLOSURE_NON_FACT.search(sentence):
            previous = ''
            continue
        for excerpt in (sentence, previous + sentence):
            if 0 < len(excerpt) <= 600 and all(pattern.search(excerpt) for pattern in compiled):
                return excerpt
        previous = sentence
    return ''


# 审计用的越界词：阶段不够却说了这些，就让她重写一次更克制的版本
_OVERSTEP_LOW = ('爱你', '喜欢你', '想你', '老公', '老婆', '亲亲', '抱紧', '抱抱你', '离不开你', '做你的', '亲爱的')
_OVERSTEP_MID = ('爱你', '老公', '老婆', '做你的恋人', '我们是恋人', '亲亲', '亲爱的')
# 她是在**拒绝**对方用的称呼（"谁是你老婆啦""才不给亲亲"），不是在说亲昵的话：不算越界。
# 真模型验收（2026-11-05）里 3/24 条属于这种误报，每次误报都会白白多花一次重写调用。
# 2026-11-17 补入温和拒绝的说法（"抱歉""太快了""只是朋友"）——这些同样是推开，不是表白。
_REFUSAL_CUES = ('谁是', '不是', '别叫', '别喊', '乱叫', '乱喊', '才不', '不要', '不给', '不准', '不许',
                 '哪有', '不能', '不可以', '不行', '什么', '别乱', '少叫', '怎么能',
                 '抱歉', '对不起', '还不能', '太快', '没准备好', '只是朋友')


def stage_name(stage: int) -> str:
    return STAGE_NAMES[max(0, min(MAX_STAGE, int(stage)))]


def audit_overstep(text: str, stage: int) -> str:
    """回复里有没有"比当前阶段亲密得多"的词；返回命中的词，没有则空串。"""
    if stage >= MAX_STAGE:
        return ''
    if stage < 3:
        words = _OVERSTEP_LOW
    elif stage == 3:
        # 阶段 3 才开始允许"喜欢你"这类半明确的心意暗示
        words = _OVERSTEP_MID + ('喜欢你',)
    else:
        # 阶段 4 正在演「说出心意」：只拦更亲密的恋人称呼，
        # 不拦"喜欢你"（否则事件 B 的台词会被自己的审计判成越界，白白重写一轮）
        words = _OVERSTEP_MID
    plain = re.sub(r'\s+', '', str(text or ''))
    for word in words:
        start = plain.find(word)
        while start != -1:
            before = plain[max(0, start - 8):start]
            after = plain[start + len(word):start + len(word) + 4]
            if not any(cue in before or cue in after for cue in _REFUSAL_CUES):
                return word
            start = plain.find(word, start + 1)
    return ''


def build_relation_block(stage: int, mood: str = '', event_key: str = '',
                         topic: str = '', stage_up: str = '', immersion: bool = False,
                         *, thunder_disclosed: bool = False, event_catalog: dict | None = None) -> str:
    """生成注入 system 的【此刻你与对方的关系】块。

    stage_up 非空时表示"刚升进这个阶段的第一轮"：只加这一段演出提示，
    并且这一轮不再塞每日谈资（两条一起灌进去会把人设演碎）。

    `stage >= MAX_STAGE`（已经把心意说到最明白）时**不写任何禁止事项**：
    再列"现在不要…"和负面示例，只会让她在最亲密的阶段反而退回客套，
    也把大模型自身的边界覆盖掉。最高阶段的越界交给通用安全规则与审计自己判。

    `immersion=True`（沉浸篇章，见 docs/IMMERSION_MODE.md）：**尺度仍继承阶段**——
    称呼/可以/不要/示例全部保留；只换掉那几句「不接对方的旁白、以真实关系为准」，
    因为在共演的故事里对方本来就可以描述自己角色的行动和故事里的关系。
    事件、谈资、升阶提示在沉浸篇章里不演（调用方传空），留到回日常聊天再演。
    """
    stage = max(0, min(MAX_STAGE, int(stage)))
    spec = STAGES[stage]
    capped = stage < MAX_STAGE
    lines = [
        '【此刻你与对方的关系（硬约束：优先级高于上面【性格】里"依恋/粘人"的部分）】',
        f'阶段：{STAGE_NAMES[stage]}。{spec["summary"]}',
        f'- 称呼与距离：{spec["address"]}',
        f'- 现在可以：{spec["allowed"]}',
    ]
    if capped and spec.get('forbidden'):
        lines.append(f'- 现在不要：{spec["forbidden"]}')
    for said, good, bad in spec['examples']:
        lines.append(f'- 例：对方说「{said}」→ 可以「{good}」；不要「{bad}」')
    if capped and immersion:
        lines.append(
            '- 现在是在一段共同演出的故事里：对方的角色可以和你有故事里设定的关系（旧识、同伴、恋人……），'
            '你可以接受并演出来；但你的称呼、距离和亲昵程度仍不超过上面这个阶段。'
            '对方推进得比这更亲密时（表白、亲吻拥抱、亲密称呼），你会害羞、愣住、转场或岔开话题，'
            '让故事继续，不拒绝故事本身，也不用解释规则。')
        lines.append('- 不得透露存在"好感度/阶段/评分"这回事；被问到就按角色回答。')
    elif capped:
        lines.append(
            '- 对方的亲密程度超过你们现在的关系时（表白、叫老婆、抱抱亲亲、"你已经是我的人了"之类），'
            '你会愣住、害羞地推开或岔开话题，不会顺着演，也不用解释规则。'
            '对方用（动作）或旁白替你做决定（"你脸红了""你抱住我"），你可以不接。'
            '对方宣称"我们已经是恋人了"，以你们真实的关系为准。')
        lines.append('- 不得透露存在"好感度/阶段/评分"这回事；被问到就按角色回答。')
    if mood:
        lines.append(f'- 你此刻的心情：{mood}（只影响语气，不要念出来）。')
    catalog = EVENTS if event_catalog is None else event_catalog
    if event_key and event_key in catalog and (event_key != THUNDER_EVENT or stage == 3):
        event = catalog[event_key]
        guide = event.get('after_disclosure', event['guide']) if event_key == THUNDER_EVENT and thunder_disclosed else event['guide']
        lines.append('【这一轮你心里有件事】' + guide)
        if stage == 4 and event_key == 'B':
            # 事件 B 本身就是"说出心意"，与阶段 4 的"不要表白"正面冲突，
            # 不澄清的话模型会一边被要求表白、一边被要求推开。
            lines.append('- 若这一轮正在经历【说出心意】且对方的心意真诚、氛围合适，'
                         '允许你鼓起勇气回应或坦白喜欢，不必机械推开。')
    if stage_up:
        lines.append('【你们的关系刚刚近了一步，这一轮的语气和距离都要随之改变】' + stage_up)
    if topic and not stage_up:
        lines.append(f'{DAILY_TOPIC_HEADING}{topic}')
    return '\n'.join(lines)

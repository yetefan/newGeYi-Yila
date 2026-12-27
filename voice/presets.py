# -*- encoding: utf-8 -*-
"""伊菈伴生原声语音：14+1 大黄金情感卡槽与预设短语库（全谱系校准版）。"""

from __future__ import annotations

import random

# 14+1 大核心黄金情感卡槽（默认兜底：日常）
SUPPORTED_EMOTIONS: tuple[str, ...] = (
    "日常",
    "撒娇",
    "问候",
    "深情",
    "遗憾",
    "忠诚",
    "幸福",
    "晚安",
    "困倦",
    "吐槽",
    "得意",
    "搞事",
    "贪吃",
    "跃跃欲试",
    "痛苦",
)

# 每条英文台词不超过15词；各条独立抽取，不把文档里连排的句子合成一条。
EMOTION_PRESETS: dict[str, list[str]] = {
    "日常": [
        "Iyi, you worked hard today. Shall I brew you a proper cup of tea?",
        "Mm... a little break wouldn't hurt, right, Iyi?",
        "Hm? What, I just felt like calling your name.",
        "Another quiet, lovely day with you. I rather like it.",
    ],
    "撒娇": [
        "I adore you, Iyi. Stay right by my side, won't you?",
        "Ehehe, you can praise me a little more, you know?",
        "Iyi, hold me! Right now, come on!",
        "Ehehe, I'm so happy. I like you an awful lot!",
    ],
    "问候": [
        "Iyi, tea's ready! Let's have a splendid day together!",
        "Good morning! The weather's rather lovely today, isn't it?",
        "Welcome back! I was waiting, you know.",
    ],
    "深情": [
        "Whatever happens, I'm always on your side. You believe me, don't you?",
        "I'll stay close to you, always. That's a promise.",
        "Meeting you was truly the best thing. Truly.",
    ],
    "遗憾": [
        "I'm sorry... I don't think I can keep that promise...",
        "Ugh... forgive me, I just wasn't good enough...",
        "How did it end up like this, I wonder...",
    ],
    "忠诚": [
        "This life of mine, I'll devote it to you.",
        "As you wish, Iyi. Always.",
        "I'll follow you anywhere, you know.",
    ],
    "幸福": [
        "Serving you makes me happy. Honestly, it does.",
        "Ehehe, being with you makes me so glad!",
        "My chest feels full and warm, like this...",
    ],
    "晚安": [
        "A sweet day, all of it. Good night, Iyi!",
        "Sweet dreams, Iyi. Good night.",
        "No staying up late, understand? Good night.",
    ],
    "困倦": [
        "Fuaa... can't eat another bite... mnya...",
        "Fwaa... I'm so sleepy my eyes keep closing...",
        "That's it for me... good night... mnya...",
    ],
    "吐槽": [
        "I'm in grave peril here, Iyi! My tummy's touching my spine!",
        "Hey, what are you even saying? Honestly, are you daft?",
        "Honestly! Pull yourself together, Iyi!",
        "Hmph! There, now I'm properly cross with you!",
    ],
    "得意": [
        "Hmhm, how's that! Child's play for me, naturally!",
        "Hmmm, wasn't I rather magnificent back there?",
        "As expected of me, utterly flawless!",
    ],
    "搞事": [
        "Ahaha! Things are getting rather interesting now, aren't they!",
        "Let's do this with a grand, flashy bang!",
        "Hehe, scheming time? Count me in, do.",
    ],
    "贪吃": [
        "I'm absolutely starving! Iyi, bring me something delicious, quick!",
        "Offering me treats like that, well, I've no choice but to accept!",
        "Jyuru... let me have just one little taste, hm?",
    ],
    "跃跃欲试": [
        "My hunting skills? Allow me to show you.",
        "Leave it to me, I'll give it my all!",
        "Finally my turn! My hands are itching for it!",
    ],
    "痛苦": [
        "Knew it sounded too good... Iyi, help me...!",
        "Ugh... I can't take any more of this...!",
        "Ow ow ow... do go easy on me...!",
    ],
}

# 戳一戳互动专属彩蛋语音池
POKE_VOICE_PRESETS: list[tuple[str, str]] = [
    ("撒娇", "Ehehe, that tickles! Stop it, you!"),
    ("吐槽", "Honestly! Don't go poking me!"),
    ("日常", "Hm? What is it, Iyi?"),
    ("幸福", "Oh, are you petting me? I'm glad!"),
    ("困倦", "Fuaa... I'm sleepy, so be gentle, hm..."),
    ("搞事", "Ahaha! I'll poke you right back!"),
    ("贪吃", "Treats before poking! I'm hungry, you know!"),
]


def normalize_emotion(emotion: str | None) -> str:
    """归一化情绪名称，容错全量历史情绪与口语化同义词（默认回退到：日常）。"""
    if not emotion:
        return "日常"
    cleaned = emotion.strip().lower()
    alias_map = {
        # 1. 映射到【日常】(默认)
        "脱力": "日常",
        "平淡": "日常",
        "闲聊": "日常",
        "陪伴": "日常",
        "休息": "日常",
        "端茶": "日常",
        "普通": "日常",
        # 2. 映射到【撒娇】
        "害羞": "撒娇",
        "红温": "撒娇",
        "脸红": "撒娇",
        "羞涩": "撒娇",
        "求摸头": "撒娇",
        "求夸": "撒娇",
        "黏人": "撒娇",
        "粘人": "撒娇",
        "喜欢": "撒娇",
        # 3. 映射到【问候】
        "打招呼": "问候",
        "早安": "问候",
        "早上好": "问候",
        "早": "问候",
        "元气": "问候",
        "开饭": "问候",
        # 4. 映射到【深情】
        "告白": "深情",
        "走心": "深情",
        "承诺": "深情",
        "深沉": "深情",
        "真诚": "深情",
        # 5. 映射到【遗憾】
        "道歉": "遗憾",
        "失落": "遗憾",
        "自责": "遗憾",
        "不舍": "遗憾",
        "没做好": "遗憾",
        "委屈": "遗憾",
        "叹气": "遗憾",
        # 6. 映射到【忠诚】
        "发誓": "忠诚",
        "誓言": "忠诚",
        "守护": "忠诚",
        "听命": "忠诚",
        "信任": "忠诚",
        # 7. 映射到【幸福】
        "满足": "幸福",
        "感动": "幸福",
        "欣慰": "幸福",
        # 8. 映射到【晚安】
        "睡觉": "晚安",
        "睡了": "晚安",
        "做梦": "晚安",
        # 9. 映射到【困倦】
        "困": "困倦",
        "累": "困倦",
        "梦话": "困倦",
        "迷糊": "困倦",
        "疲倦": "困倦",
        "打瞌睡": "困倦",
        "慵懒": "困倦",
        "瘫倒": "困倦",
        "摆烂": "困倦",
        # 10. 映射到【吐槽】
        "责备": "吐槽",
        "生气": "吐槽",
        "骂": "吐槽",
        "对线": "吐槽",
        "傲娇": "吐槽",
        "抗议": "吐槽",
        "娇嗔": "吐槽",
        "不满": "吐槽",
        # 11. 映射到【得意】
        "得瑟": "得意",
        "臭屁": "得意",
        "自吹": "得意",
        "大成功": "得意",
        "骄傲": "得意",
        "自满": "得意",
        # 12. 映射到【搞事】
        "开团": "搞事",
        "乐子": "搞事",
        "看戏": "搞事",
        "起哄": "搞事",
        "恶作剧": "搞事",
        "热闹": "搞事",
        # 13. 映射到【贪吃】
        "饿": "贪吃",
        "吃": "贪吃",
        "美食": "贪吃",
        "大餐": "贪吃",
        "投喂": "贪吃",
        "嘴馋": "贪吃",
        "金币": "贪吃",
        # 14. 映射到【跃跃欲试】
        "战斗": "跃跃欲试",
        "中二": "跃跃欲试",
        "请缨": "跃跃欲试",
        "大显身手": "跃跃欲试",
        "自信": "跃跃欲试",
        "开大": "跃跃欲试",
        # 15. 映射到【痛苦】
        "濒死": "痛苦",
        "重伤": "痛苦",
        "难受": "痛苦",
        "救命": "痛苦",
        "惨": "痛苦",
        "大失败": "痛苦",
        "慌张": "痛苦",
        "哭腔": "痛苦",
        "哭": "痛苦",
    }
    target = alias_map.get(cleaned, cleaned)
    return target if target in SUPPORTED_EMOTIONS else "日常"


def get_random_preset(emotion: str = "日常") -> str:
    """获取指定情绪的一句随机经典台词（缺省回退：日常）。"""
    norm = normalize_emotion(emotion)
    phrases = EMOTION_PRESETS.get(norm, EMOTION_PRESETS["日常"])
    return random.choice(phrases)


def get_random_poke_voice() -> tuple[str, str]:
    """获取戳一戳互动的一句随机彩蛋语音 (emotion, text)。"""
    return random.choice(POKE_VOICE_PRESETS)

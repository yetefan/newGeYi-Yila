"""Shared contents for the visual directory and its plain-text fallback."""
from . import theme as t

CARDS, STATS = '卡牌社', '统计社'


def sections(page, state):
    prefix = state.get('prefix', '伊菈')
    features = state.get('features', ('daily', 'press', 'cards', 'life', 'shrimp', 'comics'))
    shrimp = state.get('shrimp') and 'shrimp' in features
    daily = 'daily' in features
    def named(*commands):
        return [prefix + cmd for cmd in commands if cmd]
    if page == CARDS:
        return [
            ('抽卡与收藏', 'COLLECTION', ['卡牌菜单', '抽卡　·　十连抽', '卡牌包　·　卡牌包 001', '卡牌原图 001']),
            ('发现与珍藏', 'DISCOVERY', ['聊天时有机会发现新卡', '已持有的卡不会重复发现', '收藏成就　·　寻秘榜', '展示卡牌 001']),
            ('赠送与交换', 'EXCHANGE', ['卡牌赠送 001 @群友', '卡牌交换 001 @群友 033', '确认赠送 申请号', '卡牌市场　·　查询许愿']),
            ('运营与对战', 'ARENA', ['兑换码 代码　·　抽卡次数', '战斗菜单　·　我的卡组', '挑战 @群友　·　竞技场', '关卡列表　·　无尽之塔'])]
    if page == STATS:
        groups = []
        if daily:
            groups.extend([
                ('每日总结', 'DAILY REPORT', named('日报状态', '本群日报 开/关') +
                 ['17:30 截止统计', '18:00 发送日报']),
                ('群聊四榜', 'RANKINGS', named('斗图榜', '字数榜', '消息榜', '闲人榜')),
                ('个人与回顾', 'HISTORY', ['我的消息榜', '我的字数榜', '昨日斗图榜', '昨日闲人榜'])])
        if shrimp:
            groups.append(('虾头榜', 'HIGHLIGHTS', ['虾头榜菜单', '我的虾头值', '虾头名场面', '每天 12:00 换期']))
        return groups
    departments = named('出版社' if 'press' in features else '',
                        CARDS if 'cards' in features else '', STATS if daily or shrimp else '')
    if 'comics' in features:
        departments.append('伊菈漫画社' if prefix == '伊菈' else '漫画社')
    return [
        ('日常与生活', 'DAILY LIFE', named('状态', '生活' if 'life' in features else '', '叫我 名字', '我的称呼')),
        ('记忆与羁绊', 'MEMORIES', named('我的记忆', '共同经历', '我的约定', '世界书状态', '剧情模式 开/关')),
        *([('业务部门', 'DEPARTMENTS', departments)] if departments else []),
        ('设置与管理', 'SETTINGS', named('今日用量', '本群被动 开/关', '本群主动 开/关', '私聊菜单', '管理菜单'))]


def draw_directory(dest, page, state):
    from PIL import ImageDraw
    groups = sections(page, state)
    width = 1280
    height = 238 + 416 * ((len(groups) + 1) // 2) + 238
    img = t.background(width, height)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((24, 24, width-24, height-24), 12, outline=t.LINE)
    t.notched_frame(img, 39, 39, width-39, height-39)
    t.crest(img, 135, 125, 50)
    t.moon(img, width-143, 125, 38)
    prefix = state.get('prefix', '伊菈')
    title = prefix + page
    def fit(text, font, size, limit):
        while size > 16 and font(size).getlength(text) > limit:
            size -= 2
        return font(size)
    t.gradient_text(img, title, fit(title, t.title_font, 74, 760), 219, 66, (251,247,241), (166,171,184))
    d.text((224, 167), 'H O U S E    W R E N', font=t.english_font(21), fill=t.SILVER)
    d.text((1010, 164), {CARDS:'CARD CLUB', STATS:'STATISTICS'}.get(page, 'DIRECTORY'),
           font=t.english_font(20), fill=t.MUTED, anchor='rs')
    for index, (label, en, lines) in enumerate(groups):
        x, y = 85 + (index % 2)*566, 230 + index//2*416
        w = 1110 if index == len(groups)-1 and len(groups)%2 else 544
        # A clipped corner, a silk-red number tab and fine double rules.
        d.polygon([(x,y),(x+w-26,y),(x+w,y+26),(x+w,y+389),(x+26,y+389),(x,y+363)],
                  fill=(23,19,26), outline=(81,70,78))
        d.polygon([(x+28,y),(x+96,y),(x+96,y+94),(x+62,y+76),(x+28,y+94)], fill=t.RUBY_DEEP)
        d.line((x+28,y,x+96,y),fill=(209,84,93),width=3)
        d.text((x+62,y+39), f'{index+1:02}', font=t.english_font(32), fill=t.CREAM, anchor='mm')
        d.text((x+124,y+46), label, font=t.title_font(40), fill=t.CREAM, anchor='lm')
        d.text((x+126,y+91), '  '.join(en), font=t.english_font(14),fill=t.MUTED,anchor='ls')
        d.line((x+124,y+108,x+w-36,y+108),fill=t.LINE)
        t.ruby_diamond(d,x+w-36,y+108,5)
        step = min(66, 248//len(lines))
        for i, line in enumerate(lines):
            cy = y+152+i*step
            t.ruby_diamond(d, x+64, cy, 5)
            d.text((x+99,cy),line,font=fit(line,t.font,30,w-126),fill=t.SILVER,anchor='lm')
    t.divider(img,height-170,width//2)
    t.paper_plane(img,191,height-121)
    t.tarot_fan(img,width-169,height-141)
    note = {CARDS:'群内直接发送卡牌指令，无需角色前缀',STATS:'榜单按北京时间结算'}.get(page)
    if not note:
        note = '     '.join(label+'  '+state.get(k,'关') for k,label in
                            [('worldbook','世界书'),('memory','记忆'),('image','图片理解'),('voice','语音')])
    d.text((width//2,height-108),note,font=t.font(22),fill=t.SILVER,anchor='mm')
    dest.parent.mkdir(parents=True,exist_ok=True)
    img.convert('RGB').save(dest,'PNG')
    return str(dest.resolve())

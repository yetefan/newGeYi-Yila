# -*- encoding: utf-8 -*-
"""命令路由：权限在命令表里声明，不散落在每个 if 分支。"""

from __future__ import annotations

import copy
import logging
import re
import threading
import time

from .. import config as plugin_config
from ..context import aliases
from ..memory import immersion as immersion_mod
from ..memory import checkpoints, story_ledger, story_recap
from ..memory.exporter import export_memory
from ..memory.repository import SHARE_OVERRIDE_PREFIX
from ..memory.spaces import (SPACE_PREFIX, current_space, list_stories, new_story,
                             pause_story, resume_story)
from ..memory.worldbook import (is_story_mode, list_story_mode_sessions, list_story_mode_users,
                                set_story_mode)
from ..models import IncomingMessage
from ..presentation.renderer import escape_message_text, image_message
from ..presentation.renderer import load_emote_table  # noqa: F401  （保留导出）
from ..runtime import sponsors
from . import group_other_ai
from .private_active import KEY_CONSENT

logger = logging.getLogger('newGeYi.commands')


def _mask_key(key: str) -> str:
    """回显时只显示掩码，明文不落聊天记录。"""
    key = key.strip()
    if len(key) <= 8:
        return '****'
    return key[:4] + '****' + key[-4:]


# 「忘记」后面只能是编号和分隔符。否则「伊菈忘记告诉你了」也会被当成删除命令。
_FORGET_NUMBERS = re.compile(r'^忘记(?:[\s,，、]*\d+)*$')


def _recorded_at(stamp) -> str:
    """记忆写入时间，只给卡片上的小字用，格式 11-09 21:16。"""
    try:
        value = int(stamp or 0)
    except (TypeError, ValueError):
        return ''
    if value <= 0:
        return ''
    return time.strftime('%m-%d %H:%M', time.localtime(value))


# 用量拆账用的中文标签（kind 是网关口径，别在别处再写一遍字面量）
KIND_LABELS = {
    'gate': '搭话判断',
    'active': '主动回复',
    'passive': '被动回复',
    'memory_curate': '记忆提炼',
    'comic': '漫画社',
    'affection': '好感评审',
    'narrator': '旁白',
    'chat': '聊天',
}

# 按会话维度拆账的标签
SCOPE_LABELS = {'group': '群聊', 'private': '私聊', 'other': '其它'}

# 群聊「其他 AI」名单的指令名（群管工具，名单与断词见 routing/group_other_ai.py）
OTHER_AI_CMD = '本群其他AI'
OTHER_AI_PRIVATE_HINT = f'「伊菈{OTHER_AI_CMD}」是群设置，请在群聊中使用。'

# 群聊「其他 AI」过滤档位：高=全拦、低=限流、关=只保留名单
AI_FILTER_CMD = 'ai过滤'
AI_FILTER_PRIVATE_HINT = f'「伊菈{AI_FILTER_CMD}」是群设置，请在群聊中使用。'
AI_FILTER_USAGE = f'用法：伊菈{AI_FILTER_CMD} 高/低/关'
AI_FILTER_DESC = {
    group_other_ai.MODE_HIGH: '名单里的 QQ 发言一律不进入插件，回复里它们的昵称全部断词。',
    group_other_ai.MODE_LOW: '每个登记 QQ 30 分钟放行 1 条发言；每个昵称 30 分钟保留 1 次原样提及，其余断词。',
    group_other_ai.MODE_OFF: '名单仍保留，但发言照常处理、昵称不再断词。',
}

# 群聊里会改动「全群共享空间」的剧情指令：只允许群管/骰主执行。
# 私聊不设限——那是本人自己的空间。
STORY_SWITCH_OPEN_COMMANDS = ('新建剧情', '重开剧情', '续接剧情')
STORY_SWITCH_COMMANDS = frozenset((
    '剧情模式开', '开启剧情模式', '进入剧情模式', '探索模式开', '开启探索模式', '故事模式开',
    '剧情模式关', '关闭剧情模式', '退出剧情模式', '探索模式关', '关闭探索模式', '故事模式关',
))
# 沉浸篇章指令（docs/IMMERSION_MODE.md）。只做私聊。
IMMERSION_ON_COMMANDS = ('沉浸模式开', '开启沉浸模式', '进入沉浸模式', '沉浸开')
IMMERSION_OFF_COMMANDS = ('回日常', '沉浸模式关', '关闭沉浸模式', '退出沉浸模式', '沉浸关')
IMMERSION_STATUS_COMMANDS = ('共演状态', '沉浸模式', '沉浸状态', '沉浸设定', '沉浸模式状态')
IMMERSION_GROUP_DENY = '沉浸模式目前只支持私聊哦～想演一段只属于我们的故事，私聊我试试吧。'
# 注意：这是给玩家看的逐字文案，2026-11-17 由 lead 审核定稿，不要再润色。
GROUP_STORY_SWITCH_DENY = (
    '群里的剧情篇章是大家共用的，要群管或骰主才能开启、切换或暂停哦～想一个人开新篇章的话，可以私聊我试试。'
)


def fmt_tokens(value) -> str:
    """token 数带上千分位。状态行里数字动辄六位，不加分隔符看着像瞎写。"""
    try:
        return format(int(value or 0), ',')
    except (TypeError, ValueError):
        return str(value)


def cache_rate_text(cached: int, prompt_total: int) -> str:
    """缓存命中率的展示文字。

    以前是 `cached * 100 // prompt_total` 的**整数地板除法**：真实 0.28% 显示成 0%、
    1.2% 显示成 1%。于是「命中几乎总是 0」这个印象有一半是显示纪律造成的，不是渠道。
    现在：低于 10% 保一位小数，低于 0.1% 说「<0.1%」，10% 以上取整（向下，
    免得 99.9% 显示成 100%），并且上限锁 100%——命中 token 不可能超过总输入。
    """
    if prompt_total <= 0:
        return '0%'
    rate = min(100.0, max(0.0, float(cached) * 100.0 / float(prompt_total)))
    if rate <= 0:
        return '0%'
    if rate < 0.1:
        return '<0.1%'
    if rate < 10:
        return '%.1f%%' % rate
    return '%d%%' % int(rate)


def cache_report_hint(today: dict) -> str:
    """「缓存命中 0」到底是没命中，还是渠道没上报。空串 = 不需要解释。"""
    inp = int(today.get('input_tokens') or 0)
    cached = int(today.get('cached_tokens') or 0)
    if not inp or cached:
        return ''
    if int(today.get('cache_reported_calls') or 0) > 0:
        return ''            # 有调用报了缓存字段，只是没命中——那是真 0，不用解释
    return '｜该渠道未上报缓存字段'


class CommandRouter:
    # 「伊菈记忆」发出去的编号只在这一页里有效。过期后必须再看一次，
    # 避免中途新记了一条、原来的 3 已经变成别的内容。
    FORGET_CONFIRM_WINDOW = 60.0
    _MEMORY_PAGE_TTL = 30 * 60

    def __init__(self, runtime):
        self.r = runtime
        self._menu_cache = {}
        self._menu_locks = {False: threading.Lock(), True: threading.Lock()}
        self._memory_pages = {}
        self._pending_forget: dict[str, float] = {}
        from .extra_commands import ExtraCommands
        self.extra_commands = ExtraCommands(self)

    # ------------- 公共 -------------
    @plugin_config.config_locked
    def _save_and_reload(self, changes: dict | None = None) -> None:
        candidate = copy.deepcopy(self.r.config)
        candidate.update(changes or {})
        commit = getattr(self.r, 'commit_config', None)
        if callable(commit):
            commit(candidate)
            return
        # Lightweight runtimes used by integrations retain the same writer order.
        plugin_config.save_config(candidate)
        self.r.config.update(candidate)
        reload_fn = getattr(self.r, 'reload_config', None)
        if callable(reload_fn):
            error = reload_fn()
            if error:
                logger.warning('配置热更新有问题：%s', error)

    def _cmd_menu(self, msg: IncomingMessage) -> str:
        from ..presentation.departments import sections
        state = self._directory_state('', self._shrimp_visible(msg))
        lines = [state['prefix'] + '菜单']
        for title, _, commands in sections('', state):
            lines.append('【' + title + '】' + ' | '.join(commands))
        # 2026-11-11 骰主反转了 11-08 的「菜单里不放赞助内容」：
        # 爱发电页面上已经公开承诺「一档的伊菈菜单末尾鸣谢里有你的名字」，
        # 承诺写在用户看得到的地方，就不能只在后台生效。
        # 收敛在两条线以内：**只出现名字，不出现档位、人数、额度**——
        # 「凭什么他有 100 我只有 60」这个副作用依然要挡住。
        thanks = self._sponsor_thanks_line()
        if thanks:
            lines.extend(['', thanks])
        return '\n'.join(lines)

    def _cmd_private_menu(self, msg: IncomingMessage) -> str:
        """二级菜单：私聊专用的玩法。公开菜单只留一句指路，免得越加越长。"""
        lines = [
            f'--- 伊菈私聊菜单 v{plugin_config.PLUGIN_VERSION}（私聊里用）---',
            '',
            '[生活] 伊菈生活 | 伊菈生活允许联系 / 伊菈生活取消联系 | 伊菈生活管理（主人）',
            '[关系] 伊菈关系（看看她现在怎么看你） | 伊菈今日额度 | 伊菈群聊记忆开/关（私聊里要不要带上群里的事）',
            '[进度] 伊菈共演状态 | 伊菈剧情进度 [物品/去向/待办 内容] | 伊菈回日常',
            '[存档] 伊菈剧情存档 名称 | 伊菈剧情分支 名称 | 伊菈剧情存档列表 | 伊菈删除剧情存档 名称',
            '[篇章] 伊菈剧情篇章 | 伊菈新建剧情 名称 | 伊菈续接剧情 编号 | 伊菈重开剧情 名称 | 伊菈剧情回顾 [编号] | 伊菈删除回顾 编号',
            '[沉浸] 伊菈沉浸模式开/关（扮演自设角色，和她演一段故事） | 伊菈沉浸状态 | 伊菈设定角色 内容 | 伊菈设定场景 内容 | 伊菈设定关系 内容 | 伊菈设定约定 内容',
            '[旁白] 伊菈旁白 <想发生什么> | 伊菈旁白 继续 | 伊菈旁白 重来 [方向] | 伊菈撤回旁白 | 伊菈剧情摘要（沉浸剧情里的跑团主持人）',
            '[陪聊] 伊菈允许主动私聊 | 伊菈关闭主动私聊 | 伊菈主动私聊状态 | 伊菈暂时安静 | 伊菈恢复陪聊 | 伊菈陪聊状态 | 伊菈陪聊模式 热情/自然/专注',
            '',
            '回到主菜单：发「伊菈菜单」',
        ]
        return '\n'.join(lines)

    def _cmd_admin_menu(self, msg: IncomingMessage) -> str:
        """管理菜单：群管能用「本群」那几条，其余需要骰主/主人。"""
        cfg = self.r.config
        wb_state = '开' if cfg.get('worldbook_enabled') else '关'
        active_state = '开' if cfg.get('active_enabled') else '关'
        if cfg.get('active_enabled') and cfg.get('active_shadow', True):
            active_state = '开(影子)'          # 只记录不真发，别让人以为已经上线了
        memory_state = '开' if cfg.get('memory_curator_enabled', True) else '关'
        gateway = getattr(self.r, 'gateway', None)
        channel = gateway.current_summary() if gateway is not None else '未配置'
        lines = [
            f'--- 伊菈管理菜单 v{plugin_config.PLUGIN_VERSION} ---',
            '（所有指令均以「伊菈」开头；本群开关群管就能用，其余需要骰主/主人）',
            '',
            '[本群] 伊菈本群被动开/关 | 伊菈本群主动开/关 | 伊菈查看群背景 | 伊菈设置群背景 <文本>',
            '[本群] 伊菈本群其他AI 添加 <QQ> <昵称> | 伊菈本群其他AI 删除 <QQ> | 伊菈本群其他AI 列表 | 伊菈本群其他AI 清空',
            '[本群] 伊菈ai过滤 高/低/关',
            '[虾头榜] 伊菈开启虾头榜 | 伊菈关闭虾头榜（主人或骰主） | 伊菈虾头榜状态',
            '[日报] 伊菈本群日报开/关 | 伊菈日报状态（按群记录，零点总结前一天）',
            '[私聊] 伊菈开启私聊/伊菈关闭私聊 | 伊菈私聊用量（额度与触发词模式） | 伊菈私聊触发词开/关',
            '[记忆] 伊菈记忆状态 | 伊菈导出记忆 | 伊菈群聊记忆列表 | 伊菈群聊记忆重置 <QQ/全部>',
            '[称呼] 伊菈称呼列表 | 伊菈称呼重置 <QQ>',
            '[世界书] 伊菈世界书开/关 | 伊菈世界书重载 | 伊菈剧情模式列表 | 伊菈剧情模式重置 <QQ/全部>',
            '[渠道] 伊菈渠道状态 | 伊菈切换渠道 <名称/序号> | 伊菈切换渠道 自动',
            '[全局] 伊菈全局被动开/关 | 伊菈主动搭话开/关 | 伊菈搭话观察 | 伊菈搭话影子开/关',
            '[全局] 伊菈重置上下文 | 伊菈重载设定 | 伊菈设置key <API Key>（仅私聊）',
            '[关系] 伊菈好感度开/关 | 伊菈好感度影子开/关 | 伊菈关系详情 <QQ> | 伊菈关系设置 <QQ> <0-5> | 伊菈关系重置 <QQ>',
            '[维护] 伊菈静默列表 | 伊菈解除静默 [号码]（私聊退场是无限期，只能手动放）',
            '[维护] 伊菈测试通知 | 伊菈面板地址 | 伊菈图片理解开/关 | 伊菈添加触发词 <词> / 伊菈删除触发词 <词> | 伊菈查看触发词',
            '[表情] 伊菈表情列表 | 伊菈预览表情 名称 | 伊菈表情包状态 | 伊菈开启表情包/伊菈关闭表情包 | 伊菈加载表情包 <路径> | 伊菈表情包重载',
            '[语音] 伊菈语音状态 | 伊菈测试语音 [情绪] [英文台词] | 伊菈开启语音/伊菈关闭语音 | 伊菈语音重载',
            '[作息] 伊菈休眠状态 | 伊菈休眠开/关 | 伊菈休眠时间 <HH:MM-HH:MM> | 伊菈休眠重置',
            '[赞助] 伊菈赞助名单 | 伊菈赞助加 <QQ> [1/2] [月数] | 伊菈赞助续 <QQ> <±月数> | 伊菈赞助删 <QQ>',
            '',
            f'当前渠道: {channel}',
            f'世界书: {wb_state} | 主动搭话: {active_state} | 自动记忆: {memory_state}',
            f'图片理解: {"开" if cfg.get("image_enabled", True) else "关"} | 伴生语音: {"开" if cfg.get("voice_enabled", True) else "关"}',
        ]
        return '\n'.join(lines)

    def _menu_states(self) -> dict:
        """菜单图右上角的状态灯。主动搭话有「影子」这种第三态，单独算。"""
        cfg = self.r.config
        active = '开' if cfg.get('active_enabled') else '关'
        if cfg.get('active_enabled') and cfg.get('active_shadow', True):
            active = '影子'
        return {
            'worldbook': '开' if cfg.get('worldbook_enabled') else '关',
            'memory': '开' if cfg.get('memory_curator_enabled', True) else '关',
            'active': active,
            'image': '开' if cfg.get('image_enabled', True) else '关',
            'voice': '开' if cfg.get('voice_enabled', True) else '关',
        }

    def _menu_channel(self) -> str:
        gateway = getattr(self.r, 'gateway', None)
        return gateway.current_summary() if gateway is not None else '未配置'

    def _shrimp_visible(self, msg) -> bool:
        board = getattr(self.r, 'shrimp', None)
        return bool(board and msg and msg.is_group and board.db.enabled(msg.session.as_text()))

    def warm_menus(self) -> None:
        for visible in (False, True):
            self.menu_image(show_shrimp=visible)

    def _directory_state(self, page, visible):
        from ..runtime.instance import Instance
        instance = getattr(self.r, 'instance', None) or Instance()
        return dict(self._menu_states(), page=page, shrimp=visible, prefix=instance.prefix,
                    features=instance.features)

    def menu_image(self, show_shrimp=False, page='') -> str:
        """按渠道和状态复用两版主菜单。用独立文件避免覆盖协议端还没读取的图片。"""
        try:
            from pathlib import Path
            from uuid import uuid4
            from ..presentation.menu_card import render_menu_card

            with self._menu_locks[show_shrimp]:
                channel = ''
                slot = (page, show_shrimp)
                states = self._directory_state(page, show_shrimp)
                folder = plugin_config.get_state_dir() / 'menu_cache'
                key = (folder, channel, states)
                cached, path = self._menu_cache.get(slot, (None, ''))
                if cached != key or not Path(path).is_file():
                    dest = folder / ('menu-' + uuid4().hex + '.png')
                    path = render_menu_card(channel, states, dest)
                    if path:
                        self._menu_cache[slot] = (key, path)
                        self._trim_old_menus(folder)
        except Exception:  # noqa: BLE001 - 画图是附加效果，失败不能让菜单没反应
            logger.exception('菜单图生成失败，改发文字')
            return ''
        if not path:
            return ''
        return image_message('file:///' + path.replace('\\', '/'))

    def _trim_old_menus(self, folder) -> None:
        try:
            keep = {path for _, path in self._menu_cache.copy().values()}
            cutoff = time.time() - 86400
            for file in folder.glob('menu-*.png'):
                if str(file.resolve()) not in keep and file.stat().st_mtime < cutoff:
                    file.unlink()
        except OSError:
            logger.debug('清理旧菜单失败', exc_info=True)

    def send_menu(self, msg: IncomingMessage) -> None:
        """先尝试发图；没有图（缺字体/画图库/出错）就发原来的文字菜单。"""
        image = self.menu_image(show_shrimp=True) if self._shrimp_visible(msg) else self.menu_image()
        self.r.reply(msg, image or self._cmd_menu(msg))

    def reply_card(self, msg: IncomingMessage, text: str) -> None:
        """长报告优先分页卡片；短回复或渲染失败时，原样发完整文字。

        只用于「看一眼」的报告。要复制的内容（面板地址、导出路径、密钥回执）别走这里。
        """
        images = self._report_images(text)
        if images:
            for image in images:
                self.r.reply(msg, image)
        else:
            self.r.reply(msg, text)

    def _report_images(self, text: str) -> list[str]:
        """Long reports paginate instead of silently falling back at 48 lines."""
        body = str(text or '').strip()
        if body.count('\n') < 2 and len(body) < 240:
            return []
        try:
            from ..presentation.report_card import render_reports
            import secrets
            folder = plugin_config.get_state_dir()
            notes = getattr(self, '_card_notes', None)
            self._card_notes = None
            paths = render_reports(body, folder / ('report-%d-%s.png' % (int(time.time() * 1000), secrets.token_hex(3))), notes)
            self._trim_reports(folder)
            return [image_message('file:///' + str(path).replace('\\', '/')) for path in paths]
        except Exception:
            logger.exception('分页报告图生成失败，改发完整文字')
            return []

    def _report_image(self, text: str) -> str:
        body = str(text or '').strip()
        if body.count('\n') < 2:
            return ''
        try:
            from ..presentation.report_card import render_report

            folder = plugin_config.get_state_dir()
            path = render_report(body, folder / ('report-%d.png' % int(time.time() * 1000)),
                                 getattr(self, '_card_notes', None))
            self._card_notes = None
            self._trim_reports(folder)
        except Exception:  # noqa: BLE001 - 画图失败不能让命令没反应
            logger.exception('报告图生成失败，改发文字')
            return ''
        if not path:
            return ''
        return image_message('file:///' + path.replace('\\', '/'))

    @staticmethod
    def _trim_reports(folder) -> None:
        """只留最近几张。发出去的图还要等协议端来取，不能刚画完就删。"""
        try:
            files = sorted(folder.glob('report-*.png'), key=lambda item: item.stat().st_mtime)
            for old in files[:-80]:
                old.unlink()
        except OSError:
            logger.debug('清理旧报告图失败', exc_info=True)

    # 菜单里最多列几个名字：再多人就折成「等 N 位支持者」，
    # 否则赞助者一多，菜单末尾会变成一个比正文还长的名单。
    THANKS_MENU_LIMIT = 8

    def _sponsor_thanks_line(self) -> str:
        """菜单末尾那行鸣谢：有「伊菈叫我」称呼用称呼，没有就用脱敏号码。"""
        ids = sponsors.thanks_ids(self.r.config)
        if not ids:
            return ''
        store = getattr(self.r, 'store', None)
        names = []
        for uid in ids:
            name = aliases.get(store, uid) if store is not None else ''
            names.append(name or sponsors.mask_id(uid))
        text = '鸣谢：' + '、'.join(names[:self.THANKS_MENU_LIMIT])
        if len(names) > self.THANKS_MENU_LIMIT:
            text += ' 等 %d 位支持者' % len(names)
        return text

    def _cmd_status(self, msg: IncomingMessage) -> str:
        cfg = self.r.config
        today = self.r.store.today_stats()
        budget = int(cfg.get('daily_call_budget', 999999))
        state = {
            'private': '开' if cfg.get('private_enabled') else '关',
            'passive': '开' if cfg.get('passive_enabled') else '关',
            'active': '开' if cfg.get('active_enabled') else '关',
            'active_shadow': '影子' if cfg.get('active_shadow', True) else '真发',
            'memory': '开' if cfg.get('memory_enabled') else '关',
            'worldbook': '开' if cfg.get('worldbook_enabled') else '关',
            'emote': '开' if cfg.get('emote_enabled', True) else '关',
            'image': '开' if cfg.get('image_enabled', True) else '关',
        }
        gateway = getattr(self.r, 'gateway', None)
        channel = gateway.current_summary() if gateway is not None else '未配置'
        # Key 状态要看**渠道**：多渠道路由下每个渠道有自己的 Key，
        # 只看顶层 api_key 会显示「未配置」而其实跑得好好的。
        names = gateway.provider_names() if gateway is not None else []
        missing = gateway.missing_keys() if gateway is not None else []
        if not names:
            key_line = 'API Key: 还没配呢（用「伊菈设置key」，或者改 config.json 的 providers）'
        elif missing:
            key_line = 'API Key: %d/%d 个渠道填好了，还差 %s 没弄呢' % (
                len(names) - len(missing), len(names), '、'.join(missing))
        else:
            key_line = 'API Key: 都配好啦（%d 个渠道）' % len(names)
        # 记忆库概况（读失败也不能让状态命令炸掉）
        try:
            curator = getattr(self.r, 'curator', None)
            session_key = msg.session.as_text()
            facts = self.r.store.count_user_facts(session_key)
            pending = self.r.store.buffer_pending(session_key, curator.cursor(session_key)) if curator else 0
            memory_line = f'小本本: 记下的事 {facts} 条 | 还没整理的 {pending} 条'
        except Exception:  # noqa: BLE001
            memory_line = '小本本: 翻不开呢……'
        # 本群额度（按群人数算）——被限流时最想知道的就是这一行
        try:
            profile = getattr(self.r, 'group_profile', None)
            quota_line = profile.status_text(msg.session.as_text()) if profile else '这个群的额度: 没开'
        except Exception:  # noqa: BLE001
            quota_line = '这个群的额度: 读不出来呢'
        # 自我保护静默：她自己在群里退场时最容易被误判成「插件坏了」
        try:
            rest = getattr(self.r, 'rest', None)
            left = rest.remaining(msg.session.as_text()) if rest else 0
            if left < 0:
                reason = rest.reason(msg.session.as_text()) or '未说明'
                rest_line = f'我闹脾气中: 这里我不想说话了，没个头（{reason}），想哄我就发「伊菈解除静默」'
            elif left:
                reason = rest.reason(msg.session.as_text()) or '未说明'
                rest_line = f'我闹脾气中: 这里还得晾你 {left // 60} 分 {left % 60} 秒（{reason}）'
            else:
                rest_line = '心情: 好着呢'
        except Exception:  # noqa: BLE001
            rest_line = '心情: ……读不出来'
        # 调度队列：回答「她是不是卡在队列里了」——2026-11-01 那次故障就卡在这里，
        # 而当时没有任何一行能看出这一点。
        try:
            scheduler = getattr(self.r, 'scheduler', None)
            snap = scheduler.pending_snapshot() if scheduler is not None else {}
            if snap.get('executor_down'):
                queue_line = '排队: 卡住了（出岔子啦，重载一下插件我就缓过来）'
            elif snap.get('total'):
                queue_line = '排队: 还有 %d 条等着我（%d 个会话排着队呢）' % (
                    snap['total'], len(snap.get('sessions') or {}))
            else:
                queue_line = '排队: 空的，闲着呢'
        except Exception:  # noqa: BLE001
            queue_line = '排队: ……看不清'
        return '\n'.join([
            '--- 伊菈现在的状态 ---',
            key_line,
            f'当前渠道: {channel}',
            f'私聊: {state["private"]} | 被动: {state["passive"]} | 主动: {state["active"]}',
            f'搭话模式: {state["active_shadow"]}（影子就是只记在心里不真说出口，发「伊菈搭话观察」看我怎么想的）',
            f'记忆: {state["memory"]} | 世界书: {state["worldbook"]} | 立绘: {state["emote"]}',
            f'图片理解: {state["image"]}（群里发图的时候，我看不看得懂）',
            memory_line,
            quota_line,
            rest_line,
            queue_line,
            self._token_line(today),
            f'今日调用: {today["calls"]}/{budget} | 主动搭话: {today["active_calls"]} 次',
            f'叫我用这些词就行: {", ".join(cfg.get("triggers", [])) or "伊菈"}',
        ])

    def _token_line(self, today: dict) -> str:
        """状态里那一行总 token。

        骰主要的是「今天一共消耗多少 token」这一个数，所以**合计放最前面**，
        输入/输出/缓存命中作为解释跟在后面。缓存命中率是省钱改造的尺子，但要看懂它得
        先分清两件事：渠道**没上报**缓存字段，和渠道报了但**没命中**。两者在旧版里
        都显示 0%，于是「几乎总是 0」既可能是真没命中、也可能是白白怀疑自己。
        """
        total = int(today.get('total_tokens') or 0)
        inp = int(today.get('input_tokens') or 0)
        out = int(today.get('output_tokens') or 0)
        cached = int(today.get('cached_tokens') or 0)
        return ('今天用的量: %s（听进去 %s + 说出口 %s｜省下来的 %s，%s%s）'
                % (fmt_tokens(total), fmt_tokens(inp), fmt_tokens(out),
                   fmt_tokens(cached), cache_rate_text(cached, inp),
                   cache_report_hint(today)))

    def _cmd_test_notify(self, msg: IncomingMessage) -> str:
        """骰主自查：私聊通道到底通不通（退场通知、渠道全挂通知都走这条路）。"""
        notify = getattr(self.r, '_notify_owner', None)
        if not callable(notify):
            return '捎话的那条线还没接上呢。'
        owners = sorted(self.r.permissions._owner_set())
        ok = notify(
            '🔔 试着给你捎句话～\n'
            '能看到这句，就说明我私聊你的这条线是通的。'
            '以后我闹脾气晾人、或者外头所有路都断了，都会走这条线悄悄告诉你。'
        )
        who = '、'.join(owners) if owners else '（未配置任何骰主）'
        if ok:
            return f'✅ 我往 {who} 那儿捎过去啦，你去私聊窗口瞧瞧收到没。'
        return (f'❌ 没捎出去呢（想捎给：{who}）\n'
                f'去 OlivOS 日志里翻「通知发不出去」那条看原因；最常见就是 config.json 的 '
                f'owner_ids 空着，把你的 QQ 号填上再「重载设定」就好。')

    @staticmethod
    def _rest_target_parts(session_key: str) -> tuple:
        """解析会话键 → (种类, 号码)。

        `models.SessionKey.as_text()` 用的是**冒号**：`h:qq:onebot:private:-:9333111`。
        从右边切三段，前面就算带冒号也不影响（类名/机器人哈希里偶尔会有怪字符）。
        """
        parts = str(session_key or '').rsplit(':', 3)
        kind = parts[1] if len(parts) == 4 else ''
        target = parts[-1] if parts else str(session_key)
        return kind, target

    @classmethod
    def _rest_target_label(cls, session_key: str) -> str:
        kind, target = cls._rest_target_parts(session_key)
        return f'私聊 {target}' if kind == 'private' else f'群 {target}'

    def _cmd_rest_list(self, msg: IncomingMessage) -> str:
        """骰主可查：现在都有谁被静默着（私聊的无限期静默只能这样发现）。"""
        rest = getattr(self.r, 'rest', None)
        if rest is None:
            return '闹脾气这块还没准备好呢。'
        rows = rest.resting_sessions()
        if not rows:
            return '现在我没跟谁闹别扭哦，乖着呢。'
        lines = [f'🛑 我正晾着的地方有 {len(rows)} 个：']
        for key, left, reason, forever in rows[:20]:
            span = '没个头（得你来哄）' if forever else f'{left // 60} 分 {left % 60} 秒'
            lines.append(f'• {self._rest_target_label(key)}｜{span}'
                         f'{"｜" + reason if reason else ""}')
        if len(rows) > 20:
            lines.append(f'…还有 {len(rows) - 20} 个没列')
        lines.append('想让我消气：发「伊菈解除静默 <QQ号/群号>」；或者直接去那个地方跟我说「伊菈解除静默」。')
        return '\n'.join(lines)

    def _cmd_clear_rest_any(self, msg: IncomingMessage, target: str) -> str:
        """骰主按号码解除静默。

        必须存在的原因：私聊退场是无限期的，而「解除静默」只作用于**发命令的那个
        会话**。陌生人私聊骚扰她之后，那个会话只有对方能"在那里发命令"——骰主的
        窗口碰不到它，等于永久封口且无法恢复。
        """
        rest = getattr(self.r, 'rest', None)
        if rest is None:
            return '闹脾气这块还没准备好呢。'
        tid = str(target or '').strip()
        if not tid.isdigit():
            return '格式是「伊菈解除静默 <QQ号 或 群号>」哦（不写号码，就是哄我在这儿消气）。'
        cleared = []
        for key, _left, _reason, _forever in rest.resting_sessions():
            _kind, target = self._rest_target_parts(key)
            if target == tid and rest.clear(key):
                cleared.append(self._rest_target_label(key))
        if not cleared:
            return f'我没在跟 {tid} 闹别扭呀（发「伊菈静默列表」看看现在都有谁嘛）。'
        return f'✅ 好啦，消气了：{"、".join(cleared)}\n我现在又肯好好说话咯。'

    def _cmd_panel_url(self, msg: IncomingMessage) -> str:
        """骰主自查：本地面板地址（核心没有 OlivOS WebUI 时唯一的入口）。"""
        server = getattr(self.r, 'panel_server', None)
        if server is None:
            return ('本地面板现在没开着呢：要么 `panel_local_enabled` 被关了，'
                    '要么端口被别人占了（去日志里翻「本地面板启动失败」看看）。')
        url = getattr(server, 'url', '')
        if not url:
            return '本地面板没起来呢（端口可能被占了，改 config.json 的 panel_local_port，或者设成 0）。'
        return (f'🖥 伊菈的小后台（只认本机哦）\n{url}\n'
                f'复制粘到这台机器的浏览器里就能开；想换端口改 panel_local_port，不要了就把 panel_local_enabled 设成 false。\n'
                f'要是你的核心是 OlivOS 1.0.x，优先走原生的「插件页面 → 伊菈调试台」更省事。')

    def _cmd_clear_rest(self, msg: IncomingMessage) -> str:
        """提前解除本会话的自我保护静默（骰主专用）。

        私聊的静默是**无限期**的，所以这条命令就是唯一的恢复开关。
        """
        rest = getattr(self.r, 'rest', None)
        if rest is None:
            return '闹脾气这块还没准备好呢。'
        session_key = msg.session.as_text()
        left = rest.remaining(session_key)
        reason = rest.reason(session_key)
        had = rest.clear(session_key)
        if not had:
            return '我在这儿没闹脾气呀。'
        tail = f'{"，" + reason if reason else ""}'
        if left < 0:
            return (f'✅ 这儿那个没头的别扭，我放下啦{tail}\n现在又肯好好跟你说话咯。')
        return (f'✅ 本来还想晾你 {left // 60} 分 {left % 60} 秒的'
                f'{tail}，算啦，不气了。现在又肯好好说话咯。')

    def _cmd_channels(self, msg: IncomingMessage) -> str:
        gateway = getattr(self.r, 'gateway', None)
        if gateway is None:
            return '网关未初始化'
        # The facade keeps user-facing channel switching on the foreground lane;
        # background jobs have their own independent route and status.
        foreground = getattr(gateway, 'foreground', None)
        return foreground.status_text() if foreground is not None else gateway.status_text()

    def _cmd_memory_status(self, msg: IncomingMessage) -> str:
        """骰主可查：她到底记住了什么（含别人的事实，所以限主人）。"""
        curator = getattr(self.r, 'curator', None)
        if curator is None:
            return '我的记忆这会儿还没醒过来呢，等等再问嘛。'
        return curator.status_text(msg.session.as_text())

    def _cmd_active_observe(self, msg: IncomingMessage) -> str:
        """看主动搭话的决策分布——判断该不该结束影子模式就看这个。"""
        attention = getattr(self.r, 'attention', None)
        if attention is None:
            return '主动搭话模块未初始化'
        return attention.stats_text(msg.session.as_text())

    def _cmd_active_shadow(self, msg: IncomingMessage, on: bool) -> str:
        self._save_and_reload({'active_shadow': on})
        if getattr(self.r, 'attention', None):
            self.r.attention.config = self.r.config
        if on:
            return '🔍 进了影子模式：我心里照想照记，但不真说出口（发「伊菈搭话观察」看我都想了啥）'
        return '✅ 影子模式关了，以后想说的我就真说出来咯。'

    def _cmd_switch_channel(self, msg: IncomingMessage, arg: str) -> str:
        gateway = getattr(self.r, 'gateway', None)
        if gateway is None:
            return '通向外面的路还没接好呢，等一下嘛。'
        arg = arg.strip()
        if not arg:
            return ('格式是「伊菈切换 <渠道名或序号>」。'
                    '你手动切的那条我会插个「小旗子」记住：出岔子的时候只往它下面找备用的，'
                    '缓过来也只回到这儿。想取消小旗子，发「伊菈切换 自动」。')
        return gateway.switch_to(arg)

    def _cmd_usage(self, msg: IncomingMessage) -> str:
        today = self.r.store.today_stats()
        budget = int(self.r.config.get('daily_call_budget', 999999))
        out_budget = int(self.r.config.get('daily_output_token_budget', 99999999))
        input_tokens = int(today.get('input_tokens') or 0)
        output_tokens = int(today.get('output_tokens') or 0)
        total_tokens = int(today.get('total_tokens') or 0)
        cached = int(today.get('cached_tokens') or 0)
        lines = [
            '今天一共用了 %s（听进去 %s + 说出口 %s）' % (
                fmt_tokens(total_tokens), fmt_tokens(input_tokens), fmt_tokens(output_tokens)),
            '开口 %s/%s 次（成了 %s / 没成 %s），说出去 %s/%s' % (
                fmt_tokens(today['calls']), fmt_tokens(budget),
                fmt_tokens(today.get('ok_calls')), fmt_tokens(today.get('failed_calls')),
                fmt_tokens(output_tokens), fmt_tokens(out_budget)),
            # 缓存命中率是省钱改造的尺子。分母是**含缓存的全部输入**（网关已归一），
            # 0% 时补一句"未上报"，否则分不清是渠道没透传还是真没命中。
            '输入里缓存命中 %s（%s）%s' % (
                fmt_tokens(cached), cache_rate_text(cached, input_tokens),
                cache_report_hint(today)),
            '其中主动搭话触发 %s 次' % fmt_tokens(today['active_calls']),
        ]
        # 按会话拆账：同样一个「被动回复」，群里接话和私聊长聊的成本差着几倍，
        # 只按 kind 拆是看不出来的（两类共用 passive 这个 kind）。
        try:
            scope_parts = []
            for row in self.r.store.today_stats_by_scope():
                label = SCOPE_LABELS.get(row['scope'], row['scope'] or '未知')
                scope_parts.append('%s %s 次 / %s' % (
                    label, fmt_tokens(row['calls']), fmt_tokens(row['total_tokens'])))
            if scope_parts:
                lines.append('分场合看: ' + ' · '.join(scope_parts))
        except Exception:  # noqa: BLE001 - 拆账失败不该让用量命令报错
            pass
        # 拆账：判断/主动/被动/提炼的单价差一个量级，混在一起看不出钱花在哪
        try:
            parts = []
            for row in self.r.store.today_stats_by_kind()[:5]:
                label = KIND_LABELS.get(row['kind'], row['kind'] or '未知')
                parts.append('%s %s次/%s' % (
                    label, fmt_tokens(row['calls']), fmt_tokens(row.get('total_tokens'))))
            if parts:
                lines.append('分用途看: ' + ' · '.join(parts))
        except Exception:  # noqa: BLE001 - 拆账失败不该让用量命令报错
            pass
        return '\n'.join(lines)

    # ==================== 赞助名单 ====================
    # 为什么做成命令而不是只改 config.json：加人这件事是**手工、偶发、要核对**的，
    # 而 config.json 有两个问题——手改容易碰坏别的东西（整份文件重写），
    # 而且改完还得重载。做成命令，一步到位，还有回执。
    #
    # 档位写法的取舍：`赞助加 123 1` 太隐晦，`赞助加 123 一档` 要处理各种别名。
    # 折中——不写档位默认一档，写「2」「二档」都认，其余明确报错。
    _TIER_ALIAS = {
        '': 1, '1': 1, '一': 1, '1档': 1, '一档': 1, '一天饭': 1,
        '2': 2, '二': 2, '2档': 2, '二档': 2, '半个月': 2, '房子': 2,
    }

    def _sponsor_key(self, tier: int) -> str:
        return 'sponsor_tier%d_ids' % (2 if int(tier) >= 2 else 1)

    def _cmd_sponsor_list(self, msg: IncomingMessage) -> str:
        cfg = self.r.config
        lines = ['--- 赞助档位 ---']
        rows = sponsors.describe(cfg)
        store = getattr(self.r, 'store', None)
        try:
            names = store.latest_sender_names([r['user_id'] for r in rows]) if store is not None else {}
        except Exception:  # noqa: BLE001
            names = {}
        for tier in (1, 2):
            members = [r for r in rows if r['tier'] == tier]
            active = [r for r in members if r['status'] != 'expired']
            quota = int(sponsors.quota_for(cfg, active[0]['user_id'])) if active else 0
            lines.append('%s：有效 %d 人%s%s' % (
                sponsors.TIER_NAMES[tier], len(active),
                ('（额度 %d）' % quota) if active else '',
                ('，已到期 %d 人' % (len(members) - len(active))) if len(members) > len(active) else ''))
            for row in members[:30]:
                nick = names.get(row['user_id'])
                lines.append('  · %s%s  %s' % (
                    row['user_id'], ('（%s）' % nick) if nick else '',
                    self._sponsor_state_text(row)))
            if len(members) > 30:
                lines.append('  …另有 %d 人' % (len(members) - 30))
        beta = sorted(sponsors.id_set(cfg, 'beta_ids'))
        if beta:
            lines.append('内测另算的：%d 人' % len(beta))
        lines.append('')
        lines.append('加/续：伊菈赞助加 <QQ> [1/2] [月数]（默认 1 个月）   续/减：伊菈赞助续 <QQ> <±月数>   删：伊菈赞助删 <QQ>')
        lines.append('到期不删名单，只是权益失效；续上即恢复。面板「赞助」页也能操作。')
        lines.append('两档都免拥挤期收紧；额度 %d / %d 条'
                     % (int(cfg.get('private_daily_quota_sponsor_tier1', 100) or 0),
                        int(cfg.get('private_daily_quota_sponsor_tier2', 120) or 0)))
        lines.append('二档还多给：记忆不裁 + 至少帮你翻出 %d 条 + 内测先用'
                     % int(cfg.get('sponsor_fact_floor', 8) or 0))
        lines.append('')
        # 鸣谢文案只在这里露面。公开命令里一个字都不提赞助（骰主 2026-11-08 定），
        # 所以这段文字要给人看的时候，是贴到爱发电页面或群里，不是靠菜单自动显示。
        thanks = str(cfg.get('sponsor_thanks_text') or '').strip()
        lines.append('想说的谢谢: ' + (thanks if thanks else '（还没写呢）'))
        lines.append('改它：面板里改 sponsor_thanks_text，或者手改 config.json 再「重载设定」')
        return self._plain_command_text('\n'.join(lines))

    @staticmethod
    def _sponsor_state_text(row: dict) -> str:
        """名单里一行的状态：有效到几号 / 已到期 / 长期。"""
        if row['status'] == 'permanent':
            return '长期有效'
        if row['status'] == 'expired':
            return '已到期（%s）' % row['expires']
        return '到 %s（还剩 %d 天）' % (row['expires'], row['days_left'])

    @staticmethod
    def _parse_months(token: str):
        """`3` / `+3` / `-1` / `3月` / `3个月` → int；不是月数返回 None。"""
        text = str(token or '').strip()
        for suffix in ('个月', '月'):
            if text.endswith(suffix):
                text = text[:-len(suffix)]
        sign = -1 if text.startswith('-') else 1
        digits = text.lstrip('+-')
        if not digits.isdigit():
            return None
        return sign * int(digits)

    @staticmethod
    def _parse_sponsor_arg(arg: str) -> tuple:
        """`<QQ> [档位] [月数]` → (uid, tier, months)。

        两个参数时第二个按**档位**读（沿用旧写法 `赞助加 123 2`）；要写月数必须三个参数：
        `赞助加 123 2 3` = 二档、3 个月。解析失败 uid 为空；档位非法 tier 为 0；月数非法 months 为 None 且 tier=-1。
        """
        parts = str(arg or '').split()
        if not parts or not parts[0].strip().isdigit():
            return '', 0, None
        uid = parts[0].strip()
        tier = CommandRouter._TIER_ALIAS.get(parts[1].strip(), 0) if len(parts) > 1 else 1
        months = None
        if len(parts) > 2:
            months = CommandRouter._parse_months(parts[2])
            if months is None:
                return uid, -1, None
        return uid, tier, months

    @plugin_config.config_locked
    def _cmd_sponsor_add(self, msg: IncomingMessage, arg: str) -> str:
        uid, tier, months = self._parse_sponsor_arg(arg)
        if not uid:
            return '格式: 伊菈赞助加 <QQ号> [1 或 2] [月数]（不写档位按一档、不写月数按 1 个月）'
        if tier == -1 or (months is not None and not 1 <= months <= sponsors.MAX_MONTHS):
            return '月数要写 1~%d 的整数，例如「伊菈赞助加 %s 2 3」= 二档 3 个月。' % (sponsors.MAX_MONTHS, uid)
        if not tier:
            return '档位只认 1 / 2（或「一档」「二档」）。1 = 6 元档，2 = 20 元档。'
        # 同一人只该出现在一个档位里（档位是累计的，二档已经包含一档的权益）；
        # 已在名单里的人再「加」= 续费（月数从当前到期日顺延）。规则统一在 sponsors.plan_member。
        changes = sponsors.plan_member(self.r.config, uid, tier=tier, months=months if months else 1)
        self._save_and_reload(changes)
        quota = int(sponsors.quota_for(self.r.config, uid))
        extra = ''
        if tier >= 2:
            extra = '，记忆不裁剪 + 记忆召回下限 %d 条 + 内测优先' % int(
                self.r.config.get('sponsor_fact_floor', 8) or 0)
        row = next(r for r in sponsors.describe(self.r.config) if r['user_id'] == uid)
        return ('✅ 已加入「%s」，%s\n'
                '私聊额度 %d，拥挤期不收紧%s\n'
                '（爱发电那边确认收到钱再加人，别提前加）'
                % (sponsors.TIER_NAMES[tier], self._sponsor_state_text(row), quota, extra))

    @plugin_config.config_locked
    def _cmd_sponsor_renew(self, msg: IncomingMessage, arg: str) -> str:
        parts = str(arg or '').split()
        months = self._parse_months(parts[1]) if len(parts) == 2 else None
        if len(parts) != 2 or not parts[0].isdigit() or not months:
            return '格式: 伊菈赞助续 <QQ号> <月数>（正数续费、负数减月，例如「伊菈赞助续 123 1」「伊菈赞助续 123 -1」）'
        uid = parts[0]
        if abs(months) > sponsors.MAX_MONTHS:
            return '月数要在 ±%d 以内。' % sponsors.MAX_MONTHS
        if not sponsors.raw_tier_of(self.r.config, uid):
            return '这个号不在赞助名单里，先用「伊菈赞助加 %s [1/2] [月数]」加入。' % uid
        self._save_and_reload(sponsors.plan_member(self.r.config, uid, months=months))
        row = next(r for r in sponsors.describe(self.r.config) if r['user_id'] == uid)
        return '✅ %s %s%d 个月：%s' % (uid, '续费 ' if months > 0 else '减 ', abs(months),
                                    self._sponsor_state_text(row))

    @plugin_config.config_locked
    def _cmd_sponsor_remove(self, msg: IncomingMessage, arg: str) -> str:
        uid = str(arg or '').strip().split()[0] if str(arg or '').strip() else ''
        if not uid.isdigit():
            return '格式: 伊菈赞助删 <QQ号>'
        changes = sponsors.plan_remove(self.r.config, uid)
        if changes is None:
            return '这个号不在任何赞助名单里（伊菈赞助名单 可看当前成员）'
        self._save_and_reload(changes)
        return '✅ 把 %s 从赞助名单划掉啦，额度回到普通用户。' % uid

    def _cmd_remember(self, msg: IncomingMessage, arg: str) -> str:
        # 墓碑：显式「记住 xxx」已被废除，避免提示词注入与越狱投毒风险。
        return '哎呀，不用这么郑重其事地喊「伊菈记住」嘛。你跟我聊着聊着，该记住的我自己会往小本本上写的呢～要偷看我写了什么的话，发「伊菈记忆」就好。'

    def _cmd_view_my_memory(self, msg: IncomingMessage) -> str:
        """查看伊菈对当前用户的记忆与印象。"""
        uid = str(getattr(msg, 'sender_id', '') or '').strip()
        if not uid:
            return '唔……你的账号信息我这边没读到呢，怎么回事呀？'

        # 1. 查找高维印象（按 scope 隔离；互相能看到时双向呈现）
        impression_text = ''
        is_group = bool(getattr(msg, 'is_group', True))
        # 和记忆注入用同一套方向判断：单向共享时，群聊里不该翻出私聊的印象
        from ..memory.repository import relative_time
        cross_enabled = self.r.memory.cross_scope_for(msg)
        primary_scope = 'group' if is_group else 'private'

        if self.r.config.get('memory_impression_enabled', True):
            try:
                from ..memory.repository import relative_time
                imp_parts = []
                p_imp = self.r.store.get_user_impression(uid, scope=primary_scope)
                if p_imp and p_imp.get('summary'):
                    text = str(p_imp['summary']).strip()
                    stamp = int(p_imp.get('updated_at') or 0)
                    versions = len(self.r.store.impression_history(uid, scope=primary_scope, limit=200))
                    meta = f'（{relative_time(stamp)}更新' + (f'，共 {versions} 版）' if versions > 1 else '）') if stamp else ''
                    tag = '群聊印象' if is_group else '私聊印象'
                    imp_parts.append(f'🌟 伊菈对你的{tag}{meta}：\n  {text}')

                if cross_enabled:
                    cross_scope = 'private' if is_group else 'group'
                    c_imp = self.r.store.get_user_impression(uid, scope=cross_scope)
                    if c_imp and c_imp.get('summary'):
                        c_text = str(c_imp['summary']).strip()
                        c_stamp = int(c_imp.get('updated_at') or 0)
                        c_versions = len(self.r.store.impression_history(uid, scope=cross_scope, limit=200))
                        c_meta = f'（{relative_time(c_stamp)}更新' + (f'，共 {c_versions} 版）' if c_versions > 1 else '）') if c_stamp else ''
                        c_tag = '私聊印象（互通）' if is_group else '群聊印象（互通）'
                        imp_parts.append(f'🌟 伊菈对你的{c_tag}{c_meta}：\n  {c_text}')

                if imp_parts:
                    impression_text = '\n'.join(imp_parts)
            except Exception:
                pass

        # 2. 查找事实（包含当前会话事实与跨群全局偏好，按互通开关召回）
        numbered: list[tuple[int, str, str]] = []
        try:
            rows = self.r.memory.visible_user_facts(msg, limit=2**31 - 1)
            seen = set()
            for row in rows:
                fact = str(row.get('fact') or '').strip()
                fact_id = int(row.get('id') or 0)
                if fact and fact_id and fact not in seen:
                    seen.add(fact)
                    numbered.append((fact_id, fact, _recorded_at(row.get('created_at'))))
        except Exception:
            logger.exception('读取记忆列表失败')

        self._memory_pages.pop(self._memory_page_key(msg), None)
        if not impression_text and not numbered:
            return '翻了翻小本本……关于你的那一页还是空的呢。多来跟我聊天嘛，聊着聊着我就会把你的事情悄悄记上去的～'

        if numbered:
            self._remember_memory_page(msg, [(fact_id, fact) for fact_id, fact, _stamp in numbered])
        who = str(getattr(msg, 'sender_name', '') or '').strip() or uid
        lines = ['【伊菈的小本本 · 记忆档案】', '记的是：%s（%s）' % (who, uid)]
        if impression_text:
            lines.append(impression_text)
        notes = {}
        if numbered:
            head = f'共 {len(numbered)} 条'
            lines.append(f'📝 伊菈记下来的事（{head}）：')
            for index, (_fact_id, fact, stamp) in enumerate(numbered, start=1):
                line = f'  {index}. {fact}'
                lines.append(line)
                if stamp:
                    # 只画在图上。文字回复里没有这行，所以不会进对话记录。
                    notes[line] = '记录于 %s' % stamp
            lines.append('哪条写歪了，发「伊菈修正记忆 编号 新内容」，你确认一下我再改。')
            lines.append('想让我忘掉哪条，发「伊菈忘记 编号」就好，比如「伊菈忘记 2」。')
            lines.append('一口气忘好几条也行，空格隔开就好，比如「伊菈忘记 1 3」。编号半小时内有效哦。')
        lines.append('要是想让我把关于你的全部忘光光……发「伊菈忘了我」吧。')
        self._card_notes = notes
        return '\n'.join(lines)

    @staticmethod
    def _memory_page_key(msg: IncomingMessage) -> str:
        return '%s|%s' % (getattr(msg, 'sender_id', ''), msg.session.as_text())

    def _remember_memory_page(self, msg: IncomingMessage, numbered: list[tuple[int, str]]) -> None:
        self._memory_pages[self._memory_page_key(msg)] = (time.time(), list(numbered))

    def _memory_page(self, msg: IncomingMessage) -> list[tuple[int, str]] | None:
        item = self._memory_pages.get(self._memory_page_key(msg))
        if not item:
            return None
        stamp, numbered = item
        if time.time() - stamp > self._MEMORY_PAGE_TTL:
            self._memory_pages.pop(self._memory_page_key(msg), None)
            return None
        return numbered

    def _cmd_forget_numbered(self, msg: IncomingMessage, raw: str) -> str:
        """按「伊菈记忆」里看到的编号删，不按数据库内部编号。"""
        wanted = [int(piece) for piece in re.findall(r'\d+', raw or '')]
        if not wanted:
            return '呜哇，看着被删记忆好可怕……（抱住脑袋）就算要我忘，也得告诉我忘哪条嘛！格式是「伊菈忘记 2」这样。想一次忘好几条：「伊菈忘记 1 3」。编号去「伊菈记忆」那里看，别乱点哦。'
        page = self._memory_page(msg)
        if not page:
            return '诶？我手上还没有能对上的编号呢。你先发一次「伊菈记忆」，照那一页上的数字再跟我说要忘哪个嘛。'
        removed = []
        missing = []
        seen = set()
        for number in wanted:
            if number in seen:
                continue
            seen.add(number)
            if number < 1 or number > len(page):
                missing.append(str(number))
                continue
            fact_id, fact = page[number - 1]
            status = self.r.memory.expire_visible_user_fact(msg, fact_id, expected_fact=fact)
            if status != 'ok':
                missing.append(str(number))
                continue
            removed.append((number, fact))
        lines = []
        if removed:
            lines.append('✅ 好吧好吧，这 %d 条我从小本本上划掉了：' % len(removed))
            lines.extend('  %d. %s' % (number, text) for number, text in removed)
            lines.append('（有点舍不得的……）剩下的编号没变，还想删就接着说吧。')
        if missing:
            lines.append('这几个编号我对不上呢：%s。你再发「伊菈记忆」看看现在的号码嘛。' % '、'.join(missing))
        return '\n'.join(lines)

    def _cmd_delete_memory(self, msg: IncomingMessage, arg: str) -> str:
        raw_idx = str(arg or '').strip().lstrip('#').lstrip('：').lstrip(':').strip()
        if not raw_idx.isdigit():
            return '提示：请发送「伊菈删除记忆 <序号>」，例如「伊菈删除记忆 1」。（先发「伊菈记忆」查看编号）'
        return self._cmd_forget_numbered(msg, raw_idx)

    @staticmethod
    def _plain_command_text(value) -> str:
        """命令回执直接走 Runtime.reply：先打断 CQ/OP 码和实体编码。"""
        return escape_message_text(str(value or ''))

    def _episode_memory(self):
        # 延迟导入，模块关闭时不影响既有命令加载。
        from ..memory.episodes import EpisodeMemory
        return EpisodeMemory(self.r.store, self.r.config)

    PROPOSAL_SHOW = 5          # 「我的约定」里待确认的提议最多展示几条（其余折叠成计数）

    @staticmethod
    def _episode_display(text) -> str:
        """整句只是括号里的动作描写时标成「动作：…」，免得读起来像一句没头没尾的话。"""
        clean = str(text or '').strip()
        if re.fullmatch(r'[（(【*][^）)】*]*[）)】*]', clean):
            return '动作：' + clean[1:-1].strip()
        return clean

    def _cmd_episode_list(self, msg: IncomingMessage, kind: str) -> str:
        session_key = msg.session.as_text()
        # 只读命令：只读当前空间，绝不因为查一眼就在新会话里建出篇章
        space_id = current_space(self.r.store, session_key)
        uid = str(msg.sender_id or '').strip()
        if not uid:
            return '未获取到你的账号信息。'
        # 约定多取一些（60）：待确认的提议要折叠、过期的要单独归类，得先看全才能分组
        rows = self._episode_memory().list_for_user(
            session_key, uid, space_id=space_id, kind=kind, limit=10 if kind == 'event' else 60)
        items = rows['events' if kind == 'event' else 'commitments']
        label = '共同经历' if kind == 'event' else '我的约定'
        if not items:
            return f'【{label}】当前会话和篇章暂无记录。'
        lines = [f'【{label} · 当前会话/篇章 · 仅本人】']
        states = {'proposed': '待确认', 'open': '未完成', 'fulfilled': '已完成',
                  'cancelled': '已取消', 'superseded': '已替代'}

        def show(row, with_state=True):
            content = self._episode_display(row.get('summary' if kind == 'event' else 'content', ''))
            state = '（%s）' % states.get(row.get('status'), '待确认') if kind != 'event' and with_state else ''
            return '%s%s：%s' % (row['id'], state, content[:240])

        if kind == 'event':
            lines.extend(show(row) for row in items)
        else:
            from ..memory.episodes import EXPIRED_RESULT_PREFIX
            expired = [r for r in items if r.get('status') == 'cancelled'
                       and str(r.get('result') or '').startswith(EXPIRED_RESULT_PREFIX)]
            live = [r for r in items if r not in expired]
            proposed = [r for r in live if r.get('status') == 'proposed']
            others = [r for r in live if r.get('status') != 'proposed']
            lines.extend(show(row) for row in others[:10])
            if not others:
                lines.append('（现在没有进行中的约定）')
            if proposed:
                lines.append(f'—— 待确认的提议（共 {len(proposed)} 条，只显示最近 {self.PROPOSAL_SHOW} 条）——')
                lines.extend(show(row, with_state=False) for row in proposed[:self.PROPOSAL_SHOW])
                lines.append('提议还不算数：对方或我明确说一句「我答应你…」才会成立；不想留的发「伊菈取消约定 ID」。')
            if expired:
                days = int(self.r.config.get('memory_proposal_expire_days', 14) or 0)
                lines.append(f'（另有 {len(expired)} 条超过 {days} 天未确认的提议已自动过期）')
        noun = '经历' if kind == 'event' else '约定'
        lines.append(f'管理：伊菈删除{noun} ID / 伊菈纠正{noun} ID 内容'
                     + (' / 伊菈完成约定 ID / 伊菈取消约定 ID' if kind == 'commitment' else ''))
        return self._plain_command_text('\n'.join(lines))

    def _cmd_episode_change(self, msg: IncomingMessage, action: str, kind: str, arg: str) -> str:
        """只接显式命令；归属/空间/version 在核心事务中校验，失败统一回执。"""
        parts = str(arg or '').strip().split(maxsplit=1)
        noun = '经历' if kind == 'event' else '约定'
        usage = f'格式：伊菈{action}{noun} ID' + (' 内容' if action == '纠正' else '')
        if (not parts or not parts[0].isdecimal() or len(parts[0]) > 18
                or int(parts[0]) < 1 or (action == '纠正' and len(parts) != 2)
                or (action != '纠正' and len(parts) != 1)):
            return usage
        session_key = msg.session.as_text()
        uid = str(msg.sender_id or '').strip()
        # 只读命令：同上，只读当前空间，不建篇章
        space_id = current_space(self.r.store, session_key)
        if not uid:
            return '未获取到你的账号信息。'
        memory = self._episode_memory()
        entity_id = int(parts[0])
        try:
            if action == '删除':
                ok = memory.delete_for_user(session_key, uid, kind, entity_id, space_id=space_id)
            elif action == '纠正':
                text = parts[1].strip()
                if not text or len(text) > 400:
                    return usage + '（内容限 1～400 字）'
                ok = memory.correct_for_user(session_key, uid, kind, entity_id, text, space_id=space_id)
            else:
                status = 'fulfilled' if action == '完成' else 'cancelled'
                ok = memory.set_status_for_user(session_key, uid, kind, entity_id, status, space_id=space_id)
        except ValueError:
            ok = False
        if not ok:
            return '当前会话和篇章中没有可操作的本人记录，或记录状态已改变。'
        return f'✅ 已{action}该{noun}。'

    def _cmd_forget_me(self, msg: IncomingMessage, force_confirm: bool = False) -> str:
        uid = str(msg.sender_id)
        session_key = msg.session.as_text()
        now = time.time()
        confirm_key = f'{session_key}:{uid}'
        last_req = self._pending_forget.get(confirm_key, 0.0)

        # 处于二次确认状态：发了“确认忘了我”或 60s 内连发两次“忘了我”
        if force_confirm or (now - last_req <= self.FORGET_CONFIRM_WINDOW):
            self._pending_forget.pop(confirm_key, None)
            return self._execute_forget_me(msg)

        # 首次触发：记录待确认状态，返回警告与确认指导
        self._pending_forget[confirm_key] = now
        return (
            '⚠️ 【重要确认】确定要让我彻底忘记你吗？\n'
            '这将会彻底清空关于你的：\n'
            '  · 记住的全部爱好与习惯（含跨群偏好）\n'
            '  · 自定义称呼（改回 QQ 昵称）\n'
            '  · 私聊好感度与关系阶段（全部重置为陌生）\n\n'
            '👉 若确认彻底清空，请在 60 秒内发送：伊菈确认忘了我（或再发一次 伊菈忘了我）\n'
            '💡 如果只想删除某条具体的习惯，可以发送「伊菈我的记忆」，然后发送「伊菈删除记忆 <序号>」哦～'
        )

    def _execute_forget_me(self, msg: IncomingMessage) -> str:
        # 连**全局范围**的事实一起清（跨群偏好存在 session_key='global' 里），
        # 否则换个群她还记得你（2026-11-03 审查发现）。
        self._memory_pages.pop(self._memory_page_key(msg), None)
        activity = getattr(self.r, 'message_activity', None)
        if activity is not None:
            activity.clear(msg.session.as_text())
        count = self.r.memory.clear_user(msg)
        relationship = getattr(self.r, 'relationship', None)
        if relationship is not None:
            relationship.forget(msg.sender_id)        # 关系数据和流水一起清
        had_alias = aliases.get(self.r.store, msg.sender_id)
        aliases.set_alias(self.r.store, msg.sender_id, None)   # 称呼也是个人数据，一起清
        text = (f'✅ 已彻底重置关于你的全部档案：\n'
                f'  · 忘记了关于你的 {count} 条记忆（含跨群偏好）\n'
                f'  · 私聊好感度与关系阶段已重置为「陌生」')
        if had_alias:
            text += '\n  · 自定义称呼已重置（改回 QQ 昵称）'
        # 私聊里说「忘了我」只清得掉这个私聊（+ 跨群偏好）；群里那一份仍会被召回。
        # 既然这个私聊可能还开着「群聊记忆」，就把它说清楚，别让人以为没生效。
        if not msg.is_group:
            try:
                info = self.r.memory.share_status(msg.session.as_text())
            except Exception:  # noqa: BLE001 - 状态读不到就不多这句
                info = None
            if info and info['enabled']:
                text += ('\n（这个私聊还开着「群聊记忆」，群里说过的事我仍会想起来；'
                         '发「伊菈群聊记忆关」可以关掉）')
        return text

    # ------------- 自定义称呼（伊菈怎么叫你）-------------
    def _cmd_alias_show(self, msg: IncomingMessage) -> str:
        alias = aliases.get(self.r.store, msg.sender_id)
        if alias:
            return ('我现在叫你「%s」。\n换一个：发「伊菈叫我 新名字」（中间空一格）；'
                    '想改回 QQ 昵称：发「伊菈称呼重置」。' % alias)
        return ('我现在按 QQ 昵称叫你「%s」。\n想让我换个叫法：发「伊菈叫我 小明」（中间空一格）。'
                % (msg.sender_name or '你'))

    def _cmd_alias_set(self, msg: IncomingMessage, raw: str) -> str:
        alias, error = aliases.sanitize(raw)
        if error:
            return '唔……' + error
        aliases.set_alias(self.r.store, msg.sender_id, alias)
        return '✅ 好呀，以后就叫你「%s」啦。\n（想改回 QQ 昵称：发「伊菈称呼重置」）' % alias

    def _cmd_alias_reset(self, msg: IncomingMessage) -> str:
        current = aliases.get(self.r.store, msg.sender_id)
        if not current:
            return '你现在就是按 QQ 昵称叫的呀，不用重置。'
        aliases.set_alias(self.r.store, msg.sender_id, None)
        return '✅ 已经改回按 QQ 昵称叫你啦（下一条消息起生效）。'

    def _cmd_alias_list(self, msg: IncomingMessage) -> str:
        items = aliases.listing(self.r.store)
        if not items:
            return '还没有人设过自定义称呼（大家都按 QQ 昵称叫）。'
        lines = ['【自定义称呼 · 共 %d 个】' % len(items)]
        for uid, alias in items[:40]:
            lines.append(f'  · {uid} → {alias}')
        if len(items) > 40:
            lines.append(f'  ……还有 {len(items) - 40} 个')
        return '\n'.join(lines)

    def _cmd_alias_admin_reset(self, msg: IncomingMessage, arg: str) -> str:
        target = str(arg or '').strip()
        if not target.isdigit():
            return '格式：伊菈称呼重置 <QQ号>'
        current = aliases.get(self.r.store, target)
        if not current:
            return f'QQ {target} 本来就没有自定义称呼。'
        aliases.set_alias(self.r.store, target, None)
        return f'✅ 已清除 QQ {target} 的称呼「{current}」（回到 QQ 昵称）'

    # ------------- 私聊：群聊记忆共享（会话级）-------------
    _SHARE_GROUP_HINT = '这个要私聊里单独设置哦～（在群里说，会把大家的事混在一起）'

    def _cmd_share_status(self, msg: IncomingMessage) -> str:
        """「群聊记忆」：这个私聊到底会不会把群里的事带进来。"""
        if msg.is_group:
            return self._SHARE_GROUP_HINT
        relation = None
        try:
            relation = self.r.relationship.memory_policy(msg)
        except Exception:  # noqa: BLE001 - 关系模块没开/没初始化都不该挡住这条命令
            relation = None
        info = self.r.memory.share_status(msg.session.as_text(), relation)
        where = '你设的' if info['source'] == 'user' else '默认'
        if info['enabled']:
            head = '【群聊记忆】开启（%s）' % where
            body = '私聊里我会记得你在群里说过的事，也接得上群里的话题。'
        else:
            head = '【群聊记忆】关闭（%s）' % where
            body = '私聊里我只记得我们俩聊过的事，群里的记忆不会带进来。'
        lines = [head, body]
        if info['stage_blocked']:
            lines.append('（不过我们还不算熟，群里的事我只隐约记得一点；多聊聊就会放开。）')
        lines.append('发「伊菈群聊记忆开」/「伊菈群聊记忆关」切换；「伊菈群聊记忆默认」恢复默认设置。')
        return '\n'.join(lines)

    def _cmd_share_toggle(self, msg: IncomingMessage, enabled: bool) -> str:
        if msg.is_group:
            return self._SHARE_GROUP_HINT
        self.r.memory.set_share_override(msg.session.as_text(), enabled)
        if enabled:
            return ('✅ 已开启「群聊记忆」：私聊里我会接着群里的话题。\n'
                    '（群聊和私聊的记忆仍然分开保存，只是我私聊时会想起来。）')
        return ('✅ 已关闭「群聊记忆」：私聊里我只记得我们俩聊过的事，'
                '群里的事不会带进来。\n想恢复默认：发「伊菈群聊记忆默认」。')

    def _cmd_share_default(self, msg: IncomingMessage) -> str:
        if msg.is_group:
            return self._SHARE_GROUP_HINT
        self.r.memory.set_share_override(msg.session.as_text(), None)
        default = bool(self.r.config.get('memory_private_enabled', False))
        return '✅ 已清除本私聊的单独设置（重新跟随默认：%s）' % ('开启' if default else '关闭')

    def _share_overrides(self) -> list[tuple[str, str]]:
        """[(session_key, '开'/'关')]；清除过的键会留一行空串，这里跳过。"""
        items: list[tuple[str, str]] = []
        for key, value in self.r.store.settings_with_prefix(SHARE_OVERRIDE_PREFIX):
            session = key[len(SHARE_OVERRIDE_PREFIX):]
            text = str(value or '').strip()
            if not session or not text:
                continue
            items.append((session, '开' if text in ('1', 'on', 'true', 'True') else '关'))
        return items

    def _cmd_share_list(self, msg: IncomingMessage) -> str:
        default = '开启' if self.r.config.get('memory_private_enabled', False) else '关闭'
        items = self._share_overrides()
        if not items:
            return '还没有谁单独设置过「群聊记忆」（全部跟随默认：%s）' % default
        lines = ['【群聊记忆 · 已单独设置的私聊】']
        for session, label in items[:40]:
            _, target = self._rest_target_parts(session)
            lines.append(f'  · 私聊 {target}：{label}')
        if len(items) > 40:
            lines.append(f'  ……还有 {len(items) - 40} 个')
        lines.append('（没列出的跟随默认：%s）' % default)
        return '\n'.join(lines)

    def _cmd_share_reset(self, msg: IncomingMessage, arg: str) -> str:
        target = str(arg or '').strip()
        items = self._share_overrides()
        if target in ('', '全部', 'all', 'ALL'):
            for session, _ in items:
                self.r.memory.set_share_override(session, None)
            return '✅ 已清除全部 %d 个私聊的单独设置（都回到默认）' % len(items)
        if not target.isdigit():
            return '格式：伊菈群聊记忆重置 <QQ号>，或「伊菈群聊记忆重置 全部」'
        hit = [session for session, _ in items if session.rsplit(':', 1)[-1] == target]
        for session in hit:
            self.r.memory.set_share_override(session, None)
        if not hit:
            return f'没找到 QQ {target} 的单独设置（本来就在跟随默认）。'
        return f'✅ 已清除 QQ {target} 的单独设置（重新跟随默认）'

    def _cmd_worldbook_status(self, msg: IncomingMessage) -> str:
        on = self.r.config.get('worldbook_enabled', False)
        count = len(self.r.worldbook.entries)
        normal_n = int(self.r.config.get('worldbook_max_entries', 3))
        story_n = int(self.r.config.get('worldbook_story_max_entries', 6))
        skey = msg.session.as_text()
        story_on = (current_space(self.r.store, skey) != 'chat'
                    or is_story_mode(self.r.store, skey, ''))
        mode_str = f'剧情探索模式（单轮最多 {story_n} 条）' if story_on else f'日常模式（单轮最多 {normal_n} 条）'
        return (f'世界书: {"开" if on else "关"} | 已加载条目: {count} | 当前会话模式: {mode_str}\n'
                f'（发「伊菈剧情模式开」可深入探索伊菈的世界与故事；未命中零成本）')

    def _cmd_story_mode_status(self, msg: IncomingMessage) -> str:
        session_key = msg.session.as_text()
        # 只读：旧实现调 ensure_space，一次查询就能给新群建出篇章并把全群带进剧情
        space_id = current_space(self.r.store, session_key)
        story_on = (space_id != 'chat') or is_story_mode(self.r.store, session_key, '')
        normal_n = int(self.r.config.get('worldbook_max_entries', 3))
        story_n = int(self.r.config.get('worldbook_story_max_entries', 6))
        chapter = next((row['title'] for row in list_stories(self.r.store, session_key)
                        if row['space_id'] == space_id), '日常聊天')
        state_text = '开启' if story_on else '关闭（日常模式）'
        lines = [
            '· 当前记忆空间：' + chapter,
            '· 分支存档：伊菈剧情存档 名称 / 伊菈剧情分支 名称 / 伊菈剧情存档列表。',
            '· 篇章操作：伊菈剧情篇章 / 伊菈新建剧情 名称 / 伊菈续接剧情 编号 / 伊菈重开剧情 名称。',
            f'【剧情探索模式】当前状态：{state_text}',
            f'· 效果：与伊菈对话时，世界书设定注入上限由 {normal_n} 条提升至 {story_n} 条，'
            '自动展开关联设定簇，她也会多聊一些细节与见闻。',
            '· 可试着聊起当前世界书中的地点、日常生活、身边的人和过往故事。',
            '  （私聊里随着关系变亲近，仍按原有阶段逐步开放设定；剧情模式不会绕过阶段限制）',
            '· 指令：发「伊菈剧情模式开」开启，「伊菈剧情模式关」切回日常模式。',
        ]
        return self._plain_command_text('\n'.join(lines))

    def _cmd_story_mode_toggle(self, msg: IncomingMessage, enabled: bool) -> str:
        session_key = msg.session.as_text()
        left_story = False
        with self.r.store.transaction():
            if enabled:
                if current_space(self.r.store, session_key) == 'chat':
                    new_story(self.r.store, session_key)
            else:
                left_story = current_space(self.r.store, session_key) != 'chat'
                pause_story(self.r.store, session_key)
            set_story_mode(self.r.store, session_key, msg.sender_id, enabled)
        if enabled:
            return ('📖 已开启剧情模式，当前篇章独立保存经历和约定。\n'
                    '「伊菈剧情模式关」暂停；「伊菈续接剧情 [编号]」恢复原篇章；「伊菈重开剧情 [名称]」另开篇章。')
        text = '✅ 已切回日常聊天，原剧情已暂停。发「伊菈续接剧情」可恢复。'
        if left_story and not msg.is_group:
            text += '\n这段剧情我会记在心里（发「伊菈剧情回顾」可以看）。'
        return text

    def _cmd_story_chapters(self, msg: IncomingMessage) -> str:
        rows = list_stories(self.r.store, msg.session.as_text())
        if not rows:
            return '当前会话暂无篇章。发「伊菈新建剧情 名称」开始。'
        active = current_space(self.r.store, msg.session.as_text())
        lines = ['【当前会话的剧情篇章】']
        for idx, row in enumerate(rows, 1):
            suffix = '（当前）' if row['space_id'] == active else ''
            kind = ('【沉浸】' if immersion_mod.get_card(
                self.r.store, msg.session.as_text(), row['space_id']) is not None else '')
            lines.append(f'{idx}. {kind}{str(row.get("title") or "")}{suffix}')
        lines.append('伊菈续接剧情 编号 / 伊菈新建剧情 名称 / 伊菈重开剧情 名称 / 伊菈剧情模式关')
        return self._plain_command_text('\n'.join(lines))

    def _cmd_story_open(self, msg: IncomingMessage, selector: str = '', resume: bool = False) -> str:
        session_key = msg.session.as_text()
        try:
            with self.r.store.transaction():
                if resume:
                    space_id = resume_story(self.r.store, session_key, selector)
                else:
                    space_id = new_story(self.r.store, session_key, selector)
                set_story_mode(self.r.store, session_key, msg.sender_id, True)
        except ValueError:
            return '请选择当前会话的篇章编号。\n' + self._cmd_story_chapters(msg)
        title = next((row['title'] for row in list_stories(self.r.store, session_key)
                      if row['space_id'] == space_id), '剧情')
        verb = '续接' if resume else '新开'
        return self._plain_command_text(f'📖 已{verb}「{title}」。经历和约定按当前篇章保存。')

    # ------------- 沉浸篇章 -------------
    def _try_immersion(self, msg: IncomingMessage, text: str) -> bool:
        """沉浸篇章指令；不是沉浸指令返回 False（交给后面的分发继续）。

        沉浸篇章 = 带设定卡的剧情篇章：开启复用 new_story，暂停复用 pause_story，
        续接仍用「续接剧情」，所以这里只负责建卡、改卡和说明。
        """
        def match(commands) -> str | None:
            for cmd in commands:
                if text == cmd or text.startswith(cmd + ' ') or text.startswith(cmd + '：') \
                        or text.startswith(cmd + ':'):
                    return text[len(cmd):].lstrip(' ：:').strip()
            return None

        field_cmd = next((cmd for cmd in immersion_mod.FIELD_COMMANDS
                          if text == cmd or text.startswith(cmd + ' ')
                          or text.startswith(cmd + '：') or text.startswith(cmd + ':')), None)
        on_arg = match(IMMERSION_ON_COMMANDS)
        off_arg = match(IMMERSION_OFF_COMMANDS)
        is_status = text in IMMERSION_STATUS_COMMANDS
        progress_arg = match(('剧情进度',))
        if on_arg is None and off_arg is None and not is_status and field_cmd is None and progress_arg is None:
            return False

        if msg.is_group:
            self.r.reply(msg, IMMERSION_GROUP_DENY)
            return True
        if not self.r.config.get('immersion_enabled', True):
            self.r.reply(msg, '沉浸模式暂时没有开放哦。')
            return True
        session_key = msg.session.as_text()
        store = self.r.store

        if progress_arg is not None:
            result = immersion_mod.progress_command(store, session_key, progress_arg)
            self.r.reply(msg, self._plain_command_text(result))
        elif on_arg is not None:
            self.r.reply(msg, self._cmd_immersion_on(msg, on_arg))
        elif text == '回日常' and current_space(store, session_key) != 'chat':
            self.r.reply(msg, self._cmd_story_mode_toggle(msg, False))
        elif off_arg is not None:
            self.r.reply(msg, self._cmd_immersion_off(msg))
        elif is_status:
            space = current_space(store, session_key)
            if text == '共演状态' and space != 'chat' and not immersion_mod.is_immersion(store, session_key, space):
                self.r.reply(msg, self._cmd_story_mode_status(msg))
            else:
                self.r.reply(msg, self._cmd_immersion_status(msg))
        else:
            field = immersion_mod.FIELD_COMMANDS[field_cmd]
            arg = text[len(field_cmd):].lstrip(' ：:').strip()
            space = current_space(store, session_key)
            label = immersion_mod.FIELDS[field][0]
            if immersion_mod.get_card(store, session_key, space) is None:
                self.r.reply(msg, '现在还没进入沉浸剧情，先发「伊菈沉浸模式开」吧。')
            elif not arg:
                cur = immersion_mod.fields_of(immersion_mod.get_card(store, session_key, space)).get(field)
                tip = f'伊菈{field_cmd} 内容（最多 {immersion_mod.FIELDS[field][2]} 字；发「伊菈{field_cmd} 清除」可清掉）'
                self.r.reply(msg, self._plain_command_text(f'当前{label}：{cur or "（未设定）"}\n' + tip))
            else:
                try:
                    with store.transaction():
                        cleaned = immersion_mod.set_field(store, session_key, space, field, arg)
                except immersion_mod.CardError as exc:
                    self.r.reply(msg, f'{exc}')
                else:
                    if cleaned:
                        self.r.reply(msg, self._plain_command_text(f'✅ 已记下{label}：{cleaned}'))
                    else:
                        self.r.reply(msg, f'✅ 已清除{label}。')
        return True

    def _cmd_story_recap(self, msg: IncomingMessage, arg: str, delete: bool = False) -> str:
        """「剧情回顾」：看伊菈在离开剧情时记下的小结；「删除回顾 编号」删掉不想被记住的。"""
        if msg.is_group:
            return '剧情回顾只在私聊里提供哦～'
        session_key = msg.session.as_text()
        store = self.r.store
        rows = story_recap.list_recaps(store, session_key)
        arg = str(arg or '').strip()
        if delete:
            if not arg.isdigit() or not 1 <= int(arg) <= len(rows):
                return '格式：伊菈删除回顾 编号（编号见「伊菈剧情回顾」；现在共 %d 份）' % len(rows) if rows \
                    else '现在没有可以删除的小结。'
            title = rows[int(arg) - 1].get('title') or '剧情'
            story_recap.delete_recap(store, session_key, int(arg))
            return self._plain_command_text(f'✅ 已删除「{title}」的小结，之后聊天不会再提到它。（原来的剧情对话仍保留在篇章里）')
        if not rows:
            return ('还没有留下小结的剧情。演完一段剧情（发「伊菈沉浸模式关」或「伊菈剧情模式关」）退出时，我会把它记下来。')
        if not arg:
            return self._plain_command_text(story_recap.format_list(rows))
        if not arg.isdigit() or not 1 <= int(arg) <= len(rows):
            return '编号不对，现在共 %d 份，发「伊菈剧情回顾」看列表。' % len(rows)
        row = rows[int(arg) - 1]
        lines = ['【「%s」的小结】' % (row.get('title') or '剧情'), str(row.get('summary') or '')]
        pending = story_recap.open_commitments(store, session_key, row['space_id'])
        if pending:
            lines.append('剧情里还没完成的约定：' + '；'.join(pending))
        if row.get('status') != 'ready':
            lines.append('（这是简略版，后台还在整理，过一会儿再看会更完整。）')
        return self._plain_command_text('\n'.join(lines))

    # ------------- 旁白（沉浸篇章里的 GM，见 runtime/narrator.py）-------------
    NARRATOR_MAX_DIRECTION = 200

    def _try_narrator(self, msg: IncomingMessage, text: str) -> bool:
        """旁白指令；不是旁白指令返回 False。只做私聊，且必须正处在沉浸篇章里。"""
        from ..runtime.narrator import AUTO_WORDS, HELP_TEXT
        arg = None
        if text in ('旁白',):
            arg = ''
        elif text.startswith('旁白 ') or text.startswith('旁白：') or text.startswith('旁白:'):
            arg = text[2:].lstrip(' ：:').strip()
        elif text in ('撤回旁白', '旁白撤回', '撤销旁白'):
            arg = '撤回'
        elif text == '剧情摘要':
            arg = None
        else:
            return False
        if msg.is_group:
            self.r.reply(msg, IMMERSION_GROUP_DENY.replace('沉浸模式', '旁白'))
            return True
        store = self.r.store
        session_key = msg.session.as_text()
        space = current_space(store, session_key)
        if (not self.r.config.get('narrator_enabled', True) or not self.r.config.get('immersion_enabled', True)):
            self.r.reply(msg, '旁白暂时没有开放哦。')
            return True
        if immersion_mod.get_card(store, session_key, space) is None:
            self.r.reply(msg, '旁白只在沉浸剧情里用，先发「伊菈沉浸模式开」吧。')
            return True

        if text == '剧情摘要':
            ledger = story_ledger.get_ledger(store, session_key, space)
            summary = str((ledger or {}).get('summary') or '').strip()
            scene = (ledger or {}).get('scene') or {}
            bits = [f'{label}{scene[key]}' for key, label in (('place', '地点：'), ('time', '时间：'), ('present', '在场：'))
                    if str(scene.get(key) or '').strip()]
            if not summary and not bits:
                self.r.reply(msg, '旁白还没有写过内容，也没有可摘要的故事。发「伊菈旁白 <想发生什么>」开始吧。')
            else:
                lines = ['【故事至今】' + (summary or '（对话还在积累，摘要稍后生成）')]
                if bits:
                    lines.append('【当前场景】' + '；'.join(bits))
                self.r.reply(msg, self._plain_command_text('\n'.join(lines)))
            return True

        if arg == '':
            used = story_ledger.quota_used(store, str(msg.sender_id))
            limit = int(self.r.config.get('narrator_daily_limit', 20) or 0)
            tail = f'\n今天已用 {used}/{limit} 次。' if limit > 0 else ''
            self.r.reply(msg, HELP_TEXT + tail)
            return True

        mode, direction = 'narrate', arg
        if arg == '撤回' or arg.startswith(('撤回', '撤销')):
            mode, direction = 'retract', ''
        elif arg.startswith(('重来', '重写')):
            mode, direction = 'redo', arg[2:].lstrip(' ：:，,').strip()
        elif arg.strip('。！!~ ') in AUTO_WORDS:
            mode, direction = 'auto', ''
        direction = immersion_mod.clean_text(direction)
        if len(direction) > self.NARRATOR_MAX_DIRECTION:
            self.r.reply(msg, f'要求太长啦，请控制在 {self.NARRATOR_MAX_DIRECTION} 字以内（现在 {len(direction)} 字）。')
            return True
        error = self.r.narrator.submit(msg, direction, mode)
        if error:
            self.r.reply(msg, error)
        elif mode != 'retract':
            self.r.reply(msg, '🎬 旁白构思中…')
        return True

    def _cmd_immersion_on(self, msg: IncomingMessage, title: str) -> str:
        session_key = msg.session.as_text()
        store = self.r.store
        with store.transaction():
            space = current_space(store, session_key)
            already = immersion_mod.get_card(store, session_key, space) is not None
            if not already:
                space = new_story(store, session_key, title[:80] or '沉浸剧情')
                immersion_mod.create_card(store, session_key, space)
            set_story_mode(store, session_key, msg.sender_id, True)
        if already:
            return '你已经在沉浸剧情里啦。发「伊菈沉浸状态」看看现在的设定。'
        return ('🎭 已进入沉浸模式。这是一段只属于我们的故事，经历和约定单独保存，不会混进日常聊天。\n'
                '先告诉我你在故事里是谁、我们在哪吧：\n'
                '「伊菈设定角色 内容」「伊菈设定场景 内容」「伊菈设定关系 内容」「伊菈设定约定 内容」（都可以不写，边演边补充也行）。\n'
                '你可以自由描写你的角色做了什么、周围的环境；我只决定我自己的言行。\n'
                '「伊菈沉浸模式关」暂停，「伊菈续接剧情」回到这段故事。')

    def _cmd_immersion_off(self, msg: IncomingMessage) -> str:
        session_key = msg.session.as_text()
        store = self.r.store
        with store.transaction():
            if immersion_mod.get_card(store, session_key, current_space(store, session_key)) is None:
                return '现在不在沉浸剧情里。'
            pause_story(store, session_key)
            set_story_mode(store, session_key, msg.sender_id, False)
        return ('✅ 已回到日常聊天，这段沉浸剧情先放着，发「伊菈续接剧情」可以接着演。\n'
                '这段故事我会记在心里，之后聊天也能想起来（发「伊菈剧情回顾」可以看我记下了什么）。')

    def _cmd_immersion_status(self, msg: IncomingMessage) -> str:
        session_key = msg.session.as_text()
        store = self.r.store
        space = current_space(store, session_key)
        card = immersion_mod.get_card(store, session_key, space)
        if card is None:
            return ('现在是日常聊天。发「伊菈沉浸模式开」可以扮演自己设定的角色，和我一起演一段故事。\n'
                    '想回到之前的沉浸剧情，发「伊菈剧情篇章」看编号，再发「伊菈续接剧情 编号」。')
        fields = immersion_mod.fields_of(card)
        lines = ['【沉浸剧情】']
        for index, row in enumerate(list_stories(store, session_key), 1):
            if row.get('space_id') == space:
                lines.append(f'当前篇章 {index} · ' + str(row.get("title") or ""))
                break
        lines.append('本篇使用独立记忆。发「伊菈剧情进度 物品/去向/待办 内容」记录进度，发「伊菈回日常」暂停。')
        for key in immersion_mod.FIELD_ORDER:
            name = immersion_mod.FIELDS[key][0]
            lines.append(f'· {name}：{fields[key] if key in fields else "（未设定）"}')
        cfg = self.r.config
        if cfg.get('immersion_affection_enabled', True):
            scale = float(cfg.get('immersion_affection_scale', 0.5) or 0)
            lines.append(f'· 好感：剧情里的互动也会累积好感（折算为日常的 {scale:g} 倍）；亲昵程度仍按你们现在的关系来。')
        else:
            lines.append('· 好感：剧情里的互动不累积好感；亲昵程度仍按你们现在的关系来。')
        lines.append('指令：伊菈设定角色 内容 | 伊菈设定场景 内容 | 伊菈设定关系 内容 | 伊菈设定约定 内容 | 伊菈沉浸模式关 | 伊菈续接剧情')
        return self._plain_command_text('\n'.join(lines))

    def _active_story_sessions(self) -> list[str]:
        """当前处于剧情的会话：开关为真的 + 空间停在 story:* 的（两者取并集去重）。"""
        sessions = set(list_story_mode_sessions(self.r.store))
        for key, val in self.r.store.settings_with_prefix(SPACE_PREFIX):
            if str(val or '').startswith('story:'):
                sessions.add(key[len(SPACE_PREFIX):])
        return sorted(sessions)

    def _cmd_story_mode_list(self, msg: IncomingMessage) -> str:
        active_sessions = self._active_story_sessions()
        if not active_sessions:
            return '目前没有会话开启「剧情探索模式」（全部处于默认日常模式）。'
        lines = [f'【剧情探索模式 · 已开启会话（共 {len(active_sessions)} 个）】']
        for skey in active_sessions[:40]:
            if ':private:' in skey:
                uid = skey.rsplit(':', 1)[-1]
                alias = aliases.get(self.r.store, uid)
                suffix = f'（{alias}）' if alias else ''
                lines.append(f'  · 私聊 {uid}{suffix} [{skey}]')
            else:
                gid = skey.rsplit(':', 1)[-1]
                lines.append(f'  · 群聊 {gid} [{skey}]')
        if len(active_sessions) > 40:
            lines.append(f'  ……还有 {len(active_sessions) - 40} 个会话')
        return self._plain_command_text('\n'.join(lines))

    def _cmd_story_mode_reset(self, msg: IncomingMessage, arg: str) -> str:
        target = str(arg or '').strip()
        users = list_story_mode_users(self.r.store)
        current_key = msg.session.as_text()
        if target in ('', '全部', 'all', 'ALL'):
            reset_sessions: set[str] = set()
            with self.r.store.transaction():
                # 1) 清遗留的用户级开关（旧版本按人全局生效的键）
                for uid in users:
                    set_story_mode(self.r.store, '', uid, None)
                # 2) 清全部会话级开关
                for key, _ in self.r.store.settings_with_prefix('story_mode:'):
                    self.r.store.set_setting(key, '')
                    reset_sessions.add(key[len('story_mode:'):])
                # 3) 把所有停在 story:* 的会话退回日常（不删原始聊天）
                for key, val in self.r.store.settings_with_prefix(SPACE_PREFIX):
                    if str(val or '').startswith('story:'):
                        skey = key[len(SPACE_PREFIX):]
                        pause_story(self.r.store, skey)
                        reset_sessions.add(skey)
                # 4) 保底：当前会话一定回日常
                pause_story(self.r.store, current_key)
                reset_sessions.add(current_key)
            return (f'✅ 已重置全部 {len(reset_sessions)} 个会话的剧情模式，'
                    f'并清理了 {len(users)} 条旧用户开关记录（所有会话均已回到日常模式）')
        if not target.isdigit():
            return '格式：伊菈剧情模式重置 <QQ号>，或「伊菈剧情模式重置 全部」'
        target_sessions: set[str] = set()
        with self.r.store.transaction():
            # 1) 清该 QQ 的遗留用户级开关
            set_story_mode(self.r.store, '', target, None)
            # 2) 找这个 QQ 的私聊会话（开关表 + 空间表）
            for key, _ in self.r.store.settings_with_prefix('story_mode:'):
                skey = key[len('story_mode:'):]
                if ':private:' in skey and skey.rsplit(':', 1)[-1] == target:
                    target_sessions.add(skey)
            for key, val in self.r.store.settings_with_prefix(SPACE_PREFIX):
                skey = key[len(SPACE_PREFIX):]
                if (str(val or '').startswith('story:') and ':private:' in skey
                        and skey.rsplit(':', 1)[-1] == target):
                    target_sessions.add(skey)
            # 3) 只动这个 QQ 的私聊会话，绝不误伤操作者当前所在会话
            for skey in sorted(target_sessions):
                self.r.store.set_setting('story_mode:' + skey, '')
                pause_story(self.r.store, skey)
        return f'✅ 已重置 QQ {target} 的私聊剧情模式（{len(target_sessions)} 个私聊会话已回到日常模式）'

    # ------------- 私聊关系（galgame）-------------
    def _cmd_relation(self, msg: IncomingMessage) -> str:
        """"关系"：只给阶段名和她的一句感受，不给数字（避免变成刷分攻略）。"""
        rel = getattr(self.r, 'relationship', None)
        if msg.is_group:
            return '这种事……要悄悄私聊我才肯讲啦，当着大家的面我才不好意思说呢。'
        if rel is None or not rel.enabled():
            return '嗯？你想问我什么呀？'
        if rel.is_exempt(msg.sender_id):
            return '你是我的主人呀，这还用问的嘛，真是的～'
        return rel.feeling(msg.sender_id)

    def _cmd_relation_admin(self, msg: IncomingMessage, text: str) -> str:
        rel = self.r.relationship
        if text in ('好感度开', '好感度关'):
            on = text.endswith('开')
            self._save_and_reload({'galgame_enabled': on})
            return '✅ 悄悄话里的好感这块，' + ('开啦。' if on else '关了哦。')
        if text in ('好感度影子开', '好感度影子关'):
            on = text.endswith('开')
            self._save_and_reload({'galgame_shadow': on})
            return ('✅ 影子模式开：心里记个账，但先不真当回事。' if on
                    else '✅ 影子模式关：这下评出来的，我就真往心里去咯。')
        parts = text.split()
        if parts[0] == '关系详情' and len(parts) == 2:
            return rel.describe(parts[1])
        if parts[0] == '关系重置' and len(parts) == 2:
            rel.reset(parts[1])
            return f'✅ 跟 {parts[1]} 的关系我归零了哦（来往的记录还留着）。'
        if parts[0] == '关系设置' and len(parts) == 3 and parts[2].isdigit():
            return '✅ ' + rel.force_stage(parts[1], int(parts[2]))
        return '这么用: 伊菈关系详情 <QQ> | 伊菈关系设置 <QQ> <0-5> | 伊菈关系重置 <QQ>'

    # ------------- 主人 -------------
    # 「切换模型」已删除：早期「智慧伊菈模式」的快速/推理双模型早就名存实亡，
    # 现在模型由渠道决定（掉线时在渠道间按稳定性切换），模型池与它对不上了。

    def _cmd_global_passive(self, msg: IncomingMessage, on: bool) -> str:
        self._save_and_reload({'passive_enabled': on})
        return '✅ 好，我开始到处搭话回应啦。' if on else '🔕 好，我安静一会儿，不接话了。'

    def _cmd_global_active(self, msg: IncomingMessage, on: bool) -> str:
        self._save_and_reload({'active_enabled': on})
        return '✅ 好，我自己也会主动凑上去聊啦。' if on else '🔕 好，我不主动开口了，等你叫我。'

    def _cmd_private(self, msg: IncomingMessage, on: bool) -> str:
        self._save_and_reload({'private_enabled': on})
        return '✅ 好，私聊也能找我咯。' if on else '🔕 好，私聊先不开了哦。'

    def _cmd_reset_context(self, msg: IncomingMessage) -> str:
        key = msg.session.as_text()
        activity = getattr(self.r, 'message_activity', None)
        if activity is not None:
            activity.clear(key)
        self.r.store.clear_turns(key)
        live = getattr(self.r, 'live_context', None)
        if live is not None:
            clear = getattr(live, 'clear', None) or getattr(live, 'clear_session', None)
            if callable(clear):
                clear(key)
        images = getattr(self.r, 'images', None)
        if images is not None and hasattr(images, 'clear_session'):
            images.clear_session(key)
        turns = getattr(self.r, 'private_turns', None)
        if turns is not None and hasattr(turns, 'clear_session'):
            turns.clear_session(key)
        return '✅ 已清空当前会话上下文（不影响已保存的长期记忆）'

    @plugin_config.config_locked
    def _cmd_reload(self, msg: IncomingMessage) -> str:
        """重新读盘并热更新：配置 / 角色设定 / 世界书 / 语音 / 静默 / 记忆。

        以前漏了记忆、静默、语音三个组件，而且解析失败时照样回「✅ 已重载」——
        用户以为配好了，实际是最容易踩的坑（2026-11-03 审查发现）。
        """
        error = ''
        reload_fn = getattr(self.r, 'reload_config', None)
        if callable(reload_fn):
            error = reload_fn() or ''
        self.r.prompt_builder.set_role_prompt(self.r.load_role_prompt())
        reload_scenes = getattr(self.r, 'reload_scene_prompts', None)
        if callable(reload_scenes):
            try:
                reload_scenes()
            except (OSError, UnicodeError):
                return '⚠ 场景补充文件读取失败，保留原场景设定；请检查文件编码和读取权限。'
        self.r.worldbook.load()
        if self.r.gateway:
            self.r.gateway.reload(self.r.config)
        if error:
            return error + '\n（其它的我都照现在内存里的配置重读过了；硬盘上的文件没动哦。）'
        return '✅ 都重新读过一遍啦：配置、我的设定、世界书、权限、群额度、记忆、闹脾气记录、还有嗓子。'

    @plugin_config.config_locked
    def _cmd_trigger_add(self, msg: IncomingMessage, arg: str) -> str:
        arg = arg.strip()
        if not arg:
            return '格式是「伊菈添加触发词 <词>」哦。'
        triggers = list(self.r.config.get('triggers', []))
        if arg not in triggers:
            triggers.append(arg)
            self._save_and_reload({'triggers': triggers})
        return f'✅ 现在叫我可以用这些词咯: {", ".join(self.r.config.get("triggers", []))}'

    @plugin_config.config_locked
    def _cmd_trigger_del(self, msg: IncomingMessage, arg: str) -> str:
        arg = arg.strip()
        if not arg:
            return '格式是「伊菈删除触发词 <词>」哦。'
        triggers = [t for t in self.r.config.get('triggers', []) if t != arg]
        self._save_and_reload({'triggers': triggers})
        return f'✅ 现在能叫我的词: {", ".join(triggers) or "（就剩默认的「伊菈」啦）"}'

    def _cmd_worldbook_toggle(self, msg: IncomingMessage, on: bool) -> str:
        self._save_and_reload({'worldbook_enabled': on})
        return '✅ 世界书开啦，碰到关键词我才去翻。' if on else '🔕 世界书关上了哦。'

    def _cmd_worldbook_reload(self, msg: IncomingMessage) -> str:
        self.r.worldbook.load()
        return f'✅ 世界书重新读好啦，一共 {len(self.r.worldbook.entries)} 条。'

    def _cmd_emote_toggle(self, msg: IncomingMessage, on: bool) -> str:
        self._save_and_reload({'emote_enabled': on})
        self.r.renderer.config = self.r.config
        return '✅ 立绘开啦，我会给你变表情的～' if on else '🔕 立绘先收起来咯。'

    def _cmd_image_toggle(self, msg: IncomingMessage, on: bool) -> str:
        self._save_and_reload({'image_enabled': on})
        images = getattr(self.r, 'images', None)
        if images is not None:
            images.config = self.r.config
        return '✅ 好，群里发图我会认真看的～' if on else '🔕 好，图我先不看了，省着点用。'

    # ------------- 自动同意好友 -------------
    def _cmd_friend_auto_toggle(self, msg: IncomingMessage, on: bool) -> str:
        cfg = self.r.config
        if on and not str(cfg.get('llbot_webui_token') or '').strip():
            return ('先把 LLBot 的网页密码填上再开嘛：面板里改 llbot_webui_token，'
                    '或者在 config.json 写 llbot_webui_token（出厂默认是 123456）。')
        self._save_and_reload({'friend_auto_accept': on})
        acceptor = getattr(self.r, 'friend_accept', None)
        if acceptor is not None:
            acceptor.config = self.r.config
        if not on:
            return '🔕 好，不自动加好友了哦。'
        return ('✅ 好，开始自动加好友啦：每 %d 秒我去问一次 LLBot，只收普通的申请。'
                '被 QQ 标成风险号的那些，还得你自己点哦。' % int(acceptor._interval() if acceptor else 120))

    def _cmd_friend_auto_status(self, msg: IncomingMessage) -> str:
        acceptor = getattr(self.r, 'friend_accept', None)
        if acceptor is None:
            return '自动加好友这块还没准备好呢。'
        acceptor.config = self.r.config
        return acceptor.status_text()

    def _cmd_friend_auto_check(self, msg: IncomingMessage) -> str:
        acceptor = getattr(self.r, 'friend_accept', None)
        if acceptor is None:
            return '自动加好友这块还没准备好呢。'
        acceptor.config = self.r.config
        try:
            approved = acceptor.run_once()
        except Exception as exc:  # noqa: BLE001 - 检查失败要说清楚原因
            return '❌ 查了下没成：%s: %s\n（看看 LLBot 开着没、llbot_webui_url 和密码对不对嘛）' % (
                type(exc).__name__, exc)
        if not approved:
            return '这一圈没有在等着加的普通好友申请呢。'
        names = '、'.join('%s(%s)' % (item['nick'] or '未知', item['uin'] or '?') for item in approved)
        return '✅ 收下 %d 个好友啦：%s' % (len(approved), names)

    def _cmd_export_memory(self, msg: IncomingMessage) -> str:
        """导出四层记忆：一份人可读的文本 + 一个自洽的数据库快照。

        产物落在 **state 目录**的「导出」子文件夹。服务器上就是：

            <OlivOS根>/plugin/data/newGeYi/导出/

        拷走那个文件夹即可。注意**没有** `data/` 这一层——
        `get_state_dir()` 只在 `GEYI_DATA_DIR` override 时才走 `state/data`，
        正常部署就是 `plugin/data/newGeYi/`。

        快照走 SQLite 的在线备份 API（`store.snapshot_to`），
        所以**自动包含 WAL 里还没落盘的最新写入**——比手工拷 .sqlite3 安全。
        """
        gateway = getattr(self.r, 'gateway', None)
        channel = gateway.current_summary() if gateway is not None else ''
        try:
            result = export_memory(
                self.r.store, self.r.config,
                worldbook=getattr(self.r, 'worldbook', None),
                channel=channel,
            )
        except Exception as exc:  # noqa: BLE001 - 导出失败不该把插件带崩
            return f'❌ 导出没弄成呢：{exc}'
        return result['summary'] + '\n（里头有群里的原话和真的 QQ 号哦，要拿出去之前记得先遮一遮，不然很危险的。）'

    def _cmd_load_emotes(self, msg: IncomingMessage, arg: str) -> str:
        arg = arg.strip()
        if not arg:
            return '格式是「伊菈加载表情包 <文件夹路径>」哦。'
        copied = self.r.renderer.setup_emotes(arg)
        total = len(self.r.renderer.emote_table)
        tip = ''
        if copied < total:
            tip = ('\n（整合包里的文件名要是跟立绘名字对不上，就去 '
                   'data/emotes.json 给对应那条写上 file，再来一次嘛）')
        return f'收好 {copied}/{total} 张表情啦\n从这儿拿的: {arg}{tip}'

    def _cmd_emote_reload(self, msg: IncomingMessage) -> str:
        count = self.r.renderer.reload_emotes()
        loaded, _lines = self.r.renderer.emote_status()
        return f'✅ 表情表重新读好啦：{count} 条，其中 {loaded} 张图到位了。'

    def _cmd_emote_status(self, msg: IncomingMessage) -> str:
        loaded, lines = self.r.renderer.emote_status()
        total = len(self.r.renderer.emote_table)
        on = '开' if self.r.config.get('emote_enabled', True) else '关'
        dirs = '\n'.join(f'  {path}' for path in self.r.renderer.emote_locations())
        # 装好的不逐条列（21 行太吵），只报缺的
        missing = [line.strip() for line in lines if line.strip().startswith('[--]')]
        parts = [
            '--- 表情包的情况 ---',
            f'表情开关: {on} | 备好了 {loaded}/{total}',
            self.r.renderer.emote_budget(msg.session.as_text()),
            self.extra_commands.status_reason(msg),
            '自动发表情得看冷却、每小时上限和最近有没有刚发过；你手动预览是单独算的，每个会话 15 秒才给看一张。',
            f'从这些地方找:\n{dirs}',
        ]
        if missing:
            parts.append('缺的图:\n  ' + '\n  '.join(missing))
        return '\n'.join(parts)

    # ------------- 群管理员 -------------
    def _cmd_group_passive(self, msg: IncomingMessage, on: bool) -> str:
        key = f'group_passive:{msg.session.as_text()}'
        self.r.store.set_setting(key, '1' if on else '0')
        return '✅ 这个群里我开始接话啦。' if on else '🔕 这个群我先安静着，不接话了。'

    def _cmd_group_active(self, msg: IncomingMessage, on: bool) -> str:
        key = f'group_active:{msg.session.as_text()}'
        self.r.store.set_setting(key, '1' if on else '0')
        if on and getattr(self.r, 'attention', None) is not None:
            # 重新打开本群主动 = 手工清零「连续没人接话」的连击与退避，
            # 否则被停止过的群（连击到上限）永远开不回来
            self.r.attention.reset_group(msg.session.as_text())
        return '✅ 这个群我也会主动凑上来聊咯。' if on else '🔕 这个群我不主动开口了哦。'

    def _cmd_group_background_set(self, msg: IncomingMessage, arg: str) -> str:
        arg = arg.strip()
        if not arg:
            return '格式是「伊菈设置群背景 <文本>」哦。'
        self.r.store.set_background(msg.session.as_text(), arg)
        return '✅ 这个群的背景我记下啦。'

    def _cmd_group_background_view(self, msg: IncomingMessage) -> str:
        bg = self.r.store.get_background(msg.session.as_text())
        return f'这个群的背景是这样的:\n{bg}' if bg else '这个群还没告诉我背景呢。'

    def _other_ai_receipt(self, session_key: str, text: str) -> str:
        masked = group_other_ai.mask_other_ai_names(
            text, self.r.store, session_key, protected_re=None)
        return escape_message_text(masked)

    def _cmd_private_active_consent(self, msg: IncomingMessage, command: str) -> None:
        session_key = msg.session.as_text()
        key = KEY_CONSENT + session_key
        try:
            if command == '主动私聊状态':
                value = self.r.store.get_setting(key, '')
            else:
                allowed = command == '允许主动私聊'
                service = getattr(self.r, 'private_active', None)
                value = '1' if allowed else '0'
                if service is None:
                    self.r.store.set_setting(key, value)
                else:
                    service.set_consent(session_key, allowed)
        except Exception:
            logger.exception('保存或读取主动私聊设置失败')
            self.r.reply(msg, '暂时无法读取或更新主动私聊设置，请稍后重试。')
            return
        label = {'1': '已允许', '0': '已关闭'}.get(
            value, '默认（好感到了心动及以上，她偶尔会主动来找你；不想被打扰就发「伊菈关闭主动私聊」）')
        suffix = '。当前机器人没有启用主动私聊。' if not self.r.config.get('private_active_enabled') else '。'
        if self.r.config.get('private_active_enabled'):
            service = getattr(self.r, 'private_active', None)
            planner = getattr(service, 'planner', None)
            profile_error = getattr(planner, 'profile_error', None)
            if callable(profile_error):
                error = profile_error()
                if error:
                    suffix += '角色资料未就绪：' + error
        self.r.reply(msg, '本私聊的主动搭话偏好：' + label + suffix)

    def _cmd_group_other_ai(self, msg: IncomingMessage, arg: str) -> str:
        """本群「其他 AI」名单维护：添加 <QQ> <昵称> | 删除 <QQ> | 列表 | 清空。

        添加即启用、清空/删空即停用；名单只存 QQ+昵称，按会话隔离。
        权限（群管/骰主）和私聊指路在 _dispatch 里判，这里只管格式与读写。
        """
        session_key = msg.session.as_text()
        action, _, rest = arg.partition(' ')
        action = action.strip()
        rest = rest.strip()
        if not action or action == '列表':
            entries = group_other_ai.load_entries(self.r.store, session_key)
            if not entries:
                return (f'本群{OTHER_AI_CMD}名单是空的。\n'
                        f'添加：伊菈{OTHER_AI_CMD} 添加 <QQ> <昵称>')
            lines = [f'本群{OTHER_AI_CMD}名单（{len(entries)} 个）：']
            lines.extend(f'{index}. {entry["nickname"]}（{entry["qq"]}）'
                         for index, entry in enumerate(entries, 1))
            return self._other_ai_receipt(session_key, '\n'.join(lines))
        if action == '清空':
            if rest:
                return f'格式：伊菈{OTHER_AI_CMD} 清空'
            removed = group_other_ai.clear_entries(self.r.store, session_key)
            if removed is None:
                return '⚠️ 名单清空失败，稍后再试试。'
            if not removed:
                return f'本群{OTHER_AI_CMD}名单本来就是空的。'
            return f'✅ 已清空本群其他AI名单（{removed} 个）。'
        if action == '添加':
            parts = rest.split(maxsplit=1)
            if len(parts) != 2:
                return f'格式：伊菈{OTHER_AI_CMD} 添加 <QQ> <昵称>'
            qq = group_other_ai.normalize_qq(parts[0])
            if not qq:
                return (f'QQ 号要填 {group_other_ai.QQ_MIN_LEN}-{group_other_ai.QQ_MAX_LEN} 位数字哦，'
                        f'例如：伊菈{OTHER_AI_CMD} 添加 123456789 小星')
            nickname = group_other_ai.normalize_nickname(parts[1])
            if not nickname:
                return (f'昵称要 {group_other_ai.NAME_MIN_LEN}-{group_other_ai.NAME_MAX_LEN} 个字符，'
                        '且不能带换行或控制字符哦～')
            status = group_other_ai.add_entry(self.r.store, session_key, qq, nickname)
            if status is None:
                return '⚠️ 名单保存失败，稍后再试试。'
            action_label = '更新其他AI昵称' if status == 'updated' else '登记其他AI'
            return self._other_ai_receipt(session_key, f'✅ 已{action_label}：{nickname}（{qq}）')
        if action == '删除':
            qq = group_other_ai.normalize_qq(rest)
            if not qq:
                return f'格式：伊菈{OTHER_AI_CMD} 删除 <QQ>'
            status = group_other_ai.remove_entry(self.r.store, session_key, qq)
            if status is None:
                return '⚠️ 名单保存失败，稍后再试试。'
            if status == 'missing':
                return f'未登记 {qq} 哦。'
            return f'✅ 已删除其他AI登记：{qq}'
        return (f'「伊菈{OTHER_AI_CMD}」用法：\n'
                f'伊菈本群其他AI 添加 <QQ> <昵称> | 伊菈本群其他AI 删除 <QQ> | 伊菈本群其他AI 列表 | 伊菈本群其他AI 清空\n'
                '登记过的机器人发言不会再触发我，我回复里的名字也会被断开。')

    def _cmd_ai_filter(self, msg: IncomingMessage, arg: str) -> str:
        """本群「其他 AI」过滤档位：高/低/关（默认高，兼容升级前行为）。"""
        session_key = msg.session.as_text()
        mode = group_other_ai.normalize_mode(arg)
        if not arg:
            current = group_other_ai.get_mode(self.r.store, session_key)
            label = group_other_ai.MODE_LABELS.get(current, current)
            return (f'本群其他AI过滤模式：{label}\n'
                    f'{AI_FILTER_DESC.get(current, "")}\n'
                    f'切换：伊菈{AI_FILTER_CMD} 高/低/关')
        if not mode:
            return AI_FILTER_USAGE
        if not group_other_ai.set_mode(self.r.store, session_key, mode):
            return '⚠️ 过滤模式保存失败，稍后再试试。'
        label = group_other_ai.MODE_LABELS.get(mode, mode)
        return f'✅ 本群其他AI过滤模式已设为：{label}\n{AI_FILTER_DESC.get(mode, "")}'

    # ------------- 伴生原声语音 -------------
    def _cmd_voice_status(self, msg: IncomingMessage) -> str:
        vm = getattr(self.r, 'voice_manager', None)
        if vm is None:
            return '我的嗓子这会儿还没准备好呢。'
        return vm.get_status_report()

    def _cmd_voice_test(self, msg: IncomingMessage, arg: str = '') -> str:
        vm = getattr(self.r, 'voice_manager', None)
        if vm is None:
            return '我的嗓子这会儿还没准备好呢。'

        from ..voice.presets import normalize_emotion, get_random_preset
        parts = arg.strip().split(maxsplit=1)
        if len(parts) == 0:
            emotion = "日常"
            japanese_text = get_random_preset(emotion)
        elif len(parts) == 1:
            emotion = normalize_emotion(parts[0])
            japanese_text = get_random_preset(emotion)
        else:
            emotion = normalize_emotion(parts[0])
            japanese_text = parts[1].strip()

        self.r.reply(msg, f"正在让本机帮我把这句录出来 [{emotion}|{japanese_text}]，等我一下下～")

        def _worker():
            group_id = str(msg.session.target_id) if msg.is_group else ""
            sender_name = msg.sender_name
            cq, info = vm.client.synthesize(
                japanese_text,
                emotion,
                group_id=group_id,
                sender_name=sender_name,
                # 运维手动测试：无视熔断窗口硬试，否则网关刚挂时会直接回「离线保护期」
                force=True,
            )
            b64 = info.get("base64")
            if not b64 and cq:
                m = re.search(r'base64://([A-Za-z0-9+/=]+)', cq)
                if m:
                    b64 = m.group(1)

            if b64:
                vm.note_probe_result(True)
                sess_type = 'group' if msg.is_group else 'private'
                sent = vm.send_voice_message(sess_type, msg.session.target_id, b64, event=msg.event)
                if not sent:
                    self.r.reply(msg, "❌ 声音没送出去呢（底下那层没理我）。")
            else:
                # 只有网关真的不可用才把状态翻成离线（业务类错误不该触发降级通知）
                if not vm.client.health_cached()[0]:
                    vm.note_probe_result(False, str(info.get('error') or '测试合成失败'))
                err = info.get('error', '未知错误')
                self.r.reply(msg, f"❌ 这句没录成呢: {err}")

        threading.Thread(target=_worker, daemon=True).start()
        return ""

    def _cmd_voice_toggle(self, msg: IncomingMessage, enable: bool) -> str:
        self._save_and_reload({'voice_enabled': enable})
        if hasattr(self.r, 'voice_manager'):
            self.r.voice_manager.reload(self.r.config)
        return f"✅ 好，{'我说话会带上声音啦' if enable else '先不出声了哦'}～"

    @plugin_config.config_locked
    def _cmd_voice_reload(self, msg: IncomingMessage) -> str:
        reload_fn = getattr(self.r, 'reload_config', None)
        if callable(reload_fn):
            error = reload_fn()
            if error:
                return str(error)
        if hasattr(self.r, 'voice_manager'):
            self.r.voice_manager.reload(self.r.config)
        return "✅ 嗓子的配置和那些现成的词我都重新读过啦。"

    def _story_switch_allowed(self, msg: IncomingMessage) -> bool:
        """群聊切换共享篇章的权限：骰主或本群管理员。私聊永远是本人自己的空间。"""
        if not msg.is_group:
            return True
        perm = getattr(self.r, 'permissions', None)
        if perm is None:
            return False
        try:
            if perm.is_master(msg):
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            return bool(perm.is_group_admin(msg))
        except Exception:  # noqa: BLE001
            return False

    # ------------- 分发 -------------
    _OWNER_CMD_EXACT = {
        '全局被动开', '全局被动关', '开启私聊', '关闭私聊',
        '私聊用量', '私聊触发词开', '私聊触发词关',
        '休眠状态', '休眠开', '休眠关', '休眠重置',
        '重置上下文', '重载设定', '世界书开', '世界书关', '世界书重载',
        '好感度开', '好感度关', '好感度影子开', '好感度影子关',
        '立绘状态', '立绘重载', '开启立绘', '关闭立绘', '表情列表',
        '表情包状态', '表情包重载', '开启表情包', '关闭表情包',
        '主动搭话开', '主动搭话关',
        '图片理解开', '图片理解关',
        '语音状态', '开启语音', '关闭语音', '语音重载', '测试语音',
        '渠道',
        '渠道状态', '记忆状态', '导出记忆', '搭话观察',
        '赞助名单', '群聊记忆列表', '称呼列表', '剧情模式列表',
        '解除静默', '解除本群静默', '静默列表', '测试通知', '通知测试',
        '面板',
        '自动好友开', '自动好友关', '自动好友状态', '自动好友检查',
        '搭话影子开', '搭话影子关',
        '切换模型',
    }
    _OWNER_CMD_PREFIX = (
        '添加触发词 ', '删除触发词 ', '加载立绘 ', '加载表情包 ', '设置key ', '切换 ', '切换模型 ',
        '测试语音 ', '解除静默 ', '预览表情 ',
        '关系详情 ', '关系设置 ', '关系重置 ',
        '赞助加 ', '赞助续 ', '赞助删 ',
        '休眠时间 ',
        '群聊记忆重置 ',
        '称呼重置 ',
        '剧情模式重置 ',
    )

    @classmethod
    def _is_owner_cmd(cls, text: str) -> bool:
        if text in cls._OWNER_CMD_EXACT:
            return True
        return any(text.startswith(p) for p in cls._OWNER_CMD_PREFIX)

    def _feature(self, name):
        instance = getattr(self.r, 'instance', None)
        return instance is None or name in instance.features

    def try_handle(self, msg: IncomingMessage) -> bool:
        """命令入口：任何异常都不能把用户的消息吞掉（既不回复也不报错）。"""
        try:
            press = getattr(self.r, 'press', None)
            if press is not None and self._feature('press') and press.handle(msg):
                return True
            return self._dispatch(msg)
        except plugin_config.ConfigWriteBlocked as exc:
            logger.warning('配置写盘被拒绝：%s', exc)
            self.r.reply(msg, '⚠ 这次没写进去哦：%s' % exc)
            return True
        except Exception:  # noqa: BLE001 - 命令出错退回聊天流程，别整条消息消失
            logger.exception('命令处理失败：%r', (getattr(msg, 'text', '') or '')[:60])
            return False

    def _dispatch(self, msg: IncomingMessage) -> bool:
        # 功能命令必须从原始消息的“伊菈”开始。@、点命令、参数中的名字都不能代替。
        # 仅忽略首尾空白；正文、@或其他前置内容都不能代替角色名。
        raw_text = str(msg.text or '').strip()
        prefix = getattr(getattr(self.r, 'instance', None), 'prefix', '伊菈')
        if self._feature('daily') and any(title in raw_text for title in ('斗图榜', '字数榜', '消息榜', '闲人榜')):
            from ..runtime.daily_report import BOARD_QUERY
            query = (getattr(msg, 'raw_text', '') or raw_text).strip()
            pattern = BOARD_QUERY.pattern.replace('伊菈', re.escape(prefix))
            match = re.fullmatch(pattern, query)
            if match and (msg.is_group or raw_text.startswith(prefix)):
                if getattr(msg, 'sender_is_bot', False):
                    return True
                service = getattr(self.r, 'daily_report', None)
                try:
                    result = service.board(msg, match) if service else '日报服务尚未启动。'
                    if result:
                        self.r.reply(msg, result)
                    if result and result.startswith('[CQ:image') and service:
                        self._trim_reports(service.state_dir.parent)
                except Exception:
                    logger.exception('日报榜单查询失败')
                return True
        if not raw_text.startswith(prefix):
            return False
        text = raw_text[len(prefix):].lstrip(' \t\r\n：:').strip()
        if not text:
            return False

        text = re.sub(r'^(本群被动|本群主动|本群日报|剧情模式)\s+([开关])$', r'\1\2', text)
        text = {
            '我的记忆': '记忆', '查看记忆': '记忆', '今日用量': '用量', '查看状态': '状态',
            '渠道状态': '渠道', '面板地址': '面板', '查看群背景': '群背景',
            '本群被动开': '被动开', '本群被动关': '被动关',
            '本群主动开': '主动开', '本群主动关': '主动关',
        }.get(text, text)
        if text.startswith('切换渠道 '):
            text = '切换 ' + text[len('切换渠道 '):]

        p = self.r.permissions
        if self._feature('daily') and text in ('日报状态', '本群日报状态', '本群日报开', '本群日报关', '日报开', '日报关'):
            service = getattr(self.r, 'daily_report', None)
            self.r.reply(msg, service.command(msg, text) if service is not None
                         else '日报服务尚未初始化，请检查 OlivOS 日志后重载插件。')
            return True
        deny = '这个呀，只有我家主人和骰主能动哦，你就别惦记啦～'
        is_master = p.is_master(msg)

        # 骰主/主人命令：未授权者一律明确拒绝，不再落入聊天流程
        if self._is_owner_cmd(text) and not is_master:
            self.r.reply(msg, deny)
            return True

        if str(msg.text or '').strip().startswith(prefix + '生活') and text.startswith('生活'):
            # 生活管理也只走经过转义的纯文本。
            if not self._feature("life"):
                return False
            self.r.reply(msg, escape_message_text(self.r.life.command(msg, text[2:].strip())))
            return True

        extra = self.extra_commands.handle(msg, text)
        if extra is not None:
            self.reply_card(msg, extra)
            return True

        if self._dispatch_private_controls(msg, text, is_master, p):
            return True
        if self._dispatch_public_menu(msg, text, p):
            return True
        if self._dispatch_user_memory(msg, text):
            return True
        if self._dispatch_story(msg, text):
            return True
        if self._dispatch_group_controls(msg, text, is_master, p, deny):
            return True
        # 骰主/主人命令
        if not is_master:
            return False  # 未授权且未命中公开命令 -> 继续走聊天流程
        if self._dispatch_owner_accounts(msg, text):
            return True
        if self._dispatch_owner_rest(msg, text):
            return True
        if self._dispatch_owner_memory(msg, text):
            return True
        if self._dispatch_owner_settings(msg, text):
            return True
        if self._dispatch_owner_media(msg, text):
            return True
        return False

    def _dispatch_private_controls(self, msg, text, is_master, p) -> bool:
        # 私聊陪伴节奏由会话参与者控制，不影响其它私聊或群聊。
        if text in ('清空上下文', '清除上下文'):
            if msg.is_group and not (is_master or p.is_group_admin(msg)):
                self.r.reply(msg, '群聊里只有群管或骰主才能清空上下文哦～')
                return True
            self.r.reply(msg, self._cmd_reset_context(msg))
            return True
        if text in ('允许主动私聊', '关闭主动私聊', '主动私聊状态'):
            if msg.is_group:
                self.r.reply(msg, '这个设置请在私聊里调整。')
            elif not msg.sender_is_bot and msg.sender_id and msg.sender_id == msg.session.target_id:
                self._cmd_private_active_consent(msg, text)
            return True
        if not msg.is_group and text in ('暂时安静', '恢复陪聊', '陪聊状态'):
            key = msg.session.as_text()
            quiet_key = 'private_companion:quiet:' + key
            if text == '暂时安静':
                self.r.store.set_setting(quiet_key, '1')
                self.r.reply(msg, '好，我先安静陪着你。发「伊菈恢复陪聊」我再接话。')
            elif text == '恢复陪聊':
                self.r.store.set_setting(quiet_key, '')
                self.r.reply(msg, '好，我回来啦。')
            else:
                quiet = str(self.r.store.get_setting(quiet_key) or '') == '1'
                mode = str(self.r.store.get_setting('private_companion:mode:' + key)
                           or self.r.config.get('private_companion_mode', 'natural'))
                self.r.reply(msg, f'当前状态：{"安静" if quiet else "陪聊中"}；模式：{mode}。')
            return True
        if not msg.is_group and text.startswith('陪聊模式 '):
            mode = text[len('陪聊模式 '):].strip()
            aliases = {'热情': 'warm', '自然': 'natural', '专注': 'focused'}
            mode = aliases.get(mode, '')
            if not mode:
                self.r.reply(msg, '可选模式：热情、自然、专注。')
            else:
                self.r.store.set_setting('private_companion:mode:' + msg.session.as_text(), mode)
                self.r.reply(msg, f'陪聊模式已设为「{ {"warm": "热情", "natural": "自然", "focused": "专注"}[mode] }」。')
            return True
        return False

    def _dispatch_public_menu(self, msg, text, p) -> bool:
        # 公共命令
        if text == '菜单':
            self.send_menu(msg)
            return True
        from ..presentation.departments import CARDS, STATS, sections
        if text in (CARDS, STATS):
            visible = self._shrimp_visible(msg)
            if text == CARDS and not self._feature('cards'):
                return False
            content = sections(text, self._directory_state(text, visible))
            if not content:
                return False
            image = self.menu_image(visible, text)
            self.r.reply(msg, image or '\n'.join(title + ' · ' + ' | '.join(rows)
                                                  for title, _, rows in content))
            return True
        if text in ('伊菈私聊菜单', '私聊菜单'):
            if msg.is_group:
                self.r.reply(msg, '这些是私聊里的玩法，私聊我发「伊菈私聊菜单」就能看到啦～')
            else:
                self.reply_card(msg, self._cmd_private_menu(msg))
            return True
        if text in ('伊菈管理菜单', '管理菜单', '管理员菜单', '群管菜单'):
            # 群管或骰主才看得到；普通用户给一句明确的指路，不静默丢弃
            if not (p.is_master(msg) or p.is_group_admin(msg)):
                self.r.reply(msg, '这个菜单是群管和骰主用的哦～想看我能做什么，发「伊菈菜单」。')
                return True
            self.reply_card(msg, self._cmd_admin_menu(msg))
            return True
        if text in ('状态', '伊菈状态', '查看状态'):
            self.reply_card(msg, self._cmd_status(msg))
            return True
        if text == '用量':
            self.reply_card(msg, self._cmd_usage(msg))
            return True
        return False

    def _dispatch_user_memory(self, msg, text) -> bool:
        if text.startswith('记住 '):
            self.r.reply(msg, self._cmd_remember(msg, text[3:]))
            return True
        if text == '记忆':
            self.reply_card(msg, self._cmd_view_my_memory(msg))
            return True
        if _FORGET_NUMBERS.match(text):
            self.r.reply(msg, self._cmd_forget_numbered(msg, text[len('忘记'):].strip()))
            return True
        for prefix in ('删除记忆 ', '删除记忆：', '删除记忆:'):
            if text.startswith(prefix):
                self.r.reply(msg, self._cmd_delete_memory(msg, text[len(prefix):]))
                return True
        if text.startswith('删除记忆') and len(text) > 4 and text[4:].strip().isdigit():
            self.r.reply(msg, self._cmd_delete_memory(msg, text[4:]))
            return True
        if text == '删除记忆':
            self.r.reply(msg, '提示：请发送「伊菈删除记忆 <序号>」，例如「伊菈删除记忆 1」。（序号可在「伊菈我的记忆」中查看）')
            return True
        if text in ('共同经历', '我的约定'):
            self.r.reply(msg, self._cmd_episode_list(msg, 'event' if text == '共同经历' else 'commitment'))
            return True
        for command, action, kind in (
            ('删除经历', '删除', 'event'), ('删除约定', '删除', 'commitment'),
            ('纠正经历', '纠正', 'event'), ('纠正约定', '纠正', 'commitment'),
            ('完成约定', '完成', 'commitment'), ('取消约定', '取消', 'commitment'),
        ):
            if text == command or text.startswith(command + ' '):
                self.r.reply(msg, self._cmd_episode_change(msg, action, kind, text[len(command):]))
                return True
        if text == '忘了我':
            self.r.reply(msg, self._cmd_forget_me(msg, force_confirm=False))
            return True
        if text in ('确认忘了我', '确认忘记我'):
            self.r.reply(msg, self._cmd_forget_me(msg, force_confirm=True))
            return True
        # 自定义称呼：改的是"伊菈怎么叫你"（全局一个，按 QQ 号存）
        if text in ('我的称呼', '叫我'):
            self.r.reply(msg, self._cmd_alias_show(msg))
            return True
        # 必须带分隔符才当指令：「叫我起床」这种是正常说话，不能吃掉
        for prefix in ('叫我 ', '叫我：', '叫我:'):
            if text.startswith(prefix):
                self.r.reply(msg, self._cmd_alias_set(msg, text[len(prefix):]))
                return True
        if text == '称呼重置':
            self.r.reply(msg, self._cmd_alias_reset(msg))
            return True
        # 私聊自己决定「要不要把群聊记忆带进来」（会话级，任何人可改自己的）
        if text in ('群聊记忆', '群聊记忆状态'):
            self.r.reply(msg, self._cmd_share_status(msg))
            return True
        if text in ('群聊记忆开', '群聊记忆关'):
            self.r.reply(msg, self._cmd_share_toggle(msg, text == '群聊记忆开'))
            return True
        if text in ('群聊记忆默认', '群聊记忆跟随默认', '群聊记忆重置'):
            self.r.reply(msg, self._cmd_share_default(msg))
            return True
        if text == '关系':
            self.r.reply(msg, self._cmd_relation(msg))
            return True
        # 今日私聊额度：以前只有骰主的「私聊用量」能看，用户被限额挡住时完全不知情
        if text in ('今日额度', '我的额度', '私聊额度', '额度'):
            gate = getattr(self.r, 'private_gate', None)
            if gate is None:
                self.r.reply(msg, '额度信息暂时读不到，等一会儿再试试～')
            elif msg.is_group:
                self.r.reply(msg, '私聊里才能看今日额度哦～想聊的话直接私信我吧。')
            else:
                self.r.reply(msg, gate.user_usage_text(msg.session.as_text()))
            return True
        return False

    def _dispatch_story(self, msg, text) -> bool:
        action, _, name = text.partition(' ')
        if action in ('剧情存档', '剧情分支', '剧情存档列表', '删除剧情存档'):
            if action != '剧情存档列表' and msg.is_group and not self._story_switch_allowed(msg):
                self.r.reply(msg, GROUP_STORY_SWITCH_DENY)
            else:
                result = checkpoints.command(self.r, msg, action, name.strip())
                self.r.reply(msg, self._plain_command_text(result))
            return True
        if text == '世界书状态':
            self.r.reply(msg, self._cmd_worldbook_status(msg))
            return True
        if text in ('剧情篇章', '我的剧情', '篇章列表'):
            self.r.reply(msg, self._cmd_story_chapters(msg))
            return True
        # 群聊的篇章是大家共用的：切换类操作要群管/骰主；只读查询谁都能看。
        # 私聊是本人自己的空间，自己说了算。
        if msg.is_group and not self._story_switch_allowed(msg):
            story_switch = text in STORY_SWITCH_COMMANDS or any(
                text == cmd or text.startswith(cmd + ' ') for cmd in STORY_SWITCH_OPEN_COMMANDS)
            if story_switch:
                self.r.reply(msg, GROUP_STORY_SWITCH_DENY)
                return True
        if self._try_immersion(msg, text):
            return True
        if self._try_narrator(msg, text):
            return True
        if text in ('剧情回顾', '故事回顾') or text.startswith(('剧情回顾 ', '故事回顾 ')):
            self.r.reply(msg, self._cmd_story_recap(msg, text.split(' ', 1)[1] if ' ' in text else ''))
            return True
        if text == '删除回顾' or text.startswith('删除回顾 '):
            self.r.reply(msg, self._cmd_story_recap(msg, text[4:], delete=True))
            return True
        for command, resume in (('新建剧情', False), ('重开剧情', False), ('续接剧情', True)):
            if text == command or text.startswith(command + ' '):
                self.r.reply(msg, self._cmd_story_open(msg, text[len(command):].strip(), resume=resume))
                return True
        if text in ('剧情模式', '剧情模式状态', '探索模式', '故事模式'):
            self.r.reply(msg, self._cmd_story_mode_status(msg))
            return True
        if text in ('剧情模式开', '开启剧情模式', '进入剧情模式', '探索模式开', '开启探索模式', '故事模式开'):
            self.r.reply(msg, self._cmd_story_mode_toggle(msg, True))
            return True
        if text in ('剧情模式关', '关闭剧情模式', '退出剧情模式', '探索模式关', '关闭探索模式', '故事模式关'):
            self.r.reply(msg, self._cmd_story_mode_toggle(msg, False))
            return True
        if text == '查看触发词':
            self.r.reply(msg, '叫我用这些词就行: ' + '、'.join(self.r.config.get('triggers', [])))
            return True
        return False

    def _dispatch_group_controls(self, msg, text, is_master, p, deny) -> bool:
        # 群管理员命令（主人或群管）：必须在「非主人早退」之前判断，
        # 否则非主人的群管永远走不到这里
        if (text in ('被动开', '被动关', '主动开', '主动关')
                or text == '群背景' or text.startswith('设置群背景 ')):
            if not (is_master or p.is_group_admin(msg)):
                self.r.reply(msg, deny)
                return True
            if text in ('被动开', '被动关'):
                self.r.reply(msg, self._cmd_group_passive(msg, text.endswith('开')))
            elif text in ('主动开', '主动关'):
                self.r.reply(msg, self._cmd_group_active(msg, text.endswith('开')))
            elif text == '群背景':
                self.r.reply(msg, self._cmd_group_background_view(msg))
            else:
                self.r.reply(msg, self._cmd_group_background_set(msg, text[6:]))
            return True

        # 本群「其他 AI」名单：群设置，私聊一律明确指路（不静默丢弃）；
        # 群内维护权限 = 骰主 or 群管，普通群成员只能看到拒绝。同样放在非主人早退之前。
        if text == OTHER_AI_CMD or text.startswith(OTHER_AI_CMD + ' '):
            if not msg.is_group:
                self.r.reply(msg, OTHER_AI_PRIVATE_HINT)
                return True
            if not (is_master or p.is_group_admin(msg)):
                self.r.reply(msg, deny)
                return True
            self.r.reply(msg, self._cmd_group_other_ai(msg, text[len(OTHER_AI_CMD):].strip()))
            return True

        # 本群过滤档位：与名单同权限（骰主 or 群管），同样放在非主人早退之前。
        # 指令名里的 ai 是 ASCII，大小写都认（AI过滤 / Ai过滤）。
        lowered = text.lower()
        if lowered == AI_FILTER_CMD or lowered.startswith(AI_FILTER_CMD + ' '):
            if not msg.is_group:
                self.r.reply(msg, AI_FILTER_PRIVATE_HINT)
                return True
            if not (is_master or p.is_group_admin(msg)):
                self.r.reply(msg, deny)
                return True
            self.r.reply(msg, self._cmd_ai_filter(msg, text[len(AI_FILTER_CMD):].strip()))
            return True
        return False

    def _dispatch_owner_accounts(self, msg, text) -> bool:
        if text == '切换模型' or text.startswith('切换模型 '):
            # 墓碑：这指令删了，但主人多半会照着旧习惯敲一次——
            # 落到聊天流程里她会用角色口吻答一句莫名其妙的话，不如直接说清楚
            self.r.reply(msg, '「切换模型」早就撤掉啦，那是我以前的老规矩了。'
                              '现在用哪个全看渠道：发「伊菈渠道」看都有哪些，再用「伊菈切换 <名称/序号>」自己挑。')
            return True
        if text == '渠道':
            self.reply_card(msg, self._cmd_channels(msg))
            return True
        if text == '赞助名单':
            self.reply_card(msg, self._cmd_sponsor_list(msg))
            return True
        if text.startswith('赞助加 '):
            self.r.reply(msg, self._cmd_sponsor_add(msg, text[4:]))
            return True
        if text.startswith('赞助续 '):
            self.r.reply(msg, self._cmd_sponsor_renew(msg, text[4:]))
            return True
        if text.startswith('赞助删 '):
            self.r.reply(msg, self._cmd_sponsor_remove(msg, text[4:]))
            return True
        if text == '私聊用量':
            gate = getattr(self.r, 'private_gate', None)
            if gate is None:
                self.r.reply(msg, '私聊这道门还没装好呢，重载一次试试嘛。')
            else:
                key = msg.session.as_text() if not msg.is_group else ''
                self.reply_card(msg, '【私聊这边的看守】\n' + gate.usage_text(key))
            return True
        if text in ('私聊触发词开', '私聊触发词关'):
            on = text.endswith('开')
            self._save_and_reload({'private_trigger_only': on})
            gate = getattr(self.r, 'private_gate', None)
            tip = ('好，私聊这边我只在听到这些词的时候才搭理（%s）。' % '、'.join(gate.trigger_words())
                   if on and gate else '好，私聊里你说每一句我都接着～')
            self.r.reply(msg, '✅ ' + tip)
            return True
        return False

    def _dispatch_owner_rest(self, msg, text) -> bool:
        if text == '休眠状态':
            sleep = getattr(self.r, 'sleep', None)
            if sleep is None:
                self.r.reply(msg, '我的作息还没排好呢，重载一次试试嘛。')
            else:
                self.reply_card(msg, '【作息】\n' + sleep.status_text())
            return True
        if text in ('休眠开', '休眠关'):
            on = text.endswith('开')
            self._save_and_reload({'sleep_enabled': on})
            sleep = getattr(self.r, 'sleep', None)
            head = '✅ 好，我开始按点睡觉啦。' if on else '✅ 好，不睡了，我二十四小时都陪着你～'
            self.r.reply(msg, head if sleep is None else head + '\n' + sleep.status_text())
            return True
        if text.startswith('休眠时间'):
            raw = text[len('休眠时间'):].strip()
            if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d', raw):
                self.r.reply(msg, '格式是「伊菈休眠时间 <HH:MM-HH:MM>」哦，比如「伊菈休眠时间 23:30-07:00」。'
                                  '（能跨过半夜；要是起止写成一样，就当我不睡啦。）')
                return True
            start, end = raw.split('-', 1)
            if start.strip() == end.strip():
                self.r.reply(msg, '起和止写一样就等于不睡呀，不如直接用「伊菈休眠关」，清楚些嘛。')
                return True
            self._save_and_reload({'sleep_window': raw})
            sleep = getattr(self.r, 'sleep', None)
            self.r.reply(msg, '✅ 好，我的睡觉时间改成 %s 啦。%s' % (
                raw, '' if sleep is None else '\n' + sleep.status_text()))
            return True
        if text == '休眠重置':
            sleep = getattr(self.r, 'sleep', None)
            if sleep is None:
                self.r.reply(msg, '我的作息还没排好呢，重载一次试试嘛。')
            else:
                sleep.reset_notice(msg.session.as_text())
                self.r.reply(msg, '✅ 这儿「已经提醒过」的记号我擦掉啦，下次被叫，我还会迷迷糊糊应你一声的。')
            return True
        if text.startswith('解除静默 '):
            self.r.reply(msg, self._cmd_clear_rest_any(msg, text[len('解除静默 '):]))
            return True
        if text in ('解除静默', '解除本群静默'):
            self.r.reply(msg, self._cmd_clear_rest(msg))
            return True
        if text == '静默列表':
            self.reply_card(msg, self._cmd_rest_list(msg))
            return True
        return False

    def _dispatch_owner_memory(self, msg, text) -> bool:
        if text == '面板':
            self.r.reply(msg, self._cmd_panel_url(msg))
            return True
        if text in ('测试通知', '通知测试'):
            self.r.reply(msg, self._cmd_test_notify(msg))
            return True
        if text == '记忆状态':
            self.reply_card(msg, self._cmd_memory_status(msg))
            return True
        if text == '群聊记忆列表':
            self.r.reply(msg, self._cmd_share_list(msg))
            return True
        if text.startswith('群聊记忆重置 '):
            self.r.reply(msg, self._cmd_share_reset(msg, text[len('群聊记忆重置 '):]))
            return True
        if text == '称呼列表':
            self.r.reply(msg, self._cmd_alias_list(msg))
            return True
        if text.startswith('称呼重置 '):
            self.r.reply(msg, self._cmd_alias_admin_reset(msg, text[len('称呼重置 '):]))
            return True
        if text == '剧情模式列表':
            self.r.reply(msg, self._cmd_story_mode_list(msg))
            return True
        if text.startswith('剧情模式重置 '):
            self.r.reply(msg, self._cmd_story_mode_reset(msg, text[len('剧情模式重置 '):]))
            return True
        if text == '导出记忆':
            self.r.reply(msg, self._cmd_export_memory(msg))
            return True
        if text == '搭话观察':
            self.reply_card(msg, self._cmd_active_observe(msg))
            return True
        if text == '搭话影子开':
            self.r.reply(msg, self._cmd_active_shadow(msg, True))
            return True
        if text == '搭话影子关':
            self.r.reply(msg, self._cmd_active_shadow(msg, False))
            return True
        return False

    def _dispatch_owner_settings(self, msg, text) -> bool:
        if text.startswith('切换 '):
            self.r.reply(msg, self._cmd_switch_channel(msg, text[len('切换 '):]))
            return True
        if text.startswith('设置key '):
            key = text[len('设置key '):].strip()
            if not key:
                self.r.reply(msg, '格式: 伊菈设置key <API Key>')
                return True
            if msg.is_group:
                # 群里发 key = 把钥匙贴在墙上（群历史里会留一份明文）
                self.r.reply(msg, '这个得私聊我发哦：「伊菈设置key <API Key>」。在群里发，就跟把钥匙贴墙上给人看一样危险啦。')
                return True
            # 只写**当前正在用的那一个渠道**。以前会把同一个 key 灌进所有「还没填 key」
            # 的渠道，而那些渠道可能是别家厂商——key 一通、全线 401，等于把钥匙到处撒。
            # 在副本上改，再一次性提交：写盘失败时内存也不会被带歪。
            with plugin_config.CONFIG_LOCK:
                providers = copy.deepcopy(self.r.config.get('providers') or [])
                name = str(getattr(self.r.gateway, '_current_name', '') or '')
                hit = False
                for prov in providers:
                    if isinstance(prov, dict) and name and prov.get('name') == name:
                        prov['api_key'] = key
                        hit = True
                changes = {'api_key': key}
                if hit:
                    changes['providers'] = providers
                self._save_and_reload(changes)
            where = f'渠道「{name}」' if hit else '单渠道模式（api_key）'
            self.r.reply(msg, f'✅ {where} 的 API Key 我收好啦（{_mask_key(key)}），网关配置也重新读过了；能否连通还要实际请求确认。'
                              f'东西存在这儿: {plugin_config.get_config_path()}')
            return True
        if text == '全局被动开':
            self.r.reply(msg, self._cmd_global_passive(msg, True))
            return True
        if text == '全局被动关':
            self.r.reply(msg, self._cmd_global_passive(msg, False))
            return True
        if text == '主动搭话开':
            self.r.reply(msg, self._cmd_global_active(msg, True))
            return True
        if text == '主动搭话关':
            self.r.reply(msg, self._cmd_global_active(msg, False))
            return True
        if text == '开启私聊':
            self.r.reply(msg, self._cmd_private(msg, True))
            return True
        if text == '关闭私聊':
            self.r.reply(msg, self._cmd_private(msg, False))
            return True
        if text == '重置上下文':
            self.r.reply(msg, self._cmd_reset_context(msg))
            return True
        if text == '重载设定':
            self.r.reply(msg, self._cmd_reload(msg))
            return True
        if text.startswith('添加触发词 '):
            self.r.reply(msg, self._cmd_trigger_add(msg, text[5:]))
            return True
        if text.startswith('删除触发词 '):
            self.r.reply(msg, self._cmd_trigger_del(msg, text[5:]))
            return True
        if text == '世界书开':
            self.r.reply(msg, self._cmd_worldbook_toggle(msg, True))
            return True
        if text == '世界书关':
            self.r.reply(msg, self._cmd_worldbook_toggle(msg, False))
            return True
        if text == '世界书重载':
            self.r.reply(msg, self._cmd_worldbook_reload(msg))
            return True
        if (text in ('好感度开', '好感度关', '好感度影子开', '好感度影子关')
                or text.startswith(('关系详情 ', '关系设置 ', '关系重置 '))):
            answer = self._cmd_relation_admin(msg, text)
            if text.startswith('关系详情 '):
                self.reply_card(msg, answer)
            else:
                self.r.reply(msg, answer)
            return True
        return False

    def _dispatch_owner_media(self, msg, text) -> bool:
        # 立绘：新叫法是「立绘」，旧的「表情包」保留成别名（老用户/肌肉记忆）
        if text in ('开启立绘', '开启表情包'):
            self.r.reply(msg, self._cmd_emote_toggle(msg, True))
            return True
        if text in ('关闭立绘', '关闭表情包'):
            self.r.reply(msg, self._cmd_emote_toggle(msg, False))
            return True
        for prefix in ('加载立绘 ', '加载表情包 '):
            if text.startswith(prefix):
                self.r.reply(msg, self._cmd_load_emotes(msg, text[len(prefix):]))
                return True
        if text in ('立绘状态', '表情包状态'):
            self.reply_card(msg, self._cmd_emote_status(msg))
            return True
        if text in ('立绘重载', '表情包重载'):
            self.r.reply(msg, self._cmd_emote_reload(msg))
            return True
        if text == '图片理解开':
            self.r.reply(msg, self._cmd_image_toggle(msg, True))
            return True
        if text == '图片理解关':
            self.r.reply(msg, self._cmd_image_toggle(msg, False))
            return True
        if text in ('自动好友开', '自动好友关'):
            self.r.reply(msg, self._cmd_friend_auto_toggle(msg, text.endswith('开')))
            return True
        if text == '自动好友状态':
            self.reply_card(msg, self._cmd_friend_auto_status(msg))
            return True
        if text == '自动好友检查':
            self.r.reply(msg, self._cmd_friend_auto_check(msg))
            return True
        # 伴生原声语音指令
        if text == '语音状态':
            self.reply_card(msg, self._cmd_voice_status(msg))
            return True
        if text == '测试语音':
            res = self._cmd_voice_test(msg, '')
            if res:
                self.r.reply(msg, res)
            return True
        for prefix in ('测试语音 ',):
            if text.startswith(prefix):
                res = self._cmd_voice_test(msg, text[len(prefix):])
                if res:
                    self.r.reply(msg, res)
                return True
        if text == '开启语音':
            self.r.reply(msg, self._cmd_voice_toggle(msg, True))
            return True
        if text == '关闭语音':
            self.r.reply(msg, self._cmd_voice_toggle(msg, False))
            return True
        if text == '语音重载':
            self.r.reply(msg, self._cmd_voice_reload(msg))
            return True
        return False

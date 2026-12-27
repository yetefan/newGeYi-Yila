# -*- encoding: utf-8 -*-
"""场景补充只保存在持久状态目录；空文本表示仅使用共同人设。"""
from pathlib import Path

PROMPT_SCOPES = {
    'common': '共同人设',
    'owner_private': '主人私聊',
    'group': '群聊',
    'other_private': '其他人私聊',
}
SCENE_SCOPES = tuple(scope for scope in PROMPT_SCOPES if scope != 'common')


def scene_prompt_path(state: Path, scope: str) -> Path:
    if scope not in SCENE_SCOPES:
        raise ValueError('未知场景提示词')
    return state / ('role_prompt.' + scope + '.webui.txt')


def load_scene_prompts(state: Path) -> dict[str, str]:
    prompts = {}
    for scope in SCENE_SCOPES:
        path = scene_prompt_path(state, scope)
        # 不存在即默认空补充；已有文件读失败要交给调用方报告，不能默默覆盖。
        prompts[scope] = path.read_text(encoding='utf-8').strip() if path.is_file() else ''
    return prompts

"""Stage a fresh plugin tree. Never launch, update or copy an existing host."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile

SOURCE = Path(__file__).resolve().parents[1]


def prepare(target, key, account, name, peer, http, webui, panel, ws):
    target = Path(target).resolve()
    if target.exists() or target.is_relative_to(SOURCE):
        raise ValueError('目标须为源码外尚不存在的目录')
    if not re.fullmatch('[a-z0-9_-]{1,48}', key) or key == 'yila':
        raise ValueError('请使用独立实例标识')
    if not account.isdecimal() or not peer.isdecimal() or peer == account:
        raise ValueError('需提供两个不同的账号标识')
    if not name.strip() or name.startswith('伊菈') or '伊菈'.startswith(name) or name.strip() != name:
        raise ValueError('请提供独立角色名')
    ports = {http, webui, panel, ws}
    if len(ports) != 4 or ports & {3000, 3001, 3080, 58001, 18765, 9880, 9885, 9886} or not all(1024 <= p <= 65535 for p in ports):
        raise ValueError('端口冲突或范围错误')
    instance = dict(id=key, account=account, prefix=name, peers={peer:'伊菈'},
                    features=[], reverse_ws=ws)
    config = dict(assistant_name=name, triggers=[name], owner_ids=[], providers=[],
                  galgame_exempt_ids=[], api_endpoint="", voice_gateway_url="", voice_health_url="",
                  emote_enabled=False, voice_enabled=False, friend_auto_accept=False,
                  private_active_enabled=False, reaction_enabled=False, panel_local_port=panel,
                  reaction_http_url=f'http://127.0.0.1:{http}', voice_onebot_http_url='',
                  llbot_webui_url=f'http://127.0.0.1:{webui}', global_concurrency=1, instance_model_slots=1)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        host = Path(tmp) / 'host'
        app = host / 'plugin/app/newGeYi'
        state = host / 'plugin/data/newGeYi'
        state.mkdir(parents=True)
        for f in SOURCE.rglob('*'):
            rel = f.relative_to(SOURCE)
            if (not f.is_file() or rel.parts[0] in ('docs','data','tests','tools')
                    or any(p.startswith('.') or p == '__pycache__' for p in rel.parts)):
                continue
            if f.suffix not in ('.py','.css','.html','.js','.ttf','.ico','.webp','.png','.jpg','.jpeg') and rel.as_posix() not in (
                    'app.json','cards/months.json','press/OFL.txt','LICENSE'):
                continue
            if rel.parts[0] == 'webui' and f.suffix in ('.webp','.png','.jpg','.jpeg'):
                continue
            (app / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, app / rel)
        def save(path, data):
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), 'utf8')
        metadata = json.loads((app / 'app.json').read_text('utf8'))
        metadata['name'] = name
        metadata['webui_config'][0]['title'] = name + '调试台'
        metadata['menu_config'][0]['title'] = name + '菜单'
        save(app / 'app.json', metadata)
        save(state / 'config.json', config)
        save(state / 'instance.json', instance)
        (state / 'role_prompt.webui.txt').write_text('', 'utf8')
        (state / 'resources').mkdir()
        save(state / 'resources/worldbook.json', [])
        (app / 'data').mkdir()
        save(app / 'data/emotes.json', {})
        save(app / 'data/worldbook.json', [])
        (app / 'data/role_prompt.txt').write_text('', 'utf8')
        (app / 'data/shrimp.txt').write_bytes((SOURCE / 'data/shrimp.txt').read_bytes())
        host.rename(target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('target', 'key', 'account', 'name', 'peer'):
        parser.add_argument(field)
    for field in ('http', 'webui', 'panel', 'ws'):
        parser.add_argument('--' + field, type=int, required=True)
    prepare(**vars(parser.parse_args()))

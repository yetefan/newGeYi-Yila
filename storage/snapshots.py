"""Instance snapshots. Restore only into a new staging directory."""
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
import time
from contextlib import closing

DATABASES = ('geyi.sqlite3', 'cards/cards.db', 'daily_reports/daily_reports.sqlite3',
             'shrimp.sqlite3', 'life.sqlite3', 'comics/studio.sqlite3')
RESOURCE_DIRS = ('resources', 'data', 'emote', 'portraits', 'publications', 'daily_reports/images',
                 'comics/books', 'comics/people')
LOG = logging.getLogger(__name__)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def inspect(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('pragma quick_check').fetchall() != [('ok',)]:
            raise ValueError('数据库不完整')
        return db.execute('pragma user_version').fetchone()[0]


def online(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(target)) as dst:
            src.backup(dst, pages=256)
            dst.execute('pragma journal_mode=delete')
    return inspect(target)


def assets(root):
    for name in ('instance.json', 'config.json', 'worldbook.json', 'emotes.json', 'shrimp.txt'):
        if (root / name).is_file():
            yield root / name
    yield from root.glob('role_prompt*.txt')
    yield from root.glob('report-daily-*.png')
    for folder in RESOURCE_DIRS:
        for path in (root / folder).rglob('*'):
            if path.is_file() and path.suffix.lower() in {
                    '.json', '.txt', '.jpg', '.jpeg', '.webp', '.png', '.gif', '.bmp'}:
                yield path


def is_automatic(path, folder):
    if (not path.name.startswith('auto-') or not path.name[5:].isdecimal()
            or path.resolve() != folder / path.name):
        return False
    try:
        info = json.loads((path / 'manifest.json').read_text('utf8'))
    except (OSError, ValueError):
        return False
    return (isinstance(info, dict) and info.get('format') == 1
            and info.get('kind') == 'automatic' and info.get('instance') == folder.name
            and info.get('snapshot') == path.name)


def snapshots(folder):
    folder = Path(folder).absolute()
    if folder.resolve() != folder:
        raise ValueError('备份目录不能重定向')
    return sorted(p for p in folder.glob('auto-*') if is_automatic(p, folder))


def check_identity(root, identity):
    path = root / 'instance.json'
    owner = json.loads(path.read_text('utf-8-sig'))['id'] if path.is_file() else 'yila'
    if owner != identity or not identity or identity in ('.', '..') or Path(identity).name != identity:
        raise ValueError('实例目录与备份身份不匹配')


def create(root, identity, keep=7, limit_mb=0, *, automatic=False):
    root = Path(root).resolve()
    check_identity(root, identity)
    folder = root / 'backups-v2' / identity
    old = snapshots(folder)
    folder.mkdir(parents=True, exist_ok=True)
    manifest = dict(format=1, instance=identity, versions={}, files={})
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / 'snapshot'
        for name in DATABASES:
            if (root / name).is_file():
                manifest['versions'][name] = online(root / name, stage / name)
                manifest['files'][name] = digest(stage / name)
        if 'geyi.sqlite3' not in manifest['versions']:
            raise ValueError('缺少主数据库')
        for src in assets(root):
            if not src.resolve().is_relative_to(root):
                raise ValueError('实例资源越界')
            name = src.relative_to(root).as_posix()
            dst = stage / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            prior = old[-1] / name if old else None
            if prior and prior.is_file() and prior.stat().st_size == src.stat().st_size and digest(prior) == digest(src):
                try:
                    os.link(prior, dst)
                except OSError:
                    shutil.copy2(src, dst)
            else:
                shutil.copy2(src, dst)
            manifest['files'][name] = digest(dst)
        dest = folder / (('auto-' if automatic else 'manual-') + str(time.time_ns()))
        manifest.update(kind='automatic' if automatic else 'manual', snapshot=dest.name)
        (stage / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False), 'utf8')
        stage.rename(dest)
    # 限额按逻辑大小计算。仅清理本实例由本模块生成的快照，始终保留最新一份。
    if automatic and (keep or limit_mb):
        used = 0
        for index, path in enumerate(reversed(old + [dest])):
            if not is_automatic(path, folder):
                continue
            if limit_mb:
                used += sum(p.stat().st_size for p in path.rglob('*') if p.is_file())
            if index and ((keep and index >= keep) or (limit_mb and used > limit_mb * 1048576)):
                shutil.rmtree(path)
    return dest


def restore(snapshot, dest, identity):
    snapshot = Path(snapshot).resolve()
    dest = Path(dest).resolve()
    manifest = json.loads((snapshot / 'manifest.json').read_text('utf8'))
    if manifest['format'] != 1 or manifest['instance'] != identity or 'geyi.sqlite3' not in manifest['versions']:
        raise ValueError('实例或备份格式不匹配')
    if dest.exists():
        raise FileExistsError('仅允许恢复到新目录')
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / 'restore'
        for name, checksum in manifest['files'].items():
            src = (snapshot / name).resolve()
            target = (stage / name).resolve()
            if not src.is_relative_to(snapshot) or not target.is_relative_to(stage):
                raise ValueError('非法备份路径')
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
            if digest(target) != checksum:
                raise ValueError('快照文件校验失败')
        check_identity(stage, identity)
        for name, version in manifest['versions'].items():
            if name not in DATABASES or name not in manifest['files'] or inspect(stage / name) != version:
                raise ValueError('数据库版本校验失败')
        stage.rename(dest)


class BackupWorker:
    def __init__(self, root, key, config):
        self.root, self.key, self.config = root, key, config
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name='instance-backup', daemon=True)

    def run(self):
        while not self.stop.is_set():
            try:
                hours = int(self.config.get('backup_hours', 24))
                old = snapshots(self.root / 'backups-v2' / self.key)
                if hours > 0 and (not old or time.time() - old[-1].stat().st_mtime >= hours * 3600):
                    create(self.root, self.key, max(0, int(self.config.get('backup_keep', 7))),
                           max(0, int(self.config.get('backup_limit_mb', 0))), automatic=True)
            except Exception:
                LOG.exception('实例自动备份失败')
            self.stop.wait(600)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='校验快照并恢复到新的隔离目录')
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('instance')
    args = parser.parse_args()
    restore(args.snapshot, args.destination, args.instance)

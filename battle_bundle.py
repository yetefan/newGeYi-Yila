"""只打包战斗站点及 QQ 私聊补丁。主动列出运行文件，不遍历数据目录。"""
from hashlib import sha256
from pathlib import Path
import os
import zipfile

from battle_host import ROOT, WEB, assets, inspect, require
from cards.manual_web import BASE, MUSIC


def build():
    base=Path(os.environ.get("GEYI_DATA_DIR") or ROOT/"OlivOS/plugin/data/newGeYi")
    scratch=ROOT/"_tmp_tests"
    version,raw=inspect(base/"cards",scratch/"balance-202")
    app=ROOT/"newGeYi"
    wheel=scratch/"battle-host-wheels/waitress-3.0.2-py3-none-any.whl"
    require(wheel.is_file() and "sha256:"+sha256(wheel.read_bytes()).hexdigest() in
            (app/"requirements-battle.txt").read_text(encoding="utf-8"),"请按依赖清单下载匹配的离线包")
    files={"newGeYi/frozen-rules.json":raw.encode(),"wheels/"+wheel.name:wheel.read_bytes()}
    def add(path):
        files[path.relative_to(ROOT).as_posix()]=path.read_bytes()
    for entry in ("battle_host.py","requirements-battle.txt","docs/星海对决上线说明.md"):
        add(app/entry)
    for name in ("__init__","core","collection","battle","admin","v2","combat","links","discovery","service"):
        add(app/"cards"/(name+".py"))
    add(app/"cards/months.json")
    for path in (app/"cards").glob("manual*.py"):
        add(path)
    pages=assets(WEB)
    require(all(BASE+name in pages for name in MUSIC),"站点音乐文件不完整")
    for route in pages:
        name={"/":"lobby.html",BASE:"index.html"}.get(route,route.removeprefix(BASE).lstrip("/"))
        add(WEB/name)
    for name in ("PIXI-LICENSE.txt","EMITTER-LICENSE.txt"):
        add(WEB/"fx/vendor"/name)
    manifest="".join(sha256(data).hexdigest()+"  "+name+"\n" for name,data in sorted(files.items()))
    tag=sha256(manifest.encode()).hexdigest()[:12]
    dest=scratch/("星海对决-"+tag+".zip")
    if not dest.exists():
        with zipfile.ZipFile(dest,"x",zipfile.ZIP_DEFLATED) as z:
            for name,data in files.items():
                z.writestr(name,data)
            z.writestr("SHA256SUMS",manifest.encode())
    with zipfile.ZipFile(dest) as z:
        require(set(z.namelist())==set(files)|{"SHA256SUMS"} and z.read("SHA256SUMS")==manifest.encode()
                and all(z.read(k)==v for k,v in files.items()),"离线包校验失败")
    print("离线包",dest.name,"文件数",len(files))


if __name__=="__main__":
    build()

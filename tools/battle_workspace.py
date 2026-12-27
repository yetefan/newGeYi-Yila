"""还原和检查同级战场目录。只补缺失源码，不覆盖现有文件。"""
import argparse
import hashlib
import json
from pathlib import Path


TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent.parent
SOURCE = TOOLS / "battle_frontend"
LIVE = ROOT / "previews" / "星空战场"


def safe_path(base, name):
    dest = base / name
    if ".." in Path(name).parts or dest.resolve() != dest or base not in dest.parents:
        raise ValueError(f"不安全的路径 {name}")
    return dest


def normalized(data):
    return data.replace(b"\r\n", b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("restore", "check", "resources"))
    args = parser.parse_args()
    if TOOLS.parent.name != "newGeYi":
        parser.error("请把仓库检出到名为 newGeYi 的目录")
    manifest = json.loads((TOOLS / "battle_workspace.json").read_text(encoding="utf-8"))
    errors = []
    if args.action == "resources":
        for name, digest in manifest["resources"].items():
            path = safe_path(ROOT, name)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                errors.append(name)
        total = len(manifest["resources"])
    else:
        missing = []
        for name in manifest["sources"]:
            src = safe_path(SOURCE, name)
            dest = safe_path(LIVE, name)
            data = normalized(src.read_bytes())
            if not dest.exists() and args.action == "restore":
                missing.append((dest, data))
            elif not dest.is_file() or normalized(dest.read_bytes()) != data:
                errors.append(name)
        if not errors and args.action == "restore":
            for dest, data in missing:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as stream:
                    stream.write(data.replace(b"\n", b"\r\n") if dest.suffix == ".bat" else data)
            (ROOT / "_tmp_tests").mkdir(exist_ok=True)
        total = len(manifest["sources"])
    if errors:
        print("缺失或内容不一致", *errors, sep="\n")
        return 1
    print(f"{args.action} 通过，共 {total} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Resolve approved local fonts without redistributing them."""
from pathlib import Path
import os


def resolve(name):
    roots = [Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"]
    if os.getenv("GEYI_FONT_DIR"):
        roots.insert(0, Path(os.environ["GEYI_FONT_DIR"]).resolve())
    for face in (name, "msyh.ttc", "NotoSansCJK-Regular.ttc"):
        for root in roots:
            if (root / face).is_file():
                return str(root / face)
    return name

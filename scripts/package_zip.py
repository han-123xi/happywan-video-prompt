# -*- coding: utf-8 -*-
"""将「HappyWan 提示词工坊」打包为可拷到任意电脑一键安装的纯净 .zip。"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "happywan-video-prompt"
EXCLUDE_PARTS = {".git", "__pycache__", ".pytest_cache", ".dsh-ops"}
EXCLUDE_SUFFIX = {".pyc", ".pyo"}


def build_zip(out_zip: Path) -> Path:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(SKILL_ROOT.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(SKILL_ROOT)
            if any(part in EXCLUDE_PARTS for part in rel.parts):
                continue
            if item.suffix.lower() in EXCLUDE_SUFFIX:
                continue
            zf.write(item, Path(SKILL_NAME) / rel)
    return out_zip


if __name__ == "__main__":
    if len(sys.argv) > 1:
        target = Path(sys.argv[1]).resolve()
    else:
        target = Path.home() / "Desktop" / f"{SKILL_NAME}_安装包.zip"
    saved = build_zip(target)
    print(f"已生成跨电脑离线安装包：{saved} ({saved.stat().st_size} bytes)")

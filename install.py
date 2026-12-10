# -*- coding: utf-8 -*-
"""HappyWan 提示词工坊 · 跨电脑一键安装 / 更新脚本。

功能：
1. 将技能包安装到 ~/.agents/skills/happywan-video-prompt（若当前脚本已在该目录则原地校验）；
2. 自动同步挂载到 Antigravity (~/.gemini/config/skills)、Claude Code (~/.claude/skills)、
   Codex (~/.codex/skills)、DSH (~/.dsh/skills)；
   Windows 优先用目录联接（mklink /J，四端共享同一真源），macOS/Linux 用软链接，失败回退复制；
3. 可选安装 Pillow（仅用于 assets 子命令检查图片尺寸/长宽比，不装也能跑）；
4. 自动执行 34 项回归测试验收。

用法：python install.py [--with-pillow] [--skip-tests]
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

SKILL_NAME = "happywan-video-prompt"
HERE = Path(__file__).resolve().parent
HOME = Path.home()
CANONICAL_DIR = HOME / ".agents" / "skills" / SKILL_NAME
MOUNT_TARGETS = [
    HOME / ".gemini" / "config" / "skills" / SKILL_NAME,
    HOME / ".claude" / "skills" / SKILL_NAME,
    HOME / ".codex" / "skills" / SKILL_NAME,
    HOME / ".dsh" / "skills" / SKILL_NAME,
]

IGNORE_NAMES = {".git", "__pycache__", ".pytest_cache", ".dsh-ops"}


def ensure_pillow() -> None:
    try:
        import PIL  # noqa: F401
        print("[1/4] Pillow 依赖已就绪（assets 子命令可检查图片尺寸）。")
    except ImportError:
        print("[1/4] 未检测到 Pillow。assets 子命令仍可用，但会跳过图片尺寸/长宽比检查。")
        print("      需要完整检查请执行： python install.py --with-pillow")


def optional_pillow_install() -> None:
    print("[1/4] 正在安装 Pillow ...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pillow"])


def copy_skill_tree(src: Path, dst: Path) -> None:
    """安装/覆盖主目录；若目标已存在则保留其中的 .git，避免抹掉本地版本历史。"""
    git_backup = None
    if dst.exists() and not dst.is_symlink():
        git_dir = dst / ".git"
        if git_dir.is_dir():
            git_backup = dst.parent / (dst.name + ".gitbak")
            if git_backup.exists():
                shutil.rmtree(git_backup)
            shutil.move(str(git_dir), str(git_backup))
        for child in dst.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink(missing_ok=True)
    elif dst.is_symlink() or dst.is_file():
        dst.unlink()

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name in IGNORE_NAMES:
            continue
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(item, target,
                            ignore=lambda _d, names: [n for n in names if n in IGNORE_NAMES])
        else:
            shutil.copy2(item, target)

    if git_backup is not None:
        shutil.rmtree(dst / ".git", ignore_errors=True)
        shutil.move(str(git_backup), str(dst / ".git"))


def link_or_copy(src: Path, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        if platform.system() == "Windows" and dst.is_dir() and not dst.is_symlink():
            subprocess.run(["cmd", "/c", "rmdir", str(dst)], capture_output=True)
        if dst.exists() or dst.is_symlink():
            if dst.is_symlink() or dst.is_file():
                dst.unlink()
            else:
                shutil.rmtree(dst)

    if platform.system() == "Windows":
        proc = subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)],
                              capture_output=True, text=True)
        if proc.returncode == 0 and dst.exists():
            return "目录联接 (Junction)"
    else:
        try:
            dst.symlink_to(src, target_is_directory=True)
            return "软链接 (Symlink)"
        except OSError:
            pass

    copy_skill_tree(src, dst)
    return "目录复制 (Copy)"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    skip_tests = "--skip-tests" in argv

    print(f"=== 开始安装 / 更新「{SKILL_NAME}」 ===")

    if "--with-pillow" in argv:
        optional_pillow_install()
    else:
        ensure_pillow()

    if HERE.resolve() != CANONICAL_DIR.resolve():
        print(f"[2/4] 正在安装主技能目录 -> {CANONICAL_DIR}")
        copy_skill_tree(HERE, CANONICAL_DIR)
    else:
        print(f"[2/4] 当前已在主技能目录 -> {CANONICAL_DIR}")

    print("[3/4] 正在同步挂载到各智能体技能目录：")
    for target in MOUNT_TARGETS:
        mode = link_or_copy(CANONICAL_DIR, target)
        print(f"  - {target} [{mode}]")

    if skip_tests:
        print("[4/4] 已跳过自检（--skip-tests）。")
    else:
        print("[4/4] 正在运行 34 项回归测试验收 ...")
        test_script = CANONICAL_DIR / "tests" / "run_tests.py"
        proc = subprocess.run([sys.executable, str(test_script)], text=True)
        if proc.returncode != 0:
            print("× 自检未通过，请检查上方报错信息。", file=sys.stderr)
            return 1
        print("\n√ 安装与 34 项自检全部通过！")

    print(f"  主安装路径：{CANONICAL_DIR}")
    print("  已支持终端：Antigravity / Claude Code / Codex / DSH")
    print("\n快速开始：")
    print(f'  python "{CANONICAL_DIR}/scripts/hw.py" config --task 文生视频 --duration 45 --aspect 9:16 --resolution 1080P')
    print(f'  python "{CANONICAL_DIR}/scripts/hw.py" lint 提示词.md')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

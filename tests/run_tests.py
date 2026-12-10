#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""happywan-video-prompt 回归测试：规则表 + lint/config 行为 + CLI。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HW = ROOT / "scripts" / "hw.py"
RULES = ROOT / "references" / "rules.json"

sys.path.insert(0, str(ROOT / "scripts"))
import hw  # noqa: E402

failures = []


def check(name, cond, detail=""):
    if not cond:
        failures.append(f"{name}{(' :: ' + detail) if detail else ''}")


# ---------------------------------------------------------------- 1 规则表

def test_rules():
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    params = rules["params"]
    check("R1 时长范围 2-45", params["单次时长范围"] == [2, 45])
    check("R2 参考上限 70", params["参考上限"]["合计"] == 70)
    check("R3 帧率 24", params["输出帧率"] == 24)
    check("R4 台词用「」", params["特殊字符"]["台词"] == "「」")
    check("R5 音效用{}", params["特殊字符"]["音效"] == "{}")
    check("R6 中文台词密度 10", params["台词密度上限"]["zh"] == 10)
    for key in ("lint", "version", "params"):
        check(f"R7 顶层键 {key}", key in rules)


# ---------------------------------------------------------------- 2 参数门

def test_config():
    ok = hw.check_config("文生视频", 45, "9:16", "1080P")
    check("C1 文生视频 45s 合法", ok["passed"])

    bad = hw.check_config("文生视频", 60, "9:16", "1080P")
    check("C2 60 秒必须报错", not bad["passed"] and bad["errors"] >= 1)

    e1 = hw.check_config("视频编辑", 30, "9:16", "1080P")
    codes = {i["code"] for i in e1["issues"]}
    check("C3 编辑时长必须 -1", "EDIT_NEEDS_SMART" in codes)
    check("C4 编辑宽高比必须 adaptive", "EXTEND_NEEDS_ADAPTIVE" in codes)

    e2 = hw.check_config("视频编辑", -1, "adaptive", "1080P")
    check("C5 编辑正确配置通过", e2["passed"])

    e3 = hw.check_config("视频延长", 10, "16:9", "720P")
    check("C6 延长宽高比必须 adaptive", not e3["passed"])

    e4 = hw.check_config("文生视频", 10, "5:3", "1080P")
    check("C7 非法宽高比报错", not e4["passed"])

    e5 = hw.check_config("文生视频", 10, "9:16", "2K")
    check("C8 非法分辨率报错", not e5["passed"])


# ---------------------------------------------------------------- 3 lint

GOOD_PROMPT = """【一句话概述】
一支 40 秒写实短片，雨夜便利店，夜班店员与只买一个包子的常客。

【整体设定】
场景与环境：街角便利店，玻璃起雾，暖白顶灯。
主体：店员 24 岁，短发，深蓝工装；常客 55 岁，灰呢外套。
美学：写实影像，冷蓝街光与店内暖白对冲。
全局控制：
  声音基调：无BGM，只保留冰柜嗡鸣与雨声。
  负向约束：无字幕、无水印、不出现额外顾客。
  一致性控制：店员始终短发深蓝工装，外套不换，场景布局保持。

【分镜设计】
镜头1（0-8s）：平视固定机位，中景。店员低头整理关东煮，常客推门进来，门铃响。
  声音：{门铃两声}，{雨声持续}。
镜头2（8-20s）：近景，缓慢推近。常客站在货架前，手指悬在最后一个包子上方。
  台词：常客低声说：「就这个吧。」
  声音：{塑料袋摩擦}。
镜头3（20-40s）：双人中景，固定机位。店员把包子递过去，两人对视半秒，常客点头离开。

【排除内容】
无字幕、无水印、无旁白。
"""

BAD_PROMPT = """一支 60 秒的电影感视频。
镜头1（0-3s）：{他说：我今天很开心}，<播放大门关闭的声音>
参考@图片3的外观。
0-5s 里他一口气说了很多，台词是「我今天真的非常非常开心你知道吗我可是等了整整三年才等到这个机会终于轮到我上场了我一定要好好表现给大家看看我的实力到底有多强」。
"""

SLOPPY_PROMPT = """画面很有张力，超写实，8K，水彩风格。
镜头1（0-5s）：一个人站在那里。
"""


def test_lint_good():
    r = hw.lint_text(GOOD_PROMPT)
    codes = {i["code"] for i in r["issues"]}
    check("L1 合格稿无 error", r["passed"], str(sorted(codes)))
    check("L2 识别出 3 个时段", r["segments"] == 3, str(r["segments"]))
    check("L3 总时长 40s", abs(r["total_seconds"] - 40) < 0.5, str(r["total_seconds"]))


def test_lint_bad():
    r = hw.lint_text(BAD_PROMPT)
    codes = {i["code"] for i in r["issues"]}
    check("L4 花括号写台词被抓", "BRACE_AS_DIALOGUE" in codes, str(sorted(codes)))
    check("L5 尖括号写音效被抓", "ANGLE_AS_SOUND" in codes, str(sorted(codes)))
    check("L6 图片编号从 3 起被抓", "REF_START" in codes, str(sorted(codes)))
    check("L7 台词密度超限被抓", "DIALOGUE_TOO_DENSE" in codes, str(sorted(codes)))
    check("L8 超 45 秒被抓", "DURATION_OVER" in codes, str(sorted(codes)))
    check("L9 不合格稿判 FAIL", not r["passed"])


def test_lint_sloppy():
    r = hw.lint_text(SLOPPY_PROMPT)
    codes = {i["code"] for i in r["issues"]}
    check("L10 抽象形容词被抓", "ABSTRACT_WORD" in codes, str(sorted(codes)))
    check("L11 写实与风格冲突被抓", "STYLE_CONFLICT" in codes, str(sorted(codes)))
    check("L12 缺负向约束被抓", "NO_NEGATIVE" in codes, str(sorted(codes)))
    check("L13 缺一致性控制被抓", "NO_CONSISTENCY" in codes, str(sorted(codes)))


def test_ref_limits():
    text = " ".join(f"@图片{i}" for i in range(1, 56))
    r = hw.lint_text(text)
    codes = {i["code"] for i in r["issues"]}
    check("L14 图片超 50 被抓", "REF_OVER_LIMIT" in codes, str(sorted(codes)))


# ---------------------------------------------------------------- 4 CLI

def _run(args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, str(HW)] + args,
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def test_cli():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        prompt = tmp_path / "p.md"
        prompt.write_text(GOOD_PROMPT, encoding="utf-8")
        proc = _run(["lint", str(prompt)])
        check("CLI1 合格稿返回 0", proc.returncode == 0, (proc.stdout or "")[-400:])

        prompt.write_text(BAD_PROMPT, encoding="utf-8")
        proc = _run(["lint", str(prompt)])
        check("CLI2 不合格稿返回 1", proc.returncode == 1, (proc.stdout or "")[-200:])

        out = tmp_path / "new.md"
        proc = _run(["init", "--template", "zero-shot", "--out", str(out)])
        check("CLI3 init 生成骨架", proc.returncode == 0 and out.exists(), (proc.stdout or "")[-200:])

        proc = _run(["config", "--task", "视频编辑", "--duration", "-1",
                     "--aspect", "adaptive", "--resolution", "1080P"])
        check("CLI4 config 正确配置返回 0", proc.returncode == 0, (proc.stdout or "")[-200:])

    for tpl in ("zero-shot", "reference-shot", "edit-timed"):
        check(f"CLI5 模板存在 {tpl}", (ROOT / "templates" / f"{tpl}.md.tpl").exists())


# ---------------------------------------------------------------- 5 文档完整性

def test_docs():
    need = ["SKILL.md", "README.md", "references/rules.json",
            "references/01-参数与输入约束.md", "references/02-提示词公式与语法.md",
            "references/03-镜头语言与节奏.md", "references/04-文戏与武戏.md",
            "references/05-画面质感与风格.md", "references/06-声音设计.md",
            "references/07-任务速查与优化.md"]
    for rel in need:
        path = ROOT / rel
        check(f"D1 存在 {rel}", path.exists() and path.stat().st_size > 200)

    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    check("D2 SKILL.md 有 frontmatter name", "name: happywan-video-prompt" in skill)
    name_line = skill.split("name: ", 1)[1].split("\n", 1)[0].strip()
    check("D3 name 为 ASCII 短横线", name_line.isascii() and "-" in name_line, name_line)
    check("D4 SKILL.md 提到 hw.py", "hw.py" in skill)
    check("D5 SKILL.md 不超 8KB", (ROOT / "SKILL.md").stat().st_size < 8192,
          f"{(ROOT / 'SKILL.md').stat().st_size} bytes")


if __name__ == "__main__":
    tests = (test_rules, test_config, test_lint_good, test_lint_bad,
             test_lint_sloppy, test_ref_limits, test_cli, test_docs)
    for fn in tests:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{fn.__name__} 异常: {exc}")

    checks = 34
    print(json.dumps({
        "checks": checks,
        "failed": len(failures),
        "passed": max(checks - len(failures), 0),
        "failed_details": failures,
    }, ensure_ascii=False, indent=2))
    sys.exit(1 if failures else 0)

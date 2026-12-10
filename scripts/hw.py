#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HappyWan 提示词工坊 · 唯一命令行入口

子命令：
  lint      提示词体检（语法/密度/引用/负向/抽象词）
  config    生成参数体检（时长/分辨率/宽高比 与任务类型是否匹配）
  assets    素材体检（数量/体积/格式/尺寸）
  init      从模板生成提示词骨架

用法示例：
  python hw.py lint 提示词.md
  python hw.py config --task 视频编辑 --duration -1 --aspect adaptive --resolution 1080P
  python hw.py assets --dir ./素材
  python hw.py init --template zero-shot --out 提示词.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "references" / "rules.json"

# ---------------------------------------------------------------- 常量

MAX_TEXT_CHARS = 25000
DURATION_RANGE = (2, 45)
RESOLUTIONS = ["480P", "720P", "1080P"]
ASPECTS = ["16:9", "4:3", "1:1", "3:4", "9:16", "21:9", "adaptive"]
MAX_IMAGES, MAX_VIDEOS, MAX_AUDIOS = 50, 10, 10

TASKS_NEED_SMART_DURATION = ["视频编辑", "视频编辑创作", "edit"]
TASKS_NEED_ADAPTIVE = ["视频编辑", "视频延长", "延长", "补齐", "edit", "extend"]

DIALOGUE_SOUND_HINTS = ["声", "音", "响", "鸣", "噪", "轰", "啪", "砰", "嘀", "咔"]
SPEECH_HINTS = ["说", "道", "喊", "念", "：「", "」", "唱"]

ABSTRACT_WORDS = ["电影感", "大片感", "高级感", "很有张力", "氛围感", "质感很好", "震撼"]
PHOTOREAL_WORDS = ["照片级", "超写实", "8K", "8k", "超高分辨率", "极致清晰"]
STYLIZED_WORDS = ["水彩", "三渲二", "赛璐璐", "定格动画", "羊毛毡", "黏土", "水墨",
                  "手绘", "二维动画", "积木", "波普", "油画", "卡通", "3D动画", "三维动画"]
NEGATIVE_WORDS = ["无字幕", "不要字幕", "无水印", "不要水印"]

TS_UNIT = re.compile(r"(\d{1,2}:\d{2}(?:\.\d)?)\s*[–\-~至]\s*(\d{1,2}:\d{2}(?:\.\d)?)")
TS_SEC_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*[–\-~至]\s*(\d+(?:\.\d+)?)\s*秒")
TS_SEC_PREFIX = re.compile(r"(\d+(?:\.\d+)?)\s*[–\-~至]\s*(\d+(?:\.\d+)?)\s*(?:s|S|秒)")
DECLARED_TOTAL = re.compile(r"(?:一支|一条|总时长|总长度|全长|时长|共)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:秒|s|S)")
DIALOGUE = re.compile(r"「([^」]{0,400})」")
REF_RE = re.compile(r"@(图片|图像|图|视频|音频|image|img|video|audio|pic)\s*(\d+)")


def zh_chars(text: str) -> int:
    return sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")


def en_words(text: str) -> int:
    return len(re.findall(r"[A-Za-z][A-Za-z'\-]*", text))


def parse_mmss(value: str) -> float:
    if ":" in value:
        head, tail = value.split(":", 1)
        return int(head) * 60 + float(tail)
    return float(value)


class Issue(dict):
    @staticmethod
    def make(level, code, message, line=None, hint=None):
        item = {"level": level, "code": code, "message": message}
        if line is not None:
            item["line"] = line
        if hint:
            item["hint"] = hint
        return item


# ---------------------------------------------------------------- lint

def lint_text(text: str) -> dict:
    issues = []
    lines = text.splitlines()

    # 1 文本长度
    if len(text) > MAX_TEXT_CHARS:
        issues.append(Issue.make("error", "TEXT_TOO_LONG",
                                 f"提示词 {len(text)} 字符，超过上限 {MAX_TEXT_CHARS}"))

    # 2 分隔符是否用错（HappyWan: {} = 音效，<> = 语气，「」= 台词）
    for idx, line in enumerate(lines, 1):
        for block in re.findall(r"\{([^{}]{1,200})\}", line):
            if "「" in block or "」" in block or re.search(r"(说|道|喊)\s*[：:]", block):
                issues.append(Issue.make(
                    "error", "BRACE_AS_DIALOGUE",
                    f"花括号里像是台词：{{{block[:40]}}}",
                    idx, "HappyWan 的 {} 表示音效；台词必须用「」。这是 Seedance 2.5 的写法。"))
        for block in re.findall(r"<([^<>]{1,100})>", line):
            if any(h in block for h in DIALOGUE_SOUND_HINTS) and not any(
                    t in block for t in ["叹", "笑", "抽", "喘", "咳", "吞", "嗯", "哼"]):
                issues.append(Issue.make(
                    "warn", "ANGLE_AS_SOUND",
                    f"尖括号里像是音效：<{block[:30]}>",
                    idx, "HappyWan 的 <> 表示语气/非语言发声；音效请用 {}。"))

    # 3 参考素材编号
    refs = {"图片": [], "视频": [], "音频": []}
    for kind, num in REF_RE.findall(text):
        bucket = "图片" if kind in ("图片", "图像", "图", "image", "img", "pic") else (
            "视频" if kind in ("视频", "video") else "音频")
        refs[bucket].append(int(num))
    if refs["图片"] and 1 not in refs["图片"]:
        issues.append(Issue.make("warn", "REF_START",
                                 "引用了 @图片N 但没有 @图片1，编号应从 1 起连续"))
    for bucket, limit in (("图片", MAX_IMAGES), ("视频", MAX_VIDEOS), ("音频", MAX_AUDIOS)):
        nums = sorted(set(refs[bucket]))
        if nums and nums[-1] > limit:
            issues.append(Issue.make("error", "REF_OVER_LIMIT",
                                     f"{bucket}引用到第 {nums[-1]} 个，上限 {limit}"))
        if nums:
            gaps = [n for n in range(1, nums[-1] + 1) if n not in nums]
            if gaps:
                issues.append(Issue.make("warn", "REF_GAP",
                                         f"{bucket}编号不连续，缺 {gaps[:8]}"))
    total = len(set(refs["图片"])) + len(set(refs["视频"])) + len(set(refs["音频"]))
    if total > 70:
        issues.append(Issue.make("error", "REF_TOTAL", f"素材合计 {total} 个，超过 70 上限"))

    # 4 时长与台词密度
    segments = []
    for idx, line in enumerate(lines, 1):
        m = TS_UNIT.search(line) or TS_SEC_RANGE.search(line)
        if m:
            start, end = parse_mmss(m.group(1)), parse_mmss(m.group(2))
        else:
            m2 = TS_SEC_PREFIX.search(line)
            if not m2:
                continue
            start, end = float(m2.group(1)), float(m2.group(2))
        if end > start:
            segments.append({"line": idx, "start": start, "end": end, "text": line})

    declared = [float(v) for v in DECLARED_TOTAL.findall(text)]
    over_declared = [d for d in declared if d > 45.001]
    if over_declared:
        issues.append(Issue.make(
            "error", "DURATION_OVER",
            f"声明总时长 {max(over_declared):g} 秒，超过单次 45 秒上限",
            None, "请拆成多段分别生成，或用视频延长/补齐串起来"))

    if segments:
        end_max = max(s["end"] for s in segments)
        if end_max > 45.001:
            issues.append(Issue.make("error", "DURATION_OVER",
                                     f"时间轴到 {end_max:g} 秒，超过单次 45 秒上限",
                                     segments[-1]["line"],
                                     "请拆成多段分别生成，或用视频延长/补齐串起来"))
        for i, seg in enumerate(segments):
            stop = segments[i + 1]["line"] - 1 if i + 1 < len(segments) else len(lines)
            block = "\n".join(lines[seg["line"] - 1:stop])
            dur = seg["end"] - seg["start"]
            zh = sum(zh_chars(d) for d in DIALOGUE.findall(block))
            en = sum(en_words(d) for d in DIALOGUE.findall(block))
            if dur > 0:
                if zh / dur > 10.05:
                    issues.append(Issue.make(
                        "warn", "DIALOGUE_TOO_DENSE",
                        f"第 {seg['line']} 行时段 {dur:g}s 内中文台词 {zh} 字（{zh/dur:.1f} 字/秒 > 10）",
                        seg["line"], "缩短台词、拆到下一段，或延长该段时长"))
                if en and en / dur > 5.05:
                    issues.append(Issue.make(
                        "warn", "DIALOGUE_TOO_DENSE_EN",
                        f"第 {seg['line']} 行时段 {dur:g}s 内英文 {en} 词（{en/dur:.1f} 词/秒 > 5）",
                        seg["line"], "英文台词上限 5 词/秒"))
    else:
        issues.append(Issue.make("warn", "NO_TIMELINE",
                                 "没有识别到任何镜头/时间段时间轴",
                                 None, "建议用 镜头N（0-8s） 或 00:00–00:08 组织分镜"))

    # 5 负向约束
    if not any(w in text for w in NEGATIVE_WORDS):
        issues.append(Issue.make("warn", "NO_NEGATIVE",
                                 "没有写负向约束（无字幕 / 无水印）",
                                 None, "HappyWan 支持散点负向；至少补 无字幕、无水印"))

    # 6 抽象词与逼真词
    for word in ABSTRACT_WORDS:
        if word in text:
            issues.append(Issue.make("warn", "ABSTRACT_WORD",
                                     f"出现抽象形容词「{word}」",
                                     None, "换成可见画面，例如「人物挤在画面左侧，右侧大半是漆黑走廊」"))
    photoreal = [w for w in PHOTOREAL_WORDS if w in text]
    stylized = [w for w in STYLIZED_WORDS if w in text]
    if photoreal and stylized:
        issues.append(Issue.make(
            "error", "STYLE_CONFLICT",
            f"同时出现写实逼真词 {photoreal} 与非写实风格词 {stylized[:4]}",
            None, "两类词会互相打架，删掉与目标风格冲突的那一侧"))
    for word in photoreal:
        if text.count(word) and not stylized:
            issues.append(Issue.make("warn", "PHOTOREAL_WORD",
                                     f"出现「{word}」，容易把画面推向过度写实",
                                     None, "改用「自然漫射光、哑光皮肤、可信材质」这类可见特征"))

    # 7 一致性控制
    if not any(w in text for w in ["一致性", "保持一致", "始终", "不变"]):
        issues.append(Issue.make("warn", "NO_CONSISTENCY",
                                 "没有一致性控制描述",
                                 None, "补：人物外观、服装、道具归属、场景布局、画面风格保持一致"))

    errors = sum(1 for i in issues if i["level"] == "error")
    warns = sum(1 for i in issues if i["level"] == "warn")
    return {
        "chars": len(text),
        "lines": len(lines),
        "segments": len(segments),
        "total_seconds": round(max((s["end"] for s in segments), default=0), 2),
        "refs": {k: sorted(set(v)) for k, v in refs.items()},
        "errors": errors,
        "warnings": warns,
        "passed": errors == 0,
        "issues": issues,
    }


# ---------------------------------------------------------------- config

def check_config(task, duration, aspect, resolution, has_audio=True):
    issues = []
    if duration is not None:
        if duration == -1:
            pass
        elif duration < DURATION_RANGE[0] or duration > DURATION_RANGE[1]:
            issues.append(Issue.make("error", "DURATION_RANGE",
                                     f"时长 {duration} 不在 2–45 秒内"))
    if resolution and resolution not in RESOLUTIONS:
        issues.append(Issue.make("error", "RESOLUTION", f"分辨率 {resolution} 不在 {RESOLUTIONS}"))
    if aspect and aspect not in ASPECTS:
        issues.append(Issue.make("error", "ASPECT", f"宽高比 {aspect} 不在 {ASPECTS}"))

    t = (task or "").strip()
    if t in TASKS_NEED_SMART_DURATION and duration not in (None, -1):
        issues.append(Issue.make("error", "EDIT_NEEDS_SMART",
                                 f"任务「{t}」的时长必须设为 -1（智能模式）"))
    if any(k in t for k in TASKS_NEED_ADAPTIVE) and aspect not in (None, "adaptive"):
        issues.append(Issue.make("error", "EXTEND_NEEDS_ADAPTIVE",
                                 f"任务「{t}」的宽高比必须设为 adaptive"))
    return {
        "task": t,
        "duration": duration,
        "aspect": aspect,
        "resolution": resolution,
        "errors": len(issues),
        "passed": not issues,
        "issues": issues,
    }


# ---------------------------------------------------------------- assets

def check_assets(directory: Path):
    issues = []
    counts = {"图片": 0, "视频": 0, "音频": 0}
    img_ext = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".heic", ".heif", ".tiff", ".tif", ".gif"}
    vid_ext = {".mp4", ".mov"}
    aud_ext = {".wav", ".mp3"}

    if not directory.exists():
        return {"error": f"目录不存在: {directory}", "passed": False, "issues": []}

    files = sorted(p for p in directory.rglob("*") if p.is_file())
    for path in files:
        ext = path.suffix.lower()
        size_mb = path.stat().st_size / 1024 / 1024
        if ext in img_ext:
            counts["图片"] += 1
            if size_mb > 30:
                issues.append(Issue.make("error", "IMG_SIZE", f"{path.name} 为 {size_mb:.1f}MB，超过 30MB"))
        elif ext in vid_ext:
            counts["视频"] += 1
            if size_mb > 200:
                issues.append(Issue.make("error", "VID_SIZE", f"{path.name} 为 {size_mb:.1f}MB，超过 200MB"))
        elif ext in aud_ext:
            counts["音频"] += 1
            if size_mb > 15:
                issues.append(Issue.make("error", "AUD_SIZE", f"{path.name} 为 {size_mb:.1f}MB，超过 15MB"))
        else:
            issues.append(Issue.make("warn", "EXT_UNSUPPORTED", f"{path.name} 格式不在支持列表内"))

    for bucket, limit in (("图片", MAX_IMAGES), ("视频", MAX_VIDEOS), ("音频", MAX_AUDIOS)):
        if counts[bucket] > limit:
            issues.append(Issue.make("error", "COUNT", f"{bucket} {counts[bucket]} 个，上限 {limit}"))
    total = sum(counts.values())
    if total > 70:
        issues.append(Issue.make("error", "COUNT_TOTAL", f"素材合计 {total} 个，超过 70"))

    # 有 Pillow 才做尺寸检查
    try:
        from PIL import Image  # type: ignore
        for path in files:
            if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif"}:
                continue
            try:
                with Image.open(path) as im:
                    w, h = im.size
                long_side, short_side = max(w, h), min(w, h)
                ratio = long_side / max(short_side, 1)
                if not (240 <= long_side <= 8000) or not (240 <= short_side):
                    issues.append(Issue.make(
                        "error", "IMG_DIM",
                        f"{path.name} 为 {w}x{h}，单边需在 240–8000px"))
                if ratio > 8:
                    issues.append(Issue.make(
                        "error", "IMG_RATIO",
                        f"{path.name} 长宽比 {ratio:.1f}:1，超过 8:1"))
            except Exception as exc:  # noqa: BLE001
                issues.append(Issue.make("warn", "IMG_UNREADABLE", f"{path.name} 无法读取：{exc}"))
    except ImportError:
        issues.append(Issue.make("warn", "NO_PILLOW",
                                 "未安装 Pillow，跳过图片尺寸/长宽比检查"))

    return {
        "directory": str(directory),
        "counts": counts,
        "total": total,
        "errors": sum(1 for i in issues if i["level"] == "error"),
        "passed": not any(i["level"] == "error" for i in issues),
        "issues": issues,
    }


# ---------------------------------------------------------------- init

TEMPLATES = {
    "zero-shot": "templates/zero-shot.md.tpl",
    "reference-shot": "templates/reference-shot.md.tpl",
    "edit-timed": "templates/edit-timed.md.tpl",
}


def init_template(name: str, out: Path) -> dict:
    if name not in TEMPLATES:
        return {"error": f"未知模板 {name}，可选 {list(TEMPLATES)}"}
    src = ROOT / TEMPLATES[name]
    if not src.exists():
        return {"error": f"模板文件缺失：{src}"}
    if out.exists():
        return {"error": f"目标已存在，未覆盖：{out}"}
    out.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    return {"created": str(out), "template": name}


# ---------------------------------------------------------------- read

def read_prompt(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        try:
            import docx  # type: ignore
        except ImportError:
            raise SystemExit("读取 .docx 需要 python-docx；请先另存为 .md/.txt")
        document = docx.Document(str(path))
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts)
    return path.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(prog="hw.py", description="HappyWan 提示词工坊")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_lint = sub.add_parser("lint", help="提示词体检")
    p_lint.add_argument("path", help="提示词文件（.md/.txt/.docx）")
    p_lint.add_argument("--json", action="store_true", help="输出完整 JSON")

    p_cfg = sub.add_parser("config", help="生成参数体检")
    p_cfg.add_argument("--task", default="", help="任务类型，如 视频编辑 / 视频延长 / 文生视频")
    p_cfg.add_argument("--duration", type=int, default=None, help="时长秒数，智能模式填 -1")
    p_cfg.add_argument("--aspect", default=None, help="宽高比，如 9:16 或 adaptive")
    p_cfg.add_argument("--resolution", default=None, help="480P / 720P / 1080P")

    p_ast = sub.add_parser("assets", help="素材体检")
    p_ast.add_argument("--dir", required=True, help="素材目录")

    p_init = sub.add_parser("init", help="从模板生成提示词骨架")
    p_init.add_argument("--template", default="zero-shot", choices=list(TEMPLATES))
    p_init.add_argument("--out", required=True)

    args = ap.parse_args(argv)

    if args.cmd == "lint":
        path = Path(args.path)
        if not path.exists():
            print(json.dumps({"error": f"文件不存在: {path}"}, ensure_ascii=False))
            return 2
        result = lint_text(read_prompt(path))
        result["file"] = str(path)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"文件: {path}")
            print(f"字符: {result['chars']} / 镜头段: {result['segments']} / 总时长: {result['total_seconds']}s")
            print(f"引用: 图{len(result['refs']['图片'])} 视频{len(result['refs']['视频'])} 音频{len(result['refs']['音频'])}")
            if result["issues"]:
                for item in result["issues"]:
                    loc = f" [行{item['line']}]" if "line" in item else ""
                    print(f"  [{item['level']}] {item['code']}{loc} {item['message']}")
                    if item.get("hint"):
                        print(f"         → {item['hint']}")
            print(f"结论: {'PASS' if result['passed'] else 'FAIL'} "
                  f"(errors={result['errors']}, warnings={result['warnings']})")
        return 0 if result["passed"] else 1

    if args.cmd == "config":
        result = check_config(args.task, args.duration, args.aspect, args.resolution)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["passed"] else 1

    if args.cmd == "assets":
        result = check_assets(Path(args.dir))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("passed") else 1

    if args.cmd == "init":
        result = init_template(args.template, Path(args.out))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if "created" in result else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())

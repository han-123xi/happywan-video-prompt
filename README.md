# happywan-video-prompt · HappyWan 提示词工坊 v1.0

从官方《HappyWan 模型使用指南》提炼的提示词技能：把创作需求/剧本变成 HappyWan 能直接执行的提示词，并做机器体检。

## 结构

```
SKILL.md                       入口（DSH/Claude Code 读取）
references/
  01-参数与输入约束.md          时长/分辨率/宽高比/媒体上限/计费
  02-提示词公式与语法.md        两档公式/绑定/特殊字符/负向
  03-镜头语言与节奏.md          景别运镜/复合运镜/节奏
  04-文戏与武戏.md              表演控制/详略得当/动作编排
  05-画面质感与风格.md          真实感/影像风格/光影色彩/非写实
  06-声音设计.md                人声/音效/音乐/方言/时序
  07-任务速查与优化.md          任务分类/编辑三轴/FAQ 清单
  rules.json                    机器真源
templates/                      三个可直接用的骨架
scripts/hw.py                   lint / config / assets / init
tests/run_tests.py              回归测试
```

## 快速开始

```bash
python scripts/hw.py config --task 文生视频 --duration 45 --aspect 9:16 --resolution 1080P
python scripts/hw.py init --template zero-shot --out 提示词.md
python scripts/hw.py lint 提示词.md
python scripts/hw.py assets --dir ./素材
```

`lint` 返回码：0 = PASS，1 = FAIL。输出含 error/warning 明细与修复建议。

## 安装位置

- 真身：`~/.agents/skills/happywan-video-prompt`
- `~/.dsh/skills/happywan-video-prompt` 为 Junction，供 DSH 扫描

DSH 要求 `name` 匹配 `^[a-z0-9]+(?:-[a-z0-9]+)*$`，所以 frontmatter 用 ASCII 名；中文名会在 DSH 里被静默丢弃。

## 数据来源

《HappyWan模型使用指南》（官方文档，v5.0 系列同源页面）。提炼时保留全部硬参数，剔除案例视频与配图，案例提示词的**结构性写法**单独沉淀到 templates。

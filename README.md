# Skill Usage Stats

> **你装了 300 个 Skill，真正用过的可能只有 5 个。**
> 找出那些长期不用的 Skill——它们每一轮对话都在悄悄占用你的上下文。

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)
![Agents](https://img.shields.io/badge/works%20with-Claude%20Code%20%7C%20Codex%20%7C%20Hermes%20%7C%20dsh-purple)

[English](README-EN.md) | 简体中文

---

## 痛点：Skill 越装越多，上下文越来越贵

Agent Skills 很好用，但装多了会变成一个新问题：

- **每个 Skill 的名字 + 描述都会进入每轮请求的系统提示**（Skill Listing / Catalog）。装几十上百个插件后，光是技能列表就可能占掉几万字符；
- Claude Code 等客户端还会对技能列表做 **budget 截断**——Skill 太多时，连真正有用的技能描述都会被压缩，触发准确率下降；
- 你可能装了一堆「看起来很香」的 Skill，但**从没用过**，或者只用过一次就再也没碰；
- 每个 Agent（Claude Code、Codex、Hermes、dsh）各自装各自的，根本不知道哪些是「僵尸 Skill」。

**Skill Usage Stats** 就是给 Skill 做「死代码分析」的小工具：

- 📊 **自动统计** 每个 Skill 被调用了多少次、最近一次什么时候用的
- 🏆 随时 `top N` / `bottom N` / `unused`，按你的要求列出**最常用**或**最不常用**的技能
- 🧹 让清理有据可依：长期 0 次调用的技能优先关闭/删除，释放技能列表预算
- 🔄 支持一键**清零**（自动备份旧数据）
- 🔌 **多 Agent 兼容**：Claude Code / Codex CLI / Hermes Agent / DeepSeek Harness (dsh) 以及任意 Agent Skills 兼容客户端
- 🪶 **零依赖、纯本地**：单个 Python 标准库脚本，无网络请求、无遥测，数据只存在你的机器上

---

## 效果预览

```text
$ python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py summary

技能使用频率 Summary (Top 10)
累计调用 42 次 · 已使用 7 个技能 · 已知技能 300 个 · 记录更新时间 2026-12-18T10:22:14+08:00
   #     次数  最近使用                 技能                          说明
   1       15  2026-12-18 10:20:01  superpowers:brainstorming     You MUST use this before any creative work - creating feature…
   2        9  2026-12-18 09:58:12  mattpocock-skills:code-review Review the changes since a fixed point along two axes: Standar…
   3        6  2026-12-17 22:31:40  varch                         Decompose an IP requirement into submodules, define interfac…
   ...

$ python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py bottom 5
技能使用频率 Bottom 5（含从未使用的技能）
   #     次数  最近使用                 技能                                    说明
   1        0  -                    agent-skills:accessibility-engineering  Audits existing interfaces for WCAG 2.2 AA conformance and r…
   2        0  -                    agent-skills:api-and-interface-design   Guides stable API and interface design. Use when designing A…
   ...

$ python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py unused
从未使用过的技能（293 个）
...

提示：从未调用的技能仍会占用每轮上下文的技能列表预算。Claude Code 可用 /skills
或 settings.json 的 skillOverrides 设为 "off" / "name-only"，或 /plugin disable 停用整个插件。
```

也可以在 Agent 对话里直接用自然语言：

> 「统计一下技能使用频率」
> 「列一下使用频率最高的 10 个技能」
> 「列一下使用频率最低的 20 个技能」
> 「哪些技能还没用过？」
> 「清零技能统计」

---

## 安装

### 方式一：一键安装脚本（推荐）

```bash
git clone https://github.com/Fantasy1220/skill-usage-stats.git
cd skill-usage-stats
python3 scripts/install.py
```

脚本会自动探测本机已安装的 Agent，并做对应配置：

| Agent | 技能安装目录 | 使用记录方式 |
| --- | --- | --- |
| **Claude Code** | `~/.claude/skills/skill-usage-stats/` | 自动写入 `~/.claude/settings.json` 的 `PostToolUse`（Skill）和 `UserPromptExpansion`（slash command）hooks，**实时自动统计** |
| **Codex CLI** | `~/.codex/skills/skill-usage-stats/` + `~/.agents/skills/skill-usage-stats/` | 查询时自动解析 `~/.codex/sessions/**/*.jsonl`（含 `archived_sessions`）回填 |
| **Hermes Agent** | `~/.hermes/skills/skill-usage-stats/` | 查询时自动解析 `~/.hermes/sessions/session_*.json` 中的 `skill_view` 调用回填 |
| **DeepSeek Harness (dsh)** | `~/.dsh/skills/skill-usage-stats/` + `~/.agents/skills/skill-usage-stats/` | 查询时自动解析 `~/.dsh/sessions/**/session*.jsonl.zstd` 回填（需要 `zstd`/`zstdcat` 或 Python `zstandard`） |

常用参数：

```bash
python3 scripts/install.py --agents claude          # 只装 Claude Code
python3 scripts/install.py --agents all             # 所有支持的 Agent
python3 scripts/install.py --agents all --sync      # 安装后顺便回填历史会话日志
python3 scripts/install.py --uninstall              # 卸载（移除技能目录 + Claude hooks）
python3 scripts/install.py --uninstall --purge-data # 卸载并删除统计/归档数据
```

安装/卸载修改 `settings.json` 前会自动备份为 `settings.json.bak.<时间戳>`。

### 方式二：通过 Agent Skills CLI（skills.sh，支持 70+ Agent）

```bash
npx skills add Fantasy1220/skill-usage-stats
```

适合 Cursor、Copilot、Gemini CLI 等任意支持 Agent Skills 标准的客户端。注意：非 Claude Code 客户端没有内置 hooks 时，靠 `stats.py sync` 回填或 `stats.py record` 手动记录。

### 方式三：手动复制

把本仓库的 `SKILL.md` 和 `scripts/` 复制到你的 Agent 全局技能目录下的 `skill-usage-stats/`，例如：

```text
~/.claude/skills/skill-usage-stats/{SKILL.md,scripts/}
~/.codex/skills/skill-usage-stats/{SKILL.md,scripts/}
~/.hermes/skills/skill-usage-stats/{SKILL.md,scripts/}
~/.dsh/skills/skill-usage-stats/{SKILL.md,scripts/}
~/.agents/skills/skill-usage-stats/{SKILL.md,scripts/}
```

Claude Code 用户别忘了在 `~/.claude/settings.json` 添加 hooks（直接跑 `install.py --agents claude` 会自动配好）：

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Skill",
        "hooks": [
          {
            "type": "command",
            "command": "/usr/bin/python3 /home/<you>/.claude/skills/skill-usage-stats/scripts/record.py",
            "timeout": 3
          }
        ]
      }
    ],
    "UserPromptExpansion": [
      {
        "matcher": "*",
        "hooks": [
          {
            "type": "command",
            "command": "/usr/bin/python3 /home/<you>/.claude/skills/skill-usage-stats/scripts/record.py",
            "timeout": 3
          }
        ]
      }
    ]
  }
}
```

---

## 使用

### 在对话里直接问 Agent

装好后，你只要说：

| 你说 | 它执行 |
| --- | --- |
| 统计一下技能使用频率 | `stats.py summary` |
| 最常用的 10 个技能 | `stats.py top 10` |
| 使用频率最低的 20 个技能 | `stats.py bottom 20` |
| 哪些技能从来没用过 | `stats.py unused` |
| 把所有技能按使用次数排序 | `stats.py all` |
| 清零技能统计 | `stats.py reset --yes`（旧数据归档） |

### 命令行

```bash
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py summary
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py top 10
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py bottom 20        # 含 0 次
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py bottom 20 --used-only
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py unused
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py all --json     # 方便脚本处理
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py sync           # 手动回填会话日志
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py reset --yes    # 清零
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py record my-skill  # 手动补记
```

查询命令默认先做一次增量日志同步（`--no-sync` 可关闭），因此 Codex / Hermes / dsh 的调用也会被自动纳入统计。

---

## 它是怎么工作的

```text
   Claude Code ──hooks(PostToolUse Skill / UserPromptExpansion)──┐
                                                           │
   Codex CLI   ──~/.codex/sessions/*.jsonl  ──┐            │
   Hermes      ──~/.hermes/sessions/*.json   ──┼─ sync ──►  ~/.skill-usage-stats/usage.json
   dsh         ──~/.dsh/sessions/*.zstd      ──┘            (计数/首次/最近使用)
                                                           │
   任意 Agent ──SKILL.md → stats.py summary/top/bottom/unused/reset
```

- **技能清单发现**：自动扫描 `~/.claude/skills`、已启用插件、`~/.codex/skills`、`~/.agents/skills`、`~/.hermes/skills`、`~/.dsh/skills`，所以 `bottom` / `unused` 能列出**从没调用过的 0 次技能**，而不只是调用过的；
- **实时记录**：Claude Code hooks 在每次 Skill 调用 / 直接 slash 调用时写入计数，并用 `tool_use_id` 去重；
- **日志回填**：`sync` 增量读取各 Agent 会话日志，通过工具调用（`Skill` / `skill_view` / dsh `skill`）或 `<skill_content name="...">` 提取技能名，并用游标 + 事件 ID 去重，重复运行不会重复计数；
- **清零**：`reset --yes` 会把旧 `usage.json` 归档到 `archive/` 后重新开始，并保留同步游标，避免下次查询把历史又加回来。

### 数据与隐私

- 所有数据都在本地 `~/.skill-usage-stats/`（可用环境变量 `SKILL_USAGE_STATS_DIR` 改目录）
- 不联网、不上传、无遥测
- `usage.json` 只包含：技能名、调用次数、首次/最近使用时间、最近会话 ID
- `reset` 前自动备份；卸载时默认保留数据（`--purge-data` 才会删除）

---

## 清理建议（怎么用统计结果瘦身）

1. 跑 `stats.py bottom 50` 或 `stats.py unused`，找出长期 0 次 / 极少使用的技能；
2. **Claude Code**：
   - 单个技能：在 **`/skills`** 面板关闭，或在 `~/.claude/settings.json` 用 `skillOverrides` 将其设为 `"name-only"`（只在列表显示名字）或 `"off"`（完全隐藏）；
   - 整个插件：`/plugin disable <plugin>` 或 `claude plugin uninstall <plugin>`；
   - 如果技能列表仍然紧张，可以微调 `skillListingBudgetFraction`（Claude Code 每轮技能列表预算占比，默认 `0.01`）。
3. **Codex / Hermes / dsh**：删除对应技能目录（`~/.codex/skills/<name>`、`~/.hermes/skills/...`、`~/.dsh/skills/<name>`、`~/.agents/skills/<name>`）或停用对应插件；
4. 过一段时间再回来看 `unused` / `bottom`，持续保持技能列表精简。

---

## 兼容性说明与已知限制

| 能力 | Claude Code | Codex CLI | Hermes Agent | dsh |
| --- | --- | --- | --- | --- |
| 安装为 Skill（模型/用户可调用） | ✅ `~/.claude/skills` | ✅ `~/.codex/skills` + `~/.agents/skills` | ✅ `~/.hermes/skills` | ✅ `~/.dsh/skills` + `~/.agents/skills` |
| 实时自动计数 | ✅ hooks | ➖ | ➖ | ➖ |
| 从会话日志回填 | ✅ `.jsonl` | ✅ rollout `.jsonl`（启发式） | ✅ `session_*.json` | ✅ `.jsonl.zstd`（试探性） |
| 手动 `record` | ✅ | ✅ | ✅ | ✅ |

- 非 Claude Code 的 Agent 日志格式可能随版本变化，回填解析做的是**尽力而为**的匹配；如果某个版本格式变了，可以用 `stats.py record <skill>` 手动补记，或欢迎 PR 适配。
- Hermes 只解析 `~/.hermes/sessions/session_*.json` 中的 `skill_view` 工具调用；更早/其它存储（如 `state.db`）未纳入。
- dsh 的 zstd 日志解析需要系统有 `zstd`/`zstdcat` 命令（或 Python 安装了 `zstandard`）。
- 清零计数不会删除历史会话日志；同步游标会保留，已统计过的事件不会被重复加回。
- 只统计「Skill 被调用/加载」的事件；某些客户端里用户在 UI 中禁用/启用技能不算调用。

---

## 开发与测试

纯 Python 标准库，无需安装任何依赖。运行测试：

```bash
python3 -m unittest discover -s tests -v
```

仓库结构：

```text
skill-usage-stats/
├── SKILL.md              # Agent Skills 标准入口（Claude Code / Codex / Hermes / dsh / 通用）
├── README.md
├── LICENSE
├── scripts/
│   ├── common.py         # 多 Agent 技能清单发现 + 原子存储
│   ├── record.py         # Claude Code hooks 记录入口
│   ├── sync_sessions.py  # Claude/Codex/Hermes/dsh 会话日志回填
│   ├── stats.py          # 查询 / 清零 / 手动记录 CLI
│   └── install.py        # 多 Agent 安装/卸载脚本
└── tests/
    └── test_smoke.py
```

---

## License

MIT

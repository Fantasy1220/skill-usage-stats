---
name: skill-usage-stats
description: 统计并查询所有 Agent 技能（Skill）的使用频率：最常使用 Top N、最少使用/从未使用过的技能、按频率排序，以及清零统计。当用户问“技能使用频率/使用次数/技能统计/最常用技能/最不常用技能/哪些技能没用过/清理技能统计/清零技能统计/哪些 skill 可以删掉/关闭”等问题时使用。
---

# Skill Usage Stats

统计本机所有其它技能（skill）被使用的次数，帮用户找出**长期不用、白占上下文**的技能，方便清理或关闭。

支持多 Agent：
- **Claude Code**：hooks 实时自动记录（`PostToolUse` Skill + `UserPromptExpansion` slash_command）
- **Codex CLI / Hermes Agent / DeepSeek Harness (dsh)**：脚本查询时自动回填解析各自会话日志；也支持手动 `record`
- 无论哪种 Agent，只要运行了本 skill 的脚本就可以查询统一数据
- 忽略 `skill-usage-stats` 自身

数据目录：`~/.skill-usage-stats/`（可用环境变量 `SKILL_USAGE_STATS_DIR` 覆盖）
- `usage.json`：技能 -> 次数 / 首次 / 最近使用时间
- `sync_state.json`：日志同步游标与事件去重
- `archive/`：每次清零前的旧数据备份

## 常用操作

脚本位于本 skill 目录的 `scripts/` 下（安装到 `~/.claude/skills/skill-usage-stats/scripts/` 时路径如下；其他 Agent 请使用实际安装路径）：

```bash
# 概览：累计调用、已使用/已知技能数、Top 10
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py summary

# 频率最高 Top N（默认 20）
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py top 10

# 频率最低 Bottom N（默认包含从未用过的 0 次技能）
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py bottom 20
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py bottom 20 --used-only

# 所有从未使用过的技能
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py unused

# 全部技能按频率排序
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py all

# 手动同步各 Agent 会话日志（查询命令默认会自动同步）
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py sync

# 清零（仅在用户明确要求“清零/重置”时执行；旧数据自动归档）
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py reset --yes

# 手动补记一次（一般不需要）
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py record <skill-name>
```

所有查询命令都支持 `--json`（以及 `--no-sync` 跳过日志扫描）；`sync` 支持 `--agent claude|codex|hermes|dsh|all`。

## 行为约定

- 用户问“最常用/频率最高” → `top N`
- 用户问“最不常用/频率最低/哪些没用过/哪些可以删” → `bottom N` 或 `unused`
- 用户问“统计一下技能使用情况” → `summary`，必要时附完整排行
- 用户说“清零/重置技能统计” → 运行 `stats.py reset --yes`，并告知归档路径
- 用户没有明确说清零时，**不要修改**任何统计数据；本 skill 只做查询和记录
- 可以帮用户根据 `unused` 结果给出清理建议：在 Claude Code 中用 `/skills` 或 `settings.json` 的 `skillOverrides` 将技能设为 `"name-only"` / `"off"`，或用 `/plugin disable` 停用插件；其它 Agent 删除对应技能目录或停用插件

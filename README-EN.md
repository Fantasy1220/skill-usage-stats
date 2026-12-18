# Skill Usage Stats

> **You installed 300 skills. You probably used 5 of them.**
> Find the skills you never use — they silently eat your context on every single turn.

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)
![Agents](https://img.shields.io/badge/works%20with-Claude%20Code%20%7C%20Codex%20%7C%20Hermes%20%7C%20dsh-purple)

English | [简体中文](README.md)

---

## The Problem: Too Many Skills, Too Much Context

Agent Skills are great — until you install too many of them:

- **Every skill's name and description is injected into every request** (skill listing / catalog). After a few dozen plugins, the skill listing alone can consume tens of thousands of characters;
- Clients like Claude Code also apply a **skill-listing budget** — when you have too many skills, descriptions get truncated, which hurts trigger accuracy for the skills you actually need;
- You install lots of "cool-looking" skills that you **never use**, or use once and forget;
- Each agent (Claude Code, Codex, Hermes, dsh) keeps its own skill directories, and you have no idea which ones are dead weight.

**Skill Usage Stats** is dead-code analysis for your Agent Skills:

- 📊 **Automatic tracking** — how many times each skill was called, and when it was last used
- 🏆 `top N` / `bottom N` / `unused` — list the most- or least-used skills whenever you ask
- 🧹 Cleanup with evidence — disable or remove zero-usage skills and free up your skill-listing budget
- 🔄 One-command **reset** — with automatic backup of old data
- 🔌 **Multi-agent compatible** — Claude Code, Codex CLI, Hermes Agent, DeepSeek Harness (dsh), and any Agent Skills-compatible client
- 🪶 **Zero dependencies, fully local** — a single Python stdlib script, no network, no telemetry, data stays on your machine

---

## Preview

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

Or just ask your agent in natural language:

> "Show me my skill usage stats"
> "List the top 10 most used skills"
> "List the 20 least used skills"
> "Which skills have never been used?"
> "Reset skill usage stats"

---

## Installation

### Option 1 — One-line installer (recommended)

```bash
git clone https://github.com/Fantasy1220/skill-usage-stats.git
cd skill-usage-stats
python3 scripts/install.py
```

The installer detects which agents you have installed and configures each one:

| Agent | Skill install path | Usage tracking |
| --- | --- | --- |
| **Claude Code** | `~/.claude/skills/skill-usage-stats/` | Automatically writes `PostToolUse` (Skill) and `UserPromptExpansion` (slash command) hooks into `~/.claude/settings.json` — **live tracking** |
| **Codex CLI** | `~/.codex/skills/skill-usage-stats/` + `~/.agents/skills/skill-usage-stats/` | Queries incrementally parse `~/.codex/sessions/**/*.jsonl` (including `archived_sessions`) |
| **Hermes Agent** | `~/.hermes/skills/skill-usage-stats/` | Queries parse `skill_view` calls from `~/.hermes/sessions/session_*.json` |
| **DeepSeek Harness (dsh)** | `~/.dsh/skills/skill-usage-stats/` + `~/.agents/skills/skill-usage-stats/` | Queries parse `~/.dsh/sessions/**/session*.jsonl.zstd` (needs `zstd`/`zstdcat` or Python `zstandard`) |

Useful flags:

```bash
python3 scripts/install.py --agents claude          # Claude Code only
python3 scripts/install.py --agents all             # all supported agents
python3 scripts/install.py --agents all --sync      # also backfill usage from historical session logs
python3 scripts/install.py --uninstall              # remove skill dirs + Claude hooks
python3 scripts/install.py --uninstall --purge-data # uninstall and delete usage data/archives
```

Before modifying `settings.json`, the installer backs it up to `settings.json.bak.<timestamp>`.

### Option 2 — Agent Skills CLI (skills.sh, 70+ agents)

```bash
npx skills add Fantasy1220/skill-usage-stats
```

Works with Cursor, Copilot, Gemini CLI, and any Agent Skills-compatible client. Note: clients without built-in hooks rely on `stats.py sync` backfill or manual `stats.py record`.

### Option 3 — Manual copy

Copy `SKILL.md` and `scripts/` from this repo into your agent's global skills directory under `skill-usage-stats/`, e.g.:

```text
~/.claude/skills/skill-usage-stats/{SKILL.md,scripts/}
~/.codex/skills/skill-usage-stats/{SKILL.md,scripts/}
~/.hermes/skills/skill-usage-stats/{SKILL.md,scripts/}
~/.dsh/skills/skill-usage-stats/{SKILL.md,scripts/}
~/.agents/skills/skill-usage-stats/{SKILL.md,scripts/}
```

Claude Code users also need hooks in `~/.claude/settings.json` (running `install.py --agents claude` configures this automatically):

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

## Usage

### Ask your agent

Once installed, just say:

| You say | It runs |
| --- | --- |
| Show me skill usage stats | `stats.py summary` |
| Top 10 most used skills | `stats.py top 10` |
| 20 least used skills | `stats.py bottom 20` |
| Which skills have never been used? | `stats.py unused` |
| Sort all skills by usage | `stats.py all` |
| Reset skill usage stats | `stats.py reset --yes` (old data archived) |

### Command line

```bash
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py summary
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py top 10
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py bottom 20        # includes zero-usage skills
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py bottom 20 --used-only
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py unused
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py all --json     # machine-readable
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py sync           # manually backfill session logs
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py reset --yes    # clear counts
python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py record my-skill  # manually record one use
```

Read commands run an incremental log sync by default (`--no-sync` disables it), so Codex / Hermes / dsh usage is picked up automatically on query.

---

## How It Works

```text
   Claude Code ──hooks(PostToolUse Skill / UserPromptExpansion)──┐
                                                           │
   Codex CLI   ──~/.codex/sessions/*.jsonl  ──┐            │
   Hermes      ──~/.hermes/sessions/*.json   ──┼─ sync ──►  ~/.skill-usage-stats/usage.json
   dsh         ──~/.dsh/sessions/*.zstd      ──┘            (count / first-used / last-used)
                                                           │
   Any agent  ──SKILL.md → stats.py summary/top/bottom/unused/reset
```

- **Inventory discovery**: scans `~/.claude/skills`, enabled Claude plugins, `~/.codex/skills`, `~/.agents/skills`, `~/.hermes/skills`, and `~/.dsh/skills` — so `bottom` / `unused` can list **never-used 0-count skills**, not just ones that were called;
- **Live recording**: Claude Code hooks increment counts on every Skill call or direct slash invocation, deduplicated by `tool_use_id`;
- **Log backfill**: `sync` incrementally reads agent session logs, extracts skill names from tool calls (`Skill` / `skill_view` / dsh `skill`) or `<skill_content name="...">` tags, and deduplicates with file cursors + event IDs so repeated runs never double-count;
- **Reset**: `reset --yes` archives the old `usage.json` into `archive/` and starts fresh, while keeping sync cursors so old history is not re-added on the next query.

### Data & Privacy

- All data stays local in `~/.skill-usage-stats/` (override with `SKILL_USAGE_STATS_DIR`)
- No network access, no uploads, no telemetry
- `usage.json` only stores: skill name, call count, first/last used timestamps, last session ID
- Resets auto-backup old data; uninstall keeps data by default (`--purge-data` deletes it)

---

## Cleanup Guide (Using the Stats to Slim Down)

1. Run `stats.py bottom 50` or `stats.py unused` to find skills with 0 or very few calls;
2. **Claude Code**:
   - Single skill: disable it in the **`/skills`** panel, or set it to `"name-only"` (hide description) or `"off"` (hide completely) via `skillOverrides` in `~/.claude/settings.json`;
   - Whole plugin: `/plugin disable <plugin>` or `claude plugin uninstall <plugin>`;
   - If the skill listing is still tight, tune `skillListingBudgetFraction` (fraction of context reserved for the skill listing; default `0.01`);
3. **Codex / Hermes / dsh**: remove the skill directory (`~/.codex/skills/<name>`, `~/.hermes/skills/...`, `~/.dsh/skills/<name>`, `~/.agents/skills/<name>`) or disable the plugin;
4. Check `unused` / `bottom` again later to keep your skill list lean.

---

## Compatibility & Known Limitations

| Capability | Claude Code | Codex CLI | Hermes Agent | dsh |
| --- | --- | --- | --- | --- |
| Install as a Skill | ✅ `~/.claude/skills` | ✅ `~/.codex/skills` + `~/.agents/skills` | ✅ `~/.hermes/skills` | ✅ `~/.dsh/skills` + `~/.agents/skills` |
| Live auto-tracking | ✅ hooks | ➖ | ➖ | ➖ |
| Session-log backfill | ✅ `.jsonl` | ✅ rollout `.jsonl` (heuristic) | ✅ `session_*.json` | ✅ `.jsonl.zstd` (best-effort) |
| Manual `record` | ✅ | ✅ | ✅ | ✅ |

- Session-log formats for non-Claude agents may change between versions; backfill parsing is **best-effort**. If a format changed, use `stats.py record <skill>` manually or send a PR.
- Hermes support only parses `skill_view` tool calls in `~/.hermes/sessions/session_*.json`; other storage (e.g. `state.db`) is not included.
- dsh zstd log parsing requires the `zstd`/`zstdcat` binary (or Python `zstandard`).
- Resetting counts does not delete session logs; sync cursors are preserved so already-counted events are not re-added.
- Only counts "skill invoked/loaded" events; toggling a skill in UI is not a usage event.

---

## Development & Testing

Pure Python standard library, zero dependencies. Run the tests:

```bash
python3 -m unittest discover -s tests -v
```

Repository layout:

```text
skill-usage-stats/
├── SKILL.md              # Agent Skills entry point (Claude Code / Codex / Hermes / dsh / generic)
├── README.md             # Chinese README
├── README-EN.md          # English README
├── LICENSE
├── scripts/
│   ├── common.py         # Multi-agent skill inventory discovery + atomic storage
│   ├── record.py         # Claude Code hooks recorder
│   ├── sync_sessions.py  # Claude/Codex/Hermes/dsh session-log backfill
│   ├── stats.py          # Query / reset / manual record CLI
│   └── install.py        # Multi-agent install/uninstall script
└── tests/
    └── test_smoke.py
```

---

## License

MIT

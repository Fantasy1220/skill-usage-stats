#!/usr/bin/env python3
"""Install skill-usage-stats into one or more AI coding agents.

Examples:
  python3 scripts/install.py                        # auto-detect agents, install + Claude hooks
  python3 scripts/install.py --agents claude        # only Claude Code
  python3 scripts/install.py --agents all           # claude, codex, hermes, dsh, agents
  python3 scripts/install.py --agents all --sync    # also backfill historical usage
  python3 scripts/install.py --uninstall            # remove skill dirs + Claude hooks
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shlex
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "skill-usage-stats"

HOME = Path.home()
CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (HOME / ".claude"))
CODEX_HOME = Path(os.environ.get("CODEX_HOME") or (HOME / ".codex"))
HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (HOME / ".hermes"))
DSH_HOME = Path(os.environ.get("DSH_HOME") or (HOME / ".dsh"))
AGENTS_HOME = Path(os.environ.get("AGENTS_HOME") or (HOME / ".agents"))


def _targets(agents: list[str]) -> list[tuple[str, Path]]:
    targets: list[tuple[str, Path]] = []
    seen: set[Path] = set()

    def add(agent: str, p: Path) -> None:
        if p not in seen:
            seen.add(p)
            targets.append((agent, p))

    for a in agents:
        if a == "claude":
            add("claude", CLAUDE_DIR / "skills" / SKILL_NAME)
        elif a == "codex":
            add("codex", CODEX_HOME / "skills" / SKILL_NAME)
            add("codex", AGENTS_HOME / "skills" / SKILL_NAME)
        elif a == "hermes":
            add("hermes", HERMES_HOME / "skills" / SKILL_NAME)
        elif a == "dsh":
            add("dsh", DSH_HOME / "skills" / SKILL_NAME)
            add("dsh", AGENTS_HOME / "skills" / SKILL_NAME)
        elif a == "agents":
            add("agents", AGENTS_HOME / "skills" / SKILL_NAME)
    return targets


def _detect_agents() -> list[str]:
    detected: list[str] = []
    if CLAUDE_DIR.is_dir() or shutil.which("claude"):
        detected.append("claude")
    if CODEX_HOME.is_dir() or shutil.which("codex"):
        detected.append("codex")
    if HERMES_HOME.is_dir() or shutil.which("hermes"):
        detected.append("hermes")
    if DSH_HOME.is_dir() or shutil.which("dsh"):
        detected.append("dsh")
    if AGENTS_HOME.is_dir() and not detected:
        detected.append("agents")
    if not detected:
        detected.append("claude")
    return detected


def _copy_skill(dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "SKILL.md", dst / "SKILL.md")
    shutil.copytree(
        REPO_ROOT / "scripts", dst / "scripts",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    # scripts are invoked with python3 directly; ensure readable/executable
    for p in (dst / "scripts").glob("*.py"):
        try:
            p.chmod(p.stat().st_mode | 0o111)
        except OSError:
            pass


def _hook_command(record_py: Path) -> str:
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(record_py))}"


def _install_claude_hooks(record_py: Path) -> None:
    settings_path = CLAUDE_DIR / "settings.json"
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {}
    except json.JSONDecodeError:
        print(f"警告：{settings_path} 不是有效 JSON，跳过 hooks 写入。", file=sys.stderr)
        return
    if settings_path.exists():
        ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = settings_path.with_name(settings_path.name + f".bak.{ts}")
        shutil.copy2(settings_path, backup)
        print(f"已备份 settings.json -> {backup}")

    cmd = _hook_command(record_py)
    hooks = settings.setdefault("hooks", {})

    def ensure(event: str, matcher: str) -> None:
        groups = hooks.setdefault(event, [])
        for g in groups:
            if isinstance(g, dict) and g.get("matcher") == matcher:
                for h in g.get("hooks", []):
                    if isinstance(h, dict) and "skill-usage-stats" in str(h.get("command", "")) and "record.py" in str(h.get("command", "")):
                        h["command"] = cmd  # refresh path if repo moved
                        h.setdefault("timeout", 3)
                        return
        groups.append({
            "matcher": matcher,
            "hooks": [{"type": "command", "command": cmd, "timeout": 3}],
        })

    ensure("PostToolUse", "Skill")
    ensure("UserPromptExpansion", "*")
    CLAUDE_DIR.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已写入 Claude Code hooks -> {settings_path}")


def _remove_claude_hooks() -> None:
    settings_path = CLAUDE_DIR / "settings.json"
    if not settings_path.exists():
        return
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return
    changed = False
    for event in list(hooks.keys()):
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        new_groups = []
        for g in groups:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                kept = [
                    h for h in g["hooks"]
                    if not (isinstance(h, dict) and "skill-usage-stats" in str(h.get("command", "")) and "record.py" in str(h.get("command", "")))
                ]
                if len(kept) != len(g["hooks"]):
                    changed = True
                    if kept:
                        g["hooks"] = kept
                        new_groups.append(g)
                    continue
            new_groups.append(g)
        if new_groups:
            hooks[event] = new_groups
        else:
            del hooks[event]
            changed = True
    if not hooks:
        settings.pop("hooks", None)
    if changed:
        ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(settings_path, settings_path.with_name(settings_path.name + f".bak.{ts}"))
        settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已从 {settings_path} 移除 hooks")


def main() -> int:
    ap = argparse.ArgumentParser(description="Install skill-usage-stats")
    ap.add_argument("--agents", "--agent", dest="agents", default="auto",
                    help="auto | all | comma list: claude,codex,hermes,dsh,agents")
    ap.add_argument("--uninstall", action="store_true", help="remove installed skill copy (and Claude hooks)")
    ap.add_argument("--purge-data", action="store_true", help="with --uninstall: also delete ~/.skill-usage-stats")
    ap.add_argument("--sync", action="store_true", help="after install, backfill usage from session logs")
    args = ap.parse_args()

    if args.agents == "auto":
        agents = _detect_agents()
    elif args.agents == "all":
        agents = ["claude", "codex", "hermes", "dsh", "agents"]
    else:
        agents = [a.strip().lower() for a in args.agents.split(",") if a.strip()]

    targets = _targets(agents)
    if args.uninstall:
        for agent, dst in targets:
            if dst.exists():
                shutil.rmtree(dst)
                print(f"已移除 {agent}: {dst}")
        if "claude" in agents:
            _remove_claude_hooks()
        if args.purge_data:
            # data dir is resolved by common at runtime; keep simple default path
            data_dir = Path(os.environ.get("SKILL_USAGE_STATS_DIR") or (HOME / ".skill-usage-stats"))
            if data_dir.exists():
                shutil.rmtree(data_dir)
                print(f"已删除数据目录：{data_dir}")
        return 0

    for agent, dst in targets:
        _copy_skill(dst)
        print(f"已安装 skill -> {dst}  [{agent}]")

    if any(a == "claude" for a, _ in targets):
        record_py = CLAUDE_DIR / "skills" / SKILL_NAME / "scripts" / "record.py"
        _install_claude_hooks(record_py)

    print("\n安装完成。")
    print("提示：")
    print("  - Claude Code：hooks 已配置，重启/新会话后自动记录")
    print("  - Codex / Hermes / dsh：脚本查询时会自动扫描会话日志回填，或手动运行 stats.py sync")
    print("  - 查询：python3 ~/.claude/skills/skill-usage-stats/scripts/stats.py summary")
    print("    （安装到其它目录时用对应路径，或设置 SKILL_USAGE_STATS_DIR 统一数据目录默认 ~/.skill-usage-stats）")

    if args.sync:
        # Run sync using the installed copy for the first target
        if targets:
            common_scripts = targets[0][1] / "scripts"
            import subprocess
            subprocess.run([sys.executable, str(common_scripts / "sync_sessions.py"), "--agent", "all"], check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

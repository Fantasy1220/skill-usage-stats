#!/usr/bin/env python3
"""Shared helpers for skill-usage-stats (multi-agent, stdlib only)."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl  # POSIX
except ImportError:  # pragma: no cover - Windows fallback below
    fcntl = None  # type: ignore

HOME = Path.home()
SELF_SKILL = "skill-usage-stats"

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (HOME / ".claude"))
CODEX_HOME = Path(os.environ.get("CODEX_HOME") or (HOME / ".codex"))
HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (HOME / ".hermes"))
DSH_HOME = Path(os.environ.get("DSH_HOME") or (HOME / ".dsh"))
AGENTS_HOME = Path(os.environ.get("AGENTS_HOME") or (HOME / ".agents"))

DATA_DIR = Path(os.environ.get("SKILL_USAGE_STATS_DIR") or (HOME / ".skill-usage-stats"))
DATA_FILE = DATA_DIR / "usage.json"
LOCK_FILE = DATA_DIR / "usage.lock"
SYNC_STATE_FILE = DATA_DIR / "sync_state.json"
ARCHIVE_DIR = DATA_DIR / "archive"

INSTALLED_PLUGINS = CLAUDE_DIR / "plugins" / "installed_plugins.json"
SETTINGS_FILE = CLAUDE_DIR / "settings.json"

_SKIP_DIRS = {
    ".git", "tests", "test", "fixtures", "node_modules",
    ".agents", ".cursor", ".github", "evals", "__pycache__",
}


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def is_self(skill: str) -> bool:
    return skill == SELF_SKILL or skill.endswith(":" + SELF_SKILL)


def _parse_frontmatter(path: Path) -> tuple[str, str, bool]:
    """Return (name, description, disable_model_invocation)."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")[:12000]
    except OSError:
        return path.parent.name, "", False
    m = re.match(r"^\s*---\s*\n(.*?)\n---", text, re.S)
    fm = m.group(1) if m else ""
    name = ""
    desc = ""
    nm = re.search(r"^name:\s*[\"']?([^\"'\n]+)", fm, re.M)
    if nm:
        name = nm.group(1).strip()
    dm = re.search(r"^description:\s*(.*?)(?=\n[\w-]+:|\Z)", fm, re.S | re.M)
    if dm:
        raw = dm.group(1).strip()
        if raw.startswith((">", "|")):
            raw = " ".join(x.strip() for x in raw.splitlines()[1:])
        desc = " ".join(raw.strip().strip("\"'").split())
    dmi = bool(re.search(r"^disable-model-invocation:\s*true", fm, re.M))
    return (name or path.parent.name), desc, dmi


def _add_skill(
    inventory: dict[str, dict[str, Any]],
    key: str,
    desc: str,
    source: str,
    path: Path,
) -> None:
    if not key or is_self(key):
        return
    if key in inventory:
        if source not in inventory[key]["sources"]:
            inventory[key]["sources"].append(source)
        return
    inventory[key] = {
        "name": key,
        "description": desc,
        "source": source,
        "sources": [source],
        "path": str(path),
    }


def _scan_direct(root: Path, inventory: dict, source: str, skip_dot: bool = True) -> None:
    """Scan `<root>/<name>/SKILL.md` (one level)."""
    if not root.is_dir():
        return
    try:
        children = sorted(root.iterdir())
    except OSError:
        return
    for d in children:
        if not d.is_dir():
            continue
        if skip_dot and d.name.startswith("."):
            continue
        p = d / "SKILL.md"
        if p.is_file():
            name, desc, _ = _parse_frontmatter(p)
            _add_skill(inventory, name, desc, source, p)


def _scan_recursive(
    root: Path, inventory: dict, source: str, max_depth: int = 4,
    skip_names: set[str] | None = None,
) -> None:
    if not root.is_dir():
        return
    root = root.resolve()
    skip = _SKIP_DIRS | (skip_names or set())
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        if len(rel.parts) >= max_depth:
            dirnames[:] = []
        dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith(".")]
        if "SKILL.md" in filenames:
            p = Path(dirpath) / "SKILL.md"
            name, desc, _ = _parse_frontmatter(p)
            _add_skill(inventory, name, desc, source, p)


def _scan_claude_plugins(inventory: dict) -> None:
    try:
        settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        installed = json.loads(INSTALLED_PLUGINS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    enabled = [k for k, v in (settings.get("enabledPlugins") or {}).items() if v]
    plugins_map = installed.get("plugins") or {}
    for plugin_id in enabled:
        entries = plugins_map.get(plugin_id) or []
        if not entries:
            continue
        plugin_name = plugin_id.split("@", 1)[0]
        root = Path(entries[0].get("installPath", ""))
        if not root.is_dir():
            continue
        root = root.resolve()
        for dirpath, dirnames, filenames in os.walk(root):
            rel = Path(dirpath).relative_to(root)
            if len(rel.parts) >= 8:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            if "SKILL.md" in filenames:
                p = Path(dirpath) / "SKILL.md"
                name, desc, _ = _parse_frontmatter(p)
                _add_skill(inventory, f"{plugin_name}:{name}", desc, plugin_id, p)


def load_inventory() -> dict[str, dict[str, Any]]:
    """Discover known skills across Claude Code, Codex, Hermes, dsh and shared dirs."""
    inventory: dict[str, dict[str, Any]] = {}

    # Claude Code user skills + enabled plugin skills
    _scan_direct(CLAUDE_DIR / "skills", inventory, "claude-skills")
    _scan_claude_plugins(inventory)

    # Codex CLI: user skills (plus plugin cache if present)
    _scan_direct(CODEX_HOME / "skills", inventory, "codex-skills")
    codex_plugin_cache = CODEX_HOME / "plugins" / "cache"
    if codex_plugin_cache.is_dir():
        for skill_file in codex_plugin_cache.glob("*/*/*/skills/*/SKILL.md"):
            name, desc, _ = _parse_frontmatter(skill_file)
            parts = skill_file.parts
            # .../cache/<marketplace>/<plugin>/<version>/skills/<name>/SKILL.md
            plugin_name = parts[-5] if len(parts) >= 5 else "plugin"
            _add_skill(inventory, f"{plugin_name}:{name}", desc, "codex-plugin", skill_file)

    # Shared Agent Skills dir (~/.agents/skills) used by Codex / dsh / others
    _scan_direct(AGENTS_HOME / "skills", inventory, "agents-skills")

    # Hermes Agent: ~/.hermes/skills/<category>/<name>/SKILL.md
    _scan_recursive(
        HERMES_HOME / "skills", inventory, "hermes-skills",
        max_depth=5, skip_names={".hub", ".curator_backups"},
    )

    # DeepSeek Harness (dsh): ~/.dsh/skills/<name>/SKILL.md
    _scan_direct(DSH_HOME / "skills", inventory, "dsh-skills")

    return inventory


def _empty_data() -> dict[str, Any]:
    return {"version": 2, "created_at": now_iso(), "updated_at": now_iso(), "reset_at": None, "skills": {}}


def load_data() -> dict[str, Any]:
    try:
        d = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("skills"), dict):
            return d
    except (OSError, json.JSONDecodeError):
        pass
    return _empty_data()


def save_data(data: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = now_iso()
    tmp = DATA_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, DATA_FILE)


def load_sync_state() -> dict[str, Any]:
    try:
        st = json.loads(SYNC_STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(st, dict):
            st.setdefault("files", {})
            st.setdefault("seen_events", [])
            return st
    except (OSError, json.JSONDecodeError):
        pass
    return {"files": {}, "seen_events": []}


def save_sync_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SYNC_STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, SYNC_STATE_FILE)


@contextmanager
def data_lock() -> Iterator[None]:
    """Cross-process exclusive lock (POSIX flock; best-effort fallback elsewhere)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "a+") as fh:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _bump(rec: dict[str, Any], ts: str, session_id: str | None) -> None:
    rec["count"] = int(rec.get("count", 0)) + 1
    if not rec.get("first_used"):
        rec["first_used"] = ts
    rec["last_used"] = ts
    if session_id:
        rec["last_session"] = session_id


def increment(skill: str, session_id: str | None = None, event_id: str | None = None) -> dict[str, Any]:
    """Atomically increment a skill count (deduplicating by event_id when given)."""
    with data_lock():
        data = load_data()
        state = load_sync_state()
        seen = set(state.get("seen_events", []))
        rec = data["skills"].get(skill)
        if not isinstance(rec, dict):
            rec = {"count": 0, "first_used": None, "last_used": None}
            data["skills"][skill] = rec
        if event_id and event_id in seen:
            return rec
        _bump(rec, now_iso(), session_id)
        if event_id:
            seen.add(event_id)
            state["seen_events"] = sorted(seen)
            save_sync_state(state)
        save_data(data)
        return rec


def apply_events(events: list[tuple[str, str | None, str | None]], file_states: dict[str, Any] | None = None) -> int:
    """Apply a batch of (skill, session_id, event_id) atomically; returns added count."""
    added = 0
    with data_lock():
        data = load_data()
        state = load_sync_state()
        seen = set(state.get("seen_events", []))
        ts = now_iso()
        for skill, session_id, event_id in events:
            if not skill or is_self(skill):
                continue
            if event_id and event_id in seen:
                continue
            rec = data["skills"].get(skill)
            if not isinstance(rec, dict):
                rec = {"count": 0, "first_used": None, "last_used": None}
                data["skills"][skill] = rec
            _bump(rec, ts, session_id)
            if event_id:
                seen.add(event_id)
            added += 1
        if file_states:
            state.setdefault("files", {}).update(file_states)
        if added or file_states:
            state["seen_events"] = sorted(seen)
            save_sync_state(state)
        if added:
            save_data(data)
        return added


def archive_and_reset() -> str | None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with data_lock():
        archive_path = None
        if DATA_FILE.exists():
            ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
            stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            archive_path = ARCHIVE_DIR / f"usage-{stamp}.json"
            archive_path.write_bytes(DATA_FILE.read_bytes())
        data = _empty_data()
        data["reset_at"] = now_iso()
        save_data(data)
        return str(archive_path) if archive_path else None

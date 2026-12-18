#!/usr/bin/env python3
"""Backfill / sync skill usage from agent session logs.

Supported:
- Claude Code : ~/.claude/projects/**/*.jsonl (Skill tool calls; deduped with hooks)
- Codex CLI   : ~/.codex/sessions/**/*.jsonl + archived_sessions (rollout logs)
- Hermes Agent: ~/.hermes/sessions/session_*.json (skill_view tool calls)
- dsh         : ~/.dsh/sessions/**/session*.jsonl.zstd (skill tool / <skill_content>)
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

SKILL_CONTENT_RE = re.compile(r'<skill_content\s+name="([^"]+)"')
SKILL_XML_RE = re.compile(r"<skill>\s*<name>([^<]+)</name>", re.S)
SKILL_MD_PATH_RE = re.compile(r"skills[\\/]+([A-Za-z0-9_.:@-]+)[\\/]+SKILL\.md")
COMMAND_NAME_RE = re.compile(r"<command-name>/?([^<\s]+)</command-name>")


def _read_jsonl_new(path: Path, state_files: dict, kind: str) -> tuple[list[dict], dict]:
    """Yield newly appended JSON objects from a JSONL file (offset-tracked)."""
    key = str(path)
    prev = state_files.get(key) or {}
    offset = int(prev.get("offset", 0)) if prev.get("kind") == kind else 0
    line_no = int(prev.get("lines", 0)) if prev.get("kind") == kind else 0
    try:
        size = path.stat().st_size
    except OSError:
        return [], {}
    if size < offset:
        offset, line_no = 0, 0
    records: list[dict] = []
    new_lines: list[tuple[int, bytes]] = []
    try:
        with open(path, "rb") as fh:
            fh.seek(offset)
            for raw in fh:
                line_no += 1
                if raw.strip():
                    new_lines.append((line_no, raw))
                offset = fh.tell()
    except OSError:
        return [], {}
    for ln, raw in new_lines:
        try:
            obj = json.loads(raw.decode("utf-8", errors="ignore"))
        except Exception:
            continue
        if isinstance(obj, dict):
            obj["__line_no"] = ln
            records.append(obj)
    new_state = {key: {"kind": kind, "offset": offset, "lines": line_no, "mtime": size}}
    return records, new_state


def _walk_dicts(obj: Any) -> Iterable[dict]:
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk_dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_dicts(v)


def _parse_args(args: Any) -> dict:
    if isinstance(args, dict):
        return args
    if isinstance(args, str) and args.strip():
        try:
            v = json.loads(args)
            return v if isinstance(v, dict) else {}
        except Exception:
            return {"_raw": args}
    return {}


def _skill_from_tool_call(obj: dict) -> list[str]:
    """Extract skill names from a generic tool-call-shaped dict."""
    out: list[str] = []
    fn = obj.get("function") if isinstance(obj.get("function"), dict) else None
    tname = None
    for k in ("tool_name", "toolName", "name"):
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            tname = v.strip()
            break
    if fn and isinstance(fn.get("name"), str):
        tname = fn["name"].strip()
    if not tname or tname.lower() not in ("skill", "skill_view", "skills_tool"):
        return out
    arg_sources = []
    if fn:
        arg_sources.append(fn.get("arguments"))
    for k in ("input", "arguments", "args", "parameters", "params", "tool_input"):
        if k in obj:
            arg_sources.append(obj.get(k))
    for src in arg_sources:
        a = _parse_args(src)
        for key in ("skill", "name"):
            v = a.get(key)
            if isinstance(v, str) and v.strip():
                out.append(v.strip())
                break
    return out


def _strings_in(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings_in(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings_in(v)


# ---------------------------------------------------------------- Claude Code
def sync_claude() -> tuple[list[tuple[str, str | None, str | None]], dict]:
    events: list[tuple[str, str | None, str | None]] = []
    file_states: dict[str, Any] = {}
    state = common.load_sync_state()
    files = state.get("files", {})
    root = common.CLAUDE_DIR / "projects"
    if not root.is_dir():
        return events, file_states
    for path in sorted(root.rglob("*.jsonl")):
        records, new_state = _read_jsonl_new(path, files, "claude")
        if new_state:
            file_states.update(new_state)
        for rec in records:
            lineage = rec.get("__line_no")
            msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
            content = msg.get("content")
            # Skill tool calls (assistant)
            if isinstance(content, list):
                for j, block in enumerate(content):
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_use" and block.get("name") == "Skill":
                        inp = block.get("input") or {}
                        skill = inp.get("skill") if isinstance(inp, dict) else None
                        if isinstance(skill, str) and skill.strip():
                            tid = block.get("id")
                            event_id = f"tool:{tid}" if tid else f"claude:{path}:{lineage}:{j}"
                            events.append((skill.strip(), rec.get("sessionId"), event_id))
                    # Direct slash expansion stored as text blocks
                    text = block.get("text") if isinstance(block, dict) else None
                    if isinstance(text, str):
                        for m in COMMAND_NAME_RE.finditer(text):
                            events.append((m.group(1).strip(), rec.get("sessionId"), f"claude-slash:{path}:{lineage}:{m.group(1)}"))
            elif isinstance(content, str):
                for m in COMMAND_NAME_RE.finditer(content):
                    events.append((m.group(1).strip(), rec.get("sessionId"), f"claude-slash:{path}:{lineage}:{m.group(1)}"))
    return events, file_states


# --------------------------------------------------------------------- Codex
def _codex_line_skills(rec: dict) -> set[str]:
    skills: set[str] = set()
    # Structured tool calls (generic + codex response_item payloads)
    for obj in _walk_dicts(rec):
        skills.update(_skill_from_tool_call(obj))
        ptype = obj.get("type")
        if ptype in ("function_call", "custom_tool_call"):
            name = obj.get("name") if isinstance(obj.get("name"), str) else ""
            args = _parse_args(obj.get("arguments") or obj.get("input"))
            if name.lower() in ("skill", "skill_view"):
                s = args.get("skill") or args.get("name")
                if isinstance(s, str) and s.strip():
                    skills.add(s.strip())
            elif name.lower() in ("exec_command", "shell", "bash", "local_shell_call", "shell_command"):
                cmd = args.get("command") or args.get("cmd") or args.get("script") or args.get("_raw") or ""
                if isinstance(cmd, list):
                    cmd = " ".join(str(x) for x in cmd)
                if isinstance(cmd, str):
                    for m in SKILL_MD_PATH_RE.finditer(cmd):
                        skills.add(m.group(1))
    # Injected skill content / skill XML blocks inside message text
    for s in _strings_in(rec):
        for m in SKILL_XML_RE.finditer(s):
            skills.add(m.group(1).strip())
        for m in SKILL_CONTENT_RE.finditer(s):
            skills.add(m.group(1).strip())
    return {s for s in skills if s}


def sync_codex() -> tuple[list[tuple[str, str | None, str | None]], dict]:
    events: list[tuple[str, str | None, str | None]] = []
    file_states: dict[str, Any] = {}
    state = common.load_sync_state()
    files = state.get("files", {})
    roots = [common.CODEX_HOME / "sessions", common.CODEX_HOME / "archived_sessions"]
    seen_paths: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.jsonl")):
            if path in seen_paths:
                continue
            seen_paths.add(path)
            records, new_state = _read_jsonl_new(path, files, "codex")
            if new_state:
                file_states.update(new_state)
            for rec in records:
                ln = rec.get("__line_no")
                for skill in sorted(_codex_line_skills(rec)):
                    events.append((skill, None, f"codex:{path}:{ln}:{skill}"))
    return events, file_states


# -------------------------------------------------------------------- Hermes
def sync_hermes() -> tuple[list[tuple[str, str | None, str | None]], dict]:
    events: list[tuple[str, str | None, str | None]] = []
    file_states: dict[str, Any] = {}
    state = common.load_sync_state()
    files = state.get("files", {})
    root = common.HERMES_HOME / "sessions"
    if not root.is_dir():
        return events, file_states
    for path in sorted(root.glob("session_*.json")):
        key = str(path)
        prev = files.get(key) or {}
        done = int(prev.get("msgs", 0)) if prev.get("kind") == "hermes" else 0
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        messages = data.get("messages") if isinstance(data, dict) else None
        if not isinstance(messages, list):
            continue
        if len(messages) < done:
            done = 0
        session_id = data.get("session_id")
        for idx in range(done, len(messages)):
            m = messages[idx]
            if not isinstance(m, dict):
                continue
            # OpenAI-style tool_calls
            for j, tc in enumerate(m.get("tool_calls") or []):
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                tname = fn.get("name") or tc.get("name") or ""
                if str(tname).lower() not in ("skill_view", "skill", "skills_tool"):
                    continue
                args = _parse_args(fn.get("arguments") if fn else tc.get("arguments"))
                skill = args.get("name") or args.get("skill")
                if isinstance(skill, str) and skill.strip():
                    events.append((skill.strip(), session_id, f"hermes:{path}:{idx}:{j}:{skill.strip()}"))
            # Fallback: explicit skill_content block in tool result content
            text = m.get("content")
            if isinstance(text, str):
                for sm in SKILL_CONTENT_RE.finditer(text):
                    skill = sm.group(1).strip()
                    events.append((skill, session_id, f"hermes:{path}:{idx}:content:{skill}"))
        file_states[key] = {"kind": "hermes", "msgs": len(messages), "mtime": path.stat().st_mtime}
    return events, file_states


# ----------------------------------------------------------------------- dsh
def _read_zstd_lines(path: Path) -> list[bytes] | None:
    decompressors = []
    if shutil.which("zstdcat"):
        decompressors.append(["zstdcat", "-q", str(path)])
    if shutil.which("zstd"):
        decompressors.append(["zstd", "-dcq", str(path)])
    for cmd in decompressors:
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=60)
            if out.returncode == 0:
                return out.stdout.splitlines()
        except Exception:
            continue
    try:
        import zstandard  # type: ignore
        dctx = zstandard.ZstdDecompressor()
        with open(path, "rb") as fh:
            with dctx.stream_reader(fh) as reader:
                return reader.read().splitlines()
    except Exception:
        return None


def _dsh_line_skills(rec: dict) -> set[str]:
    skills: set[str] = set()
    for obj in _walk_dicts(rec):
        skills.update(_skill_from_tool_call(obj))
    for s in _strings_in(rec):
        for m in SKILL_CONTENT_RE.finditer(s):
            skills.add(m.group(1).strip())
        for m in SKILL_XML_RE.finditer(s):
            skills.add(m.group(1).strip())
    return {s for s in skills if s}


def sync_dsh() -> tuple[list[tuple[str, str | None, str | None]], dict]:
    events: list[tuple[str, str | None, str | None]] = []
    file_states: dict[str, Any] = {}
    state = common.load_sync_state()
    files = state.get("files", {})
    root = common.DSH_HOME / "sessions"
    if not root.is_dir():
        return events, file_states
    for path in sorted(root.rglob("session*.jsonl.zstd")):
        key = str(path)
        prev = files.get(key) or {}
        done = int(prev.get("lines", 0)) if prev.get("kind") == "dsh" else 0
        lines = _read_zstd_lines(path)
        if lines is None:
            continue
        if len(lines) < done:
            done = 0
        for idx in range(done, len(lines)):
            raw = lines[idx]
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw.decode("utf-8", errors="ignore"))
            except Exception:
                continue
            if not isinstance(rec, dict):
                continue
            for skill in sorted(_dsh_line_skills(rec)):
                events.append((skill, rec.get("sessionId") or rec.get("session_id"), f"dsh:{path}:{idx}:{skill}"))
        file_states[key] = {"kind": "dsh", "lines": len(lines), "mtime": path.stat().st_mtime}
    return events, file_states


_SYNCERS = {
    "claude": sync_claude,
    "codex": sync_codex,
    "hermes": sync_hermes,
    "dsh": sync_dsh,
}


def sync_all(agents: list[str] | None = None, quiet: bool = True) -> dict[str, dict[str, int]]:
    result: dict[str, dict[str, int]] = {}
    names = agents or list(_SYNCERS.keys())
    for name in names:
        fn = _SYNCERS.get(name)
        if not fn:
            continue
        try:
            events, file_states = fn()
            added = common.apply_events(events, file_states)
            result[name] = {"events": len(events), "added": added}
        except Exception as exc:  # never break a query
            result[name] = {"events": 0, "added": 0, "error": str(exc)}  # type: ignore
        if not quiet:
            r = result[name]
            print(f"sync {name}: scanned {r.get('events', 0)} events, added {r.get('added', 0)} new")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Backfill skill usage from agent session logs")
    ap.add_argument("--agent", default="all", help="claude | codex | hermes | dsh | all")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    agents = None if args.agent == "all" else [a.strip() for a in args.agent.split(",") if a.strip()]
    res = sync_all(agents, quiet=True)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif not args.quiet:
        for k, v in res.items():
            print(f"sync {k}: scanned {v.get('events', 0)} events, added {v.get('added', 0)} new")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

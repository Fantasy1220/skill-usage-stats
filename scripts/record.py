#!/usr/bin/env python3
"""Hook entry point: record skill usage from Claude Code hook events.

Handles:
- PostToolUse (matcher Skill): tool_input.skill + tool_use_id (dedupes with sync)
- UserPromptExpansion (matcher *): direct slash command expansion

Always exits 0 silently so it can never break a tool call.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402


def _extract(payload: dict) -> tuple[str, str | None] | None:
    event = payload.get("hook_event_name") or ""

    if event == "PostToolUse":
        tool_name = payload.get("tool_name")
        if tool_name not in (None, "Skill"):
            return None
        tool_input = payload.get("tool_input") or {}
        if not isinstance(tool_input, dict):
            return None
        skill = None
        for key in ("skill", "name", "command"):
            val = tool_input.get(key)
            if isinstance(val, str) and val.strip():
                skill = val.strip()
                break
        if not skill:
            return None
        event_id = payload.get("tool_use_id")
        return skill, (f"tool:{event_id}" if event_id else None)

    if event == "UserPromptExpansion":
        if payload.get("expansion_type") != "slash_command":
            return None
        candidates: list[str] = []
        cmd = payload.get("command_name") or ""
        if isinstance(cmd, str) and cmd.strip():
            candidates.append(cmd.strip().lstrip("/"))
        prompt = payload.get("prompt") or ""
        if isinstance(prompt, str) and prompt.strip().startswith("/"):
            tok = prompt.strip().split()[0].lstrip("/")
            if tok:
                candidates.append(tok)
        if not candidates:
            return None
        inventory = common.load_inventory()
        chosen = None
        for c in candidates:
            if c in inventory:
                chosen = c
                break
        if not chosen:
            for c in candidates:
                matches = [k for k in inventory if k == c or k.endswith(":" + c)]
                if len(matches) == 1:
                    chosen = matches[0]
                    break
        if not chosen:
            return None
        return chosen, None

    return None


def main() -> int:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return 0
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            return 0
        extracted = _extract(payload)
        if not extracted:
            return 0
        skill, event_id = extracted
        if common.is_self(skill):
            return 0
        common.increment(skill, payload.get("session_id"), event_id)
    except Exception:
        # Never fail a hook.
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

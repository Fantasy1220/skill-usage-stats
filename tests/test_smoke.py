#!/usr/bin/env python3
"""Smoke tests for skill-usage-stats (stdlib unittest only)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"


class SmokeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="sus-test-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = os.environ.copy()
        self.env["HOME"] = str(self.home)
        for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "HERMES_HOME", "DSH_HOME", "AGENTS_HOME", "SKILL_USAGE_STATS_DIR"):
            self.env.pop(k, None)
        # fake agent homes
        (self.home / ".claude" / "skills" / "alpha").mkdir(parents=True)
        (self.home / ".claude" / "skills" / "alpha" / "SKILL.md").write_text(
            "---\nname: alpha\ndescription: Alpha skill for testing\n---\n# alpha\n", encoding="utf-8"
        )
        (self.home / ".claude" / "skills" / "beta").mkdir(parents=True)
        (self.home / ".claude" / "skills" / "beta" / "SKILL.md").write_text(
            "---\nname: beta\ndescription: Beta skill never used\n---\n", encoding="utf-8"
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_script(self, script: str, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPTS / script), *args],
            input=stdin, capture_output=True, text=True, env=self.env, timeout=30,
        )

    def test_hook_record_and_query(self) -> None:
        payload = json.dumps({
            "hook_event_name": "PostToolUse",
            "tool_name": "Skill",
            "tool_input": {"skill": "alpha"},
            "tool_use_id": "toolu_123",
            "session_id": "sess-1",
        })
        for _ in range(2):  # duplicate event id should only count once
            r = self.run_script("record.py", stdin=payload)
            self.assertEqual(r.returncode, 0)
        r = self.run_script("stats.py", "summary", "--json", "--no-sync")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["data"]["skills"]["alpha"]["count"], 1)
        # self skill is ignored
        self_pl = json.dumps({
            "hook_event_name": "PostToolUse", "tool_name": "Skill",
            "tool_input": {"skill": "skill-usage-stats"}, "tool_use_id": "toolu_self",
        })
        self.run_script("record.py", stdin=self_pl)
        r = self.run_script("stats.py", "all", "--json", "--no-sync")
        skills = {x["skill"]: x["count"] for x in json.loads(r.stdout)["rows"]}
        self.assertNotIn("skill-usage-stats", skills)

    def test_bottom_includes_unused_and_reset(self) -> None:
        self.run_script("stats.py", "record", "alpha")
        r = self.run_script("stats.py", "bottom", "5", "--json", "--no-sync")
        rows = json.loads(r.stdout)["rows"]
        names = [x["skill"] for x in rows]
        self.assertIn("alpha", names)
        self.assertIn("beta", names)
        self.assertEqual(next(x for x in rows if x["skill"] == "beta")["count"], 0)
        r = self.run_script("stats.py", "reset", "--yes", "--json")
        self.assertTrue(json.loads(r.stdout)["reset"])
        r = self.run_script("stats.py", "summary", "--json", "--no-sync")
        self.assertEqual(json.loads(r.stdout)["data"]["skills"], {})

    def test_sync_claude_and_hermes_and_codex_and_dsh(self) -> None:
        # Claude transcript
        proj = self.home / ".claude" / "projects" / "p1"
        proj.mkdir(parents=True)
        line = {
            "type": "assistant",
            "sessionId": "s1",
            "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "tu_1", "name": "Skill", "input": {"skill": "alpha"}},
            ]},
        }
        (proj / "s.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")

        # Codex rollout transcript
        cdir = self.home / ".codex" / "sessions" / "2026" / "12" / "18"
        cdir.mkdir(parents=True)
        c_line = {"type": "response_item", "payload": {"type": "message", "content": [
            {"type": "input_text", "text": "<skill><name>beta</name><path>/x/SKILL.md</path></skill>"},
        ]}}
        (cdir / "rollout-1.jsonl").write_text(json.dumps(c_line) + "\n", encoding="utf-8")

        # Hermes session
        hdir = self.home / ".hermes" / "sessions"
        hdir.mkdir(parents=True)
        h = {
            "session_id": "h1",
            "messages": [
                {"role": "assistant", "tool_calls": [
                    {"function": {"name": "skill_view", "arguments": json.dumps({"name": "alpha"})}}
                ]}
            ],
        }
        (hdir / "session_1.json").write_text(json.dumps(h), encoding="utf-8")

        # dsh zstd session (skip if zstd unavailable)
        if shutil.which("zstd"):
            ddir = self.home / ".dsh" / "sessions" / "ws" / "session-1"
            ddir.mkdir(parents=True)
            d_obj = {"type": "tool/call", "data": {"name": "skill", "input": {"name": "beta"}}}
            raw = (json.dumps(d_obj) + "\n").encode()
            p = subprocess.run(["zstd", "-q", "-o", str(ddir / "session.v4.jsonl.zstd")], input=raw)
            self.assertEqual(p.returncode, 0)

        r = self.run_script("stats.py", "sync", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        self.assertGreaterEqual(res["claude"]["added"], 1)
        self.assertGreaterEqual(res["codex"]["added"], 1)
        self.assertGreaterEqual(res["hermes"]["added"], 1)

        # second sync should not double count
        r2 = self.run_script("stats.py", "all", "--json", "--no-sync")
        counts_before = {x["skill"]: x["count"] for x in json.loads(r2.stdout)["rows"] if x["count"] > 0}
        self.run_script("stats.py", "sync", "--json")
        r3 = self.run_script("stats.py", "all", "--json", "--no-sync")
        counts_after = {x["skill"]: x["count"] for x in json.loads(r3.stdout)["rows"] if x["count"] > 0}
        self.assertEqual(counts_before, counts_after)
        self.assertGreaterEqual(counts_after.get("alpha", 0), 2)

    def test_install_and_uninstall_in_temp_home(self) -> None:
        r = subprocess.run(
            [sys.executable, str(SCRIPTS / "install.py"), "--agents", "claude,codex,hermes,dsh"],
            capture_output=True, text=True, env=self.env, timeout=60,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.home / ".claude" / "skills" / "skill-usage-stats" / "SKILL.md").is_file())
        self.assertTrue((self.home / ".codex" / "skills" / "skill-usage-stats" / "SKILL.md").is_file())
        self.assertTrue((self.home / ".hermes" / "skills" / "skill-usage-stats" / "SKILL.md").is_file())
        self.assertTrue((self.home / ".dsh" / "skills" / "skill-usage-stats" / "SKILL.md").is_file())
        settings = json.loads((self.home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertIn("PostToolUse", settings["hooks"])
        self.assertIn("UserPromptExpansion", settings["hooks"])
        # uninstall
        r = subprocess.run(
            [sys.executable, str(SCRIPTS / "install.py"), "--agents", "claude,codex,hermes,dsh", "--uninstall"],
            capture_output=True, text=True, env=self.env, timeout=60,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.home / ".claude" / "skills" / "skill-usage-stats").exists())
        settings = json.loads((self.home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertNotIn("hooks", settings)


if __name__ == "__main__":
    unittest.main()

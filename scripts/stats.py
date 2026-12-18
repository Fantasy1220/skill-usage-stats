#!/usr/bin/env python3
"""Query and manage skill usage statistics.

Usage:
  stats.py summary [--json] [--no-sync]
  stats.py top [N] [--json] [--used-only] [--no-sync]
  stats.py bottom [N] [--json] [--used-only] [--no-sync]
  stats.py all [--json] [--no-sync]
  stats.py unused [--json] [--no-sync]
  stats.py sync [--agent claude|codex|hermes|dsh|all] [--json]
  stats.py record <skill-name> [--session SESSION] [--json]
  stats.py reset [--yes] [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import sync_sessions  # noqa: E402


def _short(desc: str, width: int = 70) -> str:
    desc = (desc or "").strip()
    if len(desc) <= width:
        return desc
    return desc[: width - 1] + "…"


def _maybe_sync(args) -> None:
    if getattr(args, "no_sync", False):
        return
    try:
        sync_sessions.sync_all(quiet=True)
    except Exception:
        pass


def _rows(include_unused: bool, used_only: bool, inventory: dict, data: dict):
    counts = data.get("skills", {})
    keys = set(counts.keys())
    if include_unused and not used_only:
        keys |= set(inventory.keys())
    rows = []
    for k in keys:
        rec = counts.get(k) or {}
        inv = inventory.get(k) or {}
        rows.append({
            "skill": k,
            "count": int(rec.get("count", 0)),
            "first_used": rec.get("first_used"),
            "last_used": rec.get("last_used"),
            "description": inv.get("description", ""),
            "source": inv.get("source", "recorded-only"),
            "sources": inv.get("sources", []),
        })
    return rows


def _print_table(rows: list[dict], title: str, data: dict, total_inventory: int) -> None:
    counts = data.get("skills", {})
    used = sum(1 for r in counts.values() if int(r.get("count", 0)) > 0)
    total = sum(int(r.get("count", 0)) for r in counts.values())
    print(f"{title}")
    print(f"累计调用 {total} 次 · 已使用 {used} 个技能 · 已知技能 {total_inventory} 个 · 记录更新时间 {data.get('updated_at', '-')}")
    if not rows:
        print("（无数据）")
        return
    w = max(len(r["skill"]) for r in rows)
    print(f"{'#':>4}  {'次数':>5}  {'最近使用':<19}  {'技能':<{w}}  说明")
    for i, r in enumerate(rows, 1):
        last = (r["last_used"] or "-").replace("T", " ")[:19]
        print(f"{i:>4}  {r['count']:>5}  {last:<19}  {r['skill']:<{w}}  {_short(r['description'])}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Skill usage statistics")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_read_flags(p):
        p.add_argument("--json", action="store_true")
        p.add_argument("--no-sync", action="store_true", help="skip scanning agent session logs")

    p = sub.add_parser("summary", help="usage overview + top 10")
    add_read_flags(p)

    for name in ("top", "bottom"):
        p = sub.add_parser(name, help=f"{name} N skills by usage count")
        p.add_argument("n", nargs="?", type=int, default=20)
        add_read_flags(p)
        p.add_argument("--used-only", action="store_true")

    p = sub.add_parser("all", help="all skills sorted by count")
    add_read_flags(p)

    p = sub.add_parser("unused", help="known skills with zero usage")
    add_read_flags(p)

    p = sub.add_parser("sync", help="scan agent session logs and backfill usage")
    p.add_argument("--agent", default="all", help="claude | codex | hermes | dsh | all")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("record", help="manually record a skill use")
    p.add_argument("skill")
    p.add_argument("--session")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("reset", help="clear all counts (archives old data)")
    p.add_argument("--yes", action="store_true", help="confirm reset")
    p.add_argument("--json", action="store_true")

    args = ap.parse_args()

    if args.cmd == "sync":
        agents = None if args.agent == "all" else [a.strip() for a in args.agent.split(",") if a.strip()]
        res = sync_sessions.sync_all(agents, quiet=True)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            for k, v in res.items():
                print(f"sync {k}: scanned {v.get('events', 0)} events, added {v.get('added', 0)} new")
        return 0

    if args.cmd == "record":
        if common.is_self(args.skill):
            print("忽略：不统计 skill-usage-stats 自身。", file=sys.stderr)
            return 2
        rec = common.increment(args.skill, args.session)
        if args.json:
            print(json.dumps({"skill": args.skill, **rec}, ensure_ascii=False))
        else:
            print(f"已记录 {args.skill}，累计 {rec['count']} 次")
        return 0

    if args.cmd == "reset":
        if not args.yes:
            print("拒绝执行：清零需要显式加 --yes。", file=sys.stderr)
            return 2
        archive = common.archive_and_reset()
        out = {"reset": True, "archive": archive}
        if args.json:
            print(json.dumps(out, ensure_ascii=False))
        else:
            print("已清零所有技能使用计数。")
            if archive:
                print(f"旧数据已归档到：{archive}")
        return 0

    _maybe_sync(args)
    inventory = common.load_inventory()
    data = common.load_data()
    inv_count = len(inventory)

    if args.cmd == "summary":
        rows = _rows(True, True, inventory, data)
        rows.sort(key=lambda r: (-r["count"], r["skill"]))
        top = rows[:10]
        if args.json:
            print(json.dumps({"inventory_size": inv_count, "data": data, "top": top}, ensure_ascii=False, indent=2))
        else:
            _print_table(top, "技能使用频率 Summary (Top 10)", data, inv_count)
        return 0

    if args.cmd == "top":
        rows = _rows(False, True, inventory, data)
        rows = [r for r in rows if r["count"] > 0]
        rows.sort(key=lambda r: (-r["count"], r["skill"]))
        rows = rows[: max(0, args.n)]
        if args.json:
            print(json.dumps({"inventory_size": inv_count, "rows": rows}, ensure_ascii=False, indent=2))
        else:
            _print_table(rows, f"技能使用频率 Top {args.n}", data, inv_count)
        return 0

    if args.cmd == "bottom":
        rows = _rows(True, args.used_only, inventory, data)
        rows.sort(key=lambda r: (r["count"], r["skill"]))
        rows = rows[: max(0, args.n)]
        if args.json:
            print(json.dumps({"inventory_size": inv_count, "rows": rows}, ensure_ascii=False, indent=2))
        else:
            suffix = "（仅已使用过的）" if args.used_only else "（含从未使用的技能）"
            _print_table(rows, f"技能使用频率 Bottom {args.n}{suffix}", data, inv_count)
        return 0

    if args.cmd == "all":
        rows = _rows(True, False, inventory, data)
        rows.sort(key=lambda r: (-r["count"], r["skill"]))
        if args.json:
            print(json.dumps({"inventory_size": inv_count, "rows": rows}, ensure_ascii=False, indent=2))
        else:
            _print_table(rows, "全部技能使用频率", data, inv_count)
        return 0

    if args.cmd == "unused":
        rows = _rows(True, False, inventory, data)
        rows = [r for r in rows if r["count"] == 0]
        rows.sort(key=lambda r: r["skill"])
        if args.json:
            print(json.dumps({"inventory_size": inv_count, "rows": rows}, ensure_ascii=False, indent=2))
        else:
            _print_table(rows, f"从未使用过的技能（{len(rows)} 个）", data, inv_count)
            print("\n提示：从未调用的技能仍会占用每轮上下文的技能列表预算。Claude Code 可用 /skills 或 settings.json 的 skillOverrides 设为 \"off\" / \"name-only\"，或 /plugin disable 停用整个插件。")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

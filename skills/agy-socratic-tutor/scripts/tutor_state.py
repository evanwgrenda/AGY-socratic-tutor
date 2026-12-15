#!/usr/bin/env python3
"""Deterministic state manager CLI for the socratic-tutor Antigravity plugin.

Stdlib-only Python 3 CLI managing topic skill maps, strict anti-inflation
level gates, SM-2 spaced repetition scheduling, and portable save-state
export/import.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

DEFAULT_DATA_DIR = "~/.gemini/antigravity/scratch/socratic-tutor"
SAVE_FORMAT_VERSION = "socratic-tutor-save-v1"
UNPROMPTED_KINDS = frozenset({"unprompted", "lab", "adversarial"})

BLOCK_FULL = "\u2588"  # █
BLOCK_EMPTY = "\u2591"  # ░


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


def format_iso(dt: datetime) -> str:
    """Format a UTC datetime as ISO-8601 string with Z suffix."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(ts: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp string into a UTC datetime."""
    if not ts:
        return None
    normalized = ts.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def slugify(name: str) -> str:
    """Convert a topic name into a filesystem-safe slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "topic"


def resolve_data_dir(raw_dir: str) -> Path:
    """Resolve and return the data directory Path."""
    return Path(raw_dir).expanduser().resolve()


def library_path(data_dir: Path) -> Path:
    """Return path to library.json."""
    return data_dir / "library.json"


def topics_dir(data_dir: Path) -> Path:
    """Return path to topics directory."""
    return data_dir / "topics"


def topic_path(data_dir: Path, slug: str) -> Path:
    """Return path to a topic's JSON state file."""
    return topics_dir(data_dir) / f"{slug}.json"


def load_library(data_dir: Path) -> dict[str, Any]:
    """Load library.json, returning an empty library structure if absent."""
    path = library_path(data_dir)
    if not path.exists():
        return {"version": 1, "topics": {}}
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or "topics" not in data:
        raise ValueError(f"Malformed library file: {path}")
    return data


def save_library(data_dir: Path, library: dict[str, Any]) -> None:
    """Persist library.json to disk."""
    data_dir.mkdir(parents=True, exist_ok=True)
    path = library_path(data_dir)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(library, fh, indent=2)
        fh.write("\n")


def resolve_topic_slug(data_dir: Path, topic_ref: str) -> str:
    """Resolve a topic name or slug to an existing topic slug."""
    library = load_library(data_dir)
    topics = library.get("topics", {})
    if topic_ref in topics:
        return topic_ref
    candidate = slugify(topic_ref)
    if candidate in topics:
        return candidate
    lowered = topic_ref.strip().lower()
    for slug, meta in topics.items():
        if meta.get("topic", "").strip().lower() == lowered:
            return slug
    # Fallback to direct file check if library.json wasn't matched
    if topic_path(data_dir, candidate).exists():
        return candidate
    raise KeyError(f"Topic not found: {topic_ref}")


def load_topic(data_dir: Path, topic_ref: str) -> dict[str, Any]:
    """Load a topic's state JSON."""
    slug = resolve_topic_slug(data_dir, topic_ref)
    path = topic_path(data_dir, slug)
    if not path.exists():
        raise FileNotFoundError(f"Topic state file missing: {path}")
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_topic(data_dir: Path, state: dict[str, Any]) -> None:
    """Persist a topic's state JSON and update library.json."""
    tdir = topics_dir(data_dir)
    tdir.mkdir(parents=True, exist_ok=True)
    slug = state["slug"]
    with topic_path(data_dir, slug).open("w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
        fh.write("\n")

    library = load_library(data_dir)
    library.setdefault("topics", {})[slug] = {
        "slug": slug,
        "topic": state["topic"],
        "target": state["target"],
        "created_at": state["created_at"],
        "updated_at": state["updated_at"],
    }
    save_library(data_dir, library)


def make_subskill(name: str, level: int) -> dict[str, Any]:
    """Create an initialized subskill record."""
    return {
        "name": name,
        "level": level,
        "checks_since_level": 0,
        "has_unprompted_or_lab": False,
        "has_adversarial": False,
        "ease_factor": 2.5,
        "interval_days": 0,
        "repetitions": 0,
        "next_review": None,
        "last_reviewed": None,
        "misconceptions": [],
    }


def find_subskill(state: dict[str, Any], name: str) -> dict[str, Any]:
    """Find a subskill dict by exact or case-insensitive name."""
    for sub in state["subskills"]:
        if sub["name"] == name:
            return sub
    lowered = name.strip().lower()
    for sub in state["subskills"]:
        if sub["name"].strip().lower() == lowered:
            return sub
    raise KeyError(f"Subskill '{name}' not found in topic '{state['topic']}'")


def overall_mastery_pct(state: dict[str, Any]) -> int:
    """Compute overall mastery percentage (0-100) across subskills."""
    subskills = state.get("subskills", [])
    if not subskills:
        return 0
    total = sum(s["level"] for s in subskills)
    return round((total / (len(subskills) * 5)) * 100)


def focus_subskill_name(state: dict[str, Any]) -> Optional[str]:
    """Return the lowest non-mastered subskill name, or None if all mastered."""
    target = state.get("target", 4)
    candidates = [s for s in state["subskills"] if s["level"] < target]
    if not candidates:
        return None
    best = min(candidates, key=lambda s: s["level"])
    return best["name"]


def is_due(sub: dict[str, Any], now: datetime) -> bool:
    """Return True if a subskill has never been reviewed or next_review <= now."""
    nr = parse_iso(sub.get("next_review"))
    if nr is None:
        return True
    return nr <= now


def update_sm2(sub: dict[str, Any], result: str, kind: str, review: bool, now: datetime) -> None:
    """Update SM-2 spaced repetition fields in-place."""
    if result == "fail":
        q = 1 if review else 2
    elif kind == "guided":
        q = 3
    elif kind in ("unprompted", "lab"):
        q = 4
    else:  # adversarial
        q = 5

    ef = float(sub.get("ease_factor", 2.5))
    reps = int(sub.get("repetitions", 0))
    interval = int(sub.get("interval_days", 0))

    if q < 3:
        reps = 0
        interval = 1
    else:
        if reps == 0:
            interval = 1
        elif reps == 1:
            interval = 6
        else:
            interval = max(1, round(interval * ef))
        reps += 1

    ef = ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    ef = max(1.3, round(ef, 4))

    sub["ease_factor"] = ef
    sub["repetitions"] = reps
    sub["interval_days"] = interval
    sub["last_reviewed"] = format_iso(now)
    sub["next_review"] = format_iso(now + timedelta(days=interval))


def reset_level_counters(sub: dict[str, Any]) -> None:
    """Reset anti-inflation counters after a level change."""
    sub["checks_since_level"] = 0
    sub["has_unprompted_or_lab"] = False
    sub["has_adversarial"] = False


def cmd_init(args: argparse.Namespace) -> int:
    """Handle `init` subcommand."""
    data_dir = resolve_data_dir(args.data_dir)
    subskills_names: list[str] = args.subskills
    levels: Optional[list[int]] = args.levels

    if len(set(subskills_names)) != len(subskills_names):
        print("Error: duplicate subskill names are not allowed.", file=sys.stderr)
        return 1

    if levels is not None and len(levels) > 0:
        if len(levels) != len(subskills_names):
            print(
                f"Error: --levels count ({len(levels)}) must match --subskills count ({len(subskills_names)}).",
                file=sys.stderr,
            )
            return 1
        capped_levels = [max(0, min(3, lvl)) for lvl in levels]
    else:
        capped_levels = [0] * len(subskills_names)

    now_iso = format_iso(utc_now())
    slug = slugify(args.topic)
    state: dict[str, Any] = {
        "version": 1,
        "slug": slug,
        "topic": args.topic,
        "target": args.target,
        "created_at": now_iso,
        "updated_at": now_iso,
        "subskills": [
            make_subskill(name, lvl)
            for name, lvl in zip(subskills_names, capped_levels)
        ],
    }
    save_topic(data_dir, state)

    was_capped = levels is not None and any(lvl > 3 for lvl in levels)
    msg = f"Initialized '{args.topic}' (slug: {slug}, target: {args.target}/5, subskills: {len(subskills_names)})"
    if was_capped:
        msg += " [diagnostic levels >3 capped at 3]"
    print(msg)
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    """Handle `record` subcommand."""
    data_dir = resolve_data_dir(args.data_dir)
    try:
        state = load_topic(data_dir, args.topic)
        sub = find_subskill(state, args.subskill)
    except (KeyError, FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    now = utc_now()
    old_level = int(sub["level"])
    status_msg: str

    if args.result == "pass":
        sub["checks_since_level"] = int(sub.get("checks_since_level", 0)) + 1
        if args.kind in UNPROMPTED_KINDS:
            sub["has_unprompted_or_lab"] = True
        if args.kind == "adversarial":
            sub["has_adversarial"] = True

        checks = sub["checks_since_level"]
        has_unprompted = bool(sub["has_unprompted_or_lab"])
        has_adv = bool(sub["has_adversarial"])

        if old_level >= 5:
            status_msg = "held: already at max level 5"
        elif checks < 2 or not has_unprompted:
            status_msg = "held: needs >=2 checks including unprompted/lab"
        elif old_level == 4 and not has_adv:
            status_msg = "held: level 5 requires an adversarial pass"
        else:
            sub["level"] = old_level + 1
            reset_level_counters(sub)
            status_msg = f"leveled_up: {old_level} -> {sub['level']}"
    else:  # fail
        if args.note:
            sub.setdefault("misconceptions", []).append(
                {
                    "note": args.note,
                    "timestamp": format_iso(now),
                    "kind": args.kind,
                    "review": bool(args.review),
                }
            )
        if args.review:
            if old_level > 0:
                sub["level"] = old_level - 1
                reset_level_counters(sub)
                status_msg = f"demoted: {old_level} -> {sub['level']} (review fail)"
            else:
                reset_level_counters(sub)
                status_msg = "held: level 0 (review fail)"
        else:
            status_msg = "held: practice fail recorded"

    update_sm2(sub, args.result, args.kind, bool(args.review), now)
    state["updated_at"] = format_iso(now)
    save_topic(data_dir, state)

    print(
        f"[{state['slug']}] {sub['name']}: {status_msg} "
        f"(level {sub['level']}/5, checks {sub['checks_since_level']}/2, "
        f"ef {sub['ease_factor']}, interval {sub['interval_days']}d, "
        f"next_review {sub['next_review']})"
    )
    return 0


def render_bar(level: int) -> str:
    """Render a 10-char progress bar for a 0-5 level."""
    filled = max(0, min(10, level * 2))
    return f"[{BLOCK_FULL * filled}{BLOCK_EMPTY * (10 - filled)}]"


def render_overall_bar(pct: int) -> str:
    """Render a 10-char progress bar for an overall percentage."""
    filled = max(0, min(10, round(pct / 10)))
    return f"{BLOCK_FULL * filled}{BLOCK_EMPTY * (10 - filled)}"


def render_ascii_map(state: dict[str, Any]) -> str:
    """Render Jane Street style ASCII skill map."""
    pct = overall_mastery_pct(state)
    focus = focus_subskill_name(state)
    subskills = state["subskills"]
    name_width = max(20, max((len(s["name"]) for s in subskills), default=20))

    header_left = f"Topic: {state['topic']}"
    header_right = f"overall: {render_overall_bar(pct)} {pct}%"
    line_width = max(65, name_width + 38, len(header_left) + len(header_right) + 2)
    spacer = " " * max(2, line_width - len(header_left) - len(header_right))
    rule = "-" * line_width

    lines = [f"{header_left}{spacer}{header_right}", rule]
    for sub in subskills:
        lvl = sub["level"]
        bar = render_bar(lvl)
        tag = ""
        if lvl >= 4:
            tag = "  ★ independent"
        elif sub["name"] == focus:
            tag = "  ← current focus"
        lines.append(f"{sub['name']:<{name_width}}  {bar}  {lvl}/5{tag}")
    lines.append(rule)
    return "\n".join(lines)


def _mermaid_label(text: str) -> str:
    """Escape characters that break Mermaid node labels."""
    return text.replace('"', "'").replace("[", "(").replace("]", ")")


def render_mermaid_map(state: dict[str, Any]) -> str:
    """Render a valid Mermaid flowchart TD graph of subskills."""
    pct = overall_mastery_pct(state)
    focus = focus_subskill_name(state)
    lines = [
        "flowchart TD",
        f'    topic["{_mermaid_label(state["topic"])} ({pct}%)"]',
    ]
    for idx, sub in enumerate(state["subskills"]):
        node_id = f"s{idx}"
        lvl = sub["level"]
        if lvl >= 4:
            cls = "independent"
        elif sub["name"] == focus:
            cls = "focus"
        elif lvl > 0:
            cls = "learning"
        else:
            cls = "unseen"
        label = _mermaid_label(f"{sub['name']} ({lvl}/5)")
        lines.append(f'    {node_id}["{label}"]:::{cls}')
        lines.append(f"    topic --> {node_id}")

    lines.extend(
        [
            "    classDef independent fill:#16a34a,color:#fff,stroke:#15803d",
            "    classDef focus fill:#d97706,color:#fff,stroke:#b45309",
            "    classDef learning fill:#334155,color:#e2e8f0,stroke:#475569",
            "    classDef unseen fill:#1e293b,color:#94a3b8,stroke:#334155",
        ]
    )
    return "\n".join(lines)


def render_markdown_map(state: dict[str, Any]) -> str:
    """Render combined Markdown artifact (Mermaid + progress table + misconceptions)."""
    pct = overall_mastery_pct(state)
    focus = focus_subskill_name(state)
    lines = [
        f"# Skill Map: {state['topic']}",
        "",
        f"- **Overall mastery:** {pct}% (`{render_overall_bar(pct)}`)",
        f"- **Target level:** {state['target']}/5",
        f"- **Last updated:** {state['updated_at']}",
        "",
        "## Dependency & Mastery Graph",
        "",
        "```mermaid",
        render_mermaid_map(state),
        "```",
        "",
        "## Subskill Progress",
        "",
        "| Subskill | Level | Progress | Status | Next Review |",
        "| --- | --- | --- | --- | --- |",
    ]
    for sub in state["subskills"]:
        lvl = sub["level"]
        if lvl >= 4:
            status = "★ independent"
        elif sub["name"] == focus:
            status = "← current focus"
        else:
            status = "in progress" if lvl > 0 else "unassessed"
        nr = sub.get("next_review") or "due now"
        lines.append(
            f"| {sub['name']} | {lvl}/5 | `{render_bar(lvl)}` | {status} | {nr} |"
        )

    lines.extend(["", "## Misconception Summary", ""])
    any_misc = False
    for sub in state["subskills"]:
        miscs = sub.get("misconceptions", [])
        if miscs:
            any_misc = True
            lines.append(f"### {sub['name']}")
            for m in miscs:
                if isinstance(m, dict):
                    ts = m.get("timestamp", "")
                    note = m.get("note", "")
                    lines.append(f"- [{ts}] {note}")
                else:
                    lines.append(f"- {m}")
            lines.append("")
    if not any_misc:
        lines.append("None recorded.")

    return "\n".join(lines)


def cmd_map(args: argparse.Namespace) -> int:
    """Handle `map` subcommand."""
    data_dir = resolve_data_dir(args.data_dir)
    try:
        state = load_topic(data_dir, args.topic)
    except (KeyError, FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.format == "ascii":
        print(render_ascii_map(state))
    elif args.format == "mermaid":
        print(render_mermaid_map(state))
    else:
        print(render_markdown_map(state))
    return 0


def cmd_due(args: argparse.Namespace) -> int:
    """Handle `due` subcommand."""
    data_dir = resolve_data_dir(args.data_dir)
    library = load_library(data_dir)
    now = utc_now()
    due_items: list[tuple[tuple[int, str, int], str, dict[str, Any]]] = []

    for slug in library.get("topics", {}):
        path = topic_path(data_dir, slug)
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8") as fh:
            state = json.load(fh)
        for sub in state.get("subskills", []):
            if is_due(sub, now):
                nr = sub.get("next_review")
                # Sort overdue items (oldest next_review first), then never-reviewed (lowest level first)
                sort_key = (0 if nr else 1, nr or "", int(sub["level"]))
                due_items.append((sort_key, state["topic"], sub))

    if not due_items:
        print("No subskills due for review.")
        return 0

    due_items.sort(key=lambda item: item[0])
    for _, topic_name, sub in due_items:
        nr = sub.get("next_review") or "never-reviewed"
        print(f"{topic_name} | {sub['name']} | level {sub['level']}/5 | due: {nr}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """Handle `list` subcommand."""
    data_dir = resolve_data_dir(args.data_dir)
    library = load_library(data_dir)
    topics = library.get("topics", {})
    if not topics:
        print("No topics found.")
        return 0

    now = utc_now()
    for slug in sorted(topics):
        path = topic_path(data_dir, slug)
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8") as fh:
            state = json.load(fh)
        pct = overall_mastery_pct(state)
        due_count = sum(1 for s in state.get("subskills", []) if is_due(s, now))
        print(
            f"{state['topic']} (slug: {slug}) | mastery: {pct}% | due: {due_count}/{len(state.get('subskills', []))} | target: {state.get('target', 4)}/5"
        )
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """Handle `export` subcommand."""
    data_dir = resolve_data_dir(args.data_dir)
    try:
        state = load_topic(data_dir, args.topic)
    except (KeyError, FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    payload = {
        "format": SAVE_FORMAT_VERSION,
        "state": state,
    }
    print(json.dumps(payload, separators=(",", ":")))
    return 0


def _extract_json_payload(raw: str) -> dict[str, Any]:
    """Parse exported save-state text, stripping optional markdown fences."""
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    data = json.loads(text)
    if isinstance(data, dict) and "state" in data and data.get("format") == SAVE_FORMAT_VERSION:
        state = data["state"]
    elif isinstance(data, dict) and "topic" in data and "subskills" in data:
        state = data
    else:
        raise ValueError("Unrecognized save-state format.")

    if not isinstance(state.get("topic"), str) or not isinstance(state.get("subskills"), list):
        raise ValueError("Invalid save-state: missing 'topic' or 'subskills'.")
    state.setdefault("slug", slugify(state["topic"]))
    state.setdefault("target", 4)
    now_iso = format_iso(utc_now())
    state.setdefault("created_at", now_iso)
    state["updated_at"] = now_iso
    return state


def cmd_import(args: argparse.Namespace) -> int:
    """Handle `import` subcommand."""
    data_dir = resolve_data_dir(args.data_dir)
    if args.input:
        in_path = Path(args.input).expanduser()
        if not in_path.exists():
            print(f"Error: input file not found: {in_path}", file=sys.stderr)
            return 1
        raw = in_path.read_text(encoding="utf-8")
    else:
        raw = sys.stdin.read()

    if not raw.strip():
        print("Error: empty import input.", file=sys.stderr)
        return 1

    try:
        state = _extract_json_payload(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"Error: failed to parse save state: {exc}", file=sys.stderr)
        return 1

    save_topic(data_dir, state)
    print(
        f"Imported '{state['topic']}' (slug: {state['slug']}, subskills: {len(state['subskills'])})"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--data-dir",
        default=argparse.SUPPRESS,
        help=f"Data directory (default: {DEFAULT_DATA_DIR})",
    )

    parser = argparse.ArgumentParser(
        prog="tutor_state.py",
        description="Socratic Tutor deterministic state manager.",
    )
    parser.add_argument(
        "--data-dir",
        default=DEFAULT_DATA_DIR,
        help=f"Data directory (default: {DEFAULT_DATA_DIR})",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    p_init = subparsers.add_parser("init", parents=[common], help="Initialize a topic")
    p_init.add_argument("topic", help="Topic name")
    p_init.add_argument("--subskills", nargs="+", required=True, help="Subskill names")
    p_init.add_argument("--levels", nargs="*", type=int, default=None, help="Initial diagnostic levels (0-3)")
    p_init.add_argument("--target", type=int, choices=[4, 5], default=4, help="Target mastery level (4 or 5)")
    p_init.set_defaults(func=cmd_init)

    p_record = subparsers.add_parser("record", parents=[common], help="Record a check or review result")
    p_record.add_argument("topic", help="Topic name or slug")
    p_record.add_argument("subskill", help="Subskill name")
    p_record.add_argument("--result", choices=["pass", "fail"], required=True, help="Check result")
    p_record.add_argument(
        "--kind",
        choices=["guided", "unprompted", "lab", "adversarial"],
        required=True,
        help="Check kind",
    )
    p_record.add_argument("--note", default=None, help="Optional misconception or observation note")
    p_record.add_argument("--review", action="store_true", help="Mark as spaced review check")
    p_record.set_defaults(func=cmd_record)

    p_map = subparsers.add_parser("map", parents=[common], help="Render topic skill map")
    p_map.add_argument("topic", help="Topic name or slug")
    p_map.add_argument("--format", choices=["ascii", "mermaid", "markdown"], default="ascii", help="Output format")
    p_map.set_defaults(func=cmd_map)

    p_due = subparsers.add_parser("due", parents=[common], help="List subskills due for review")
    p_due.set_defaults(func=cmd_due)

    p_list = subparsers.add_parser("list", parents=[common], help="List all topics")
    p_list.set_defaults(func=cmd_list)

    p_export = subparsers.add_parser("export", parents=[common], help="Export portable save state")
    p_export.add_argument("topic", help="Topic name or slug")
    p_export.set_defaults(func=cmd_export)

    p_import = subparsers.add_parser("import", parents=[common], help="Import portable save state")
    p_import.add_argument("--input", default=None, help="Path to saved state file (defaults to stdin)")
    p_import.set_defaults(func=cmd_import)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

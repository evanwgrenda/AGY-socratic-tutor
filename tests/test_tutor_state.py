"""Unit tests for tutor_state.py CLI."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "agy-socratic-tutor"
    / "scripts"
)
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import tutor_state  # noqa: E402


class TutorStateTestCase(unittest.TestCase):
    """Test suite for Socratic Tutor deterministic state CLI."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def run_cli(self, *args: str, stdin_text: str | None = None) -> tuple[int, str, str]:
        """Run tutor_state.main with --data-dir and capture exit code, stdout, stderr."""
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        argv = ["--data-dir", str(self.data_dir), *args]
        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            if stdin_text is not None:
                with patch("sys.stdin", io.StringIO(stdin_text)):
                    code = tutor_state.main(argv)
            else:
                code = tutor_state.main(argv)
        return code, stdout_buf.getvalue(), stderr_buf.getvalue()

    def load_topic_json(self, slug: str) -> dict:
        path = self.data_dir / "topics" / f"{slug}.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_init_caps_diagnostic_levels_at_three(self) -> None:
        code, out, _ = self.run_cli(
            "init",
            "Python Asyncio",
            "--subskills",
            "event-loop",
            "coroutines",
            "tasks",
            "--levels",
            "5",
            "4",
            "2",
            "--target",
            "5",
        )
        self.assertEqual(code, 0)
        self.assertIn("capped at 3", out)

        state = self.load_topic_json("python-asyncio")
        self.assertEqual(state["target"], 5)
        levels = [s["level"] for s in state["subskills"]]
        self.assertEqual(levels, [3, 3, 2])

        lib = json.loads((self.data_dir / "library.json").read_text(encoding="utf-8"))
        self.assertIn("python-asyncio", lib["topics"])

    def test_init_mismatched_levels_fails(self) -> None:
        code, _, err = self.run_cli(
            "init",
            "Graphs",
            "--subskills",
            "bfs",
            "dfs",
            "--levels",
            "1",
        )
        self.assertEqual(code, 1)
        self.assertIn("must match", err)

    def test_record_anti_inflation_rejects_single_and_guided_only_passes(self) -> None:
        self.run_cli("init", "SQL", "--subskills", "joins", "indexes", "--levels", "1", "0")

        # 1 unprompted pass is not enough (needs >= 2 checks)
        code, out, _ = self.run_cli(
            "record", "sql", "joins", "--result", "pass", "--kind", "unprompted"
        )
        self.assertEqual(code, 0)
        self.assertIn("held:", out)
        state = self.load_topic_json("sql")
        self.assertEqual(state["subskills"][0]["level"], 1)
        self.assertEqual(state["subskills"][0]["checks_since_level"], 1)

        # 2 guided passes without unprompted/lab must NOT raise level
        self.run_cli("record", "sql", "indexes", "--result", "pass", "--kind", "guided")
        code, out, _ = self.run_cli(
            "record", "sql", "indexes", "--result", "pass", "--kind", "guided"
        )
        self.assertEqual(code, 0)
        self.assertIn("held: needs >=2 checks including unprompted/lab", out)
        state = self.load_topic_json("sql")
        self.assertEqual(state["subskills"][1]["level"], 0)
        self.assertEqual(state["subskills"][1]["checks_since_level"], 2)
        self.assertFalse(state["subskills"][1]["has_unprompted_or_lab"])

    def test_record_valid_level_up_resets_counters(self) -> None:
        self.run_cli("init", "SQL", "--subskills", "joins", "ctes", "--levels", "1", "1")

        # guided + unprompted -> level up
        self.run_cli("record", "sql", "joins", "--result", "pass", "--kind", "guided")
        code, out, _ = self.run_cli(
            "record", "sql", "joins", "--result", "pass", "--kind", "unprompted"
        )
        self.assertEqual(code, 0)
        self.assertIn("leveled_up: 1 -> 2", out)

        # 2 lab/unprompted -> level up
        self.run_cli("record", "sql", "ctes", "--result", "pass", "--kind", "lab")
        code, out, _ = self.run_cli(
            "record", "sql", "ctes", "--result", "pass", "--kind", "unprompted"
        )
        self.assertEqual(code, 0)
        self.assertIn("leveled_up: 1 -> 2", out)

        state = self.load_topic_json("sql")
        for sub in state["subskills"]:
            self.assertEqual(sub["level"], 2)
            self.assertEqual(sub["checks_since_level"], 0)
            self.assertFalse(sub["has_unprompted_or_lab"])
            self.assertFalse(sub["has_adversarial"])

    def test_level_five_requires_adversarial_pass(self) -> None:
        self.run_cli("init", "TCP", "--subskills", "congestion", "--levels", "3", "--target", "5")

        # Raise 3 -> 4 via 2 unprompted passes
        self.run_cli("record", "tcp", "congestion", "--result", "pass", "--kind", "unprompted")
        self.run_cli("record", "tcp", "congestion", "--result", "pass", "--kind", "unprompted")
        self.assertEqual(self.load_topic_json("tcp")["subskills"][0]["level"], 4)

        # Two unprompted passes at level 4 must NOT raise to 5
        self.run_cli("record", "tcp", "congestion", "--result", "pass", "--kind", "unprompted")
        code, out, _ = self.run_cli(
            "record", "tcp", "congestion", "--result", "pass", "--kind", "lab"
        )
        self.assertEqual(code, 0)
        self.assertIn("held: level 5 requires an adversarial pass", out)
        self.assertEqual(self.load_topic_json("tcp")["subskills"][0]["level"], 4)

        # Now an adversarial pass satisfies checks >= 2, unprompted/lab, and adversarial
        code, out, _ = self.run_cli(
            "record", "tcp", "congestion", "--result", "pass", "--kind", "adversarial"
        )
        self.assertEqual(code, 0)
        self.assertIn("leveled_up: 4 -> 5", out)
        self.assertEqual(self.load_topic_json("tcp")["subskills"][0]["level"], 5)

    def test_review_fail_demotes_and_logs_misconception(self) -> None:
        self.run_cli("init", "Rust", "--subskills", "borrowing", "--levels", "3")
        # Add 1 pass so we verify counters reset on review demotion
        self.run_cli("record", "rust", "borrowing", "--result", "pass", "--kind", "guided")

        code, out, _ = self.run_cli(
            "record",
            "rust",
            "borrowing",
            "--result",
            "fail",
            "--kind",
            "unprompted",
            "--review",
            "--note",
            "Confused mutable alias with shared ref",
        )
        self.assertEqual(code, 0)
        self.assertIn("demoted: 3 -> 2 (review fail)", out)

        sub = self.load_topic_json("rust")["subskills"][0]
        self.assertEqual(sub["level"], 2)
        self.assertEqual(sub["checks_since_level"], 0)
        self.assertFalse(sub["has_unprompted_or_lab"])
        self.assertEqual(len(sub["misconceptions"]), 1)
        self.assertEqual(
            sub["misconceptions"][0]["note"], "Confused mutable alias with shared ref"
        )

    def test_sm2_progression_and_ease_factor_floor(self) -> None:
        self.run_cli("init", "Math", "--subskills", "eigenvalues", "--levels", "1")

        t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        with patch.object(tutor_state, "utc_now", return_value=t0):
            self.run_cli("record", "math", "eigenvalues", "--result", "pass", "--kind", "unprompted")
        sub = self.load_topic_json("math")["subskills"][0]
        self.assertEqual(sub["repetitions"], 1)
        self.assertEqual(sub["interval_days"], 1)
        self.assertEqual(sub["ease_factor"], 2.5)
        self.assertEqual(sub["next_review"], "2026-01-02T12:00:00Z")

        t1 = t0 + timedelta(days=1)
        with patch.object(tutor_state, "utc_now", return_value=t1):
            self.run_cli("record", "math", "eigenvalues", "--result", "pass", "--kind", "adversarial")
        sub = self.load_topic_json("math")["subskills"][0]
        self.assertEqual(sub["repetitions"], 2)
        self.assertEqual(sub["interval_days"], 6)
        self.assertEqual(sub["ease_factor"], 2.6)
        self.assertEqual(sub["next_review"], "2026-01-08T12:00:00Z")

        t2 = t1 + timedelta(days=6)
        with patch.object(tutor_state, "utc_now", return_value=t2):
            self.run_cli("record", "math", "eigenvalues", "--result", "pass", "--kind", "unprompted")
        sub = self.load_topic_json("math")["subskills"][0]
        self.assertEqual(sub["repetitions"], 3)
        self.assertEqual(sub["interval_days"], 16)  # round(6 * 2.6) = 16

        # Repeated fails must reset repetitions/interval and floor ease_factor at 1.3
        for idx in range(6):
            with patch.object(tutor_state, "utc_now", return_value=t2 + timedelta(days=idx + 1)):
                self.run_cli(
                    "record", "math", "eigenvalues", "--result", "fail", "--kind", "unprompted", "--review"
                )
        sub = self.load_topic_json("math")["subskills"][0]
        self.assertEqual(sub["repetitions"], 0)
        self.assertEqual(sub["interval_days"], 1)
        self.assertGreaterEqual(sub["ease_factor"], 1.3)
        self.assertEqual(sub["ease_factor"], 1.3)

    def test_map_formats_ascii_mermaid_markdown(self) -> None:
        self.run_cli(
            "init",
            "Compilers",
            "--subskills",
            "lexing",
            "parsing",
            "codegen",
            "--levels",
            "3",
            "2",
            "1",
        )
        # Raise lexing to 4 so we see ★ independent
        self.run_cli("record", "compilers", "lexing", "--result", "pass", "--kind", "unprompted")
        self.run_cli("record", "compilers", "lexing", "--result", "pass", "--kind", "unprompted")
        # Record a misconception on codegen
        self.run_cli(
            "record",
            "compilers",
            "codegen",
            "--result",
            "fail",
            "--kind",
            "guided",
            "--note",
            "Forgot register spilling",
        )

        # ASCII
        code, ascii_out, _ = self.run_cli("map", "compilers", "--format", "ascii")
        self.assertEqual(code, 0)
        self.assertIn("\u2588", ascii_out)
        self.assertIn("\u2591", ascii_out)
        self.assertIn("4/5", ascii_out)
        self.assertIn("★ independent", ascii_out)
        self.assertIn("← current focus", ascii_out)

        # Mermaid
        code, mermaid_out, _ = self.run_cli("map", "compilers", "--format", "mermaid")
        self.assertEqual(code, 0)
        self.assertTrue(mermaid_out.startswith("flowchart TD"))
        self.assertIn("lexing (4/5)", mermaid_out)
        self.assertIn(":::independent", mermaid_out)
        self.assertIn(":::focus", mermaid_out)

        # Markdown
        code, md_out, _ = self.run_cli("map", "compilers", "--format", "markdown")
        self.assertEqual(code, 0)
        self.assertIn("# Skill Map: Compilers", md_out)
        self.assertIn("```mermaid", md_out)
        self.assertIn("| Subskill | Level | Progress | Status | Next Review |", md_out)
        self.assertIn("## Misconception Summary", md_out)
        self.assertIn("Forgot register spilling", md_out)

    def test_list_and_due_sorting(self) -> None:
        self.run_cli("init", "Topic A", "--subskills", "a1", "a2", "--levels", "2", "1")
        self.run_cli("init", "Topic B", "--subskills", "b1", "--levels", "3")

        # Set a1 due earlier than b1, and a2 never reviewed
        now = datetime(2026, 6, 10, 12, 0, 0, tzinfo=timezone.utc)
        with patch.object(tutor_state, "utc_now", return_value=now - timedelta(days=5)):
            self.run_cli("record", "Topic A", "a1", "--result", "pass", "--kind", "unprompted")
        with patch.object(tutor_state, "utc_now", return_value=now - timedelta(days=2)):
            self.run_cli("record", "Topic B", "b1", "--result", "pass", "--kind", "unprompted")

        with patch.object(tutor_state, "utc_now", return_value=now):
            code_list, list_out, _ = self.run_cli("list")
            code_due, due_out, _ = self.run_cli("due")

        self.assertEqual(code_list, 0)
        self.assertIn("Topic A (slug: topic-a)", list_out)
        self.assertIn("Topic B (slug: topic-b)", list_out)

        self.assertEqual(code_due, 0)
        due_lines = due_out.strip().splitlines()
        self.assertEqual(len(due_lines), 3)
        # a1 (due 2026-06-06) before b1 (due 2026-06-09) before a2 (never-reviewed)
        self.assertIn("a1", due_lines[0])
        self.assertIn("b1", due_lines[1])
        self.assertIn("a2", due_lines[2])

    def test_export_import_roundtrip(self) -> None:
        self.run_cli("init", "Distributed Systems", "--subskills", "raft", "paxos", "--levels", "2", "1")
        self.run_cli("record", "distributed-systems", "raft", "--result", "pass", "--kind", "unprompted")
        self.run_cli(
            "record",
            "distributed-systems",
            "paxos",
            "--result",
            "fail",
            "--kind",
            "guided",
            "--note",
            "Mixed up Prepare and Accept phases",
        )
        original = self.load_topic_json("distributed-systems")

        code, exported, _ = self.run_cli("export", "distributed-systems")
        self.assertEqual(code, 0)

        # Import into a completely fresh data directory via stdin (with markdown fences)
        fresh_dir = Path(self.tmpdir.name) / "fresh"
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        fenced = f"```json\n{exported.strip()}\n```"
        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            with patch("sys.stdin", io.StringIO(fenced)):
                imp_code = tutor_state.main(["--data-dir", str(fresh_dir), "import"])
        self.assertEqual(imp_code, 0)
        self.assertIn("Imported 'Distributed Systems'", stdout_buf.getvalue())

        restored = json.loads((fresh_dir / "topics" / "distributed-systems.json").read_text(encoding="utf-8"))
        self.assertEqual(restored["topic"], original["topic"])
        self.assertEqual(restored["target"], original["target"])
        self.assertEqual(restored["subskills"], original["subskills"])

        # Also test --input file import
        save_file = Path(self.tmpdir.name) / "save.json"
        save_file.write_text(exported, encoding="utf-8")
        fresh_dir2 = Path(self.tmpdir.name) / "fresh2"
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            imp_code2 = tutor_state.main(
                ["--data-dir", str(fresh_dir2), "import", "--input", str(save_file)]
            )
        self.assertEqual(imp_code2, 0)


if __name__ == "__main__":
    unittest.main()

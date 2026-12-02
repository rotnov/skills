from __future__ import annotations

import hang_guard  # noqa: F401
import tempfile
import time
import unittest
from pathlib import Path

from learning_support import claude_rows, codex_rows, write_jsonl
import transcripts

TURNS = [
    {"user": "fix the build"},
    {"call": ("Bash", {"command": "make"})},
    {"result": ("make: *** Error 2", True)},
    {"call": ("Bash", {"command": "make clean all"})},
    {"result": ("ok", False)},
    {"say": "Build fixed."},
    {"user": "no, you broke the tests"},
]


class TranscriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def claude(self, turns=TURNS, name="abc", **kwargs) -> Path:
        return write_jsonl(
            self.home / ".claude" / "projects" / "-work-app" / f"{name}.jsonl",
            claude_rows("/work/app", turns, session_id=name, **kwargs),
        )

    def codex(self, turns=TURNS, name="x", **meta) -> Path:
        return write_jsonl(
            self.home / ".codex" / "sessions" / "2026" / "12" / "01" / f"rollout-{name}.jsonl",
            codex_rows("/work/app", turns, **meta),
        )

    def test_lists_both_clients(self) -> None:
        a, b = self.claude(), self.codex()
        self.assertEqual(
            transcripts.list_transcripts(self.home), [("claude", a), ("codex", b)]
        )

    def test_missing_folders_give_empty_list(self) -> None:
        self.assertEqual(transcripts.list_transcripts(self.home), [])

    def test_parses_claude(self) -> None:
        session = transcripts.parse("claude", self.claude())
        self.assertEqual(session.session_id, "abc")
        self.assertEqual(session.cwd, "/work/app")
        self.assertEqual(
            [event.role for event in session.events],
            ["user", "tool_call", "tool_result", "tool_call", "tool_result", "assistant", "user"],
        )
        error = session.events[2]
        self.assertTrue(error.is_error)
        self.assertEqual(error.name, "Bash")
        self.assertEqual(error.line, 2)
        self.assertEqual(transcripts.tool_call_count(session), 2)
        self.assertEqual(transcripts.first_user_text(session), "fix the build")
        self.assertEqual(session.line_count, 7)

    def test_parses_codex(self) -> None:
        session = transcripts.parse("codex", self.codex())
        self.assertEqual(session.session_id, "codex-s")
        self.assertEqual(session.cwd, "/work/app")
        self.assertEqual(
            [event.role for event in session.events],
            ["user", "tool_call", "tool_result", "tool_call", "tool_result", "assistant", "user"],
        )
        self.assertTrue(session.events[2].is_error)
        self.assertFalse(session.events[4].is_error)
        self.assertEqual(session.events[2].name, "Bash")
        self.assertEqual(session.events[0].line, 1)

    def test_peek_cwd(self) -> None:
        self.assertEqual(transcripts.peek_cwd("claude", self.claude()), "/work/app")
        self.assertEqual(transcripts.peek_cwd("codex", self.codex()), "/work/app")

    def test_injected_and_sidechain_lines_are_not_user_messages(self) -> None:
        rows = claude_rows("/work/app", [{"user": "<system-reminder>x</system-reminder>"}, {"user": "real"}])
        rows.append({**rows[1], "isSidechain": True, "message": {"content": "side"}})
        path = write_jsonl(self.home / "t.jsonl", rows)
        session = transcripts.parse("claude", path)
        self.assertEqual([event.text for event in session.events], ["real"])

    def test_bad_lines_are_skipped(self) -> None:
        path = self.claude()
        with path.open("a", encoding="utf-8") as handle:
            handle.write("{not json\n")
        session = transcripts.parse("claude", path)
        self.assertEqual(session.line_count, 8)
        self.assertEqual(len(session.events), 7)

    def test_codex_exit_code_in_plain_text_output(self) -> None:
        self.assertTrue(transcripts.codex_failed("Process exited with code 2\nboom"))
        self.assertFalse(transcripts.codex_failed("Exit code: 0\nfine"))
        self.assertFalse(transcripts.codex_failed("plain text"))

    def test_stable_end(self) -> None:
        path = self.claude()
        session = transcripts.parse("claude", path)
        now = time.time()
        self.assertEqual(transcripts.stable_end(session, now + 3600), 7)
        self.assertEqual(transcripts.stable_end(session, now), 6)
        quiet = transcripts.parse(
            "claude", self.claude(turns=[{"say": "hello"}], name="quiet")
        )
        self.assertEqual(transcripts.stable_end(quiet, now), 0)

    def test_own_sessions_are_recognised(self) -> None:
        marked = transcripts.parse(
            "claude",
            self.claude(turns=[{"user": "learning-harvest-run: do it"}], name="m"),
        )
        self.assertTrue(transcripts.is_own_session(marked))
        manual = transcripts.parse(
            "claude",
            self.claude(
                turns=[
                    {"user": "learning harvest"},
                    {"call": ("Bash", {"command": "uv run x/harvest.py begin-run"})},
                ],
                name="h",
            ),
        )
        self.assertTrue(transcripts.is_own_session(manual))
        self.assertFalse(transcripts.is_own_session(transcripts.parse("claude", self.claude())))

    def test_fork_copies_are_not_read_twice(self) -> None:
        parent_rows = claude_rows("/work/app", TURNS, session_id="parent")
        own_rows = claude_rows(
            "/work/app", [{"user": "continue in the fork"}, {"say": "ok"}], session_id="fork"
        )
        folder = self.home / "project"
        write_jsonl(folder / "parent.jsonl", parent_rows)
        path = write_jsonl(folder / "fork.jsonl", parent_rows + own_rows)
        session = transcripts.parse("claude", path)
        self.assertEqual([e.text for e in session.events], ["continue in the fork", "ok"])
        self.assertEqual(session.events[0].line, 7)
        self.assertEqual(session.line_count, 9)

    def test_copied_rows_are_kept_when_the_original_is_gone(self) -> None:
        lost_rows = claude_rows("/work/app", TURNS, session_id="deleted")
        path = write_jsonl(self.home / "project" / "resumed.jsonl", lost_rows)
        self.assertEqual(len(transcripts.parse("claude", path).events), 7)

    def test_compact_summary_is_not_a_user_message(self) -> None:
        rows = claude_rows("/work/app", [{"user": "summary of earlier work"}, {"user": "real"}])
        rows[0]["isCompactSummary"] = True
        session = transcripts.parse("claude", write_jsonl(self.home / "c.jsonl", rows))
        self.assertEqual([e.text for e in session.events], ["real"])

    def test_codex_subagent_fork_and_instruction_messages(self) -> None:
        child = transcripts.parse("codex", self.codex(name="child", parent_thread_id="p1"))
        self.assertTrue(transcripts.is_subagent(child))
        fork = transcripts.parse("codex", self.codex(name="fork", forked_from_id="root-1"))
        self.assertEqual(fork.group, "root-1")
        plain = transcripts.parse(
            "codex",
            self.codex(
                turns=[
                    {"user": "# AGENTS.md instructions"},
                    {"user": "# Response annotations:\n- note"},
                    {"user": "## Referenced chats with Codex:\n- chat"},
                    {"user": "go"},
                ],
                name="p",
            ),
        )
        self.assertFalse(transcripts.is_subagent(plain))
        self.assertEqual(plain.group, "codex-s")
        self.assertEqual([e.text for e in plain.events], ["go"])


if __name__ == "__main__":
    unittest.main()

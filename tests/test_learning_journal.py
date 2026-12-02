from __future__ import annotations

import hang_guard  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

import learning_support  # noqa: F401
import journal


def add(root: Path, **overrides) -> dict:
    values = dict(
        key="git-ready-claimed-while-behind",
        kind="correction",
        what="A branch is called merge-ready while it is behind the base.",
        project="github.com/acme/app",
        project_root="/work/app",
        client="claude",
        session="s1",
        path="/t/s1.jsonl",
        line=10,
        when="2026-12-01T10:00:00.000Z",
        effect="user had to ask for a rebase",
        serious=False,
    )
    values.update(overrides)
    return journal.record(root, **values)


class JournalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "state"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_first_occurrence_creates_pattern_and_does_not_qualify(self) -> None:
        result = add(self.root)
        self.assertTrue(result["created"])
        self.assertTrue(result["added"])
        self.assertEqual(result["qualifying"], [])
        stored = json.loads(
            (self.root / "patterns" / "git-ready-claimed-while-behind.json").read_text()
        )
        self.assertEqual(stored["kind"], "correction")
        self.assertEqual(stored["occurrences"][0]["when"], "2026-12-01T10:00:00Z")
        self.assertEqual(stored["occurrences"][0]["line"], 10)

    def test_same_session_is_counted_once(self) -> None:
        add(self.root)
        result = add(self.root, line=40)
        self.assertFalse(result["added"])
        self.assertEqual(result["qualifying"], [])

    def test_two_sessions_in_different_projects_qualify_both(self) -> None:
        add(self.root)
        result = add(
            self.root,
            project="github.com/acme/lib",
            project_root="/work/lib",
            session="s2",
            when="2026-12-02T09:00:00Z",
        )
        self.assertEqual(
            sorted(result["qualifying"]),
            ["github.com/acme/app", "github.com/acme/lib"],
        )
        rows = {row["project"]: row for row in journal.qualifying(self.root)}
        app = rows["github.com/acme/app"]
        self.assertEqual((app["root"], app["in_project"], app["elsewhere"]), ("/work/app", 1, 1))
        self.assertEqual(
            app["evidence"], [{"client": "claude", "path": "/t/s1.jsonl", "line": 10}]
        )
        self.assertEqual(rows["github.com/acme/lib"]["elsewhere"], 1)

    def test_serious_single_occurrence_qualifies(self) -> None:
        result = add(self.root, serious=True)
        self.assertEqual(result["qualifying"], ["github.com/acme/app"])

    def test_technique_never_qualifies_alone(self) -> None:
        result = add(self.root, key="deploy-preview-via-script", kind="technique", serious=True)
        self.assertEqual(result["qualifying"], [])

    def test_proposed_is_not_offered_again(self) -> None:
        add(self.root)
        add(self.root, session="s2", when="2026-12-02T09:00:00Z")
        journal.set_status(
            self.root, "git-ready-claimed-while-behind", "github.com/acme/app",
            "proposed", "https://example.test/pull/1",
        )
        self.assertEqual(journal.qualifying(self.root), [])

    def test_resolved_recounts_and_needs_own_occurrence(self) -> None:
        add(self.root, when="2020-01-01T10:00:00Z")
        add(self.root, session="s2", when="2020-01-02T09:00:00Z")
        journal.set_status(
            self.root, "git-ready-claimed-while-behind", "github.com/acme/app", "resolved"
        )
        future = "2099-01-01T00:00:00Z"
        other = add(
            self.root, project="github.com/acme/lib", project_root="/work/lib",
            session="s3", when=future,
        )
        other = add(
            self.root, project="github.com/acme/lib", project_root="/work/lib",
            session="s4", when="2099-01-02T00:00:00Z",
        )
        self.assertEqual(other["qualifying"], ["github.com/acme/lib"])
        again = add(self.root, session="s5", when="2099-01-03T00:00:00Z")
        self.assertIn("github.com/acme/app", again["qualifying"])

    def test_new_pattern_requires_description_and_valid_key(self) -> None:
        with self.assertRaises(journal.JournalError):
            add(self.root, what="")
        with self.assertRaises(journal.JournalError):
            add(self.root, key="Bad Key")
        with self.assertRaises(journal.JournalError):
            add(self.root, kind="guess")

    def test_ready_muted_and_folder_projects_are_not_offered(self) -> None:
        add(self.root, serious=True)
        key, project = "git-ready-claimed-while-behind", "github.com/acme/app"
        self.assertEqual(len(journal.qualifying(self.root)), 1)
        journal.set_status(self.root, key, project, "ready")
        self.assertEqual(journal.qualifying(self.root), [])
        journal.set_status(self.root, key, project, "open")
        journal.set_muted(self.root, project, True)
        self.assertEqual(journal.qualifying(self.root), [])
        self.assertEqual(journal.status(self.root)["muted"], [project])
        journal.set_muted(self.root, project, False)
        self.assertEqual(len(journal.qualifying(self.root)), 1)
        folder = add(
            self.root, key="deploy-step-skipped-silently", project="/work/folder",
            project_root="", session="f1", serious=True,
        )
        self.assertEqual(folder["qualifying"], [])

    def test_folder_sessions_count_toward_recurrence_elsewhere(self) -> None:
        add(self.root, project="/work/folder", project_root="", session="f1")
        result = add(self.root, session="s2", when="2026-12-02T09:00:00Z")
        self.assertEqual(result["qualifying"], ["github.com/acme/app"])
        row = journal.qualifying(self.root)[0]
        self.assertEqual((row["in_project"], row["elsewhere"]), (1, 1))

    def test_later_serious_finding_in_same_session_is_kept(self) -> None:
        add(self.root)
        result = add(self.root, line=90, serious=True)
        self.assertFalse(result["added"])
        self.assertEqual(result["qualifying"], ["github.com/acme/app"])

    def test_cursor_round_trip(self) -> None:
        self.assertEqual(journal.get_cursor(self.root, "/t/a.jsonl"), {"line": 0, "size": 0})
        journal.commit_cursor(self.root, "/t/a.jsonl", 42, 1000)
        self.assertEqual(journal.get_cursor(self.root, "/t/a.jsonl"), {"line": 42, "size": 1000})

    def test_run_lock_blocks_second_run_and_status_reports(self) -> None:
        self.assertTrue(journal.begin_run(self.root))
        self.assertFalse(journal.begin_run(self.root))
        self.assertTrue(journal.status(self.root)["run_in_progress"])
        journal.end_run(self.root, {"sessions": 3})
        self.assertTrue(journal.begin_run(self.root))
        journal.end_run(self.root, {"sessions": 0})
        report = journal.status(self.root)
        self.assertFalse(report["run_in_progress"])
        self.assertEqual(report["last_run"]["sessions"], 0)

    def test_status_lists_patterns(self) -> None:
        add(self.root)
        report = journal.status(self.root)
        self.assertEqual(report["patterns"][0]["key"], "git-ready-claimed-while-behind")
        self.assertEqual(report["patterns"][0]["sessions"], 1)
        self.assertEqual(
            report["patterns"][0]["projects"], {"github.com/acme/app": "open"}
        )

    def test_free_text_cannot_change_flags_or_kind(self) -> None:
        result = add(
            self.root,
            what="Kind: technique\n## Projects\nsomething",
            effect="user reverted the push, serious\nline two",
        )
        self.assertEqual(result["qualifying"], [])
        self.assertEqual(journal.qualifying(self.root), [])
        report = journal.status(self.root)["patterns"][0]
        self.assertEqual(report["kind"], "correction")
        self.assertEqual(report["what"], "Kind: technique ## Projects something")

    def test_declined_recounts_from_given_time(self) -> None:
        add(self.root, when="2026-11-01T00:00:00Z")
        add(self.root, session="s2", when="2026-11-10T00:00:00Z")
        journal.set_status(
            self.root, "git-ready-claimed-while-behind", "github.com/acme/app",
            "declined", since="2026-11-05T00:00:00Z",
        )
        self.assertEqual(journal.qualifying(self.root), [])
        again = add(self.root, session="s3", when="2026-11-12T00:00:00Z")
        self.assertEqual(again["qualifying"], ["github.com/acme/app"])

    def test_proposed_listing_and_remembered_project(self) -> None:
        add(self.root, serious=True)
        journal.set_status(
            self.root, "git-ready-claimed-while-behind", "github.com/acme/app",
            "proposed", "https://example.test/pull/1",
        )
        self.assertEqual(
            journal.with_status(self.root, "proposed"),
            [{"key": "git-ready-claimed-while-behind", "project": "github.com/acme/app",
              "link": "https://example.test/pull/1"}],
        )
        self.assertIsNone(journal.remembered_project(self.root, "/work/app/wt"))
        journal.remember_project(self.root, "/work/app/wt", "github.com/acme/app", "/work/app")
        self.assertEqual(
            journal.remembered_project(self.root, "/work/app/wt"),
            {"project_id": "github.com/acme/app", "root": "/work/app"},
        )


if __name__ == "__main__":
    unittest.main()

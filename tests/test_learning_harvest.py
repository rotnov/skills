from __future__ import annotations

import hang_guard  # noqa: F401
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from learning_support import SCRIPTS, claude_rows, codex_rows, git_repo, write_jsonl

HARVEST = SCRIPTS / "harvest.py"
TURNS = [
    {"user": "ship it"},
    {"call": ("Bash", {"command": "a"})},
    {"result": ("boom", True)},
    {"call": ("Bash", {"command": "b"})},
    {"result": ("ok", False)},
    {"call": ("Bash", {"command": "c"})},
    {"result": ("ok", False)},
    {"say": "Shipped."},
]


class HarvestCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.home = self.base / "home"
        self.state = self.base / "state"
        self.repo = git_repo(self.base / "app", "git@github.com:acme/app.git")
        self.other = git_repo(self.base / "plain", "git@github.com:acme/plain.git")
        self.folder = self.base / "umbrella"
        self.folder.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(self, *args: str, code: int = 0) -> dict:
        env = {**os.environ, "LEARNING_HOME": str(self.home),
               "LEARNING_STATE_DIR": str(self.state)}
        done = subprocess.run(
            [sys.executable, str(HARVEST), *args],
            capture_output=True, text=True, check=False, env=env,
        )
        self.assertEqual(done.returncode, code, done.stderr + done.stdout)
        return json.loads(done.stdout)

    def claude(self, name: str, cwd: Path, turns=TURNS, age: int = 7200) -> Path:
        path = write_jsonl(
            self.home / ".claude" / "projects" / "x" / f"{name}.jsonl",
            claude_rows(str(cwd), turns, session_id=name),
        )
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        return path

    def test_discover_reads_every_project(self) -> None:
        self.claude("in-repo", self.repo, age=7300)
        self.claude("other-repo", self.other, age=7200)
        self.claude("in-folder", self.folder, age=7100)
        found = self.run_cli("discover")
        self.assertEqual(
            [s["project_id"] for s in found["sessions"]],
            ["github.com/acme/app", "github.com/acme/plain", str(self.folder)],
        )
        entry = found["sessions"][0]
        self.assertEqual((entry["from_line"], entry["to_line"]), (0, 8))
        self.assertEqual(found["unparsed"], {"claude": 0, "codex": 0})
        self.assertEqual(found["not_located"], 0)

    def test_locations_cannot_be_set_by_arguments(self) -> None:
        for flag in ("--home", "--state-dir", "--gh"):
            done = subprocess.run(
                [sys.executable, str(HARVEST), "status", flag, "x"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(done.returncode, 2, flag)
            self.assertIn("unrecognized arguments", done.stderr)

    def test_discover_includes_codex(self) -> None:
        path = write_jsonl(
            self.home / ".codex" / "sessions" / "2026" / "12" / "01" / "rollout-a.jsonl",
            codex_rows(str(self.repo), TURNS),
        )
        stamp = time.time() - 7200
        os.utime(path, (stamp, stamp))
        found = self.run_cli("discover")
        self.assertEqual(found["sessions"][0]["client"], "codex")

    def test_discover_filters(self) -> None:
        self.claude("short", self.repo, turns=[{"user": "hi"}, {"say": "hello"}])
        self.claude("own", self.repo, turns=[{"user": "learning-harvest-run: go"}, *TURNS[1:]])
        gone = self.claude("gone", self.base / "deleted" / "repo")
        old = self.claude("old", self.repo, age=20 * 86400)
        found = self.run_cli("discover")
        self.assertEqual(found["sessions"], [])
        self.assertEqual(found["not_located"], 1)
        self.assertEqual(found["not_located_sample"], [str(gone)])
        since = self.run_cli("discover", "--since", "2020-01-01")
        self.assertEqual([s["path"] for s in since["sessions"]], [str(old)])

    def test_running_session_is_read_up_to_last_user_message(self) -> None:
        self.claude("live", self.repo, turns=[*TURNS, {"user": "now do more"}], age=0)
        found = self.run_cli("discover")
        self.assertEqual(found["sessions"][0]["to_line"], 8)

    def test_cursor_makes_discover_incremental(self) -> None:
        path = self.claude("kept", self.repo)
        self.run_cli("commit-cursor", "--path", str(path), "--line", "8")
        self.assertEqual(self.run_cli("discover")["sessions"], [])
        with path.open("a", encoding="utf-8") as handle:
            for row in claude_rows(
                str(self.repo), [{"user": "one more thing"}, {"say": "ok"}], session_id="kept"
            ):
                handle.write(json.dumps(row) + "\n")
        stamp = time.time() - 7200
        os.utime(path, (stamp, stamp))
        entry = self.run_cli("discover")["sessions"][0]
        self.assertEqual((entry["from_line"], entry["to_line"]), (8, 10))

    def test_partial_read_is_parsed_again(self) -> None:
        path = self.claude("live", self.repo, turns=[*TURNS, {"user": "more"}], age=0)
        self.run_cli("commit-cursor", "--path", str(path), "--line", "8")
        stamp = time.time() - 7200
        os.utime(path, (stamp, stamp))
        entry = self.run_cli("discover")["sessions"][0]
        self.assertEqual((entry["from_line"], entry["to_line"]), (8, 9))

    def test_limit_and_remaining(self) -> None:
        for index in range(3):
            self.claude(f"s{index}", self.repo, age=7200 + index * 60)
        found = self.run_cli("discover", "--limit", "2")
        self.assertEqual(len(found["sessions"]), 2)
        self.assertEqual(found["remaining"], 1)
        self.assertTrue(found["sessions"][0]["path"].endswith("s2.jsonl"))

    def test_projects_take_turns(self) -> None:
        for index in range(3):
            self.claude(f"busy{index}", self.repo, age=9000 - index * 60)
        self.claude("quiet", self.other, age=7200)
        first = self.run_cli("discover", "--limit", "2")
        self.assertEqual(
            [Path(s["path"]).stem for s in first["sessions"]], ["busy0", "quiet"]
        )
        self.assertEqual((first["remaining"], first["projects"]), (2, 2))
        for item in first["sessions"]:
            self.run_cli("commit-cursor", "--path", item["path"], "--line", str(item["to_line"]))
        second = self.run_cli("discover", "--limit", "2")
        self.assertEqual(
            [Path(s["path"]).stem for s in second["sessions"]], ["busy1", "busy2"]
        )
        self.assertEqual(second["remaining"], 0)

    def test_limit_must_be_positive(self) -> None:
        self.assertIn("error", self.run_cli("discover", "--limit", "0", code=2))

    def finished(self, days_ago: float) -> None:
        moment = time.gmtime(time.time() - days_ago * 86400)
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "runs.jsonl").write_text(
            json.dumps({"finished": time.strftime("%Y-%m-%dT%H:%M:%SZ", moment)}) + "\n"
        )

    def test_expired_counts_sessions_that_aged_out_unread(self) -> None:
        self.claude("aged", self.repo, age=15 * 86400)
        self.claude("long-gone", self.repo, age=20 * 86400)
        self.claude("trivial", self.repo, age=15 * 86400,
                    turns=[{"user": "hi"}, {"say": "hello"}])
        self.claude("read", self.repo, age=15 * 86400 + 60)
        self.claude("fresh", self.repo)
        read = self.home / ".claude" / "projects" / "x" / "read.jsonl"
        self.run_cli("commit-cursor", "--path", str(read), "--line", "8")
        self.assertEqual(self.run_cli("discover")["expired"], 0)
        self.finished(days_ago=2)
        found = self.run_cli("discover")
        self.assertEqual(found["expired"], 1)
        self.assertEqual([Path(s["path"]).stem for s in found["sessions"]], ["fresh"])
        self.assertEqual(found["not_located"], 0)
        self.assertEqual(self.run_cli("discover", "--since", "2020-01-01")["expired"], 0)

    def test_status_shows_backlog(self) -> None:
        self.assertEqual(
            self.run_cli("status")["backlog"], {"remaining": None, "expired": None}
        )
        self.run_cli("begin-run")
        self.run_cli("end-run", "--summary", json.dumps(
            {"sessions": 150, "batches": 5, "remaining": 12, "expired": 3}))
        self.assertEqual(
            self.run_cli("status")["backlog"], {"remaining": 12, "expired": 3}
        )

    def test_project_filter(self) -> None:
        self.claude("kept", self.repo)
        self.assertEqual(len(self.run_cli("discover", "--project", "github.com/acme/app")["sessions"]), 1)
        self.assertEqual(len(self.run_cli("discover", "--project", str(self.repo))["sessions"]), 1)
        self.assertEqual(self.run_cli("discover", "--project", "github.com/acme/none")["sessions"], [])

    def test_symlinked_transcript_folder_still_uses_the_cursor(self) -> None:
        path = self.claude("kept", self.repo)
        real = self.base / "real-claude"
        (self.home / ".claude").rename(real)
        (self.home / ".claude").symlink_to(real, target_is_directory=True)
        listed = self.run_cli("discover")["sessions"][0]["path"]
        self.run_cli("commit-cursor", "--path", listed, "--line", "8")
        self.assertEqual(self.run_cli("discover")["sessions"], [])
        self.assertTrue(path.exists())

    def test_digest_record_qualify_status_flow(self) -> None:
        path = self.claude("kept", self.repo)
        text = self.run_cli(
            "digest", "--client", "claude", "--path", str(path),
            "--from-line", "0", "--to-line", "8",
        )
        self.assertEqual(text["items"][1]["kind"], "error")
        self.assertEqual(text["items"][1]["ts"], "2026-12-01T10:02:00.000Z")
        later = self.claude("later", self.repo)
        common = [
            "record", "--key", "ci-failure-retried-blindly", "--kind", "recovery",
            "--what", "A failing command is retried without reading its error.",
            "--client", "claude", "--line", "2", "--effect", "two wasted runs",
        ]
        first = self.run_cli(*common, "--path", str(path), "--when", "2026-12-01T10:02:00Z")
        self.assertEqual(first["qualifying"], [])
        second = self.run_cli(*common, "--path", str(later), "--when", "2026-12-02T10:02:00Z")
        self.assertEqual(second["qualifying"], ["github.com/acme/app"])
        row = self.run_cli("qualify")["qualifying"][0]
        self.assertEqual(
            (row["key"], row["project"], row["root"], row["in_project"], row["elsewhere"]),
            ("ci-failure-retried-blindly", "github.com/acme/app", str(self.repo), 2, 0),
        )
        self.assertEqual(row["evidence"][0], {"client": "claude", "path": str(path), "line": 2})
        self.assertEqual(self.run_cli("patterns")["patterns"][0]["kind"], "recovery")
        self.run_cli(
            "decline", "--key", "ci-failure-retried-blindly",
            "--project", "github.com/acme/app", "--reason", "rule exists",
        )
        self.assertEqual(self.run_cli("qualify")["qualifying"], [])
        report = self.run_cli("status")["patterns"][0]
        self.assertEqual(report["projects"], {"github.com/acme/app": "declined"})

    def test_record_refuses_paths_that_are_not_transcripts(self) -> None:
        args = [
            "record", "--key", "ci-failure-retried-blindly", "--kind", "recovery",
            "--what", "x", "--client", "claude", "--line", "2", "--effect", "y",
            "--when", "2026-12-01T10:02:00Z",
        ]
        stray = self.base / "stray.jsonl"
        stray.write_text("{}\n")
        self.assertIn("error", self.run_cli(*args, "--path", str(stray), code=2))
        self.assertIn("error", self.run_cli(
            "digest", "--client", "claude", "--path", str(stray),
            "--from-line", "0", "--to-line", "1", code=2))

    def test_folder_session_is_recorded_but_never_qualifies(self) -> None:
        path = self.claude("in-folder", self.folder)
        result = self.run_cli(
            "record", "--key", "ci-failure-retried-blindly", "--kind", "recovery",
            "--what", "x", "--client", "claude", "--line", "2", "--effect", "y",
            "--when", "2026-12-01T10:02:00Z", "--path", str(path), "--serious",
        )
        self.assertTrue(result["added"])
        self.assertEqual(self.run_cli("qualify")["qualifying"], [])

    def test_removed_worktree_keeps_its_first_project(self) -> None:
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.test"]
        subprocess.run([*git, "commit", "--allow-empty", "-qm", "init"], check=True)
        tree = self.base / "tree"
        subprocess.run([*git, "worktree", "add", "-q", str(tree)], check=True, capture_output=True)
        path = self.claude("in-tree", tree)
        first = self.run_cli("discover")["sessions"][0]
        self.assertEqual(first["project_id"], "github.com/acme/app")
        shutil.rmtree(tree)
        again = self.run_cli("discover")
        self.assertEqual(again["not_located"], 0)
        self.assertEqual(again["sessions"][0]["project_id"], "github.com/acme/app")
        self.assertEqual(again["sessions"][0]["path"], str(path))

    def test_codex_subagents_and_layout_drift(self) -> None:
        day = self.home / ".codex" / "sessions" / "2026" / "12" / "01"
        for name, rows in (
            ("rollout-child.jsonl", codex_rows(str(self.repo), TURNS, parent_thread_id="p")),
            ("rollout-forked-child.jsonl", [
                *codex_rows(str(self.repo), [], parent_thread_id="p", forked_from_id="p"),
                *codex_rows(str(self.repo), TURNS),
            ]),
            ("rollout-drift.jsonl", [{"kind": "unknown"}] * 25),
        ):
            target = write_jsonl(day / name, rows)
            os.utime(target, (time.time() - 7200, time.time() - 7200))
        found = self.run_cli("discover")
        self.assertEqual(found["sessions"], [])

    def test_run_lock_and_status(self) -> None:
        self.assertTrue(self.run_cli("begin-run")["started"])
        self.assertFalse(self.run_cli("begin-run")["started"])
        self.run_cli("end-run", "--summary", json.dumps({"sessions": 2, "models": ["mid"]}))
        report = self.run_cli("status")
        self.assertFalse(report["run_in_progress"])
        self.assertEqual(report["last_run"]["sessions"], 2)

    def test_refused_operation_exits_2(self) -> None:
        result = self.run_cli(
            "decline", "--key", "no-such-pattern-here", "--project", "p",
            "--reason", "x", code=2,
        )
        self.assertIn("error", result)


if __name__ == "__main__":
    unittest.main()

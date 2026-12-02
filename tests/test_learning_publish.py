from __future__ import annotations

import hang_guard  # noqa: F401
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from learning_support import SCRIPTS, claude_rows, write_jsonl
import journal

HARVEST = SCRIPTS / "harvest.py"
TURNS = [
    {"user": "ship it"},
    {"call": ("Bash", {"command": "a"})},
    {"result": ("ok", False)},
    {"call": ("Bash", {"command": "b"})},
    {"result": ("ok", False)},
    {"call": ("Bash", {"command": "c"})},
    {"result": ("ok", False)},
    {"user": "no, never push before the tests pass"},
]
FAKE_GH = '''
import json, sys
from pathlib import Path
state = Path(__file__).with_suffix(".json")
data = json.loads(state.read_text()) if state.exists() else {"open": [], "calls": [], "views": {}}
args = sys.argv[1:]
data["calls"].append(args)
if args[:2] == ["pr", "list"]:
    print(json.dumps(data["open"]))
elif args[:2] == ["pr", "create"]:
    url = "https://example.test/acme/app/pull/%d" % (len(data["calls"]))
    data["open"] = [{"number": 1, "url": url}]
    print("Creating draft pull request\\n" + url)
elif args[:2] == ["pr", "view"]:
    print(json.dumps(data["views"][args[2]]))
state.write_text(json.dumps(data))
'''


def git(*args: str, cwd: Path | None = None) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
        cwd=cwd, capture_output=True, text=True, check=True,
    )
    return done.stdout.strip()


KEY = "git-push-before-tests"
OTHER = "ci-failure-retried-blindly"


class PublishTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.home, self.state = base / "home", base / "state"
        origin = base / "origin.git"
        git("init", "-q", "--bare", "-b", "main", str(origin))
        self.repo = base / "app"
        git("clone", "-q", str(origin), str(self.repo))
        git("-C", str(self.repo), "checkout", "-q", "-b", "main")
        (self.repo / "AGENTS.md").write_text("# Rules\n")
        git("-C", str(self.repo), "add", "-A")
        git("-C", str(self.repo), "commit", "-qm", "init")
        git("-C", str(self.repo), "push", "-q", "-u", "origin", "main")
        git("--git-dir", str(origin), "symbolic-ref", "HEAD", "refs/heads/main")
        git("-C", str(self.repo), "config", "user.name", "t")
        git("-C", str(self.repo), "config", "user.email", "t@example.test")
        self.origin = origin
        self.gh = base / "fake_gh.py"
        self.gh.write_text(FAKE_GH)
        wrapper = base / "gh"
        wrapper.write_text(f"#!/bin/sh\nexec {sys.executable} {self.gh} \"$@\"\n")
        wrapper.chmod(0o755)
        self.wrapper = wrapper
        self.path = write_jsonl(
            self.home / ".claude" / "projects" / "x" / "one.jsonl",
            claude_rows(str(self.repo), TURNS, session_id="one"),
        )
        os.utime(self.path, (time.time() - 7200, time.time() - 7200))
        self.record(KEY)
        self.project = self.cli("qualify")["qualifying"][0]["project"]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def record(self, key: str) -> None:
        self.cli(
            "record", "--key", key, "--kind", "correction",
            "--what", "Work is pushed before the tests ran.", "--client", "claude",
            "--path", str(self.path), "--line", "7", "--when", "2026-12-01T10:07:00Z",
            "--effect", "user stopped the push", "--serious",
        )

    def cli(self, *args: str, code: int = 0) -> dict:
        env = {**os.environ, "LEARNING_HOME": str(self.home),
               "LEARNING_STATE_DIR": str(self.state), "LEARNING_GH": str(self.wrapper)}
        done = subprocess.run(
            [sys.executable, str(HARVEST), *args],
            capture_output=True, text=True, check=False, env=env,
        )
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def fake(self) -> dict:
        return json.loads(self.gh.with_suffix(".json").read_text())

    def prepare_fix(self, key: str = KEY, text: str = "- Run the tests before pushing.\n") -> Path:
        prepared = self.cli("prepare-fix", "--project", self.project, "--key", key)
        tree = Path(prepared["worktree"])
        self.assertTrue(tree.is_relative_to(self.state / "worktrees"))
        self.assertEqual(prepared["base"], "main")
        with (tree / "AGENTS.md").open("a") as handle:
            handle.write(text)
        Path(prepared["body_file"]).write_text(f"Fix for {key}")
        self.cli("commit-fix", "--project", self.project, "--key", key,
                 "--message", "require tests before push")
        return tree

    def status_of(self, key: str = KEY) -> str:
        patterns = {p["key"]: p for p in self.cli("status")["patterns"]}
        return patterns[key]["projects"][self.project]

    def test_harvest_prepares_locally_and_publishes_nothing(self) -> None:
        tree = self.prepare_fix()
        self.assertEqual(self.status_of(), "ready")
        self.assertEqual(self.cli("qualify")["qualifying"], [])
        self.assertFalse(self.gh.with_suffix(".json").exists())
        self.assertEqual(git("--git-dir", str(self.origin), "branch", "--list", "learning/*"), "")
        self.assertEqual(git("-C", str(self.repo), "branch", "--list", "learning/*"), "")
        item = self.cli("pending")["pending"][0]
        self.assertEqual((item["key"], item["project"]), (KEY, self.project))
        self.assertEqual(item["title"], f"{KEY}: require tests before push")
        self.assertIn("+- Run the tests before pushing.", item["diff"])
        self.assertEqual((item["in_project"], item["elsewhere"]), (1, 0))
        self.assertEqual(item["description"], f"Fix for {KEY}")
        self.assertTrue(tree.is_dir())

    def test_yes_opens_one_draft_pull_request(self) -> None:
        tree = self.prepare_fix()
        result = self.cli("answer", "--project", self.project, "--key", KEY, "--decision", "yes")
        self.assertTrue(result["url"].startswith("https://example.test/acme/app/pull/"))
        self.assertEqual(self.status_of(), "proposed")
        self.assertFalse(tree.exists())
        subject = git("--git-dir", str(self.origin), "log", "-1", "--format=%s", f"learning/{KEY}")
        self.assertEqual(subject, f"{KEY}: require tests before push")
        create = [c for c in self.fake()["calls"] if c[:2] == ["pr", "create"]][0]
        self.assertIn("--draft", create)
        self.assertEqual(create[create.index("--head") + 1], f"learning/{KEY}")
        self.assertEqual(self.cli("pending")["pending"], [])
        self.assertIn("error", self.cli("answer", "--project", self.project, "--key", KEY,
                                        "--decision", "yes", code=2))

    def test_no_declines_and_leaves_nothing_behind(self) -> None:
        tree = self.prepare_fix()
        self.cli("answer", "--project", self.project, "--key", KEY, "--decision", "no")
        self.assertEqual(self.status_of(), "declined")
        self.assertFalse(tree.exists())
        self.assertFalse(self.gh.with_suffix(".json").exists())
        self.assertEqual(self.cli("qualify")["qualifying"], [])

    def test_mute_declines_every_waiting_fix_of_the_project(self) -> None:
        self.record(OTHER)
        self.prepare_fix()
        self.prepare_fix(OTHER, "- Read the error before retrying.\n")
        result = self.cli("answer", "--project", self.project, "--key", KEY, "--decision", "mute")
        self.assertEqual(sorted(result["declined"]), sorted([KEY, OTHER]))
        self.assertEqual(self.cli("status")["muted"], [self.project])
        self.assertEqual(self.cli("pending")["pending"], [])
        self.assertIn("error", self.cli("prepare-fix", "--project", self.project,
                                        "--key", KEY, code=2))
        self.cli("unmute", "--project", self.project)
        self.assertEqual(self.cli("status")["muted"], [])

    def test_republish_after_remote_branch_was_deleted(self) -> None:
        self.prepare_fix()
        self.cli("answer", "--project", self.project, "--key", KEY, "--decision", "yes")
        git("--git-dir", str(self.origin), "branch", "-D", f"learning/{KEY}")
        self.cli("decline", "--project", self.project, "--key", KEY, "--reason", "reset")
        self.gh.with_suffix(".json").unlink()
        late = write_jsonl(
            self.home / ".claude" / "projects" / "x" / "two.jsonl",
            claude_rows(str(self.repo), TURNS, session_id="two"),
        )
        self.cli(
            "record", "--key", KEY, "--kind", "correction", "--client", "claude",
            "--path", str(late), "--line", "7", "--when", "2099-01-01T00:00:00Z",
            "--effect", "again", "--serious",
        )
        self.prepare_fix()
        result = self.cli("answer", "--project", self.project, "--key", KEY, "--decision", "yes")
        self.assertIn("url", result)

    def test_commit_refusals(self) -> None:
        prepared = self.cli("prepare-fix", "--project", self.project, "--key", KEY)
        args = ["commit-fix", "--project", self.project, "--key", KEY, "--message", "x"]
        self.assertIn("description", self.cli(*args, code=2)["error"])
        Path(prepared["body_file"]).write_text("body")
        self.assertIn("nothing to commit", self.cli(*args, code=2)["error"])
        self.assertIn("error", self.cli("commit-fix", "--project", self.project,
                                        "--key", "Bad", "--message", "x", code=2))
        self.cli("discard-fix", "--project", self.project, "--key", KEY)
        self.assertFalse(Path(prepared["worktree"]).exists())
        self.assertEqual(self.status_of(), "open")

    def test_prepare_refuses_unknown_and_non_qualifying(self) -> None:
        self.assertIn("error", self.cli("prepare-fix", "--project", "github.com/else/where",
                                        "--key", KEY, code=2))
        self.cli("decline", "--project", self.project, "--key", KEY, "--reason", "x")
        self.assertIn("error", self.cli("prepare-fix", "--project", self.project,
                                        "--key", KEY, code=2))

    def test_lost_worktree_returns_the_fix_to_open(self) -> None:
        tree = self.prepare_fix()
        git("-C", str(self.repo), "worktree", "remove", "--force", str(tree))
        self.assertEqual(self.cli("pending")["pending"], [])
        self.assertEqual(self.status_of(), "open")

    def propose(self) -> str:
        self.prepare_fix()
        return self.cli("answer", "--project", self.project, "--key", KEY,
                        "--decision", "yes")["url"]

    def set_view(self, url: str, view: dict) -> None:
        data = self.fake()
        data["views"] = {url: view}
        self.gh.with_suffix(".json").write_text(json.dumps(data))

    def test_reconcile_merged(self) -> None:
        url = self.propose()
        self.set_view(url, {"state": "OPEN", "mergedAt": None, "closedAt": None})
        self.assertEqual(self.cli("reconcile")["changes"], [])
        self.set_view(url, {"state": "MERGED", "mergedAt": "2026-12-03T09:00:00Z",
                            "closedAt": "2026-12-03T09:00:00Z"})
        self.assertEqual(self.cli("reconcile")["changes"][0]["status"], "resolved")
        self.assertEqual(self.status_of(), "resolved")

    def test_reconcile_closed_is_declined_and_bad_rows_do_not_block(self) -> None:
        url = self.propose()
        self.record(OTHER)
        journal.set_status(self.state, OTHER, self.project, "proposed", "--not-a-link")
        self.set_view(url, {"state": "CLOSED", "mergedAt": None,
                            "closedAt": "2026-12-03T09:00:00Z"})
        result = self.cli("reconcile")
        self.assertEqual([c["status"] for c in result["changes"]], ["declined"])
        self.assertEqual([f["key"] for f in result["failures"]], [OTHER])


if __name__ == "__main__":
    unittest.main()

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
    url = "https://example.test/pull/%d" % (len(data["calls"]))
    data["open"] = [{"number": 1, "url": url}]
    print("Creating draft pull request\\n" + url)
elif args[:2] == ["pr", "edit"]:
    pass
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
        (self.repo / ".agents" / "skills" / "learning").mkdir(parents=True)
        (self.repo / ".agents" / "skills" / "learning" / "x").write_text("x")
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
        path = write_jsonl(
            self.home / ".claude" / "projects" / "x" / "one.jsonl",
            claude_rows(str(self.repo), TURNS, session_id="one"),
        )
        os.utime(path, (time.time() - 7200, time.time() - 7200))
        self.cli(
            "record", "--key", "git-push-before-tests", "--kind", "correction",
            "--what", "Work is pushed before the tests ran.", "--client", "claude",
            "--path", str(path), "--line", "7", "--when", "2026-12-01T10:07:00Z",
            "--effect", "user stopped the push", "--serious",
        )
        self.project = self.cli("qualify")["qualifying"][0]["project"]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def cli(self, *args: str, code: int = 0) -> dict:
        done = subprocess.run(
            [sys.executable, str(HARVEST), "--home", str(self.home),
             "--state-dir", str(self.state), "--gh", str(self.wrapper), *args],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def fake(self) -> dict:
        return json.loads(self.gh.with_suffix(".json").read_text())

    def test_full_cycle_opens_then_updates_one_draft(self) -> None:
        prepared = self.cli("prepare-worktree", "--project", self.project)
        tree = Path(prepared["worktree"])
        self.assertEqual((prepared["base"], prepared["open_pull_request"]), ("main", None))
        self.assertTrue(tree.is_relative_to(self.state / "worktrees"))
        (tree / "AGENTS.md").write_text("# Rules\n\n- Run the tests before pushing.\n")
        self.cli("commit-fix", "--project", self.project, "--key",
                 "git-push-before-tests", "--message", "require tests before push")
        self.assertIn("error", self.cli("publish", "--project", self.project,
                                         "--title", "learning", code=2))
        Path(prepared["body_file"]).write_text("body")
        url = self.cli("publish", "--project", self.project, "--title", "learning")["url"]
        self.assertTrue(url.startswith("https://example.test/pull/"))
        self.assertFalse(tree.exists())
        heads = git("--git-dir", str(self.origin), "log", "--format=%s", "learning/harvest")
        self.assertIn("git-push-before-tests: require tests before push", heads)
        create = [c for c in self.fake()["calls"] if c[:2] == ["pr", "create"]][0]
        self.assertIn("--draft", create)

        again = self.cli("prepare-worktree", "--project", self.project)
        self.assertEqual(again["open_pull_request"], url)
        tree = Path(again["worktree"])
        self.assertIn("Run the tests", (tree / "AGENTS.md").read_text())
        (tree / "README.md").write_text("more\n")
        self.cli("commit-fix", "--project", self.project, "--key",
                 "git-push-before-tests", "--message", "second fix")
        Path(again["body_file"]).write_text("body 2")
        self.assertEqual(self.cli("publish", "--project", self.project,
                                  "--title", "learning")["url"], url)
        calls = self.fake()["calls"]
        self.assertEqual(sum(1 for c in calls if c[:2] == ["pr", "create"]), 1)
        self.assertEqual(sum(1 for c in calls if c[:2] == ["pr", "edit"]), 1)

    def test_commit_refuses_empty_change_and_bad_key(self) -> None:
        self.cli("prepare-worktree", "--project", self.project)
        self.assertIn("error", self.cli("commit-fix", "--project", self.project,
                                        "--key", "git-push-before-tests",
                                        "--message", "x", code=2))
        self.assertIn("error", self.cli("commit-fix", "--project", self.project,
                                        "--key", "Bad", "--message", "x", code=2))
        self.cli("discard-worktree", "--project", self.project)
        self.assertEqual(list((self.state / "worktrees").iterdir()), [])

    def test_unknown_or_opted_out_project_is_refused(self) -> None:
        self.assertIn("error", self.cli("prepare-worktree", "--project",
                                        "github.com/else/where", code=2))
        (self.repo / ".agents" / "skills" / "learning" / "x").unlink()
        (self.repo / ".agents" / "skills" / "learning").rmdir()
        self.assertIn("error", self.cli("prepare-worktree", "--project",
                                        self.project, code=2))

    def test_reconcile_sets_status_from_pull_request(self) -> None:
        self.cli("set-status", "--key", "git-push-before-tests", "--project",
                 self.project, "--status", "proposed", "--link",
                 "https://example.test/pull/1")
        self.gh.with_suffix(".json").write_text(json.dumps({
            "open": [], "calls": [],
            "views": {"https://example.test/pull/1": {
                "state": "MERGED", "mergedAt": "2026-12-03T09:00:00Z", "closedAt": None,
                "commits": [{"messageHeadline": "git-push-before-tests: require tests"}],
            }},
        }))
        result = self.cli("reconcile")
        self.assertEqual(result["changes"][0]["status"], "resolved")
        report = self.cli("status")["patterns"][0]
        self.assertEqual(report["projects"][self.project], "resolved")

    def test_reconcile_declines_merge_without_the_fix(self) -> None:
        self.cli("set-status", "--key", "git-push-before-tests", "--project",
                 self.project, "--status", "proposed", "--link",
                 "https://example.test/pull/1")
        self.gh.with_suffix(".json").write_text(json.dumps({
            "open": [], "calls": [],
            "views": {"https://example.test/pull/1": {
                "state": "MERGED", "mergedAt": "2026-12-03T09:00:00Z", "closedAt": None,
                "commits": [{"messageHeadline": "other-pattern-key-here: x"}],
            }},
        }))
        self.assertEqual(self.cli("reconcile")["changes"][0]["status"], "declined")


if __name__ == "__main__":
    unittest.main()

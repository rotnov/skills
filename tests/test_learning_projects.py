from __future__ import annotations

import hang_guard  # noqa: F401
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from learning_support import git_repo
import projects


class ProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_normalize_remote(self) -> None:
        for url in (
            "git@github.com:Acme/App.git",
            "https://github.com/acme/app.git",
            "ssh://git@github.com/acme/app",
            "https://user@github.com/acme/app/",
        ):
            self.assertEqual(projects.normalize_remote(url), "github.com/acme/app", url)

    def test_not_a_repository(self) -> None:
        self.assertIsNone(projects.resolve(str(self.base / "nowhere")))

    def test_resolves_by_origin_and_two_clones_match(self) -> None:
        one = git_repo(self.base / "one", "git@github.com:acme/app.git")
        two = git_repo(self.base / "two", "https://github.com/acme/app")
        first = projects.resolve(str(one / "missing" / "deeper"))
        second = projects.resolve(str(two))
        self.assertEqual(first.project_id, "github.com/acme/app")
        self.assertEqual(second.project_id, "github.com/acme/app")
        self.assertEqual(first.root, str(one))
        self.assertFalse(first.opted_in)

    def test_no_origin_falls_back_to_path(self) -> None:
        repo = git_repo(self.base / "solo")
        self.assertEqual(projects.resolve(str(repo)).project_id, str(repo))

    def test_three_opt_in_markers(self) -> None:
        agents = git_repo(self.base / "a")
        (agents / ".agents" / "skills" / "learning").mkdir(parents=True)
        claude = git_repo(self.base / "c")
        (claude / ".claude" / "skills" / "learning").mkdir(parents=True)
        locked = git_repo(self.base / "l")
        (locked / "skills-lock.json").write_text(
            json.dumps({"version": 1, "skills": {"learning": {"source": "x"}}})
        )
        other = git_repo(self.base / "o")
        (other / "skills-lock.json").write_text(
            json.dumps({"version": 1, "skills": {"pr-retro": {}}})
        )
        self.assertTrue(projects.resolve(str(agents)).opted_in)
        self.assertTrue(projects.resolve(str(claude)).opted_in)
        self.assertTrue(projects.resolve(str(locked)).opted_in)
        self.assertFalse(projects.resolve(str(other)).opted_in)

    def test_worktree_inherits_main_checkout(self) -> None:
        main = git_repo(self.base / "main", "git@github.com:acme/app.git")
        (main / ".agents" / "skills" / "learning").mkdir(parents=True)
        run = lambda *args: subprocess.run(
            ["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
            check=True, capture_output=True,
        )
        run("commit", "--allow-empty", "-m", "init")
        tree = self.base / "tree"
        run("worktree", "add", "-q", str(tree))
        project = projects.resolve(str(tree))
        self.assertEqual(project.root, str(main))
        self.assertTrue(project.opted_in)
        self.assertEqual(project.project_id, "github.com/acme/app")


if __name__ == "__main__":
    unittest.main()

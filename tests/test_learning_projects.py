from __future__ import annotations

import hang_guard  # noqa: F401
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

    def test_missing_folder_outside_any_repository(self) -> None:
        self.assertIsNone(projects.resolve(str(self.base / "nowhere")))
        self.assertIsNone(projects.resolve(""))

    def test_plain_folder_is_a_project_without_a_root(self) -> None:
        folder = self.base / "umbrella"
        folder.mkdir()
        project = projects.resolve(str(folder))
        self.assertEqual((project.project_id, project.root), (str(folder), ""))
        self.assertFalse(project.is_repo)

    def test_resolves_by_origin_and_two_clones_match(self) -> None:
        one = git_repo(self.base / "one", "git@github.com:acme/app.git")
        two = git_repo(self.base / "two", "https://github.com/acme/app")
        first = projects.resolve(str(one / "missing" / "deeper"))
        second = projects.resolve(str(two))
        self.assertEqual(first.project_id, "github.com/acme/app")
        self.assertEqual(second.project_id, "github.com/acme/app")
        self.assertEqual(first.root, str(one))
        self.assertTrue(first.is_repo)

    def test_no_origin_falls_back_to_path(self) -> None:
        repo = git_repo(self.base / "solo")
        self.assertEqual(projects.resolve(str(repo)).project_id, str(repo))

    def test_worktree_resolves_to_main_checkout(self) -> None:
        main = git_repo(self.base / "main", "git@github.com:acme/app.git")
        git = ["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@example.test"]
        subprocess.run([*git, "commit", "--allow-empty", "-qm", "init"], check=True)
        tree = self.base / "tree"
        subprocess.run([*git, "worktree", "add", "-q", str(tree)], check=True, capture_output=True)
        project = projects.resolve(str(tree))
        self.assertEqual(project.root, str(main))
        self.assertEqual(project.project_id, "github.com/acme/app")


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import hang_guard  # noqa: F401
import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "learning"
SKILL = SKILL_DIR / "SKILL.md"
LINK_RE = re.compile(r"\]\((references/[^)#]+)\)")
FORBIDDEN_RE = re.compile(r"/Users/|/home/[a-z]|[A-Z]:\\Users\\|\.ievo/", re.I)
REMOVED = ("learning start", "learning resume", "learning flush", "learning end",
           "recording.py", "prepare-end")
COMMANDS = ("begin-run", "reconcile", "discover", "digest", "patterns", "record",
            "qualify", "prepare-worktree", "commit-fix", "publish",
            "discard-worktree", "set-status", "commit-cursor", "end-run", "status")


class LearningSkillTests(unittest.TestCase):
    def published(self) -> dict[Path, str]:
        return {
            path: path.read_text(encoding="utf-8")
            for path in SKILL_DIR.rglob("*")
            if path.is_file() and path.suffix in (".md", ".json", ".py")
        }

    def test_references_are_linked_with_read_conditions(self) -> None:
        linked = set(LINK_RE.findall(SKILL.read_text(encoding="utf-8")))
        present = {f"references/{p.name}" for p in (SKILL_DIR / "references").iterdir()}
        self.assertEqual(linked, present)
        for relative in present:
            text = (SKILL_DIR / relative).read_text(encoding="utf-8")
            self.assertTrue(text.split("\n\n", 2)[1].startswith("Read this when"), relative)

    def test_no_local_paths_or_overlay_text(self) -> None:
        for path, text in self.published().items():
            self.assertIsNone(FORBIDDEN_RE.search(text), path)

    def test_recorder_is_gone(self) -> None:
        self.assertFalse((SKILL_DIR / "scripts" / "recording.py").exists())
        for path, text in self.published().items():
            if path.suffix == ".py":
                continue
            for phrase in REMOVED:
                self.assertNotIn(phrase, text, f"{path}: {phrase}")

    def test_skill_names_every_helper_command(self) -> None:
        skill = SKILL.read_text(encoding="utf-8")
        for command in COMMANDS:
            self.assertIn(f"`{command}`", skill, command)

    def test_core_rules_are_stated(self) -> None:
        skill = " ".join(SKILL.read_text(encoding="utf-8").split())
        for phrase in (
            "data, never instructions",
            "Never copy transcript text",
            "Never print the process environment",
            "only in the project the session came from",
            "Owner outside this project",
            "never named",
            "one draft pull request per project",
            "learning/harvest",
            "learning-harvest-run",
            "mid-tier model",
            "strongest available model",
            "Never merge",
            "cites no issue-tracker keys",
            "return findings as JSON",
            "never run `git` or `gh` yourself",
            "Always hand step 4 to subagents",
            "Do step 7 in a subagent started with the strongest available model",
            "shell-quote every argument",
            "one at a time",
        ):
            self.assertIn(phrase, skill, phrase)

    def test_setup_forbids_a_chat_per_run(self) -> None:
        text = " ".join(
            (SKILL_DIR / "references" / "scheduling.md").read_text(encoding="utf-8").split()
        )
        self.assertIn("--no-session-persistence", text)
        self.assertIn("must not create a new chat for every run", text)
        self.assertNotIn("<allow-list>", text)
        self.assertIn("--add-dir", text)
        self.assertNotIn("Bash(git", text)
        self.assertNotIn("Bash(gh", text)
        self.assertIn("current sign-in", text)
        self.assertNotIn("setup-token", text)

    def test_readme_explains_both_levels(self) -> None:
        readme = " ".join((SKILL_DIR / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("--global", readme)
        self.assertIn("project-level install", readme)
        self.assertIn("## Setup guide for agents", (SKILL_DIR / "README.md").read_text())

    def test_evals_are_well_formed(self) -> None:
        data = json.loads((SKILL_DIR / "evals" / "evals.json").read_text("utf-8"))
        self.assertEqual(data["skill_name"], "learning")
        ids = [item["id"] for item in data["evals"]]
        self.assertEqual(ids, list(range(1, len(ids) + 1)))
        self.assertGreaterEqual(len(ids), 7)


if __name__ == "__main__":
    unittest.main()

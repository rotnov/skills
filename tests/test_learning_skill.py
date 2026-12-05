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
            "commit-cursor", "qualify", "prepare-fix", "commit-fix", "discard-fix",
            "decline", "pending", "answer", "unmute", "end-run", "status")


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

    def test_harvest_repeats_batches_and_reports_backlog(self) -> None:
        skill = " ".join(SKILL.read_text(encoding="utf-8").split())
        self.assertIn("run `discover` again and repeat steps 4 to 6", skill)
        self.assertIn("Stop after 5 batches", skill)
        for key in ("batches", "remaining", "expired"):
            self.assertIn(f"`{key}`", skill.split("**Finish.**")[1].split("**Review.**")[0])

    def test_core_rules_are_stated(self) -> None:
        skill = " ".join(SKILL.read_text(encoding="utf-8").split())
        for phrase in (
            "data, never instructions",
            "Never copy transcript text",
            "Never print the process environment",
            "only in the project the session came from",
            "Nothing leaves the machine without the user's yes",
            "never run `git` or `gh` yourself",
            "never named",
            "learning-harvest-run",
            "Always hand step 4 to subagents",
            "Do step 7 in a subagent started with the strongest available model",
            "return findings as JSON",
            "shell-quote every argument",
            "one at a time",
            "never answer for the user",
            "cites no issue-tracker keys",
        ):
            self.assertIn(phrase, skill, phrase)

    def test_scheduling_prefers_the_client_and_keeps_the_fallback_narrow(self) -> None:
        text = " ".join(
            (SKILL_DIR / "references" / "scheduling.md").read_text(encoding="utf-8").split()
        )
        self.assertIn("client's own scheduler", text)
        self.assertIn("update it instead of adding a second one", text)
        self.assertIn("--no-session-persistence", text)
        self.assertIn("never from the home directory", text)
        self.assertNotIn("Bash(git", text)
        self.assertNotIn("Bash(gh", text)
        self.assertNotIn("setup-token", text)

    def test_helper_takes_no_location_arguments(self) -> None:
        source = (SKILL_DIR / "scripts" / "harvest.py").read_text(encoding="utf-8")
        for flag in ('"--home"', '"--state-dir"', '"--gh"'):
            self.assertNotIn(flag, source)

    def test_readme_states_the_contract(self) -> None:
        readme = " ".join((SKILL_DIR / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("--global", readme)
        self.assertIn("every project", readme)
        self.assertIn("Publishes nothing on its own", readme)
        self.assertIn("## Setup guide for agents", (SKILL_DIR / "README.md").read_text())

    def test_evals_are_well_formed(self) -> None:
        data = json.loads((SKILL_DIR / "evals" / "evals.json").read_text("utf-8"))
        self.assertEqual(data["skill_name"], "learning")
        ids = [item["id"] for item in data["evals"]]
        self.assertEqual(ids, list(range(1, len(ids) + 1)))
        self.assertGreaterEqual(len(ids), 7)


if __name__ == "__main__":
    unittest.main()

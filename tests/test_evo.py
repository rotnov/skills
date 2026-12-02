from __future__ import annotations

import hang_guard  # noqa: F401
import json
import re
import unittest
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "evo"
SKILL = SKILL_DIR / "SKILL.md"
LINK_RE = re.compile(r"\]\((references/[^)#]+)\)")
# The skill was generalised from a private project; keep it portable.
FORBIDDEN_RE = re.compile(
    r"/Users/|/home/[a-z]|[A-Z]:\\Users\\|\bJira\b|meddylib|/deep-review|/create-pr",
    re.I,
)


class EvoSkillTests(unittest.TestCase):
    def test_references_are_linked_with_read_conditions(self) -> None:
        skill = SKILL.read_text(encoding="utf-8")
        linked = set(LINK_RE.findall(skill))
        present = {
            f"references/{path.name}" for path in (SKILL_DIR / "references").iterdir()
        }
        self.assertEqual(linked, present)
        for relative in present:
            text = (SKILL_DIR / relative).read_text(encoding="utf-8")
            first_paragraph = text.split("\n\n", 2)[1]
            self.assertTrue(first_paragraph.startswith("Read this when"), relative)

    def test_published_files_are_portable(self) -> None:
        for path in SKILL_DIR.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                self.assertIsNone(FORBIDDEN_RE.search(text), path)

    def test_core_rules_are_stated(self) -> None:
        skill = " ".join(SKILL.read_text(encoding="utf-8").split())
        for phrase in (
            "earliest point where a different enforceable decision",
            "only when confidence is medium or high",
            "User-discipline findings are informational",
            "Choose exactly one outcome",
            "must preserve every existing prohibition",
            "Get explicit approval for the diff",
            "Approval of the lesson alone does not authorize",
            "grants no independent authority",
        ):
            self.assertIn(phrase, skill)

    def test_upstream_attribution_is_kept(self) -> None:
        text = (SKILL_DIR / "references" / "root-cause-tracing.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("obra/superpowers", text)
        self.assertIn("MIT License", text)
        self.assertRegex(text, r"commit `[0-9a-f]{40}`")

    def test_evals_are_well_formed(self) -> None:
        data = json.loads((SKILL_DIR / "evals" / "evals.json").read_text("utf-8"))
        self.assertEqual(data["skill_name"], "evo")
        ids = [item["id"] for item in data["evals"]]
        self.assertEqual(ids, list(range(1, len(ids) + 1)))
        for item in data["evals"]:
            self.assertTrue(item["prompt"] and item["expected_output"])


if __name__ == "__main__":
    unittest.main()

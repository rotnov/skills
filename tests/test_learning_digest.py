from __future__ import annotations

import hang_guard  # noqa: F401
import tempfile
import unittest
from pathlib import Path

from learning_support import claude_rows, write_jsonl
import digest
import transcripts


class DigestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def session(self, turns):
        path = write_jsonl(self.home / "s.jsonl", claude_rows("/work/app", turns))
        return transcripts.parse("claude", path)

    def test_keeps_user_errors_retries_and_closing(self) -> None:
        turns = [
            {"user": "deploy it"},
            {"call": ("Bash", {"command": "deploy"})},
            {"result": ("permission denied", True)},
            {"call": ("Bash", {"command": "deploy"})},
            {"result": ("permission denied", True)},
            {"call": ("Bash", {"command": "deploy"})},
            {"result": ("done", False)},
            {"say": "Deployed."},
        ]
        result = digest.build(self.session(turns), 0, 8)
        kinds = [(item["kind"], item["line"]) for item in result["items"]]
        self.assertEqual(
            kinds,
            [("user", 0), ("error", 2), ("error", 4), ("retry", 5), ("closing", 7)],
        )
        self.assertIn("Bash: permission denied", result["items"][1]["text"])
        self.assertEqual(result["items"][1]["ts"], "2026-12-01T10:02:00.000Z")
        self.assertEqual(
            result["chars"], sum(len(item["text"]) for item in result["items"])
        )

    def test_respects_line_window(self) -> None:
        turns = [{"user": "one"}, {"user": "two"}, {"user": "three"}]
        result = digest.build(self.session(turns), 1, 2)
        self.assertEqual([item["text"] for item in result["items"]], ["two"])

    def test_successful_output_and_bodies_are_dropped(self) -> None:
        turns = [
            {"user": "read it"},
            {"call": ("Read", {"file_path": "a.py"})},
            {"result": ("x" * 5000, False)},
        ]
        result = digest.build(self.session(turns), 0, 3)
        self.assertEqual([item["kind"] for item in result["items"]], ["user"])

    def test_masks_credentials(self) -> None:
        samples = [
            "token ghp_abcdefghijklmnopqrstuvwxyz0123456789",
            "key sk-abcdefghijklmnopqrstuvwxyz012345",
            "AKIAABCDEFGHIJKLMNOP",
            "Authorization: Bearer abcdefghijklmnopqrstuvwxyz",
            "password = hunter2secret",
            "xoxb-123456789012-abcdefghijkl",
            "export MY_API_KEY=abc123def456",
            "AWS_SECRET_ACCESS_KEY=abcdEFGH1234",
            "DB_PASSWORD=hunter2",
            '{"password": "hunter2"}',
            "postgres://admin:hunter2@db.internal/app",
            "deploy --token abc123def456",
        ]
        for sample in samples:
            masked = digest.mask(sample)
            self.assertIn("[masked]", masked, sample)
            self.assertNotIn("hunter2", masked, sample)
            self.assertNotIn("abc123def456", masked, sample)
        self.assertEqual(digest.mask("nothing secret here"), "nothing secret here")

    def test_bounded_by_max_chars(self) -> None:
        turns = [{"user": "u" * 900}]
        for _ in range(40):
            turns += [{"call": ("Bash", {"command": "x"})}, {"result": ("e" * 900, True)}]
        result = digest.build(self.session(turns), 0, len(turns), max_chars=2000)
        self.assertLessEqual(result["chars"], 2000)
        self.assertEqual(result["items"][0]["kind"], "user")


if __name__ == "__main__":
    unittest.main()

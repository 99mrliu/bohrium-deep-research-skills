#!/usr/bin/env python3
"""Submission-resource policy regressions.

These tests intentionally fail on the inherited bundle because it ships .tsv
and .jsonl resources. They are the failure-first reproduction for the platform
precheck rejection.
"""

from pathlib import Path
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_SUFFIXES = {".tsv", ".jsonl", ".log", ".xml"}
ALLOWED_SUFFIXES = {".md", ".json", ".py", ".txt", ".csv"}


class ResourcePolicyTests(unittest.TestCase):
    def test_no_unsupported_resource_extensions(self):
        offenders = sorted(
            str(path.relative_to(SKILL_ROOT))
            for path in SKILL_ROOT.rglob("*")
            if path.is_file() and path.suffix.casefold() in FORBIDDEN_SUFFIXES
        )
        self.assertEqual([], offenders)

    def test_only_utf8_text_resources(self):
        binary = []
        for path in SKILL_ROOT.rglob("*"):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts:
                continue
            data = path.read_bytes()
            if b"\x00" in data:
                binary.append(str(path.relative_to(SKILL_ROOT)))
                continue
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                binary.append(str(path.relative_to(SKILL_ROOT)))
        self.assertEqual([], binary)

    def test_submission_limits(self):
        files = [path for path in SKILL_ROOT.rglob("*") if path.is_file()]
        self.assertLessEqual(len(files), 50)
        self.assertLessEqual(sum(path.stat().st_size for path in files), 2_000_000)
        self.assertFalse(any(path.is_symlink() for path in SKILL_ROOT.rglob("*")))
        self.assertTrue(all(path.stat().st_size <= 500_000 for path in files))
        self.assertTrue(all(path.suffix.casefold() in ALLOWED_SUFFIXES for path in files))


if __name__ == "__main__":
    unittest.main()

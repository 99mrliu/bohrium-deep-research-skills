#!/usr/bin/env python3
"""Wholly synthetic accuracy regressions for naming, deduplication, relations, and queries."""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys


def load_module(script: Path):
    spec = importlib.util.spec_from_file_location("adjudicator_accuracy_under_test", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_cli(script: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *arguments], capture_output=True, text=True, check=False)


class AccuracyFixture:
    def __init__(self, script: Path, root: Path):
        self.script = script
        self.root = root
        self.input = root / "input"
        self.work = root / "work"
        self.output = root / "output"
        library = self.input / "library"
        library.mkdir(parents=True)
        write_json(self.input / "case.json", {"case_id": "synthetic-accuracy", "output_contract": {}})
        (self.input / "task.md").write_text("Wholly synthetic accuracy regression fixture.\n", encoding="utf-8")
        (library / "a.txt").write_text("Synthetic Alpha\nDOI: 10.5555/Example\nYear: 2026\n", encoding="utf-8")
        (library / "b.txt").write_text("Synthetic Beta\nDOI: https://doi.org/10.5555/example\nYear: 2026\n", encoding="utf-8")
        (library / "c.txt").write_text("Synthetic Gamma\nDOI: 10.5555/Example2\nYear: 2025\n", encoding="utf-8")
        (library / "admin.txt").write_text(
            "Admin: a.txt is the preprint of b.txt.\n"
            "Admin: b.txt is the published version of a.txt.\n"
            "Admin: b.txt is the preprint of a.txt.\n"
            "Bad note: a.txt and b.txt are discussed together.\n"
            "Bad note: a.txt is a preprint.\n"
            "Admin: a.txt and b.txt are preprints.\n"
            "Admin: a.txt and b.txt were published in 2026.\n",
            encoding="utf-8",
        )
        inspected = run_cli(
            script, "inspect", "--input", str(self.input), "--work", str(self.work), "--output", str(self.output)
        )
        assert inspected.returncode == 0, inspected.stderr
        self.counter = 0

    def base_decisions(self):
        return {"output": {}, "evidence": [], "observations": [], "relations": [], "contradictions": [], "operations": []}

    def validate(self, decisions):
        self.counter += 1
        decisions_path = self.root / f"decisions-{self.counter}.json"
        report_path = self.root / f"validation-{self.counter}.json"
        write_json(decisions_path, decisions)
        completed = run_cli(
            self.script,
            "validate", "--input", str(self.input), "--work", str(self.work),
            "--decisions", str(decisions_path), "--report", str(report_path),
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        return completed.returncode, report


def observation(document, value, source, quote, field="doi"):
    return {
        "document_path": document, "field": field, "value": value,
        "status": "observed_content", "source_path": source, "locator": "document", "quote": quote,
    }


def admin_relation(source, target, kind, quote):
    return {
        "source_path": source, "target_path": target, "relation": kind,
        "status": "administrative_assertion",
        "evidence": [{"source_path": "library/admin.txt", "locator": "document", "quote": quote}],
    }


def test_query_false_positives(module) -> None:
    case = {"queries": [{"id": "q1", "question": "Synthetic query"}]}
    assert module.unanswered_queries(case, {"documents": [{"id": "q1", "value": "document metadata"}]}) == ["q1"]
    assert module.unanswered_queries(case, {"metadata": {"q1": "identifier mapping"}}) == ["q1"]
    assert module.unanswered_queries(case, {"payload": {"answers": [{"query_id": "q1", "value": "real answer"}]}}) == []
    assert module.unanswered_queries(case, {"payload": {"answers": [{"query_id": "q1", "results": []}]}}) == []


def test_metadata_normalization(fixture: AccuracyFixture) -> None:
    decisions = fixture.base_decisions()
    decisions["observations"] = [
        observation("library/a.txt", "10.5555/Example", "library/a.txt", "DOI: 10.5555/Example"),
        observation("library/a.txt", "https://doi.org/10.5555/example", "library/b.txt", "DOI: https://doi.org/10.5555/example"),
    ]
    code, report = fixture.validate(decisions)
    assert code == 0, report

    decisions = fixture.base_decisions()
    decisions["observations"] = [
        observation("library/a.txt", 2026, "library/a.txt", "Year: 2026", "year"),
        observation("library/a.txt", "2026", "library/b.txt", "Year: 2026", "year"),
    ]
    code, report = fixture.validate(decisions)
    assert code == 0, report

    decisions = fixture.base_decisions()
    decisions["observations"] = [
        observation("library/a.txt", "10.5555/Example", "library/a.txt", "DOI: 10.5555/Example"),
        observation("library/a.txt", "10.5555/Example2", "library/c.txt", "DOI: 10.5555/Example2"),
    ]
    code, report = fixture.validate(decisions)
    assert code != 0 and any("contradictory" in error for error in report["errors"]), report


def same_doi_relation(source="library/a.txt", target="library/b.txt", second_quote="DOI: https://doi.org/10.5555/example"):
    return {
        "source_path": source, "target_path": target, "relation": "same_doi_as",
        "status": "inference", "rationale": "Both cited source segments contain the same normalized DOI; this is bibliographic deduplication, not byte identity or publication-version evidence.",
        "evidence": [
            {"source_path": source, "locator": "document", "quote": "DOI: 10.5555/Example"},
            {"source_path": target, "locator": "document", "quote": second_quote},
        ],
    }


def test_same_doi_deduplication(fixture: AccuracyFixture) -> None:
    decisions = fixture.base_decisions()
    decisions["relations"] = [same_doi_relation()]
    code, report = fixture.validate(decisions)
    assert code == 0, report

    decisions = fixture.base_decisions()
    decisions["relations"] = [same_doi_relation(target="library/c.txt", second_quote="DOI: 10.5555/Example2")]
    code, report = fixture.validate(decisions)
    assert code != 0 and any("same normalized DOI" in error for error in report["errors"]), report


def test_relation_evidence(fixture: AccuracyFixture) -> None:
    bad_cases = [
        ("preprint_of", "Bad note: a.txt and b.txt are discussed together."),
        ("preprint_of", "Bad note: a.txt is a preprint."),
        ("preprint_of", "Admin: a.txt and b.txt are preprints."),
        ("published_version_of", "Admin: a.txt and b.txt were published in 2026."),
    ]
    for kind, quote in bad_cases:
        decisions = fixture.base_decisions()
        decisions["relations"] = [admin_relation("library/a.txt", "library/b.txt", kind, quote)]
        code, report = fixture.validate(decisions)
        assert code != 0 and any("relation evidence" in error for error in report["errors"]), report

    decisions = fixture.base_decisions()
    decisions["relations"] = [admin_relation("library/a.txt", "library/b.txt", "preprint_of", "Admin: a.txt is the preprint of b.txt.")]
    code, report = fixture.validate(decisions)
    assert code == 0, report


def test_relation_direction_conflicts(fixture: AccuracyFixture) -> None:
    forward = admin_relation("library/a.txt", "library/b.txt", "preprint_of", "Admin: a.txt is the preprint of b.txt.")
    inverse = admin_relation("library/b.txt", "library/a.txt", "published_version_of", "Admin: b.txt is the published version of a.txt.")
    conflicting = admin_relation("library/b.txt", "library/a.txt", "preprint_of", "Admin: b.txt is the preprint of a.txt.")

    decisions = fixture.base_decisions()
    decisions["relations"] = [forward, inverse]
    code, report = fixture.validate(decisions)
    assert code == 0, report

    decisions = fixture.base_decisions()
    decisions["relations"] = [forward, conflicting]
    code, report = fixture.validate(decisions)
    assert code != 0 and any("conflicting version relations" in error for error in report["errors"]), report

    decisions["contradictions"] = [{
        "document_path": "library/a.txt", "field": "version_relation",
        "values": ["a preprint_of b", "b preprint_of a"], "summary": "Synthetic reciprocal conflict.",
    }]
    code, report = fixture.validate(decisions)
    assert code == 0, report


def test_naming_collisions(fixture: AccuracyFixture) -> None:
    for destinations in [
        ("organized/Same.txt", "organized/same.txt"),
        ("organized/same.txt", "organized/same.txt"),
    ]:
        decisions = fixture.base_decisions()
        decisions["operations"] = [
            {"op": "write_text", "destination": destinations[0], "text": "first\n"},
            {"op": "write_text", "destination": destinations[1], "text": "second\n"},
        ]
        code, report = fixture.validate(decisions)
        assert code != 0 and any("destination collision" in error for error in report["errors"]), report

    decisions = fixture.base_decisions()
    decisions["operations"] = [
        {"op": "write_text", "destination": "organized/first.txt", "text": "first\n"},
        {"op": "write_text", "destination": "organized/second.txt", "text": "second\n"},
    ]
    code, report = fixture.validate(decisions)
    assert code == 0, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    script = args.script.resolve()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    module = load_module(script)
    fixture = AccuracyFixture(script, root / "fixture")
    tests = [
        ("query_false_positives", lambda: test_query_false_positives(module)),
        ("metadata_normalization", lambda: test_metadata_normalization(fixture)),
        ("same_doi_deduplication", lambda: test_same_doi_deduplication(fixture)),
        ("relation_evidence", lambda: test_relation_evidence(fixture)),
        ("relation_direction_conflicts", lambda: test_relation_direction_conflicts(fixture)),
        ("naming_collisions", lambda: test_naming_collisions(fixture)),
    ]
    failures = []
    for name, test in tests:
        try:
            test()
        except Exception as exc:
            failures.append({"test": name, "error": str(exc)})
            print(json.dumps({"test": name, "passed": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(json.dumps({"test": name, "passed": True}, ensure_ascii=False))
    print(json.dumps({"synthetic_accuracy_regressions": "passed" if not failures else "failed", "failures": failures}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

# Synthetic examples

These commands generate fresh fixtures at the caller's path. They do not read formal cases, write into the bundle, or ship prepared binary answers.

```bash
bash examples/run_synthetic.sh /tmp/my-provenance-example
bash examples/run_failure_test.sh /tmp/my-provenance-failure
```

Run them from the Skill root, or invoke either script by its installed absolute path. Every generated PDF, template, spec, result, and preview is labelled synthetic. The valid example has three slides, PDF/CSV evidence, an actual generated template, a cropped Figure 1, source locators, notes, hashes, and previews. It can return `status: partial` when LibreOffice is unavailable; that is an honest renderer limitation, not a test failure.

The expected-failure example changes only the claim token `42` to `43` while keeping the original `42` quote. It succeeds as a test only when `finish` exits 2, result status is `failed`, `NUMERIC_NOT_IN_OWN_QUOTE` appears, and no PPTX is built. Its `failure_test_report.json` records those assertions.

Programmatic equivalents:

```bash
python3 scripts/synthetic_example.py --output /tmp/my-provenance-example
python3 scripts/failure_test.py --output /tmp/my-provenance-failure
```

Dependencies and no-auto-install policy are the same as for official execution.

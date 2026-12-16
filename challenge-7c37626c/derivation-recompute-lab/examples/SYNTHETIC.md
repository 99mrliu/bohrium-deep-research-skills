# SYNTHETIC example

All names, values, MathML, and derivations in `fixture/` are synthetic. They are test inputs, not publisher evidence, official-case answers, platform gains, or scores.

## Run

```bash
bash examples/run_synthetic_example.sh
```

To retain output in a caller-selected safe temporary parent:

```bash
TMPDIR=/path/to/tmp SYNTHETIC_KEEP=1 bash examples/run_synthetic_example.sh
```

The shell uses `mktemp -d`, sets `PYTHONDONTWRITEBYTECODE=1`, and otherwise removes its temporary directory. Python 3.9+ and Bash are sufficient; no packages or network are needed.

## Mathematical fixture

F1 is the zero-form of the fictional equation `v=V*S/(K+S)`:

1. `s1`: given `v-V*S/(K+S)` with explicit `K+S != 0`.
2. `s2`: multiply by `K+S`, yielding `v*(K+S)-V*S`.
3. `s3`: expand exactly to `v*K+v*S-V*S`.
4. `s4`: simultaneously substitute `V=2,K=3,S=1,v=1/2`; the sampled value is exactly zero.
5. `approx_high_S`: test `v-V*S/(K+S) ≈ v-V` at a separate high-S point with declared tolerance `0.01`; this is only a numeric witness.
6. `limit_S_0`: sample a finite right approach to `S=0`; this is only a numeric witness.
7. `bad_rewrite`: deliberately change the final sign to `v*K+v*S+V*S`; exact comparison and the sample reject it.

Expected mixed-branch counts:

```json
{"exact_verified": 4, "numeric_witness": 2, "blocked": 0, "violated": 1}
```

The overall result is `partial`, intentionally demonstrating that exact successes do not hide a violation or upgrade witnesses.

## Other branches

- **Fully exact:** the shell creates a temporary derivation containing only `s1`–`s4`; checker returns four exact verdicts and overall/result status `complete`.
- **Missing formula:** the shell creates a temporary case with `artifacts=[]`; bootstrap returns `insufficient_evidence`, retains all required fields, and does not create a scientific answer.
- **Malformed derivation:** the shell removes `case_id`; checker exits non-zero, writes an honest `failed` result, and the shell treats an unexpected zero exit as a test failure.

The script validates `output_contract.required_fields`, `status_enum`, exact sample value `0`, all expected verdicts, the SYNTHETIC/VIOLATED report text, and the exact/missing/malformed branches using only stdlib assertions.

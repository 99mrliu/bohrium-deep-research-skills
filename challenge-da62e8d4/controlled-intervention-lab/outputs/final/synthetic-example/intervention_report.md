# Controlled intervention report

- Result status: **partial**
- Completion: **complete**
- Plan SHA-256: `5028d91d4007c706e372667b0bb65aed78ec303a64990419395ca3bfa30b9e0b`

> Effects are contrasts against each candidate's own baseline. They are not independent mathematical truth or unrestricted causal proof.

## bisection

### baseline

- argv: `["python3", "candidate_bisection.py", "--iterations", "60"]`
- observed environment: `{"OMP_NUM_THREADS": "1"}`
- exit code: `0`; parse: **parsed**

- Paper metric root: **matched**; actual=0.7390851332151607; target=0.7390851332; error=1.5160650512768825e-11; bound=1e-06.

stdout:

```text
{"method": "bisection", "iterations": 60, "root": 0.7390851332151607, "residual": 0.0}

```

stderr:

```text

```

### intervention:iteration_budget_8

- argv: `["python3", "candidate_bisection.py", "--iterations", "8"]`
- observed environment: `{"OMP_NUM_THREADS": "1"}`
- exit code: `0`; parse: **parsed**

- Paper metric root: **mismatched**; actual=0.740234375; target=0.7390851332; error=0.0011492417999999782; bound=1e-06.
- Effect on root: **effect_detected**; delta=0.0011492417848393277; bound=1e-10.
- Effect on residual: **effect_detected**; delta=-0.001923872780897673; bound=1e-12.

stdout:

```text
{"method": "bisection", "iterations": 8, "root": 0.740234375, "residual": -0.001923872780897673}

```

stderr:

```text

```

### intervention:omp_threads_2

- argv: `["python3", "candidate_bisection.py", "--iterations", "60"]`
- observed environment: `{"OMP_NUM_THREADS": "2"}`
- exit code: `0`; parse: **parsed**

- Paper metric root: **matched**; actual=0.7390851332151607; target=0.7390851332; error=1.5160650512768825e-11; bound=1e-06.
- Effect on root: **no_effect_detected**; delta=0.0; bound=1e-10.
- Effect on residual: **no_effect_detected**; delta=0.0; bound=1e-12.

stdout:

```text
{"method": "bisection", "iterations": 60, "root": 0.7390851332151607, "residual": 0.0}

```

stderr:

```text

```

## newton

### baseline

- argv: `["python3", "candidate_newton.py", "--iterations", "20"]`
- observed environment: `{"OMP_NUM_THREADS": "1"}`
- exit code: `0`; parse: **parsed**

- Paper metric root: **matched**; actual=0.7390851332151607; target=0.7390851332; error=1.5160650512768825e-11; bound=1e-06.

stdout:

```text
{"method": "newton", "iterations": 20, "root": 0.7390851332151607, "residual": 0.0}

```

stderr:

```text

```

### intervention:iteration_budget_8

- argv: `["python3", "candidate_newton.py", "--iterations", "8"]`
- observed environment: `{"OMP_NUM_THREADS": "1"}`
- exit code: `0`; parse: **parsed**

- Paper metric root: **matched**; actual=0.7390851332151607; target=0.7390851332; error=1.5160650512768825e-11; bound=1e-06.
- Effect on root: **no_effect_detected**; delta=0.0; bound=1e-10.
- Effect on residual: **no_effect_detected**; delta=0.0; bound=1e-12.

stdout:

```text
{"method": "newton", "iterations": 8, "root": 0.7390851332151607, "residual": 0.0}

```

stderr:

```text

```

### intervention:omp_threads_2

- argv: `["python3", "candidate_newton.py", "--iterations", "20"]`
- observed environment: `{"OMP_NUM_THREADS": "2"}`
- exit code: `0`; parse: **parsed**

- Paper metric root: **matched**; actual=0.7390851332151607; target=0.7390851332; error=1.5160650512768825e-11; bound=1e-06.
- Effect on root: **no_effect_detected**; delta=0.0; bound=1e-10.
- Effect on residual: **no_effect_detected**; delta=0.0; bound=1e-12.

stdout:

```text
{"method": "newton", "iterations": 20, "root": 0.7390851332151607, "residual": 0.0}

```

stderr:

```text

```

## Uncertainty

- Controlled associations are limited to the executed candidates, inputs and interventions; implementation and stochastic alternatives may remain.
- The controller compares candidate outputs and declared paper targets but supplies no independent mathematical oracle.
- Synthetic organizer-written candidates and target only; no original author code, raw dataset, physical experiment, or full benchmark reproduction is claimed.

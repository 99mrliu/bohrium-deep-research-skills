# SYNTHETIC derivation task

This is a fictional Michaelis–Menten-style algebra fixture, not publisher evidence and not an official score.

The formal runner convention is `/input/case.json` plus `task.md`, work in `/app/work`, and final files in `/app/output`. The example shell maps these roles to a safe temporary directory instead.

Source formula F1 is the zero-form `v - V*S/(K+S)`. The synthetic source prose explicitly defines `V` as a limiting rate, `K` as a positive constant, `S` as a non-negative substrate variable, and `v` as the corresponding rate. It explicitly assumes `K+S != 0`. Units are intentionally labelled synthetic; no unit conversion is part of this task.

Use the numeric witness `V=2, K=3, S=1, v=1/2`. The derivation fixture also contains an Agent-selected high-S approximation, a finite-limit witness, and one deliberately incorrect rewrite. Those are test oracles for verdict behavior, not formal-case answers embedded in either script.

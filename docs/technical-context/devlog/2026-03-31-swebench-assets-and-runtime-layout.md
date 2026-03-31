## Summary

The strict SWE-bench integration should align with the official harness instead of replacing its fetching policy. Static assets should live under `swebench_harness`, while ephemeral run outputs should stay separated from cached inputs.

## Decision

- `swebench_harness/assets/` stores static local cache data such as prepared instances.
- `swebench_harness/runtime/` stores dynamic outputs such as batch run artifacts and official evaluation reports.
- Wrapper scripts now default to these directories but still allow explicit path overrides.

## Rationale

- This keeps local SWE assets self-contained without changing official harness behavior.
- It separates reusable inputs from disposable outputs.
- It reduces accidental pollution of the repo root with temporary evaluation files.

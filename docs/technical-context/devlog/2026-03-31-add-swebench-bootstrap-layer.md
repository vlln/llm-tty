# 2026-03-31 Add SWE-bench Bootstrap Layer

## Decision

The SWE-bench harness now owns bootstrapping of the official `swebench` Python package.

## What Changed

- added `swebench_harness/install_swebench.sh`
- added `swebench_harness/bootstrap.py`
- `run_pipeline.py`, `prepare_instance.py`, and `official_eval.py` now auto-bootstrap into `.venv-swebench`
- `uv` is the only supported installer path

## Rationale

The harness now depends on the official `swebench` package both for:

- resolving official env image keys
- invoking the official evaluation harness

That dependency should be handled by the harness itself instead of leaking into manual setup steps before every run.

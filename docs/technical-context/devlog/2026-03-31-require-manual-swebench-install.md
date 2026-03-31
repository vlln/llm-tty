# 2026-03-31 Require Manual SWE-bench Install

## Decision

The SWE-bench harness requires the official `swebench` package to be installed manually in advance.

## What Changed

- removed the automatic install script
- removed automatic `uv` bootstrap and interpreter re-exec
- kept a single explicit runtime check in:
  - `run_pipeline.py`
  - `prepare_instance.py`
  - `official_eval.py`

## Rationale

Installing the official `swebench` package is part of SWE-bench environment setup, not part of `llm-tty`.

The harness should depend on the official installation instead of introducing its own parallel installation flow.

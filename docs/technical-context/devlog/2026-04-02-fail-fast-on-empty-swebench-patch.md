# 2026-04-02 Fail Fast On Empty SWE-Bench Patch

## Problem

When an agent run produces an empty patch, official SWE-bench evaluation reports:

- `No instances to run`
- `Instances with empty patches: 1`

This looked like a harness startup issue, but the real cause was an empty `model_patch` payload.

## Resolution

`run_pipeline.py` now validates patch output before invoking official eval:

- if `model.patch` exists and is empty, fail fast
- fallback: if patch file is absent but `prediction.json` exists, inspect `model_patch`
- on empty patch, print a clear error and return non-zero (`3`) without running official eval

## Rationale

This keeps the failure localized to the real stage (agent output) and avoids misleading official-eval logs.

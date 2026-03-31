# 2026-03-31 Unique SWEbench Run Directories

## Decision

`run_pipeline.py` now creates a fresh default work directory for each run.

## What Changed

- the default path changed from `swebench_harness/runs/<instance_id>` to `swebench_harness/runs/<instance_id>-<timestamp>`
- if the timestamped path already exists, the pipeline appends a numeric suffix
- README and tests were updated to match the new behavior

## Rationale

Reusing the same default directory caused repeated runs of the same instance to fail early because `prepare_instance.py` refuses to overwrite an existing repo checkout.

Creating a fresh run directory by default keeps runs isolated and makes the one-shot pipeline behavior match user expectations.

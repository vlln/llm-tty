## Context

A batch run completed three instances and produced three predictions, but the official SWE-bench aggregate report showed:

- `submitted_instances = 3`
- `completed_instances = 1`
- `total_instances = 1`

That meant the evaluation stage was not actually running the full completed batch.

## Root Cause

`official_eval.py` forwarded instance filters like this:

- repeated `--instance_ids <id>` once per instance

But the official SWE-bench harness defines `--instance_ids` as a single argument with `nargs='+'`.

As a result, only the final occurrence was effectively used by argparse, so the official harness filtered the dataset down to one instance.

## Fix

- `official_eval.py` now forwards all filtered instance ids in a single group:
  - `--instance_ids id1 id2 id3`

## Validation

- `python3 -m unittest tests.test_swebench_official_eval tests.test_swebench_batch tests.test_swebench_analysis`
- `python3 -m py_compile swebench_harness/official_eval.py swebench_harness/run_batch.py`

## Context

Recent SWE-bench runs kept exposing two coupled problems:

- the agent could finish useful work, but `escape` handoff remained a separate failure mode
- the analysis and prompt still treated `escape` as the canonical completion signal, which no longer matched the simplest reliable shell behavior

The goal in SWE-bench is not to exercise a custom helper protocol. It is to let the agent operate in the official instance shell and finish cleanly.

## Decision

For `swebench_harness`, drop the custom `escape` completion semantic and use a single shell-native completion path:

- task completion is `exit 0`
- `SYSTEM.md` now instructs standalone `exit 0`
- `attach-swebench-instance.sh` no longer injects the helper script or helper PATH prefix
- `run_batch.py` no longer snapshots the deleted helper file
- `analyze_batch.py` no longer reports `escape`-specific metrics

## Rationale

This keeps the runtime closer to ordinary shell execution and removes a whole class of end-of-task failures that were unrelated to repository repair quality.

## Validation

- `python3 -m unittest tests.test_launchers tests.test_swebench_analysis tests.test_swebench_batch tests.test_main`
- `python3 -m py_compile swebench_harness/analyze_batch.py swebench_harness/run_batch.py swebench_harness/batch_worker.py`
- `bash -n swebench_harness/attach-swebench-instance.sh`

## Summary

The strict SWE integration had all required pieces, but users still had to run three commands manually: prepare the instance, run the agent, and hand the patch to the official harness.

## Resolution

- Added `swebench_harness/run_pipeline.py` as a thin orchestrator.
- The new entrypoint only chains the existing wrappers and does not add new evaluation logic.
- It supports `--skip-eval` so patch export can still be run independently when needed.

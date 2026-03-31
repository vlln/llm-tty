## Summary

The SWE entrypoint should be easier to use without making users manage `/tmp` paths or manually discover instance ids.

## Resolution

- `run_pipeline.py` now defaults its working directory to `swebench_harness/runs/<instance_id>`.
- The official eval step now runs with that working directory as its current directory, so `logs/` and summary JSON are grouped with the run.
- Added `--list-instances` and `--limit` to print real instance ids with repo and title from the selected dataset split.

## Rationale

- This keeps one run's prepared repo, patch, predictions, official logs, and official summary together.
- It avoids forcing users to pre-know instance ids through external lookup.

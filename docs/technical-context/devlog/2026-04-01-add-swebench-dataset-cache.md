## Summary

SWE-bench harness only cached upstream git mirrors. Instance lookup and `--list-instances` still depended on the Hugging Face dataset server every time, so transient `502` responses could block preparation even when the same dataset split had already been used locally.

## Resolution

- Added a dataset row cache under `swebench_harness/cache/datasets/`.
- `prepare_instance.py` now prefers the local dataset cache and only fetches paginated rows remotely when the cache is missing.
- Remote fetch results are written back into the cache, and transient HTTP failures fall back to cached rows when available.
- `run_pipeline.py --list-instances` now reuses the same shared dataset cache layer.

## Asset Boundary

- `swebench_harness/cache/repos/`: static repo mirrors
- `swebench_harness/cache/datasets/`: cached dataset split rows
- `swebench_harness/runs/<instance_id>-<timestamp>/`: dynamic writable run directories

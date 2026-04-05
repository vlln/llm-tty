## Summary

Each strict SWE run needs its own writable workspace, but repeatedly cloning the full upstream repository for every run wastes time and bandwidth.

## Resolution

- Added a local bare mirror cache under `swebench_harness/cache/repos/`.
- `prepare_instance.py` now refreshes that mirror and clones the per-run workspace from the local cache.
- The workspace remains isolated and writable, but repeated runs against the same upstream repo avoid a full fresh network clone.

## Asset Boundary

- `swebench_harness/cache/repos/`: static repo mirrors
- `swebench_harness/runs/<instance_id>/`: dynamic writable run directories

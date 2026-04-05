## Summary

The end-to-end SWE entrypoint exposed too many low-level official harness flags for the common path.

## Resolution

- Simplified `run_pipeline.py` around a small common CLI.
- Added `--eval-mode remote|local-build` instead of requiring callers to think in terms of raw `--namespace` values.
- Added `.env` autoload from the repo root so the common path no longer requires a manual `source .env`.
- Kept an escape hatch via repeatable `--official-arg` passthrough for less common official harness flags.

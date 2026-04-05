## Summary

The SWE-bench pipeline required callers to choose `remote` or `local-build` up front even though the common intention was simply "use the local Docker path when possible, otherwise fall back to the remote official path".

## Resolution

- `run_pipeline.py` now defaults `--eval-mode` to `auto`.
- `auto` first resolves the official image keys for the selected instance under both the local-build and remote-namespace paths.
- If a matching local Docker image already exists, the wrapper picks the corresponding mode automatically.
- If no cached image matches but Docker is available, `auto` falls back to `local-build`.
- `auto` falls back to `remote` only when Docker is not available.
- Explicit `remote` and `local-build` modes remain available as overrides.

## Rationale

This keeps the user-facing CLI aligned with the common goal while still preserving an escape hatch for debugging or constrained environments.

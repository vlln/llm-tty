## Summary

The SWE-bench pipeline required callers to choose `remote` or `local-build` up front even though the common intention was simply "use the local Docker path when possible, otherwise fall back to the remote official path".

## Resolution

- `run_pipeline.py` now defaults `--eval-mode` to `auto`.
- `auto` resolves to `local-build` when Docker is available on the current machine.
- `auto` falls back to `remote` only when Docker is not available.
- Explicit `remote` and `local-build` modes remain available as overrides.

## Rationale

This keeps the user-facing CLI aligned with the common goal while still preserving an escape hatch for debugging or constrained environments.

## Summary

The strict SWE-bench flow reached the official harness, but evaluation failed before patch grading because the default remote image pull path hit a Docker registry rate limit.

## Impact

- `official_eval.py` was too narrow and could not forward `--namespace none`.
- When the default official image namespace was rate-limited, there was no supported way to fall back to local image builds from the wrapper.

## Resolution

- Extended `official_eval.py` to forward common official harness arguments, especially `--namespace`.
- Documented the local-build fallback path in `swebench_harness/README.md`.

## Summary

The SWE integration had started to grow its own local asset and runtime layout. That was unnecessary for the current goal because the project should stay focused on preparing an agent workspace, exporting a patch, and then handing off directly to the official SWE-bench evaluation harness.

## Decision

- Removed the custom `paths.py` asset/runtime abstraction.
- Removed the local batch runner entrypoint.
- Restored explicit paths for prepared instances instead of inventing a harness-managed cache layout.
- Kept `official_eval.py` as a thin wrapper that forwards arguments to the official harness instead of choosing local report locations automatically.

## Rationale

- The official harness already owns evaluation-time caching and fetching behavior.
- The local integration should stay narrow and avoid creating parallel storage conventions unless they are strictly required.

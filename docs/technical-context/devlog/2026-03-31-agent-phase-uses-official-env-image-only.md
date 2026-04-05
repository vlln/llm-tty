# 2026-03-31 Agent Phase Uses Official Env Image Only

## Decision

The SWE-bench agent phase now uses the official SWE-bench env image only.

## What Changed

- `prepare_instance.py` resolves `official_env_image` through the official `swebench` harness helper
- the resolved image is written into `manifest.json`
- `run_pipeline.py` reads `official_env_image` from the manifest and passes it to `run_instance.py`
- the user-facing `run_pipeline.py` CLI no longer exposes a custom `--image` override
- `run_instance.py` now requires an explicit image argument
- `start-swebench-docker.sh` no longer falls back to `python:3.10-slim`

## Rationale

The purpose of this harness is to run SWE-bench with the official environment model.
Keeping a custom image path made the agent environment diverge from the official cache hierarchy and weakened reuse.

The correct split is now:

- repo state: maintained locally through repo cache and per-run workspaces
- execution environment: reused from the official SWE-bench env image
- evaluation: still delegated to the official SWE-bench harness

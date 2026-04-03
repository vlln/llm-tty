## Context

The previous SWE-bench harness implementation only reused the official `env image`.

That was the wrong integration depth.

It left repository activation to the agent, which created avoidable setup churn:

- `src`-layout import failures
- repeated `pip install -e .` reasoning
- mismatch with how standard SWE-bench agents typically consume runnable task environments

Further inspection of the official harness showed that it already provides a deeper runtime layer:

- `TestSpec.install_repo_script`
- `instance_image_key`
- `build_instance_image(...)`
- `build_container(...)`

In other words, the official stack already knows how to produce a runnable per-instance container with the repository installed in `/testbed`.

## Decision

Delete the old env-image-based SWE-bench runtime flow and rebuild around the official instance runtime.

New principle:

- official SWE-bench owns image and repo activation semantics
- `llm-tty` only provides the terminal-style agent interaction layer
- final grading still goes through official eval

## What Changed

Removed the old prepare / mount / host-repo flow:

- deleted the old `prepare_instance.py`
- deleted the old `run_pipeline.py`
- deleted the old `run_instance.py`
- deleted the old `start-swebench-docker.sh`
- deleted the old prepare/pipeline/harness tests tied to that flow

Replaced it with:

- `instance_runtime.py`
  - dataset lookup
  - official `TestSpec` resolution
  - official instance container preparation
- new `start-swebench-docker.sh`
  - enters an official instance container
  - activates `conda activate testbed`
  - keeps `/testbed` as the working directory
- new `run_instance.py`
  - runs `llm-tty` against that container
  - exports `git diff --binary` from `/testbed`
- new `run_pipeline.py`
  - orchestrates instance container creation
  - runs the agent
  - writes predictions
  - hands the patch to official eval

## Resulting Runtime Model

The agent phase now works against the same kind of instance-level runtime that the official harness prepares:

- instance image built by official SWE-bench logic
- repo installed by official `install_repo_script`
- working directory `/testbed`

This is materially closer to the standard SWE-bench ecosystem than the old env-image-only approach.

## Verification

Ran:

- `python3 -m unittest tests.test_swebench_harness tests.test_swebench_pipeline tests.test_swebench_official_eval`

The rewritten harness passes the focused test suite.

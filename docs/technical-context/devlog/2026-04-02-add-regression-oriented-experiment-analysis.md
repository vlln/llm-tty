## Context

The latest `gpt-5.4` swebench batch was no longer "all unresolved". It showed three distinct outcomes in the same experiment:

- stable `empty_patch` runs
- clean `resolved` runs
- larger semantic patches that still failed target tests and introduced regressions

The previous analysis script only tracked `FAIL_TO_PASS` completion, which was not enough to separate these cases.

## Change

Extended `swebench_harness/analyze_experiment.py` to record:

- `PASS_TO_PASS` failures for each run
- `has_regression`
- heuristic `patch_type`
- aggregate `status_counts`
- aggregate `patch_type_counts`
- aggregate `regression_run_count`

Current patch categories are intentionally coarse:

- `empty`
- `complete_fix`
- `partial_fix`
- `narrow_fix`
- `broad_rewrite`
- `targeted_fix_with_regression`
- `broad_rewrite_with_regression`

## Why

`resolved_rate` alone hides two important patterns:

1. some tasks fail because the model exits without a usable patch
2. some tasks fail because the model makes a plausible but overly broad change and breaks previously passing behavior

Those are different intervention targets and should not be mixed together.

## Observed Signal

On `swebench_harness/experiments/20260402-202036`, the enhanced analysis currently shows:

- `status_counts`: `resolved=3`, `unresolved=4`, `empty_patch=3`
- `patch_type_counts`: `complete_fix=3`, `broad_rewrite_with_regression=3`, `empty=3`, `partial_fix=1`
- `regression_run_count=3`

This already separates three meaningful failure modes:

- `pallets__flask-4045`: partial fix without regression
- `pallets__flask-5063`: broad rewrite with regressions
- intermittent empty runs across multiple instances

## Follow-up

Use these new fields when comparing:

- different models
- prompt/runtime changes
- per-instance difficulty

The next useful step is to summarize these counts across multiple experiment directories, not just one batch at a time.

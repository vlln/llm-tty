## Context

Focused reruns on `pallets__flask-4045` and `pallets__flask-5063` showed two remaining weaknesses even after adding broader debugging heuristics:

- the agent sometimes started editing before establishing basic repository facts such as source layout and runnable test entrypoints
- when regressions appeared, it was still willing to modify existing shared test expectations to fit a draft implementation

There was also a shell-protocol issue worth making explicit: `escape` should be treated as a standalone terminal action, not mixed with surrounding shell input.

## Change

Updated `swebench_harness/SYSTEM.md` with three additional abstract constraints:

- establish working facts early: source layout, import path, test entrypoints, and minimum viable verification command
- do not rewrite existing shared assertions or output baselines just to make a draft implementation pass
- call `escape "..."` as a standalone final action on its own line

Also extended the disagreement rules to favor established repository contracts over the convenience of adapting tests to a partial design.

## Why

These are general engineering discipline rules rather than case-specific patches:

- first make the environment legible
- let existing contracts constrain the implementation
- keep protocol boundaries explicit at completion time

This should reduce both false starts and "test adaptation" behavior without overfitting the prompt to any single SWE-bench instance.

## Verification

Ran:

- `python3 -m unittest tests.test_swebench_harness`

Harness tests still pass after the prompt update.

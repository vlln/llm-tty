## Context

Recent focused analysis on unresolved SWE-bench runs showed two repeated failure modes:

- premature narrowing to the first obvious symptom
- changing tests or output expectations to fit a partial implementation after regressions appeared

Those are not instance-specific bugs in the prompt. They are general problem-solving failures.

## Change

Updated `swebench_harness/SYSTEM.md` to reinforce higher-level engineering method rather than case-specific instructions.

Added guidance to:

- read the most relevant existing code and tests before locking in a fix strategy
- derive the plan from the repository's actual failure surface, not the first plausible symptom
- treat regressions in nearby existing tests as evidence that the implementation needs refinement
- preserve the intent of existing tests unless repository evidence shows the contract should change
- avoid considering the task complete while relevant native tests still fail

Also extended the disagreement rules to prefer:

- the broader failure surface over the first plausible explanation
- regression signals as design feedback rather than noise to patch around

## Why

The prompt should encode portable debugging and repair heuristics, similar to the norms experienced engineers already use:

- inspect the real boundary of the problem before fixing
- let evidence update the hypothesis
- respect regression signals
- finish on repository evidence, not on narrative satisfaction

This keeps the system prompt abstract and reusable across repositories while still directly targeting the observed failure patterns.

## Verification

Ran:

- `python3 -m unittest tests.test_swebench_harness`

No harness tests failed after the prompt update.

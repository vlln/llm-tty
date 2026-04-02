## Context

The SWE-bench system prompt had accumulated a mix of imperative guidance styles:

- positive instructions such as "Start by..." or "Prefer..."
- prohibitive constraints such as "Do not..."

For consistency, the prompt should lean toward prohibitive phrasing where practical, while preserving wording that would become awkward or lose precision if mechanically inverted.

## Change

Rewrote most of the actionable guidance in `swebench_harness/SYSTEM.md` into a prohibitive style:

- `Environment` now mostly states what the agent must not assume or must not do
- `Workflow` now mostly encodes anti-patterns to avoid
- `Practical shell skills` now mostly describes failure modes and what not to do

Left some lines unchanged where:

- existing tests depended on the wording
- inversion would make the guidance less clear or less precise

One example is keeping an explicit `Do not output markdown ...` line because the current harness test suite checks for that exact phrase.

## Why

This style better emphasizes boundaries and anti-patterns:

- do not assume facts not yet verified
- do not let a draft solution redefine existing contracts
- do not complete early

That matches the intended use of this prompt as an operational constraint set rather than a motivational checklist.

## Verification

Ran:

- `python3 -m unittest tests.test_swebench_harness`

The prompt rewrite did not break the harness tests.

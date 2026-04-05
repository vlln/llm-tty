# 2026-03-31 Collapse Prompts To System And User

## Decision

Prompt handling is now reduced to two layers:

- `SYSTEM.md`
- the user prompt

`COMPACT.md` remains a separate summarization prompt and is out of scope for this decision.

## What Changed

- launcher metadata no longer carries `prompt_text`
- runtime no longer concatenates launcher metadata into the system prompt
- environment-related rules live in `SYSTEM.md`
- SWE-bench task-specific protocol text moved into `swebench_harness/SYSTEM.md`
- the SWE-bench user prompt is now only the raw problem statement

## Rationale

The previous flow mixed multiple prompt sources:

- root `SYSTEM.md`
- launcher-provided `prompt_text`
- task wrappers that added another instruction layer into the user prompt

That blurred the boundary between:

- environment and protocol rules
- the actual task description

The new boundary is stricter:

- `SYSTEM.md` defines environment and protocol
- the user prompt describes only the current task

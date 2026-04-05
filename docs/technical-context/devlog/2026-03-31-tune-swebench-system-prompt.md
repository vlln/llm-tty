# 2026-03-31 Tune SWEbench System Prompt

## Decision

The SWE-bench system prompt now focuses on shell environment rules, coding workflow, and practical command examples.

## What Changed

- rewrote `swebench_harness/SYSTEM.md`
- kept the prompt centered on:
  - shell-safe output
  - a lightweight debug workflow
  - concrete command examples for inspection, editing, testing, and setup
- removed stronger benchmark-specific wording about evaluation semantics and rigid task framing

## Rationale

The system prompt should describe the environment and how to operate inside it.
It should not embed too much benchmark-specific procedure, because that pushes the model toward brittle over-compliance instead of flexible debugging behavior.

The task itself belongs in the user prompt.
The system prompt should mainly teach the model how to behave as a coding agent in a bash-driven repository environment.

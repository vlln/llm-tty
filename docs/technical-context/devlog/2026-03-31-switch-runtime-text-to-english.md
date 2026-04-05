# 2026-03-31 Switch Runtime Text To English

## Scope

The runtime-facing text was standardized to English across:

- launcher metadata in `bin/start-*.sh`
- root prompts `SYSTEM.md` and `COMPACT.md`
- SWE-bench prompts in `swebench_harness/`
- user-facing configuration errors in `llm_tty/main.py`
- tests that asserted the old Chinese strings

## Reason

The repository had already been simplified structurally, but runtime text still mixed Chinese and English.
That made prompts, launcher metadata, and user-facing errors inconsistent.

## Result

- interactive launcher prompts are now English-only
- default ready commands are now English-only
- SWE-bench task prompts are now English-only
- configuration error messages are now English-only
- tests were updated to assert the new text

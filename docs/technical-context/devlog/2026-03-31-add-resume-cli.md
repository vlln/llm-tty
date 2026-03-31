# 2026-03-31 Add Resume CLI

## Decision

`llm-tty` now exposes a real `resume` subcommand in the CLI.

## What Changed

- top-level CLI help now shows `run` and `resume`
- default invocation still behaves like `run`, so existing commands keep working
- `resume <session_id>` loads prior `trajectory/context.jsonl` as the restored model context
- `resume` replays saved `tty.input`, `tty.output`, and `runtime.error` history for visibility
- `resume` starts a new environment process and continues from restored context instead of attempting to restore the old PTY process
- added `llm_tty/__main__.py` so `python -m llm_tty ...` works

## Rationale

The repository already persisted enough data to restore context, but the CLI had no entry point for it.
That made `resume` look like a missing help entry, when it was actually an unimplemented feature.

This change keeps the existing PTY architecture intact.
It restores the model-visible context and human-visible history, but does not try to snapshot and resume a live shell process.

# 2026-04-01 Default To Full Instance List In TTY

## Change

`swebench_harness/run_pipeline.py --list-instances` now defaults to the full dataset when stdout is an interactive terminal.

## Behavior

- interactive terminal: default limit is all instances
- non-interactive stdout: default limit remains `50`
- explicit `--limit` still overrides both cases

## Reason

Once interactive output is paged through `less`, keeping a default limit of `50` is no longer useful.
The interactive case should show the full available instance set by default, while scripts should keep a bounded default.

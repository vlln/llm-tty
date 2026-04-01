# 2026-04-01 Page SWE-bench Instance List

## Change

`swebench_harness/run_pipeline.py --list-instances` now pages interactive output through `less` by default.

## Details

- when stdout is a TTY, the list is sent to `PAGER`
- default pager is `less -FRX`
- when stdout is piped or redirected, output stays as plain stdout text

## Reason

The instance list is usually longer than a single terminal screen.
Paging the default interactive view makes browsing instances usable without changing scripted behavior.

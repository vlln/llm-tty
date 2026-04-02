# 2026-04-02 Add Time-Aware PS1 In Launchers

## Change

Both launcher entrypoints now set an explicit interactive prompt with time:

```bash
PS1='[\t] \u@\h:\w\$ '
```

Applied in:

- `bin/start-local.sh`
- `swebench_harness/start-swebench-docker.sh`

## Rationale

Prompt timestamps make turn timing easier to inspect during session debugging, especially when diagnosing delayed or lagging command output.

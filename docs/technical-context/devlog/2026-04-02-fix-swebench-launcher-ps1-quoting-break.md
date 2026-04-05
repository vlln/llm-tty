# 2026-04-02 Fix SWE-Bench Launcher PS1 Quoting Break

## Problem

After adding time-aware `PS1`, `run_pipeline` runs started producing empty patches immediately.

Root cause was not evaluation harness behavior: the SWE-bench launcher shell script was syntactically broken.

`start-swebench-docker.sh` builds a single-quoted `/bin/bash -lc '...'` script body for the container.  
The added line used single quotes again:

```bash
export PS1='[\t] \u@\h:\w\$ '
```

That broke quoting inside the outer single-quoted block and caused the foreground shell bootstrap to terminate early.

## Resolution

Switched to a double-quoted PS1 assignment safe for the outer single-quoted script context:

```bash
export PS1="[\\t] \\u@\\h:\\w\\$ "
```

Also added a harness test assertion to lock this quoting form.

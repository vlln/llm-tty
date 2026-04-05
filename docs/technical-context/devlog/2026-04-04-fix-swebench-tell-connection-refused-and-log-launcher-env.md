# 2026-04-04 Fix Swebench Tell Connection Refused And Log Launcher Env

## Context

Recent SWE-bench batch runs showed `urllib.error.URLError: <urlopen error [Errno 111] Connection refused>` when the agent called `escape`.

The affected runs had already completed relevant tests successfully, so the failure was in the handoff path back to `llm-tty`, not in the task logic itself.

## Root Cause

`swebench_harness/attach-swebench-instance.sh` inspected the Docker container gateway before starting the container:

```sh
gateway="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}' "$container_name")"
docker start "$container_name"
```

For stopped instance containers, this could leave the gateway unavailable or blank. In that case the launcher kept the original loopback tell URL, which is not reachable from inside the container, so `escape` / `tell` failed with `Connection refused`.

## Fix

- Start the instance container before resolving the Docker gateway
- Keep the existing URL rewrite logic after the container is running
- Record the actual launcher-injected environment values in container startup output as:

```text
__LLM_TTY_LAUNCHER_ENV__ {...}
```

This provides a stable record of the effective values used by the container shell, including `LLM_TTY_TELL_URL`.

## Verification

- `python3 -m unittest tests.test_launchers`
- `bash -n swebench_harness/attach-swebench-instance.sh swebench_harness/attach-swebench-helper.sh`

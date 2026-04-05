# 2026-04-04 Fix Invalid Gateway Rewrite In Swebench Launcher

## Context

`swebench_harness/attach-swebench-instance.sh` rewrites `LLM_TTY_TELL_URL` for loopback hosts so the tell server remains reachable from inside the instance container.

Recent batch runs showed `http.client.InvalidURL: 'invalid IP'` during `tell` / `escape`. The failure came from the launcher rewriting the tell URL host with an invalid Docker gateway string.

## Root Cause

The launcher trusted the raw result of:

```sh
docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}' "$container_name"
```

and inserted it into the URL without validating that it was a real IP address.

## Fix

- Validate the gateway with Python `ipaddress.ip_address(...)` before rewriting the URL.
- If the gateway is invalid, keep the original `LLM_TTY_TELL_URL`.
- Add a launcher regression test that simulates `docker inspect` returning `invalid IP`.

## Verification

- `python3 -m unittest tests.test_launchers`
- `bash -n swebench_harness/attach-swebench-instance.sh swebench_harness/attach-swebench-helper.sh`

# 2026-04-02 Wrap LLM Read Timeouts As LLM Errors

## Problem

`runtime._get_llm_reply()` only retries failures that arrive as `LLMError`.

`urllib.request.urlopen()` can raise a bare `TimeoutError` / `socket.timeout` during response reads. That bypassed `LLMClient.complete()`'s existing error wrapping and crashed the whole session instead of entering the normal retry path.

## Resolution

`LLMClient.complete()` now wraps read timeouts as:

```text
LLMError("chat completion failed: timed out")
```

This keeps timeout failures inside the existing retry behavior in `runtime`.

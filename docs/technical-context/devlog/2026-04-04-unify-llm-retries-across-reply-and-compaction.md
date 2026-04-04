# 2026-04-04 Unify LLM Retries Across Reply And Compaction

## Context

`llm-tty` previously retried LLM failures only on the main reply path inside `SessionRuntime._get_llm_reply()`.

Context compaction used a separate direct `client.complete(...)` call through `ContextManager.summarize_fn`, which meant transient upstream failures during summarization could fail immediately without using the same retry policy.

## Problem

This produced inconsistent runtime behavior:

- normal turn generation retried upstream failures
- compaction / summarize did not

As a result, upstream HTTP failures such as `502` could terminate a run during compaction even though the same provider error would have been retried on the main reply path.

## Fix

- Extract a shared `complete_with_retries(...)` helper in `llm_tty/runtime.py`
- Use it for:
  - main reply generation
  - compaction / summarize calls

This keeps all runtime-originated `client.complete(...)` calls on the same retry policy.

## Verification

- `python3 -m unittest tests.test_runtime tests.test_llm_client`
- `python3 -m py_compile llm_tty/runtime.py`

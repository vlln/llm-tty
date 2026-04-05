# 2026-04-01: compact trigger uses context window budget

## Background

`ContextManager` originally compacted only when the accumulated message characters exceeded a fixed hardcoded threshold.

That made compaction timing disconnected from the actual model context budget:

- different models can have very different context windows
- a fixed character threshold is only a rough proxy for token pressure
- the trigger logic was embedded directly inside `ContextManager`, which mixed policy with state management

## Changes

- extracted compact trigger policy into `llm_tty/compact.py`
- added `LLM_CONTEXT_WINDOW_TOKENS` as the explicit override for model context size
- added `LLM_COMPACT_TRIGGER_RATIO` to control when compaction starts relative to the context budget
- added a small local model-to-window fallback map for common long-context model ids
- changed `ContextManager` to depend on an injected `should_compact_fn` instead of a hardcoded character threshold
- kept the old character threshold as a fallback only when no context window can be resolved
- when compaction rewrites `trajectory/context.jsonl`, the previous file is archived as `trajectory/context-*.jsonl`

## Notes

- current token pressure is still estimated heuristically from message text length; this change only removes the fixed trigger threshold, not the need for a future tokenizer-aware estimator
- context window discovery is intentionally not coupled to provider APIs, because OpenAI-compatible gateways often do not expose reliable model window metadata

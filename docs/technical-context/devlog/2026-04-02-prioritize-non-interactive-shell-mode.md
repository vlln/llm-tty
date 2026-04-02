# 2026-04-02 Prioritize Non-Interactive Shell Mode

## Decision

Stability work now prioritizes non-interactive shell usage over foreground interactive flows.

## Changes

- Launcher environment now exports:
  - `LLM_TTY_INTERACTIVE_FOREGROUND=0`
  - `GIT_PAGER=cat`
  - `PAGER=cat`
  - `MANPAGER=cat`
  - `LESS=FRX`
- Launcher metadata now includes `"interactive_foreground": false` for observability.
- System prompts now explicitly state that this runtime should be treated as non-interactive by default.

## Rationale

Foreground interactive handling remains possible in principle, but keeping it as the default path currently amplifies turn-boundary races and lagging-output failure modes. This phase favors predictable command completion and non-interactive equivalents, while stronger environment/probe-driven interaction control is deferred to a later design stage.

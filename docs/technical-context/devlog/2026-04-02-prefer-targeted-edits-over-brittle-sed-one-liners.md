# 2026-04-02 Prefer Targeted Edits Over Brittle Sed One-Liners

## Problem

Switching shell reasoning notes from `: '...'` to `# ...` removed one quoting hazard, but it exposed a separate failure mode:

- the model still reached for complex `sed -i` one-liners for structured text edits
- those commands are easy to corrupt when they mix shell quoting, `sed` append syntax, and embedded quotes
- once malformed, they often damage the file and the agent may spend turns inspecting instead of recovering

## Resolution

The shell prompts now steer editing toward safer targeted replacements:

- prefer `python - <<'PY'` or `perl -0pi` for small focused edits
- use `patch -p1 <<'EOF'` for multi-line changes
- avoid brittle `sed -i` one-liners for structured edits
- only rewrite an entire file when a smaller edit is impractical

# 2026-04-02 Prompt Agent To Create Small Tools When Needed

## Problem

Shell-native agents are often prompted as if they only consume pre-existing tools.

That biases them toward:

- brittle one-liners
- repeated manual steps
- overusing whatever commands are already salient in context

In a real shell environment, the agent can also create tools, for example short helper scripts for structured edits or repeated checks.

## Resolution

The prompts now explicitly allow that move:

- if a one-liner becomes fragile, create a small helper script
- if repeated structured work appears, create a small temporary script and use it as a tool

The guidance stays narrow on purpose:

- scripts should be short
- single-purpose
- easy to inspect

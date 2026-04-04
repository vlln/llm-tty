## Context

The SWE-bench prompt already required staged execution and a strict Observe/Act loop, but the CoT guidance was still too weak. The agent continued to jump from a first impression to a concrete command or fix strategy too quickly.

## Change

Strengthened the SWE-bench-specific CoT instruction in `swebench_harness/SYSTEM.md` to explicitly encourage:

- step-by-step reasoning from repository evidence
- considering multiple possibilities before acting
- reflection on whether the current hypothesis actually fits the observed evidence
- taking another round of thinking and observing when the situation is unclear
- preferring longer, more careful reasoning over fast intuition

## Goal

Bias the agent toward deeper internal deliberation before each shell action, without adding more concrete case-specific rules.

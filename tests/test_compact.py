from __future__ import annotations

import unittest

from llm_tty.compact import (
    CompactSettings,
    estimate_message_tokens,
    load_compact_settings,
    resolve_context_window_tokens,
    should_compact_messages,
)


class CompactSettingsTest(unittest.TestCase):
    def test_env_context_window_overrides_model_default(self) -> None:
        settings = load_compact_settings("GLM-5", {"LLM_CONTEXT_WINDOW_TOKENS": "65536", "LLM_COMPACT_TRIGGER_RATIO": "0.5"})

        self.assertEqual(settings.context_window_tokens, 65536)
        self.assertEqual(settings.trigger_ratio, 0.5)

    def test_model_default_context_window_is_used_when_env_is_missing(self) -> None:
        self.assertEqual(resolve_context_window_tokens("GLM-5", {}), 128_000)

    def test_gpt_5_4_uses_large_default_context_window(self) -> None:
        self.assertEqual(resolve_context_window_tokens("gpt-5.4", {}), 1_050_000)

    def test_unknown_model_has_no_default_context_window(self) -> None:
        self.assertIsNone(resolve_context_window_tokens("unknown-model", {}))

    def test_invalid_context_window_is_rejected(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "LLM_CONTEXT_WINDOW_TOKENS"):
            resolve_context_window_tokens("GLM-5", {"LLM_CONTEXT_WINDOW_TOKENS": "0"})

    def test_invalid_trigger_ratio_is_rejected(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "LLM_COMPACT_TRIGGER_RATIO"):
            load_compact_settings("GLM-5", {"LLM_COMPACT_TRIGGER_RATIO": "1.2"})

    def test_should_compact_uses_estimated_token_budget_when_window_is_known(self) -> None:
        messages = [{"role": "user", "content": "a" * 25}]
        settings = CompactSettings(context_window_tokens=10, trigger_ratio=0.6)

        self.assertEqual(estimate_message_tokens(messages), 7)
        self.assertTrue(should_compact_messages(messages, settings))

    def test_should_compact_falls_back_to_character_threshold_when_window_is_unknown(self) -> None:
        messages = [{"role": "user", "content": "a" * 25_000}]
        settings = CompactSettings(context_window_tokens=None, trigger_ratio=0.6)

        self.assertTrue(should_compact_messages(messages, settings))


if __name__ == "__main__":
    unittest.main()

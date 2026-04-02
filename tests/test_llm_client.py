import socket
import unittest
from unittest.mock import patch

from llm_tty.llm_client import LLMClient, LLMError


class LLMClientTest(unittest.TestCase):
    def test_complete_wraps_timeout_error_as_llm_error(self) -> None:
        client = LLMClient(api_key="test-key", model="test-model", base_url="http://example.test")

        with patch("llm_tty.llm_client.request.urlopen", side_effect=TimeoutError):
            with self.assertRaisesRegex(LLMError, "timed out"):
                client.complete([{"role": "user", "content": "hello"}])

    def test_complete_wraps_socket_timeout_as_llm_error(self) -> None:
        client = LLMClient(api_key="test-key", model="test-model", base_url="http://example.test")

        with patch("llm_tty.llm_client.request.urlopen", side_effect=socket.timeout):
            with self.assertRaisesRegex(LLMError, "timed out"):
                client.complete([{"role": "user", "content": "hello"}])


if __name__ == "__main__":
    unittest.main()

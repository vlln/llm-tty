import unittest

from llm_tty.boundary_detectors import HARD_BOUNDARY_PATTERNS, PromptDetector


class BoundaryDetectorsTest(unittest.TestCase):
    def test_detect_returns_trailing_prompt_line(self) -> None:
        detector = PromptDetector(patterns=HARD_BOUNDARY_PATTERNS)

        prompt = detector.detect("first line\nuser@host:~$ ")

        self.assertEqual(prompt, "user@host:~$ ")

    def test_detect_ignores_trailing_blank_lines(self) -> None:
        detector = PromptDetector(patterns=HARD_BOUNDARY_PATTERNS)

        prompt = detector.detect("output\nsqlite> \n\n")

        self.assertEqual(prompt, "sqlite> ")

    def test_detect_returns_empty_string_when_no_prompt_found(self) -> None:
        detector = PromptDetector(patterns=HARD_BOUNDARY_PATTERNS)

        prompt = detector.detect("plain output\nwithout a prompt")

        self.assertEqual(prompt, "")

    def test_detect_ignores_prompt_line_when_output_continues_after_it(self) -> None:
        detector = PromptDetector(patterns=HARD_BOUNDARY_PATTERNS)

        prompt = detector.detect("(testbed) root@host:/workspace# python3 -m pytest test_requests.py -v\nstill running")

        self.assertEqual(prompt, "")


if __name__ == "__main__":
    unittest.main()

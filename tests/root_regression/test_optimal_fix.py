"""正式论文预算与历史远程兼容层的轻量回归。"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.legacy_remote_generator import GeminiThesisGenerator
from src.core.workflow import ThesisWorkflow


class TestOptimalFixes(unittest.TestCase):
    def test_workflow_word_budget_matches_formal_range(self) -> None:
        chapters = ThesisWorkflow(init_generator=False)._get_default_chapters("行政管理")
        total_words = sum(chapter["word_count"] for chapter in chapters)
        max_chapter_words = max(chapter["word_count"] for chapter in chapters)

        self.assertGreaterEqual(total_words, 8000)
        self.assertLessEqual(total_words, 9000)
        self.assertLessEqual(max_chapter_words, 1600)

    def test_legacy_remote_generator_token_limit(self) -> None:
        mock_client = MagicMock()
        mock_client.generate.return_value = "Generated content."
        generator = GeminiThesisGenerator(mock_client)

        generator.generate_section(
            section_title="Test Chapter",
            section_requirements="Reqs",
            word_count=1000,
        )

        self.assertEqual(mock_client.generate.call_args.kwargs["max_tokens"], 2500)


if __name__ == "__main__":
    unittest.main()

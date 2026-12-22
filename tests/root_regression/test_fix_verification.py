"""正式字数预算、内容清理和 Word 标题结构的回归。"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.content_filter import ContentFilter
from src.core.docx_builder import DocxBuilder
from src.core.legacy_remote_generator import GeminiThesisGenerator
from src.core.workflow import ThesisWorkflow


class TestFixes(unittest.TestCase):
    def test_workflow_word_counts_match_production_budget(self) -> None:
        chapters = ThesisWorkflow(init_generator=False)._get_default_chapters("行政管理")
        counts = {chapter["title"]: chapter["word_count"] for chapter in chapters}

        self.assertEqual(sum(counts.values()), 8000)
        self.assertEqual(counts["绪论"], 1500)
        self.assertEqual(counts["制度基础、概念界定与理论框架"], 1000)
        self.assertEqual(counts["案例运行现状"], 1150)
        self.assertEqual(counts["案例治理中的主要问题"], 1100)
        self.assertEqual(counts["主要问题的成因分析"], 1100)
        self.assertEqual(counts["协同治理的完善路径"], 1450)
        self.assertEqual(counts["结论"], 700)

    def test_markdown_cleaning_removes_line_level_markers(self) -> None:
        dirty_text = "**Bold** and *Italic*\n## Header\n> Quote\n`Code`"
        clean_text = ContentFilter.clean_markdown_symbols(dirty_text)

        self.assertNotIn("**", clean_text)
        self.assertNotIn("##", clean_text)
        self.assertNotIn(">", clean_text)
        self.assertNotIn("`", clean_text)
        self.assertIn("Bold", clean_text)
        self.assertIn("Header", clean_text)

    def test_legacy_remote_generator_self_heals_invalid_word_count(self) -> None:
        client = GeminiThesisGenerator(MagicMock())
        client.client.generate = MagicMock(return_value="Generated content.")

        client.generate_section(
            "Title",
            "Reqs",
            context="Context",
            word_count="Long text context string that is definitely not a number",
        )

        self.assertEqual(client.client.generate.call_args.kwargs["max_tokens"], 3750)

    def test_docx_builder_heading_enforcement(self) -> None:
        builder = DocxBuilder()
        builder.add_content("## Section A\nText A\n\n（一）Section B\nText B")
        headings = [
            paragraph.text
            for paragraph in builder.doc.paragraphs
            if paragraph.style.name == "Heading 2"
        ]

        self.assertTrue(any("Section A" in text for text in headings))
        self.assertTrue(any("Section B" in text for text in headings))
        self.assertTrue(all("#" not in text for text in headings))


if __name__ == "__main__":
    unittest.main()

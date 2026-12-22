"""历史兼容入口与真实 Word 标题解析的回归。"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.docx_builder import DocxBuilder
from src.core.legacy_remote_generator import GeminiThesisGenerator


class TestFixes(unittest.TestCase):
    def test_legacy_remote_generator_handles_invalid_word_count(self) -> None:
        client = GeminiThesisGenerator(MagicMock())
        client.client.generate = MagicMock(return_value="Generated content.")

        result = client.generate_section(
            section_title="Title",
            section_requirements="Reqs",
            context="Context",
            word_count="Long text context string that is definitely not a number",
        )

        self.assertTrue(result.startswith("Generated content."))
        self.assertEqual(client.client.generate.call_args.kwargs["max_tokens"], 3750)

    def test_docx_builder_heading_enforcement(self) -> None:
        builder = DocxBuilder()
        builder.add_content(
            """
            ## Section A
            Text A

            （一）Section B
            Text B

            ### Subsection C
            Text C

            1. Subsection D
            Text D
            """
        )

        headings = {
            paragraph.text: paragraph.style.name
            for paragraph in builder.doc.paragraphs
            if paragraph.style.name.startswith("Heading")
        }
        self.assertTrue(any("Section A" in text and style == "Heading 2" for text, style in headings.items()))
        self.assertTrue(any("Section B" in text and style == "Heading 2" for text, style in headings.items()))
        self.assertTrue(any("Subsection C" in text and style == "Heading 3" for text, style in headings.items()))
        self.assertTrue(any("Subsection D" in text and style == "Heading 3" for text, style in headings.items()))
        self.assertTrue(all("#" not in text for text in headings))


if __name__ == "__main__":
    unittest.main()

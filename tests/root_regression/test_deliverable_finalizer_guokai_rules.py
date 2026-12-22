from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import tempfile
import unittest
from pathlib import Path

from docx import Document

from src.core.deliverable_finalizer import (
    _extract_proposal_chapter_titles,
    _normalize_reference_order_by_body_citations,
    _seed_body_citations_from_reference_page,
)


class DeliverableFinalizerGuokaiRuleTests(unittest.TestCase):
    def test_extract_proposal_chapter_titles(self) -> None:
        outline = """
一、绪论
（一）研究背景与意义
二、理论基础与文献综述
（一）相关理论基础
三、现状与问题分析
        """.strip()
        self.assertEqual(
            _extract_proposal_chapter_titles(outline),
            ["绪论", "理论基础与文献综述", "现状与问题分析"],
        )

    def test_extract_proposal_chapter_titles_filters_progress_and_duplicates(self) -> None:
        outline = """
论文工作进度安排
一、绪论：研究背景与设计
二、相关概念与理论基础
三、现状与问题分析
四、对策建议
五、结论与展望
一、绪论：研究背景与设计
二、相关概念与理论基础
三、现状与问题分析
四、对策建议
五、结论与展望
        """.strip()
        self.assertEqual(
            _extract_proposal_chapter_titles(outline),
            ["绪论：研究背景与设计", "相关概念与理论基础", "现状与问题分析", "对策建议", "结论与展望"],
        )

    def test_normalize_reference_order_by_body_citations(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            docx_path = Path(temp_dir) / "sample.docx"
            document = Document()
            document.add_paragraph("一、绪论", style="Heading 1")
            document.add_paragraph("第一处引用先出现[2]。")
            document.add_paragraph("第二处引用随后出现[1]。")
            document.add_paragraph("参考文献", style="Heading 1")
            document.add_paragraph("[1] 第一条文献。")
            document.add_paragraph("[2] 第二条文献。")
            document.add_paragraph("[3] 第三条文献。")
            document.save(str(docx_path))

            payload = _normalize_reference_order_by_body_citations(
                docx_path,
                school_profile="guokai_default",
            )

            self.assertTrue(payload.get("available"))
            self.assertEqual(payload.get("cited_numbers"), [2, 1])
            rebuilt = Document(str(docx_path))
            texts = [str(p.text or "").strip() for p in rebuilt.paragraphs if str(p.text or "").strip()]
            self.assertIn("第一处引用先出现[1]。", texts)
            self.assertIn("第二处引用随后出现[2]。", texts)
            ref_index = texts.index("参考文献")
            self.assertEqual(
                texts[ref_index + 1 : ref_index + 3],
                ["[1] 第二条文献。", "[2] 第一条文献。"],
            )
            self.assertNotIn("[3] 第三条文献。", texts)

    def test_seed_body_citations_from_reference_page(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            docx_path = Path(temp_dir) / "seed.docx"
            document = Document()
            document.add_paragraph("一、绪论", style="Heading 1")
            document.add_paragraph("第一段用于说明研究背景和现实依据。")
            document.add_paragraph("第二段用于说明案例对象和分析视角。")
            document.add_paragraph("第三段用于说明问题表现和后续对策基础。")
            document.add_paragraph("参考文献", style="Heading 1")
            document.add_paragraph("[1] 第一条文献。")
            document.add_paragraph("[2] 第二条文献。")
            document.add_paragraph("[3] 第三条文献。")
            document.save(str(docx_path))

            payload = _seed_body_citations_from_reference_page(
                docx_path,
                school_profile="guokai_default",
            )

            self.assertTrue(payload.get("available"))
            self.assertTrue(payload.get("seeded"))
            rebuilt = Document(str(docx_path))
            body_texts = [str(p.text or "").strip() for p in rebuilt.paragraphs[:4]]
            self.assertIn("[1]", body_texts[1])
            self.assertIn("[2]", body_texts[2])
            self.assertIn("[3]", body_texts[3])
            superscript_run_hits = 0
            for paragraph in rebuilt.paragraphs[:4]:
                for run in paragraph.runs:
                    if run.font.superscript is True and "[" in str(run.text or ""):
                        superscript_run_hits += 1
            self.assertGreaterEqual(superscript_run_hits, 3)


if __name__ == "__main__":
    unittest.main()


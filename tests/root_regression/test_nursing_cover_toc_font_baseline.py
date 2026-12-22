"""护理学论文封面题目与静态目录字体的版式回归。"""

from pathlib import Path

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from docx import Document
from docx.oxml.ns import qn

from src.core.deliverable_finalizer import _format_toc_paragraph
from src.core.word_modifier import WordModifier


class _Profile:
    toc_entry_line_spacing_mode = "multiple"


def test_static_toc_uses_regular_black_body_fonts_by_level() -> None:
    document = Document()
    first = document.add_paragraph()
    second = document.add_paragraph()

    _format_toc_paragraph(first, {"level": 1, "title": "一、绪论", "page_number": 1}, _Profile())
    _format_toc_paragraph(second, {"level": 2, "title": "（一）研究背景与意义", "page_number": 1}, _Profile())

    assert first.runs[0].font.size.pt == 12
    assert first.runs[0].bold is False
    assert first.runs[0]._element.rPr.rFonts.get(qn("w:eastAsia")) == "黑体"
    assert second.runs[0].font.size.pt == 12
    assert second.runs[0].bold is False
    assert second.runs[0]._element.rPr.rFonts.get(qn("w:eastAsia")) == "宋体"


def test_cover_title_fallback_style_keeps_songti_small_four() -> None:
    source = Path(__file__).resolve().parents[2] / "templates" / "guokaida_template.docx"
    document = Document(str(source))
    title_node = list(document.tables[0]._tbl.xpath(".//w:t"))[4]
    WordModifier._set_cover_title_text_node_style(object(), title_node)
    rpr = title_node.getparent().find(qn("w:rPr"))
    assert rpr is not None
    assert rpr.find(qn("w:sz")).get(qn("w:val")) == "24"
    assert rpr.find(qn("w:rFonts")).get(qn("w:eastAsia")) == "宋体"
    assert rpr.find(qn("w:b")) is None

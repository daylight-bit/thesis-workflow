"""正文目录与参考文献固定样式回归。"""

from pathlib import Path

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from docx import Document
from docx.oxml.ns import qn

from src.core.deliverable_finalizer import (
    _apply_reference_paragraph_layout,
    _format_toc_paragraph,
)
from src.core.document_verifier import (
    _inspect_reference_domestic_chinese_only,
    _inspect_reference_layout,
)
from src.core.format_profiles import resolve_school_format_profile


def test_toc_matches_xie_fengli_indent_tab_and_level_fonts() -> None:
    document = Document()
    paragraphs = [document.add_paragraph() for _ in range(3)]
    profile = resolve_school_format_profile("guokai_default")
    for level, paragraph in enumerate(paragraphs, start=1):
        _format_toc_paragraph(
            paragraph,
            {"level": level, "title": "目录测试", "page_number": level},
            profile,
        )
    assert round(paragraphs[0].paragraph_format.left_indent.cm, 2) == 0.00
    assert round(paragraphs[1].paragraph_format.left_indent.cm, 2) == 0.65
    assert round(paragraphs[2].paragraph_format.left_indent.cm, 2) == 1.30
    for paragraph in paragraphs:
        stop = list(paragraph.paragraph_format.tab_stops)[0]
        assert round(stop.position.cm, 2) == 15.20
        assert stop.leader.name == "DOTS"
        assert paragraph.runs[0].font.size.pt == 12
        assert paragraph.runs[0].bold is False
    assert paragraphs[0].runs[0]._element.rPr.rFonts.get(qn("w:eastAsia")) == "黑体"
    assert paragraphs[1].runs[0]._element.rPr.rFonts.get(qn("w:eastAsia")) == "宋体"


def test_reference_layout_and_domestic_rule() -> None:
    document = Document()
    document.add_paragraph("参考文献")
    paragraph = document.add_paragraph("[1] 教育部. 幼儿园保育教育质量评估指南[Z]. 2022.")
    profile = resolve_school_format_profile("guokai_default")
    _apply_reference_paragraph_layout(paragraph, profile)
    target = Path("reference_layout_test.docx")
    try:
        document.save(target)
        _inspect_reference_layout(target, profile)
    finally:
        if target.exists():
            target.unlink()
    details, payload = _inspect_reference_domestic_chinese_only(
        ["参考文献", "[1] 教育部. 幼儿园保育教育质量评估指南[Z]. 2022."], profile
    )
    assert payload["offenders"] == []
    assert "中文国内" in details


def test_reference_domestic_rule_rejects_english_entry() -> None:
    profile = resolve_school_format_profile("guokai_default")
    try:
        _inspect_reference_domestic_chinese_only(
            ["参考文献", "[1] Smith, John. Inventory Management[J]. Journal, 2024."],
            profile,
        )
    except AssertionError as exc:
        assert "英文" in str(exc)
    else:
        raise AssertionError("英文参考文献必须被中文国内来源门禁阻断")

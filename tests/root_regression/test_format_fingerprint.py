from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from src.core.format_fingerprint import aggregate_format_fingerprints, extract_format_fingerprint
from src.tools.analyze_reference_samples import inspect


def _tab(paragraph, *, position: str = "9000", leader: str = "dot") -> None:
    tabs = paragraph._p.get_or_add_pPr().find(qn("w:tabs"))
    if tabs is None:
        tabs = OxmlElement("w:tabs")
        paragraph._p.get_or_add_pPr().append(tabs)
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "right")
    tab.set(qn("w:leader"), leader)
    tab.set(qn("w:pos"), position)
    tabs.append(tab)


def _build_sample(path: Path) -> None:
    document = Document()
    cover = document.add_table(rows=5, cols=2)
    cover.cell(0, 0).text = "学号"
    cover.cell(0, 1).text = "0001"
    cover.cell(1, 0).text = "姓名"
    cover.cell(1, 1).text = "测试"
    cover.cell(2, 0).text = "专业"
    cover.cell(2, 1).text = "行政管理"
    cover.cell(3, 0).text = "题目"
    cover.cell(3, 1).text = "样稿格式测试"
    cover.cell(4, 0).text = "指导教师"
    cover.cell(4, 1).text = "教师"

    toc = document.add_paragraph("一、绪论\t1")
    _tab(toc)
    toc.style = document.styles["Normal"]

    heading = document.add_paragraph("一、绪论")
    heading.style = document.styles["Heading 1"]
    heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    heading.runs[0].font.name = "黑体"
    heading.runs[0]._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "黑体")
    heading.runs[0].font.size = Pt(16)
    document.add_paragraph("这是用于验证版式指纹的正文段落。")
    document.add_page_break()
    document.add_paragraph("参考文献", style="Heading 1")
    document.add_paragraph("[1] 测试参考文献[J]. 测试期刊, 2025(01): 1-2.")
    document.save(str(path))


def test_format_fingerprint_extracts_roles_tabs_cover_and_reference_baseline() -> None:
    with TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "sample.docx"
        _build_sample(path)
        report = extract_format_fingerprint(path)

        assert report["privacy"]["stores_body_text"] is False
        assert report["cover"]["first_table"]["rows"] == 5
        assert report["cover"]["first_table"]["max_columns"] == 2
        assert report["toc"]["entry_count"] == 1
        assert report["toc"]["leader_modes"] == ["dot"]
        assert report["references"]["entry_count"] == 1
        assert report["references"]["superscript_entry_count"] == 0
        assert "heading1" in report["role_baseline"]


def test_sample_analyzer_includes_format_fingerprint() -> None:
    with TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "sample.docx"
        _build_sample(path)
        report = inspect(path)

        assert report["format_fingerprint"]["cover"]["first_table"]["max_columns"] == 2
        assert report["format_fingerprint"]["privacy"]["stores_personal_information"] is False


def test_format_fingerprint_aggregation_keeps_common_cover_shape_only() -> None:
    with TemporaryDirectory() as temp_dir:
        first = Path(temp_dir) / "first.docx"
        second = Path(temp_dir) / "second.docx"
        _build_sample(first)
        _build_sample(second)
        report = aggregate_format_fingerprints(
            [extract_format_fingerprint(first), extract_format_fingerprint(second)]
        )

        assert report["available"] is True
        assert report["sample_count"] == 2
        assert report["cover"]["rows"] == 5
        assert report["cover"]["max_columns"] == 2
        assert "样稿格式测试" not in str(report)


if __name__ == "__main__":
    test_format_fingerprint_extracts_roles_tabs_cover_and_reference_baseline()
    test_sample_analyzer_includes_format_fingerprint()
    test_format_fingerprint_aggregation_keeps_common_cover_shape_only()
    print("test_format_fingerprint: PASS")

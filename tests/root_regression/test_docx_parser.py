from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.core.docx_parser import quick_parse_docx


def _append_field(run, instruction: str) -> None:
    fld_char_begin = OxmlElement("w:fldChar")
    fld_char_begin.set(qn("w:fldCharType"), "begin")

    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = instruction

    fld_char_separate = OxmlElement("w:fldChar")
    fld_char_separate.set(qn("w:fldCharType"), "separate")

    fld_char_end = OxmlElement("w:fldChar")
    fld_char_end.set(qn("w:fldCharType"), "end")

    run._element.append(fld_char_begin)
    run._element.append(instr_text)
    run._element.append(fld_char_separate)
    run._element.append(fld_char_end)


def _set_section_page_number_start(section, start: int = 1) -> None:
    page_number_type = OxmlElement("w:pgNumType")
    page_number_type.set(qn("w:start"), str(start))
    section._sectPr.append(page_number_type)


def _set_paragraph_style_id(paragraph, style_id: str) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_style = p_pr.find(qn("w:pStyle"))
    if p_style is None:
        p_style = OxmlElement("w:pStyle")
        p_pr.append(p_style)
    p_style.set(qn("w:val"), style_id)


def _build_sample_docx(path: Path) -> None:
    document = Document()
    document.core_properties.title = "示例论文"
    document.core_properties.author = "测试作者"

    document.add_heading("一、绪论", level=1)
    document.add_paragraph("这是绪论正文，用于验证轻量 Word 解析结果。")
    document.add_heading("（一）研究背景", level=2)
    document.add_paragraph("这里是研究背景内容。")

    toc_title = document.add_paragraph()
    toc_title.add_run("目 录")
    toc_field_paragraph = document.add_paragraph()
    _append_field(toc_field_paragraph.add_run(), 'TOC \\o "1-3" \\h \\z \\u')
    toc_reference_entry = document.add_paragraph("参考文献 4")
    _set_paragraph_style_id(toc_reference_entry, "TOC1")

    body_section = document.add_section(WD_SECTION_START.NEW_PAGE)
    body_section.footer.is_linked_to_previous = False
    footer_paragraph = body_section.footer.paragraphs[0]
    _append_field(footer_paragraph.add_run(), "PAGE")
    _set_section_page_number_start(body_section, start=1)

    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "指标"
    table.cell(0, 1).text = "数值"
    table.cell(1, 0).text = "样本量"
    table.cell(1, 1).text = "120"

    document.add_page_break()
    document.add_heading("参考文献", level=1)
    document.add_paragraph("[1] 示例参考文献[J]. 测试期刊, 2024(01): 1-5.")

    document.save(str(path))


def main() -> None:
    with TemporaryDirectory() as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        _build_sample_docx(docx_path)

        parsed = quick_parse_docx(docx_path)

        assert parsed.title == "示例论文"
        assert parsed.creator == "测试作者"
        assert parsed.heading_count >= 2
        assert parsed.table_count == 1
        assert parsed.paragraph_count >= 7
        assert any(heading.text == "一、绪论" and heading.level == 1 for heading in parsed.headings)
        assert any(heading.text == "（一）研究背景" and heading.level == 2 for heading in parsed.headings)
        assert "[表格1]" in parsed.import_text
        assert "指标 | 数值" in parsed.import_text
        assert "# 一、绪论" in parsed.import_text
        assert "## （一）研究背景" in parsed.import_text
        assert all(heading.text != "参考文献 4" for heading in parsed.headings)
        assert parsed.has_toc_field is True
        assert parsed.toc_field_count >= 1
        assert parsed.page_number_field_count >= 1
        assert parsed.section_count >= 2
        assert parsed.page_break_count >= 1
        assert parsed.has_reference_page_break_before_title is True
        assert 1 in parsed.page_number_start_values

    print("test_docx_parser: PASS")


def test_static_toc_mode_excludes_visible_toc_entries_from_headings() -> None:
    with TemporaryDirectory() as temp_dir:
        docx_path = Path(temp_dir) / "static_toc.docx"
        document = Document()
        document.add_paragraph("目录")
        document.add_paragraph("一、绪论\t1")
        document.add_paragraph("（一）研究背景\t1")
        document.add_paragraph("摘要")
        document.add_paragraph("这是一段摘要内容。")
        document.add_paragraph("一、绪论", style="Heading 1")
        document.add_paragraph("这是绪论正文。")
        document.add_paragraph("（一）研究背景", style="Heading 2")
        document.add_paragraph("这是研究背景正文。")
        document.save(str(docx_path))

        parsed = quick_parse_docx(docx_path)

        assert parsed.static_toc_mode is True
        assert parsed.static_toc_entry_count >= 2
        heading_texts = [heading.text for heading in parsed.headings]
        assert heading_texts.count("一、绪论") == 1
        assert heading_texts.count("（一）研究背景") == 1
        assert "# 一、绪论" in parsed.import_text
        assert "一、绪论\t1" not in parsed.import_text


def test_parenthesized_arabic_heading_defaults_to_level4() -> None:
    with TemporaryDirectory() as temp_dir:
        docx_path = Path(temp_dir) / "heading4_fallback.docx"
        document = Document()
        document.add_paragraph("一、绪论", style="Heading 1")
        document.add_paragraph("（一）研究方法", style="Heading 2")
        document.add_paragraph("（1）文献分析法")
        document.add_paragraph("文献分析法对应的正文。")
        document.save(str(docx_path))

        parsed = quick_parse_docx(docx_path)

        assert any(
            heading.text == "（1）文献分析法" and heading.level == 4
            for heading in parsed.headings
        )


if __name__ == "__main__":
    test_static_toc_mode_excludes_visible_toc_entries_from_headings()
    test_parenthesized_arabic_heading_defaults_to_level4()
    main()


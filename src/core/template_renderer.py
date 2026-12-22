# -*- coding: utf-8 -*-
"""
模板驱动 Word 渲染器。

当前国开论文主链要求：
1. docxtpl 只能从官方同构模板 guokaida_template.docx 派生。
2. 封面、目录、摘要和分节结构保留官方模板骨架。
3. 正文通过子文档插入，避免继续依赖旧范文裁切链路。
"""

from __future__ import annotations

from copy import deepcopy
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Dict, Optional
import zipfile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docxtpl import DocxTemplate

from .format_profiles import resolve_school_format_profile
from .guokai_template_policy import (
    build_docxtpl_cache_metadata,
    build_layout_template_info,
    get_guokai_docxtpl_template_path,
    get_guokai_official_template_path,
    read_docxtpl_cache_metadata,
    write_docxtpl_cache_metadata,
)
from .optional_features import detect_optional_features


def _remove_paragraph(paragraph) -> None:
    element = paragraph._element
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


def _compact_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _display_front_title(title: str, spaced: bool) -> str:
    resolved = str(title or "").strip()
    if not resolved:
        return ""
    return " ".join(resolved) if spaced else resolved


def _normalize_rendered_front_titles(docx_path: Path, profile) -> None:
    document = Document(str(docx_path))
    toc_target = _display_front_title(
        str(getattr(profile, "toc_title", "") or "目录"),
        bool(getattr(profile, "toc_title_spaced", False)),
    )
    abstract_target = _display_front_title(
        str(getattr(profile, "abstract_title", "") or "摘要"),
        bool(getattr(profile, "abstract_title_spaced", False)),
    )
    toc_compact = _compact_text(getattr(profile, "toc_title", "") or "目录")
    abstract_compact = _compact_text(getattr(profile, "abstract_title", "") or "摘要")

    changed = False
    for paragraph in document.paragraphs:
        text = str(paragraph.text or "").strip()
        if not text:
            continue
        compact = _compact_text(text)
        if compact == toc_compact and text != toc_target:
            paragraph.text = toc_target
            changed = True
            continue
        if compact == abstract_compact and text != abstract_target:
            paragraph.text = abstract_target
            changed = True

    if changed:
        document.save(str(docx_path))


def ensure_guokai_docxtpl_template() -> Path:
    """确保国开 docxtpl 模板存在，且来源只能是官方同构模板。"""
    output_path = get_guokai_docxtpl_template_path()
    source_path = get_guokai_official_template_path()
    expected_metadata = build_docxtpl_cache_metadata(source_template_path=source_path)

    if output_path.exists():
        try:
            metadata = read_docxtpl_cache_metadata()
            with zipfile.ZipFile(output_path) as archive:
                document_xml = archive.read("word/document.xml")
            xml_text = document_xml.decode("utf-8", errors="ignore")
            if (
                metadata == expected_metadata
                and "{{ branch_school }}" in xml_text
                and "{{p thesis_body_subdoc }}" in xml_text
                and ">目录<" in xml_text
                and ">摘要<" in xml_text
            ):
                return output_path
        except Exception:
            pass

    if not source_path.exists():
        raise FileNotFoundError(f"未找到国开官方模板镜像：{source_path}")

    with TemporaryDirectory(prefix="guokai_docxtpl_") as temp_dir:
        draft_path = Path(temp_dir) / "template.docx"
        draft_path.write_bytes(source_path.read_bytes())

        document = Document(str(draft_path))
        table = document.tables[0]
        text_nodes = list(table._tbl.xpath(".//w:t"))
        replacements = {
            4: "{{ thesis_title }}",
            10: "{{ student_name }}",
            12: "{{ education_level }}",
            14: "{{ student_id }}",
            16: "{{ school_name }}",
            18: "{{ major }}",
            21: "{{ branch_school }}",
            23: "{{ advisor }}",
            25: "{{ learning_center }}",
        }
        for index, value in replacements.items():
            if index < len(text_nodes):
                text_nodes[index].text = value

        paragraphs = document.paragraphs
        if len(paragraphs) < 11:
            raise RuntimeError("国开官方模板结构异常，无法生成 docxtpl 模板。")
        paragraphs[1].text = "目录"
        paragraphs[5].text = "摘要"
        paragraphs[6].text = "{{ abstract_cn }}"
        paragraphs[8].text = "关键词：{{ keywords_cn }}"

        for paragraph in list(document.paragraphs[10:]):
            _remove_paragraph(paragraph)
        placeholder_paragraph = document.add_paragraph()
        placeholder_paragraph.style = document.styles["Normal"]
        placeholder_paragraph.add_run("{{p thesis_body_subdoc }}")

        document.save(str(draft_path))
        output_path.write_bytes(draft_path.read_bytes())
        write_docxtpl_cache_metadata(expected_metadata)

    return output_path


def _append_page_field(paragraph) -> None:
    run = paragraph.add_run()
    fld_char_begin = OxmlElement("w:fldChar")
    fld_char_begin.set(qn("w:fldCharType"), "begin")
    run._r.append(fld_char_begin)

    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = " PAGE "
    run._r.append(instr_text)

    fld_char_separate = OxmlElement("w:fldChar")
    fld_char_separate.set(qn("w:fldCharType"), "separate")
    run._r.append(fld_char_separate)

    fld_char_end = OxmlElement("w:fldChar")
    fld_char_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char_end)


def _set_page_number_start(section, *, start: int, number_format: str) -> None:
    section_properties = section._sectPr
    existing = section_properties.find(qn("w:pgNumType"))
    if existing is not None:
        section_properties.remove(existing)
    page_number_type = OxmlElement("w:pgNumType")
    page_number_type.set(qn("w:start"), str(max(1, int(start or 1))))
    if str(number_format or "").strip():
        page_number_type.set(qn("w:fmt"), str(number_format).strip())
    section_properties.append(page_number_type)


def _clear_story_part(story_part) -> None:
    element = story_part._element
    for child in list(element):
        element.remove(child)


def _set_page_footer(section, *, enabled: bool, alignment: str) -> None:
    section.footer.is_linked_to_previous = False
    _clear_story_part(section.footer)
    if not enabled:
        section.footer.add_paragraph()
        return
    paragraph = section.footer.add_paragraph()
    paragraph.alignment = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
    }.get(str(alignment or "").strip().lower(), WD_ALIGN_PARAGRAPH.CENTER)
    _append_page_field(paragraph)


def _insert_section_break_before(paragraph, document: Document) -> None:
    """在正文首个一级标题前插入分节，保留官方页面设置。"""
    section_paragraph = OxmlElement("w:p")
    paragraph_properties = OxmlElement("w:pPr")
    section_properties = deepcopy(document.sections[-1]._sectPr)
    for tag in ("w:headerReference", "w:footerReference"):
        for child in list(section_properties.findall(qn(tag))):
            section_properties.remove(child)
    section_type = section_properties.find(qn("w:type"))
    if section_type is None:
        section_type = OxmlElement("w:type")
        section_properties.append(section_type)
    section_type.set(qn("w:val"), "nextPage")
    paragraph_properties.append(section_properties)
    section_paragraph.append(paragraph_properties)
    paragraph._p.addprevious(section_paragraph)


def _ensure_rendered_sections_and_page_numbers(docx_path: Path, profile) -> None:
    """补齐 docxtpl 子文档不会自动产生的正文分节与页码域。"""
    document = Document(str(docx_path))
    body_heading = next(
        (
            paragraph
            for paragraph in document.paragraphs
            if str(getattr(paragraph.style, "name", "") or "").strip().lower() == "heading 1"
            and _compact_text(paragraph.text) not in {"参考文献", "附录"}
        ),
        None,
    )
    if body_heading is None:
        raise RuntimeError("docxtpl 渲染结果缺少正文一级标题，无法建立正文页码分节。")

    if len(document.sections) < 3:
        _insert_section_break_before(body_heading, document)
        document.save(str(docx_path))
        document = Document(str(docx_path))
    if len(document.sections) < 3:
        raise RuntimeError("docxtpl 渲染后未形成封面、前置页和正文三个分节。")

    cover_section = document.sections[0]
    front_section = document.sections[-2]
    body_section = document.sections[-1]
    _set_page_footer(cover_section, enabled=False, alignment="center")
    _set_page_number_start(
        front_section,
        start=int(getattr(profile, "thesis_front_matter_page_number_start", 1) or 1),
        number_format=str(getattr(profile, "thesis_front_matter_page_number_format", "upperRoman") or "upperRoman"),
    )
    _set_page_footer(
        front_section,
        enabled=bool(getattr(profile, "thesis_front_matter_has_page_number", False)),
        alignment=str(getattr(profile, "body_page_number_alignment", "center") or "center"),
    )
    _set_page_number_start(
        body_section,
        start=int(getattr(profile, "thesis_body_page_number_start", 1) or 1),
        number_format=str(getattr(profile, "body_page_number_format", "decimal") or "decimal"),
    )
    _set_page_footer(
        body_section,
        enabled=bool(getattr(profile, "thesis_body_page_number_enabled", True)),
        alignment=str(getattr(profile, "body_page_number_alignment", "center") or "center"),
    )
    document.save(str(docx_path))


def render_thesis_with_template(
    *,
    thesis_title: str,
    student_name: str,
    student_id: str,
    major: str,
    advisor: str,
    abstract_cn: str,
    keywords_cn: str,
    school_profile,
    body_builder,
    output_path: str | Path,
    branch_school: str = "",
    college_name: str = "",
    learning_center: str = "",
    education_level: str = "",
    populate_body_callback: Optional[Callable[[object], None]] = None,
) -> Path:
    """
    用官方模板渲染国开论文。
    body_builder 负责往子文档中写入正文与参考文献。
    """
    features = detect_optional_features()
    if not features.template_rendering_enabled:
        raise RuntimeError("当前环境缺少 docxtpl/docxcompose，无法使用模板驱动渲染。")

    profile = resolve_school_format_profile(school_profile)
    template_path = ensure_guokai_docxtpl_template()
    template = DocxTemplate(str(template_path))
    subdoc = template.new_subdoc()
    body_builder.doc = subdoc.subdocx
    if populate_body_callback is not None:
        populate_body_callback(body_builder)

    context: Dict[str, object] = {
        "thesis_title": str(thesis_title or "").strip(),
        "student_name": str(student_name or "").strip(),
        "student_id": str(student_id or "").strip(),
        "major": str(major or "").strip(),
        "advisor": str(advisor or "").strip(),
        "abstract_cn": str(abstract_cn or "").strip(),
        "keywords_cn": str(keywords_cn or "").strip(),
        "school_name": str(getattr(profile, "thesis_college_default", "") or getattr(profile, "school_name", "") or "").strip(),
        "branch_school": str(branch_school or "").strip(),
        "college_name": str(college_name or "").strip(),
        "learning_center": str(learning_center or "").strip(),
        "education_level": str(education_level or "").strip() or "本科",
        "thesis_body_subdoc": subdoc,
    }
    template.render(context)

    resolved_path = Path(output_path).expanduser().resolve()
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    template.save(str(resolved_path))
    _normalize_rendered_front_titles(resolved_path, profile)
    _ensure_rendered_sections_and_page_numbers(resolved_path, profile)
    body_builder.layout_template_info = build_layout_template_info(
        profile=profile,
        layout_template_mode="official_docxtpl",
        runtime_template_path=template_path,
        legacy_reference_sample_used=False,
    )
    return resolved_path


def clone_reference_style_doc_for_pandoc() -> Optional[Path]:
    """Pandoc reference-doc 也统一返回国开官方模板镜像。"""
    candidate = get_guokai_official_template_path()
    if candidate.exists():
        return candidate
    return None

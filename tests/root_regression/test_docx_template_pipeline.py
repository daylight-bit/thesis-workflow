# -*- coding: utf-8 -*-
"""论文模板链路最小回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import zipfile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm
from lxml import etree

from src.core.document_verifier import build_document_verification_report
from src.core.docx_builder import DocxBuilder
from src.core.docx_parser import quick_parse_docx
from src.core.guokai_template_policy import (
    GUOKAI_OFFICIAL_TEMPLATE_NAME,
    get_guokai_docxtpl_meta_path,
    get_guokai_official_template_path,
)
from src.core.template_renderer import ensure_guokai_docxtpl_template
from src.core.workflow import ThesisConfig, ThesisWorkflow


WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
EXPECTED_ARTIFACT_KEYS = {
    "run_summary_path",
    "reference_pool_path",
    "style_lint_report_path",
    "docx_verification_path",
    "render_validation_path",
    "citation_alignment_report_path",
    "semantic_model_path",
    "revision_report_path",
    "memory_ingest_report_path",
    "spec_promotion_report_path",
    "trellis_task_snapshot_path",
    "task_package_path",
    "material_manifest_path",
    "document_spec_path",
    "task_state_path",
}


def _extract_document_xml_text(docx_path: Path) -> str:
    """直接读取 document.xml 的纯文本，避免 python-docx 无法完整展开复杂嵌套封面表格。"""
    with zipfile.ZipFile(docx_path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    text_nodes = root.xpath("//w:t/text()", namespaces=WORD_NS)
    return "\n".join(text_nodes)


def _first_table_shape(docx_path: Path) -> list[int]:
    parsed = quick_parse_docx(docx_path)
    if not parsed.tables:
        return []
    return [len(row) for row in parsed.tables[0].rows]


def _sample_thesis_config() -> ThesisConfig:
    chapters = [
        {"title": "一、绪论"},
        {"title": "二、现状分析"},
        {"title": "三、优化路径"},
        {"title": "四、结论"},
    ]
    sections = {
        "一、绪论": "本文围绕论文模板链路进行说明[1]。\n\n（一）研究背景\n模板样式需要稳定继承，并保证正文引用序号按学校规范以上标形式呈现[2]。",
        "二、现状分析": "当前项目已经支持按学校档案加载模板，并根据正文内容生成论文，同时控制参考文献与正文引用顺序一致[3]。",
        "三、优化路径": "通过统一 profile、输出命名和自动验收报告，文档链路可以形成闭环，并减少人工排版返工[4]。",
        "四、结论": "模板作为样式来源时，应当保留分节和样式，同时清空正文后再写入新内容，确保最终成品满足国开排版要求[5]。",
    }
    config = ThesisConfig(
        title="论文模板链路闭环验证",
        topic="论文模板链路闭环验证",
        major="行政管理",
        author="测试学生",
        student_id="TEST2026001",
        supervisor="测试导师",
        college="贵港开放大学",
        chapters=chapters,
        sections=sections,
        abstract_cn=(
            "本文针对论文模板链路的样式继承、正文清空和最终落盘过程进行验证，"
            "重点确认学校格式档案能够驱动模板选择，模板正文被正确清理后，"
            "系统仍可稳定写入封面、目录、摘要、章节正文与参考文献，"
            "从而保证后续论文生成流程具备可维护性与可复用性。"
        ),
        keywords_cn=["模板", "论文", "Word", "自动验收", "格式档案"],
        references=[
            "[1] 测试参考文献一[J]. 测试学刊, 2024(01): 1-5.",
            "[2] 测试参考文献二[J]. 测试学刊, 2024(02): 6-10.",
            "[3] 测试参考文献三[J]. 测试学刊, 2024(03): 11-15.",
            "[4] 测试参考文献四[J]. 测试学刊, 2024(04): 16-20.",
            "[5] 测试参考文献五[J]. 测试学刊, 2024(05): 21-25.",
        ],
        school_profile="guokai_default",
    )
    setattr(config, "branch_school", "广西开放大学")
    setattr(config, "learning_center", "桂平市学习中心")
    setattr(config, "reference_source_note", "参考文献来源：全自动抓取。")
    setattr(config, "extra_document_note", "本次使用全自动抓取流程生成。")
    return config


def test_create_thesis_builder_from_profile() -> None:
    builder = DocxBuilder.create_thesis_builder(profile="guokai_default")
    """
    assert len(builder.doc.sections) >= 1, "模板分节信息未保留"
    assert getattr(builder, "_guokai_reference_sample_mode", False) is False, "国开默认 builder 不应再进入旧范文 sample mode"
        assert len(builder.doc.tables) >= 1, "国开范文模板未保留封面表格"
        assert len(builder.doc.paragraphs) >= 9, "国开范文模板未保留前置页段落"
    else:
        assert len(builder.doc.paragraphs) == 0, "模板正文清空后仍残留段落"

    """
    assert len(builder.doc.sections) >= 1, "模板分节信息未保留"
    assert getattr(builder, "_guokai_reference_sample_mode", False) is False, "国开默认 builder 不应再进入旧范文 sample mode"
    assert len(builder.doc.paragraphs) == 0, "官方模板清空正文后仍残留段落"
    assert builder.layout_template_info.get("layout_template_source") == GUOKAI_OFFICIAL_TEMPLATE_NAME
    assert builder.layout_template_info.get("legacy_reference_sample_used") is False

    with TemporaryDirectory(prefix="docx_builder_test_") as temp_dir:
        output_path = Path(temp_dir) / "builder_output.docx"
        builder.doc.add_paragraph("模板链路测试")
        saved_path = builder.save_to_path(output_path)
        assert saved_path.exists(), f"DocxBuilder 未成功保存文档: {saved_path}"
        parsed = quick_parse_docx(saved_path)
        assert parsed.nonempty_paragraph_count >= 1, "保存后的模板文档未识别到正文段落"


def test_guokai_official_template_matches_user_baseline_when_available() -> None:
    external_template = Path(r"F:\Data Set\（非学位）国家开放大学本科毕业论文排版装订样式.docx")
    if not external_template.exists():
        return

    local_template = get_guokai_official_template_path()
    assert local_template.exists(), "仓库内缺少国开官方同构模板"

    external_parsed = quick_parse_docx(external_template)
    local_parsed = quick_parse_docx(local_template)

    assert local_parsed.table_count == external_parsed.table_count
    assert local_parsed.section_count == external_parsed.section_count
    assert local_parsed.toc_field_count == external_parsed.toc_field_count
    assert local_parsed.page_number_field_count == external_parsed.page_number_field_count
    assert local_parsed.has_reference_page_break_before_title == external_parsed.has_reference_page_break_before_title
    assert _first_table_shape(local_template) == _first_table_shape(external_template)


def test_guokai_docxtpl_template_uses_official_template_metadata() -> None:
    template_path = ensure_guokai_docxtpl_template()
    metadata_path = get_guokai_docxtpl_meta_path()
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))

    assert template_path.exists(), "docxtpl 模板未生成"
    assert metadata.get("source_template") == GUOKAI_OFFICIAL_TEMPLATE_NAME
    assert metadata.get("toc_delivery_mode") == "static_sync"
    assert metadata.get("template_version"), "docxtpl 模板缓存缺少版本信息"


def test_workflow_build_document_with_profile_template() -> None:
    workflow = ThesisWorkflow(init_generator=False)
    thesis_config = _sample_thesis_config()

    with TemporaryDirectory(prefix="workflow_build_test_") as temp_dir:
        output_path = Path(temp_dir) / "workflow_output.docx"
        saved_path = workflow._build_document(thesis_config, output_path=output_path)
        assert thesis_config.layout_template_info.get("layout_template_source") == GUOKAI_OFFICIAL_TEMPLATE_NAME
        assert thesis_config.layout_template_info.get("legacy_reference_sample_used") is False

        assert saved_path.exists(), f"Workflow 未成功输出论文文档: {saved_path}"
        full_text = _extract_document_xml_text(saved_path)
        assert thesis_config.author in full_text, "输出文档缺少学生姓名"
        assert thesis_config.title in full_text, "输出文档缺少论文题目"
        assert "参考文献" in full_text, "输出文档缺少参考文献章节"
        assert "参考文献来源" not in full_text, "最终论文不应写入参考文献来源说明"
        assert "生成说明" not in full_text, "最终论文不应追加生成说明章节"
        assert "全自动抓取" not in full_text, "最终论文不应暴露系统生成过程"
        assert "错误!未定义书签" not in full_text, "输出文档目录仍残留旧书签错误文本"
        assert "Error! Bookmark not defined" not in full_text, "输出文档目录仍残留英文书签错误文本"

        parsed = quick_parse_docx(saved_path)
        assert parsed.has_toc_field is True, "输出文档缺少自动目录域"
        assert parsed.page_number_field_count >= 2, "输出文档缺少前置页和正文页码域"
        assert parsed.section_count >= 3, "输出文档未形成封面、前置页和正文分节"
        assert parsed.page_number_start_values.count(1) >= 2, "输出文档未正确设置前置页和正文页码起始值"
        assert parsed.has_reference_page_break_before_title is True, "参考文献未检测到另起一页"

        report = build_document_verification_report(
            saved_path,
            student_name=thesis_config.author,
            thesis_title=thesis_config.title,
            chapter_titles=[chapter["title"] for chapter in thesis_config.chapters],
            qualified_reference_count=len(thesis_config.references),
            abstract_source="test",
            include_summary_consistency=False,
            school_profile=thesis_config.school_profile,
            cover_metadata={
                "student_name": thesis_config.author,
                "student_id": thesis_config.student_id,
                "thesis_title": thesis_config.title,
                "major": thesis_config.major,
                "advisor": thesis_config.supervisor,
                "branch_school": "广西开放大学",
                "college": "广西开放大学",
                "learning_center": "桂平市学习中心",
                "school_name": "国家开放大学",
            },
            style_lint_report={"passed": True, "source": "test"},
            enforce_reference_only_cited=False,
            layout_template_info=thesis_config.layout_template_info,
        )
        check_status = {item["name"]: item["status"] for item in report["checks"]}
        # 这是不足一页正文的模板小样，不具备最终目录同步报告，也会故意
        # 触发“正文尾页过短”门禁；模板链回归只允许这两项失败。
        allowed_small_sample_failures = {"toc_visible_matches_body", "blank_numbered_page_absent"}
        unexpected_failures = {
            item["name"]
            for item in report["checks"]
            if item["status"] == "FAIL" and item["name"] not in allowed_small_sample_failures
        }
        assert not unexpected_failures, f"模板小样出现非预期验收失败: {unexpected_failures}"
        assert check_status["cover_metadata_complete"] == "PASS", "封面身份字段未完整写入"
        assert check_status["page_margins_compliant"] == "PASS", "官方页边距未正确继承"
        assert check_status["page_number_field_present"] == "PASS", "前置页或正文页码域缺失"
        assert check_status["page_number_formats"] == "PASS", "前置页或正文页码格式错误"
        assert check_status["body_paragraph_indent_compliant"] == "PASS", "正文首行缩进校验未通过"
        assert check_status["body_citation_superscript_compliant"] == "PASS", "正文引用上标校验未通过"
        assert check_status["reference_page_no_source_note"] == "PASS", "参考文献页存在来源说明或非编号说明文本"
        assert check_status["no_visible_generation_note"] == "PASS", "文档可见内容仍包含系统说明文本"
        assert check_status["reference_recency_compliant"] == "PASS", "参考文献近五年占比校验未通过"
        assert check_status["toc_result_error_absent"] == "PASS", "目录存在旧书签错误文本"


def test_workflow_generation_artifacts_use_unified_contract() -> None:
    workflow = ThesisWorkflow(init_generator=False)
    thesis_config = _sample_thesis_config()
    thesis_config.reference_pool_summary = {"total_count": len(thesis_config.references), "recent_ratio": 1.0}
    thesis_config.style_lint_report = {"passed": True, "source": "test"}
    thesis_config.docx_verification = {"overall_result": "PASS", "checks": []}
    thesis_config.render_validation = {"available": False, "passed": True}

    with TemporaryDirectory(prefix="workflow_artifact_test_") as temp_dir:
        output_path = Path(temp_dir) / "artifact_output.docx"
        saved_path = workflow._build_document(thesis_config, output_path=output_path)
        artifact_paths = workflow._write_generation_artifacts(
            thesis_config=thesis_config,
            output_path=saved_path,
            stage_summary={"document": {"status": "success"}},
        )
        assert set(artifact_paths.keys()) == EXPECTED_ARTIFACT_KEYS, "生成链 artifact 键名未统一"
        semantic_model = json.loads(Path(artifact_paths["semantic_model_path"]).read_text(encoding="utf-8"))
        revision_report = json.loads(Path(artifact_paths["revision_report_path"]).read_text(encoding="utf-8"))
        assert semantic_model["mode"] == "thesis"
        assert revision_report["available"] is False


def test_save_to_path_normalizes_body_indent_before_save() -> None:
    builder = DocxBuilder(profile="guokai_default")
    builder.start_body_section(page_number_start=1, enable_page_number=False)
    builder.doc.add_paragraph("1. 正文格式测试")

    paragraph = builder.doc.add_paragraph(
        "这是一个用于验证保存前正文段落首行缩进归正逻辑的测试段落，长度足够长，"
        "以便被识别为正文并在保存时自动应用国开论文要求的段落格式。"
    )
    paragraph.paragraph_format.first_line_indent = None
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.space_before = None
    paragraph.paragraph_format.space_after = None

    with TemporaryDirectory(prefix="docx_indent_fix_") as temp_dir:
        output_path = Path(temp_dir) / "indent_fixed.docx"
        saved_path = builder.save_to_path(output_path)

        reloaded = Document(str(saved_path))
        target_paragraph = next(
            item for item in reloaded.paragraphs
            if "这是一个用于验证保存前正文段落首行缩进归正逻辑的测试段落" in item.text
        )
        assert round(target_paragraph.paragraph_format.first_line_indent.cm, 2) == 0.74, "保存前未自动修正正文首行缩进"
        assert round(float(target_paragraph.paragraph_format.line_spacing), 1) == 1.5, "保存前未自动修正正文行距"


def test_heading3_uses_guokai_inline_title_layout() -> None:
    builder = DocxBuilder(profile="guokai_default")
    builder.start_body_section(page_number_start=1, enable_page_number=False)
    builder.add_heading3("新型城镇化")

    heading3 = next(paragraph for paragraph in builder.doc.paragraphs if paragraph.text.strip() == "1、新型城镇化")
    assert round(heading3.paragraph_format.left_indent.cm, 2) == 0.74, "三级标题整段左缩进未按国开版式生效"
    assert round(heading3.paragraph_format.first_line_indent.cm, 2) == 0.0, "三级标题不应再保留首行额外缩进"
    assert round(float(heading3.paragraph_format.line_spacing), 1) == 1.5, "三级标题行距未按国开版式生效"
    assert round(heading3.paragraph_format.space_before.pt, 1) == 0.0, "三级标题段前距未按国开版式生效"
    assert round(heading3.paragraph_format.space_after.pt, 1) == 0.0, "三级标题段后距未按国开版式生效"
    assert heading3.runs[0].font.bold is True, "三级标题未保持黑体加粗"


def test_profile_driven_layout_switches() -> None:
    profile = {
        "name": "layout_switch_profile",
        "display_name": "版式开关测试模板",
        "school_name": "测试大学",
        "toc_title_spaced": False,
        "toc_update_hint_enabled": False,
        "toc_page_break_after": False,
        "toc_title_alignment": "left",
        "toc_title_font_size_pt": 17.0,
        "toc_title_bold": False,
        "toc_title_line_spacing": 1.2,
        "toc_title_space_before_pt": 16.0,
        "toc_title_space_after_pt": 10.0,
        "toc_depth_policy": 4,
        "proposal_cover_school_font_size_pt": 26.0,
        "proposal_cover_school_space_before_pt": 66.0,
        "proposal_cover_school_space_after_pt": 22.0,
        "proposal_cover_document_font_size_pt": 20.0,
        "proposal_cover_document_space_before_pt": 10.0,
        "proposal_cover_document_space_after_pt": 30.0,
        "proposal_cover_title_font_size_pt": 19.0,
        "proposal_cover_title_space_before_pt": 20.0,
        "proposal_cover_title_space_after_pt": 40.0,
        "proposal_cover_field_alignment": "left",
        "proposal_cover_field_space_before_pt": 8.0,
        "proposal_cover_field_space_after_pt": 2.0,
        "proposal_cover_date_alignment": "right",
        "proposal_cover_date_space_before_pt": 32.0,
        "thesis_cover_date_enabled": False,
        "thesis_cover_school_font_size_pt": 25.0,
        "thesis_cover_school_space_before_pt": 68.0,
        "thesis_cover_school_space_after_pt": 21.0,
        "thesis_cover_document_font_size_pt": 20.0,
        "thesis_cover_document_space_before_pt": 11.0,
        "thesis_cover_document_space_after_pt": 31.0,
        "thesis_cover_title_font_size_pt": 19.0,
        "thesis_cover_title_space_before_pt": 22.0,
        "thesis_cover_title_space_after_pt": 42.0,
        "thesis_cover_label_width_cm": 4.0,
        "thesis_cover_value_width_cm": 7.0,
        "thesis_cover_field_font_size_pt": 12.0,
        "thesis_cover_label_alignment": "left",
        "thesis_cover_value_alignment": "left",
        "thesis_cover_field_space_before_pt": 5.0,
        "thesis_cover_field_space_after_pt": 1.0,
        "abstract_title": "内容摘要",
        "abstract_title_spaced": False,
        "abstract_title_alignment": "left",
        "abstract_title_font_size_pt": 16.0,
        "abstract_title_space_before_pt": 18.0,
        "abstract_title_space_after_pt": 12.0,
        "abstract_body_font_size_pt": 13.0,
        "abstract_body_first_line_indent_cm": 0.88,
        "abstract_body_line_spacing": 1.75,
        "abstract_body_space_before_pt": 1.0,
        "abstract_body_space_after_pt": 3.0,
        "keywords_label": "关键词词条：",
        "keywords_label_font_size_pt": 13.0,
        "keywords_value_font_size_pt": 12.0,
        "keywords_first_line_indent_cm": 0.88,
        "keywords_line_spacing": 1.75,
        "keywords_space_before_pt": 1.0,
        "keywords_space_after_pt": 2.0,
        "body_page_number_alignment": "right",
        "heading1_page_break_before": False,
        "heading1_alignment": "center",
        "heading1_font_size_pt": 17.0,
        "heading1_bold": False,
        "heading1_first_line_indent_cm": 0.5,
        "heading1_space_before_pt": 20.0,
        "heading1_space_after_pt": 12.0,
        "heading1_line_spacing": 1.3,
        "heading2_alignment": "right",
        "heading2_font_size_pt": 14.0,
        "heading2_bold": False,
        "heading2_first_line_indent_cm": 0.6,
        "heading2_space_before_pt": 14.0,
        "heading2_space_after_pt": 9.0,
        "heading2_line_spacing": 1.2,
        "heading3_alignment": "right",
        "heading3_font_size_pt": 11.0,
        "heading3_bold": False,
        "heading3_font_east_asia": "宋体",
        "heading3_left_indent_cm": 1.1,
        "heading3_first_line_indent_cm": 0.2,
        "heading3_space_before_pt": 7.0,
        "heading3_space_after_pt": 5.0,
        "heading3_line_spacing": 1.2,
        "heading3_numbering_style": "arabic_dot",
        "heading4_alignment": "center",
        "heading4_font_size_pt": 10.5,
        "heading4_bold": False,
        "heading4_font_east_asia": "仿宋",
        "heading4_left_indent_cm": 0.3,
        "heading4_first_line_indent_cm": 0.52,
        "heading4_space_before_pt": 4.0,
        "heading4_space_after_pt": 2.0,
        "heading4_line_spacing": 1.1,
        "heading4_numbering_style": "ascii_paren_arabic",
        "references_title_alignment": "left",
        "references_title_font_size_pt": 16.0,
        "references_title_bold": True,
        "references_title_space_before_pt": 20.0,
        "references_title_space_after_pt": 8.0,
    }

    proposal_builder = DocxBuilder(profile=profile)
    proposal_builder._add_cover_page(
        title="开题测试题目",
        student_name="测试学生",
        student_id="P2026001",
        major="行政管理",
        advisor="测试导师",
    )
    proposal_paragraphs = [paragraph for paragraph in proposal_builder.doc.paragraphs if paragraph.text.strip()]
    assert proposal_paragraphs[0].text == "测试大学"
    assert proposal_paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert round(proposal_paragraphs[0].runs[0].font.size.pt, 1) == 26.0
    assert round(proposal_paragraphs[0].paragraph_format.space_before.pt, 1) == 66.0
    assert round(proposal_paragraphs[1].runs[0].font.size.pt, 1) == 20.0
    assert round(proposal_paragraphs[1].paragraph_format.space_after.pt, 1) == 30.0
    assert round(proposal_paragraphs[2].runs[0].font.size.pt, 1) == 19.0
    assert round(proposal_paragraphs[2].paragraph_format.space_after.pt, 1) == 40.0
    proposal_field_paragraph = proposal_paragraphs[3]
    assert proposal_field_paragraph.alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert round(proposal_field_paragraph.paragraph_format.space_before.pt, 1) == 8.0
    assert round(proposal_field_paragraph.paragraph_format.space_after.pt, 1) == 2.0

    builder = DocxBuilder(profile=profile)
    builder.add_thesis_cover_page(
        title="封面测试题目",
        student_name="测试学生",
        student_id="S2026001",
        major="行政管理",
        advisor="测试导师",
        college="测试学院",
    )
    current_cover_date = datetime.now().strftime("%Y年%m月")
    assert not any(paragraph.text.strip() == current_cover_date for paragraph in builder.doc.paragraphs), "论文封面日期未按 profile 关闭"
    thesis_paragraphs = [paragraph for paragraph in builder.doc.paragraphs if paragraph.text.strip()]
    assert thesis_paragraphs[0].text == "测试大学"
    assert round(thesis_paragraphs[0].runs[0].font.size.pt, 1) == 25.0
    assert round(thesis_paragraphs[0].paragraph_format.space_before.pt, 1) == 68.0
    assert round(thesis_paragraphs[1].runs[0].font.size.pt, 1) == 20.0
    assert round(thesis_paragraphs[1].paragraph_format.space_after.pt, 1) == 31.0
    assert round(thesis_paragraphs[2].runs[0].font.size.pt, 1) == 19.0
    assert round(thesis_paragraphs[2].paragraph_format.space_after.pt, 1) == 42.0
    cover_table = builder.doc.tables[0]
    assert f'w:w="{int(Cm(4.0).twips)}"' in cover_table.rows[0].cells[0]._tc.xml, "论文封面标签列宽未按 profile 生效"
    assert f'w:w="{int(Cm(7.0).twips)}"' in cover_table.rows[0].cells[1]._tc.xml, "论文封面数值列宽未按 profile 生效"
    assert cover_table.rows[0].cells[0].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.LEFT, "论文封面标签对齐未按 profile 生效"
    assert cover_table.rows[0].cells[1].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.LEFT, "论文封面数值对齐未按 profile 生效"
    assert round(cover_table.rows[0].cells[0].paragraphs[0].paragraph_format.space_before.pt, 1) == 5.0, "论文封面段前距未按 profile 生效"
    assert round(cover_table.rows[0].cells[0].paragraphs[0].paragraph_format.space_after.pt, 1) == 1.0, "论文封面段后距未按 profile 生效"
    first_cover_run = cover_table.rows[0].cells[0].paragraphs[0].runs[0]
    assert round(first_cover_run.font.size.pt, 1) == 12.0, "论文封面字号未按 profile 生效"

    builder.add_toc()

    toc_title_paragraph = next(paragraph for paragraph in builder.doc.paragraphs if paragraph.text == "目录")
    assert toc_title_paragraph.alignment == WD_ALIGN_PARAGRAPH.LEFT, "目录标题对齐未按 profile 生效"
    assert round(toc_title_paragraph.runs[0].font.size.pt, 1) == 17.0, "目录标题字号未按 profile 生效"
    assert toc_title_paragraph.runs[0].font.bold is False, "目录标题粗体未按 profile 生效"
    assert round(float(toc_title_paragraph.paragraph_format.line_spacing), 2) == 1.2, "目录标题行距未按 profile 生效"
    assert round(toc_title_paragraph.paragraph_format.space_before.pt, 1) == 16.0, "目录标题段前距未按 profile 生效"
    assert round(toc_title_paragraph.paragraph_format.space_after.pt, 1) == 10.0, "目录标题段后距未按 profile 生效"
    assert not any("更新域" in paragraph.text for paragraph in builder.doc.paragraphs), "目录更新提示未按 profile 关闭"
    assert 'TOC \\o "1-4" \\h \\z \\u' in builder.doc._element.xml, "目录深度未按 profile 生效"

    with TemporaryDirectory(prefix="toc_no_page_break_") as temp_dir:
        toc_path = Path(temp_dir) / "toc_only.docx"
        builder.save_to_path(toc_path)
        parsed_toc = quick_parse_docx(toc_path)
        assert parsed_toc.page_break_count == 0, "目录后仍意外插入了分页符"

    builder.start_body_section(page_number_start=1, enable_page_number=True)
    assert builder.doc.sections[-1].footer.paragraphs[-1].alignment == WD_ALIGN_PARAGRAPH.RIGHT, "正文页码未按 profile 右对齐"

    builder.add_abstract("这是摘要正文。", ["协同治理", "心理干预"])
    abstract_title_paragraph = next(paragraph for paragraph in builder.doc.paragraphs if paragraph.text == "内容摘要")
    assert abstract_title_paragraph.alignment == WD_ALIGN_PARAGRAPH.LEFT, "摘要标题对齐未按 profile 生效"
    assert round(abstract_title_paragraph.runs[0].font.size.pt, 1) == 16.0, "摘要标题字号未按 profile 生效"
    assert round(abstract_title_paragraph.paragraph_format.space_before.pt, 1) == 18.0, "摘要标题段前距未按 profile 生效"
    assert round(abstract_title_paragraph.paragraph_format.space_after.pt, 1) == 12.0, "摘要标题段后距未按 profile 生效"
    abstract_body_paragraph = next(paragraph for paragraph in builder.doc.paragraphs if paragraph.text == "这是摘要正文。")
    assert round(abstract_body_paragraph.runs[0].font.size.pt, 1) == 13.0, "摘要正文字号未按 profile 生效"
    assert round(abstract_body_paragraph.paragraph_format.first_line_indent.cm, 2) == 0.88, "摘要正文首行缩进未按 profile 生效"
    assert round(float(abstract_body_paragraph.paragraph_format.line_spacing), 2) == 1.75, "摘要正文行距未按 profile 生效"
    assert round(abstract_body_paragraph.paragraph_format.space_before.pt, 1) == 1.0, "摘要正文段前距未按 profile 生效"
    assert round(abstract_body_paragraph.paragraph_format.space_after.pt, 1) == 3.0, "摘要正文段后距未按 profile 生效"
    keywords_paragraph = next(paragraph for paragraph in builder.doc.paragraphs if paragraph.text.startswith("关键词词条："))
    assert round(keywords_paragraph.paragraph_format.first_line_indent.cm, 2) == 0.88, "关键词首行缩进未按 profile 生效"
    assert round(float(keywords_paragraph.paragraph_format.line_spacing), 2) == 1.75, "关键词行距未按 profile 生效"
    assert round(keywords_paragraph.paragraph_format.space_before.pt, 1) == 1.0, "关键词段前距未按 profile 生效"
    assert round(keywords_paragraph.paragraph_format.space_after.pt, 1) == 2.0, "关键词段后距未按 profile 生效"
    assert round(keywords_paragraph.runs[0].font.size.pt, 1) == 13.0, "关键词标签字号未按 profile 生效"
    assert round(keywords_paragraph.runs[1].font.size.pt, 1) == 12.0, "关键词内容字号未按 profile 生效"

    builder.add_heading1("测试章节", auto_number=False)
    heading_paragraph = next(paragraph for paragraph in builder.doc.paragraphs if paragraph.text == "测试章节")
    assert "pageBreakBefore" not in heading_paragraph._element.xml, "一级标题仍然被强制分页"
    assert heading_paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER, "一级标题对齐未按 profile 生效"
    assert round(heading_paragraph.runs[0].font.size.pt, 1) == 17.0, "一级标题字号未按 profile 生效"
    assert heading_paragraph.runs[0].font.bold is False, "一级标题粗体未按 profile 生效"
    assert round(heading_paragraph.paragraph_format.first_line_indent.cm, 2) == 0.5, "一级标题首行缩进未按 profile 生效"
    assert round(heading_paragraph.paragraph_format.space_before.pt, 1) == 20.0, "一级标题段前距未按 profile 生效"
    assert round(heading_paragraph.paragraph_format.space_after.pt, 1) == 12.0, "一级标题段后距未按 profile 生效"
    assert round(float(heading_paragraph.paragraph_format.line_spacing), 2) == 1.3, "一级标题行距未按 profile 生效"

    builder.add_heading2("测试小节", auto_number=False)
    heading2_paragraph = next(paragraph for paragraph in builder.doc.paragraphs if paragraph.text == "测试小节")
    assert heading2_paragraph.alignment == WD_ALIGN_PARAGRAPH.RIGHT, "二级标题对齐未按 profile 生效"
    assert round(heading2_paragraph.runs[0].font.size.pt, 1) == 14.0, "二级标题字号未按 profile 生效"
    assert heading2_paragraph.runs[0].font.bold is False, "二级标题粗体未按 profile 生效"
    assert round(heading2_paragraph.paragraph_format.first_line_indent.cm, 2) == 0.6, "二级标题首行缩进未按 profile 生效"
    assert round(heading2_paragraph.paragraph_format.space_before.pt, 1) == 14.0, "二级标题段前距未按 profile 生效"
    assert round(heading2_paragraph.paragraph_format.space_after.pt, 1) == 9.0, "二级标题段后距未按 profile 生效"
    assert round(float(heading2_paragraph.paragraph_format.line_spacing), 2) == 1.2, "二级标题行距未按 profile 生效"

    builder.add_heading3("三级测试")
    heading3_paragraph = next(
        paragraph
        for paragraph in builder.doc.paragraphs
        if paragraph.text.strip().startswith("1.")
    )
    assert heading3_paragraph.alignment == WD_ALIGN_PARAGRAPH.RIGHT, "三级标题对齐未按 profile 生效"
    assert round(heading3_paragraph.paragraph_format.left_indent.cm, 2) == 1.1, "三级标题左缩进未按 profile 生效"
    assert round(heading3_paragraph.paragraph_format.first_line_indent.cm, 2) == 0.2, "三级标题首行缩进未按 profile 生效"
    assert round(heading3_paragraph.paragraph_format.space_before.pt, 1) == 7.0, "三级标题段前距未按 profile 生效"
    assert round(heading3_paragraph.paragraph_format.space_after.pt, 1) == 5.0, "三级标题段后距未按 profile 生效"
    assert round(float(heading3_paragraph.paragraph_format.line_spacing), 2) == 1.2, "三级标题行距未按 profile 生效"
    assert round(heading3_paragraph.runs[0].font.size.pt, 1) == 11.0, "三级标题字号未按 profile 生效"
    assert heading3_paragraph.runs[0].font.bold is False, "三级标题粗体未按 profile 生效"

    builder.add_heading4("四级测试")
    heading4_paragraph = next(
        paragraph
        for paragraph in builder.doc.paragraphs
        if paragraph.text.strip().startswith("(1)")
    )
    assert heading4_paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER, "四级标题对齐未按 profile 生效"
    assert round(heading4_paragraph.paragraph_format.left_indent.cm, 2) == 0.3, "四级标题左缩进未按 profile 生效"
    assert round(heading4_paragraph.paragraph_format.first_line_indent.cm, 2) == 0.52, "四级标题首行缩进未按 profile 生效"
    assert round(heading4_paragraph.paragraph_format.space_before.pt, 1) == 4.0, "四级标题段前距未按 profile 生效"
    assert round(heading4_paragraph.paragraph_format.space_after.pt, 1) == 2.0, "四级标题段后距未按 profile 生效"
    assert round(float(heading4_paragraph.paragraph_format.line_spacing), 2) == 1.1, "四级标题行距未按 profile 生效"
    assert round(heading4_paragraph.runs[0].font.size.pt, 1) == 10.5, "四级标题字号未按 profile 生效"
    assert heading4_paragraph.runs[0].font.bold is False, "四级标题粗体未按 profile 生效"

    builder.add_references(["[1] 示例参考文献"], title=None)
    references_paragraph = next(paragraph for paragraph in builder.doc.paragraphs if paragraph.text == "参考文献")
    assert references_paragraph.alignment == WD_ALIGN_PARAGRAPH.LEFT, "参考文献标题未按 profile 左对齐"
    assert round(references_paragraph.runs[0].font.size.pt, 1) == 16.0, "参考文献标题字号未按 profile 生效"
    assert references_paragraph.runs[0].font.bold is True, "参考文献标题粗体未按 profile 生效"
    assert round(references_paragraph.paragraph_format.space_before.pt, 1) == 20.0, "参考文献标题段前距未按 profile 生效"
    assert round(references_paragraph.paragraph_format.space_after.pt, 1) == 8.0, "参考文献标题段后距未按 profile 生效"


if __name__ == "__main__":
    test_create_thesis_builder_from_profile()
    test_workflow_build_document_with_profile_template()
    test_workflow_generation_artifacts_use_unified_contract()
    test_save_to_path_normalizes_body_indent_before_save()
    test_heading3_uses_guokai_inline_title_layout()
    test_profile_driven_layout_switches()
    print("test_docx_template_pipeline: PASS")


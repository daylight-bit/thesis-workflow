"""Word 修订链关键行为与 Trellis 接入回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from docx import Document
import pytest

from src.core.document_pipeline_models import RevisionRequest
from src.core.docx_parser import quick_parse_docx
from src.core.guokai_template_policy import get_guokai_official_template_path
from src.core.word_modifier import WordModifier
import src.tools.run_safe_revision as safe_revision_tool
from src.tools.run_safe_revision import _collect_feedback_evidence_locations, run_safe_revision
from test_trellis_support import isolated_trellis_env


def _create_simple_revision_docx(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("国家开放大学")
    doc.add_paragraph("本科毕业论文")
    doc.add_paragraph("家校社协同视角下小学生心理危机干预研究")
    doc.add_paragraph("一、绪论", style="Heading 1")
    doc.add_paragraph("本文构建了家校社协同干预框架，并将桂林市七星区作为典型案例加以论证。")
    doc.add_paragraph("二、问题分析", style="Heading 1")
    doc.add_paragraph("本文构建了家校社协同干预框架，并将桂林市七星区作为典型案例加以论证。")
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献[J]. 测试, 2024(01): 1-2.")
    doc.save(str(path))


def _create_citation_revision_docx(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("国家开放大学")
    doc.add_paragraph("本科毕业论文")
    doc.add_paragraph("家校社协同视角下小学生心理危机干预研究")
    doc.add_paragraph("一、绪论", style="Heading 1")
    doc.add_paragraph("近年来，随着社会结构变化，未成年人心理健康问题呈现出低龄化趋势[1][2]。")
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献一[J]. 测试, 2024(01): 1-2.")
    doc.add_paragraph("[2] 示例文献二[J]. 测试, 2024(02): 3-4.")
    doc.save(str(path))


def _create_table_cover_revision_docx(path: Path) -> None:
    doc = Document()
    table = doc.add_table(rows=5, cols=6)
    counter = 0
    for row in table.rows:
        for cell in row.cells:
            cell.text = f"占位{counter}"
            counter += 1
    doc.add_paragraph("一、绪论", style="Heading 1")
    doc.add_paragraph("用于验证封面表格字段回写。")
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献[J]. 测试, 2024(01): 1-2.")
    doc.save(str(path))


def _create_safe_runner_revision_docx(path: Path) -> None:
    doc = Document()
    table = doc.add_table(rows=5, cols=6)
    counter = 0
    for row in table.rows:
        for cell in row.cells:
            cell.text = f"旧封面{counter}"
            counter += 1
    doc.add_paragraph("")
    doc.add_paragraph("目录")
    doc.add_paragraph("一、绪论\t1")
    doc.add_paragraph("二、问题分析\t2")
    doc.add_paragraph("参考文献\t3")
    doc.add_paragraph("摘要", style="Heading 1")
    doc.add_paragraph("本文围绕论文修订链的封面重建与元数据安全输入展开验证，摘要长度满足基础验收要求。")
    doc.add_paragraph("关键词：修订链；国开模板；封面；元数据")
    doc.add_paragraph("一、绪论", style="Heading 1")
    doc.add_paragraph("本文以一个简化样本验证安全修订入口是否能够重建官方封面并保留中文元数据。")
    doc.add_paragraph("二、问题分析", style="Heading 1")
    doc.add_paragraph("在旧稿基础上直接修补封面容易残留错误抬头和乱码，因此需要统一重建第一页官方封面表格。")
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献[J]. 测试, 2024(01): 1-2.")
    doc.save(str(path))


def _create_heading4_preserve_docx(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("国家开放大学")
    doc.add_paragraph("本科毕业论文")
    doc.add_paragraph("标题测试")
    doc.add_paragraph("一、绪论", style="Heading 1")
    doc.add_paragraph("（一）研究方法", style="Heading 2")
    doc.add_paragraph("2、研究方法", style="Heading 3")
    doc.add_paragraph("（1）文献分析法", style="Heading 4")
    doc.add_paragraph("文献分析法对应的正文。")
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献[J]. 测试, 2024(01): 1-2.")
    doc.save(str(path))


def _create_safe_runner_toc_heading_docx(path: Path) -> None:
    doc = Document()
    table = doc.add_table(rows=5, cols=6)
    for row_index, row in enumerate(table.rows):
        for col_index, cell in enumerate(row.cells):
            cell.text = f"旧封面{row_index}-{col_index}"
    doc.add_paragraph("")
    doc.add_paragraph("目录")
    doc.add_paragraph("一、绪论\t1")
    doc.add_paragraph("二、研究方法\t2")
    doc.add_paragraph("参考文献\t3")
    doc.add_paragraph("摘要", style="Heading 1")
    doc.add_paragraph("这是一段用于测试摘要入目录和标题级别修订的摘要文字，长度满足基础要求。")
    doc.add_paragraph("关键词：修订；目录；四级标题")
    doc.add_paragraph("一、绪论", style="Heading 1")
    doc.add_paragraph("正文用于验证安全修订入口的目录与标题层级修复。")
    doc.add_paragraph("二、研究方法", style="Heading 1")
    doc.add_paragraph("（一）方法说明", style="Heading 2")
    doc.add_paragraph("（1）文献分析法", style="Heading 2")
    doc.add_paragraph("文献分析法对应的正文。")
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献[J]. 测试, 2024(01): 1-2.")
    doc.save(str(path))


def _build_metadata() -> dict[str, str]:
    return {
        "school_name": "国家开放大学",
        "branch_school": "贵港开放大学",
        "college": "贵港开放大学",
        "learning_center": "桂平市学习中心",
        "student_name": "王书航",
        "student_id": "2445001250550",
        "major": "小学教育",
        "thesis_title": "家校社协同视角下小学生心理危机干预研究",
        "advisor": "王伟",
    }


def test_word_modifier_format_revision_normalizes_full_body_and_skips_style_gate() -> None:
    with TemporaryDirectory(prefix="word_modifier_format_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "2445001250550_王书航_小学教育_家校社协同视角下小学生心理危机干预研究.docx"
            _create_simple_revision_docx(source_path)

            modifier = WordModifier(str(source_path), school_profile="guokai_default")
            request = RevisionRequest(
                source_docx=str(source_path),
                school_profile="guokai_default",
                instruction_text="按国家开放大学非学位论文格式统一目录、页码、三级标题、正文首行缩进和参考文献另起一页，只做排版和结构修订，不改正文事实内容。",
                metadata=_build_metadata(),
            )
            modifier.apply_revision_request(request)
            result = modifier.save_revision_result(request, verify=True)

            verification = json.loads(Path(result.artifact_paths["docx_verification_path"]).read_text(encoding="utf-8"))
            status_map = {item["name"]: item["status"] for item in verification.get("checks", [])}
            style_report = json.loads(Path(result.artifact_paths["style_lint_report_path"]).read_text(encoding="utf-8"))
            output_doc = Document(result.output_path)
            info_table = output_doc.tables[0].rows[4].cells[0].tables[0]
            first_heading = next(paragraph for paragraph in output_doc.paragraphs if "一、绪论" in paragraph.text)
            first_body = next(paragraph for paragraph in output_doc.paragraphs if "本文构建了家校社协同干预框架" in paragraph.text)

            assert status_map["body_paragraph_indent_compliant"] == "PASS"
            assert style_report["gating_enabled"] is False
            assert style_report["passed"] is True
            assert "observed_passed" in style_report
            assert info_table.rows[3].cells[1].text == "王伟"
            assert first_heading.runs and first_heading.runs[0].font.size and round(first_heading.runs[0].font.size.pt, 1) == 18.0
            assert first_body.runs and first_body.runs[0].font.size and round(first_body.runs[0].font.size.pt, 1) == 12.0
            assert first_body.runs[0].font.name == "Times New Roman"


def test_word_modifier_writes_cover_metadata_back_to_cover_table() -> None:
    with TemporaryDirectory(prefix="word_modifier_cover_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "2445001250550_王书航_小学教育_家校社协同视角下小学生心理危机干预研究.docx"
            _create_table_cover_revision_docx(source_path)

            modifier = WordModifier(str(source_path), school_profile="guokai_default")
            request = RevisionRequest(
                source_docx=str(source_path),
                school_profile="guokai_default",
                instruction_text="统一封面信息和排版格式。",
                metadata=_build_metadata(),
            )
            modifier.apply_revision_request(request)
            result = modifier.save_revision_result(request, verify=False)

            output_doc = Document(result.output_path)
            cover_table = output_doc.tables[0]
            template_doc = Document(get_guokai_official_template_path())
            title_table = cover_table.rows[2].cells[0].tables[0]
            info_table = cover_table.rows[4].cells[0].tables[0]

            assert "国家开放大学" in cover_table.cell(0, 0).text
            assert cover_table.rows[0].cells[0].paragraphs[3].text == "本科毕业论文"
            assert title_table.rows[0].cells[0].text == "题目"
            assert title_table.rows[0].cells[1].text == "家校社协同视角下小学生心理危机干预研究"
            assert info_table.rows[0].cells[2].text == "教育层次"
            assert info_table.rows[3].cells[2].text == "学习中心"
            assert info_table.rows[3].cells[1].text == "王伟"
            assert info_table.rows[3].cells[3].text == "桂平市学习中心"
            assert output_doc.sections[0].left_margin == template_doc.sections[0].left_margin
            assert output_doc.sections[0].right_margin == template_doc.sections[0].right_margin
            if len(output_doc.sections) > 1:
                assert output_doc.sections[-1].left_margin == template_doc.sections[-1].left_margin
                assert output_doc.sections[-1].right_margin == template_doc.sections[-1].right_margin


def test_word_modifier_format_revision_keeps_body_citations_superscript() -> None:
    with TemporaryDirectory(prefix="word_modifier_citation_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "citation_revision.docx"
            _create_citation_revision_docx(source_path)

            modifier = WordModifier(str(source_path), school_profile="guokai_default")
            request = RevisionRequest(
                source_docx=str(source_path),
                school_profile="guokai_default",
                instruction_text="按国家开放大学非学位论文格式统一正文首行缩进、段落和引用格式。",
                metadata=_build_metadata(),
            )
            modifier.apply_revision_request(request)
            result = modifier.save_revision_result(request, verify=True)

            output_doc = Document(result.output_path)
            target_paragraph = next(
                paragraph for paragraph in output_doc.paragraphs if "未成年人心理健康问题呈现出低龄化趋势" in paragraph.text
            )
            assert "[1][2]" not in target_paragraph.text, "修改后的正文仍然存在单句引用堆叠"
            citation_runs = [run for run in target_paragraph.runs if "[1]" in run.text or "[2]" in run.text]
            assert citation_runs, "修改后的正文未保留引用序号"
            assert all(run.font.superscript is True for run in citation_runs), "修改后的正文引用序号未保持右上角上标"

            verification = json.loads(Path(result.artifact_paths["docx_verification_path"]).read_text(encoding="utf-8"))
            status_map = {item["name"]: item["status"] for item in verification.get("checks", [])}
            assert status_map["body_citation_superscript_compliant"] == "PASS"
            assert status_map["citation_density_compliant"] == "PASS"


def test_run_safe_revision_preserves_utf8_metadata_and_rebuilds_official_cover() -> None:
    with TemporaryDirectory(prefix="safe_revision_runner_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "runner_source.docx"
            metadata_path = Path(temp_dir) / "metadata.json"
            spec_path = Path(temp_dir) / "spec.json"
            output_dir = Path(temp_dir) / "output"
            _create_safe_runner_revision_docx(source_path)

            metadata = {
                **_build_metadata(),
                "college": "广西开放大学",
                "thesis_title": "家校社协同视角下小学生心理危机干预研究",
                "output_dir": str(output_dir),
                "output_stem": "runner_safe_revision",
            }
            spec = {
                "school_profile": "guokai_default",
                "revision_type": "format_existing_docx",
                "revision_instructions": [
                    "按国家开放大学非学位论文格式统一封面、目录、页码、正文首行缩进和参考文献页排版。"
                ],
                "verify_cover_fields": [
                    "school_name",
                    "branch_school",
                    "college",
                    "learning_center",
                    "student_name",
                    "student_id",
                    "major",
                    "thesis_title",
                    "advisor",
                ],
                "forbid_question_marks_in_cover": True,
            }
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
            spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

            summary = run_safe_revision(
                source_docx=source_path,
                metadata_file=metadata_path,
                revision_spec=spec_path,
                official_template_baseline=get_guokai_official_template_path(),
                verify=False,
                enforce_final_pass=False,
            )

            assert summary["cover_check"]["failure_count"] == 0
            assert summary["run_summary_check"]["failure_count"] == 0
            assert summary["advisor_feedback_closure"]["skipped"] is True
            assert summary["advisor_feedback_promotion"]["reason"] == "not_advisor_feedback"
            output_doc = Document(summary["output_path"])
            assert "国家开放大学" in output_doc.tables[0].cell(0, 0).text
            run_summary_path = Path(summary["artifact_paths"]["run_summary_path"])
            run_summary = json.loads(run_summary_path.read_text(encoding="utf-8"))
            request_metadata = run_summary["request_summary"]["metadata"]
            assert request_metadata["student_name"] == "王书航"
            assert "?" not in request_metadata["student_name"]
            assert request_metadata["thesis_title"] == "家校社协同视角下小学生心理危机干预研究"
            with ZipFile(summary["output_path"], "r") as output_zip, ZipFile(get_guokai_official_template_path(), "r") as template_zip:
                settings_xml = output_zip.read("word/settings.xml").decode("utf-8", errors="ignore")
                assert 'w:characterSpacingControl w:val="compressPunctuation"' in settings_xml
                assert "<w:adjustLineHeightInTable/>" in settings_xml
                for filename in (
                    "word/settings.xml",
                    "word/fontTable.xml",
                    "word/theme/theme1.xml",
                    "word/webSettings.xml",
                ):
                    if filename in template_zip.namelist():
                        assert output_zip.read(filename) == template_zip.read(filename)


def test_formal_safe_revision_requires_dual_render_and_format_contract(monkeypatch) -> None:
    """正式修订必须同时通过双渲染和官方版式契约。"""
    with TemporaryDirectory(prefix="safe_revision_dual_render_gate_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "runner_source.docx"
            metadata_path = Path(temp_dir) / "metadata.json"
            spec_path = Path(temp_dir) / "spec.json"
            output_dir = Path(temp_dir) / "output"
            _create_safe_runner_revision_docx(source_path)
            metadata = {
                **_build_metadata(),
                "college": "广西开放大学",
                "thesis_title": "家校社协同视角下小学生心理危机干预研究",
                "output_dir": str(output_dir),
                "output_stem": "runner_dual_render_gate",
            }
            spec = {
                "school_profile": "guokai_default",
                "revision_type": "format_existing_docx",
                "revision_instructions": ["按国家开放大学非学位论文格式统一排版。"],
                "verify_cover_fields": [
                    "school_name", "branch_school", "college", "learning_center",
                    "student_name", "student_id", "major", "thesis_title", "advisor",
                ],
                "forbid_question_marks_in_cover": True,
            }
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            called = {"value": False}

            def fake_dual_render(*args, **kwargs):
                called["value"] = True
                return {
                    "passed": True,
                    "source_docx": str(args[0]),
                    "wps": {"available": True, "success": True},
                    "libreoffice": {"available": True, "passed": True, "pdf_export_succeeded": True},
                    "failures": [],
                    "warnings": [],
                }

            monkeypatch.setattr(safe_revision_tool, "validate_dual_render", fake_dual_render)
            with pytest.raises(AssertionError) as exc_info:
                safe_revision_tool.run_safe_revision(
                    source_docx=source_path,
                    metadata_file=metadata_path,
                    revision_spec=spec_path,
                    official_template_baseline=get_guokai_official_template_path(),
                    verify=False,
                    enforce_final_pass=True,
                )
            assert called["value"] is True
            assert "format_contract_failed" in str(exc_info.value)


def test_formal_safe_revision_passes_dual_render_and_format_contract(monkeypatch) -> None:
    """官方模板作为源稿时，正式双渲染和版式契约可以放行。"""
    with TemporaryDirectory(prefix="safe_revision_formal_pass_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "official_source.docx"
            shutil.copy2(get_guokai_official_template_path(), source_path)
            metadata_path = Path(temp_dir) / "metadata.json"
            spec_path = Path(temp_dir) / "spec.json"
            output_dir = Path(temp_dir) / "output"
            metadata = {
                **_build_metadata(),
                "college": "广西开放大学",
                "thesis_title": "家校社协同视角下小学生心理危机干预研究",
                "output_dir": str(output_dir),
                "output_stem": "runner_dual_render_pass",
            }
            spec = {
                "school_profile": "guokai_default",
                "revision_type": "format_existing_docx",
                "revision_instructions": ["按国家开放大学非学位论文格式统一排版。"],
                "verify_cover_fields": [
                    "school_name", "branch_school", "college", "learning_center",
                    "student_name", "student_id", "major", "thesis_title", "advisor",
                ],
                "forbid_question_marks_in_cover": True,
            }
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

            def fake_dual_render(*args, **kwargs):
                return {
                    "passed": True,
                    "source_docx": str(args[0]),
                    "wps": {"available": True, "success": True},
                    "libreoffice": {"available": True, "passed": True, "pdf_export_succeeded": True},
                    "failures": [],
                    "warnings": [],
                }

            monkeypatch.setattr(safe_revision_tool, "validate_dual_render", fake_dual_render)
            summary = safe_revision_tool.run_safe_revision(
                source_docx=source_path,
                metadata_file=metadata_path,
                revision_spec=spec_path,
                official_template_baseline=get_guokai_official_template_path(),
                verify=False,
                enforce_final_pass=True,
            )
            assert summary["format_contract"]["passed"] is True
            assert summary["render_validation"]["passed"] is True


def test_run_safe_revision_can_include_abstract_in_toc_and_force_heading4() -> None:
    with TemporaryDirectory(prefix="safe_revision_toc_heading4_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "runner_toc_heading.docx"
            metadata_path = Path(temp_dir) / "metadata.json"
            spec_path = Path(temp_dir) / "spec.json"
            output_dir = Path(temp_dir) / "output"
            _create_safe_runner_toc_heading_docx(source_path)

            metadata = {
                **_build_metadata(),
                "output_dir": str(output_dir),
                "output_stem": "runner_toc_heading",
            }
            spec = {
                "school_profile": "guokai_default",
                "revision_type": "format_existing_docx",
                "revision_instructions": [
                    "按国家开放大学非学位论文格式统一封面、目录、页码、正文首行缩进和标题格式。"
                ],
                "verify_cover_fields": [
                    "school_name",
                    "branch_school",
                    "college",
                    "learning_center",
                    "student_name",
                    "student_id",
                    "major",
                    "thesis_title",
                    "advisor",
                ],
                "forbid_question_marks_in_cover": True,
                "include_front_matter_titles_in_toc": ["摘要"],
                "required_toc_entries": ["摘要"],
                "required_heading_levels": [
                    {"text": "（1）文献分析法", "level": 4}
                ],
            }
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
            spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

            summary = run_safe_revision(
                source_docx=source_path,
                metadata_file=metadata_path,
                revision_spec=spec_path,
                official_template_baseline=get_guokai_official_template_path(),
                verify=False,
                enforce_final_pass=False,
            )

            assert summary["failures"] == []
            assert summary["toc_check"]["failure_count"] == 0
            assert summary["heading_check"]["failure_count"] == 0
            output_doc = Document(summary["output_path"])
            target_paragraph = next(
                paragraph for paragraph in output_doc.paragraphs if paragraph.text.strip() == "（1）文献分析法"
            )
            assert getattr(target_paragraph.style, "name", "") == "Heading 4"


def test_word_modifier_normalize_headings_keeps_existing_heading4_style() -> None:
    with TemporaryDirectory(prefix="word_modifier_heading4_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "heading4_revision.docx"
            _create_heading4_preserve_docx(source_path)

            modifier = WordModifier(str(source_path), school_profile="guokai_default")
            modifier.apply_instruction("按国家开放大学非学位论文格式统一标题格式，四级标题目录页不用显示。")

            target_paragraph = next(
                paragraph for paragraph in modifier.doc.paragraphs if paragraph.text.strip() == "（1）文献分析法"
            )
            assert getattr(target_paragraph.style, "name", "") == "Heading 4"


def test_feedback_evidence_locator_includes_nested_table_text() -> None:
    document = Document()
    outer_table = document.add_table(rows=1, cols=1)
    nested_table = outer_table.cell(0, 0).add_table(rows=1, cols=1)
    paragraph = nested_table.cell(0, 0).paragraphs[0]
    paragraph.add_run("表格中的导师意见修订证据")
    citation_run = paragraph.add_run("[1]")
    citation_run.font.superscript = True

    evidence = _collect_feedback_evidence_locations(document, ["表格中的导师意见修订证据"])

    assert evidence["表格中的导师意见修订证据"]["found"] is True
    assert evidence["表格中的导师意见修订证据"]["has_superscript_citation"] is True


def test_word_modifier_can_create_missing_heading4_style_from_official_template() -> None:
    with TemporaryDirectory(prefix="word_modifier_missing_heading4_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "official_template_heading4.docx"
            doc = Document(get_guokai_official_template_path())
            doc.add_paragraph("一、绪论", style="Heading 1")
            doc.add_paragraph("（一）研究方法", style="Heading 2")
            doc.add_paragraph("（1）文献分析法", style="Heading 2")
            doc.add_paragraph("文献分析法对应的正文。")
            doc.save(str(source_path))

            modifier = WordModifier(str(source_path), school_profile="guokai_default")
            target_paragraph = next(
                paragraph for paragraph in modifier.doc.paragraphs if paragraph.text.strip() == "（1）文献分析法"
            )

            heading4_style = modifier._resolve_heading_style(4)
            assert heading4_style is not None
            target_paragraph.style = heading4_style
            modifier._apply_heading_format(target_paragraph, 4)

            output_path = Path(temp_dir) / "official_template_heading4_fixed.docx"
            modifier.doc.save(str(output_path))
            parsed = quick_parse_docx(output_path)

            assert getattr(target_paragraph.style, "name", "") == "Heading 4"
            assert any(
                heading.text == "（1）文献分析法" and heading.level == 4
                for heading in parsed.headings
            )


if __name__ == "__main__":
    test_word_modifier_format_revision_normalizes_full_body_and_skips_style_gate()
    test_word_modifier_writes_cover_metadata_back_to_cover_table()
    test_word_modifier_format_revision_keeps_body_citations_superscript()
    test_run_safe_revision_preserves_utf8_metadata_and_rebuilds_official_cover()
    test_run_safe_revision_can_include_abstract_in_toc_and_force_heading4()
    test_word_modifier_normalize_headings_keeps_existing_heading4_style()
    test_word_modifier_can_create_missing_heading4_style_from_official_template()
    print("test_word_modifier_revision_behaviors: PASS")


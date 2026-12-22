"""终稿收口与运行摘要回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.shared import Cm

from src.core.docx_builder import DocxBuilder
from src.core.deliverable_finalizer import (
    _cleanup_redundant_manual_break_before_toc,
    build_static_toc_entries,
    finalize_deliverable_docx,
    inspect_visible_toc_alignment,
)


def test_preflight_removes_manual_page_break_when_toc_already_has_section_boundary() -> None:
    """失败样本：封面后同时存在手工分页和下一页分节时会产生空白页。"""
    with TemporaryDirectory(prefix="redundant_front_matter_break_") as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        document = Document()
        document.add_table(rows=1, cols=1).cell(0, 0).text = "封面"
        document.add_page_break()
        document.add_section()
        document.add_paragraph("目录")
        document.add_paragraph("摘要")
        document.save(str(docx_path))

        before = Document(str(docx_path))
        assert sum(
            1
            for paragraph in before.paragraphs
            if any(
                str(node.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type", "") or "").strip()
                in {"", "page"}
                for node in paragraph._p.xpath(".//w:br")
            )
        ) == 1

        report = _cleanup_redundant_manual_break_before_toc(
            docx_path,
            school_profile="guokai_default",
        )

        after = Document(str(docx_path))
        assert report["removed_paragraph_count"] == 1
        assert sum(len(paragraph._p.xpath(".//w:br[@w:type='page']")) for paragraph in after.paragraphs) == 0
        assert sum(len(paragraph._p.xpath("./w:pPr/w:sectPr")) for paragraph in after.paragraphs) == 1
from src.core.document_pipeline import build_document_request, build_run_summary_payload


def _create_finalizer_sample_docx(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("国家开放大学")
    doc.add_paragraph("本科毕业论文")
    doc.add_paragraph("目录")
    doc.add_paragraph("摘要")
    doc.add_paragraph(
        "本文围绕终稿目录同步、引用压缩和标题完整性修复展开说明。"
        "为了满足最小摘要长度校验，这里补充足够的说明文字，"
        "确保摘要区域具备可识别的正文内容和基础结构。"
    )
    doc.add_paragraph("关键词：终稿收口；目录同步；标题完整性")

    doc.add_paragraph("一、工程概况", style="Heading 1")
    doc.add_paragraph("本章补充工程概况，为后续分析提供研究对象和工程背景。")

    doc.add_page_break()
    doc.add_paragraph("二、研究方法", style="Heading 1")
    doc.add_paragraph("（一）文献分析法", style="Heading 2")
    doc.add_paragraph("通过查阅近五年文献资料，归纳平陆运河水土保持中的重点问题。")

    doc.add_page_break()
    doc.add_paragraph("三、问题分析", style="Heading 1")
    doc.add_paragraph("研究发现，正文同一句中不宜连续堆叠多个引用[1][2]。")

    doc.add_page_break()
    doc.add_paragraph("四、对策建议", style="Heading 1")
    doc.add_paragraph("应当同步目录、补齐桥接段，并在终稿阶段执行渲染级验收。")

    doc.add_page_break()
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献一[J]. 测试学刊, 2024(01): 1-2.")
    doc.add_paragraph("[2] 示例文献二[J]. 测试学刊, 2023(02): 3-4.")
    doc.save(str(path))


def _read_section_page_number_types(docx_path: Path) -> list[dict[str, object]]:
    with zipfile.ZipFile(docx_path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))

    word_ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    section_types: list[dict[str, object]] = []
    for section_node in root.findall(".//w:sectPr", word_ns):
        page_number_node = section_node.find("w:pgNumType", word_ns)
        if page_number_node is None:
            section_types.append({"format": "", "start": None})
            continue
        section_types.append(
            {
                "format": page_number_node.get(f"{{{word_ns['w']}}}fmt", "") or "",
                "start": page_number_node.get(f"{{{word_ns['w']}}}start", "") or None,
            }
        )
    return section_types


def test_finalize_deliverable_docx_syncs_visible_toc_and_bridges_empty_heading() -> None:
    with TemporaryDirectory(prefix="deliverable_finalizer_") as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        _create_finalizer_sample_docx(docx_path)

        report = finalize_deliverable_docx(
            docx_path,
            school_profile="guokai_default",
            cover_metadata={"student_id": "2445001250583"},
            thesis_title="终稿一致性测试",
        )
        assert report["heading_bridge_rewrite"]["inserted_paragraph_count"] == 0
        if report["toc_sync"]["available"]:
            assert report["toc_visible_check"]["passed"] is True
            assert report["toc_convergence"]["passed"] is True
            assert 1 <= len(report["toc_convergence"]["rounds"]) <= 3

            aligned = inspect_visible_toc_alignment(
                docx_path,
                school_profile="guokai_default",
                expected_entries=report["toc_sync"]["entries"],
            )
            assert aligned["passed"] is True
            rebuilt_toc = build_static_toc_entries(docx_path, school_profile="guokai_default")
            assert rebuilt_toc["available"] is True
            assert rebuilt_toc["entries"]
        if report["front_matter_cleanup"]["available"]:
            assert report["front_matter_cleanup"]["removed_paragraph_count"] >= 1
            assert report["front_matter_cleanup"]["page_break_before_set"] is True

        output_doc = Document(str(docx_path))
        all_text = "\n".join(paragraph.text for paragraph in output_doc.paragraphs)
        assert "[1][2]" not in all_text
        assert "本节先对相关内容作出总体说明，后文再结合具体部分展开论述。" not in all_text
        assert "下文将围绕研究方法展开具体论述。" not in all_text
        method_heading_index = next(
            index for index, paragraph in enumerate(output_doc.paragraphs)
            if paragraph.text.strip() == "二、研究方法"
        )
        method_intro = ""
        for paragraph in output_doc.paragraphs[method_heading_index + 1 :]:
            text = paragraph.text.strip()
            if not text:
                continue
            method_intro = text
            break
        assert method_intro
        assert "文献分析法" in method_intro or "研究方法" in method_intro
        if report["front_matter_cleanup"]["available"]:
            abstract_index = next(
                index for index, paragraph in enumerate(output_doc.paragraphs)
                if paragraph.text.strip() in {"摘要", "摘 要"}
            )
            previous_paragraph = output_doc.paragraphs[abstract_index - 1]
            assert previous_paragraph.text.strip() != ""
            assert not any(
                str(node.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type", "") or "").strip()
                in {"", "page"}
                for node in previous_paragraph._p.xpath(".//w:br")
            )
            assert output_doc.paragraphs[abstract_index].paragraph_format.page_break_before is True


def test_finalize_deliverable_docx_normalizes_front_matter_page_number_formats() -> None:
    with TemporaryDirectory(prefix="deliverable_page_number_") as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        builder = DocxBuilder(profile="guokai_default")
        builder.doc.add_paragraph("国家开放大学")
        builder.doc.add_paragraph("本科毕业论文")
        builder.start_section(
            section_start="new_page",
            page_number_start=1,
            enable_page_number=False,
            page_number_format="upperRoman",
            header_image="",
        )
        builder.doc.add_paragraph("目录")
        builder.doc.add_paragraph("摘要")
        builder.start_section(
            section_start="new_page",
            page_number_start=1,
            enable_page_number=True,
            page_number_format="decimal",
            header_image="",
        )
        builder.doc.add_paragraph("一、绪论", style="Heading 1")
        builder.doc.add_paragraph("正文内容。")
        builder.save_to_path(docx_path)

        report = finalize_deliverable_docx(
            docx_path,
            school_profile="guokai_default",
            thesis_title="页码格式终稿测试",
        )

        formats = [item["format"] for item in _read_section_page_number_types(docx_path)]
        assert report["page_number_normalization"]["available"] is True
        assert "upperRoman" in formats
        assert "decimal" in formats


def test_production_finalization_does_not_delete_existing_citations() -> None:
    with TemporaryDirectory(prefix="deliverable_citation_preserve_") as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        _create_finalizer_sample_docx(docx_path)

        report = finalize_deliverable_docx(
            docx_path,
            school_profile="guokai_default",
            thesis_title="生产引用保留测试",
            citation_seed_enabled=False,
            normalize_citation_density_enabled=False,
            normalize_reference_order_enabled=False,
        )

        all_text = "\n".join(paragraph.text for paragraph in Document(str(docx_path)).paragraphs)
        assert "[1][2]" in all_text
        assert report["citation_density_rewrite"]["reason"] == "disabled_for_production"


def test_finalize_deliverable_docx_can_include_abstract_in_static_toc() -> None:
    with TemporaryDirectory(prefix="deliverable_toc_abstract_") as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        _create_finalizer_sample_docx(docx_path)

        report = finalize_deliverable_docx(
            docx_path,
            school_profile="guokai_default",
            thesis_title="摘要入目录测试",
            include_front_matter_titles_in_toc=["摘要"],
        )

        assert report["toc_sync"]["available"] is True
        synced_titles = [str(item.get("title", "") or "").strip() for item in report["toc_sync"]["entries"]]
        assert synced_titles[0] in {"摘要", "摘 要"}

        visible = inspect_visible_toc_alignment(
            docx_path,
            school_profile="guokai_default",
            expected_entries=report["toc_sync"]["entries"],
            include_front_matter_titles_in_toc=["摘要"],
        )
        assert visible["passed"] is True
        visible_titles = [str(item.get("title", "") or "").strip() for item in visible["visible_entries"]]
        assert visible_titles[0] in {"摘要", "摘 要"}


def test_visible_toc_blocks_stale_page_number_and_missing_third_level() -> None:
    """附件4要求目录标到三级且页码按最终正文同步；两类历史错误都必须阻断。"""
    with TemporaryDirectory(prefix="deliverable_toc_regression_") as temp_dir:
        docx_path = Path(temp_dir) / "stale_toc.docx"
        document = Document()
        document.add_paragraph("目录")
        document.add_paragraph("一、绪论\t1")
        second = document.add_paragraph("（一）研究背景\t1")
        second.paragraph_format.left_indent = Cm(0.75)
        document.add_paragraph("摘要")
        document.add_paragraph("摘要内容用于建立目录分界。")
        document.add_page_break()
        document.add_paragraph("一、绪论", style="Heading 1")
        document.add_paragraph("（一）研究背景", style="Heading 2")
        document.add_paragraph("1. 慢病护理服务流程", style="Heading 3")
        document.save(str(docx_path))

        expected_entries = [
            {"title": "一、绪论", "normalized_title": "一、绪论", "level": 1, "page_number": 2, "page_label": "2"},
            {"title": "（一）研究背景", "normalized_title": "（一）研究背景", "level": 2, "page_number": 2, "page_label": "2"},
            {"title": "1. 慢病护理服务流程", "normalized_title": "1.慢病护理服务流程", "level": 3, "page_number": 2, "page_label": "2"},
        ]

        alignment = inspect_visible_toc_alignment(
            docx_path,
            school_profile="guokai_default",
            expected_entries=expected_entries,
        )

        assert alignment["passed"] is False
        assert len(alignment["mismatches"]) >= 1


def test_build_run_summary_payload_prefers_explicit_verification_reports() -> None:
    with TemporaryDirectory(prefix="run_summary_payload_") as temp_dir:
        output_path = Path(temp_dir) / "sample.docx"
        output_path.write_bytes(b"fake-docx")

        request = build_document_request(
            mode="revision",
            school_profile="guokai_default",
            output_path=str(output_path),
        )
        payload = build_run_summary_payload(
            build_request=request,
            thesis_config=None,
            output_path=output_path,
            stage_summary={"document": {"status": "success"}},
            reference_summary={"total_count": 8},
            style_lint_report={"passed": True},
            render_validation={"available": True, "passed": True},
            docx_verification={"overall_result": "PASS", "checks": [{"name": "demo"}]},
        )

        assert payload["verification"]["check_count"] == 1
        assert payload["render_validation"]["available"] is True
        assert payload["style_lint"]["passed"] is True


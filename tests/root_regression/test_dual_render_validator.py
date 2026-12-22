"""WPS/LibreOffice 双渲染门禁回归。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

import src.core.dual_render_validator as dual_render_validator


def _validate_with_mock_pdf_artifacts(source, **kwargs):
    """分页协议单测：明确生成合成 PDF，不充当真实渲染验收。"""
    import fitz
    original_wps = dual_render_validator._wps_export
    original_payload = dual_render_validator.render_validation_to_payload

    def create_pdf(path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with fitz.open() as pdf:
            pdf.new_page().insert_text((72, 72), "Synthetic renderer fixture")
            pdf.save(path)
        return str(path)

    def wps(source_path, pdf_path):
        result = original_wps(source_path, pdf_path)
        result["pdf_path"] = create_pdf(pdf_path)
        return result

    def payload(value):
        result = original_payload(value)
        result["output_pdf_path"] = create_pdf(Path(kwargs["artifact_dir"]) / "lo.pdf")
        return result

    dual_render_validator._wps_export = wps
    dual_render_validator.render_validation_to_payload = payload
    try:
        return dual_render_validator.validate_dual_render(source, require_toc=False, **kwargs)
    finally:
        dual_render_validator._wps_export = original_wps
        dual_render_validator.render_validation_to_payload = original_payload


def test_page_count_difference_blocks_dual_render_when_over_one_page() -> None:
    with TemporaryDirectory(prefix="dual_render_warning_") as temp_dir:
        source = Path(temp_dir) / "proposal.docx"
        source.write_bytes(b"placeholder")
        original_wps = dual_render_validator._wps_export
        original_lo = dual_render_validator.validate_blank_numbered_pages
        original_payload = dual_render_validator.render_validation_to_payload
        try:
            dual_render_validator._wps_export = lambda docx_path, pdf_path: {
                "available": True,
                "success": True,
                "backend": "wps_com",
                "message": "ok",
                "pdf_path": str(pdf_path),
                "page_metrics": [
                    {"page_number": 1, "line_count": 5, "text": "论文框架\n注：不够可另加附页。"},
                    {"page_number": 2, "line_count": 5, "text": "正文"},
                    {"page_number": 3, "line_count": 5, "text": "结尾"},
                ],
            }
            dual_render_validator.validate_blank_numbered_pages = lambda docx_path, **options: object()
            dual_render_validator.render_validation_to_payload = lambda result: {
                "available": True,
                "passed": True,
                "pdf_export_succeeded": True,
                "page_metrics": [
                    {"page_number": index, "line_count": 5, "text": "交叉渲染"}
                    for index in range(1, 6)
                ],
            }
            report = _validate_with_mock_pdf_artifacts(
                source,
                required_texts=["论文框架", "注：不够可另加附页。"],
                artifact_dir=Path(temp_dir) / "artifacts",
            )
        finally:
            dual_render_validator._wps_export = original_wps
            dual_render_validator.validate_blank_numbered_pages = original_lo
            dual_render_validator.render_validation_to_payload = original_payload

        assert report["passed"] is False
        assert "wps_libreoffice_page_count_difference_over_one" in report["failures"]
        assert "wps_libreoffice_page_count_difference_over_one" not in report["warnings"]


def test_required_text_missing_still_blocks_dual_render() -> None:
    with TemporaryDirectory(prefix="dual_render_missing_") as temp_dir:
        source = Path(temp_dir) / "proposal.docx"
        source.write_bytes(b"placeholder")
        original_wps = dual_render_validator._wps_export
        original_lo = dual_render_validator.validate_blank_numbered_pages
        original_payload = dual_render_validator.render_validation_to_payload
        try:
            dual_render_validator._wps_export = lambda docx_path, pdf_path: {
                "available": True,
                "success": True,
                "backend": "wps_com",
                "message": "ok",
                "pdf_path": str(pdf_path),
                "page_metrics": [{"page_number": 1, "line_count": 5, "text": "没有目标文本"}],
            }
            dual_render_validator.validate_blank_numbered_pages = lambda docx_path, **options: object()
            dual_render_validator.render_validation_to_payload = lambda result: {
                "available": True,
                "passed": True,
                "pdf_export_succeeded": True,
                "page_metrics": [{"page_number": 1, "line_count": 5, "text": "交叉渲染"}],
            }
            report = _validate_with_mock_pdf_artifacts(
                source,
                required_texts=["注：不够可另加附页。"],
                artifact_dir=Path(temp_dir) / "artifacts",
            )
        finally:
            dual_render_validator._wps_export = original_wps
            dual_render_validator.validate_blank_numbered_pages = original_lo
            dual_render_validator.render_validation_to_payload = original_payload

        assert report["passed"] is False
        assert any(str(item).startswith("wps_required_text_missing:") for item in report["failures"])


def test_known_table_pagination_difference_can_be_a_proposal_warning() -> None:
    """仅开题报告显式启用时，已知跨页表格差异改为警告，其他门禁仍有效。"""
    with TemporaryDirectory(prefix="dual_render_proposal_warning_") as temp_dir:
        source = Path(temp_dir) / "proposal.docx"
        source.write_bytes(b"placeholder")
        original_wps = dual_render_validator._wps_export
        original_lo = dual_render_validator.validate_blank_numbered_pages
        original_payload = dual_render_validator.render_validation_to_payload
        try:
            dual_render_validator._wps_export = lambda docx_path, pdf_path: {
                "available": True,
                "success": True,
                "backend": "wps_com",
                "message": "ok",
                "pdf_path": str(pdf_path),
                "page_metrics": [
                    {"page_number": index, "line_count": 8, "text": "论文框架 注：不够可另加附页。"}
                    for index in range(1, 4)
                ],
            }
            dual_render_validator.validate_blank_numbered_pages = lambda docx_path, **options: object()
            dual_render_validator.render_validation_to_payload = lambda result: {
                "available": True,
                "passed": True,
                "pdf_export_succeeded": True,
                "page_metrics": [
                    {"page_number": index, "line_count": 8, "text": "论文框架 注：不够可另加附页。"}
                    for index in range(1, 6)
                ],
            }
            report = _validate_with_mock_pdf_artifacts(
                source,
                required_texts=["论文框架", "注：不够可另加附页。"],
                artifact_dir=Path(temp_dir) / "artifacts",
                allow_known_table_pagination_difference=True,
            )
        finally:
            dual_render_validator._wps_export = original_wps
            dual_render_validator.validate_blank_numbered_pages = original_lo
            dual_render_validator.render_validation_to_payload = original_payload

        assert report["passed"] is True
        assert "wps_libreoffice_page_count_difference_over_one" not in report["failures"]
        assert "wps_libreoffice_page_count_difference_over_one_known_table_pagination" in report["warnings"]


def test_compatible_pagination_difference_is_warning_only_when_both_renderers_keep_anchors() -> None:
    """正文双渲染仅因字体换行差异分页时，不误拦截 WPS 已验证的终稿。"""
    with TemporaryDirectory(prefix="dual_render_compatible_warning_") as temp_dir:
        source = Path(temp_dir) / "thesis.docx"
        source.write_bytes(b"placeholder")
        original_wps = dual_render_validator._wps_export
        original_lo = dual_render_validator.validate_blank_numbered_pages
        original_payload = dual_render_validator.render_validation_to_payload
        try:
            dual_render_validator._wps_export = lambda docx_path, pdf_path: {
                "available": True,
                "success": True,
                "backend": "wps_com",
                "message": "ok",
                "pdf_path": str(pdf_path),
                "page_metrics": [
                    {"page_number": index, "line_count": 8, "text": "回归学生 论文题目 绪论 参考文献"}
                    for index in range(1, 6)
                ],
            }
            dual_render_validator.validate_blank_numbered_pages = lambda docx_path, **options: object()
            dual_render_validator.render_validation_to_payload = lambda result: {
                "available": True,
                "passed": True,
                "pdf_export_succeeded": True,
                "page_metrics": [
                    {"page_number": index, "line_count": 8, "text": "回归学生 论文题目 绪论 参考文献"}
                    for index in range(1, 8)
                ],
            }
            report = _validate_with_mock_pdf_artifacts(
                source,
                required_texts=["回归学生", "论文题目", "绪论", "参考文献"],
                artifact_dir=Path(temp_dir) / "artifacts",
                allow_compatible_pagination_difference=True,
            )
        finally:
            dual_render_validator._wps_export = original_wps
            dual_render_validator.validate_blank_numbered_pages = original_lo
            dual_render_validator.render_validation_to_payload = original_payload

        assert report["passed"] is True
        assert "wps_libreoffice_page_count_difference_over_one_compatible_layout" in report["warnings"]


def test_compatible_pagination_difference_still_blocks_when_cross_renderer_loses_anchor() -> None:
    """不能因为允许兼容性模式就放过交叉渲染丢失正文关键锚点。"""
    with TemporaryDirectory(prefix="dual_render_anchor_missing_") as temp_dir:
        source = Path(temp_dir) / "thesis.docx"
        source.write_bytes(b"placeholder")
        original_wps = dual_render_validator._wps_export
        original_lo = dual_render_validator.validate_blank_numbered_pages
        original_payload = dual_render_validator.render_validation_to_payload
        try:
            dual_render_validator._wps_export = lambda docx_path, pdf_path: {
                "available": True,
                "success": True,
                "page_metrics": [
                    {"page_number": index, "line_count": 8, "text": "回归学生 论文题目 绪论 参考文献"}
                    for index in range(1, 5)
                ],
            }
            dual_render_validator.validate_blank_numbered_pages = lambda docx_path, **options: object()
            dual_render_validator.render_validation_to_payload = lambda result: {
                "available": True,
                "passed": True,
                "pdf_export_succeeded": True,
                "page_metrics": [
                    {"page_number": index, "line_count": 8, "text": "回归学生 论文题目 参考文献"}
                    for index in range(1, 7)
                ],
            }
            report = _validate_with_mock_pdf_artifacts(
                source,
                required_texts=["回归学生", "论文题目", "绪论", "参考文献"],
                artifact_dir=Path(temp_dir) / "artifacts",
                allow_compatible_pagination_difference=True,
            )
        finally:
            dual_render_validator._wps_export = original_wps
            dual_render_validator.validate_blank_numbered_pages = original_lo
            dual_render_validator.render_validation_to_payload = original_payload

        assert report["passed"] is False
        assert "wps_libreoffice_page_count_difference_over_one" in report["failures"]
        assert any(item.startswith("libreoffice_required_text_missing:绪论") for item in report["failures"])


if __name__ == "__main__":
    test_page_count_difference_blocks_dual_render_when_over_one_page()
    test_required_text_missing_still_blocks_dual_render()
    test_known_table_pagination_difference_can_be_a_proposal_warning()
    test_compatible_pagination_difference_is_warning_only_when_both_renderers_keep_anchors()
    test_compatible_pagination_difference_still_blocks_when_cross_renderer_loses_anchor()
    print("test_dual_render_validator: PASS")

"""统一文档管线契约测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from src.core.document_pipeline import build_standard_artifact_paths
from src.core.document_pipeline_models import RevisionRequest
from src.core.word_modifier import WordModifier
from test_trellis_support import isolated_trellis_env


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


def _create_sample_revision_docx(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("国家开放大学")
    doc.add_paragraph("本科毕业论文")
    doc.add_paragraph("家校社协同视角下小学生心理危机干预研究")
    doc.add_paragraph("一、绪论", style="Heading 1")
    doc.add_paragraph("原始正文内容，用于验证导师意见修改链的统一 artifact 输出。")
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献[J]. 测试, 2024(01): 1-2.")
    doc.save(str(path))


def test_standard_artifact_keys_are_fixed() -> None:
    with TemporaryDirectory(prefix="artifact_contract_") as temp_dir:
        output_path = Path(temp_dir) / "sample.docx"
        artifact_paths = build_standard_artifact_paths(output_path)
        assert set(artifact_paths.keys()) == EXPECTED_ARTIFACT_KEYS


def test_word_modifier_revision_result_writes_unified_artifacts() -> None:
    with TemporaryDirectory(prefix="revision_contract_") as temp_dir:
        with isolated_trellis_env(Path(temp_dir)):
            source_path = Path(temp_dir) / "2445001250550_王书航_小学教育_家校社协同视角下小学生心理危机干预研究.docx"
            _create_sample_revision_docx(source_path)

            modifier = WordModifier(str(source_path), school_profile="guokai_default")
            request = RevisionRequest(
                source_docx=str(source_path),
                school_profile="guokai_default",
                instruction_text="补充绪论内容",
                metadata={
                    "student_name": "王书航",
                    "student_id": "2445001250550",
                    "major": "小学教育",
                    "advisor": "王伟",
                    "college": "贵港开放大学",
                    "branch_school": "广西开放大学",
                    "learning_center": "桂平市学习中心",
                    "thesis_title": "家校社协同视角下小学生心理危机干预研究",
                },
                generated_replacements={
                    "补充绪论内容": "这是修订后的绪论第一段。\n\n这是修订后的绪论第二段。"
                },
            )
            modifier.apply_revision_request(request)
            result = modifier.save_revision_result(request, verify=True)

            assert result.mode == "revision"
            assert set(result.artifact_paths.keys()) == EXPECTED_ARTIFACT_KEYS

            revision_report = json.loads(
                Path(result.artifact_paths["revision_report_path"]).read_text(encoding="utf-8")
            )
            semantic_model = json.loads(
                Path(result.artifact_paths["semantic_model_path"]).read_text(encoding="utf-8")
            )
            run_summary = json.loads(
                Path(result.artifact_paths["run_summary_path"]).read_text(encoding="utf-8")
            )
            render_validation = json.loads(
                Path(result.artifact_paths["render_validation_path"]).read_text(encoding="utf-8")
            )
            citation_alignment = json.loads(
                Path(result.artifact_paths["citation_alignment_report_path"]).read_text(encoding="utf-8")
            )
            memory_ingest = json.loads(
                Path(result.artifact_paths["memory_ingest_report_path"]).read_text(encoding="utf-8")
            )
            promotion_report = json.loads(
                Path(result.artifact_paths["spec_promotion_report_path"]).read_text(encoding="utf-8")
            )

            assert revision_report["available"] is True
            assert revision_report["instruction_count"] == 1
            assert semantic_model["mode"] == "revision"
            assert semantic_model["cover_metadata"]["student_name"] == "王书航"
            assert run_summary["verification"]["check_count"] > 0
            assert run_summary["trellis_task_id"]
            assert run_summary["official_template_baseline_check"] is True
            assert "full_render_regression_confirmed" in run_summary
            assert run_summary["official_baseline_docx"].endswith("国家开放大学本科毕业论文排版装订样式.docx")
            assert run_summary["writing_spec_docx"].endswith("国家开放大学非学位毕业论文（设计）写作规范.docx")
            assert "available" in render_validation
            assert citation_alignment["available"] is True
            assert memory_ingest["observed_count"] >= 1
            assert "promoted_rules" in promotion_report


if __name__ == "__main__":
    test_standard_artifact_keys_are_fixed()
    test_word_modifier_revision_result_writes_unified_artifacts()
    print("test_document_pipeline_contract: PASS")


"""重建链 artifact 与 Trellis 回写回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from docx import Document

import src.tools.rebuild_existing_thesis_docx as rebuild_tool
from src.core.document_pipeline import build_standard_artifact_paths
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


def test_rebuild_existing_docx_writes_real_style_lint_artifacts() -> None:
    fake_parsed = SimpleNamespace(
        path=Path("2445001250606_封浩_行政管理_示例题目.docx"),
        tables=[
            SimpleNamespace(
                rows=[
                    ["国家开放大学\n本科毕业论文"],
                    ["", "题目", "示例题目", ""],
                    ["", "姓名", "封浩", "教育层次", "本科", "学号", "2445001250606"],
                    [
                        "",
                        "分部 广西开放大学 / 专业 行政管理 / 学院（分校） 贵港开放大学 / 指导教师 王老师 / 学习中心 桂平市学习中心",
                    ],
                ]
            )
        ],
        paragraphs=[
            "国家开放大学",
            "摘要",
            "这是摘要正文。",
            "关键词：国开论文；封面解析",
            "一、绪论",
            "（一）研究背景",
            (
                "首先，本文说明研究背景。其次，本文分析现实问题。再次，本文讨论形成原因。"
                "最后，本文提出对策建议。综上所述，本文具有重要意义。"
            ),
            "参考文献",
            "[1] 示例文献[J]. 测试, 2024(01): 1-2.",
        ],
        headings=[
            SimpleNamespace(text="摘要", level=1),
            SimpleNamespace(text="一、绪论", level=1),
            SimpleNamespace(text="（一）研究背景", level=2),
            SimpleNamespace(text="参考文献", level=1),
        ],
        import_text=(
            "摘要\n这是摘要正文。\n关键词：国开论文；封面解析\n"
            "一、绪论\n（一）研究背景\n"
            "首先，本文说明研究背景。其次，本文分析现实问题。再次，本文讨论形成原因。"
            "最后，本文提出对策建议。综上所述，本文具有重要意义。\n"
            "参考文献\n[1] 示例文献[J]. 测试, 2024(01): 1-2."
        ),
    )

    original_quick_parse_docx = rebuild_tool.quick_parse_docx
    try:
        rebuild_tool.quick_parse_docx = lambda _: fake_parsed
        with TemporaryDirectory(prefix="rebuild_artifact_test_") as temp_dir:
            with isolated_trellis_env(Path(temp_dir)):
                source_path = Path(temp_dir) / "dummy.docx"
                source_document = Document()
                source_document.add_paragraph("用于材料登记门禁的最小旧稿。")
                source_document.save(str(source_path))
                output_path = Path(temp_dir) / "rebuild_output.docx"
                artifact_paths = {
                    key: str(value)
                    for key, value in build_standard_artifact_paths(output_path).items()
                }
                try:
                    rebuild_tool.rebuild_existing_docx(
                        source_path=source_path,
                        output_path=output_path,
                        school_profile="guokai_default",
                    )
                except RuntimeError as exc:
                    assert "结构化验收" in str(exc) or "封面必填字段缺失" in str(exc)
                else:
                    raise AssertionError("无效旧稿应被终稿硬门禁阻断")

                assert set(artifact_paths.keys()) == EXPECTED_ARTIFACT_KEYS, "重建链 artifact 键名未统一"

                style_lint_path = Path(artifact_paths["style_lint_report_path"])
                run_summary_path = Path(artifact_paths["run_summary_path"])
                semantic_model_path = Path(artifact_paths["semantic_model_path"])
                memory_ingest_path = Path(artifact_paths["memory_ingest_report_path"])
                promotion_path = Path(artifact_paths["spec_promotion_report_path"])
                snapshot_path = Path(artifact_paths["trellis_task_snapshot_path"])

                assert style_lint_path.exists()
                assert run_summary_path.exists()
                assert semantic_model_path.exists()
                assert memory_ingest_path.exists()
                assert promotion_path.exists()
                assert snapshot_path.exists()

                style_lint_report = json.loads(style_lint_path.read_text(encoding="utf-8"))
                run_summary = json.loads(run_summary_path.read_text(encoding="utf-8"))
                memory_ingest = json.loads(memory_ingest_path.read_text(encoding="utf-8"))

                assert style_lint_report["source"] == "rebuild_existing_docx"
                assert isinstance(style_lint_report["passed"], bool)
                assert run_summary["trellis_task_id"]
                assert memory_ingest["task_id"] == run_summary["trellis_task_id"]
    finally:
        rebuild_tool.quick_parse_docx = original_quick_parse_docx


if __name__ == "__main__":
    test_rebuild_existing_docx_writes_real_style_lint_artifacts()
    print("test_rebuild_artifacts: PASS")


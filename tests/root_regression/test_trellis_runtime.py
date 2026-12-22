"""Trellis 运行层记忆闭环回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from src.core.document_pipeline import build_standard_artifact_paths
from src.core.trellis_runtime import (
    ensure_trellis_project_structure,
    finalize_trellis_task,
    prepare_trellis_task_context,
)
from test_trellis_support import isolated_trellis_env


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _infer_docx_from_artifacts(artifact_paths: dict[str, str]) -> Path:
    run_summary_path = Path(artifact_paths["run_summary_path"])
    artifact_dir = run_summary_path.parent
    if artifact_dir.parent.name == "_artifacts":
        return artifact_dir.parent.parent / f"{artifact_dir.name}.docx"
    return artifact_dir.parent / f"{artifact_dir.name[:-len('_artifacts')]}.docx"


def _write_valid_docx(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("国家开放大学")
    doc.add_paragraph("本科毕业论文")
    doc.add_paragraph("一、绪论", style="Heading 1")
    doc.add_paragraph("这是用于 Trellis 终稿候选门禁的有效 Word 正文。")
    doc.add_paragraph("参考文献", style="Heading 1")
    doc.add_paragraph("[1] 示例文献[J]. 测试, 2024(01): 1-2.")
    doc.save(str(path))


def _materialize_artifacts(artifact_paths: dict[str, str], *, create_docx: bool = True) -> None:
    docx_path = _infer_docx_from_artifacts(artifact_paths)
    if create_docx:
        _write_valid_docx(docx_path)
    for key, raw_path in artifact_paths.items():
        path = Path(raw_path)
        if key == "run_summary_path":
            _write_json(
                path,
                {
                    "output": {
                        "thesis_path": str(docx_path.resolve()),
                        "thesis_size_bytes": docx_path.stat().st_size if docx_path.exists() else 0,
                    },
                    "layout_template": {
                        "layout_template_source": "templates/guokaida_template.docx",
                        "layout_template_mode": "official_template",
                        "legacy_reference_sample_used": False,
                    }
                },
            )
        else:
            _write_json(path, {"placeholder": key})


def test_trellis_runtime_promotes_verified_rules_and_exports_mirrors() -> None:
    with TemporaryDirectory(prefix="trellis_runtime_") as temp_dir:
        base_dir = Path(temp_dir)
        with isolated_trellis_env(base_dir):
            roots = ensure_trellis_project_structure()
            assert Path(roots["trellis_root"]).exists()
            assert Path(roots["memory_root"]).exists()
            assert Path(roots["rule_pack_mirror_root"]).exists()
            assert Path(roots["workflow_state_mirror_root"]).exists()

            metadata = {
                "school_name": "国家开放大学",
                "major": "行政管理",
                "student_name": "罗永良",
                "student_id": "2445001250600",
                "thesis_title": "数字政府建设背景下富川瑶族自治县县域政务服务效能提升研究",
            }
            instructions = ["正文引用必须改成右上角上标，且单句只保留一次引用。"]
            context = prepare_trellis_task_context(
                mode="revision",
                school_profile="guokai_default",
                metadata=metadata,
                revision_instructions=instructions,
                document_type="thesis",
                document_title=metadata["thesis_title"],
            )

            artifact_paths = build_standard_artifact_paths(base_dir / "deliverable_v1.docx")
            _materialize_artifacts(artifact_paths)
            verification_report = {
                "overall_result": "PASS",
                "checks": [
                    {"name": "toc_visible_matches_body", "status": "PASS"},
                    {"name": "body_citation_superscript_compliant", "status": "PASS"},
                ],
            }
            render_validation = {"available": True, "passed": True}
            style_lint_report = {"passed": True, "issues": []}

            updates = finalize_trellis_task(
                context=context,
                artifact_paths=artifact_paths,
                verification_report=verification_report,
                render_validation=render_validation,
                style_lint_report=style_lint_report,
                revision_instructions=instructions,
                run_summary={
                    "layout_template": {
                        "layout_template_source": "templates/guokaida_template.docx",
                        "layout_template_mode": "official_template",
                        "legacy_reference_sample_used": False,
                    }
                },
            )

            assert updates["verification_gate_summary"]["passed"] is True
            assert updates["memory_updates"]["promoted_rule_ids"]

            verified_path = base_dir / ".trellis" / "memory" / context.memory_bucket / "verified.json"
            observed_path = base_dir / ".trellis" / "memory" / context.memory_bucket / "observed.json"
            mirror_verified_path = base_dir / "rule_packs_mirror" / context.memory_bucket / "verified_rules.json"
            workflow_state_path = base_dir / "workflow_states_mirror" / f"{context.task_id}.json"
            dev_log_path = base_dir / ".claude" / "dev-log.md"

            verified_rules = json.loads(verified_path.read_text(encoding="utf-8"))
            observed_rules = json.loads(observed_path.read_text(encoding="utf-8"))
            assert verified_rules
            assert observed_rules
            assert mirror_verified_path.exists()
            assert workflow_state_path.exists()
            assert dev_log_path.exists()


def test_trellis_runtime_reloads_verified_rules_and_marks_regressions() -> None:
    with TemporaryDirectory(prefix="trellis_runtime_regression_") as temp_dir:
        base_dir = Path(temp_dir)
        with isolated_trellis_env(base_dir):
            metadata = {
                "school_name": "国家开放大学",
                "major": "行政管理",
                "student_name": "封浩",
                "student_id": "2445001250606",
                "thesis_title": "宜州区铜鼓传承保护中心公共文化服务绩效考核改革研究",
            }
            instructions = ["删除章首模板化导语，正文直接进入案例对象和问题分析。"]

            first_context = prepare_trellis_task_context(
                mode="revision",
                school_profile="guokai_default",
                metadata=metadata,
                revision_instructions=instructions,
                document_type="thesis",
                document_title=metadata["thesis_title"],
            )
            first_artifacts = build_standard_artifact_paths(base_dir / "deliverable_pass.docx")
            _materialize_artifacts(first_artifacts)
            first_updates = finalize_trellis_task(
                context=first_context,
                artifact_paths=first_artifacts,
                verification_report={"overall_result": "PASS", "checks": [{"name": "heading_has_body_content", "status": "PASS"}]},
                render_validation={"available": True, "passed": True},
                style_lint_report={"passed": True, "issues": []},
                revision_instructions=instructions,
                run_summary={"layout_template": {"layout_template_source": "templates/guokaida_template.docx", "layout_template_mode": "official_template", "legacy_reference_sample_used": False}},
            )

            second_context = prepare_trellis_task_context(
                mode="revision",
                school_profile="guokai_default",
                metadata=metadata,
                revision_instructions=instructions,
                document_type="thesis",
                document_title=metadata["thesis_title"],
            )
            assert set(first_updates["memory_updates"]["promoted_rule_ids"]).issubset(set(second_context.preloaded_rule_refs))

            second_artifacts = build_standard_artifact_paths(base_dir / "deliverable_fail.docx")
            _materialize_artifacts(second_artifacts)
            second_updates = finalize_trellis_task(
                context=second_context,
                artifact_paths=second_artifacts,
                verification_report={
                    "overall_result": "FAIL",
                    "checks": [{"name": "heading_has_body_content", "status": "FAIL"}],
                },
                render_validation={"available": True, "passed": False},
                style_lint_report={"passed": False, "issues": [{"issue_type": "meta_narration_opening"}]},
                revision_instructions=instructions,
                run_summary={"layout_template": {"layout_template_source": "templates/guokaida_template.docx", "layout_template_mode": "official_template", "legacy_reference_sample_used": False}},
            )

            assert second_updates["verification_gate_summary"]["passed"] is False
            assert second_updates["memory_updates"]["memory_hits"]
            assert second_updates["memory_updates"]["regressed_rule_ids"]

            regressed_path = base_dir / ".trellis" / "memory" / second_context.memory_bucket / "regressed.json"
            regressed_rules = json.loads(regressed_path.read_text(encoding="utf-8"))
            regressed_ids = {item["rule_id"] for item in regressed_rules}
            assert set(second_updates["memory_updates"]["regressed_rule_ids"]).issubset(regressed_ids)


def test_trellis_runtime_rejects_pass_reports_when_final_docx_is_missing() -> None:
    with TemporaryDirectory(prefix="trellis_runtime_missing_docx_") as temp_dir:
        base_dir = Path(temp_dir)
        with isolated_trellis_env(base_dir):
            context = prepare_trellis_task_context(
                mode="revision",
                school_profile="guokai_default",
                metadata={"school_name": "国家开放大学", "major": "行政管理", "student_name": "测试学生"},
                revision_instructions=["终稿候选文件必须真实存在。"],
                document_type="thesis",
                document_title="终稿候选门禁测试",
            )
            artifact_paths = build_standard_artifact_paths(base_dir / "deliverable_missing.docx")
            _materialize_artifacts(artifact_paths, create_docx=False)

            updates = finalize_trellis_task(
                context=context,
                artifact_paths=artifact_paths,
                verification_report={"overall_result": "PASS", "checks": [{"name": "toc_visible_matches_body", "status": "PASS"}]},
                render_validation={"available": True, "passed": True},
                style_lint_report={"passed": True, "issues": []},
                revision_instructions=["终稿候选文件必须真实存在。"],
                run_summary=json.loads(Path(artifact_paths["run_summary_path"]).read_text(encoding="utf-8")),
            )

            gate = updates["verification_gate_summary"]
            assert gate["passed"] is False
            assert "final_docx_missing" in gate["final_candidate_integrity"]["issues"]
            assert updates["task_snapshot"]["status"] == "check_failed"


if __name__ == "__main__":
    test_trellis_runtime_promotes_verified_rules_and_exports_mirrors()
    test_trellis_runtime_reloads_verified_rules_and_marks_regressions()
    test_trellis_runtime_rejects_pass_reports_when_final_docx_is_missing()
    print("test_trellis_runtime: PASS")


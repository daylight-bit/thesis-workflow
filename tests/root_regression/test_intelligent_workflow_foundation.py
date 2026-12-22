"""材料分类、规则合并和用户反馈闭环的基础回归。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.document_pipeline import build_document_request
from src.core.document_spec import SpecLayer, merge_document_spec
from src.core.material_manifest import build_material_manifest, inspect_material
from src.core.quality_feedback import (
    QualityFeedbackCase,
    QualityFeedbackError,
    promotion_requires_confirmation,
    write_feedback_case,
)


def test_exemplar_is_reference_only_and_cannot_override_official_spec() -> None:
    merged = merge_document_spec(
        [
            SpecLayer(
                scope="school",
                source_id="official-guideline",
                official=True,
                values={"body": {"font": "宋体", "size_pt": 12}},
            ),
            SpecLayer(
                scope="exemplar",
                source_id="excellent-sample",
                reference_only=True,
                values={"body": {"font": "仿宋", "size_pt": 10.5}},
            ),
        ]
    )
    assert merged["resolved"]["body"] == {"font": "宋体", "size_pt": 12}
    assert "body.font" in merged["reference_hints"]
    assert merged["ready_for_final_build"] is True


def test_task_rule_conflicting_with_official_spec_requires_confirmation() -> None:
    merged = merge_document_spec(
        [
            SpecLayer(scope="school", source_id="official", official=True, values={"margin": {"top_cm": 2.5}}),
            SpecLayer(scope="task", source_id="chat-request", values={"margin": {"top_cm": 2.0}}),
        ]
    )
    assert merged["resolved"]["margin"]["top_cm"] == 2.5
    assert merged["requires_confirmation"] is True
    assert merged["conflicts"][0]["resolution"] == "keep_official"


def test_material_manifest_hashes_files_and_blocks_role_collision() -> None:
    with TemporaryDirectory(prefix="material_manifest_") as temp_dir:
        sample = Path(temp_dir) / "sample.docx"
        sample.write_bytes(b"docx-placeholder")
        official = inspect_material(sample, role="official_template")
        exemplar = inspect_material(sample, role="exemplar")
        manifest = build_material_manifest([official, exemplar], task_id="task-1")

        assert len(official.sha256) == 64
        assert manifest["ready_for_final_build"] is False
        assert manifest["conflicts"][0]["reason"] == "same_file_has_official_and_exemplar_roles"


def test_feedback_case_requires_regression_and_confirmation_for_school_scope() -> None:
    case = QualityFeedbackCase(
        case_id="wps-row-pagination-001",
        issue_type="render_pagination",
        symptom="WPS 中内容大行跨页失败",
        root_cause="内容行保留了 cantSplit 与固定高度",
        fix_summary="移除内容大行的禁止拆分和固定高度",
        regression_tests=("tests/root_regression/test_proposal_official_baseline.py",),
        school_scope="国家开放大学广西分部",
        major_scope="行政管理",
        document_type="proposal",
    )
    with TemporaryDirectory(prefix="quality_feedback_") as temp_dir:
        try:
            write_feedback_case(case, temp_dir, target_scope="school")
        except QualityFeedbackError as exc:
            assert "必须先由用户确认" in str(exc)
        else:
            raise AssertionError("全校规则晋升不得静默执行")

        target = write_feedback_case(case, temp_dir, target_scope="task")
        saved = json.loads(target.read_text(encoding="utf-8"))
        assert saved["case_id"] == case.case_id
        assert saved["regression_tests"]

    assert promotion_requires_confirmation(target_scope="major") is False
    assert promotion_requires_confirmation(target_scope="school") is True
    assert promotion_requires_confirmation(target_scope="task", modifies_existing_formal_doc=True) is True


def test_document_request_carries_material_manifest_and_document_spec() -> None:
    request = build_document_request(
        mode="proposal",
        school_profile="guokai_default",
        material_manifest={"schema_version": 1, "materials": []},
        document_spec={"schema_version": 1, "resolved": {}},
    )
    payload = request.to_dict()
    assert payload["material_manifest"]["schema_version"] == 1
    assert payload["document_spec"]["schema_version"] == 1


if __name__ == "__main__":
    test_exemplar_is_reference_only_and_cannot_override_official_spec()
    test_task_rule_conflicting_with_official_spec_requires_confirmation()
    test_material_manifest_hashes_files_and_blocks_role_collision()
    test_feedback_case_requires_regression_and_confirmation_for_school_scope()
    test_document_request_carries_material_manifest_and_document_spec()
    print("test_intelligent_workflow_foundation: PASS")

"""身份继承、材料白名单、任务合同和质量问题库回归。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.material_intake import analyze_reference_document
from src.core.material_manifest import MaterialManifestError, build_material_manifest
from src.core.proposal_identity import resolve_proposal_identity
from src.core.proposal_verifier import OFFICIAL_PROPOSAL_TEMPLATE
from src.core.quality_issue_registry import (
    QualityIssueRegistryError,
    record_quality_issue,
    validate_and_promote_issue,
)
from src.core.task_contract import compile_task_contract, validate_task_contract
from src.core.final_build_service import _compile_final_build_governance
from src.core.rule_packs import load_rule_pack


ROOT = Path(__file__).resolve().parents[2]
EXEMPLAR = ROOT / "output" / "腾德飞" / "2545001202073_腾德飞_行政管理_乡村振兴背景下高标准农田建后管护协同机制研究——以南宁市隆安县为例（开题报告).docx"


def _resolved_yue() -> dict:
    return resolve_proposal_identity(
        {
            "student_id": "2545001202074",
            "student_name": "岳河川",
            "major": "行政管理",
            "thesis_title": "乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例",
            "branch_school": "",
            "learning_center": "",
            "teacher_name": "",
            "teacher_title": "",
            "topic_confirmed": True,
            "outline_confirmed": True,
        }
    )


def test_known_empty_values_do_not_override_profiles() -> None:
    resolved = _resolved_yue()
    data = resolved["data"]
    assert data["branch_school"] == "贵港开放大学"
    assert data["learning_center"] == "桂平市学习中心"
    assert data["teacher_name"] == "李岸"
    assert data["teacher_title"] == "讲师"
    assert resolved["report"]["formal_eligible"] is True


def test_li_an_is_not_assigned_to_another_teacher() -> None:
    resolved = resolve_proposal_identity(
        {
            "student_id": "999999",
            "student_name": "其他学生",
            "major": "行政管理",
            "thesis_title": "真实案例研究题目",
            "teacher_name": "王老师",
            "teacher_title": "副教授",
        }
    )
    assert resolved["data"]["teacher_name"] == "王老师"
    assert resolved["data"]["teacher_title"] == "副教授"
    assert "李岸" not in resolved["report"]["resolved_identity"].values()


def test_exemplar_requires_dimension_whitelist_and_unclassified_blocks() -> None:
    try:
        analyze_reference_document(EXEMPLAR, declared_role="exemplar")
    except MaterialManifestError as exc:
        assert "维度白名单" in str(exc)
    else:
        raise AssertionError("范文未设置维度白名单时必须阻断")

    unclassified = analyze_reference_document(OFFICIAL_PROPOSAL_TEMPLATE)
    manifest = build_material_manifest([unclassified], task_id="material-test")
    assert unclassified["role"] == "other"
    assert manifest["ready_for_final_build"] is False


def test_task_contract_detects_tampering_and_missing_confirmation() -> None:
    resolved = _resolved_yue()
    data = resolved["data"]
    official = analyze_reference_document(
        OFFICIAL_PROPOSAL_TEMPLATE,
        declared_role="official_template",
        school="广西开放大学",
        major="行政管理",
        document_type="proposal",
    )
    exemplar = analyze_reference_document(
        EXEMPLAR,
        declared_role="exemplar",
        allowed_dimensions=["top_heading_positioning", "identity_table_structure"],
        school="广西开放大学",
        major="行政管理",
        document_type="proposal",
    )
    manifest = build_material_manifest([official, exemplar], task_id=data["student_id"])
    contract = compile_task_contract(
        data,
        identity_report=resolved["report"],
        material_manifest=manifest,
        official_template_path=OFFICIAL_PROPOSAL_TEMPLATE,
        approved_exemplars=[exemplar],
    )
    assert validate_task_contract(contract, data)["passed"] is True

    tampered = dict(contract)
    tampered["identity"] = {**contract["identity"], "teacher_name": "其他老师"}
    assert validate_task_contract(tampered, data)["passed"] is False

    unconfirmed = dict(data)
    unconfirmed["outline_confirmed"] = False
    blocked = compile_task_contract(
        unconfirmed,
        identity_report=resolved["report"],
        material_manifest=manifest,
        official_template_path=OFFICIAL_PROPOSAL_TEMPLATE,
    )
    assert blocked["ready_for_formal_build"] is False


def test_final_build_governance_binds_materials_release_and_contract() -> None:
    with TemporaryDirectory(prefix="final_build_contract_") as temp_dir:
        base = Path(temp_dir)
        content = base / "content.md"
        metadata_path = base / "metadata.json"
        references = base / "references.json"
        content.write_text("# 绪论\n回归正文。", encoding="utf-8")
        metadata_path.write_text("{}", encoding="utf-8")
        references.write_text('{"references": []}', encoding="utf-8")
        rule_pack = load_rule_pack(Path("config/rule_packs/guokai_guangxi/administration_undergrad"))
        metadata = {
            "student_id": "TEST-2026-001",
            "student_name": "回归学生",
            "major": "行政管理",
            "branch_school": "贵港开放大学",
            "learning_center": "桂平市学习中心",
            "advisor": "回归导师",
            "advisor_title": "讲师",
            "thesis_title": "基层公共服务事项协同办理机制研究——以南宁市隆安县为例",
            "require_proposal_teacher_approval": True,
            "similarity_audit": {
                "passed": True,
                "requires_rewrite_confirmation": False,
                "scope": "internal_project_similarity_only",
            },
        }
        governance = _compile_final_build_governance(
            rule_pack=rule_pack,
            raw_metadata={},
            metadata=metadata,
            quality_gate_report={
                "quality_profile": "production",
                "approval": {
                    "approved": True,
                    "outline_sha256": "outline-hash",
                    "confirmation_note": "回归测试确认记录",
                },
                "proposal_release": {"proposal_approval_status": "老师确认通过"},
            },
            content_path=content,
            metadata_path=metadata_path,
            references_path=references,
        )
        assert governance["required"] is True
        assert governance["passed"] is True
        assert governance["task_contract"]["document_type"] == "thesis"
        assert governance["task_contract"]["release_state"]["thesis"] == "已放行"
        roles = {item["role"] for item in governance["material_manifest"]["materials"]}
        assert {"official_template", "official_guideline", "user_draft", "task_metadata", "reference_source"} <= roles

        tampered_manifest = dict(governance["material_manifest"])
        tampered_manifest["task_id"] = "tampered"
        report = validate_task_contract(
            governance["task_contract"],
            governance["identity_resolution_report"]["resolved_identity"],
            material_manifest=tampered_manifest,
            official_template_path=governance["task_contract"]["official_baseline"]["path"],
            document_type="thesis",
        )
        assert "material_manifest_digest_mismatch" in report["failures"]


def test_quality_issue_requires_project_fix_and_records_full_history() -> None:
    with TemporaryDirectory(prefix="quality_issue_registry_") as temp_dir:
        issue = record_quality_issue(
            user_report="已知机构和指导教师被错误留空。",
            evidence_paths=["screenshot.png", "manual-fixed.docx"],
            affected_file="proposal.docx",
            location="顶部机构栏和指导教师表格",
            root_cause="重建脚本用空字符串覆盖学校和教师档案。",
            impact_scope="guokai_guangxi_administration",
            task_id="2545001202074",
            registry_dir=temp_dir,
        )
        assert issue["status"] == "已记录"
        try:
            validate_and_promote_issue(
                issue["issue_id"],
                document_fix={"path": "manual-fixed.docx"},
                project_fix={},
                regression={"failed_before": True, "passed_after": True, "tests": ["identity"]},
                registry_dir=temp_dir,
            )
        except QualityIssueRegistryError as exc:
            assert "项目性问题" in str(exc)
        else:
            raise AssertionError("没有项目修复路径时不得晋升")

        promoted = validate_and_promote_issue(
            issue["issue_id"],
            document_fix={"path": "manual-fixed.docx", "passed": True, "structure_passed": True, "render_passed": True},
            project_fix={"paths": ["src/core/proposal_identity.py", "src/core/proposal_verifier.py"]},
            regression={"failed_before": True, "passed_after": True, "tests": ["test_known_empty_values_do_not_override_profiles"], "normal_cases_replayed": ["known_identity_baseline"]},
            registry_dir=temp_dir,
        )
        assert promoted["status"] == "已晋升"
        assert [item["status"] for item in promoted["status_history"]] == ["已记录", "已复现", "已修复", "回归通过", "已晋升"]

        try:
            record_quality_issue(
                user_report="包含 password 的错误记录",
                evidence_paths=[],
                affected_file="proposal.docx",
                location="元数据",
                registry_dir=temp_dir,
            )
        except QualityIssueRegistryError as exc:
            assert "敏感信息" in str(exc)
        else:
            raise AssertionError("敏感信息不得写入质量问题库")

        school_issue = record_quality_issue(
            user_report="学校范围格式门禁遗漏。",
            evidence_paths=["failure.docx"],
            affected_file="proposal.docx",
            location="页边距",
            registry_dir=temp_dir,
        )
        try:
            validate_and_promote_issue(
                school_issue["issue_id"],
                document_fix={"path": "fixed.docx", "passed": True, "structure_passed": True, "render_passed": True},
                project_fix={"paths": ["src/core/document_spec.py"]},
                regression={"failed_before": True, "passed_after": True, "tests": ["spec"], "normal_cases_replayed": ["baseline"]},
                target_scope="school",
                registry_dir=temp_dir,
            )
        except QualityIssueRegistryError as exc:
            assert "用户确认" in str(exc)
        else:
            raise AssertionError("学校范围晋升不得静默执行")


if __name__ == "__main__":
    test_known_empty_values_do_not_override_profiles()
    test_li_an_is_not_assigned_to_another_teacher()
    test_exemplar_requires_dimension_whitelist_and_unclassified_blocks()
    test_task_contract_detects_tampering_and_missing_confirmation()
    test_final_build_governance_binds_materials_release_and_contract()
    test_quality_issue_requires_project_fix_and_records_full_history()
    print("test_intelligent_proposal_contract: PASS")

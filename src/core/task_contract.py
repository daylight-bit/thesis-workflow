"""为每次开题报告/论文任务编译不可静默漂移的任务合同。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from .format_profiles import resolve_school_format_profile
from .teacher_requirements import list_teacher_requirements
from .quality_issue_registry import list_unresolved_issue_ids
from .portable_governance import build_governance_snapshot, validate_governance_snapshot
from .topic_region_policy import validate_topic_candidate
from .student_topic_registry import get_topic_assignment


CONTRACT_IDENTITY_FIELDS = (
    "student_id", "student_name", "major", "branch_school", "learning_center",
    "teacher_name", "teacher_title", "thesis_title",
)


class TaskContractError(RuntimeError):
    """任务合同缺失、被修改或与 Word 输入不一致。"""


def _canonical_hash(payload: Mapping[str, Any]) -> str:
    filtered = {key: value for key, value in payload.items() if key != "contract_hash"}
    text = json.dumps(filtered, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compile_task_contract(
    data: Mapping[str, Any],
    *,
    identity_report: Mapping[str, Any],
    material_manifest: Mapping[str, Any],
    official_template_path: str | Path,
    approved_exemplars: Iterable[Mapping[str, Any]] = (),
    document_spec: Mapping[str, Any] | None = None,
    task_package: Mapping[str, Any] | None = None,
    profile: object | None = None,
    document_type: str = "proposal",
) -> dict[str, Any]:
    format_profile = resolve_school_format_profile(profile or data.get("school_profile"))
    template = Path(official_template_path).expanduser().resolve()
    template_hash = hashlib.sha256(template.read_bytes()).hexdigest() if template.exists() else ""
    teacher_name = str(data.get("teacher_name", "") or "").strip()
    topic_confirmed = bool(data.get("topic_confirmed", False))
    outline_confirmed = bool(data.get("outline_confirmed", False))
    proposal_release_status = str(data.get("proposal_approval_status", "待老师确认") or "待老师确认")
    thesis_release_status = str(data.get("thesis_release_status", "未放行") or "未放行")
    teacher_requirements = list_teacher_requirements(teacher_name) if teacher_name else []
    task_id = str(data.get("student_id", "") or "").strip()
    unresolved_issue_ids = list_unresolved_issue_ids(task_id=task_id)
    similarity_audit = dict(data.get("similarity_audit", {}) or {})
    similarity_required = document_type == "thesis"
    similarity_confirmed = bool(data.get("similarity_rewrite_confirmed", False))
    similarity_ready = bool(
        not similarity_required
        or (
            similarity_audit
            and not bool(similarity_audit.get("requires_rewrite_confirmation", False))
            or similarity_confirmed
        )
    )
    major_name = str(data.get("major", "") or "").strip()
    topic_quality_required = major_name in {"行政管理", "护理学", "护理", "护理专业"}
    topic_quality = validate_topic_candidate(
        str(data.get("thesis_title", "") or "").strip(),
        major=major_name,
        advisor_anonymization_required=bool(data.get("advisor_anonymization_required", False)),
    ) if topic_quality_required else {"is_valid": True, "reasons": []}
    registered_topic = get_topic_assignment(
        student_id=task_id,
        student_name=str(data.get("student_name", "") or "").strip(),
    )
    registered_topic_conflict = bool(
        registered_topic
        and (
            str(registered_topic.get("student_name", "") or "").strip()
            != str(data.get("student_name", "") or "").strip()
            or str(registered_topic.get("major", "") or "").strip() != major_name
            or str(registered_topic.get("topic", "") or "").strip()
            != str(data.get("thesis_title", "") or "").strip()
        )
    )
    governance = build_governance_snapshot(
        teacher_requirements=teacher_requirements,
        unresolved_issue_ids=unresolved_issue_ids,
        similarity_status=similarity_audit or {"status": "not_run"},
    )
    governance_validation = validate_governance_snapshot(governance)
    release_ready = bool(
        document_type != "thesis"
        or not bool(data.get("require_proposal_teacher_approval", True))
        or proposal_release_status == "老师确认通过"
    )
    ready = bool(
        identity_report.get("formal_eligible", False)
        and material_manifest.get("ready_for_final_build", False)
        and template_hash
        and topic_confirmed
        and outline_confirmed
        and release_ready
        and governance_validation.get("passed", False)
        and not unresolved_issue_ids
        and similarity_ready
        and bool(topic_quality.get("is_valid", False))
        and not registered_topic_conflict
    )
    contract = {
        "schema_version": 2,
        "document_type": document_type,
        "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "identity": {field: str(data.get(field, "") or "").strip() for field in CONTRACT_IDENTITY_FIELDS},
        "identity_sources": dict(identity_report.get("field_sources", {}) or {}),
        "approvals": {
            "topic_confirmed": topic_confirmed,
            "outline_confirmed": outline_confirmed,
            "approval_note": str(data.get("approval_note", "") or "").strip(),
        },
        "official_baseline": {"path": str(template), "sha256": template_hash},
        "school_profile": format_profile.name,
        "rule_priority": ["official_materials", "teacher_requirements", "school_major_document_rule_pack", "current_user_requirements", "approved_exemplar_hints", "project_defaults"],
        "teacher_override_policy": {
            "enabled": True,
            "scope": "current_teacher_name_only",
            "overrides": "school_template_variable_requirements",
            "protected_hard_gates": ["identity", "truth_and_sources", "citation_integrity", "document_openability", "security"],
        },
        "approved_exemplars": [dict(item) for item in approved_exemplars],
        "teacher_requirements": teacher_requirements,
        "portable_governance": governance,
        "unresolved_issue_ids": unresolved_issue_ids,
        "similarity_audit": {
            "required": similarity_required,
            "rewrite_confirmed": similarity_confirmed,
            "report": similarity_audit or {"status": "not_run"},
        },
        "topic_quality_gate": {
            "required": topic_quality_required,
            "advisor_anonymization_required": bool(data.get("advisor_anonymization_required", False)),
            "passed": bool(topic_quality.get("is_valid", False)),
            "report": topic_quality,
        },
        "registered_topic_assignment": {
            "exists": bool(registered_topic),
            "student_id": str(registered_topic.get("student_id", "") or "").strip(),
            "student_name": str(registered_topic.get("student_name", "") or "").strip(),
            "major": str(registered_topic.get("major", "") or "").strip(),
            "topic": str(registered_topic.get("topic", "") or "").strip(),
            "topic_confirmed": bool(registered_topic.get("topic_confirmed", False)),
            "conflict": registered_topic_conflict,
        },
        "material_manifest_digest": hashlib.sha256(
            json.dumps(dict(material_manifest), ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "document_spec_digest": hashlib.sha256(
            json.dumps(dict(document_spec or {}), ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "task_package_digest": hashlib.sha256(
            json.dumps(dict(task_package or {}), ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "quality_gates": {
            "identity_complete": True,
            "task_contract_required": True,
            "wps_render_required": True,
            "libreoffice_cross_check_required": True,
            "user_issues_must_be_closed": True,
            "reference_facts_must_be_verifiable": True,
            "portable_governance_required": True,
            "internal_similarity_audit_required": similarity_required,
            "specific_topic_case_required": topic_quality_required,
            "registered_topic_consistency_required_when_present": True,
        },
        "release_state": {
            "proposal": proposal_release_status,
            "thesis": thesis_release_status,
        },
        "ready_for_formal_build": ready,
    }
    contract["contract_hash"] = _canonical_hash(contract)
    return contract


def validate_task_contract(
    contract: Mapping[str, Any],
    data: Mapping[str, Any],
    *,
    material_manifest: Mapping[str, Any] | None = None,
    official_template_path: str | Path | None = None,
    document_type: str = "",
    document_spec: Mapping[str, Any] | None = None,
    task_package: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    failures: list[str] = []
    if not contract:
        failures.append("task_contract_missing")
    elif str(contract.get("contract_hash", "")) != _canonical_hash(contract):
        failures.append("task_contract_hash_mismatch")
    if document_type and str(contract.get("document_type", "") or "") != str(document_type):
        failures.append("document_type_mismatch")
    identity = dict(contract.get("identity", {}) or {})
    for field in CONTRACT_IDENTITY_FIELDS:
        if str(identity.get(field, "") or "").strip() != str(data.get(field, "") or "").strip():
            failures.append(f"identity_mismatch:{field}")
    if not bool(contract.get("ready_for_formal_build", False)):
        failures.append("task_contract_not_ready")
    governance = dict(contract.get("portable_governance", {}) or {})
    governance_report = validate_governance_snapshot(governance)
    if not governance_report.get("passed", False):
        failures.extend(governance_report.get("failures", []))
    current_teacher_name = str(data.get("teacher_name", "") or "").strip()
    current_teacher_digest = _canonical_hash(
        {"items": list_teacher_requirements(current_teacher_name) if current_teacher_name else []}
    )
    if str(governance.get("teacher_requirements_digest", "") or "") != current_teacher_digest:
        failures.append("teacher_requirements_digest_mismatch")
    current_unresolved = list_unresolved_issue_ids(task_id=str(data.get("student_id", "") or "").strip())
    if current_unresolved != sorted({str(item).strip() for item in contract.get("unresolved_issue_ids", []) if str(item).strip()}):
        failures.append("unresolved_quality_issue_state_changed")
    if current_unresolved:
        failures.append("unresolved_quality_issues")
    similarity = dict(contract.get("similarity_audit", {}) or {})
    if bool(similarity.get("required", False)):
        report = dict(similarity.get("report", {}) or {})
        if not report or report.get("status") == "not_run":
            failures.append("similarity_audit_missing")
        elif bool(report.get("requires_rewrite_confirmation", False)) and not bool(similarity.get("rewrite_confirmed", False)):
            failures.append("similarity_rewrite_confirmation_required")
    major_name = str(data.get("major", "") or "").strip()
    if major_name in {"行政管理", "护理学", "护理", "护理专业"}:
        topic_report = validate_topic_candidate(
            str(data.get("thesis_title", "") or "").strip(),
            major=major_name,
            advisor_anonymization_required=bool(data.get("advisor_anonymization_required", False)),
        )
        contract_topic_gate = dict(contract.get("topic_quality_gate", {}) or {})
        if bool(contract_topic_gate.get("advisor_anonymization_required", False)) != bool(
            data.get("advisor_anonymization_required", False)
        ):
            failures.append("advisor_anonymization_authorization_mismatch")
        if not bool(topic_report.get("is_valid", False)):
            failures.append("specific_topic_case_invalid")
        if not bool(contract_topic_gate.get("passed", False)):
            failures.append("topic_quality_gate_not_passed")
    registered_topic = get_topic_assignment(
        student_id=str(data.get("student_id", "") or "").strip(),
        student_name=str(data.get("student_name", "") or "").strip(),
    )
    if registered_topic:
        expected = {
            "student_id": str(registered_topic.get("student_id", "") or "").strip(),
            "student_name": str(registered_topic.get("student_name", "") or "").strip(),
            "major": str(registered_topic.get("major", "") or "").strip(),
            "thesis_title": str(registered_topic.get("topic", "") or "").strip(),
        }
        for field, value in expected.items():
            if value != str(data.get(field, "") or "").strip():
                failures.append(f"registered_topic_assignment_mismatch:{field}")
        contract_assignment = dict(contract.get("registered_topic_assignment", {}) or {})
        if (
            not bool(contract_assignment.get("exists", False))
            or bool(contract_assignment.get("conflict", False))
            or str(contract_assignment.get("topic", "") or "").strip() != expected["thesis_title"]
        ):
            failures.append("registered_topic_assignment_contract_mismatch")
    if material_manifest is not None:
        manifest_digest = hashlib.sha256(
            json.dumps(dict(material_manifest), ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        if str(contract.get("material_manifest_digest", "") or "") != manifest_digest:
            failures.append("material_manifest_digest_mismatch")
        if not bool(material_manifest.get("ready_for_final_build", False)):
            failures.append("material_manifest_not_ready")
    if official_template_path is not None:
        template = Path(official_template_path).expanduser().resolve()
        expected_hash = hashlib.sha256(template.read_bytes()).hexdigest() if template.exists() else ""
        baseline = dict(contract.get("official_baseline", {}) or {})
        if not expected_hash:
            failures.append("official_template_missing")
        elif str(baseline.get("sha256", "") or "") != expected_hash:
            failures.append("official_template_hash_mismatch")
    if document_spec is not None:
        spec_digest = hashlib.sha256(
            json.dumps(dict(document_spec), ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        if str(contract.get("document_spec_digest", "") or "") != spec_digest:
            failures.append("document_spec_digest_mismatch")
        if not bool(document_spec.get("ready_for_final_build", False)):
            failures.append("document_spec_not_ready")
    if task_package is not None:
        package_digest = hashlib.sha256(
            json.dumps(dict(task_package), ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        if str(contract.get("task_package_digest", "") or "") != package_digest:
            failures.append("task_package_digest_mismatch")
        if not bool(task_package.get("formal_ready", False)):
            failures.append("task_package_not_ready")
    return {"passed": not failures, "failures": failures, "contract_hash": str(contract.get("contract_hash", ""))}


def require_task_contract(
    contract: Mapping[str, Any],
    data: Mapping[str, Any],
    *,
    material_manifest: Mapping[str, Any] | None = None,
    official_template_path: str | Path | None = None,
    document_type: str = "",
    document_spec: Mapping[str, Any] | None = None,
    task_package: Mapping[str, Any] | None = None,
) -> None:
    report = validate_task_contract(
        contract,
        data,
        material_manifest=material_manifest,
        official_template_path=official_template_path,
        document_type=document_type,
        document_spec=document_spec,
        task_package=task_package,
    )
    if not report["passed"]:
        raise TaskContractError("任务合同未通过：" + "、".join(report["failures"]))

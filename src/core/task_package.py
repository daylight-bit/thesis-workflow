"""统一论文任务包：材料、规则、确认、冲突和交付门禁。"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable, Mapping

from .document_spec import SpecLayer, build_document_spec, validate_document_spec
from .material_manifest import MaterialRecord, build_material_manifest


class TaskPackageError(RuntimeError):
    """任务包不完整、被篡改或缺少必要确认。"""


SUPPORTED_MODES = {
    "new_thesis",
    "thesis",
    "proposal",
    "revision",
    "revise_existing_docx",
    "format_existing_docx",
    "rebuild-from-docx",
    "verify_final",
}


def _canonical_hash(payload: Mapping[str, Any]) -> str:
    filtered = {key: value for key, value in payload.items() if key != "task_package_hash"}
    serialized = json.dumps(filtered, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def build_task_package(
    *,
    mode: str,
    user_request: str,
    school: str,
    major: str,
    document_type: str,
    student: Mapping[str, Any] | None = None,
    materials: Iterable[MaterialRecord | Mapping[str, Any]] = (),
    profile: object | None = None,
    spec_layers: Iterable[SpecLayer] = (),
    task_rules: Mapping[str, Any] | None = None,
    advisor_rules: Mapping[str, Any] | None = None,
    spec_confirmations: Mapping[str, str] | None = None,
    approvals: Mapping[str, Any] | None = None,
    delivery_requirements: Mapping[str, Any] | None = None,
    formal_requested: bool = False,
    modifies_existing_formal_doc: bool = False,
    user_confirmed_formal_revision: bool = False,
    promotion_scope: str = "task",
    user_confirmed_promotion: bool = False,
    task_id: str = "",
    quality_feedback_items: Iterable[Mapping[str, Any]] = (),
    quality_registry_dir: str = "",
) -> dict[str, Any]:
    normalized_mode = str(mode or "").strip() or "thesis"
    if normalized_mode not in SUPPORTED_MODES:
        raise TaskPackageError(f"未知任务类型：{normalized_mode}")
    manifest = build_material_manifest(materials, task_id=task_id)
    document_spec = build_document_spec(
        profile=profile,
        material_manifest=manifest,
        extra_layers=spec_layers,
        task_rules=task_rules,
        advisor_rules=advisor_rules,
        confirmations=spec_confirmations,
        document_type=document_type,
    )
    confirmations_required = []
    if modifies_existing_formal_doc and not user_confirmed_formal_revision:
        confirmations_required.append("modify_existing_formal_document")
    if promotion_scope in {"school", "global"} and not user_confirmed_promotion:
        confirmations_required.append(f"promote_to_{promotion_scope}")
    confirmations_required.extend(
        f"document_spec_conflict:{item['conflict_id']}"
        for item in document_spec.get("conflicts", [])
        if item.get("requires_confirmation") and not item.get("confirmed")
    )
    unresolved_materials = list(manifest.get("unclassified_paths", []) or [])
    formal_ready = bool(
        manifest.get("ready_for_final_build", False)
        and document_spec.get("ready_for_final_build", False)
        and not confirmations_required
    )
    quality_issues = []
    if quality_feedback_items:
        from .quality_issue_registry import record_quality_issue

        for raw in quality_feedback_items:
            item = dict(raw or {})
            quality_issues.append(record_quality_issue(
                user_report=str(item.get("user_report", "") or ""),
                evidence_paths=[str(value) for value in item.get("evidence_paths", []) or []],
                affected_file=str(item.get("affected_file", "") or ""),
                location=str(item.get("location", "") or ""),
                root_cause=str(item.get("root_cause", "") or ""),
                impact_scope=str(item.get("impact_scope", "task") or "task"),
                task_id=str(task_id or ""),
                registry_dir=quality_registry_dir or None,
            ))
    package = {
        "schema_version": 1,
        "task_id": str(task_id or "").strip(),
        "mode": normalized_mode,
        "user_request": str(user_request or "").strip(),
        "scope": {
            "school": str(school or "").strip(),
            "major": str(major or "").strip(),
            "document_type": str(document_type or "").strip(),
        },
        "student": {str(key): value for key, value in dict(student or {}).items()},
        "material_manifest": manifest,
        "document_spec": document_spec,
        "approvals": dict(approvals or {}),
        "delivery_requirements": dict(delivery_requirements or {}),
        "quality_issues": [
            {"issue_id": item.get("issue_id", ""), "status": item.get("status", "已记录")}
            for item in quality_issues
        ],
        "confirmation_policy": {
            "formal_requested": bool(formal_requested),
            "modifies_existing_formal_doc": bool(modifies_existing_formal_doc),
            "user_confirmed_formal_revision": bool(user_confirmed_formal_revision),
            "promotion_scope": str(promotion_scope or "task"),
            "user_confirmed_promotion": bool(user_confirmed_promotion),
        },
        "unresolved": {
            "material_paths": unresolved_materials,
            "rule_conflicts": [
                item for item in document_spec.get("conflicts", [])
                if item.get("requires_confirmation") and not item.get("confirmed")
            ],
            "confirmations_required": confirmations_required,
        },
        "formal_ready": formal_ready,
        "ready_for_execution": bool(not confirmations_required and not unresolved_materials),
    }
    package["task_package_hash"] = _canonical_hash(package)
    return package


def build_draft_task_package(
    *,
    mode: str,
    school_profile: str,
    metadata: Mapping[str, Any] | None = None,
    material_manifest: Mapping[str, Any] | None = None,
    document_spec: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """为旧入口生成明确标记为草稿的兼容任务包。"""
    meta = dict(metadata or {})
    manifest = dict(material_manifest or {}) or {
        "schema_version": 1,
        "task_id": "",
        "materials": [],
        "conflicts": [],
        "unclassified_paths": [],
        "ready_for_final_build": False,
    }
    spec = dict(document_spec or {}) or build_document_spec(
        profile=school_profile,
        material_manifest=manifest,
        document_type=str(meta.get("document_type", mode) or mode),
    )
    package = {
        "schema_version": 1,
        "task_id": "",
        "mode": str(mode or "thesis"),
        "user_request": str(meta.get("user_request", "") or ""),
        "scope": {
            "school": str(meta.get("school_name", school_profile) or school_profile),
            "major": str(meta.get("major", "") or ""),
            "document_type": str(meta.get("document_type", mode) or mode),
        },
        "student": meta,
        "material_manifest": manifest,
        "document_spec": spec,
        "approvals": {},
        "delivery_requirements": {},
        "confirmation_policy": {"formal_requested": False},
        "unresolved": {"material_paths": [], "rule_conflicts": [], "confirmations_required": []},
        "formal_ready": False,
        "ready_for_execution": True,
        "compatibility_draft": True,
    }
    package["task_package_hash"] = _canonical_hash(package)
    return package


def validate_task_package(package: Mapping[str, Any], *, require_formal: bool = False) -> dict[str, Any]:
    failures: list[str] = []
    if not package:
        failures.append("task_package_missing")
    elif str(package.get("task_package_hash", "")) != _canonical_hash(package):
        failures.append("task_package_hash_mismatch")
    manifest = dict(package.get("material_manifest", {}) or {})
    spec = dict(package.get("document_spec", {}) or {})
    spec_report = validate_document_spec(spec)
    if not spec_report["passed"]:
        failures.extend(spec_report["failures"])
    unresolved = dict(package.get("unresolved", {}) or {})
    if unresolved.get("confirmations_required"):
        failures.append("user_confirmation_required")
    if require_formal:
        if not manifest.get("ready_for_final_build", False):
            failures.append("material_manifest_not_ready")
        if not package.get("formal_ready", False):
            failures.append("task_package_not_formal_ready")
    return {"passed": not failures, "failures": failures}


def require_task_package(package: Mapping[str, Any], *, require_formal: bool = False) -> None:
    report = validate_task_package(package, require_formal=require_formal)
    if not report["passed"]:
        raise TaskPackageError("统一任务包未通过：" + "、".join(report["failures"]))

"""导师意见的逐条闭环与可复用预防规则。

只把“修订后有证据、结构与渲染验收通过”的导师意见记为已解决。
同一学校/专业的同类意见在至少两次不同修订中闭环后，才晋升为
后续 production 论文的预防性要求。
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Mapping

from .project_paths import get_project_paths


class AdvisorFeedbackError(RuntimeError):
    """导师意见无法建立闭环或预防规则不满足。"""


REGISTRY_FILENAME = "advisor_feedback_prevention_rules.json"
PROMOTION_THRESHOLD = 2
ALLOWED_CATEGORIES = {"content", "structure", "citation", "reference", "format", "evidence", "figure_table"}
ALLOWED_PREVENTION_TYPES = {
    "required_body_terms",
    "forbidden_body_terms",
    "required_headings",
    "required_document_checks",
    "required_method_evidence",
    "required_problem_response_chain",
    "required_schedule_terms",
}


def _compact(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(value or "").lower())


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _registry_path(path: str | Path | None = None) -> Path:
    return Path(path).expanduser().resolve() if path else get_project_paths().repo_root / "data" / REGISTRY_FILENAME


def _read_registry(path: str | Path | None = None) -> List[Dict[str, Any]]:
    target = _registry_path(path)
    if not target.exists():
        return []
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AdvisorFeedbackError(f"导师意见预防规则库无法读取：{target}") from exc
    return [dict(item) for item in payload.get("rules", []) if isinstance(item, Mapping)]


def _write_registry(records: Iterable[Mapping[str, Any]], path: str | Path | None = None) -> Path:
    target = _registry_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps({"version": 1, "rules": list(records)}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, target)
    return target


def _rule_key(*, school_scope: str, major: str, category: str, prevention: Mapping[str, Any]) -> str:
    # 以预防要求而非老师原话作为键：措辞不同但要求相同的意见应共同沉淀。
    raw = "|".join([
        _compact(school_scope),
        _compact(major),
        _compact(category),
        json.dumps(dict(prevention), ensure_ascii=False, sort_keys=True),
    ])
    return "advisor_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:14]


def normalize_feedback_items(raw_items: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_items, list) or not raw_items:
        raise AdvisorFeedbackError("导师意见必须拆为 advisor_feedback_items 列表，不能只给自由文本")
    items: List[Dict[str, Any]] = []
    identifiers: set[str] = set()
    for index, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, Mapping):
            raise AdvisorFeedbackError(f"第 {index} 条导师意见不是对象结构")
        item_id = str(raw.get("id", "") or f"feedback_{index}").strip()
        instruction = str(raw.get("instruction", "") or "").strip()
        category = str(raw.get("category", "") or "").strip().lower()
        expected_evidence = raw.get("expected_evidence", [])
        required_checks = raw.get("required_document_checks", [])
        prevention = raw.get("prevention", {})
        source_feedback_ids = raw.get("source_feedback_ids", [])
        if item_id in identifiers or not instruction or category not in ALLOWED_CATEGORIES:
            raise AdvisorFeedbackError(f"第 {index} 条导师意见缺少唯一 id、instruction，或 category 非法")
        identifiers.add(item_id)
        if isinstance(expected_evidence, str):
            expected_evidence = [expected_evidence]
        if isinstance(required_checks, str):
            required_checks = [required_checks]
        if isinstance(source_feedback_ids, str):
            source_feedback_ids = [source_feedback_ids]
        if not isinstance(expected_evidence, list) or not isinstance(required_checks, list) or not isinstance(source_feedback_ids, list):
            raise AdvisorFeedbackError(f"第 {index} 条导师意见的 expected_evidence / required_document_checks / source_feedback_ids 必须是列表")
        if not expected_evidence and not required_checks:
            raise AdvisorFeedbackError(f"第 {index} 条导师意见必须提供预期文本证据或文档验收项")
        if prevention:
            prevention_type = str(prevention.get("type", "") or "") if isinstance(prevention, Mapping) else ""
            prevention_values = prevention.get("values", prevention.get("value", [])) if isinstance(prevention, Mapping) else []
            if isinstance(prevention_values, str):
                prevention_values = [prevention_values]
            needs_values = prevention_type != "required_problem_response_chain"
            if (
                prevention_type not in ALLOWED_PREVENTION_TYPES
                or not isinstance(prevention_values, list)
                or (needs_values and not any(str(value or "").strip() for value in prevention_values))
            ):
                raise AdvisorFeedbackError(f"第 {index} 条导师意见的 prevention 必须包含合法 type 和非空 values")
        items.append(
            {
                "id": item_id,
                "instruction": instruction,
                "category": category,
                "target": str(raw.get("target", "") or "").strip(),
                "expected_evidence": [str(item or "").strip() for item in expected_evidence if str(item or "").strip()],
                "required_document_checks": [str(item or "").strip() for item in required_checks if str(item or "").strip()],
                "source_feedback_ids": [str(item or "").strip() for item in source_feedback_ids if str(item or "").strip()],
                "prevention": dict(prevention or {}),
            }
        )
    return items


def build_feedback_closure_report(
    *,
    items: Iterable[Mapping[str, Any]],
    output_text: str,
    docx_verification: Mapping[str, Any],
    evidence_locations: Mapping[str, Mapping[str, Any]] | None = None,
) -> Dict[str, Any]:
    check_status = {str(item.get("name", "") or ""): str(item.get("status", "") or "") for item in (docx_verification.get("checks", []) or []) if isinstance(item, Mapping)}
    normalized_output = _compact(output_text)
    closed_items: List[Dict[str, Any]] = []
    unresolved_items: List[Dict[str, Any]] = []
    for item in items:
        expected_evidence = list(item.get("expected_evidence", []) or [])
        missing_evidence = [text for text in expected_evidence if _compact(text) not in normalized_output]
        citation_evidence_missing = []
        if str(item.get("category", "") or "") == "citation" and evidence_locations is not None:
            citation_evidence_missing = [
                text
                for text in expected_evidence
                if not bool(dict(evidence_locations.get(text, {}) or {}).get("has_superscript_citation", False))
            ]
        required_checks = list(item.get("required_document_checks", []) or [])
        failed_checks = [name for name in required_checks if check_status.get(name) != "PASS"]
        result = {
            "id": str(item.get("id", "") or ""),
            "instruction": str(item.get("instruction", "") or ""),
            "category": str(item.get("category", "") or ""),
            "target": str(item.get("target", "") or ""),
            "expected_evidence": expected_evidence,
            "required_document_checks": required_checks,
            "source_feedback_ids": list(item.get("source_feedback_ids", []) or []),
            "missing_evidence": missing_evidence,
            "citation_evidence_missing": citation_evidence_missing,
            "failed_document_checks": failed_checks,
            "status": "resolved" if not missing_evidence and not citation_evidence_missing and not failed_checks else "unresolved",
            "prevention": dict(item.get("prevention", {}) or {}),
        }
        (closed_items if result["status"] == "resolved" else unresolved_items).append(result)
    return {
        "available": True,
        "passed": not unresolved_items,
        "item_count": len(closed_items) + len(unresolved_items),
        "resolved_count": len(closed_items),
        "unresolved_count": len(unresolved_items),
        "items": closed_items + unresolved_items,
    }


def promote_resolved_feedback_rules(
    *,
    closure_report: Mapping[str, Any],
    school_profile: str,
    major: str,
    revision_id: str,
    registry_file: str | Path | None = None,
    school_scope: str | None = None,
) -> Dict[str, Any]:
    raise AdvisorFeedbackError(
        "跨老师、跨学生累计推广已停用；请在导师意见全部闭环后调用 "
        "teacher_requirements.record_closed_teacher_requirements，并提供指导教师姓名。"
    )


def audit_promoted_prevention_rules(
    *,
    school_profile: str,
    major: str,
    body_text: str,
    headings: Iterable[str],
    registry_file: str | Path | None = None,
    school_scopes: Iterable[str] | None = None,
) -> Dict[str, Any]:
    raise AdvisorFeedbackError(
        "跨老师全局预防规则审计已停用；请按指导教师姓名调用 "
        "teacher_requirements.audit_teacher_requirements。"
    )

"""按指导教师姓名隔离、继承并审计已闭环要求。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Iterable, Mapping

from .portable_governance import private_registry_path


class TeacherRequirementError(RuntimeError):
    """教师要求不完整或未满足。"""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def normalize_teacher_name(value: Any) -> str:
    name = re.sub(r"\s+", "", str(value or ""))
    if not name:
        raise TeacherRequirementError("使用教师规则必须提供指导教师姓名。")
    return name


def _registry_path(path: str | Path | None = None) -> Path:
    # 教师意见属于本机私有经验，不得随着可移植净包外发。
    return Path(path).expanduser().resolve() if path else private_registry_path("teacher_requirements.json")


def _read(path: str | Path | None = None) -> dict[str, Any]:
    target = _registry_path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
        return dict(payload) if isinstance(payload, Mapping) else {"version": 1, "teachers": {}}
    except FileNotFoundError:
        return {"version": 1, "teachers": {}}
    except (OSError, ValueError) as exc:
        raise TeacherRequirementError(f"教师要求库无法读取：{target}") from exc


def _write(payload: Mapping[str, Any], path: str | Path | None = None) -> Path:
    target = _registry_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)
    return target


def list_teacher_requirements(teacher_name: str, *, registry_file: str | Path | None = None) -> list[dict[str, Any]]:
    payload = _read(registry_file)
    teacher = dict(payload.get("teachers", {}).get(normalize_teacher_name(teacher_name), {}) or {})
    return [dict(item) for item in teacher.get("requirements", []) if isinstance(item, Mapping) and item.get("status") == "active"]


def record_closed_teacher_requirements(teacher_name: str, items: Iterable[Mapping[str, Any]], *, revision_id: str, registry_file: str | Path | None = None) -> dict[str, Any]:
    """只沉淀已经闭环的真实老师意见，绝不跨老师推广。"""
    key = normalize_teacher_name(teacher_name)
    payload = _read(registry_file)
    teachers = dict(payload.get("teachers", {}) or {})
    teacher = dict(teachers.get(key, {}) or {})
    by_id = {str(item.get("id", "")): dict(item) for item in teacher.get("requirements", []) if isinstance(item, Mapping)}
    added: list[str] = []
    for raw in items:
        if str(raw.get("status", "")) != "resolved":
            continue
        prevention = dict(raw.get("prevention", {}) or {})
        if not prevention:
            continue
        source = json.dumps(prevention, ensure_ascii=False, sort_keys=True)
        requirement_id = "teacher_" + hashlib.sha1((key + "|" + source).encode("utf-8")).hexdigest()[:14]
        existing = by_id.get(requirement_id, {})
        revisions = list(existing.get("resolved_revision_ids", []) or [])
        if revision_id not in revisions:
            revisions.append(revision_id)
        by_id[requirement_id] = {"id": requirement_id, "instruction": str(raw.get("instruction", "") or ""), "category": str(raw.get("category", "") or ""), "prevention": prevention, "scope": dict(raw.get("scope", {}) or {}), "source_feedback_ids": list(raw.get("source_feedback_ids", []) or []), "resolved_revision_ids": revisions, "status": "active", "updated_at": _now()}
        added.append(requirement_id)
    teachers[key] = {"teacher_name": key, "requirements": list(by_id.values()), "updated_at": _now()}
    payload["teachers"] = teachers
    saved = _write(payload, registry_file)
    return {"teacher_name": key, "registry_path": str(saved), "active_requirement_ids": added}


def audit_teacher_requirements(
    teacher_name: str,
    *,
    body_text: str,
    headings: Iterable[str],
    document_checks: Mapping[str, Any] | None = None,
    method_evidence: Mapping[str, Any] | None = None,
    content_quality: Mapping[str, Any] | None = None,
    major_name: str = "",
    document_type: str = "",
    registry_file: str | Path | None = None,
) -> dict[str, Any]:
    """审计同名指导教师已闭环的要求。

    内容类要求在构建前执行；文档检查类要求在 Word 结构/渲染验收完成后再次
    执行。缺少后者的上下文只记为 deferred，避免为了格式规则提前误阻断正文。
    """
    compact_body = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", body_text).lower()
    compact_headings = {re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", item).lower() for item in headings}
    applied, failures, deferred = [], [], []
    document_statuses = {
        str(key): str(value.get("status", value) if isinstance(value, Mapping) else value)
        for key, value in dict(document_checks or {}).items()
    }
    content_blockers = {
        str(item.get("code", "") or "")
        for item in list(dict(content_quality or {}).get("blockers", []) or [])
        if isinstance(item, Mapping)
    }
    for item in list_teacher_requirements(teacher_name, registry_file=registry_file):
        scope = dict(item.get("scope", {}) or {})
        if scope.get("major") and str(scope.get("major")) != str(major_name or ""):
            continue
        if scope.get("document_type") and str(scope.get("document_type")) != str(document_type or ""):
            continue
        prevention = dict(item.get("prevention", {}) or {})
        values = prevention.get("values", prevention.get("value", []))
        if isinstance(values, str):
            values = [values]
        values = [str(value).strip() for value in values if str(value).strip()]
        kind = str(prevention.get("type", ""))
        applied.append(item["id"])
        if kind == "required_body_terms":
            missing = [value for value in values if re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value).lower() not in compact_body]
            if missing: failures.append({"id": item["id"], "missing_terms": missing})
        elif kind == "forbidden_body_terms":
            present = [value for value in values if re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value).lower() in compact_body]
            if present: failures.append({"id": item["id"], "forbidden_terms": present})
        elif kind == "required_headings":
            missing = [value for value in values if re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value).lower() not in compact_headings]
            if missing: failures.append({"id": item["id"], "missing_headings": missing})
        elif kind == "forbidden_headings":
            present = [
                value for value in values
                if re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value).lower()
                in compact_headings
            ]
            if present:
                failures.append({"id": item["id"], "forbidden_headings": present})
        elif kind == "nursing_plan_language":
            # 护理开题属于计划文本；仅拦截明确的既成调查结论词组，
            # 不限制“拟分析”“可能存在”等正常计划性表达。
            preset_patterns = (
                r"调查结果显示", r"研究结果显示", r"现状显示",
                r"发现[^。；\n]{0,40}(?:不足|不够|不清|不完善|脱节|缺少|缺乏)",
                r"(?:找出|指出)[^。；\n]{0,40}(?:不足|不够|不清|不完善|脱节|缺少|缺乏)",
            )
            present = [pattern for pattern in preset_patterns if re.search(pattern, body_text)]
            if present:
                failures.append({"id": item["id"], "preset_conclusion_patterns": present})
        elif kind == "required_document_checks":
            if not document_checks:
                deferred.append({"id": item["id"], "required_document_checks": values})
            else:
                failed = [value for value in values if document_statuses.get(value) != "PASS"]
                if failed:
                    failures.append({"id": item["id"], "failed_document_checks": failed})
        elif kind == "required_method_evidence":
            evidence_map = dict(method_evidence or {})
            missing = [value for value in values if not bool(evidence_map.get(value, False))]
            if missing:
                failures.append({"id": item["id"], "missing_method_evidence": missing})
        elif kind == "required_problem_response_chain":
            has_problem = any(term in heading for term in compact_headings for term in ("问题", "困境", "不足", "障碍", "风险", "难点"))
            has_response = any(term in heading for term in compact_headings for term in ("对策", "路径", "措施", "完善", "优化", "解决", "建议"))
            if (has_problem and not has_response) or "problem_response_chain_missing" in content_blockers:
                failures.append({"id": item["id"], "problem_response_chain": "missing"})
        elif kind == "required_schedule_terms":
            # 进度区间与正文使用同一标点归一化口径，避免“—”等排版符号
            # 在 compact_body 中被移除后，导致实际存在的日期仍被误判缺失。
            missing = [
                value for value in values
                if re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value).lower() not in compact_body
            ]
            if missing:
                failures.append({"id": item["id"], "missing_schedule_terms": missing})
    if failures:
        raise TeacherRequirementError("未满足该指导教师已闭环的要求：" + json.dumps(failures, ensure_ascii=False))
    return {
        "passed": True,
        "teacher_name": normalize_teacher_name(teacher_name),
        "applied_requirement_ids": applied,
        "deferred_requirements": deferred,
    }

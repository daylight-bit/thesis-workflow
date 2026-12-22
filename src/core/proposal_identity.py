"""开题报告机构、学生和教师身份字段的确定性解析。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from .format_profiles import resolve_school_format_profile
from .project_paths import get_project_paths
from .student_topic_registry import get_topic_assignment


IDENTITY_FIELDS = (
    "student_id",
    "student_name",
    "major",
    "branch_school",
    "learning_center",
    "teacher_name",
    "teacher_title",
    "thesis_title",
)


class ProposalIdentityError(RuntimeError):
    """正式开题报告的身份信息不完整或互相冲突。"""


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _config_path() -> Path:
    return get_project_paths().config_dir / "proposal_identity_profiles.json"


def _load_config() -> dict[str, Any]:
    try:
        payload = json.loads(_config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"profiles": {}, "teachers": {}, "student_assignments": [], "approved_format_baselines": []}
    if not isinstance(payload, Mapping):
        raise ProposalIdentityError("开题报告身份档案必须是 JSON 对象。")
    return dict(payload)


def _matching_assignment(config: Mapping[str, Any], data: Mapping[str, Any]) -> dict[str, Any]:
    student_id = _clean(data.get("student_id"))
    student_name = _clean(data.get("student_name"))
    for raw in config.get("student_assignments", []) or []:
        if not isinstance(raw, Mapping):
            continue
        record = dict(raw)
        record_id = _clean(record.get("student_id"))
        record_name = _clean(record.get("student_name"))
        if student_id and record_id == student_id:
            return record
        if not student_id and student_name and record_name == student_name:
            return record
    return {}


def resolve_proposal_identity(
    data: Mapping[str, Any],
    *,
    profile: object | None = None,
    student_record: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """按聊天、学生档案、学校档案和教师档案的优先级解析字段。"""
    raw = dict(data or {})
    format_profile = resolve_school_format_profile(profile or raw.get("school_profile"))
    config = _load_config()
    profile_record = dict(
        (config.get("profiles", {}) or {}).get("guokai_guangxi_administration", {}) or {}
    )
    assignment = _matching_assignment(config, raw)
    registered_topic = get_topic_assignment(
        student_id=_clean(raw.get("student_id")),
        student_name=_clean(raw.get("student_name")),
    )
    archived = {
        **registered_topic,
        **dict(student_record or {}),
    }
    if archived.get("topic") and not archived.get("thesis_title"):
        archived["thesis_title"] = archived["topic"]
    sources: dict[str, str] = {}
    resolved = dict(raw)

    def choose(field: str, *candidates: tuple[Any, str]) -> str:
        for value, source in candidates:
            cleaned = _clean(value)
            if cleaned:
                sources[field] = source
                return cleaned
        sources[field] = "unresolved"
        return ""

    for field in ("student_id", "student_name", "major", "thesis_title"):
        resolved[field] = choose(
            field,
            (raw.get(field), "chat_or_task_input"),
            (archived.get(field), "student_topic_registry" if registered_topic else "student_profile_or_monitor"),
            (assignment.get(field), "student_assignment"),
            (profile_record.get(field), "school_major_profile"),
        )

    resolved["branch_school"] = choose(
        "branch_school",
        (raw.get("branch_school"), "chat_or_task_input"),
        (archived.get("branch_school"), "student_topic_registry" if registered_topic else "student_profile_or_monitor"),
        (assignment.get("branch_school"), "student_assignment"),
        (profile_record.get("branch_school"), "school_major_profile"),
        (format_profile.proposal_branch_default, "format_profile_default"),
    )
    resolved["learning_center"] = choose(
        "learning_center",
        (raw.get("learning_center"), "chat_or_task_input"),
        (archived.get("learning_center"), "student_topic_registry" if registered_topic else "student_profile_or_monitor"),
        (assignment.get("learning_center"), "student_assignment"),
        (profile_record.get("learning_center"), "school_major_profile"),
        (format_profile.proposal_learning_center_default, "format_profile_default"),
    )
    teacher_name = choose(
        "teacher_name",
        (raw.get("teacher_name") or raw.get("advisor"), "chat_or_task_input"),
        (archived.get("teacher_name") or archived.get("advisor"), "student_topic_registry" if registered_topic else "student_profile_or_monitor"),
        (assignment.get("teacher_name"), "student_assignment"),
    )
    teacher_profile = dict((config.get("teachers", {}) or {}).get(teacher_name, {}) or {})
    resolved["teacher_name"] = teacher_name
    resolved["teacher_title"] = choose(
        "teacher_title",
        (raw.get("teacher_title"), "chat_or_task_input"),
        (archived.get("teacher_title"), "student_topic_registry" if registered_topic else "student_profile_or_monitor"),
        (assignment.get("teacher_title"), "student_assignment"),
        (teacher_profile.get("teacher_title"), f"teacher_profile:{teacher_name}" if teacher_name else "teacher_profile"),
    )
    resolved["proposal_header_prefix"] = choose(
        "proposal_header_prefix",
        (raw.get("proposal_header_prefix"), "chat_or_task_input"),
        (profile_record.get("header_prefix"), "school_major_profile"),
        (format_profile.proposal_header_prefix, "format_profile_default"),
    )

    missing = [field for field in IDENTITY_FIELDS if not _clean(resolved.get(field))]
    conflicts: list[dict[str, str]] = []
    if assignment:
        for field in ("student_name", "student_id", "major", "teacher_name"):
            explicit = _clean(raw.get(field) or (raw.get("advisor") if field == "teacher_name" else ""))
            assigned = _clean(assignment.get(field))
            if explicit and assigned and explicit != assigned:
                conflicts.append({"field": field, "input": explicit, "profile": assigned})

    header = format_profile.proposal_header_template.format(
        prefix=resolved["proposal_header_prefix"],
        branch=resolved["branch_school"],
        center=resolved["learning_center"],
        major=resolved["major"],
    )
    resolved["proposal_header"] = header
    report = {
        "schema_version": 1,
        "student_key": resolved.get("student_id") or resolved.get("student_name"),
        "resolved_identity": {field: resolved.get(field, "") for field in (*IDENTITY_FIELDS, "proposal_header_prefix", "proposal_header")},
        "field_sources": sources,
        "missing_fields": missing,
        "conflicts": conflicts,
        "formal_eligible": not missing and not conflicts,
    }
    return {"data": resolved, "report": report}


def require_complete_proposal_identity(report: Mapping[str, Any]) -> None:
    if not bool(report.get("formal_eligible", False)):
        missing = "、".join(str(item) for item in report.get("missing_fields", []) or [])
        conflicts = report.get("conflicts", []) or []
        raise ProposalIdentityError(f"正式开题报告身份信息不完整或冲突；缺失：{missing or '无'}；冲突：{conflicts or '无'}")


def approved_proposal_format_baselines() -> list[dict[str, Any]]:
    """返回已由用户批准的分维度样稿，路径统一解析到项目根目录。"""
    root = get_project_paths().repo_root
    result: list[dict[str, Any]] = []
    for raw in _load_config().get("approved_format_baselines", []) or []:
        if not isinstance(raw, Mapping):
            continue
        item = dict(raw)
        path = Path(str(item.get("path", "")))
        item["path"] = str((root / path).resolve() if not path.is_absolute() else path.resolve())
        result.append(item)
    return result

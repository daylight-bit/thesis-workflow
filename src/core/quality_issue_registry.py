"""用户指出的项目性质量问题及其晋升状态机。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Mapping

from .quality_feedback import promotion_requires_confirmation
from .portable_governance import private_state_root


ISSUE_STATUSES = ("已记录", "已复现", "已修复", "回归通过", "已晋升")
SENSITIVE_PATTERN = re.compile(r"(?i)(password|passwd|token|cookie|secret|api[_-]?key|口令|密码)")


class QualityIssueRegistryError(RuntimeError):
    """质量问题证据不全或状态跳跃。"""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _registry_dir(directory: str | Path | None = None) -> Path:
    # 用户问题证据与修复过程只保留在当前使用者的私有状态目录。
    return Path(directory).expanduser().resolve() if directory else private_state_root(create=True) / "quality_issues"


def _issue_path(issue_id: str, directory: str | Path | None = None) -> Path:
    return _registry_dir(directory) / f"{issue_id}.json"


def list_unresolved_issue_ids(
    *,
    task_id: str = "",
    directory: str | Path | None = None,
) -> list[str]:
    """列出当前任务尚未晋升闭环的问题编号，供正式交付门禁使用。"""
    unresolved: list[str] = []
    target_task = str(task_id or "").strip()
    for path in _registry_dir(directory).glob("quality_*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if target_task and str(payload.get("task_id", "") or "").strip() != target_task:
            continue
        if str(payload.get("status", "") or "已记录") != "已晋升":
            issue_id = str(payload.get("issue_id", "") or "").strip()
            if issue_id:
                unresolved.append(issue_id)
    return sorted(set(unresolved))


def _privacy_safe_evidence_refs(paths: list[str]) -> list[str]:
    refs = []
    for index, raw in enumerate(paths, start=1):
        value = str(raw or "").strip()
        suffix = Path(value).suffix.lower()[:12]
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
        refs.append(f"evidence_{index:02d}:{digest}{suffix}")
    return refs


def record_quality_issue(
    *,
    user_report: str,
    evidence_paths: list[str],
    affected_file: str,
    location: str,
    root_cause: str = "",
    impact_scope: str = "task",
    task_id: str = "",
    registry_dir: str | Path | None = None,
) -> dict[str, Any]:
    serialized_input = "|".join((user_report, affected_file, location, root_cause))
    if SENSITIVE_PATTERN.search(serialized_input):
        raise QualityIssueRegistryError("质量问题记录疑似包含口令、令牌或会话等敏感信息，禁止落盘。")
    seed = "|".join((user_report, affected_file, location))
    issue_id = "quality_" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:14]
    path = _issue_path(issue_id, registry_dir)
    current: dict[str, Any] = {}
    if path.exists():
        current = json.loads(path.read_text(encoding="utf-8"))
    payload = {
        **current,
        "schema_version": 2,
        "issue_id": issue_id,
        "user_report": user_report,
        "evidence_paths": _privacy_safe_evidence_refs(evidence_paths),
        "evidence_paths_redacted": True,
        "affected_file": affected_file,
        "location": location,
        "root_cause": root_cause or str(current.get("root_cause", "")),
        "impact_scope": impact_scope,
        "task_id": str(task_id or current.get("task_id", "")).strip(),
        "status": str(current.get("status", "已记录")),
        "status_history": list(current.get("status_history", []) or []) or [
            {"status": "已记录", "at": _now()}
        ],
        "updated_at": _now(),
        "document_fix": dict(current.get("document_fix", {}) or {}),
        "project_fix": dict(current.get("project_fix", {}) or {}),
        "regression": dict(current.get("regression", {}) or {}),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    payload["registry_path"] = str(path)
    return payload


def validate_and_promote_issue(
    issue_id: str,
    *,
    document_fix: Mapping[str, Any],
    project_fix: Mapping[str, Any],
    regression: Mapping[str, Any],
    target_status: str = "已晋升",
    registry_dir: str | Path | None = None,
    target_scope: str = "task",
    user_confirmed: bool = False,
    modifies_existing_formal_doc: bool = False,
    conflicts_with_official_spec: bool = False,
) -> dict[str, Any]:
    if target_status not in ISSUE_STATUSES:
        raise QualityIssueRegistryError(f"未知问题状态：{target_status}")
    path = _issue_path(issue_id, registry_dir)
    if not path.exists():
        raise QualityIssueRegistryError(f"质量问题未登记：{issue_id}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if promotion_requires_confirmation(
        target_scope=target_scope,
        modifies_existing_formal_doc=modifies_existing_formal_doc,
        conflicts_with_official_spec=conflicts_with_official_spec,
    ) and not user_confirmed:
        raise QualityIssueRegistryError("全校/全局晋升、修改正式稿或冲突官方规范时必须先由用户确认。")
    if target_status in {"已修复", "回归通过", "已晋升"} and not project_fix.get("paths"):
        raise QualityIssueRegistryError("项目性问题必须提供生成规则或验收规则的修复路径。")
    if target_status in {"回归通过", "已晋升"} and not (
        regression.get("failed_before") and regression.get("passed_after") and regression.get("tests")
    ):
        raise QualityIssueRegistryError("晋升前必须同时保存修复前失败和修复后通过的回归证据。")
    if target_status == "已晋升" and not regression.get("normal_cases_replayed"):
        raise QualityIssueRegistryError("晋升前必须回放同模块正常样本，防止修复引入回归。")
    affected_docx = str(payload.get("affected_file", "") or "").lower().endswith(".docx")
    if target_status == "已晋升" and affected_docx and not (
        document_fix.get("passed")
        and document_fix.get("structure_passed")
        and document_fix.get("render_passed")
    ):
        raise QualityIssueRegistryError("Word 问题晋升前必须保存当前文档修复、结构验收和渲染验收证据。")
    current_status = str(payload.get("status", "已记录"))
    current_index = ISSUE_STATUSES.index(current_status) if current_status in ISSUE_STATUSES else 0
    target_index = ISSUE_STATUSES.index(target_status)
    if target_index < current_index:
        raise QualityIssueRegistryError("质量问题状态不能回退。")
    history = list(payload.get("status_history", []) or [])
    for status in ISSUE_STATUSES[current_index + 1: target_index + 1]:
        history.append({"status": status, "at": _now()})
    payload.update({
        "document_fix": dict(document_fix),
        "project_fix": dict(project_fix),
        "regression": dict(regression),
        "status": target_status,
        "status_history": history,
        "updated_at": _now(),
        "promotion": {
            "target_scope": target_scope,
            "user_confirmed": bool(user_confirmed),
            "modifies_existing_formal_doc": bool(modifies_existing_formal_doc),
            "conflicts_with_official_spec": bool(conflicts_with_official_spec),
        },
    })
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    payload["registry_path"] = str(path)
    return payload

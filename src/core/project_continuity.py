"""项目级持续记忆与纠错状态。

该模块把 Trellis 运行记忆、质量问题库和当前任务范围汇总为一个
私有连续状态。它不是论文内容库，也不保存用户原话、正文或账号信息，
作用是让每次新聊天/新任务都能先加载已经发现的错误和已验证的修复规则。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from .portable_governance import initialize_private_state, private_state_root


CONTINUITY_SCHEMA_VERSION = 1
CONTINUITY_FILENAME = "continuity_state.json"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _canonical(payload: Mapping[str, Any]) -> str:
    # ``path`` 只作为调用方便利返回值，不写入状态哈希，避免同一状态
    # 在返回对象和从磁盘重新读取时出现不一致。
    value = {
        key: item for key, item in dict(payload).items()
        if key not in {"state_sha256", "path"}
    }
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def continuity_state_path(repo_root: str | Path | None = None) -> Path:
    return private_state_root(repo_root, create=True) / CONTINUITY_FILENAME


def _read_quality_history(repo_root: str | Path | None = None) -> list[dict[str, Any]]:
    """只读取质量问题的脱敏状态，不把用户原话重新暴露给任务上下文。"""
    quality_dir = private_state_root(repo_root, create=True) / "quality_issues"
    records: list[dict[str, Any]] = []
    for path in sorted(quality_dir.glob("quality_*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, Mapping):
            continue
        issue_id = str(raw.get("issue_id", "") or path.stem).strip()
        if not issue_id:
            continue
        records.append(
            {
                "issue_id": issue_id,
                "status": str(raw.get("status", "已记录") or "已记录"),
                "impact_scope": str(raw.get("impact_scope", "task") or "task"),
                "affected_file_name": Path(str(raw.get("affected_file", "") or "")).name,
                "location": str(raw.get("location", "") or "")[:120],
                "root_cause_recorded": bool(str(raw.get("root_cause", "") or "").strip()),
                "project_fix_recorded": bool(dict(raw.get("project_fix", {}) or {}).get("paths")),
                "regression_recorded": bool(dict(raw.get("regression", {}) or {}).get("tests")),
                "updated_at": str(raw.get("updated_at", "") or ""),
            }
        )
    return records


def load_continuity_state(repo_root: str | Path | None = None) -> dict[str, Any]:
    initialize_private_state(repo_root)
    path = continuity_state_path(repo_root)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return {
            "schema_version": CONTINUITY_SCHEMA_VERSION,
            "updated_at": "",
            "scope": {},
            "quality_issues": [],
            "memory": {},
            "state_sha256": "",
        }
    return dict(payload) if isinstance(payload, Mapping) else {}


def validate_continuity_state(state: Mapping[str, Any]) -> dict[str, Any]:
    failures: list[str] = []
    if not state:
        failures.append("continuity_state_missing")
    elif int(state.get("schema_version", 0) or 0) != CONTINUITY_SCHEMA_VERSION:
        failures.append("continuity_state_schema_mismatch")
    elif str(state.get("state_sha256", "") or "") != _canonical(state):
        failures.append("continuity_state_hash_mismatch")
    return {"passed": not failures, "failures": failures}


def refresh_project_continuity(
    *,
    repo_root: str | Path | None = None,
    school_scope_key: str = "",
    major_scope_key: str = "",
    document_type: str = "",
    task_id: str = "",
    memory_bucket: str = "",
    memory_hits: Iterable[str] = (),
    observed_rule_ids: Iterable[str] = (),
    promoted_rule_ids: Iterable[str] = (),
    regressed_rule_ids: Iterable[str] = (),
    task_status: str = "",
) -> dict[str, Any]:
    """原子刷新连续状态，供下一次任务直接继承。"""
    initialize_private_state(repo_root)
    state = {
        "schema_version": CONTINUITY_SCHEMA_VERSION,
        "updated_at": _now(),
        "scope": {
            "school_scope_key": str(school_scope_key or "").strip(),
            "major_scope_key": str(major_scope_key or "").strip(),
            "document_type": str(document_type or "").strip(),
        },
        "last_task": {
            "task_id": str(task_id or "").strip(),
            "status": str(task_status or "").strip(),
            "memory_bucket": str(memory_bucket or "").strip(),
            "memory_hits": sorted({str(item).strip() for item in memory_hits if str(item).strip()}),
            "observed_rule_ids": sorted({str(item).strip() for item in observed_rule_ids if str(item).strip()}),
            "promoted_rule_ids": sorted({str(item).strip() for item in promoted_rule_ids if str(item).strip()}),
            "regressed_rule_ids": sorted({str(item).strip() for item in regressed_rule_ids if str(item).strip()}),
        },
        "quality_issues": _read_quality_history(repo_root),
        "memory": {
            "verified_rule_count": len(sorted({str(item).strip() for item in memory_hits if str(item).strip()})),
            "last_refresh_source": "trellis_runtime",
        },
    }
    state["state_sha256"] = _canonical(state)
    path = continuity_state_path(repo_root)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return {**state, "path": str(path)}


def continuity_guidance(
    state: Mapping[str, Any],
    *,
    school_scope_key: str = "",
    major_scope_key: str = "",
    document_type: str = "",
) -> dict[str, Any]:
    """把历史问题压缩为当前任务可执行的提示，不复制敏感证据。"""
    relevant = []
    stored_scope = dict(state.get("scope", {}) or {}) if isinstance(state, Mapping) else {}
    requested_scope = {
        "school_scope_key": str(school_scope_key or "").strip(),
        "major_scope_key": str(major_scope_key or "").strip(),
        "document_type": str(document_type or "").strip(),
    }
    scope_mismatch = bool(
        any(
            stored_scope.get(key)
            and requested_scope.get(key)
            and str(stored_scope.get(key)) != str(requested_scope.get(key))
            for key in requested_scope
        )
    )
    for item in list(state.get("quality_issues", []) or []):
        if not isinstance(item, Mapping):
            continue
        status = str(item.get("status", "") or "")
        if status == "已晋升":
            continue
        # task 级问题只由对应任务合同处理；跨聊天只继承已确认的
        # project/major/school/global 规则，避免把别的学生的临时问题带入当前稿。
        if str(item.get("impact_scope", "task") or "task") == "task":
            continue
        relevant.append(item)
    lines = []
    for item in relevant[:12]:
        issue_id = str(item.get("issue_id", "") or "")
        location = str(item.get("location", "") or "")
        if issue_id:
            lines.append(f"- 历史问题 {issue_id}（{location or '未标注位置'}）必须先检查并避免复现。")
    return {
        "state_valid": validate_continuity_state(state).get("passed", False),
        "scope_mismatch": scope_mismatch,
        "requires_scope_rebuild": scope_mismatch,
        "open_issue_ids": [str(item.get("issue_id", "")) for item in relevant if item.get("issue_id")],
        "guidance": "\n".join(lines),
        "scope": {
            "school_scope_key": str(school_scope_key or "").strip(),
            "major_scope_key": str(major_scope_key or "").strip(),
            "document_type": str(document_type or "").strip(),
        },
    }

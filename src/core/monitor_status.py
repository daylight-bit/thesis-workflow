"""论文本地进度的结构化监控记录。"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from .output_organization import ARTIFACTS_DIRECTORY_NAME, mark_hidden, student_delivery_dir


MONITOR_STATUS_FILENAME = "monitor_status.json"


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def monitor_status_path(*, student_name: str, output_path: str | Path | None = None) -> Path:
    """返回学生目录唯一的监控状态文件路径，不含账号口令。"""
    if output_path:
        student_dir = Path(output_path).expanduser().resolve().parent
    else:
        student_dir = student_delivery_dir(student_name)
    return student_dir / ARTIFACTS_DIRECTORY_NAME / MONITOR_STATUS_FILENAME


def _read_existing(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return dict(payload) if isinstance(payload, Mapping) else {}
    except (OSError, ValueError, TypeError):
        return {}


def write_monitor_status(
    metadata: Mapping[str, Any],
    *,
    local_stage: str,
    local_status: str,
    blocking_reasons: Sequence[str] | None = None,
    output_path: str | Path | None = None,
    submission_path: str | Path | None = None,
    platform_status: str = "",
    platform_feedback: Sequence[Mapping[str, Any]] | None = None,
    platform_feedback_source: str = "",
    proposal_approval_status: str = "",
    thesis_release_status: str = "",
) -> Path:
    """原子写入本地论文进度；平台状态由桌面监控数据库独立维护。"""
    student_name = str(metadata.get("student_name", "") or "").strip()
    if not student_name:
        raise ValueError("写入论文监控状态需要 student_name。")
    target = monitor_status_path(student_name=student_name, output_path=output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    mark_hidden(target.parent)
    existing = _read_existing(target)
    now = _now()
    reasons = [str(item).strip() for item in (blocking_reasons or []) if str(item).strip()]
    payload = {
        "schema_version": 2,
        "student_name": student_name,
        "student_id": str(metadata.get("student_id", "") or "").strip(),
        "major": str(metadata.get("major", "") or "").strip(),
        "thesis_title": str(metadata.get("thesis_title", "") or "").strip(),
        "local_stage": str(local_stage or "").strip(),
        "local_status": str(local_status or "").strip(),
        "last_local_update_at": now,
        "submission_path": str(Path(submission_path).expanduser().resolve()) if submission_path else "",
        "blocking_reasons": reasons,
        "platform_status": str(platform_status or existing.get("platform_status", "")).strip(),
        "last_platform_refresh_at": now if platform_status else str(existing.get("last_platform_refresh_at", "")),
        "platform_feedback": [dict(item) for item in (platform_feedback if platform_feedback is not None else existing.get("platform_feedback", [])) if isinstance(item, Mapping)],
        "platform_feedback_source": str(platform_feedback_source or existing.get("platform_feedback_source", "")).strip(),
        "rejection_count": int(existing.get("rejection_count", 0) or 0) + (1 if str(platform_status).strip() == "驳回" else 0),
        "revision_round": int(existing.get("revision_round", 0) or 0) + (1 if str(local_status).strip() == "导师意见待修改" else 0),
        "proposal_approval_status": str(proposal_approval_status or existing.get("proposal_approval_status", "待提交")).strip(),
        "thesis_release_status": str(thesis_release_status or existing.get("thesis_release_status", "未放行")).strip(),
        "created_at": str(existing.get("created_at", "") or now),
    }
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)
    return target


def record_platform_rejection(
    metadata: Mapping[str, Any],
    *,
    feedback_text: str,
    detail_url: str = "",
    source: str = "platform_detail_page",
    output_path: str | Path | None = None,
) -> Path:
    """平台明确驳回时写入原始意见，并阻断论文终稿放行。"""
    text = str(feedback_text or "").strip()
    if not text:
        raise ValueError("平台驳回意见为空，不能伪造已读取的老师意见。")
    item = {"id": f"platform_{_now()}", "instruction": text, "target": "待根据老师意见定位", "expected_evidence": [], "required_document_checks": [], "source_feedback_ids": [], "source": source, "detail_url": str(detail_url or "").strip(), "captured_at": _now(), "status": "pending"}
    return write_monitor_status(
        metadata, local_stage="导师意见修订", local_status="导师意见待修改",
        blocking_reasons=["平台驳回意见未闭环"], output_path=output_path,
        platform_status="驳回", platform_feedback=[item], platform_feedback_source=source,
        proposal_approval_status="驳回" if str(metadata.get("document_stage", "")) == "proposal" else "已通过",
        thesis_release_status="未放行",
    )


def build_platform_feedback_tasks(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """将平台原始意见转换为必须逐条闭环的结构化修订任务。"""
    tasks = []
    for index, raw in enumerate(items, start=1):
        instruction = str(raw.get("instruction", "") or "").strip()
        if not instruction:
            continue
        tasks.append({"id": str(raw.get("id") or f"platform_feedback_{index}"), "instruction": instruction, "target": str(raw.get("target") or "待定位"), "category": "content", "expected_evidence": list(raw.get("expected_evidence", []) or []), "required_document_checks": list(raw.get("required_document_checks", []) or []), "source_feedback_ids": [str(raw.get("id") or f"platform_feedback_{index}")], "source": str(raw.get("source") or "platform_detail_page"), "status": "pending"})
    return tasks


def require_thesis_release(metadata: Mapping[str, Any], *, output_path: str | Path | None = None) -> dict[str, Any]:
    """论文正文只能在开题通过且老师/平台反馈全部闭环后进入 production 构建。"""
    path = monitor_status_path(student_name=str(metadata.get("student_name", "")), output_path=output_path)
    state = _read_existing(path)
    if str(state.get("proposal_approval_status", "")) != "老师确认通过":
        raise ValueError("开题报告尚未获得老师确认通过，禁止生成论文终稿。")
    if any(str(item.get("status", "pending")) != "resolved" for item in state.get("platform_feedback", []) if isinstance(item, Mapping)):
        raise ValueError("老师或平台反馈意见尚未逐条闭环，禁止生成论文终稿。")
    return state

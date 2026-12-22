"""轻量统一任务状态适配层；不替换既有 Trellis 和任务合同。"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Mapping


TASK_STATES = ("准备中", "题目待确认", "大纲待确认", "自动生成中", "自动修订中", "验收中", "需要人工处理", "可提交")
_ALIASES = {"draft": "准备中", "topic_pending": "题目待确认", "outline_pending": "大纲待确认", "generating": "自动生成中", "revising": "自动修订中", "validating": "验收中", "blocked": "需要人工处理", "ready": "可提交"}


@dataclass(frozen=True)
class TaskState:
    state: str = "准备中"
    topic_confirmed: bool = False
    outline_confirmed: bool = False
    human_submission_confirmed: bool = False
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_task_state(value: str) -> str:
    value = str(value or "").strip()
    state = _ALIASES.get(value, value)
    if state not in TASK_STATES:
        raise ValueError(f"未知任务状态：{value}")
    return state


def derive_task_state(*, topic_confirmed: bool, outline_confirmed: bool, generating: bool = False, revising: bool = False, validating: bool = False, blocked: bool = False, ready: bool = False, submission_confirmed: bool = False, reason: str = "") -> TaskState:
    if blocked:
        state = "需要人工处理"
    elif ready and submission_confirmed:
        state = "可提交"
    elif validating:
        state = "验收中"
    elif revising:
        state = "自动修订中"
    elif generating:
        state = "自动生成中"
    elif not topic_confirmed:
        state = "题目待确认"
    elif not outline_confirmed:
        state = "大纲待确认"
    else:
        state = "准备中"
    return TaskState(state, bool(topic_confirmed), bool(outline_confirmed), bool(submission_confirmed), str(reason or ""))


def state_from_legacy(payload: Mapping[str, Any] | None) -> TaskState:
    data = dict(payload or {})
    return TaskState(normalize_task_state(str(data.get("state", data.get("status", "准备中")))), bool(data.get("topic_confirmed")), bool(data.get("outline_confirmed")), bool(data.get("human_submission_confirmed")), str(data.get("reason", "") or ""))

"""开题报告进度表的证据锁定。

进度表不是可以随重建日期自动推算的正文内容。已有学校/导师明确时间表，或
上一版已获认可时，后续修改只能原样沿用该表；没有证据时不得以项目默认日期
覆盖。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable, Mapping


class ProposalScheduleError(ValueError):
    """进度表缺少权威来源或被非授权改写。"""


def normalize_schedule(value: Iterable[Any]) -> list[str]:
    """保留阶段原文，仅清除首尾空白，避免改写时间节点。"""
    return [str(item).strip() for item in value if str(item).strip()]


def schedule_digest(value: Iterable[Any]) -> str:
    """生成阶段原文的稳定摘要，用于后续修订防漂移。"""
    content = json.dumps(normalize_schedule(value), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def build_locked_schedule_policy(
    schedule: Iterable[Any], *, authority_id: str, evidence_description: str
) -> dict[str, Any]:
    """把已核验的学校/导师进度表写入任务合同元数据。"""
    normalized = normalize_schedule(schedule)
    if not normalized or not str(authority_id).strip() or not str(evidence_description).strip():
        raise ProposalScheduleError("锁定学校进度表必须提供阶段内容、权威来源编号和证据说明。")
    return {
        "mode": "school_evidence_locked",
        "authority_id": str(authority_id).strip(),
        "evidence_description": str(evidence_description).strip(),
        "authoritative_schedule": normalized,
        "stage_count": len(normalized),
        "authoritative_schedule_sha256": schedule_digest(normalized),
    }


def validate_locked_schedule_policy(schedule: Iterable[Any], policy: Mapping[str, Any]) -> dict[str, Any]:
    """验证当前稿没有把已核验进度表重新生成或私自改写。"""
    current = normalize_schedule(schedule)
    authoritative = normalize_schedule(policy.get("authoritative_schedule", []))
    expected_digest = str(policy.get("authoritative_schedule_sha256", "") or "")
    failures: list[str] = []
    if str(policy.get("mode", "") or "") != "school_evidence_locked":
        failures.append("mode_not_locked")
    if not str(policy.get("authority_id", "") or "").strip():
        failures.append("authority_id_missing")
    if not str(policy.get("evidence_description", "") or "").strip():
        failures.append("evidence_description_missing")
    if not authoritative:
        failures.append("authoritative_schedule_missing")
    if int(policy.get("stage_count", 0) or 0) != len(authoritative):
        failures.append("stage_count_mismatch")
    if not expected_digest or expected_digest != schedule_digest(authoritative):
        failures.append("authoritative_schedule_digest_mismatch")
    if current != authoritative:
        failures.append("current_schedule_drift")
    return {
        "passed": not failures,
        "failures": failures,
        "current_schedule": current,
        "authoritative_schedule": authoritative,
        "authority_id": str(policy.get("authority_id", "") or ""),
    }

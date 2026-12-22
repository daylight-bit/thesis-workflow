"""把用户发现的问题沉淀为可回放的质量反馈记录。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any, Dict, Iterable


class QualityFeedbackError(ValueError):
    """反馈记录缺少闭环证据或需要人工确认。"""


SENSITIVE_PATTERN = re.compile(r"(?i)(password|passwd|token|cookie|secret|api[_-]?key|口令|密码)")


@dataclass(frozen=True)
class QualityFeedbackCase:
    case_id: str
    issue_type: str
    symptom: str
    root_cause: str
    fix_summary: str
    regression_tests: tuple[str, ...]
    school_scope: str = ""
    major_scope: str = ""
    document_type: str = ""
    status: str = "fixed"
    evidence_labels: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": 1,
            "case_id": self.case_id,
            "issue_type": self.issue_type,
            "symptom": self.symptom,
            "root_cause": self.root_cause,
            "fix_summary": self.fix_summary,
            "regression_tests": list(self.regression_tests),
            "school_scope": self.school_scope,
            "major_scope": self.major_scope,
            "document_type": self.document_type,
            "status": self.status,
            "evidence_labels": list(self.evidence_labels),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }


def validate_feedback_case(case: QualityFeedbackCase) -> None:
    required = [case.case_id, case.issue_type, case.symptom, case.root_cause, case.fix_summary]
    if not all(str(item or "").strip() for item in required):
        raise QualityFeedbackError("反馈必须包含问题、根因、修复和稳定 case_id")
    if case.status == "fixed" and not case.regression_tests:
        raise QualityFeedbackError("问题标记为 fixed 前必须至少绑定一个回归测试")
    serialized = json.dumps(case.to_dict(), ensure_ascii=False)
    if SENSITIVE_PATTERN.search(serialized):
        raise QualityFeedbackError("反馈样本疑似包含口令、令牌或会话信息，禁止落盘")


def promotion_requires_confirmation(
    *,
    target_scope: str,
    modifies_existing_formal_doc: bool = False,
    conflicts_with_official_spec: bool = False,
) -> bool:
    """全校/全局晋升、改正式稿或冲突官方规范时必须等待用户确认。"""
    return bool(
        target_scope in {"school", "global"}
        or modifies_existing_formal_doc
        or conflicts_with_official_spec
    )


def write_feedback_case(
    case: QualityFeedbackCase,
    directory: str | Path,
    *,
    target_scope: str = "task",
    user_confirmed: bool = False,
    modifies_existing_formal_doc: bool = False,
    conflicts_with_official_spec: bool = False,
) -> Path:
    """写入脱敏反馈样本；需要确认的晋升不允许静默落盘。"""
    validate_feedback_case(case)
    if promotion_requires_confirmation(
        target_scope=target_scope,
        modifies_existing_formal_doc=modifies_existing_formal_doc,
        conflicts_with_official_spec=conflicts_with_official_spec,
    ) and not user_confirmed:
        raise QualityFeedbackError("该反馈会升级为全校/全局规则、修改正式稿或冲突官方规范，必须先由用户确认")
    target_dir = Path(directory).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{case.case_id}.json"
    target.write_text(json.dumps(case.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return target

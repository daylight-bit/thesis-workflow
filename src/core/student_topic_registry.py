"""学生已确认选题的本机私有登记册。

本模块只保存学生、专业、确认题目和候选来源摘要，不保存平台账号、口令、会话
或论文正文。它用于阻止批量任务中不同学生串题，也不能被打进可移植净包。
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from difflib import SequenceMatcher
from typing import Any, Mapping

from .portable_governance import private_registry_path
from .topic_region_policy import require_topic_candidates_for_display


REGISTRY_FILENAME = "student_topic_assignments.json"
STUDENT_ID_PATTERN = re.compile(r"^\d{13}$")


class StudentTopicRegistryError(RuntimeError):
    """学生选题登记存在冲突或缺少必要证据。"""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _registry_path(path: str | Path | None = None) -> Path:
    return Path(path).expanduser().resolve() if path else private_registry_path(REGISTRY_FILENAME)


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "assignments": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StudentTopicRegistryError(f"学生选题登记册无法读取：{path}") from exc
    if not isinstance(payload, Mapping) or not isinstance(payload.get("assignments", []), list):
        raise StudentTopicRegistryError("学生选题登记册结构无效。")
    return {
        "schema_version": 1,
        "assignments": [dict(item) for item in payload["assignments"] if isinstance(item, Mapping)],
    }


def list_topic_assignments(*, registry_path: str | Path | None = None) -> list[dict[str, Any]]:
    """返回不含敏感信息的已确认选题登记。"""
    return _load(_registry_path(registry_path))["assignments"]


def _topic_similarity(left: str, right: str) -> float:
    """同时比较文字和句式；防止只替换病种/地名的模板题重复出现。"""
    compact = lambda value: re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(value or "").lower())
    a, b = compact(left), compact(right)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _topic_template_signature(topic: str) -> str:
    """提取研究动作和题尾结构，识别高度模板化的同专业题目。"""
    text = re.sub(r"\s+", "", str(topic or ""))
    text = re.sub(r"——?以[^为]+为例", "——以案例为例", text)
    text = re.sub(r"现状调查与对策|现状及对策|问题及对策|优化研究", "研究动作", text)
    return text


def audit_topic_distinctness(*, topic: str, major: str, student_id: str = "", registry_path: str | Path | None = None) -> dict[str, Any]:
    """选题登记前检查同专业已有题目，阻断过高文字或句式相似度。"""
    comparisons = []
    blockers = []
    current = str(topic or "").strip()
    for raw in list_topic_assignments(registry_path=registry_path):
        if str(raw.get("major", "") or "").strip() != str(major or "").strip():
            continue
        if student_id and str(raw.get("student_id", "") or "").strip() == str(student_id).strip():
            continue
        other = str(raw.get("topic", "") or "").strip()
        score = _topic_similarity(current, other)
        same_template = bool(_topic_template_signature(current) and _topic_template_signature(current) == _topic_template_signature(other))
        item = {"student_id": raw.get("student_id", ""), "student_name": raw.get("student_name", ""), "topic": other, "similarity": round(score, 4), "same_template_signature": same_template}
        comparisons.append(item)
        if score >= 0.68 or same_template:
            blockers.append(item)
    return {"passed": not blockers, "compared_count": len(comparisons), "blockers": blockers, "comparisons": sorted(comparisons, key=lambda x: x["similarity"], reverse=True)}


def get_topic_assignment(
    *,
    student_id: str = "",
    student_name: str = "",
    registry_path: str | Path | None = None,
) -> dict[str, Any]:
    """按学号优先、姓名兜底查询唯一学生的选题登记。"""
    clean_id = str(student_id or "").strip()
    clean_name = str(student_name or "").strip()
    for item in list_topic_assignments(registry_path=registry_path):
        if clean_id and str(item.get("student_id", "") or "").strip() == clean_id:
            return dict(item)
        if not clean_id and clean_name and str(item.get("student_name", "") or "").strip() == clean_name:
            return dict(item)
    return {}


def register_confirmed_topic_assignment(
    *,
    student_id: str,
    student_name: str,
    major: str,
    candidate: Mapping[str, Any],
    approval_note: str,
    teacher_name: str = "",
    teacher_title: str = "",
    registry_path: str | Path | None = None,
    replace_existing: bool = False,
) -> dict[str, Any]:
    """登记用户已确认的题目，并拒绝学生串题或同批重复题。"""
    clean_id = str(student_id or "").strip()
    clean_name = str(student_name or "").strip()
    clean_major = str(major or "").strip()
    item = dict(candidate or {})
    topic = str(item.get("topic", "") or "").strip()
    if not STUDENT_ID_PATTERN.fullmatch(clean_id):
        raise StudentTopicRegistryError("学生学号必须为 13 位数字。")
    if not clean_name or not clean_major or not topic or not str(approval_note or "").strip():
        raise StudentTopicRegistryError("登记选题必须提供学号、姓名、专业、候选题和确认说明。")

    distinctness = audit_topic_distinctness(topic=topic, major=clean_major, student_id=clean_id, registry_path=registry_path)
    if not distinctness["passed"]:
        top = distinctness["blockers"][0]
        raise StudentTopicRegistryError(
            f"题目与同专业已有题目过于相似（{top.get('similarity', 0):.2f}），或沿用了相同句式模板；必须更换研究问题、分析视角或题目结构。"
        )

    # 选题登记只接收已通过“真实对象 + 两条来源”的候选，避免未来任务从
    # 私有状态重新取出一个未核验的泛题。
    require_topic_candidates_for_display([item], major=clean_major)

    path = _registry_path(registry_path)
    payload = _load(path)
    assignments = list(payload["assignments"])
    existing_index = next(
        (index for index, raw in enumerate(assignments) if str(raw.get("student_id", "") or "").strip() == clean_id),
        None,
    )
    for raw in assignments:
        if (
            str(raw.get("student_id", "") or "").strip() != clean_id
            and str(raw.get("topic", "") or "").strip() == topic
        ):
            raise StudentTopicRegistryError(
                f"题目已分配给学生“{raw.get('student_name', '')}”，不能重复登记给“{clean_name}”。"
            )
    if existing_index is not None:
        existing = assignments[existing_index]
        same_assignment = (
            str(existing.get("student_name", "") or "").strip() == clean_name
            and str(existing.get("major", "") or "").strip() == clean_major
            and str(existing.get("topic", "") or "").strip() == topic
        )
        if same_assignment:
            return dict(existing)
        if not replace_existing:
            raise StudentTopicRegistryError(
                f"学号“{clean_id}”已有不同选题，必须显式确认后才能替换。"
            )

    source_cards = [
        {
            "title": str(card.get("title", "") or "").strip(),
            "publisher": str(card.get("publisher", "") or "").strip(),
            "url": str(card.get("url", "") or "").strip(),
            "accessed_at": str(card.get("accessed_at", "") or "").strip(),
        }
        for card in item.get("source_cards", []) or []
        if isinstance(card, Mapping)
    ]
    record = {
        "schema_version": 1,
        "student_id": clean_id,
        "student_name": clean_name,
        "major": clean_major,
        "topic": topic,
        "teacher_name": str(teacher_name or "").strip(),
        "teacher_title": str(teacher_title or "").strip(),
        "candidate_source_cards": source_cards,
        "topic_confirmed": True,
        "outline_confirmed": False,
        "proposal_approval_status": "待提交",
        "thesis_release_status": "未放行",
        "approval_note": str(approval_note).strip(),
        "confirmed_at": _now(),
    }
    if existing_index is None:
        assignments.append(record)
    else:
        assignments[existing_index] = record
    payload["assignments"] = assignments
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return record


def update_student_teacher_assignment(
    *,
    student_id: str,
    student_name: str,
    teacher_name: str,
    teacher_title: str = "",
    registry_path: str | Path | None = None,
) -> dict[str, Any]:
    """更新已登记学生的教师归属；职称未知时保持为空而不伪造。"""
    clean_id = str(student_id or "").strip()
    clean_name = str(student_name or "").strip()
    clean_teacher = str(teacher_name or "").strip()
    if not STUDENT_ID_PATTERN.fullmatch(clean_id) or not clean_name or not clean_teacher:
        raise StudentTopicRegistryError("更新教师归属必须提供有效学号、姓名和指导教师姓名。")
    path = _registry_path(registry_path)
    payload = _load(path)
    assignments = list(payload["assignments"])
    index = next(
        (idx for idx, raw in enumerate(assignments) if str(raw.get("student_id", "") or "").strip() == clean_id),
        None,
    )
    if index is None:
        raise StudentTopicRegistryError("学生尚未登记选题，不能单独写入教师归属。")
    record = dict(assignments[index])
    if str(record.get("student_name", "") or "").strip() != clean_name:
        raise StudentTopicRegistryError("学号与姓名不一致，禁止写入教师归属。")
    record["teacher_name"] = clean_teacher
    record["teacher_title"] = str(teacher_title or "").strip()
    record["teacher_updated_at"] = _now()
    assignments[index] = record
    payload["assignments"] = assignments
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return record


def record_outline_confirmation(
    *,
    student_id: str,
    student_name: str,
    thesis_outline: str,
    approval_note: str,
    registry_path: str | Path | None = None,
) -> dict[str, Any]:
    """保存用户已确认的论文框架，供后续开题报告与正文合同复用。"""
    clean_id = str(student_id or "").strip()
    clean_name = str(student_name or "").strip()
    outline = str(thesis_outline or "").strip()
    note = str(approval_note or "").strip()
    if not STUDENT_ID_PATTERN.fullmatch(clean_id) or not clean_name or not outline or not note:
        raise StudentTopicRegistryError("登记大纲确认必须提供有效学号、姓名、完整论文框架和确认说明。")
    path = _registry_path(registry_path)
    payload = _load(path)
    assignments = list(payload["assignments"])
    index = next(
        (idx for idx, raw in enumerate(assignments) if str(raw.get("student_id", "") or "").strip() == clean_id),
        None,
    )
    if index is None:
        raise StudentTopicRegistryError("学生尚未登记选题，不能单独登记论文框架。")
    record = dict(assignments[index])
    if str(record.get("student_name", "") or "").strip() != clean_name:
        raise StudentTopicRegistryError("学号与姓名不一致，禁止登记论文框架。")
    outline_lines = [line.strip() for line in outline.splitlines() if line.strip()]
    record["outline_confirmed"] = True
    record["outline_lines"] = outline_lines
    record["outline_hash"] = hashlib.sha256("\n".join(outline_lines).encode("utf-8")).hexdigest()
    record["outline_approval_note"] = note
    record["outline_confirmed_at"] = _now()
    assignments[index] = record
    payload["assignments"] = assignments
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return record

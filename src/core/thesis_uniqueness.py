"""正式论文的选题、大纲确认与跨论文相似度审计。

本模块只记录已通过全部验收的 production 成品。它不做查重替代，
而是防止同一专业的批量论文在选题、章节结构与证据路径上高度趋同。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Mapping, Sequence

from .portable_governance import private_registry_path
from .similarity_audit import build_paragraph_signatures


class ThesisUniquenessError(RuntimeError):
    """选题、大纲确认或批量相似度未通过。"""


REGISTRY_FILENAME = "approved_thesis_registry.json"
TITLE_BLOCK_THRESHOLD = 0.78
OUTLINE_BLOCK_THRESHOLD = 0.72
EVIDENCE_OVERLAP_BLOCK_THRESHOLD = 0.72
BODY_PARAGRAPH_OVERLAP_BLOCK_THRESHOLD = 0.38
NON_BODY_OUTLINE_TITLES = {
    "摘要",
    "中文摘要",
    "abstract",
    "关键词",
    "关键字",
    "keywords",
    "参考文献",
    "参考资料",
    "致谢",
    "谢辞",
    "附录",
}


def _compact_text(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(value or "").lower())


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _char_ngrams(value: str, size: int = 2) -> set[str]:
    text = _compact_text(value)
    if not text:
        return set()
    if len(text) <= size:
        return {text}
    return {text[index:index + size] for index in range(len(text) - size + 1)}


def _jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    left_set, right_set = set(left), set(right)
    if not left_set and not right_set:
        return 1.0
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)


def _title_similarity(left: str, right: str) -> float:
    left_text, right_text = _compact_text(left), _compact_text(right)
    if not left_text or not right_text:
        return 0.0
    sequence_ratio = SequenceMatcher(None, left_text, right_text).ratio()
    ngram_ratio = _jaccard(_char_ngrams(left_text), _char_ngrams(right_text))
    return round(max(sequence_ratio, ngram_ratio), 4)


def extract_outline_headings(markdown_text: str) -> List[str]:
    """从 Markdown 中提取一至三级标题，保留层级以识别同一章法。"""
    headings: List[str] = []
    for line in str(markdown_text or "").replace("\r\n", "\n").split("\n"):
        match = re.match(r"^(#{1,3})\s+(.+?)\s*$", line.strip())
        if not match:
            continue
        raw_title = str(match.group(2) or "").strip()
        title = _compact_text(raw_title)
        if title in {_compact_text(item) for item in NON_BODY_OUTLINE_TITLES}:
            continue
        if title:
            headings.append(f"{len(match.group(1))}:{title}")
    return headings


def canonical_outline(headings: Sequence[str]) -> str:
    return "|".join(str(item or "").strip() for item in headings if str(item or "").strip())


def _outline_similarity(left: Sequence[str], right: Sequence[str]) -> float:
    left_outline, right_outline = canonical_outline(left), canonical_outline(right)
    if not left_outline or not right_outline:
        return 0.0
    sequence_ratio = SequenceMatcher(None, left_outline, right_outline).ratio()
    heading_ratio = _jaccard(left, right)
    return round(max(sequence_ratio, heading_ratio), 4)


def _normalize_url(value: Any) -> str:
    raw = str(value or "").strip().lower()
    raw = re.sub(r"^https?://", "", raw)
    raw = raw.rstrip("/")
    return raw.split("#", 1)[0]


def _evidence_fingerprint(source_evidence: Any) -> List[str]:
    if not isinstance(source_evidence, list):
        return []
    return sorted({_normalize_url(item.get("url")) for item in source_evidence if isinstance(item, Mapping) and _normalize_url(item.get("url"))})


def _body_paragraph_fingerprint(body_text: str) -> List[str]:
    """抽取足够长的正文段落指纹，避免仅换题目而复用大段分析。"""
    paragraphs = re.split(r"\n\s*\n", str(body_text or ""))
    fingerprints: List[str] = []
    for paragraph in paragraphs:
        compact = _compact_text(paragraph)
        if len(compact) < 60:
            continue
        fingerprints.append(hashlib.sha256(compact.encode("utf-8")).hexdigest()[:20])
    return sorted(set(fingerprints))


def registry_path() -> Path:
    # 已交付论文登记册含学生与题目信息，必须留在本机私有目录。
    return private_registry_path(REGISTRY_FILENAME)


def load_approved_thesis_registry(path: str | Path | None = None) -> List[Dict[str, Any]]:
    target = Path(path).expanduser().resolve() if path else registry_path()
    if not target.exists():
        return []
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ThesisUniquenessError(f"已批准论文登记册无法读取：{target}") from exc
    records = payload.get("records", []) if isinstance(payload, Mapping) else []
    return [dict(item) for item in records if isinstance(item, Mapping)]


def build_approval_report(
    *,
    metadata: Mapping[str, Any],
    thesis_title: str,
    outline_headings: Sequence[str],
) -> Dict[str, Any]:
    approval = metadata.get("approval", {})
    if not isinstance(approval, Mapping) or not approval:
        raise ThesisUniquenessError("正式论文缺少 approval 确认清单")

    approved_title = str(approval.get("approved_title", "") or "").strip()
    approved_outline = approval.get("approved_outline", [])
    if not isinstance(approved_outline, list):
        raise ThesisUniquenessError("approval.approved_outline 必须是已确认的标题列表")
    approved_outline = [str(item or "").strip() for item in approved_outline if str(item or "").strip()]
    confirmed_at = str(approval.get("confirmed_at", "") or "").strip()
    confirmation_note = str(approval.get("confirmation_note", "") or "").strip()

    current_outline = list(outline_headings or [])
    if not approved_title or _compact_text(approved_title) != _compact_text(thesis_title):
        raise ThesisUniquenessError("确认清单中的题目与当前论文题目不一致，必须重新确认")
    if not confirmed_at or not confirmation_note:
        raise ThesisUniquenessError("确认清单必须记录 confirmed_at 和 confirmation_note")
    if canonical_outline(approved_outline) != canonical_outline(current_outline):
        raise ThesisUniquenessError("确认清单中的大纲与当前正文标题不一致，必须重新确认")

    return {
        "approved": True,
        "approved_title": approved_title,
        "confirmed_at": confirmed_at,
        "confirmation_note": confirmation_note,
        "title_sha256": _hash_text(_compact_text(thesis_title)),
        "outline_sha256": _hash_text(canonical_outline(current_outline)),
        "outline_headings": current_outline,
    }


def audit_batch_uniqueness(
    *,
    thesis_title: str,
    major: str,
    outline_headings: Sequence[str],
    source_evidence: Any,
    registry_records: Sequence[Mapping[str, Any]],
    body_text: str = "",
    student_name: str = "",
    student_id: str = "",
) -> Dict[str, Any]:
    """仅同专业比较已批准论文，遇到高相似度时拒绝 production 构建。"""
    current_evidence = _evidence_fingerprint(source_evidence)
    current_body = _body_paragraph_fingerprint(body_text)
    current_student_name = _compact_text(student_name)
    current_student_id = _compact_text(student_id)
    comparisons: List[Dict[str, Any]] = []
    blockers: List[Dict[str, Any]] = []

    for record in registry_records:
        if _compact_text(record.get("major")) != _compact_text(major):
            continue
        record_student_id = _compact_text(record.get("student_id"))
        record_student_name = _compact_text(record.get("student_name"))
        if current_student_id and record_student_id == current_student_id:
            continue
        # 兼容旧登记册：历史记录没有学号时，仅以同名识别同一学生的重建。
        if not record_student_id and current_student_name and record_student_name == current_student_name:
            continue
        title_similarity = _title_similarity(thesis_title, str(record.get("title", "") or ""))
        outline_similarity = _outline_similarity(outline_headings, record.get("outline_headings", []) or [])
        evidence_overlap = _jaccard(current_evidence, record.get("evidence_urls", []) or [])
        recorded_body = list(record.get("body_paragraph_fingerprints", []) or [])
        # 历史登记册没有正文指纹时不能把两个空集合误判为完全相同。
        body_overlap = _jaccard(current_body, recorded_body) if current_body and recorded_body else 0.0
        comparison = {
            "registry_id": str(record.get("registry_id", "") or ""),
            "student_name": str(record.get("student_name", "") or ""),
            "title": str(record.get("title", "") or ""),
            "title_similarity": title_similarity,
            "outline_similarity": outline_similarity,
            "evidence_overlap": evidence_overlap,
            "body_paragraph_overlap": body_overlap,
        }
        comparisons.append(comparison)
        if title_similarity >= TITLE_BLOCK_THRESHOLD:
            blockers.append({**comparison, "reason": "title_similarity"})
        elif outline_similarity >= OUTLINE_BLOCK_THRESHOLD and evidence_overlap >= EVIDENCE_OVERLAP_BLOCK_THRESHOLD:
            blockers.append({**comparison, "reason": "outline_and_evidence_similarity"})
        elif body_overlap >= BODY_PARAGRAPH_OVERLAP_BLOCK_THRESHOLD:
            blockers.append({**comparison, "reason": "body_paragraph_similarity"})

    comparisons.sort(key=lambda item: max(item["title_similarity"], item["outline_similarity"]), reverse=True)
    return {
        "passed": not blockers,
        "compared_record_count": len(comparisons),
        "thresholds": {
            "title_block": TITLE_BLOCK_THRESHOLD,
            "outline_block": OUTLINE_BLOCK_THRESHOLD,
            "evidence_overlap_block": EVIDENCE_OVERLAP_BLOCK_THRESHOLD,
            "body_paragraph_overlap_block": BODY_PARAGRAPH_OVERLAP_BLOCK_THRESHOLD,
        },
        "top_comparisons": comparisons[:10],
        "blockers": blockers,
    }


def append_approved_thesis_record(
    *,
    thesis_title: str,
    major: str,
    student_name: str,
    student_id: str = "",
    output_path: str | Path,
    approval_report: Mapping[str, Any],
    source_evidence: Any,
    body_text: str = "",
    registry_file: str | Path | None = None,
) -> Dict[str, Any]:
    """仅在 production 成品完全验收后登记，并以原子替换写入。"""
    target = Path(registry_file).expanduser().resolve() if registry_file else registry_path()
    records = load_approved_thesis_registry(target)
    output_text = str(Path(output_path).expanduser().resolve())
    record = {
        "registry_id": _hash_text(output_text)[:16],
        "registered_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "student_name": str(student_name or "").strip(),
        "student_id": str(student_id or "").strip(),
        "major": str(major or "").strip(),
        "title": str(thesis_title or "").strip(),
        "title_sha256": str(approval_report.get("title_sha256", "") or ""),
        "outline_sha256": str(approval_report.get("outline_sha256", "") or ""),
        "outline_headings": list(approval_report.get("outline_headings", []) or []),
        "evidence_urls": _evidence_fingerprint(source_evidence),
        "body_paragraph_fingerprints": _body_paragraph_fingerprint(body_text),
        # 仅保存不可逆的 shingles，不保存任何学生正文，用于后续近似复用审计。
        "body_similarity_signatures": build_paragraph_signatures(body_text),
        "output_path": output_text,
    }
    existing_index = next(
        (index for index, item in enumerate(records) if str(item.get("output_path", "")) == output_text),
        None,
    )
    if existing_index is None:
        records.append(record)
        action = "registered"
    else:
        record["registry_id"] = str(records[existing_index].get("registry_id", "") or record["registry_id"])
        records[existing_index] = record
        action = "updated"
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "records": records}
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, target)
    return {
        "registered": True,
        "updated": action == "updated",
        "registry_path": str(target),
        "record": record,
    }

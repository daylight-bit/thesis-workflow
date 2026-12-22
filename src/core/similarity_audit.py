"""论文内部重复表达审计与改写安全核验。

本模块只衡量项目内可见文本的重复风险，不能替代任何学校查重系统。
"""

from __future__ import annotations

from collections import Counter
import hashlib
import re
from difflib import SequenceMatcher
from typing import Any, Iterable, Mapping


try:  # RapidFuzz 是可选加速依赖；离线净包缺失时仍可安全审计。
    from rapidfuzz.fuzz import ratio as _rapid_ratio
except ImportError:  # pragma: no cover - 由无可选依赖的环境覆盖
    _rapid_ratio = None

try:  # 保存改写差异的摘要，不保存学生正文。
    from diff_match_patch import diff_match_patch
except ImportError:  # pragma: no cover - 由无可选依赖的环境覆盖
    diff_match_patch = None


class SimilarityAuditError(RuntimeError):
    """相似度审计或改写安全验证失败。"""


MIN_AUDITABLE_LENGTH = 60
SHINGLE_SIZE = 5
HIGH_FUZZY_RATIO = 92.0
HIGH_SHINGLE_OVERLAP = 0.58
PROTECTED_PARAGRAPH_PATTERN = re.compile(
    r"^(参考文献|致谢|附录|图\s*\d+|表\s*\d+|\[\d+\])|"
    r"(中华人民共和国.+?(法|条例|办法)|中共中央.*国务院|GB/T\s*\d+)",
)
NUMBER_PATTERN = re.compile(r"(?<![A-Za-z])[0-9]+(?:\.[0-9]+)?(?:[%％]|年|月|日|万元|亿元|亩|人|次|项|条|个|公里|km|KM)?")
CITATION_PATTERN = re.compile(r"[\[［]([0-9]+(?:\s*[,，、-]\s*[0-9]+)*)[\]］]")
POLICY_TERM_PATTERN = re.compile(r"《[^》]{2,80}》|中华人民共和国[^，。；：、\s]{2,80}")


def _compact(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(value or "")).lower()


def _sha(value: str, length: int = 20) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]


def _shingles(text: str) -> set[str]:
    compact = _compact(text)
    if len(compact) < SHINGLE_SIZE:
        return set()
    return {_sha(compact[index:index + SHINGLE_SIZE], 16) for index in range(len(compact) - SHINGLE_SIZE + 1)}


def _jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    left_set, right_set = set(left), set(right)
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)


def _fuzzy_ratio(left: str, right: str) -> float:
    if _rapid_ratio is not None:
        return float(_rapid_ratio(left, right))
    return SequenceMatcher(None, left, right).ratio() * 100


def _is_protected(paragraph: str) -> bool:
    return bool(PROTECTED_PARAGRAPH_PATTERN.search(str(paragraph or "").strip()))


def _split_paragraphs(body_text: str) -> list[str]:
    return [item.strip() for item in re.split(r"\n\s*\n", str(body_text or "")) if item.strip()]


def build_paragraph_signatures(body_text: str) -> list[dict[str, Any]]:
    """生成不保存正文原句的段落指纹，供后续跨学生复用审计。"""
    signatures: list[dict[str, Any]] = []
    for index, paragraph in enumerate(_split_paragraphs(body_text), start=1):
        compact = _compact(paragraph)
        if len(compact) < MIN_AUDITABLE_LENGTH or _is_protected(paragraph):
            continue
        signatures.append({
            "paragraph_index": index,
            "fingerprint": _sha(compact),
            "shingle_hashes": sorted(_shingles(compact)),
            "length": len(compact),
        })
    return signatures


def audit_similarity(
    *,
    body_text: str,
    registry_records: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """检查当前正文内部和历史已交付论文的高风险复用，不输出任何原文。"""
    paragraphs = _split_paragraphs(body_text)
    current: list[dict[str, Any]] = []
    skipped = 0
    for index, paragraph in enumerate(paragraphs, start=1):
        compact = _compact(paragraph)
        if len(compact) < MIN_AUDITABLE_LENGTH or _is_protected(paragraph):
            skipped += 1
            continue
        current.append({
            "paragraph_index": index,
            "compact": compact,
            "fingerprint": _sha(compact),
            "shingles": _shingles(compact),
        })

    matches: list[dict[str, Any]] = []
    for left_index, left in enumerate(current):
        for right in current[left_index + 1:]:
            exact = left["fingerprint"] == right["fingerprint"]
            overlap = _jaccard(left["shingles"], right["shingles"])
            ratio = _fuzzy_ratio(left["compact"], right["compact"])
            if exact or (ratio >= HIGH_FUZZY_RATIO and overlap >= HIGH_SHINGLE_OVERLAP):
                matches.append({
                    "scope": "within_document",
                    "current_paragraph_index": left["paragraph_index"],
                    "matched_paragraph_index": right["paragraph_index"],
                    "exact": exact,
                    "fuzzy_ratio": round(ratio, 2),
                    "shingle_overlap": round(overlap, 4),
                    "risk": "high",
                })

    for record in registry_records:
        history_signatures = list(record.get("body_similarity_signatures", []) or [])
        legacy_fingerprints = set(record.get("body_paragraph_fingerprints", []) or [])
        for item in current:
            exact = item["fingerprint"] in legacy_fingerprints
            for signature in history_signatures:
                if not isinstance(signature, Mapping):
                    continue
                historic_fingerprint = str(signature.get("fingerprint", "") or "")
                historic_shingles = list(signature.get("shingle_hashes", []) or [])
                overlap = _jaccard(item["shingles"], historic_shingles)
                if exact or historic_fingerprint == item["fingerprint"] or overlap >= HIGH_SHINGLE_OVERLAP:
                    matches.append({
                        "scope": "approved_registry",
                        "current_paragraph_index": item["paragraph_index"],
                        "matched_registry_id": str(record.get("registry_id", "") or ""),
                        "matched_student_name": str(record.get("student_name", "") or ""),
                        "matched_title": str(record.get("title", "") or ""),
                        "matched_paragraph_index": int(signature.get("paragraph_index", 0) or 0),
                        "exact": bool(exact or historic_fingerprint == item["fingerprint"]),
                        "fuzzy_ratio": None,
                        "shingle_overlap": round(overlap, 4),
                        "risk": "high",
                    })
                    break

    return {
        "schema_version": 1,
        "scope": "internal_project_similarity_only",
        "notice": "内部重复风险，不等于知网、维普、万方或 AI 检测结果。",
        "engine": "rapidfuzz" if _rapid_ratio is not None else "difflib_fallback",
        "thresholds": {"fuzzy_ratio": HIGH_FUZZY_RATIO, "shingle_overlap": HIGH_SHINGLE_OVERLAP},
        "audited_paragraph_count": len(current),
        "skipped_protected_or_short_count": skipped,
        "high_risk_count": len(matches),
        "requires_rewrite_confirmation": bool(matches),
        "passed": not matches,
        "matches": matches,
    }


def build_rewrite_safety_report(*, original_text: str, revised_text: str) -> dict[str, Any]:
    """比较改写前后必须保持不变的事实、政策名和引用锚点。"""
    original_numbers = Counter(NUMBER_PATTERN.findall(str(original_text or "")))
    revised_numbers = Counter(NUMBER_PATTERN.findall(str(revised_text or "")))
    original_citations = Counter(CITATION_PATTERN.findall(str(original_text or "")))
    revised_citations = Counter(CITATION_PATTERN.findall(str(revised_text or "")))
    original_terms = Counter(POLICY_TERM_PATTERN.findall(str(original_text or "")))
    revised_terms = Counter(POLICY_TERM_PATTERN.findall(str(revised_text or "")))
    failures: list[str] = []
    if original_numbers != revised_numbers:
        failures.append("numeric_facts_changed")
    if original_citations != revised_citations:
        failures.append("citation_anchors_changed")
    if original_terms != revised_terms:
        failures.append("policy_or_law_terms_changed")
    if diff_match_patch is not None:
        changes = diff_match_patch().diff_main(str(original_text or ""), str(revised_text or ""))
        diff_summary = {
            "engine": "diff_match_patch",
            "equal_characters": sum(len(text) for operation, text in changes if operation == 0),
            "inserted_characters": sum(len(text) for operation, text in changes if operation == 1),
            "deleted_characters": sum(len(text) for operation, text in changes if operation == -1),
        }
    else:
        matcher = SequenceMatcher(None, str(original_text or ""), str(revised_text or ""))
        diff_summary = {
            "engine": "difflib_fallback",
            "equal_characters": 0,
            "inserted_characters": 0,
            "deleted_characters": 0,
        }
        equal = inserted = deleted = 0
        for tag, left_start, left_end, right_start, right_end in matcher.get_opcodes():
            if tag == "equal":
                equal += left_end - left_start
            elif tag == "insert":
                inserted += right_end - right_start
            elif tag == "delete":
                deleted += left_end - left_start
            else:
                deleted += left_end - left_start
                inserted += right_end - right_start
        diff_summary.update({"equal_characters": equal, "inserted_characters": inserted, "deleted_characters": deleted})
    return {
        "schema_version": 1,
        "passed": not failures,
        "failures": failures,
        "original_sha256": hashlib.sha256(str(original_text or "").encode("utf-8")).hexdigest(),
        "revised_sha256": hashlib.sha256(str(revised_text or "").encode("utf-8")).hexdigest(),
        "numeric_fact_count": sum(original_numbers.values()),
        "citation_anchor_count": sum(original_citations.values()),
        "protected_policy_term_count": sum(original_terms.values()),
        "diff_summary": diff_summary,
    }


def require_similarity_audit(report: Mapping[str, Any], *, rewrite_confirmed: bool = False) -> None:
    if not report:
        raise SimilarityAuditError("缺少内部相似度审计报告。")
    if bool(report.get("requires_rewrite_confirmation", False)) and not rewrite_confirmed:
        raise SimilarityAuditError("内部重复风险未完成确认改写，不能发布正式稿。")

"""参考文献来源去重的轻量规则。"""

from __future__ import annotations

import html
import re
from collections import Counter
from typing import Any, Dict, Iterable, Mapping, Sequence


def _compact(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", "", text)


def canonical_policy_document_title(title: str) -> str:
    """归并同一法律或政策被按条款拆分的来源卡标题。"""
    raw = str(title or "").strip()
    if not raw:
        return ""
    document_match = re.search(
        r"(中华人民共和国[^：:]*?(?:法|条例|办法|规定|意见|通知|规划|方案|决定))",
        raw,
    )
    base = document_match.group(1) if document_match else re.split(r"[：:]", raw, maxsplit=1)[0]
    normalized = _compact(base)
    document_markers = ("法", "条例", "办法", "规定", "意见", "通知", "规划", "方案", "决定")
    return normalized if normalized and any(marker in normalized for marker in document_markers) else ""


def find_split_policy_documents(records: Iterable[Mapping[str, Any]]) -> Dict[str, list[int]]:
    """返回被映射到多个参考文献编号的同一法律或政策文件。"""
    references: Dict[str, set[int]] = {}
    for record in records:
        title = canonical_policy_document_title(str(record.get("title", "") or ""))
        numbers = record.get("reference_numbers", [])
        if isinstance(numbers, int):
            numbers = [numbers]
        if not title or not isinstance(numbers, list):
            continue
        references.setdefault(title, set()).update(
            int(number) for number in numbers if str(number).strip().isdigit()
        )
    return {title: sorted(numbers) for title, numbers in references.items() if len(numbers) > 1}


def _reference_year(reference_line: str) -> str:
    """从 GB/T 7714 条目中提取出版年，取不到时保留为空。"""
    match = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", str(reference_line or ""))
    return match.group(1) if match else ""


def _source_issuer(record: Mapping[str, Any]) -> str:
    """优先采用来源卡显式发布主体，兼容历史来源卡的标题回退识别。"""
    explicit = _compact(record.get("issuer", ""))
    if explicit:
        return explicit
    title = str(record.get("title", "") or "").strip()
    for marker in ("关于", "印发", "公布", "破解", "深耕", "乡村全面振兴规划", "中华人民共和国"):
        if marker in title:
            candidate = _compact(title.split(marker, 1)[0])
            if candidate:
                return candidate
    return _compact(title) or "未标明发布主体"


def _source_kind(record: Mapping[str, Any], reference_line: str) -> str:
    """识别来源类型，专门限制“建议答复”堆叠而不把不同政策文件混为一类。"""
    explicit = _compact(record.get("source_kind", ""))
    if explicit:
        return explicit
    title = str(record.get("title", "") or "")
    reference = str(reference_line or "")
    if "[J]" in reference:
        return "学术期刊"
    if "答复" in title or "建议" in title and "回复" in title:
        return "建议答复"
    if "新闻" in title or "日报" in title or "报道" in title:
        return "新闻报道"
    if "规划" in title:
        return "规划"
    if re.search(r"(?:法|条例)$", title) or "保障法" in title:
        return "法律"
    if "办法" in title or "通知" in title or "意见" in title or "方案" in title:
        return "政策文件"
    return "其他公开资料"


def audit_reference_diversity(
    records: Iterable[Mapping[str, Any]],
    *,
    reference_lines: Sequence[str] = (),
    policy: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """审计正式论文参考文献的来源结构，阻断“同机关答复凑数”式清单。

    真实性校验只能证明网页存在，不能证明参考文献像一份正常论文。该审计
    单独约束发布主体、建议答复占比、出版年份集中度和学术研究条目数量。
    """
    settings = dict(policy or {})
    references_by_number = {
        index: str(line or "")
        for index, line in enumerate(reference_lines or (), start=1)
    }
    entries: list[Dict[str, str]] = []
    for raw_record in records or ():
        if not isinstance(raw_record, Mapping):
            continue
        numbers = raw_record.get("reference_numbers", [])
        if isinstance(numbers, int):
            numbers = [numbers]
        if not isinstance(numbers, list):
            continue
        for raw_number in numbers:
            if not str(raw_number).strip().isdigit():
                continue
            number = int(raw_number)
            reference_line = references_by_number.get(number, "")
            year = str(raw_record.get("published_year", "") or "").strip() or _reference_year(reference_line)
            entries.append(
                {
                    "number": str(number),
                    "issuer": _source_issuer(raw_record),
                    "source_kind": _source_kind(raw_record, reference_line),
                    "publication_year": year,
                }
            )

    issuer_counts = Counter(item["issuer"] for item in entries if item["issuer"])
    kind_counts = Counter(item["source_kind"] for item in entries if item["source_kind"])
    year_counts = Counter(item["publication_year"] for item in entries if item["publication_year"])
    academic_count = int(kind_counts.get("学术期刊", 0))

    max_same_issuer = int(settings.get("max_same_issuer_references", 0) or 0)
    max_suggestion_replies = int(settings.get("max_representative_reply_references", 0) or 0)
    max_same_year = int(settings.get("max_same_publication_year_references", 0) or 0)
    min_distinct_issuers = int(settings.get("min_distinct_issuers", 0) or 0)
    min_academic = int(settings.get("min_academic_reference_count", 0) or 0)

    failures: list[str] = []
    if min_distinct_issuers and len(issuer_counts) < min_distinct_issuers:
        failures.append(f"发布主体不足 {min_distinct_issuers} 类，当前 {len(issuer_counts)} 类")
    if max_same_issuer:
        concentrated = {issuer: count for issuer, count in issuer_counts.items() if count > max_same_issuer}
        if concentrated:
            detail = "、".join(f"{issuer}:{count}" for issuer, count in sorted(concentrated.items()))
            failures.append(f"同一发布主体参考文献过度集中（上限 {max_same_issuer} 条）：{detail}")
    if max_suggestion_replies and kind_counts.get("建议答复", 0) > max_suggestion_replies:
        failures.append(
            f"“建议答复”类参考文献过多（上限 {max_suggestion_replies} 条，当前 {kind_counts['建议答复']} 条）"
        )
    if max_same_year:
        concentrated_years = {year: count for year, count in year_counts.items() if count > max_same_year}
        if concentrated_years:
            detail = "、".join(f"{year}年:{count}" for year, count in sorted(concentrated_years.items()))
            failures.append(f"同一出版年份参考文献过度集中（上限 {max_same_year} 条）：{detail}")
    if min_academic and academic_count < min_academic:
        failures.append(f"学术期刊参考文献不足，要求至少 {min_academic} 条，当前 {academic_count} 条")

    return {
        "passed": not failures,
        "policy": settings,
        "reference_count": len(entries),
        "distinct_issuer_count": len(issuer_counts),
        "issuer_counts": dict(sorted(issuer_counts.items())),
        "source_kind_counts": dict(sorted(kind_counts.items())),
        "publication_year_counts": dict(sorted(year_counts.items())),
        "academic_reference_count": academic_count,
        "failures": failures,
    }

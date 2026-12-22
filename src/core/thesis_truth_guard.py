"""正式论文的真实研究对象与占位内容拦截器。"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Mapping


class ThesisTruthGuardError(RuntimeError):
    """论文出现虚构、占位或不可核验研究对象时抛出。"""


PLACEHOLDER_PATTERNS = (
    r"[甲乙丙丁戊己庚辛壬癸][市县区乡镇村]",
    r"某(?:市|县|区|乡|镇|村|单位|企业|学校|社区|医院|部门|政府|平台|地区|地方|机构)",
    r"(?:案例|样本|地区|县域|城市)[A-ZＡ-Ｚ]",
    r"(?:虚构|模拟)(?:数据|案例|对象|情境)?",
    r"(?:测试稿|试运行稿|演示稿|示例数据|待确认|待核实|暂定)",
)


def _contains_placeholder(text: str) -> list[str]:
    matches: list[str] = []
    for pattern in PLACEHOLDER_PATTERNS:
        found = re.findall(pattern, str(text or ""))
        matches.extend(str(item) for item in found if str(item).strip())
    return sorted(set(matches))


def _normalized_urls(values: Any) -> set[str]:
    if not isinstance(values, list):
        return set()
    result: set[str] = set()
    for item in values:
        value = str(item or "").strip().lower()
        if value.startswith(("https://", "http://")):
            result.add(value.rstrip("/"))
    return result


def validate_real_research_scope(
    *,
    thesis_title: str,
    abstract_text: str,
    body_text: str,
    research_scope: Any,
    source_evidence: Any,
    scope_mode: str = "case",
) -> Dict[str, Any]:
    """校验生产论文是否以真实、具体且可追溯的对象为研究范围。

    ``case`` 用于行政管理、护理和工程案例；``legal_norm`` 用于法学规范
    争点；``literary_text`` 用于作家、作品和文学现象研究。后两类不机械
    要求县区地点，但仍要求研究对象和公开来源卡能够相互印证。
    """
    visible_content = "\n".join([str(thesis_title or ""), str(abstract_text or ""), str(body_text or "")])
    placeholders = _contains_placeholder(visible_content)
    if placeholders:
        raise ThesisTruthGuardError("正式论文禁止使用虚构或占位研究对象：" + "、".join(placeholders))

    if not isinstance(research_scope, Mapping):
        raise ThesisTruthGuardError("正式论文缺少 research_scope（真实研究对象、地点、时间范围和公开来源）")

    normalized_mode = str(scope_mode or "case").strip().lower()
    if normalized_mode in {"legal_norm", "literary_text"}:
        subject = str(
            research_scope.get("research_subject")
            or research_scope.get("entity_name")
            or ""
        ).strip()
        timeframe = str(research_scope.get("timeframe", "") or "").strip()
        scope_urls = _normalized_urls(research_scope.get("scope_source_urls", []))
        primary_texts = [
            str(item or "").strip()
            for item in (research_scope.get("primary_texts", []) or [])
            if str(item or "").strip()
        ]
        author = str(research_scope.get("author", "") or "").strip()
        jurisdiction = str(research_scope.get("jurisdiction", "") or "").strip()

        invalid_scope_tokens = _contains_placeholder("\n".join([subject, author, jurisdiction, *primary_texts]))
        if invalid_scope_tokens:
            raise ThesisTruthGuardError("research_scope 含虚构或占位对象：" + "、".join(invalid_scope_tokens))
        if len(subject) < 3:
            raise ThesisTruthGuardError("research_scope 必须提供具体 research_subject")
        if normalized_mode == "legal_norm":
            if not jurisdiction:
                raise ThesisTruthGuardError("法学论文 research_scope 必须提供 jurisdiction（法域）")
            if not re.fullmatch(r"20\d{2}(?:[-—至]20\d{2})?", timeframe):
                raise ThesisTruthGuardError("法学论文 research_scope.timeframe 必须为现行法核验年份或年份区间")
            anchors = [subject]
        else:
            anchors = [author, *primary_texts, subject]
            anchors = [item for item in anchors if len(item) >= 2]
            if not author and not primary_texts:
                raise ThesisTruthGuardError("文学论文 research_scope 必须提供 author 或 primary_texts")

        if not any(anchor in str(thesis_title or "") for anchor in anchors):
            raise ThesisTruthGuardError("论文题目必须明确写出 research_scope 中的法律争点、作家或作品")
        if not any(anchor in str(body_text or "") for anchor in anchors):
            raise ThesisTruthGuardError("论文正文必须实际分析 research_scope 中的法律争点、作家或作品")
        if len(scope_urls) < 2:
            raise ThesisTruthGuardError("research_scope 至少需要 2 条研究对象的公开来源 URL")

        records = source_evidence if isinstance(source_evidence, list) else []
        evidence_urls: set[str] = set()
        for record in records:
            if not isinstance(record, Mapping):
                continue
            url = str(record.get("url", "") or "").strip().lower().rstrip("/")
            source_text = " ".join(
                [
                    str(record.get("title", "") or ""),
                    str(record.get("claim", "") or ""),
                    str(record.get("body_anchor", "") or ""),
                    str(record.get("source_excerpt", "") or ""),
                ]
            )
            if url in scope_urls and any(anchor in source_text for anchor in anchors):
                evidence_urls.add(url)
        missing_evidence_urls = sorted(scope_urls - evidence_urls)
        if missing_evidence_urls:
            raise ThesisTruthGuardError(
                "研究对象的公开来源卡必须明确提及法律争点、作家或作品，缺少："
                + "；".join(missing_evidence_urls)
            )
        return {
            "passed": True,
            "scope_mode": normalized_mode,
            "research_subject": subject,
            "author": author,
            "primary_texts": primary_texts,
            "jurisdiction": jurisdiction,
            "timeframe": timeframe,
            "scope_source_url_count": len(scope_urls),
            "matched_scope_source_url_count": len(evidence_urls),
        }

    if normalized_mode != "case":
        raise ThesisTruthGuardError(f"未知 research_scope 模式：{scope_mode}")

    entity_name = str(research_scope.get("entity_name", "") or "").strip()
    entity_type = str(research_scope.get("entity_type", "") or "").strip()
    location = str(research_scope.get("location", "") or "").strip()
    timeframe = str(research_scope.get("timeframe", "") or "").strip()
    scope_urls = _normalized_urls(research_scope.get("scope_source_urls", []))

    invalid_scope_tokens = _contains_placeholder("\n".join([entity_name, entity_type, location]))
    if invalid_scope_tokens:
        raise ThesisTruthGuardError("research_scope 含虚构或占位对象：" + "、".join(invalid_scope_tokens))
    if len(entity_name) < 3 or not entity_type or len(location) < 2:
        raise ThesisTruthGuardError("research_scope 必须提供具体 entity_name、entity_type 和 location")
    if not re.fullmatch(r"20\d{2}(?:[-—至]20\d{2})?", timeframe):
        raise ThesisTruthGuardError("research_scope.timeframe 必须为明确年份或年份区间，例如 2024 或 2022-2025")
    if entity_name not in str(thesis_title or ""):
        raise ThesisTruthGuardError("论文题目必须明确写出真实研究对象 entity_name")
    if entity_name not in str(body_text or ""):
        raise ThesisTruthGuardError("论文正文必须实际分析真实研究对象 entity_name")
    if len(scope_urls) < 2:
        raise ThesisTruthGuardError("research_scope 至少需要 2 条该对象的公开来源 URL")

    records = source_evidence if isinstance(source_evidence, list) else []
    evidence_urls: set[str] = set()
    for record in records:
        if not isinstance(record, Mapping):
            continue
        url = str(record.get("url", "") or "").strip().lower().rstrip("/")
        source_text = " ".join(
            [
                str(record.get("title", "") or ""),
                str(record.get("claim", "") or ""),
                str(record.get("body_anchor", "") or ""),
            ]
        )
        if url in scope_urls and entity_name in source_text:
            evidence_urls.add(url)
    missing_evidence_urls = sorted(scope_urls - evidence_urls)
    if missing_evidence_urls:
        raise ThesisTruthGuardError(
            "真实研究对象的公开来源卡必须明确提及 entity_name，缺少：" + "；".join(missing_evidence_urls)
        )

    return {
        "passed": True,
        "scope_mode": "case",
        "entity_name": entity_name,
        "entity_type": entity_type,
        "location": location,
        "timeframe": timeframe,
        "scope_source_url_count": len(scope_urls),
        "matched_scope_source_url_count": len(evidence_urls),
    }

"""正式论文中数值事实与来源卡的逐项审计。"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping


class ThesisFactAuditError(RuntimeError):
    """正文中的数值事实无法由来源卡支撑。"""


NUMERIC_FACT_PATTERN = re.compile(
    r"(?:20\d{2}年|\d+(?:\.\d+)?(?:%|％|万(?:元|人|户|件|次|家|亩)|亿(?:元|人)?|"
    r"(?:元|人|户|件|次|家|项|条|名|个|公里|平方公里|亩|天|小时|月)))"
)


def _normalize(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def _body_paragraphs(body_text: str) -> List[str]:
    # 图表标记内的数据由 visual_content_policy 按来源卡逐项核验；这里先移除
    # JSON，避免把构建指令误当成正文句子后产生无法匹配的数值事实。
    cleaned_body = re.sub(
        r"<!--(?:FIGURE|TABLE)_REQ:.*?-->",
        "",
        str(body_text or ""),
        flags=re.DOTALL,
    )
    blocks = re.split(r"\n\s*\n", cleaned_body)
    result: List[str] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if not re.match(r"^#{1,6}\s+", line.strip())]
        text = "".join(lines).strip()
        if text:
            result.append(text)
    return result


def extract_numeric_facts(body_text: str) -> List[Dict[str, Any]]:
    """提取包含可核查数值的正文句子及其数值 token。"""
    facts: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for paragraph in _body_paragraphs(body_text):
        for sentence in re.split(r"(?<=[。！？；])", paragraph):
            clean_sentence = re.sub(r"\[\d+(?:[-,，]\d+)*\]", "", sentence).strip()
            tokens = NUMERIC_FACT_PATTERN.findall(clean_sentence)
            key = _normalize(clean_sentence)
            if tokens and key and key not in seen:
                seen.add(key)
                facts.append({"sentence": clean_sentence, "tokens": tokens})
    return facts


def audit_numeric_facts(*, body_text: str, source_evidence: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    """确保每个数值事实同时命中正文锚点和来源原文摘录。"""
    facts = extract_numeric_facts(body_text)
    evidence = [dict(item) for item in source_evidence if isinstance(item, Mapping)]
    unsupported: List[Dict[str, Any]] = []
    matched: List[Dict[str, Any]] = []

    for fact in facts:
        normalized_sentence = _normalize(fact["sentence"])
        tokens = [str(item) for item in fact["tokens"]]
        matched_reference_numbers: List[int] = []
        for record in evidence:
            # 来源卡正文锚点按规范包含引用编号，而数值事实句在审计时会去掉编号；
            # 两侧统一移除引用标记后再比对，避免同一正文因“[15]”导致误报。
            anchor = _normalize(record.get("body_anchor", ""))
            anchor = re.sub(r"\[\d+(?:[-,，]\d+)*\]", "", anchor)
            quote = _normalize(record.get("source_quote", ""))
            anchor_matches = bool(anchor and (anchor in normalized_sentence or normalized_sentence in anchor))
            tokens_match = all(_normalize(token) in quote for token in tokens)
            if anchor_matches and tokens_match:
                matched_reference_numbers.extend(
                    int(item) for item in record.get("reference_numbers", []) if str(item).isdigit()
                )
        if not matched_reference_numbers:
            unsupported.append({"sentence": fact["sentence"], "tokens": tokens})
        else:
            matched.append(
                {
                    "sentence": fact["sentence"],
                    "tokens": tokens,
                    "reference_numbers": sorted(set(matched_reference_numbers)),
                }
            )

    if unsupported:
        examples = "；".join(item["sentence"][:80] for item in unsupported[:3])
        raise ThesisFactAuditError("以下数值事实缺少可核验来源原文摘录：" + examples)
    return {
        "passed": True,
        "numeric_fact_count": len(facts),
        "matched_facts": matched,
        "unsupported_facts": [],
    }

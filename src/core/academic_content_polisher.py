"""论文正文润色与重复风险调整。

这个模块只做合规学术润色：保留原文事实和专业术语，压缩重复句式、
弱化模板导语、拆分过密段落，并生成可审计的调整指标。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Set, Tuple
import re


STRUCTURAL_LINE_PATTERNS = [
    r"^\s*#{1,6}\s+",
    r"^\s*<!--(?:TABLE|FIGURE)_REQ:.*-->\s*$",
    r"^\s*\[\[(?:FIGURE|TABLE)_\d+\]\]\s*$",
    r"^\s*(?:\[\d+\]|\d+[.、])\s*.+",
    r"^\s*\|.*\|\s*$",
]

TRANSITION_REPLACEMENTS = {
    "首先": "从工程背景看",
    "其次": "进一步看",
    "再次": "从运行管理角度看",
    "最后": "结合上述分析",
    "综上所述": "由此可见",
}

TEMPLATE_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"围绕(?P<topic>[^，。；]{4,80})这一主题，"
            r"(?:本文|本章|本节).{0,160}?(?:分析路径|全文结构)[。；]?"
        ),
        "{topic}需要回到具体对象、运行条件和问题场景中展开，避免停留在一般性的写作安排说明。",
    ),
    (
        re.compile(r"为便于后文分析，?(?:本文|本章|本节)?.{0,80}?(?:分析框架|理论基础)[。；]?"),
        "相关概念和分析框架应服务于后续问题判断，重点说明其在研究对象中的具体作用。",
    ),
    (
        re.compile(r"(?:本文|本章|本节)按照[^。；]{4,120}?(?:逻辑|思路)(?:推进|展开)[。；]?"),
        "研究论述应直接进入对象、问题和依据，减少对写作流程本身的说明。",
    ),
]

EMPTY_CLAIM_REPLACEMENTS = {
    "具有重要意义": "能够为具体问题判断提供依据",
    "具有现实意义": "能够回应实际运行和管理中的具体需求",
    "具有理论意义": "能够补充相关问题的分析视角",
    "具有实践意义": "能够为后续实施和优化提供参考",
    "提供参考": "提供可操作的判断依据",
    "提供借鉴": "提供可比较的经验依据",
    "有助于提升": "能够改善",
}


@dataclass
class PolishResult:
    """正文润色结果。"""

    text: str
    metrics: Dict[str, Any] = field(default_factory=dict)
    changes: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "metrics": dict(self.metrics or {}),
            "changes": [dict(item or {}) for item in self.changes],
        }


def _is_structural_line(text: str) -> bool:
    value = str(text or "").strip()
    return any(re.match(pattern, value) for pattern in STRUCTURAL_LINE_PATTERNS)


def _normalize_sentence(text: str) -> str:
    return re.sub(r"[，,。；;：:\s\"“”'‘’（）()、]+", "", str(text or "")).strip()


def _split_sentences(text: str) -> List[str]:
    sentences = [item.strip() for item in re.split(r"(?<=[。！？；!?;])", str(text or "")) if item.strip()]
    if sentences:
        return sentences
    value = str(text or "").strip()
    return [value] if value else []


def _split_blocks(text: str) -> List[str]:
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    return [block.strip() for block in re.split(r"\n\s*\n", raw) if block.strip()]


def _sentence_similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, _normalize_sentence(left), _normalize_sentence(right)).ratio()


def _remove_duplicate_sentences(sentences: List[str], protected_terms: Set[str]) -> Tuple[List[str], int]:
    kept: List[str] = []
    removed = 0
    for sentence in sentences:
        key = _normalize_sentence(sentence)
        if len(key) < 14:
            kept.append(sentence)
            continue
        duplicate = False
        for previous in kept:
            if any(term and term in sentence and term in previous for term in protected_terms):
                threshold = 0.94
            else:
                threshold = 0.88
            if _sentence_similarity(sentence, previous) >= threshold:
                duplicate = True
                break
        if duplicate:
            removed += 1
            continue
        kept.append(sentence)
    return kept, removed


def _rewrite_template_sentences(text: str) -> Tuple[str, int]:
    result = str(text or "")
    count = 0
    for pattern, replacement in TEMPLATE_PATTERNS:
        def _replace(match: re.Match[str]) -> str:
            nonlocal count
            count += 1
            topic = str(match.groupdict().get("topic") or "研究内容").strip()
            return replacement.format(topic=topic)

        result = pattern.sub(_replace, result)
    return result, count


def _rewrite_transitions(text: str) -> Tuple[str, int]:
    result = str(text or "")
    count = 0
    for source, target in TRANSITION_REPLACEMENTS.items():
        pattern = re.compile(rf"{re.escape(source)}[，,：:]?")

        def _replace(match: re.Match[str]) -> str:
            nonlocal count
            count += 1
            punctuation = "，" if match.group(0).endswith(("，", ",")) else ""
            return target + punctuation

        result = pattern.sub(_replace, result)
    return result, count


def _rewrite_empty_claims(text: str) -> Tuple[str, int]:
    result = str(text or "")
    count = 0
    for source, target in EMPTY_CLAIM_REPLACEMENTS.items():
        occurrences = result.count(source)
        if occurrences:
            count += occurrences
            result = result.replace(source, target)
    return result, count


def _split_overlong_block(sentences: List[str], limit: int = 220) -> Tuple[str, int]:
    paragraphs: List[str] = []
    current: List[str] = []
    split_count = 0
    for sentence in sentences:
        candidate = "".join(current + [sentence])
        if current and len(re.sub(r"\s+", "", candidate)) > limit:
            paragraphs.append("".join(current).strip())
            current = [sentence]
            split_count += 1
        else:
            current.append(sentence)
    if current:
        paragraphs.append("".join(current).strip())
    return "\n\n".join(item for item in paragraphs if item), split_count


def _risk_score(text: str) -> float:
    compact = re.sub(r"\s+", "", str(text or ""))
    sentences = [_normalize_sentence(item) for item in _split_sentences(text) if len(_normalize_sentence(item)) >= 14]
    if not compact and not sentences:
        return 0.0
    transition_hits = sum(compact.count(item) for item in TRANSITION_REPLACEMENTS)
    template_hits = sum(1 for pattern, _ in TEMPLATE_PATTERNS if pattern.search(text))
    empty_hits = sum(compact.count(item) for item in EMPTY_CLAIM_REPLACEMENTS)
    duplicate_pairs = 0
    for index, sentence in enumerate(sentences):
        for other in sentences[index + 1:]:
            if SequenceMatcher(None, sentence, other).ratio() >= 0.88:
                duplicate_pairs += 1
    repeated_ngrams = 0
    ngram_counts: Dict[str, int] = {}
    for size in (6, 8):
        for index in range(0, max(0, len(compact) - size + 1)):
            ngram = compact[index:index + size]
            if len(set(ngram)) <= 2:
                continue
            ngram_counts[ngram] = ngram_counts.get(ngram, 0) + 1
    repeated_ngrams = sum(count - 1 for count in ngram_counts.values() if count >= 3)
    raw_score = transition_hits * 1.2 + template_hits * 3.0 + empty_hits * 1.5 + duplicate_pairs * 3.0 + repeated_ngrams * 0.2
    return round(raw_score, 3)


def polish_thesis_content(
    text: str,
    *,
    protected_terms: Iterable[str] | None = None,
    paragraph_limit: int = 220,
) -> PolishResult:
    """润色论文正文并降低内部重复风险。

    该函数不会新增事实，不会改写标题、引用条目、图表占位和 Markdown 表格。
    """
    protected_set = {str(item or "").strip() for item in (protected_terms or []) if str(item or "").strip()}
    original = str(text or "")
    blocks = _split_blocks(original)
    if not blocks:
        return PolishResult(text="", metrics={"similarity_risk_before": 0.0, "similarity_risk_after": 0.0}, changes=[])

    metrics: Dict[str, Any] = {
        "block_count": len(blocks),
        "template_rewrite_count": 0,
        "transition_rewrite_count": 0,
        "empty_claim_rewrite_count": 0,
        "duplicate_sentence_removed_count": 0,
        "overlong_split_count": 0,
        "similarity_risk_before": _risk_score(original),
    }
    changes: List[Dict[str, Any]] = []
    rewritten_blocks: List[str] = []

    for block_index, block in enumerate(blocks):
        if all(_is_structural_line(line) for line in block.splitlines() if line.strip()):
            rewritten_blocks.append(block)
            continue

        rewritten, template_count = _rewrite_template_sentences(block)
        rewritten, transition_count = _rewrite_transitions(rewritten)
        rewritten, empty_claim_count = _rewrite_empty_claims(rewritten)
        sentences = _split_sentences(rewritten)
        sentences, duplicate_count = _remove_duplicate_sentences(sentences, protected_set)
        rewritten, split_count = _split_overlong_block(sentences, limit=paragraph_limit)
        rewritten = re.sub(r"\n{3,}", "\n\n", rewritten).strip()

        metrics["template_rewrite_count"] += template_count
        metrics["transition_rewrite_count"] += transition_count
        metrics["empty_claim_rewrite_count"] += empty_claim_count
        metrics["duplicate_sentence_removed_count"] += duplicate_count
        metrics["overlong_split_count"] += split_count
        if rewritten != block:
            changes.append(
                {
                    "block_index": block_index,
                    "before_chars": len(block),
                    "after_chars": len(rewritten),
                    "template_rewrites": template_count,
                    "transition_rewrites": transition_count,
                    "empty_claim_rewrites": empty_claim_count,
                    "duplicate_sentences_removed": duplicate_count,
                    "overlong_splits": split_count,
                }
            )
        rewritten_blocks.append(rewritten or block)

    final_text = "\n\n".join(item for item in rewritten_blocks if item).strip()
    metrics["similarity_risk_after"] = _risk_score(final_text)
    metrics["changed_block_count"] = len(changes)
    metrics["changed"] = final_text != original.strip()
    return PolishResult(text=final_text, metrics=metrics, changes=changes)

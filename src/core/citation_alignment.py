"""正文引用与参考文献条目的对照报告。"""

from __future__ import annotations

import re
import hashlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from docx import Document
from docx.text.paragraph import Paragraph

from .reference_compiler import parse_formatted_reference_line


_CITATION_PATTERN = re.compile(r"\[(\d+)(?:-\d+)?\]")
_SENTENCE_PATTERN = re.compile(r"[^。！？；;!?]*[。！？；;!?]?")
_REFERENCE_HEADING_PATTERN = re.compile(r"^参\s*考\s*文\s*献$")
_STOPWORDS = {
    "研究",
    "分析",
    "问题",
    "对策",
    "建议",
    "实践",
    "现状",
    "机制",
    "体系",
    "相关",
    "主要",
    "当前",
    "进行",
    "方面",
    "本文",
}


def _compact_text(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip()


def _looks_like_reference_heading(text: str) -> bool:
    return bool(_REFERENCE_HEADING_PATTERN.match(_compact_text(text)))


def _run_has_citation(run_text: str) -> bool:
    return bool(_CITATION_PATTERN.search(str(run_text or "")))


def _citation_superscript_map(paragraph: Paragraph) -> Dict[int, bool]:
    result: Dict[int, bool] = {}
    for run in paragraph.runs:
        run_text = str(run.text or "")
        if not _run_has_citation(run_text):
            continue
        for match in _CITATION_PATTERN.finditer(run_text):
            number = int(match.group(1))
            result[number] = run.font.superscript is True
    return result


def _extract_references(paragraphs: List[Paragraph]) -> tuple[int, Dict[int, str]]:
    reference_heading_index = next(
        (
            index
            for index, paragraph in enumerate(paragraphs)
            if _looks_like_reference_heading(str(paragraph.text or "").strip())
        ),
        -1,
    )
    if reference_heading_index < 0:
        return -1, {}

    references: Dict[int, str] = {}
    current_number: Optional[int] = None
    for paragraph in paragraphs[reference_heading_index + 1 :]:
        text = re.sub(r"\s+", " ", str(paragraph.text or "")).strip()
        if not text:
            continue
        match = re.match(r"^\[(\d+)\]\s*(.*)$", text)
        if match:
            current_number = int(match.group(1))
            references[current_number] = text
            continue
        if current_number is not None:
            references[current_number] = f"{references[current_number]} {text}".strip()
    return reference_heading_index, references


def _keywords(value: str) -> List[str]:
    tokens: List[str] = []
    text = _compact_text(value)
    for raw in re.findall(r"[\u4e00-\u9fff]{2,8}", text):
        if raw in _STOPWORDS:
            continue
        for size in (4, 3, 2):
            if len(raw) < size:
                continue
            for index in range(0, len(raw) - size + 1):
                token = raw[index : index + size]
                if token in _STOPWORDS:
                    continue
                if token not in tokens:
                    tokens.append(token)
        if len(tokens) >= 24:
            break
    return tokens


def _support_signal(sentence: str, reference_text: str) -> Dict[str, Any]:
    parsed = parse_formatted_reference_line(reference_text)
    reference_basis = " ".join(
        str(parsed.get(key, "") or "")
        for key in ("title", "journal", "source", "formatted")
    )
    sentence_keywords = _keywords(sentence)
    reference_keywords = _keywords(reference_basis)
    overlap = [item for item in sentence_keywords if item in reference_keywords]
    return {
        "sentence_keywords": sentence_keywords[:12],
        "reference_keywords": reference_keywords[:12],
        "overlap_keywords": overlap[:12],
        "support_risk": "needs_human_review" if not overlap else "low",
    }


def _iter_citation_sentences(paragraph_text: str) -> Iterable[str]:
    for sentence in _SENTENCE_PATTERN.findall(str(paragraph_text or "")):
        stripped = sentence.strip()
        if stripped and _CITATION_PATTERN.search(stripped):
            yield stripped


def build_citation_alignment_report(
    docx_path: str | Path,
    *,
    required_numbers: Optional[Iterable[int]] = None,
    writing_spec_docx: str | Path = "",
) -> Dict[str, Any]:
    """生成正文引用与参考文献条目的结构化对照报告。

    该报告主要服务导师意见复核：格式问题可自动判定，语义支撑只给风险提示，
    不把启发式语义风险直接等同于硬失败。
    """

    path = Path(docx_path).expanduser().resolve()
    document = Document(str(path))
    paragraphs = list(document.paragraphs)
    reference_heading_index, reference_map = _extract_references(paragraphs)
    required = [int(item) for item in (required_numbers or []) if str(item).strip()]
    items: List[Dict[str, Any]] = []
    first_order: List[int] = []
    missing_reference_numbers: List[int] = []
    bad_superscript_numbers: List[int] = []

    body_range = paragraphs[: reference_heading_index if reference_heading_index >= 0 else len(paragraphs)]
    for paragraph_index, paragraph in enumerate(body_range):
        paragraph_text = str(paragraph.text or "").strip()
        if not paragraph_text:
            continue
        superscript_map = _citation_superscript_map(paragraph)
        for sentence in _iter_citation_sentences(paragraph_text):
            numbers = [int(match.group(1)) for match in _CITATION_PATTERN.finditer(sentence)]
            for number in numbers:
                if number not in first_order:
                    first_order.append(number)
                reference_text = reference_map.get(number, "")
                if not reference_text and number not in missing_reference_numbers:
                    missing_reference_numbers.append(number)
                superscript_ok = bool(superscript_map.get(number, False))
                if not superscript_ok and number not in bad_superscript_numbers:
                    bad_superscript_numbers.append(number)
                signal = _support_signal(sentence, reference_text) if reference_text else {
                    "sentence_keywords": _keywords(sentence)[:12],
                    "reference_keywords": [],
                    "overlap_keywords": [],
                    "support_risk": "missing_reference",
                }
                items.append(
                    {
                        "paragraph_index": paragraph_index,
                        "citation_number": number,
                        "sentence": sentence,
                        "reference_text": reference_text,
                        "first_appearance_rank": first_order.index(number) + 1,
                        "superscript_ok": superscript_ok,
                        **signal,
                    }
                )

    reference_numbers = sorted(reference_map)
    missing_required_numbers = [number for number in required if number not in first_order]
    order_matches_reference_list = first_order == sorted(first_order)
    all_references_cited = reference_numbers == sorted(set(first_order))
    semantic_review_required_count = sum(
        1 for item in items if item.get("support_risk") in {"needs_human_review", "missing_reference"}
    )
    structural_failures = []
    if missing_reference_numbers:
        structural_failures.append("missing_reference_entries")
    if bad_superscript_numbers:
        structural_failures.append("citation_not_superscript")
    if not order_matches_reference_list:
        structural_failures.append("citation_order_mismatch")
    if missing_required_numbers:
        structural_failures.append("missing_required_citations")

    writing_spec_path = Path(str(writing_spec_docx or "")).expanduser() if str(writing_spec_docx or "").strip() else None
    return {
        "available": True,
        "passed": not structural_failures,
        "docx_path": str(path),
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "writing_spec_docx": str(writing_spec_path.resolve()) if writing_spec_path else "",
        "writing_spec_available": bool(writing_spec_path and writing_spec_path.exists()),
        "reference_heading_found": reference_heading_index >= 0,
        "citation_count": len(items),
        "citation_first_appearance_order": first_order,
        "reference_numbers": reference_numbers,
        "required_numbers": required,
        "missing_required_numbers": missing_required_numbers,
        "missing_reference_numbers": missing_reference_numbers,
        "bad_superscript_numbers": bad_superscript_numbers,
        "order_matches_reference_list": order_matches_reference_list,
        "all_references_cited": all_references_cited,
        "semantic_review_required_count": semantic_review_required_count,
        "structural_failures": structural_failures,
        "items": items,
    }

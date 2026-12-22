from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Tuple
from xml.etree import ElementTree as ET


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.core.document_verifier import (
    build_document_verification_report,
    write_document_verification_report,
)
from src.core.deliverable_finalizer import finalize_deliverable_docx
from src.core.citation_alignment import build_citation_alignment_report
from src.core.document_pipeline import (
    build_cover_metadata_payload,
    build_document_request,
    build_document_result,
    build_run_summary_payload,
    build_semantic_model_from_thesis_config,
    write_standard_artifacts,
)
from src.core.output_organization import verification_report_path_for_output
from src.core.document_pipeline_models import DocumentBuildResult
from src.core.format_profiles import resolve_school_format_profile
from src.core.guokai_template_policy import get_guokai_official_template_path, get_guokai_writing_spec_path, is_guokai_profile
from src.core.material_intake import analyze_reference_document
from src.core.task_package import build_task_package, require_task_package
from src.core.docx_parser import quick_parse_docx
from src.core.reference_compiler import (
    build_reference_pool_from_formatted_references,
    normalize_reference_lines,
)
from src.core.render_validator import render_validation_to_payload, validate_blank_numbered_pages
from src.core.style_lint import lint_thesis_style, rewrite_thesis_style
from src.core.trellis_runtime import (
    build_truth_sources_payload,
    finalize_trellis_task,
    prepare_trellis_task_context,
)
from src.core.workflow import ThesisConfig, ThesisWorkflow
from src.core.word_modifier import WordModifier


ABSTRACT_TITLES = {"摘要", "摘 要"}
REFERENCE_TITLES = {"参考文献", "參考文獻", "references", "reference"}
TOC_TITLES = {"目录", "目 录", "contents", "tableofcontents"}
SCHOOL_TITLE_LINES = {
    "国家开放大学",
    "广西开放大学",
    "毕业论文（设计）",
    "本科毕业论文",
    "本科毕业论文（设计）",
}
KEYWORD_PREFIXES = ("关键词", "关键字", "keywords", "key words")
SKIP_PARAGRAPHS = {
    "（请在word中右键点击目录，选择\"更新域\"以生成目录）",
    "（请在word中右键点击目录，选择“更新域”以生成目录）",
}
WORD_XML_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def _extract_metadata_from_filename(path: Path) -> Dict[str, str]:
    parts = path.stem.split("_")
    if len(parts) < 4:
        return {}

    title_parts = parts[3:]
    title = ""
    if len(title_parts) == 1:
        title = title_parts[0]
    elif len(title_parts) >= 2:
        title = title_parts[0] + "——" + " ".join(title_parts[1:])

    title = re.sub(
        r"(?:_|\s)*(?:rebuild[_\s-]*v?\d+|rebuild[_\s-]*pass|project[_\s-]*native(?:[_\s-]*final|[_\s-]*v?\d+)?|backup(?:[_\s-].*)?)$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip(" _-")

    return {
        "student_id": parts[0],
        "student_name": parts[1],
        "major": parts[2],
        "title": title.strip(),
    }


def _compact_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _normalize_label(text: str) -> str:
    value = _compact_text(text)
    value = (
        value.replace("：", "")
        .replace(":", "")
        .replace("（", "")
        .replace("）", "")
        .replace("(", "")
        .replace(")", "")
    )
    return value


def _clean_cover_value(value: str) -> str:
    cleaned = str(value or "").replace("\u3000", " ").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip(" /|｜")


def _merge_missing_metadata(target: Dict[str, str], incoming: Dict[str, str]) -> None:
    for key, value in incoming.items():
        cleaned_value = _clean_cover_value(value)
        if cleaned_value and not str(target.get(key, "") or "").strip():
            target[key] = cleaned_value


def _merge_cover_metadata_override(
    base_metadata: Dict[str, str],
    override_metadata: Dict[str, str] | None,
) -> Dict[str, str]:
    merged = dict(base_metadata or {})
    for key, value in dict(override_metadata or {}).items():
        cleaned_value = _clean_cover_value(value)
        if cleaned_value:
            merged[key] = cleaned_value
    return merged


def _normalize_cover_label(text: str) -> str:
    value = _normalize_label(text).replace(" ", "")
    alias_map = {
        "学院(分校)": "学院（分校）",
        "学院分校": "学院（分校）",
        "指导老师": "指导教师",
    }
    return alias_map.get(value, value)


def _cover_label_mapping() -> Dict[str, str]:
    return {
        "分部": "branch_school",
        "分校": "college",
        "学院": "college",
        "学院（分校）": "college",
        "学习中心": "learning_center",
        "分部学习中心": "learning_center",
        "专业": "major",
        "姓名": "student_name",
        "学号": "student_id",
        "教育层次": "education_level",
        "指导教师": "advisor",
        "题目": "title",
    }


def _is_cover_terminator(text: str) -> bool:
    normalized = _normalize_cover_label(text)
    return normalized in {"目录", "摘要"}


def _extract_cover_rows_from_xml(docx_path: Path) -> Tuple[List[str], List[List[str]]]:
    if not Path(docx_path).exists():
        return [], []

    try:
        with zipfile.ZipFile(docx_path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
    except Exception:
        return [], []

    body = root.find("w:body", WORD_XML_NS)
    if body is None:
        return [], []

    paragraphs: List[str] = []
    rows: List[List[str]] = []

    for child in body:
        tag_name = child.tag.rsplit("}", 1)[-1]

        if tag_name == "p":
            text = "".join(node.text or "" for node in child.findall(".//w:t", WORD_XML_NS)).strip()
            if not text:
                continue
            if _is_cover_terminator(text):
                break
            paragraphs.append(text)
            continue

        if tag_name == "tbl":
            for tr in child.findall("./w:tr", WORD_XML_NS):
                cells: List[str] = []
                for tc in tr.findall("./w:tc", WORD_XML_NS):
                    cell_text = "".join(
                        node.text or "" for node in tc.findall(".//w:t", WORD_XML_NS)
                    ).strip()
                    cells.append(cell_text)
                if any(str(cell or "").strip() for cell in cells):
                    rows.append(cells)
            continue

        if tag_name in {"sdt", "sectPr"} and (paragraphs or rows):
            break

    return paragraphs, rows


def _extract_cover_pairs_from_cells(cells: List[str]) -> Dict[str, str]:
    label_mapping = _cover_label_mapping()
    result: Dict[str, str] = {}
    tokens = [_clean_cover_value(cell) for cell in cells if _clean_cover_value(cell)]
    if not tokens:
        return result

    for token in tokens:
        compact_token = _compact_text(token)
        normalized_token = _normalize_cover_label(token)

        if compact_token.startswith("题目") and len(compact_token) > 2:
            result.setdefault("title", compact_token[2:])

        for label, key in label_mapping.items():
            if not normalized_token.startswith(label) or len(normalized_token) <= len(label):
                continue
            tail = normalized_token[len(label) :]
            if any(other_label in tail for other_label in label_mapping if other_label != label):
                continue
            value = token.split("：", 1)[-1] if "：" in token else token[len(label) :]
            cleaned_value = _clean_cover_value(value)
            if cleaned_value:
                result.setdefault(key, cleaned_value)

    for index, token in enumerate(tokens):
        key = label_mapping.get(_normalize_cover_label(token))
        if not key:
            continue

        for next_token in tokens[index + 1 :]:
            if _normalize_cover_label(next_token) in label_mapping:
                break
            cleaned_value = _clean_cover_value(next_token)
            if cleaned_value:
                result.setdefault(key, cleaned_value)
                break

    return result


def _extract_cover_metadata_from_xml(docx_path: Path) -> Dict[str, str]:
    paragraphs, rows = _extract_cover_rows_from_xml(docx_path)
    structured_metadata: Dict[str, str] = {}
    fallback_metadata: Dict[str, str] = {}

    for row in rows:
        _merge_missing_metadata(structured_metadata, _extract_cover_pairs_from_cells(row))
        row_text = " ".join(str(item or "").strip() for item in row if str(item or "").strip())
        _merge_missing_metadata(fallback_metadata, _extract_cover_pairs_from_flat_text(row_text))

        if structured_metadata.get("title") or fallback_metadata.get("title"):
            continue

        for item in row:
            compact_item = _compact_text(item)
            if compact_item.startswith("题目") and len(compact_item) > 2:
                structured_metadata["title"] = compact_item[2:]
                break

    metadata: Dict[str, str] = {}
    _merge_missing_metadata(metadata, structured_metadata)
    _merge_missing_metadata(metadata, fallback_metadata)

    if not metadata.get("title"):
        for paragraph in paragraphs:
            cleaned_paragraph = _clean_cover_value(paragraph)
            if not cleaned_paragraph:
                continue
            if (
                "国家开放大学" in cleaned_paragraph
                or "毕业论文" in cleaned_paragraph
                or _is_date_text(cleaned_paragraph)
            ):
                continue
            if len(_compact_text(cleaned_paragraph)) >= 8:
                metadata["title"] = cleaned_paragraph
                break

    return metadata


def load_cover_metadata_override(path: Path | None) -> Dict[str, str]:
    if path is None or not Path(path).exists():
        return {}

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {}

    return {
        str(key): _clean_cover_value(value)
        for key, value in payload.items()
        if _clean_cover_value(value)
    }


def _strip_heading_numbering(text: str) -> str:
    value = str(text or "").strip()
    if not value:
        return ""

    patterns = [
        r"^第[一二三四五六七八九十百千万零〇0-9]+章\s*",
        r"^[一二三四五六七八九十百千万零〇]+[、.．]\s*",
        r"^[（(][一二三四五六七八九十百千万零〇0-9]+[)）]\s*",
        r"^\d+(?:\.\d+)*[、.．]?\s*",
    ]
    for pattern in patterns:
        value = re.sub(pattern, "", value)
    return value.strip()


def _is_date_text(text: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return False
    return bool(
        re.fullmatch(r"\d{4}年\d{1,2}月(?:\d{1,2}日)?", value)
        or re.fullmatch(r"\d{4}[./-]\d{1,2}(?:[./-]\d{1,2})?", value)
    )


def _is_abstract_title(text: str) -> bool:
    normalized = _normalize_label(str(text or "").replace("*", ""))
    return normalized in {"摘要"}


def _is_reference_title(text: str) -> bool:
    normalized = _normalize_label(text).lower()
    return normalized in {item.replace(" ", "") for item in REFERENCE_TITLES}


def _is_toc_title(text: str) -> bool:
    normalized = _normalize_label(text).lower()
    return normalized in {item.replace(" ", "") for item in TOC_TITLES}


def _is_keyword_line(text: str) -> bool:
    normalized = str(text or "").strip()
    lowered = normalized.lower()
    return any(normalized.startswith(prefix) or lowered.startswith(prefix) for prefix in KEYWORD_PREFIXES)


def _is_cover_info_line(text: str) -> bool:
    normalized = _normalize_label(text)
    prefixes = [
        "分部",
        "分校",
        "学习中心",
        "学院",
        "专业",
        "姓名",
        "学号",
        "指导教师",
        "指导老师",
    ]
    return any(normalized.startswith(prefix) for prefix in prefixes)


def _extract_cover_pairs_from_flat_text(text: str) -> Dict[str, str]:
    """从被压扁成单行的封面信息中提取字段。"""
    normalized = re.sub(r"\s*[/|｜]\s*", " ", str(text or "").strip())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized:
        return {}

    ordered_labels = [
        ("题目", "title"),
        ("学院（分校）", "college"),
        ("学院(分校)", "college"),
        ("指导教师", "advisor"),
        ("指导老师", "advisor"),
        ("教育层次", "education_level"),
        ("学习中心", "learning_center"),
        ("分部", "branch_school"),
        ("专业", "major"),
        ("姓名", "student_name"),
        ("学号", "student_id"),
    ]
    raw_matches = []
    for label, key in ordered_labels:
        start = 0
        while True:
            index = normalized.find(label, start)
            if index < 0:
                break
            raw_matches.append((index, len(label), label, key))
            start = index + len(label)

    if not raw_matches:
        return {}

    raw_matches.sort(key=lambda item: (item[0], -item[1]))
    matches = []
    for match in raw_matches:
        if matches and matches[-1][0] == match[0]:
            continue
        if matches and matches[-1][2] == match[2]:
            continue
        matches.append(match)

    result: Dict[str, str] = {}

    for index, (_, label_length, _, key) in enumerate(matches):
        start = matches[index][0] + label_length
        end = matches[index + 1][0] if index + 1 < len(matches) else len(normalized)
        cleaned_value = normalized[start:end].strip()
        cleaned_value = re.sub(r"^[：:]\s*", "", cleaned_value)
        cleaned_value = re.sub(r"\s+", " ", cleaned_value).strip(" /|｜")
        if cleaned_value:
            result.setdefault(key, cleaned_value)

    return result


def _find_heading_positions(parsed) -> List[Tuple[int, object]]:
    positions: List[Tuple[int, object]] = []
    paragraphs = list(parsed.paragraphs or [])
    start_index = 0

    for heading in parsed.headings or []:
        target = _compact_text(heading.text)
        if not target:
            continue

        matched_index = -1
        for index in range(start_index, len(paragraphs)):
            if _compact_text(paragraphs[index]) == target:
                matched_index = index
                break

        if matched_index < 0:
            for index in range(start_index, len(paragraphs)):
                normalized_paragraph = _compact_text(paragraphs[index])
                if target and (target in normalized_paragraph or normalized_paragraph in target):
                    matched_index = index
                    break

        if matched_index < 0:
            continue

        positions.append((matched_index, heading))
        start_index = matched_index + 1

    return positions


def extract_cover_metadata(parsed) -> Dict[str, str]:
    metadata: Dict[str, str] = _extract_metadata_from_filename(parsed.path)
    label_mapping = _cover_label_mapping()

    # 国开范文的完整封面字段经常仍保存在原始 cover table 里，轻量 parser 会截断。
    # 这里优先从 document.xml 真实封面块做一次兜底提取，再回退到现有解析结果。
    for key, value in _extract_cover_metadata_from_xml(parsed.path).items():
        cleaned_value = _clean_cover_value(value)
        if cleaned_value:
            metadata[key] = cleaned_value

    for table in parsed.tables or []:
        for row in table.rows:
            row_text = " ".join(str(item or "").strip() for item in row if str(item or "").strip())
            _merge_missing_metadata(metadata, _extract_cover_pairs_from_cells(row))
            _merge_missing_metadata(metadata, _extract_cover_pairs_from_flat_text(row_text))

            normalized_cells = {_normalize_cover_label(item) for item in row if str(item or "").strip()}
            if "题目" in normalized_cells:
                title_candidates = [
                    str(item or "").strip()
                    for item in row
                    if str(item or "").strip() and _normalize_cover_label(item) != "题目"
                ]
                for candidate in title_candidates:
                    if len(candidate) >= 8:
                        metadata.setdefault("title", candidate)
                        break

            if len(row) >= 4:
                pairs = [(row[0], row[1]), (row[2], row[3])]
            elif len(row) >= 2:
                pairs = [(row[0], row[1])]
            else:
                pairs = []

            for raw_label, raw_value in pairs:
                key = label_mapping.get(_normalize_cover_label(raw_label))
                value = str(raw_value or "").strip()
                if key and value and not metadata.get(key):
                    metadata[key] = value

    for paragraph in parsed.paragraphs or []:
        text = str(paragraph or "").strip()
        if not text:
            continue

        if not metadata.get("branch_school") and _normalize_label(text).startswith("分部"):
            metadata["branch_school"] = re.split(r"[：:]", text, maxsplit=1)[-1].strip()
        if not metadata.get("major") and _normalize_label(text).startswith("专业"):
            metadata["major"] = re.split(r"[：:]", text, maxsplit=1)[-1].strip()
        if not metadata.get("student_name") and _normalize_label(text).startswith("姓名"):
            metadata["student_name"] = re.split(r"[：:]", text, maxsplit=1)[-1].strip()
        if not metadata.get("student_id") and _normalize_label(text).startswith("学号"):
            metadata["student_id"] = re.split(r"[：:]", text, maxsplit=1)[-1].strip()
        if not metadata.get("learning_center") and _normalize_label(text).startswith("学习中心"):
            metadata["learning_center"] = re.split(r"[：:]", text, maxsplit=1)[-1].strip()
        if not metadata.get("advisor") and _normalize_label(text).startswith(("指导教师", "指导老师")):
            metadata["advisor"] = re.split(r"[：:]", text, maxsplit=1)[-1].strip()

    for paragraph in parsed.paragraphs or []:
        text = str(paragraph or "").strip()
        normalized = _normalize_label(text)
        if (
            not text
            or text in SCHOOL_TITLE_LINES
            or _is_date_text(text)
            or _is_toc_title(text)
            or _is_abstract_title(text)
            or _is_cover_info_line(text)
            or text.lower() in SKIP_PARAGRAPHS
            or text.startswith("[")
            or _is_keyword_line(text)
        ):
            continue
        metadata.setdefault("title", text)
        break

    return metadata


def _parse_keywords_from_line(line: str) -> List[str]:
    parts = re.split(r"[：:]", str(line or ""), maxsplit=1)
    payload = parts[1] if len(parts) == 2 else parts[0]
    return [
        item.strip()
        for item in re.split(r"[；;，,、]\s*", payload)
        if item.strip()
    ]


def extract_abstract_and_keywords(parsed) -> Tuple[str, List[str]]:
    paragraphs = list(parsed.paragraphs or [])
    heading_positions = _find_heading_positions(parsed)
    first_body_heading_pos = next(
        (
            position
            for position, heading in heading_positions
            if heading.level == 1
            and not _is_abstract_title(heading.text)
            and not _is_reference_title(heading.text)
            and not _is_toc_title(heading.text)
        ),
        len(paragraphs),
    )

    abstract_start = next(
        (index for index, text in enumerate(paragraphs) if _is_abstract_title(text)),
        -1,
    )
    if abstract_start < 0:
        return "", []

    abstract_parts: List[str] = []
    keywords: List[str] = []
    for index in range(abstract_start + 1, min(first_body_heading_pos + 1, len(paragraphs))):
        text = str(paragraphs[index] or "").strip()
        if not text:
            continue
        if _is_keyword_line(text):
            keywords = _parse_keywords_from_line(text)
            break
        if _is_reference_title(text) or _is_toc_title(text):
            break
        abstract_parts.append(text)

    return "\n".join(abstract_parts).strip(), keywords


def _split_dense_paragraph(text: str) -> List[str]:
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    if not value:
        return []
    if len(value) <= 220:
        return [value]

    value = re.sub(
        r"(?<=[。；！？])(?=(首先|其次|再次|最后|此外|另外|同时|总体而言|总体来看|研究发现|分析表明|基于此|在此基础上|一是|二是|三是|四是|其一|其二|其三|第一|第二|第三|第四))",
        "\n\n",
        value,
    )
    parts = [item.strip() for item in value.split("\n\n") if item.strip()]
    if len(parts) > 1:
        return parts

    sentences = [
        item.strip()
        for item in re.split(r"(?<=[。；！？])", value)
        if item.strip()
    ]
    if len(sentences) <= 1:
        return [value]

    grouped: List[str] = []
    current = ""
    for sentence in sentences:
        candidate = f"{current}{sentence}"
        if current and len(candidate) >= 180:
            grouped.append(current.strip())
            current = sentence
        else:
            current = candidate
    if current.strip():
        grouped.append(current.strip())
    return grouped or [value]


def _compose_chapter_content(items: Iterable[str]) -> str:
    blocks: List[str] = []
    for item in items:
        text = str(item or "").strip()
        if not text:
            continue
        if text.startswith(("## ", "### ", "#### ")):
            blocks.append(text)
            continue
        blocks.extend(_split_dense_paragraph(text))
    return "\n\n".join(blocks).strip()


def _extract_references_from_paragraphs(parsed) -> List[str]:
    paragraphs = list(parsed.paragraphs or [])
    reference_index = next(
        (index for index, text in enumerate(paragraphs) if _is_reference_title(text)),
        -1,
    )
    if reference_index < 0:
        return []

    references: List[str] = []
    for raw in paragraphs[reference_index + 1 :]:
        text = str(raw or "").strip()
        if not text:
            continue
        if re.match(r"^\[\d+\]", text):
            references.append(text)
            continue
        if references and not _is_keyword_line(text):
            references[-1] = f"{references[-1]} {text}".strip()
    return references


def extract_body_sections(parsed) -> Tuple[List[Dict[str, str]], List[str]]:
    paragraphs = list(parsed.paragraphs or [])
    heading_positions = _find_heading_positions(parsed)

    reference_pos = next(
        (position for position, heading in heading_positions if _is_reference_title(heading.text)),
        next((index for index, text in enumerate(paragraphs) if _is_reference_title(text)), len(paragraphs)),
    )

    body_headings = [
        (position, heading)
        for position, heading in heading_positions
        if position < reference_pos
        and not _is_abstract_title(heading.text)
        and not _is_reference_title(heading.text)
        and not _is_toc_title(heading.text)
    ]
    if not body_headings:
        return [], []

    base_level = min(int(heading.level or 1) for _, heading in body_headings)

    sections: List[Dict[str, str]] = []
    verification_titles: List[str] = []
    current_title = ""
    current_items: List[str] = []

    def flush_current() -> None:
        nonlocal current_title, current_items
        if not current_title:
            return
        sections.append(
            {
                "title": current_title,
                "content": _compose_chapter_content(current_items),
            }
        )
        current_title = ""
        current_items = []

    for index, (paragraph_index, heading) in enumerate(body_headings):
        next_index = body_headings[index + 1][0] if index + 1 < len(body_headings) else reference_pos
        body_paragraphs = [
            text
            for text in paragraphs[paragraph_index + 1 : next_index]
            if str(text or "").strip()
            and not _is_keyword_line(text)
            and not _is_reference_title(text)
            and not _is_toc_title(text)
        ]

        relative_level = max(1, int(heading.level or base_level) - base_level + 1)

        if relative_level == 1:
            flush_current()
            current_title = _strip_heading_numbering(heading.text) or str(heading.text).strip()
            verification_titles.append(str(heading.text).strip())
            current_items.extend(body_paragraphs)
            continue

        if not current_title:
            continue

        marker_level = min(max(relative_level, 2), 4)
        marker = "#" * marker_level
        marker_title = _strip_heading_numbering(heading.text) or str(heading.text).strip()
        current_items.append(f"{marker} {marker_title}")
        current_items.extend(body_paragraphs)

    flush_current()
    return sections, verification_titles


def extract_references(import_text: str) -> List[str]:
    lines = [str(line or "").strip() for line in str(import_text or "").splitlines()]
    references: List[str] = []
    in_references = False
    for line in lines:
        if _is_reference_title(line) or line == "# 参考文献":
            in_references = True
            continue
        if not in_references:
            continue
        if re.match(r"^\[\d+\]", line):
            references.append(line)
        elif references and line:
            references[-1] = f"{references[-1]} {line}".strip()
    return references


def load_reference_lines(reference_path: Path) -> List[str]:
    references: List[str] = []
    for raw_line in reference_path.read_text(encoding="utf-8").splitlines():
        line = str(raw_line or "").strip()
        if re.match(r"^\[\d+\]", line):
            references.append(line)
    normalized, _ = normalize_reference_lines(references)
    return normalized


def _build_rebuild_style_lint_report(
    workflow: ThesisWorkflow,
    thesis_config: ThesisConfig,
    school_profile: str,
) -> Dict[str, object]:
    """对重建路径里的正文执行真实 style lint，而不是占位通过。"""
    profile = resolve_school_format_profile(school_profile)
    style_anchor = thesis_config.style_anchor or workflow._load_style_anchor(profile)
    thesis_config.style_anchor = style_anchor or {}

    chapter_reports: Dict[str, object] = {}
    flattened_issues: List[Dict[str, str]] = []
    passed = True

    for chapter in thesis_config.chapters or []:
        chapter_title = str(chapter.get("title", "") or "").strip()
        if not chapter_title:
            continue
        content = str((thesis_config.sections or {}).get(chapter_title, "") or "").strip()
        protected_phrases = [
            str(thesis_config.title or "").strip(),
            chapter_title,
            *(str(item or "").strip() for item in (thesis_config.keywords_cn or [])),
        ]
        report = lint_thesis_style(
            content,
            style_anchor,
            protected_phrases=protected_phrases,
        )
        chapter_reports[chapter_title] = report.to_dict()
        passed = passed and report.passed
        for issue in report.issues:
            flattened_issues.append(
                {
                    "chapter_title": chapter_title,
                    "issue_type": issue.issue_type,
                    "severity": issue.severity,
                    "message": issue.message,
                    "evidence": issue.evidence,
                }
            )

    return {
        "passed": passed,
        "source": "rebuild_existing_docx",
        "anchor": style_anchor,
        "chapter_count": len(chapter_reports),
        "issue_count": len(flattened_issues),
        "issues": flattened_issues[:20],
        "chapters": chapter_reports,
    }


def _build_rebuild_stage_summary(
    *,
    source_path: Path,
    final_path: Path,
    thesis_config: ThesisConfig,
    reference_pool_summary: Dict[str, object],
    style_lint_report: Dict[str, object],
) -> Dict[str, Dict[str, object]]:
    """为重建路径生成统一的阶段摘要。"""
    return {
        "rebuild_import": {
            "status": "success",
            "source_path": str(source_path),
            "chapter_count": len(thesis_config.chapters or []),
        },
        "references": {
            "status": "success" if bool(reference_pool_summary.get("passed", True)) else "failed",
            "qualified_count": int(reference_pool_summary.get("total_count", 0) or 0),
            "duplicate_count": int(reference_pool_summary.get("duplicate_count", 0) or 0),
            "recent_ratio": float(reference_pool_summary.get("recent_ratio", 0.0) or 0.0),
        },
        "outline": {
            "status": "skipped",
            "reason": "rebuild_existing_docx",
        },
        "chapters": {
            "status": "success" if bool(style_lint_report.get("passed", False)) else "failed",
            "chapter_count": len(thesis_config.sections or {}),
            "style_issue_count": int(style_lint_report.get("issue_count", 0) or 0),
        },
        "abstract": {
            "status": "success" if str(thesis_config.abstract_cn or "").strip() else "failed",
            "keyword_count": len(thesis_config.keywords_cn or []),
        },
        "document": {
            "status": "success",
            "thesis_path": str(final_path),
        },
    }


def build_config_from_existing_docx(
    source_path: Path,
    *,
    school_profile: str,
    references_override: List[str] | None = None,
    reference_source_note: str = "",
    cover_metadata_override: Dict[str, str] | None = None,
) -> Tuple[ThesisConfig, List[str]]:
    parsed = quick_parse_docx(source_path)
    cover = _merge_cover_metadata_override(
        extract_cover_metadata(parsed),
        cover_metadata_override,
    )
    abstract_text, keywords = extract_abstract_and_keywords(parsed)
    sections, verification_titles = extract_body_sections(parsed)
    references = references_override or _extract_references_from_paragraphs(parsed)
    if not references:
        references = extract_references(parsed.import_text)
    references, _ = normalize_reference_lines(references)

    thesis_config = ThesisConfig(
        title=cover.get("title", ""),
        topic=cover.get("title", ""),
        major=cover.get("major", ""),
        author=cover.get("student_name", ""),
        student_id=cover.get("student_id", ""),
        supervisor=cover.get("advisor", ""),
        college=cover.get("college", ""),
        abstract_cn=abstract_text,
        keywords_cn=keywords,
        references=references,
        reference_source_note=reference_source_note,
        school_profile=school_profile,
    )
    thesis_config.chapters = [{"title": item["title"]} for item in sections]
    thesis_config.sections = {
        item["title"]: item["content"]
        for item in sections
    }
    setattr(thesis_config, "branch_school", cover.get("branch_school", ""))
    setattr(thesis_config, "learning_center", cover.get("learning_center", ""))
    setattr(thesis_config, "education_level", cover.get("education_level", ""))
    return thesis_config, verification_titles


def rebuild_existing_docx(
    source_path: Path,
    output_path: Path,
    *,
    school_profile: str = "guokai_default",
    references_path: Path | None = None,
    reference_source_note: str = "",
    cover_metadata_override_path: Path | None = None,
    cover_metadata_override: Dict[str, str] | None = None,
) -> DocumentBuildResult:
    references_override = load_reference_lines(references_path) if references_path else None
    effective_cover_override = _merge_cover_metadata_override(
        load_cover_metadata_override(cover_metadata_override_path),
        cover_metadata_override,
    )
    thesis_config, verification_titles = build_config_from_existing_docx(
        source_path,
        school_profile=school_profile,
        references_override=references_override,
        reference_source_note=reference_source_note,
        cover_metadata_override=effective_cover_override,
    )

    workflow = ThesisWorkflow(init_generator=False)
    profile = resolve_school_format_profile(school_profile)
    initial_cover_metadata = build_cover_metadata_payload(
        profile=profile,
        thesis_config=thesis_config,
    )
    material_records = [analyze_reference_document(
        source_path,
        declared_role="user_draft",
        school=str(getattr(profile, "school_scope_name", "") or getattr(profile, "school_name", "") or ""),
        major=str(initial_cover_metadata.get("major", "") or ""),
        document_type="format_existing_docx",
    )]
    if is_guokai_profile(profile):
        material_records.append(analyze_reference_document(
            get_guokai_official_template_path(),
            declared_role="official_template",
            school=str(getattr(profile, "school_scope_name", "") or ""),
            major=str(initial_cover_metadata.get("major", "") or ""),
            document_type="format_existing_docx",
        ))
        writing_spec = get_guokai_writing_spec_path()
        if writing_spec.exists():
            material_records.append(analyze_reference_document(
                writing_spec,
                declared_role="official_guideline",
                school=str(getattr(profile, "school_scope_name", "") or ""),
                major=str(initial_cover_metadata.get("major", "") or ""),
                document_type="format_existing_docx",
            ))
    task_package = build_task_package(
        mode="format_existing_docx",
        user_request="按官方规则重新整理现有论文 Word",
        school=str(getattr(profile, "school_scope_name", "") or getattr(profile, "school_name", "") or ""),
        major=str(initial_cover_metadata.get("major", "") or ""),
        document_type="format_existing_docx",
        student=initial_cover_metadata,
        materials=material_records,
        profile=profile,
        delivery_requirements={"preserve_source_content": True, "structure_verification": True, "render_validation": True},
        formal_requested=False,
        task_id=str(initial_cover_metadata.get("student_id", "") or ""),
    )
    require_task_package(task_package, require_formal=False)
    document_spec = dict(task_package["document_spec"])
    material_manifest = dict(task_package["material_manifest"])
    setattr(thesis_config, "task_package", task_package)
    setattr(thesis_config, "document_spec", document_spec)
    setattr(thesis_config, "material_manifest", material_manifest)
    trellis_context = prepare_trellis_task_context(
        mode="rebuild-from-docx",
        school_profile=profile,
        metadata=initial_cover_metadata,
        source_docx=str(source_path),
        output_path=str(output_path),
        truth_sources=build_truth_sources_payload(
            school_profile=profile,
            source_docx=str(source_path),
            output_path=str(output_path),
            extra_sources={
                "cover_metadata_override_path": str(cover_metadata_override_path) if cover_metadata_override_path else "",
                "references_override_path": str(references_path) if references_path else "",
            },
        ),
        source_inputs={
            "reference_source_note": str(reference_source_note or "").strip(),
            "verification_title_count": len(verification_titles),
        },
        document_title=thesis_config.title,
    )
    thesis_config.trellis_task_id = trellis_context.task_id
    thesis_config.trellis_memory_bucket = trellis_context.memory_bucket
    thesis_config.trellis_preloaded_rule_refs = list(trellis_context.preloaded_rule_refs or [])
    thesis_config.trellis_guidance = dict(trellis_context.guidance or {})
    thesis_config.trellis_truth_sources = dict(trellis_context.truth_sources or {})
    style_anchor = workflow._load_style_anchor(profile)
    thesis_config.style_anchor = style_anchor or {}
    if thesis_config.sections:
        rewritten_sections: Dict[str, str] = {}
        for chapter in thesis_config.chapters or []:
            chapter_title = str(chapter.get("title", "") or "").strip()
            if not chapter_title:
                continue
            original_content = str((thesis_config.sections or {}).get(chapter_title, "") or "").strip()
            if not original_content:
                continue
            rewritten_sections[chapter_title] = rewrite_thesis_style(
                original_content,
                thesis_config.style_anchor,
            )
        if rewritten_sections:
            thesis_config.sections.update(rewritten_sections)
    reference_policy = dict(getattr(profile, "reference_policy", {}) or {})
    reference_pool_result = build_reference_pool_from_formatted_references(
        thesis_config.references or [],
        recent_years_window=int(
            reference_policy.get(
                "recent_years_window",
                getattr(profile, "references_recent_years_window", 5),
            ) or 5
        ),
        min_recent_ratio=float(
            reference_policy.get(
                "min_recent_ratio",
                getattr(profile, "references_min_recent_ratio", 1.0),
            ) or 0.6
        ),
    )
    thesis_config.reference_pool = [item.to_dict() for item in reference_pool_result.pool]
    thesis_config.reference_pool_summary = reference_pool_result.to_dict()
    thesis_config.style_lint_report = _build_rebuild_style_lint_report(
        workflow,
        thesis_config,
        school_profile,
    )
    final_path = workflow._build_document(thesis_config, output_path=output_path)
    cover_metadata = build_cover_metadata_payload(
        profile=profile,
        thesis_config=thesis_config,
    )
    cover_modifier = WordModifier(str(final_path), school_profile=profile)
    cover_modifier._apply_cover_metadata_to_document(cover_metadata)
    cover_modifier._apply_document_spec(document_spec)
    cover_modifier.doc.save(str(final_path))
    finalization_report = finalize_deliverable_docx(
        final_path,
        school_profile=profile,
        cover_metadata=cover_metadata,
        thesis_title=thesis_config.title,
        proposal_docx_path=(
            str((json.loads(thesis_config.proposal_context or "{}") or {}).get("proposal_docx_path", "") or "").strip()
            if str(thesis_config.proposal_context or "").strip().startswith("{")
            else ""
        ),
    )
    render_validation_result = validate_blank_numbered_pages(final_path)
    thesis_config.render_validation = render_validation_to_payload(render_validation_result)

    report = build_document_verification_report(
        final_path,
        student_name=thesis_config.author,
        thesis_title=thesis_config.title,
        chapter_titles=verification_titles,
        include_summary_consistency=False,
        school_profile=school_profile,
        cover_metadata=cover_metadata,
        style_lint_report=thesis_config.style_lint_report,
        enforce_reference_only_cited=bool(
            dict(getattr(profile, "reference_policy", {}) or {}).get("require_cited_only", True)
        ),
        finalization_report=finalization_report,
        render_validation=thesis_config.render_validation,
        layout_template_info=thesis_config.layout_template_info,
    )
    thesis_config.docx_verification = report
    stage_summary = _build_rebuild_stage_summary(
        source_path=source_path,
        final_path=final_path,
        thesis_config=thesis_config,
        reference_pool_summary=thesis_config.reference_pool_summary,
        style_lint_report=thesis_config.style_lint_report,
    )
    build_request = build_document_request(
        mode="rebuild-from-docx",
        school_profile=profile.name,
        task_id=thesis_config.trellis_task_id,
        memory_bucket=thesis_config.trellis_memory_bucket,
        source_docx=str(source_path),
        output_path=str(final_path),
        metadata=cover_metadata,
        content={
            "title": thesis_config.title,
            "chapter_titles": verification_titles,
            "source_docx": str(source_path),
        },
        references=list(thesis_config.references or []),
        truth_sources=dict(thesis_config.trellis_truth_sources or {}),
        preloaded_rule_refs=list(thesis_config.trellis_preloaded_rule_refs or []),
        material_manifest=material_manifest,
        document_spec=document_spec,
        task_package=task_package,
    )
    semantic_model = build_semantic_model_from_thesis_config(
        thesis_config,
        mode="rebuild-from-docx",
        school_profile=profile,
        source_docx=str(source_path),
    )
    thesis_config.run_summary = build_run_summary_payload(
        build_request=build_request,
        thesis_config=thesis_config,
        output_path=final_path,
        stage_summary=stage_summary,
    )
    citation_alignment_report = build_citation_alignment_report(
        final_path,
        writing_spec_docx=str(get_guokai_writing_spec_path()),
    )
    artifact_paths = write_standard_artifacts(
        output_path=final_path,
        run_summary=thesis_config.run_summary,
        reference_pool_summary=thesis_config.reference_pool_summary,
        style_lint_report=thesis_config.style_lint_report,
        docx_verification=thesis_config.docx_verification,
        render_validation=thesis_config.render_validation,
        citation_alignment_report=citation_alignment_report,
        semantic_model=semantic_model,
        revision_report={
            "available": False,
            "mode": "rebuild-from-docx",
            "request_summary": build_request.to_dict(),
        },
        task_package=task_package,
        material_manifest=material_manifest,
        document_spec=document_spec,
    )
    trellis_updates = finalize_trellis_task(
        context=trellis_context,
        artifact_paths=artifact_paths,
        verification_report=report,
        render_validation=thesis_config.render_validation,
        style_lint_report=thesis_config.style_lint_report,
        revision_instructions=[],
        run_summary=thesis_config.run_summary,
    )
    thesis_config.run_summary = dict(trellis_updates.get("updated_run_summary", thesis_config.run_summary) or {})
    write_document_verification_report(report, artifact_paths["docx_verification_path"])
    report_path = verification_report_path_for_output(final_path)
    write_document_verification_report(report, report_path)

    if report.get("overall_result") != "PASS":
        blocked_dir = Path(artifact_paths["docx_verification_path"]).parent / "blocked_drafts"
        blocked_dir.mkdir(parents=True, exist_ok=True)
        blocked_path = blocked_dir / final_path.name
        try:
            final_path.replace(blocked_path)
        except OSError:
            blocked_path = final_path
        raise RuntimeError(
            f"重建终稿未通过结构化验收，已阻断正式交付。请查看 docx_verification.json；阻断稿：{blocked_path}"
        )
    if not thesis_config.render_validation.get("available", False):
        raise RuntimeError("重建终稿缺少渲染级校验结果，已阻断交付。")
    if not thesis_config.render_validation.get("passed", False):
        raise RuntimeError(str(thesis_config.render_validation.get("message", "渲染级校验未通过。")))

    return build_document_result(
        mode="rebuild-from-docx",
        school_profile=profile.name,
        output_path=final_path,
        verification_path=report_path,
        artifact_paths=artifact_paths,
        overall_result=report.get("overall_result", "FAIL"),
        cover_metadata=build_cover_metadata_payload(profile=profile, thesis_config=thesis_config),
        style_lint_report=thesis_config.style_lint_report,
        render_validation=thesis_config.render_validation,
        reference_pool_summary=thesis_config.reference_pool_summary,
        semantic_model=semantic_model,
        profile=profile,
        verification_gate_summary=trellis_updates.get("verification_gate_summary", {}),
        memory_updates=trellis_updates.get("memory_updates", {}),
        extra={
            "verification_titles": verification_titles,
            "reference_count": len(thesis_config.references or []),
            "references_path": str(references_path) if references_path else "",
            "reference_recent_ratio_passed": bool(reference_pool_result.passed),
            "cover_metadata_override_path": str(cover_metadata_override_path) if cover_metadata_override_path else "",
            "cover_metadata_override_used": bool(effective_cover_override),
        },
    )


def main() -> None:
    raise SystemExit(
        "旧稿重建入口已被禁用为独立正式入口。请使用 src.core.formal_entry；"
        "旧稿只能作为正文内容来源，不能作为正式版式骨架。"
    )
    parser = argparse.ArgumentParser(description="将已有论文 Word 重新构建为项目标准格式。")
    parser.add_argument("--source", required=True, help="原始 Word 文件路径")
    parser.add_argument("--output", required=True, help="重建后的 Word 输出路径")
    parser.add_argument("--school-profile", default="guokai_default", help="学校格式档案名")
    parser.add_argument("--references-file", default="", help="替换参考文献的文本文件路径")
    parser.add_argument("--cover-metadata-file", default="", help="封面字段覆盖 JSON 文件路径")
    parser.add_argument(
        "--reference-source-note",
        default="",
        help="写入参考文献页前的来源说明",
    )
    args = parser.parse_args()

    source_path = Path(args.source).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    references_path = Path(args.references_file).expanduser().resolve() if args.references_file else None
    cover_metadata_path = Path(args.cover_metadata_file).expanduser().resolve() if args.cover_metadata_file else None
    result = rebuild_existing_docx(
        source_path,
        output_path,
        school_profile=args.school_profile,
        references_path=references_path,
        reference_source_note=args.reference_source_note,
        cover_metadata_override_path=cover_metadata_path,
    )
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

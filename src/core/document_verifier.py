"""论文 Word 成品校验。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
import json
import hashlib
import re
import zipfile

from docx import Document
from lxml import etree

from .deliverable_finalizer import inspect_visible_toc_alignment
from .docx_parser import quick_parse_docx
from .format_profiles import resolve_school_format_profile
from .format_contract import verify_format_contract
from .media_footnote_verifier import inspect_media_and_footnotes
from .guokai_template_policy import (
    GUOKAI_OFFICIAL_TEMPLATE_NAME,
    get_guokai_official_template_path,
    is_guokai_profile,
)
from .guet_format_policy import (
    get_guet_official_format_mirror_path,
    is_guet_building_environment_profile,
)
from .reference_compiler import extract_used_reference_numbers, normalize_reference_lines
from .render_validator import render_validation_to_payload, validate_blank_numbered_pages


WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


@dataclass
class VerificationCheck:
    name: str
    status: str
    details: str
    payload: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        item = {
            "name": self.name,
            "status": self.status,
            "details": self.details,
        }
        if self.payload:
            item["payload"] = self.payload
        return item


def _append_check(results: List[VerificationCheck], name: str, assertion_fn) -> None:
    try:
        details, payload = assertion_fn()
        results.append(VerificationCheck(name=name, status="PASS", details=details, payload=payload))
    except AssertionError as exc:
        results.append(VerificationCheck(name=name, status="FAIL", details=str(exc)))
    except Exception as exc:
        results.append(VerificationCheck(name=name, status="FAIL", details=f"{type(exc).__name__}: {exc}"))


def _compact_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _extract_document_xml_text(path: Path) -> str:
    """直接提取 document.xml 文本，覆盖复杂封面表格等 python-docx/轻量解析难以完整展开的场景。"""
    try:
        with zipfile.ZipFile(path) as archive:
            root = etree.fromstring(archive.read("word/document.xml"))
    except Exception:
        return ""
    return "\n".join(root.xpath("//w:t/text()", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}))


def _looks_like_body_heading(text: str) -> bool:
    normalized = _compact_text(text)
    if not normalized or len(normalized) > 80:
        return False
    patterns = [
        r"^第[一二三四五六七八九十百千万零〇0-9]+章",
        r"^[一二三四五六七八九十]+、",
        r"^（[一二三四五六七八九十0-9]+）",
        r"^\([一二三四五六七八九十0-9]+\)",
        r"^\d+(?:\.\d+){0,3}[、.]",
        r"^(绪论|引言|前言|结论|结语|参考文献|附录|致谢)$",
    ]
    return any(re.match(pattern, normalized) for pattern in patterns)


def _infer_heading_level(paragraph) -> Optional[int]:
    style_name = str(getattr(paragraph.style, "name", "") or "").strip().lower()
    match = re.search(r"heading\s+(\d+)", style_name)
    if match:
        return int(match.group(1))
    text = str(paragraph.text or "").strip()
    if re.search(r"\d+\s*$", text) and ("\t" in text or "…" in text or "." in text):
        return None
    if re.match(r"^(第[一二三四五六七八九十百千万零〇0-9]+章|绪论|引言|前言|结论|结语|参考文献)$", text):
        return 1
    if re.match(r"^[一二三四五六七八九十]+、", text):
        return 1
    if re.match(r"^[（(]\d+[）)]", text):
        return 4
    if re.match(r"^[（(][一二三四五六七八九十百千万零〇]+[）)]", text):
        return 2
    if re.match(r"^\d+(?:\.\d+){0,3}[、.]", text):
        return 3
    return None


def _is_substantive_body_paragraph(paragraph) -> bool:
    text = str(paragraph.text or "").strip()
    if not text:
        return False
    if _is_reference_heading_text(text):
        return False
    if _infer_heading_level(paragraph) is not None:
        return False
    if re.match(r"^\[\d+\]", text):
        return False
    return len(_compact_text(text)) >= 12


def _is_front_matter_heading(text: str) -> bool:
    return _compact_text(text).lower() in {
        _compact_text(item).lower()
        for item in ["目录", "目 录", "摘要", "摘 要", "关键词", "关键字", "abstract", "keywords"]
    }


def _is_reference_heading_text(text: str) -> bool:
    normalized = _compact_text(text).upper()
    return normalized in {"参考文献", "REFERENCES", "REFERENCE"}


def _extract_abstract_length(paragraphs: List[str]) -> int:
    for index, text in enumerate(paragraphs):
        normalized_heading = _compact_text(text)
        if normalized_heading in {"摘要", "摘要：", "摘要:", "摘要内容", "摘要部分", "摘要", "摘要页", "摘要信息", "摘要", "摘要中文", "摘 要"}:
            collected: List[str] = []
            for candidate in paragraphs[index + 1:]:
                normalized = str(candidate or "").strip()
                compact = _compact_text(normalized)
                if not normalized:
                    continue
                if compact.startswith("关键词") or compact.startswith("关键字"):
                    break
                if _looks_like_body_heading(normalized):
                    break
                collected.append(normalized)
            if collected:
                return len("".join(collected))

        if "摘要" in text and len(text.replace("摘要", "").strip()) >= 100:
            return len(text.replace("摘要", "").strip())
        if "摘 要" in text and len(text.replace("摘 要", "").strip()) >= 100:
            return len(text.replace("摘 要", "").strip())
    return max((len(text.strip()) for text in paragraphs if len(text.strip()) >= 100), default=0)


def _count_reference_paragraphs(paragraphs: List[str]) -> int:
    return sum(1 for text in paragraphs if re.match(r"^\[\d+\]", str(text or "").strip()))

def _extract_reference_paragraphs(paragraphs: List[str]) -> tuple[List[str], int]:
    references: List[str] = []
    heading_count = 0
    in_references = False
    for raw in paragraphs:
        text = str(raw or "").strip()
        if not text:
            continue
        if _is_reference_heading_text(text):
            heading_count += 1
            in_references = True
            continue
        if not in_references:
            continue
        if re.match(r"^\[\d+\]", text):
            references.append(text)
            continue
        if references and not _looks_like_body_heading(text):
            references[-1] = f"{references[-1]} {text}".strip()
    return references, heading_count

def _split_body_and_reference_paragraphs(paragraphs: List[str]) -> tuple[List[str], List[str], int]:
    reference_index = next(
        (index for index, text in enumerate(paragraphs) if _is_reference_heading_text(text)),
        len(paragraphs),
    )
    body = paragraphs[:reference_index]
    references, heading_count = _extract_reference_paragraphs(paragraphs[reference_index:])
    return body, references, heading_count


def _resolve_indent_cm(paragraph) -> Optional[float]:
    candidates = []
    if paragraph.paragraph_format.first_line_indent is not None:
        candidates.append(paragraph.paragraph_format.first_line_indent)

    style = getattr(paragraph, "style", None)
    visited_style_ids = set()
    while style is not None:
        style_id = getattr(style, "style_id", None)
        if style_id in visited_style_ids:
            break
        if style_id is not None:
            visited_style_ids.add(style_id)
        if style.paragraph_format.first_line_indent is not None:
            candidates.append(style.paragraph_format.first_line_indent)
            break
        style = getattr(style, "base_style", None)

    for indent in candidates:
        try:
            return float(indent.cm)
        except Exception:
            continue
    return None


def _collect_body_paragraphs_for_indent(document: Document) -> List[object]:
    body_started = False
    candidates: List[object] = []
    for paragraph in document.paragraphs:
        text = str(paragraph.text or "").strip()
        compact_text = _compact_text(text)
        if not compact_text:
            continue
        if _is_reference_heading_text(compact_text):
            break
        if _infer_heading_level(paragraph) is not None or _looks_like_body_heading(compact_text):
            body_started = True
            continue
        if not body_started:
            continue
        if re.match(r"^\[\d+\]", compact_text):
            continue
        if compact_text.startswith(("关键词", "关键字", "摘要", "目录", "注：", "说明：", "•", "-", "·")):
            continue
        if len(compact_text) < 12:
            continue
        candidates.append(paragraph)
    return candidates


def _inspect_body_paragraph_indent(thesis_path: Path, profile) -> tuple[str, Dict[str, object]]:
    document = Document(str(thesis_path))
    paragraphs = _collect_body_paragraphs_for_indent(document)
    total_count = len(paragraphs)
    if total_count == 0:
        raise AssertionError("未识别到可校验的正文段落，无法验证首行缩进")

    target_indent_cm = float(0.74 if profile.body_first_line_indent_cm is None else profile.body_first_line_indent_cm)
    tolerance_cm = abs(float(0.15 if profile.body_indent_tolerance_cm is None else profile.body_indent_tolerance_cm))
    min_ratio = float(0.85 if profile.body_min_indent_ratio is None else profile.body_min_indent_ratio)

    compliant_count = 0
    noncompliant_examples: List[Dict[str, object]] = []
    missing_indent_count = 0

    for paragraph in paragraphs:
        actual_indent_cm = _resolve_indent_cm(paragraph)
        if actual_indent_cm is None:
            missing_indent_count += 1
        elif abs(actual_indent_cm - target_indent_cm) <= tolerance_cm:
            compliant_count += 1
            continue

        if len(noncompliant_examples) < 5:
            noncompliant_examples.append(
                {
                    "text": str(paragraph.text or "").strip()[:80],
                    "indent_cm": actual_indent_cm,
                }
            )

    compliant_ratio = compliant_count / total_count
    payload = {
        "body_paragraph_count": total_count,
        "compliant_paragraph_count": compliant_count,
        "compliant_ratio": round(compliant_ratio, 4),
        "target_indent_cm": target_indent_cm,
        "tolerance_cm": tolerance_cm,
        "required_ratio": min_ratio,
        "missing_indent_count": missing_indent_count,
        "noncompliant_examples": noncompliant_examples,
    }
    if compliant_ratio < min_ratio:
        raise AssertionError(
            "正文首行缩进不合规："
            f"目标 {target_indent_cm:.2f} cm，容差 ±{tolerance_cm:.2f} cm，"
            f"当前合规率 {compliant_ratio:.1%}，要求至少 {min_ratio:.1%}"
        )
    return (
        f"正文首行缩进合规，目标 {target_indent_cm:.2f} cm，当前合规率 {compliant_ratio:.1%}。",
        payload,
    )


def _extract_reference_years(paragraphs: List[str]) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    for text in paragraphs:
        line = str(text or "").strip()
        if not re.match(r"^\[\d+\]", line):
            continue
        years = re.findall(r"(19\d{2}|20\d{2})", line)
        year_value = int(years[-1]) if years else None
        results.append({"text": line, "year": year_value})
    return results


def _inspect_reference_recency(paragraphs: List[str], profile) -> tuple[str, Dict[str, object]]:
    merged_references, _ = _extract_reference_paragraphs(paragraphs)
    references = _extract_reference_years(merged_references)
    total_count = len(references)
    if total_count == 0:
        raise AssertionError("未识别到参考文献条目，无法验证近五年文献占比")

    current_year = datetime.now().year
    recent_window = max(1, int(5 if profile.references_recent_years_window is None else profile.references_recent_years_window))
    min_recent_ratio = float(1.0 if profile.references_min_recent_ratio is None else profile.references_min_recent_ratio)
    recent_start_year = current_year - recent_window + 1

    recent_count = 0
    unparsed_count = 0
    stale_examples: List[Dict[str, object]] = []

    for item in references:
        year_value = item["year"]
        if year_value is None:
            unparsed_count += 1
        elif year_value >= recent_start_year:
            recent_count += 1
            continue

        if len(stale_examples) < 5:
            stale_examples.append(
                {
                    "text": str(item["text"])[:120],
                    "year": year_value,
                }
            )

    recent_ratio = recent_count / total_count
    payload = {
        "reference_count": total_count,
        "recent_reference_count": recent_count,
        "recent_ratio": round(recent_ratio, 4),
        "recent_year_window": recent_window,
        "recent_year_start": recent_start_year,
        "recent_year_end": current_year,
        "required_recent_ratio": min_recent_ratio,
        "unparsed_year_count": unparsed_count,
        "stale_examples": stale_examples,
    }
    if recent_ratio < min_recent_ratio:
        raise AssertionError(
            "参考文献时效性不合规："
            f"近 {recent_window} 年（{recent_start_year}-{current_year}）文献占比 {recent_ratio:.1%}，"
            f"要求至少 {min_recent_ratio:.1%}"
        )
    return (
        f"近 {recent_window} 年参考文献占比合规，当前 {recent_ratio:.1%}。",
        payload,
    )

def _inspect_cover_metadata_complete(
    searchable_text_for_cover: str,
    profile,
    cover_metadata: Optional[Dict[str, str]],
) -> tuple[str, Dict[str, object]]:
    expected_fields = dict(getattr(profile, "required_cover_fields", {}) or {})
    provided = dict(cover_metadata or {})
    if not provided:
        return (
            "未提供封面元数据，跳过完整性硬校验。",
            {"required_fields": expected_fields, "provided_fields": {}, "available": False},
        )
    missing_labels: List[str] = []
    absent_in_doc: List[str] = []

    for key, label in expected_fields.items():
        value = str(provided.get(key, "") or "").strip()
        if not value:
            missing_labels.append(str(label))
            continue
        if value not in searchable_text_for_cover:
            absent_in_doc.append(f"{label}:{value}")

    payload = {
        "required_fields": expected_fields,
        "provided_fields": provided,
        "missing_labels": missing_labels,
        "absent_in_document": absent_in_doc,
    }
    if missing_labels or absent_in_doc:
        raise AssertionError(
            "封面元数据不完整："
            + "；".join(
                part
                for part in [
                    f"缺少字段 {','.join(missing_labels)}" if missing_labels else "",
                    f"文档中未找到 {','.join(absent_in_doc)}" if absent_in_doc else "",
                ]
                if part
            )
        )
    return ("封面元数据完整，所有必填字段均已落盘。", payload)

def _inspect_layout_template_source_locked(
    profile,
    layout_template_info: Optional[Dict[str, object]],
) -> tuple[str, Dict[str, object]]:
    payload = dict(layout_template_info or {})
    if not is_guokai_profile(profile):
        return ("非国开档案，跳过官方模板来源锁定校验。", {"available": False})
    if not payload:
        raise AssertionError("缺少模板真值来源报告，无法确认终稿是否使用官方模板。")
    if bool(payload.get("legacy_reference_sample_used", False)):
        raise AssertionError("终稿模板来源仍包含旧范文样本 guokai_reference_sample.docx。")
    if str(payload.get("layout_template_source", "") or "").strip().lower() != GUOKAI_OFFICIAL_TEMPLATE_NAME:
        raise AssertionError(
            "国开终稿模板真值来源不正确，"
            f"当前为 {payload.get('layout_template_source', '')}。"
        )
    return ("模板真值来源已锁定为国开官方同构模板。", payload)


def _inspect_official_template_baseline_locked(
    profile,
    layout_template_info: Optional[Dict[str, object]],
) -> tuple[str, Dict[str, object]]:
    payload = dict(layout_template_info or {})
    if not is_guokai_profile(profile):
        return ("非国开档案，跳过官方样式基线校验。", {"available": False})
    if not payload:
        raise AssertionError("缺少国开官方样式基线报告，无法确认终稿版式真值。")
    if not str(payload.get("official_baseline_docx", "") or "").strip():
        raise AssertionError("缺少外部国开官方样式文档路径。")
    if not bool(payload.get("official_template_baseline_check", False)):
        mismatches = ",".join(payload.get("official_template_baseline_mismatches", []) or [])
        raise AssertionError(
            "浠撳簱闀滃儚妯℃澘涓庡浗寮€瀹樻柟鏍峰紡鏂囨。涓嶄竴鑷达細"
            + (mismatches or "official_template_baseline_check_failed")
        )
    return ("国开官方样式基线已锁定，仓库镜像模板与外部官方文档结构一致。", payload)


def _inspect_format_contract(
    thesis_path: Path,
    format_contract: Optional[Dict[str, object]],
) -> tuple[str, Dict[str, object]]:
    if not format_contract:
        return ("未提供版式契约，跳过契约专项校验。", {"available": False, "skipped": True})
    report = verify_format_contract(thesis_path, format_contract)
    if not report.get("passed", False):
        raise AssertionError("版式契约未通过：" + "；".join(report.get("failures", []) or []))
    return ("封面、目录和参考文献版式契约校验通过。", report)


def _inspect_guet_format_baseline_locked(
    profile,
    guet_format_baseline_report: Optional[Dict[str, object]],
    layout_template_info: Optional[Dict[str, object]],
) -> tuple[str, Dict[str, object]]:
    payload = dict(guet_format_baseline_report or {})
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过桂电官方格式基线校验。", {"available": False})
    if not payload:
        payload = {
            "passed": bool(dict(layout_template_info or {}).get("guet_format_baseline_check", False)),
            "format_baseline_check": str(dict(layout_template_info or {}).get("format_baseline_check", "") or ""),
            "official_format_doc": str(dict(layout_template_info or {}).get("official_format_doc", "") or ""),
            "official_format_mirror_docx": str(dict(layout_template_info or {}).get("official_format_mirror_docx", "") or ""),
            "mismatched_fields": list(dict(layout_template_info or {}).get("guet_format_baseline_mismatches", []) or []),
        }
    if not str(payload.get("official_format_doc", "") or "").strip():
        raise AssertionError("缺少桂电建环官方格式 .doc 真值路径。")
    if not str(payload.get("official_format_mirror_docx", "") or "").strip():
        raise AssertionError("缺少桂电建环官方格式 .docx 镜像路径。")
    if not bool(payload.get("passed", False)):
        mismatches = ",".join(payload.get("mismatched_fields", []) or [])
        raise AssertionError("桂电建环官方格式基线未通过：" + (mismatches or "format_baseline_check_failed"))
    return ("桂电建环官方格式基线已锁定。", payload)


def _inspect_guet_cover_compliant(
    profile,
    searchable_text: str,
    cover_metadata: Optional[Dict[str, str]],
) -> tuple[str, Dict[str, object]]:
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过桂电封面专项校验。", {"available": False})
    metadata = dict(cover_metadata or {})
    required_values = {
        "document_title": "本科毕业设计（论文）",
        "title": str(metadata.get("thesis_title", "") or ""),
        "student_id": str(metadata.get("student_id", "") or ""),
        "student_name": str(metadata.get("student_name", "") or ""),
        "college": str(metadata.get("college", "") or getattr(profile, "thesis_college_default", "") or ""),
        "major": str(metadata.get("major", "") or getattr(profile, "major_scope_name", "") or ""),
        "advisor": str(metadata.get("advisor", "") or ""),
    }
    missing = [key for key, value in required_values.items() if value and value not in searchable_text]
    if missing:
        raise AssertionError("桂电封面缺少关键字段：" + ",".join(missing))
    return ("桂电封面关键字段完整。", {"required_values": required_values, "missing": missing})


def _inspect_guet_front_matter_order(paragraphs: List[str], profile) -> tuple[str, Dict[str, object]]:
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过桂电前置页顺序校验。", {"available": False})
    compact_items = [_compact_text(item) for item in paragraphs]
    targets = {
        "abstract_cn": ("摘要",),
        "abstract_en": ("abstract",),
        "toc": ("目录",),
    }
    positions: Dict[str, int] = {}
    for key, candidates in targets.items():
        for index, text in enumerate(compact_items):
            lowered = text.lower()
            if key == "abstract_cn":
                matched = lowered == "摘要"
            elif key == "abstract_en":
                matched = lowered == "abstract"
            elif key == "toc":
                matched = lowered == "目录"
            else:
                matched = any(candidate in lowered for candidate in candidates)
            if matched:
                positions[key] = index
                break
    missing = [key for key in ("abstract_cn", "abstract_en", "toc") if key not in positions]
    if missing:
        raise AssertionError("桂电前置页缺少：" + ",".join(missing))
    if not (positions["abstract_cn"] < positions["abstract_en"] < positions["toc"]):
        raise AssertionError(f"桂电前置页顺序错误：{positions}")
    return ("桂电前置页顺序为中文摘要、英文摘要、目录。", positions)


def _inspect_guet_abstract_pages(paragraphs: List[str], profile) -> tuple[str, Dict[str, object]]:
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过桂电摘要页专项校验。", {"available": False})
    compact_text = "\n".join(_compact_text(item) for item in paragraphs)
    lowered = compact_text.lower()
    checks = {
        "abstract_title": "摘要" in compact_text,
        "keywords": "关键词" in compact_text,
        "english_abstract": "abstract" in lowered,
        "english_keywords": "keywords" in lowered or "key words" in lowered,
    }
    failed = [key for key, passed in checks.items() if not passed]
    if failed:
        raise AssertionError("桂电摘要页缺少关键内容：" + ",".join(failed))
    return ("桂电中英文摘要页关键内容完整。", checks)


def _inspect_guet_cover_table_shape(thesis_path: Path, profile) -> tuple[str, Dict[str, object]]:
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过桂电封面表格结构校验。", {"available": False})
    return _inspect_guet_cover_skeleton(thesis_path, profile)


def _guet_cover_signature(docx_path: Path) -> Dict[str, object]:
    with zipfile.ZipFile(docx_path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    body = root.find("w:body", namespaces=WORD_NS)
    children = list(body) if body is not None else []
    nodes: List[Dict[str, object]] = []
    tables: List[Dict[str, object]] = []
    for child in children[:16]:
        tag = child.tag.rsplit("}", 1)[-1]
        text = "".join(child.xpath(".//w:t/text()", namespaces=WORD_NS)).strip()
        item: Dict[str, object] = {"tag": tag, "text": text}
        if tag == "tbl":
            widths: List[List[int]] = []
            texts: List[List[str]] = []
            for row in child.xpath("./w:tr", namespaces=WORD_NS):
                row_widths: List[int] = []
                row_texts: List[str] = []
                for cell in row.xpath("./w:tc", namespaces=WORD_NS):
                    width = cell.xpath("./w:tcPr/w:tcW/@w:w", namespaces=WORD_NS)
                    row_widths.append(int(width[0]) if width and re.fullmatch(r"\d+", width[0]) else 0)
                    row_texts.append("".join(cell.xpath(".//w:t/text()", namespaces=WORD_NS)).strip())
                widths.append(row_widths)
                texts.append(row_texts)
            item["shape"] = (len(widths), max((len(row) for row in widths), default=0))
            item["widths"] = widths
            item["texts"] = texts
            tables.append(item)
        nodes.append(item)
    return {"nodes": nodes, "tables": tables}


def _widths_close(actual: List[int], expected: List[int], tolerance: int = 120) -> bool:
    return len(actual) == len(expected) and all(
        abs(int(actual_width) - int(expected_width)) <= tolerance
        for actual_width, expected_width in zip(actual, expected)
    )


def _inspect_guet_cover_skeleton(thesis_path: Path, profile) -> tuple[str, Dict[str, object]]:
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过桂电封面骨架校验。", {"available": False})
    official_path = get_guet_official_format_mirror_path(profile=profile)
    if not official_path.exists():
        raise AssertionError(f"桂电官方格式镜像不存在，无法校验封面骨架：{official_path}")

    generated = _guet_cover_signature(thesis_path)
    official = _guet_cover_signature(official_path)
    generated_tables = list(generated.get("tables", []) or [])
    official_tables = list(official.get("tables", []) or [])
    payload = {
        "official_mirror": str(official_path),
        "generated_tables": generated_tables[:2],
        "official_tables": official_tables[:2],
    }
    if len(generated_tables) < 2 or len(official_tables) < 2:
        raise AssertionError("桂电封面缺少题目表格或学生信息表格，无法按官方骨架验收。")
    if generated_tables[0].get("shape") != official_tables[0].get("shape") or generated_tables[0].get("shape") != (2, 2):
        raise AssertionError(f"桂电题目表格必须为官方 2 行 2 列，当前为 {generated_tables[0].get('shape')}。")
    if generated_tables[1].get("shape") != official_tables[1].get("shape") or generated_tables[1].get("shape") != (6, 3):
        raise AssertionError(f"桂电学生信息表格必须为官方 6 行 3 列，当前为 {generated_tables[1].get('shape')}。")

    if not _widths_close(generated_tables[0]["widths"][0], official_tables[0]["widths"][0]):
        raise AssertionError(f"桂电题目表格列宽偏离官方骨架：{generated_tables[0]['widths'][0]} != {official_tables[0]['widths'][0]}")
    for row_index, (actual_row, expected_row) in enumerate(zip(generated_tables[1]["widths"], official_tables[1]["widths"])):
        if not _widths_close(actual_row, expected_row):
            raise AssertionError(f"桂电学生信息表格第 {row_index + 1} 行列宽偏离官方骨架：{actual_row} != {expected_row}")

    generated_nodes = list(generated.get("nodes", []) or [])
    official_nodes = list(official.get("nodes", []) or [])
    generated_first_table_index = next((index for index, node in enumerate(generated_nodes) if node.get("tag") == "tbl"), -1)
    official_first_table_index = next((index for index, node in enumerate(official_nodes) if node.get("tag") == "tbl"), -1)
    if generated_first_table_index != official_first_table_index:
        raise AssertionError(f"桂电封面首个表格位置偏离官方骨架：{generated_first_table_index} != {official_first_table_index}")

    labels = [row[0] for row in generated_tables[1].get("texts", []) if row]
    required_labels = ["学号", "姓名", "学院", "专业", "指导教师", "指导教师职称"]
    missing_labels = [label for label in required_labels if label not in labels]
    if missing_labels:
        raise AssertionError("桂电封面字段标签不完整或被拆行：" + ",".join(missing_labels))

    return ("桂电封面结构、表格列宽、字段标签均与官方镜像骨架一致。", payload)


def _inspect_guet_no_extra_cover_lines_before_abstract(thesis_path: Path, profile) -> tuple[str, Dict[str, object]]:
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过摘要前冗余封面字段校验。", {"available": False})
    document = Document(str(thesis_path))
    texts = [str(paragraph.text or "").strip() for paragraph in document.paragraphs if str(paragraph.text or "").strip()]
    abstract_index = next((index for index, text in enumerate(texts) if _compact_text(text) in {"摘要", "摘要"}), len(texts))
    front_texts = texts[:abstract_index]
    forbidden = [
        text for text in front_texts
        if text.startswith(("分部/学院", "分校：", "学习中心"))
    ]
    if forbidden:
        raise AssertionError("桂电摘要页前混入了非本校封面字段：" + "；".join(forbidden[:3]))
    return ("摘要页前未发现国开式分部/分校/学习中心冗余字段。", {"front_texts": front_texts[:12]})


def _inspect_guet_toc_separate_from_body(
    profile,
    render_validation: Optional[Dict[str, object]],
) -> tuple[str, Dict[str, object]]:
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过目录正文分页专项校验。", {"available": False})
    pages = list((render_validation or {}).get("page_metrics", []) or [])
    toc_title_key = _compact_text(str(getattr(profile, "toc_title", "") or "目录"))
    offending_pages: List[Dict[str, object]] = []
    for page in pages:
        lines = [str(line or "").strip() for line in list(page.get("lines", []) or [])]
        compact_lines = [_compact_text(line) for line in lines]
        has_toc = any(line == toc_title_key or line == "目录" for line in compact_lines)
        if not has_toc:
            continue
        body_heading_lines = [
            line for line in lines
            if line in {"引言", "绪论", "前言"}
            or (re.match(r"^\d+\s{1,}[\u4e00-\u9fa5A-Za-z]", line) and "." not in line and "\t" not in line)
        ]
        if body_heading_lines:
            offending_pages.append(
                {
                    "page_number": page.get("page_number"),
                    "body_heading_lines": body_heading_lines[:5],
                    "lines": lines[:12],
                }
            )
    if offending_pages:
        raise AssertionError("桂电目录页与正文挤在同一渲染页，目录后未可靠分页。")
    return ("目录页与正文页在渲染结果中已分离。", {"checked_page_count": len(pages)})


def _inspect_guet_reference_font_size(thesis_path: Path, profile) -> tuple[str, Dict[str, object]]:
    if not is_guet_building_environment_profile(profile):
        return ("非桂电建环档案，跳过桂电参考文献字号专项校验。", {"available": False})
    target_size = float(getattr(profile, "references_body_font_size_pt", 10.5) or 10.5)
    document = Document(str(thesis_path))
    samples: List[Dict[str, object]] = []
    for paragraph in document.paragraphs:
        text = str(paragraph.text or "").strip()
        if not re.match(r"^\[\d+\]", text):
            continue
        run = paragraph.runs[0] if paragraph.runs else None
        size = float(run.font.size.pt) if run is not None and run.font.size is not None else None
        samples.append({"text": text[:100], "size": size})
        if len(samples) >= 8:
            break
    if not samples:
        raise AssertionError("未识别到可校验的参考文献段落。")
    bad = [item for item in samples if item.get("size") != target_size]
    if bad:
        raise AssertionError(f"桂电参考文献字号不符合五号要求，目标 {target_size}pt。")
    return ("桂电参考文献正文为五号字体。", {"target_size": target_size, "samples": samples})


def _inspect_guet_reference_count(
    reference_count: int,
    references: List[str],
    min_count: int,
    min_english_count: int,
) -> tuple[str, Dict[str, object]]:
    english_count = sum(1 for item in references if re.search(r"[A-Za-z]{3,}", str(item or "")))
    payload = {
        "reference_count": reference_count,
        "min_reference_count": min_count,
        "english_reference_count": english_count,
        "min_english_reference_count": min_english_count,
    }
    if reference_count < min_count:
        raise AssertionError(f"桂电参考文献不足 {min_count} 篇，当前 {reference_count} 篇。")
    if english_count < min_english_count:
        raise AssertionError(f"桂电英文参考文献不足 {min_english_count} 篇，当前 {english_count} 篇。")
    return ("桂电参考文献数量与英文文献数量达标。", payload)


def _inspect_reference_no_duplicates(paragraphs: List[str]) -> tuple[str, Dict[str, object]]:
    references, _ = _extract_reference_paragraphs(paragraphs)
    normalized, pool_result = normalize_reference_lines(references)
    payload = {
        "reference_count": len(references),
        "normalized_count": len(normalized),
        "duplicate_count": pool_result.duplicate_count,
    }
    if len(normalized) != len(references):
        raise AssertionError(
            f"参考文献存在重复，原始 {len(references)} 条，去重后 {len(normalized)} 条。"
        )
    return ("参考文献去重校验通过。", payload)


def _inspect_reference_domestic_chinese_only(paragraphs: List[str], profile) -> tuple[str, Dict[str, object]]:
    """国开正文参考文献只保留可识别的中文国内来源。

    题名和作者中的连续拉丁字母会触发阻断，GB/T 类型标记和编号本身
    不计入检查；该规则用于防止英文文献混入用户已经确认的中文文献要求。
    """
    policy = dict(getattr(profile, "reference_policy", {}) or {})
    if not bool(policy.get("domestic_chinese_only", False)):
        return ("未启用中文国内参考文献硬校验。", {"enforced": False})
    references, _ = _extract_reference_paragraphs(paragraphs)
    allowed = {"J", "M", "R", "S", "Z", "D", "EB", "OL", "EB/OL", "GB/T"}
    offenders = []
    for line in references:
        cleaned = re.sub(r"[(?:d+|J|M|R|S|Z|D|EB/OL|GB/T)]", "", line)
        cleaned = re.sub(r"(?:EB/OL|GB/T|DOI|ISBN)", "", cleaned, flags=re.IGNORECASE)
        if re.search(r"[A-Za-z]{3,}", cleaned):
            offenders.append(line[:160])
    payload = {"enforced": True, "reference_count": len(references), "offenders": offenders[:5]}
    if offenders:
        raise AssertionError("参考文献包含英文作者、题名或来源：" + "；".join(offenders[:3]))
    return ("参考文献均符合中文国内来源规则。", payload)


def _inspect_reference_layout(thesis_path: Path, profile) -> tuple[str, Dict[str, object]]:
    """检查谢凤丽样稿采用的参考文献字体、字号、行距和缩进。"""
    document = Document(str(thesis_path))
    start = next((i for i, p in enumerate(document.paragraphs) if _is_reference_heading_text(p.text)), None)
    if start is None:
        raise AssertionError("未检测到参考文献标题，无法检查参考文献版式。")
    checked = 0
    failures = []
    expected_size = float(getattr(profile, "references_body_font_size_pt", 12.0) or 12.0)
    expected_east_asia = str(getattr(profile, "references_font_east_asia", "宋体") or "宋体")
    for paragraph in document.paragraphs[start + 1:]:
        text = str(paragraph.text or "").strip()
        if not text:
            continue
        if not re.match(r"^\[\d+\]", text):
            if checked:
                break
            continue
        checked += 1
        fmt = paragraph.paragraph_format
        left = fmt.left_indent.cm if fmt.left_indent is not None else 0.0
        first = fmt.first_line_indent.cm if fmt.first_line_indent is not None else 0.0
        if abs(left) > 0.05 or abs(first) > 0.05:
            failures.append(f"缩进:{text[:30]}")
        if fmt.line_spacing is not None and isinstance(fmt.line_spacing, float) and abs(fmt.line_spacing - 1.5) > 0.05:
            failures.append(f"行距:{text[:30]}")
        for run in paragraph.runs:
            if run.font.size is not None and abs(run.font.size.pt - expected_size) > 0.1:
                failures.append(f"字号:{text[:30]}")
            if run.bold:
                failures.append(f"加粗:{text[:30]}")
            rpr = run._element.rPr
            east_asia = rpr.rFonts.get("{%s}eastAsia" % WORD_NS["w"]) if rpr is not None and rpr.rFonts is not None else ""
            if east_asia and east_asia != expected_east_asia:
                failures.append(f"字体:{text[:30]}")
    if checked == 0:
        raise AssertionError("未检测到编号参考文献条目。")
    if failures:
        raise AssertionError("参考文献版式不符合固定样稿规则：" + "；".join(failures[:5]))
    return ("参考文献字体、字号、行距和缩进符合固定样稿规则。", {"checked_count": checked})

def _inspect_reference_only_cited_items(
    paragraphs: List[str],
    *,
    enforce: bool,
    used_citation_ids: Optional[List[str]] = None,
) -> tuple[str, Dict[str, object]]:
    if not enforce:
        return (
            "当前未启用‘仅保留正文已引用文献’硬校验。",
            {"enforced": False},
        )

    body_paragraphs, references, _ = _split_body_and_reference_paragraphs(paragraphs)
    cited_numbers = sorted(extract_used_reference_numbers(body_paragraphs))
    expected_numbers = list(range(1, len(references) + 1))
    payload = {
        "enforced": True,
        "cited_numbers": cited_numbers,
        "expected_numbers": expected_numbers,
        "used_citation_id_count": len(used_citation_ids or []),
    }
    if not cited_numbers:
        raise AssertionError("正文未检测到参考文献序号引用。")
    if cited_numbers != expected_numbers:
        raise AssertionError(
            f"正文引用序号与参考文献页不一致：正文 {cited_numbers}，参考文献应为 {expected_numbers}。"
        )
    return ("正文引用与参考文献列表一一对应。", payload)

def _inspect_reference_heading_unique(paragraphs: List[str]) -> tuple[str, Dict[str, object]]:
    _, _, heading_count = _split_body_and_reference_paragraphs(paragraphs)
    payload = {"reference_heading_count": heading_count}
    if heading_count != 1:
        raise AssertionError(f"参考文献标题数量异常，当前检测到 {heading_count} 个。")
    return ("参考文献标题数量唯一。", payload)


def _inspect_reference_page_no_source_note(paragraphs: List[str]) -> tuple[str, Dict[str, object]]:
    reference_index = next(
        (index for index, text in enumerate(paragraphs) if _is_reference_heading_text(text)),
        None,
    )
    if reference_index is None:
        raise AssertionError("未检测到参考文献标题。")

    for raw in paragraphs[reference_index + 1:]:
        text = str(raw or "").strip()
        if not text:
            continue
        if re.match(r"^\[\d+\]", text):
            return (
                "参考文献标题后首条内容为正式编号文献条目。",
                {"first_reference_line": text[:120]},
            )
        raise AssertionError(f"参考文献标题后出现非编号说明文本：{text[:120]}")
    raise AssertionError("参考文献标题后未检测到正式文献条目。")


def _inspect_no_visible_generation_note(searchable_text: str) -> tuple[str, Dict[str, object]]:
    markers = [
        "生成说明",
        "参考文献来源",
        "参考文献主要来源于用户提供材料",
        "参考文献主要来源于topic_lit_finder检索与全自动抓取候选结果",
        "参考文献来源：全自动抓取",
        "本次使用用户提供文献与参考内容生成",
        "本次使用topic_lit_finder检索与全自动抓取流程生成",
        "本次使用全自动抓取流程生成",
        "topic_lit_finder",
        "全自动抓取",
        "按正文引用顺序列示",
        "近五年中文研究成果与政策文件为主",
    ]
    matched = [marker for marker in markers if marker and marker in searchable_text]
    if matched:
        raise AssertionError("文档可见内容仍包含系统说明文本：" + " | ".join(matched[:5]))
    return ("文档可见内容未检测到系统说明文本。", {"matched_markers": []})


def _inspect_body_citation_superscript_compliant(thesis_path: Path) -> tuple[str, Dict[str, object]]:
    document = Document(str(thesis_path))
    body_started = False
    citation_run_count = 0
    bad_examples: List[Dict[str, object]] = []

    for paragraph in document.paragraphs:
        text = str(paragraph.text or "").strip()
        compact_text = _compact_text(text)
        if not compact_text:
            continue
        if _is_reference_heading_text(compact_text):
            break
        if _looks_like_body_heading(compact_text):
            body_started = True
            continue
        if not body_started:
            continue

        for run in paragraph.runs:
            run_text = str(run.text or "")
            matches = re.findall(r"\[\d+(?:-\d+)?\]", run_text)
            if not matches:
                continue
            citation_run_count += len(matches)
            if run.font.superscript is True:
                continue
            if len(bad_examples) < 5:
                bad_examples.append(
                    {
                        "paragraph": text[:120],
                        "run_text": run_text[:60],
                    }
                )

    payload = {
        "citation_run_count": citation_run_count,
        "bad_examples": bad_examples,
    }
    if citation_run_count == 0:
        return ("正文未检测到引用序号 run，跳过上标校验。", payload)
    if bad_examples:
        raise AssertionError("正文引用序号未使用右上角上标格式。")
    return ("正文引用序号均为右上角上标。", payload)

def _inspect_style_lint_passed(style_lint_report: Optional[Dict[str, object]]) -> tuple[str, Dict[str, object]]:
    report = dict(style_lint_report or {})
    if not report:
        raise AssertionError("缺少 style lint 报告。")
    if report.get("gating_enabled") is False:
        return ("style lint 已生成，但当前修订类型不启用硬门禁。", report)
    if not bool(report.get("passed", False)):
        raise AssertionError("style lint 未通过，请查看 style_lint_report.json。")
    return ("style lint 校验通过。", report)


def _inspect_toc_visible_matches_body(
    thesis_path: Path,
    *,
    school_profile: object,
    finalization_report: Optional[Dict[str, object]] = None,
) -> tuple[str, Dict[str, object]]:
    finalization = dict(finalization_report or {})
    included_front_matter_titles = [
        str(item or "").strip()
        for item in list(finalization.get("included_front_matter_titles_in_toc") or [])
        if str(item or "").strip()
    ]
    expected_entries = list(
        (
            dict(finalization.get("toc_sync", {}) or {}).get("entries", [])
            if finalization
            else []
        )
        or []
    )
    alignment = inspect_visible_toc_alignment(
        thesis_path,
        school_profile=school_profile,
        expected_entries=expected_entries or None,
        include_front_matter_titles_in_toc=included_front_matter_titles,
    )
    if not alignment.get("available", False):
        raise AssertionError(
            "可见目录同步校验不可用，未取得真实分页结果；请启用 WPS COM 或配置 LibreOffice："
            f"{alignment.get('reason', 'unknown')}"
        )
    if not alignment.get("passed", False):
        raise AssertionError("目录可见内容与最终正文标题或页码不一致。")
    return ("目录可见内容与正文标题和页码一致。", alignment)


def _inspect_heading_has_body_content(thesis_path: Path) -> tuple[str, Dict[str, object]]:
    document = Document(str(thesis_path))
    paragraphs = list(document.paragraphs)
    failures: List[Dict[str, object]] = []

    for index, paragraph in enumerate(paragraphs):
        current_level = _infer_heading_level(paragraph)
        heading_text = str(paragraph.text or "").strip()
        if current_level is None or not heading_text or _is_front_matter_heading(heading_text):
            continue
        if _is_reference_heading_text(heading_text):
            break

        next_boundary = len(paragraphs)
        for probe_index in range(index + 1, len(paragraphs)):
            probe_level = _infer_heading_level(paragraphs[probe_index])
            if probe_level is not None and probe_level <= current_level:
                next_boundary = probe_index
                break

        first_meaningful_kind = ""
        has_body = False
        child_titles: List[str] = []
        for candidate in paragraphs[index + 1:next_boundary]:
            text = str(candidate.text or "").strip()
            if not text:
                continue
            candidate_level = _infer_heading_level(candidate)
            if candidate_level is not None and candidate_level > current_level:
                child_titles.append(text)
                if not first_meaningful_kind:
                    first_meaningful_kind = "child_heading"
                continue
            if _is_substantive_body_paragraph(candidate):
                has_body = True
                if not first_meaningful_kind:
                    first_meaningful_kind = "body"
                if first_meaningful_kind == "body":
                    break

        if has_body:
            continue
        if child_titles:
            continue
        failures.append(
            {
                "heading": heading_text,
                "issue": "no_body",
                "child_titles": child_titles[:5],
            }
        )
        if len(failures) >= 5:
            break

    if failures:
        raise AssertionError("检测到标题后缺少正文内容。")
    return ("所有标题后均有正文承接。", {"failure_count": 0, "examples": []})


def _inspect_citation_density_compliant(paragraphs: List[str]) -> tuple[str, Dict[str, object]]:
    body_paragraphs, _, _ = _split_body_and_reference_paragraphs(paragraphs)
    issue_examples: List[Dict[str, object]] = []
    sentence_pattern = re.compile(r"[^。！？；]*[。！？；]?")
    cluster_pattern = re.compile(r"(?:\[\d+(?:-\d+)?\])+")
    single_pattern = re.compile(r"\[\d+(?:-\d+)?\]")

    for paragraph in body_paragraphs:
        text = str(paragraph or "").strip()
        if not text or _looks_like_body_heading(text):
            continue
        if text.startswith(("资料来源：", "数据来源：")):
            # 跨年表格需要列全数据出处，不属于正文单句论述堆叠。
            continue
        for sentence in sentence_pattern.findall(text):
            stripped = sentence.strip()
            if not stripped:
                continue
            clusters = list(cluster_pattern.finditer(stripped))
            if not clusters:
                continue
            citation_group_count = len(clusters)
            citation_item_count = sum(len(single_pattern.findall(item.group(0))) for item in clusters)
            if citation_group_count <= 1 and citation_item_count <= 1:
                continue
            issue_examples.append(
                {
                    "sentence": stripped[:160],
                    "citation_group_count": citation_group_count,
                    "citation_item_count": citation_item_count,
                }
            )
            if len(issue_examples) >= 5:
                break
        if len(issue_examples) >= 5:
            break

    if issue_examples:
        raise AssertionError("正文存在单句堆叠多个引用的问题。")
    return ("正文引用密度合规，未检测到单句多重引用堆叠。", {"issue_count": 0, "examples": []})


def _inspect_proposal_alignment_compliant(
    finalization_report: Optional[Dict[str, object]],
) -> tuple[str, Dict[str, object]]:
    finalization = dict(finalization_report or {})
    if not finalization:
        return ("未提供终稿收口报告，跳过开题一致性硬校验。", {"available": False})
    proposal_alignment = dict(finalization.get("proposal_alignment", {}) or {})
    if not proposal_alignment:
        raise AssertionError("缺少开题一致性校验结果。")
    if not proposal_alignment.get("available", False):
        return ("未检测到对应开题报告，跳过开题一致性硬校验。", proposal_alignment)
    if not bool(proposal_alignment.get("passed", False)):
        raise AssertionError("论文题目或研究对象与开题报告不一致。")
    return ("论文与开题报告题目一致。", proposal_alignment)


def _inspect_toc_result_error_absent(paragraphs: List[str]) -> tuple[str, Dict[str, object]]:
    error_markers = (
        "错误!未定义书签",
        "错误！未定义书签",
        "Error! Bookmark not defined",
        "Error! No table of contents entries found",
    )
    matched_lines = [
        str(paragraph or "").strip()
        for paragraph in paragraphs or []
        if any(marker in str(paragraph or "") for marker in error_markers)
    ]
    if matched_lines:
        raise AssertionError("目录结果存在错误文本：" + " | ".join(matched_lines[:3]))
    return ("目录结果未检测到书签错误文本。", {"matched_lines": []})

def _normalize_render_validation_payload(render_validation: Optional[Dict[str, object]]) -> Dict[str, object]:
    return dict(render_validation or {})


def _inspect_render_validation_required(
    thesis_path: Path,
    render_validation: Optional[Dict[str, object]],
) -> tuple[str, Dict[str, object]]:
    payload = _normalize_render_validation_payload(render_validation)
    if not payload:
        try:
            validation = validate_blank_numbered_pages(thesis_path)
        except Exception as exc:
            raise AssertionError(f"缺少 render_validation 报告，且即时渲染校验失败：{type(exc).__name__}: {exc}") from exc
        payload = render_validation_to_payload(validation)
    if not bool(payload.get("available", False)):
        raise AssertionError("render_validation.available != true，终稿未完成渲染级验收。")
    return ("render_validation 已生成且可用。", payload)


def _inspect_blank_numbered_page_absent(
    thesis_path: Path,
    *,
    render_validation: Optional[Dict[str, object]] = None,
) -> tuple[str, Dict[str, object]]:
    payload = _normalize_render_validation_payload(render_validation)
    if not payload:
        try:
            validation = validate_blank_numbered_pages(thesis_path)
        except Exception as exc:
            raise AssertionError(f"渲染级空白页检测失败：{type(exc).__name__}: {exc}") from exc
        payload = render_validation_to_payload(validation)
    if not bool(payload.get("available", False)):
        raise AssertionError(
            "渲染级空白页检测不可用，未取得真实 PDF 分页；请启用 WPS COM 或配置 LibreOffice："
            + str(payload.get("message", "未返回渲染器错误信息。"))
        )
    if not bool(payload.get("passed", False)):
        raise AssertionError(str(payload.get("message", "检测到空白编号页。")))
    return (str(payload.get("message", "未检测到空白编号页。")), payload)


def _inspect_page_margins(thesis_path: Path, profile) -> tuple[str, Dict[str, object]]:
    document = Document(str(thesis_path))
    if not document.sections:
        raise AssertionError("未检测到任何分节，无法校验页边距")
    tolerance_cm = 0.05

    layout_source = "profile"
    template_targets: List[Dict[str, float]] = []
    if is_guokai_profile(profile):
        try:
            template_doc = Document(str(get_guokai_official_template_path()))
            if template_doc.sections:
                layout_source = "guokai_official_template"
                template_front = template_doc.sections[0]
                template_body = template_doc.sections[-1]
                for index in range(len(document.sections)):
                    template_section = template_body if len(document.sections) > 1 and index == len(document.sections) - 1 else template_front
                    template_targets.append(
                        {
                            "top": round(float(template_section.top_margin.cm), 2),
                            "bottom": round(float(template_section.bottom_margin.cm), 2),
                            "left": round(float(template_section.left_margin.cm), 2),
                            "right": round(float(template_section.right_margin.cm), 2),
                        }
                    )
        except Exception:
            template_targets = []

    if not template_targets:
        template_targets = [
            {
                "top": float(getattr(profile, "page_margin_top_cm", 2.6) or 2.6),
                "bottom": float(getattr(profile, "page_margin_bottom_cm", 2.6) or 2.6),
                "left": float(getattr(profile, "page_margin_left_cm", 3.0) or 3.0),
                "right": float(getattr(profile, "page_margin_right_cm", 3.0) or 3.0),
            }
            for _ in document.sections
        ]
    samples = []
    for index, section in enumerate(document.sections, start=1):
        target = template_targets[index - 1]
        actual = {
            "top": round(float(section.top_margin.cm), 2),
            "bottom": round(float(section.bottom_margin.cm), 2),
            "left": round(float(section.left_margin.cm), 2),
            "right": round(float(section.right_margin.cm), 2),
        }
        if is_guokai_profile(profile) and len(document.sections) > 1 and index == 1:
            samples.append(
                {
                    "section_index": index,
                    "actual": actual,
                    "target": target,
                    "skipped": True,
                    "reason": "cover_section_uses_attachment4_visual_layout",
                }
            )
            continue
        samples.append({"section_index": index, "actual": actual, "target": target})
        for key, expected in target.items():
            if abs(actual[key] - expected) > tolerance_cm:
                raise AssertionError(f"页边距不合规：第 {index} 节 {key}={actual[key]}cm，要求 {expected}cm")
    return ("页边距校验通过。", {"target_cm": template_targets, "sections": samples, "source": layout_source})


def _resolve_paragraph_line_spacing_pt(paragraph) -> Optional[float]:
    candidates = []
    if paragraph.paragraph_format.line_spacing is not None:
        candidates.append((paragraph.paragraph_format.line_spacing_rule, paragraph.paragraph_format.line_spacing))
    style = getattr(paragraph, "style", None)
    visited_style_ids = set()
    while style is not None:
        style_id = getattr(style, "style_id", None)
        if style_id in visited_style_ids:
            break
        if style_id is not None:
            visited_style_ids.add(style_id)
        if style.paragraph_format.line_spacing is not None:
            candidates.append((style.paragraph_format.line_spacing_rule, style.paragraph_format.line_spacing))
            break
        style = getattr(style, "base_style", None)

    for rule, spacing in candidates:
        if spacing is None:
            continue
        if rule == 4 and hasattr(spacing, "pt"):
            return float(spacing.pt)
        if hasattr(spacing, "pt"):
            return float(spacing.pt)
    return None


def _inspect_body_line_spacing(thesis_path: Path, profile) -> tuple[str, Dict[str, object]]:
    document = Document(str(thesis_path))
    paragraphs = _collect_body_paragraphs_for_indent(document)
    if not paragraphs:
        raise AssertionError("未识别到可校验的正文段落，无法验证行距")

    target_mode = str(getattr(profile, "body_line_spacing_mode", "multiple") or "multiple").strip().lower()
    target_exact_pt = float(getattr(profile, "body_line_spacing_exact_pt", 20.0) or 20.0)
    tolerance_pt = 0.6
    matched = 0
    inspected = 0
    samples = []
    for paragraph in paragraphs:
        line_spacing_pt = _resolve_paragraph_line_spacing_pt(paragraph)
        if line_spacing_pt is None:
            continue
        inspected += 1
        if abs(line_spacing_pt - target_exact_pt) <= tolerance_pt:
            matched += 1
            continue
        if len(samples) < 5:
            samples.append({"text": str(paragraph.text or "").strip()[:80], "line_spacing_pt": round(line_spacing_pt, 2)})
    if target_mode == "exact" and inspected > 0 and matched / inspected < 0.8:
        raise AssertionError(f"正文固定行距不合规：目标 {target_exact_pt}pt，当前合规率仅 {matched}/{inspected}")
    return (
        "正文行距校验通过。",
        {"target_mode": target_mode, "target_exact_pt": target_exact_pt, "inspected": inspected, "matched": matched, "samples": samples},
    )


def _extract_english_abstract_word_count(paragraphs: List[str]) -> int:
    collecting = False
    parts: List[str] = []
    for text in paragraphs:
        stripped = str(text or "").strip()
        if not stripped:
            continue
        if stripped.lower() == "abstract":
            collecting = True
            continue
        if not collecting:
            continue
        normalized = _compact_text(stripped).lower()
        if normalized.startswith("keywords") or normalized in {"目录", "目次", "目錄", "正文", "引言", "绪论"}:
            break
        parts.append(stripped)
    return len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)?", " ".join(parts)))


def _inspect_english_abstract(paragraphs: List[str], *, required: bool, min_words: int) -> tuple[str, Dict[str, object]]:
    word_count = _extract_english_abstract_word_count(paragraphs)
    if required and word_count <= 0:
        raise AssertionError("未检测到英文摘要")
    if min_words > 0 and word_count < min_words:
        raise AssertionError(f"英文摘要词数不足，要求至少 {min_words} 词，当前仅 {word_count} 词")
    return ("英文摘要校验通过。", {"word_count": word_count, "required": required, "min_words": min_words})


def _inspect_acknowledgement(searchable_text: str, *, required: bool, advisor_name: str = "") -> tuple[str, Dict[str, object]]:
    normalized_text = str(searchable_text or "")
    compact_text = _compact_text(normalized_text)
    has_ack_title = any(marker in compact_text for marker in ("致谢", "谢辞"))
    if required and not has_ack_title:
        raise AssertionError("未检测到谢辞标题")
    if required and advisor_name and advisor_name not in normalized_text:
        raise AssertionError("谢辞中未包含指导教师姓名")
    return ("谢辞校验通过。", {"has_acknowledgement": has_ack_title, "advisor_name": advisor_name})


def _inspect_english_reference_count(references: List[str], min_count: int) -> tuple[str, Dict[str, object]]:
    english_count = sum(1 for item in references if re.search(r"[A-Za-z]{3,}", str(item or "")))
    if english_count < min_count:
        raise AssertionError(f"英文参考文献数量不足，要求至少 {min_count} 条，当前仅 {english_count} 条")
    return ("英文参考文献数量校验通过。", {"english_reference_count": english_count, "min_count": min_count})


def _inspect_page_number_formats(thesis_path: Path, *, toc_format: str = "", body_format: str = "") -> tuple[str, Dict[str, object]]:
    formats: List[str] = []
    with zipfile.ZipFile(thesis_path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
        section_nodes = root.xpath("//w:sectPr", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"})
        for section_node in section_nodes:
            page_number_node = section_node.find("w:pgNumType", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"})
            if page_number_node is None:
                formats.append("")
                continue
            page_format = page_number_node.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}fmt", "") or ""
            formats.append(page_format or "decimal")
    if toc_format and toc_format not in formats:
        raise AssertionError(f"未检测到目录页码格式 {toc_format}")
    if body_format and body_format not in formats:
        raise AssertionError(f"未检测到正文页码格式 {body_format}")
    return ("页码格式校验通过。", {"section_page_number_formats": formats, "toc_format": toc_format, "body_format": body_format})


def _inspect_header_image(thesis_path: Path, *, required: bool) -> tuple[str, Dict[str, object]]:
    header_drawing_count = 0
    with zipfile.ZipFile(thesis_path) as archive:
        for member_name in archive.namelist():
            if not re.fullmatch(r"word/header\d+\.xml", member_name):
                continue
            root = etree.fromstring(archive.read(member_name))
            header_drawing_count += len(root.xpath("//w:drawing", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}))
    if required and header_drawing_count <= 0:
        raise AssertionError("未检测到页眉图片")
    return ("页眉图片校验通过。", {"header_drawing_count": header_drawing_count, "required": required})


def _paragraph_has_page_break(node) -> bool:
    for break_node in node.xpath(".//w:br", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}):
        break_type = str(
            break_node.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type", "") or ""
        ).strip()
        if break_type in {"", "page"}:
            return True
    return False


def _paragraph_has_section_break(node) -> bool:
    return bool(node.xpath(".//w:sectPr", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}))


def _paragraph_has_page_break_before(node) -> bool:
    return bool(node.xpath(".//w:pPr/w:pageBreakBefore", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}))


def _paragraph_text(node) -> str:
    return "".join(node.xpath(".//w:t/text()", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"})).strip()


def _inspect_appendix_new_page(thesis_path: Path, appendix_titles: List[str]) -> tuple[str, Dict[str, object]]:
    normalized_titles = [_compact_text(item) for item in appendix_titles if _compact_text(item)]
    if not normalized_titles:
        return ("未提供附录标题，跳过附录另起页校验。", {"available": False})
    try:
        with zipfile.ZipFile(thesis_path) as archive:
            root = etree.fromstring(archive.read("word/document.xml"))
    except Exception as exc:
        raise AssertionError(f"无法读取 Word XML 检查附录分页：{exc}") from exc
    paragraphs = root.xpath("//w:body/w:p", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"})
    title_set = set(normalized_titles)
    title_set.update({"附录", "Appendix", "appendix"})
    candidates: List[Dict[str, object]] = []
    for index, paragraph in enumerate(paragraphs):
        text = _paragraph_text(paragraph)
        compact = _compact_text(text)
        if compact not in title_set:
            continue
        previous = paragraphs[index - 1] if index > 0 else None
        has_boundary = (
            _paragraph_has_page_break_before(paragraph)
            or (previous is not None and (_paragraph_has_page_break(previous) or _paragraph_has_section_break(previous)))
        )
        payload = {
            "index": index,
            "title": text,
            "page_break_before": _paragraph_has_page_break_before(paragraph),
            "previous_has_page_break": bool(previous is not None and _paragraph_has_page_break(previous)),
            "previous_has_section_break": bool(previous is not None and _paragraph_has_section_break(previous)),
        }
        candidates.append(payload)
        if has_boundary:
            return ("附录标题前存在真实分页或分节控制。", {"available": True, "candidates": candidates})
    if not candidates:
        raise AssertionError(f"未在正文中找到附录标题：{normalized_titles}")
    raise AssertionError(f"附录标题前未检测到真实分页或分节控制：{candidates}")


def build_document_verification_report(
    thesis_path: str | Path,
    *,
    student_name: str = "",
    thesis_title: str = "",
    chapter_titles: Optional[List[str]] = None,
    appendix_titles: Optional[List[str]] = None,
    advisor_name: str = "",
    run_summary: Optional[Dict[str, object]] = None,
    qualified_reference_count: int = 0,
    abstract_source: str = "",
    min_abstract_length: int = 100,
    min_english_abstract_words: int = 0,
    min_chapter_count: int = 4,
    min_reference_count: int = 5,
    min_english_reference_count: int = 0,
    include_summary_consistency: bool = True,
    school_profile: Optional[object] = None,
    cover_metadata: Optional[Dict[str, str]] = None,
    style_lint_report: Optional[Dict[str, object]] = None,
    finalization_report: Optional[Dict[str, object]] = None,
    render_validation: Optional[Dict[str, object]] = None,
    layout_template_info: Optional[Dict[str, object]] = None,
    guet_format_baseline_report: Optional[Dict[str, object]] = None,
    format_contract: Optional[Dict[str, object]] = None,
    require_english_abstract: bool = False,
    require_acknowledgement: bool = False,
    require_header_image: bool = False,
    enforce_reference_only_cited: bool = False,
    used_citation_ids: Optional[List[str]] = None,
    require_media_cross_references: bool = False,
) -> Dict[str, object]:
    path = Path(thesis_path).expanduser().resolve()
    profile = resolve_school_format_profile(school_profile)
    parsed = quick_parse_docx(path)
    paragraphs = [item.strip() for item in (parsed.paragraphs or []) if str(item).strip()]
    table_text_parts = [
        str(cell or "").strip()
        for table in (parsed.tables or [])
        for row in (table.rows or [])
        for cell in row
        if str(cell or "").strip()
    ]
    searchable_text = "\n".join(paragraphs + table_text_parts)
    searchable_text_for_cover = "\n".join(
        item
        for item in [searchable_text, _extract_document_xml_text(path)]
        if str(item or "").strip()
    )
    chapter_titles = [title for title in (chapter_titles or []) if str(title or "").strip()]
    results: List[VerificationCheck] = []

    abstract_length = _extract_abstract_length(paragraphs)
    body_paragraphs, reference_paragraphs, reference_heading_count = _split_body_and_reference_paragraphs(paragraphs)
    reference_count = len(reference_paragraphs)
    present_chapters = [title for title in chapter_titles if title in searchable_text]

    _append_check(
        results,
        "document_exists",
        lambda: (
            f"文档存在，大小 {path.stat().st_size} 字节。",
            {
                "thesis_path": str(path),
                "file_size_bytes": path.stat().st_size,
                "school_profile": profile.name,
            },
        ),
    )
    _append_check(
        results,
        "cover_fields",
        lambda: (
            "封面核心字段存在。",
            {"student_name": student_name, "thesis_title": thesis_title},
        )
        if (
            student_name
            and student_name in searchable_text_for_cover
            and thesis_title
            and thesis_title in searchable_text_for_cover
        )
        else (_raise_assert("封面缺少学生姓名或论文题目"))
    )
    _append_check(
        results,
        "cover_metadata_complete",
        lambda: _inspect_cover_metadata_complete(
            searchable_text_for_cover,
            profile,
            cover_metadata,
        ),
    )
    _append_check(
        results,
        "layout_template_source_locked",
        lambda: _inspect_layout_template_source_locked(profile, layout_template_info),
    )
    _append_check(
        results,
        "official_template_baseline_locked",
        lambda: _inspect_official_template_baseline_locked(profile, layout_template_info),
    )
    _append_check(
        results,
        "format_contract_compliant",
        lambda: _inspect_format_contract(path, format_contract),
    )
    _append_check(
        results,
        "guet_format_baseline_locked",
        lambda: _inspect_guet_format_baseline_locked(profile, guet_format_baseline_report, layout_template_info),
    )
    _append_check(
        results,
        "guet_cover_compliant",
        lambda: _inspect_guet_cover_compliant(profile, searchable_text_for_cover, cover_metadata),
    )
    _append_check(
        results,
        "guet_cover_table_shape_compliant",
        lambda: _inspect_guet_cover_table_shape(path, profile),
    )
    _append_check(
        results,
        "guet_cover_skeleton_compliant",
        lambda: _inspect_guet_cover_skeleton(path, profile),
    )
    _append_check(
        results,
        "guet_no_extra_cover_lines_before_abstract",
        lambda: _inspect_guet_no_extra_cover_lines_before_abstract(path, profile),
    )
    _append_check(
        results,
        "guet_front_matter_order_compliant",
        lambda: _inspect_guet_front_matter_order(paragraphs, profile),
    )
    _append_check(
        results,
        "guet_abstract_pages_compliant",
        lambda: _inspect_guet_abstract_pages(paragraphs, profile),
    )
    _append_check(
        results,
        "guet_toc_separate_from_body",
        lambda: _inspect_guet_toc_separate_from_body(profile, render_validation),
    )
    _append_check(
        results,
        "guet_reference_font_size_compliant",
        lambda: _inspect_guet_reference_font_size(path, profile),
    )
    _append_check(
        results,
        "page_margins_compliant",
        lambda: _inspect_page_margins(path, profile),
    )
    _append_check(
        results,
        "abstract_quality",
        lambda: (
            f"摘要长度满足要求，当前 {abstract_length} 字。",
            {"abstract_length": abstract_length, "abstract_source": abstract_source or "unknown"},
        )
        if abstract_length >= min_abstract_length
        else (_raise_assert(f"摘要段落字数不足 {min_abstract_length}，当前为 {abstract_length}"))
    )
    _append_check(
        results,
        "english_abstract_compliant",
        lambda: _inspect_english_abstract(
            paragraphs,
            required=require_english_abstract,
            min_words=min_english_abstract_words,
        ),
    )
    _append_check(
        results,
        "acknowledgement_compliant",
        lambda: _inspect_acknowledgement(
            searchable_text_for_cover,
            required=require_acknowledgement,
            advisor_name=advisor_name,
        ),
    )
    _append_check(
        results,
        "chapter_presence",
        lambda: (
            f"一级章节命中 {len(present_chapters)} 个。",
            {"chapter_count": len(present_chapters), "present_chapters": present_chapters[:8]},
        )
        if len(present_chapters) >= min_chapter_count
        else (_raise_assert(f"一级章节标题不足 {min_chapter_count} 个，当前为 {len(present_chapters)}"))
    )
    _append_check(
        results,
        "reference_count",
        lambda: (
            f"参考文献数量满足要求，当前 {reference_count} 条。",
            {"reference_count": reference_count, "qualified_reference_count": qualified_reference_count},
        )
        if reference_count >= min_reference_count
        else (_raise_assert(f"参考文献记录不足 {min_reference_count} 条，当前为 {reference_count}"))
    )
    _append_check(
        results,
        "english_reference_count",
        lambda: _inspect_english_reference_count(reference_paragraphs, min_english_reference_count),
    )
    _append_check(
        results,
        "guet_reference_count_compliant",
        lambda: _inspect_guet_reference_count(
            reference_count,
            reference_paragraphs,
            min_reference_count,
            min_english_reference_count,
        ),
    )
    _append_check(
        results,
        "reference_heading_unique",
        lambda: _inspect_reference_heading_unique(paragraphs),
    )
    _append_check(
        results,
        "reference_page_no_source_note",
        lambda: _inspect_reference_page_no_source_note(paragraphs),
    )
    _append_check(
        results,
        "body_paragraph_indent_compliant",
        lambda: _inspect_body_paragraph_indent(path, profile),
    )
    _append_check(
        results,
        "body_line_spacing_compliant",
        lambda: _inspect_body_line_spacing(path, profile),
    )
    _append_check(
        results,
        "body_citation_superscript_compliant",
        lambda: _inspect_body_citation_superscript_compliant(path),
    )
    media_report = inspect_media_and_footnotes(
        path,
        require_caption_cross_references=require_media_cross_references,
    )
    _append_check(
        results,
        "media_and_footnotes_compliant",
        lambda: (
            "图表与脚注条件性校验通过。",
            media_report,
        ) if not media_report.get("failures") and media_report.get("figure_passed") and media_report.get("table_passed") and media_report.get("footnote_passed") else (_raise_assert("图表或脚注格式不合格：" + "；".join(media_report.get("failures", []))))
    )
    _append_check(
        results,
        "reference_recency_compliant",
        lambda: _inspect_reference_recency(paragraphs, profile),
    )
    _append_check(
        results,
        "reference_no_duplicates",
        lambda: _inspect_reference_no_duplicates(paragraphs),
    )
    _append_check(
        results,
        "reference_domestic_chinese_only",
        lambda: _inspect_reference_domestic_chinese_only(paragraphs, profile),
    )
    _append_check(
        results,
        "reference_layout_compliant",
        lambda: _inspect_reference_layout(path, profile),
    )
    _append_check(
        results,
        "reference_only_cited_items",
        lambda: _inspect_reference_only_cited_items(
            paragraphs,
            enforce=enforce_reference_only_cited,
            used_citation_ids=used_citation_ids,
        ),
    )
    _append_check(
        results,
        "style_lint_passed",
        lambda: _inspect_style_lint_passed(style_lint_report),
    )
    _append_check(
        results,
        "render_validation_required",
        lambda: _inspect_render_validation_required(path, render_validation),
    )
    _append_check(
        results,
        "toc_visible_matches_body",
        lambda: _inspect_toc_visible_matches_body(
            path,
            school_profile=profile,
            finalization_report=finalization_report,
        ),
    )
    _append_check(
        results,
        "toc_field_present",
        lambda: (
            f"检测到目录域，数量 {parsed.toc_field_count}。",
            {"toc_field_count": parsed.toc_field_count},
        )
        if parsed.has_toc_field
        else (
            "未检测到 TOC 域，当前按静态同步目录验收。",
            {"toc_field_count": parsed.toc_field_count, "static_toc_mode": True},
        )
    )
    _append_check(
        results,
        "toc_result_error_absent",
        lambda: _inspect_toc_result_error_absent(paragraphs),
    )
    _append_check(
        results,
        "no_visible_generation_note",
        lambda: _inspect_no_visible_generation_note(searchable_text_for_cover),
    )
    _append_check(
        results,
        "page_number_field_present",
        lambda: (
            f"检测到页码域，数量 {parsed.page_number_field_count}。",
            {
                "page_number_field_count": parsed.page_number_field_count,
                "page_number_start_values": parsed.page_number_start_values,
            },
        )
        if parsed.page_number_field_count >= 1
        else (_raise_assert("未检测到 Word 页码域（PAGE），正文页码可能未正确生成"))
    )
    _append_check(
        results,
        "page_number_formats",
        lambda: _inspect_page_number_formats(
            path,
            toc_format=str(getattr(profile, "thesis_front_matter_page_number_format", "") or ""),
            body_format=str(getattr(profile, "body_page_number_format", "") or ""),
        ),
    )
    _append_check(
        results,
        "heading_has_body_content",
        lambda: _inspect_heading_has_body_content(path),
    )
    _append_check(
        results,
        "citation_density_compliant",
        lambda: _inspect_citation_density_compliant(paragraphs),
    )
    _append_check(
        results,
        "proposal_alignment_compliant",
        lambda: _inspect_proposal_alignment_compliant(finalization_report),
    )
    _append_check(
        results,
        "section_structure_present",
        lambda: (
            f"检测到分节结构，当前 {parsed.section_count} 个分节。",
            {"section_count": parsed.section_count},
        )
        if parsed.section_count >= 2
        else (_raise_assert("分节数量不足，当前文档未形成封面/目录与正文的基础分节结构"))
    )
    _append_check(
        results,
        "reference_section_new_page",
        lambda: (
            "检测到参考文献标题前存在分页控制。",
            {
                "page_break_count": parsed.page_break_count,
                "has_reference_page_break_before_title": parsed.has_reference_page_break_before_title,
                "reference_heading_count": reference_heading_count,
            },
        )
        if parsed.has_reference_page_break_before_title
        else (_raise_assert("未检测到参考文献标题前的分页控制，参考文献可能没有另起一页"))
    )
    _append_check(
        results,
        "blank_numbered_page_absent",
        lambda: _inspect_blank_numbered_page_absent(path, render_validation=render_validation),
    )
    _append_check(
        results,
        "header_image_present",
        lambda: _inspect_header_image(path, required=require_header_image),
    )
    _append_check(
        results,
        "appendix_new_page",
        lambda: _inspect_appendix_new_page(path, appendix_titles or []),
    )
    if include_summary_consistency:
        _append_check(
            results,
            "summary_consistency",
            lambda: _validate_summary_consistency(
                run_summary=run_summary or {},
                thesis_path=path,
                actual_size=path.stat().st_size,
                qualified_reference_count=qualified_reference_count,
            ),
        )

    results.append(
        VerificationCheck(
            name="revision_verification_nonempty",
            status="PASS" if len(results) > 0 else "FAIL",
            details="验收检查项已实际执行。" if len(results) > 0 else "验收检查项为空。",
            payload={"check_count": len(results)},
        )
    )

    overall_result = "PASS" if all(item.status == "PASS" for item in results) else "FAIL"
    pass_count = sum(1 for item in results if item.status == "PASS")
    fail_count = sum(1 for item in results if item.status != "PASS")
    return {
        "overall_result": overall_result,
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "check_count": len(results),
        "pass_count": pass_count,
        "fail_count": fail_count,
        "thesis_path": str(path),
        "include_summary_consistency": bool(include_summary_consistency),
        "school_profile": profile.name,
        "layout_template": dict(layout_template_info or {}),
        "checks": [item.to_dict() for item in results],
        "parsed_summary": {
            "paragraph_count": parsed.paragraph_count,
            "nonempty_paragraph_count": parsed.nonempty_paragraph_count,
            "heading_count": parsed.heading_count,
            "table_count": parsed.table_count,
            "page_count": parsed.page_count,
            "page_break_count": parsed.page_break_count,
            "section_count": parsed.section_count,
            "toc_field_count": parsed.toc_field_count,
            "static_toc_mode": parsed.static_toc_mode,
            "static_toc_entry_count": parsed.static_toc_entry_count,
            "page_number_field_count": parsed.page_number_field_count,
            "page_number_start_values": parsed.page_number_start_values,
            "has_reference_page_break_before_title": parsed.has_reference_page_break_before_title,
        },
    }


def write_document_verification_report(report: Dict[str, object], output_path: str | Path) -> Path:
    path = Path(output_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _validate_summary_consistency(
    *,
    run_summary: Dict[str, object],
    thesis_path: Path,
    actual_size: int,
    qualified_reference_count: int,
) -> tuple[str, Dict[str, object]]:
    if not run_summary:
        raise AssertionError("运行摘要缺失，无法校验 summary 一致性")

    reference_summary = dict(run_summary.get("reference_summary", {}) or {})
    stage_summary = dict(run_summary.get("stage_summary", {}) or {})
    output_summary = dict(run_summary.get("output", {}) or {})

    assert int(reference_summary.get("qualified_count", 0) or 0) == int(qualified_reference_count or 0), (
        "summary.json 的 qualified_count 与状态不一致"
    )
    for stage in ["references", "outline", "chapters", "abstract", "document"]:
        status = str((stage_summary.get(stage, {}) or {}).get("status", ""))
        assert status == "success", f"summary.json 中 {stage} 阶段状态不是 success，而是 {status or 'missing'}"
    assert str(output_summary.get("thesis_path", "")) == str(thesis_path), "summary.json 的输出路径与实际论文路径不一致"
    assert int(output_summary.get("thesis_size_bytes", 0) or 0) == actual_size, "summary.json 的文件大小与实际文件大小不一致"

    return (
        f"summary 一致性通过，qualified_count={qualified_reference_count}，文件大小={actual_size}。",
        {"thesis_size_bytes": actual_size, "qualified_reference_count": qualified_reference_count},
    )


def _raise_assert(message: str):
    raise AssertionError(message)

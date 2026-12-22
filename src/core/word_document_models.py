"""提取 DOCX 的内容结构模型与版式模型。

模型只保存结构、计数、格式参数和文本指纹，不在任务清单中复制正文。
"""

from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import re
from statistics import mean
from typing import Any, Dict, Iterable, Mapping
from zipfile import ZipFile

from lxml import etree

from .format_fingerprint import extract_format_fingerprint


WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
REL_NS = {"r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class WordDocumentAnalysisError(RuntimeError):
    """DOCX 结构损坏或无法解析。"""


def _attr(node: etree._Element | None, name: str, default: str = "") -> str:
    if node is None:
        return default
    return str(node.get(W + name, default) or default)


def _twips_cm(value: str) -> float | None:
    try:
        return round(int(value) / 567.0, 3)
    except (TypeError, ValueError):
        return None


def _half_points(value: str) -> float | None:
    try:
        return round(int(value) / 2.0, 2)
    except (TypeError, ValueError):
        return None


def _twentieth_points(value: str) -> float | None:
    try:
        return round(int(value) / 20.0, 2)
    except (TypeError, ValueError):
        return None


def _on_off(node: etree._Element | None) -> bool | None:
    if node is None:
        return None
    value = _attr(node, "val", "1").lower()
    return value not in {"0", "false", "off", "none"}


def _text(node: etree._Element) -> str:
    return "".join(node.xpath(".//w:t/text() | .//w:delText/text()", namespaces=WORD_NS)).strip()


def _digest_text(value: str) -> str:
    normalized = re.sub(r"\s+", "", value)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16] if normalized else ""


def _read_xml(archive: ZipFile, name: str, *, required: bool = False) -> etree._Element | None:
    try:
        return etree.fromstring(archive.read(name))
    except KeyError:
        if required:
            raise WordDocumentAnalysisError(f"DOCX 缺少结构文件：{name}")
        return None
    except etree.XMLSyntaxError as exc:
        raise WordDocumentAnalysisError(f"DOCX XML 无法解析：{name}") from exc


def _style_catalog(styles_root: etree._Element | None) -> tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    styles: Dict[str, Dict[str, Any]] = {}
    names: Dict[str, str] = {}
    if styles_root is None:
        return styles, names
    for style in styles_root.xpath("//w:style", namespaces=WORD_NS):
        style_id = _attr(style, "styleId")
        if not style_id:
            continue
        name_node = style.find("w:name", namespaces=WORD_NS)
        name = _attr(name_node, "val", style_id)
        names[style_id] = name
        rpr = style.find("w:rPr", namespaces=WORD_NS)
        ppr = style.find("w:pPr", namespaces=WORD_NS)
        fonts = rpr.find("w:rFonts", namespaces=WORD_NS) if rpr is not None else None
        size = rpr.find("w:sz", namespaces=WORD_NS) if rpr is not None else None
        spacing = ppr.find("w:spacing", namespaces=WORD_NS) if ppr is not None else None
        ind = ppr.find("w:ind", namespaces=WORD_NS) if ppr is not None else None
        styles[style_id] = {
            "name": name,
            "type": _attr(style, "type"),
            "based_on": _attr(style.find("w:basedOn", namespaces=WORD_NS), "val"),
            "font_ascii": _attr(fonts, "ascii"),
            "font_east_asia": _attr(fonts, "eastAsia"),
            "font_size_pt": _half_points(_attr(size, "val")),
            "bold": _on_off(rpr.find("w:b", namespaces=WORD_NS)) if rpr is not None else None,
            "italic": _on_off(rpr.find("w:i", namespaces=WORD_NS)) if rpr is not None else None,
            "alignment": _attr(ppr.find("w:jc", namespaces=WORD_NS), "val") if ppr is not None else "",
            "line": _attr(spacing, "line"),
            "line_rule": _attr(spacing, "lineRule"),
            "space_before_pt": _twentieth_points(_attr(spacing, "before")) if spacing is not None else None,
            "space_after_pt": _twentieth_points(_attr(spacing, "after")) if spacing is not None else None,
            "left_indent_cm": _twips_cm(_attr(ind, "left")),
            "first_line_indent_cm": _twips_cm(_attr(ind, "firstLine")),
            "hanging_indent_cm": _twips_cm(_attr(ind, "hanging")),
            "keep_next": _on_off(ppr.find("w:keepNext", namespaces=WORD_NS)) if ppr is not None else None,
            "keep_lines": _on_off(ppr.find("w:keepLines", namespaces=WORD_NS)) if ppr is not None else None,
            "page_break_before": _on_off(ppr.find("w:pageBreakBefore", namespaces=WORD_NS)) if ppr is not None else None,
        }
    return styles, names


def _section_model(section: etree._Element, index: int) -> Dict[str, Any]:
    size = section.find("w:pgSz", namespaces=WORD_NS)
    margin = section.find("w:pgMar", namespaces=WORD_NS)
    page_num = section.find("w:pgNumType", namespaces=WORD_NS)
    section_type = section.find("w:type", namespaces=WORD_NS)
    columns = section.find("w:cols", namespaces=WORD_NS)
    return {
        "index": index,
        "section_start": _attr(section_type, "val", "continuous"),
        "orientation": _attr(size, "orient", "portrait"),
        "page_width_cm": _twips_cm(_attr(size, "w")),
        "page_height_cm": _twips_cm(_attr(size, "h")),
        "margins_cm": {
            "top": _twips_cm(_attr(margin, "top")),
            "bottom": _twips_cm(_attr(margin, "bottom")),
            "left": _twips_cm(_attr(margin, "left")),
            "right": _twips_cm(_attr(margin, "right")),
            "header": _twips_cm(_attr(margin, "header")),
            "footer": _twips_cm(_attr(margin, "footer")),
            "gutter": _twips_cm(_attr(margin, "gutter")),
        },
        "page_number": {
            "format": _attr(page_num, "fmt"),
            "start": int(_attr(page_num, "start")) if _attr(page_num, "start").isdigit() else None,
        },
        "column_count": int(_attr(columns, "num", "1") or "1"),
        "different_first_page": section.find("w:titlePg", namespaces=WORD_NS) is not None,
        "header_refs": [
            {"type": _attr(item, "type"), "relationship_id": item.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")}
            for item in section.findall("w:headerReference", namespaces=WORD_NS)
        ],
        "footer_refs": [
            {"type": _attr(item, "type"), "relationship_id": item.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")}
            for item in section.findall("w:footerReference", namespaces=WORD_NS)
        ],
    }


def _table_models(document_root: etree._Element) -> list[Dict[str, Any]]:
    result: list[Dict[str, Any]] = []
    for index, table in enumerate(document_root.xpath("//w:tbl", namespaces=WORD_NS), start=1):
        grid = table.find("w:tblGrid", namespaces=WORD_NS)
        props = table.find("w:tblPr", namespaces=WORD_NS)
        width = props.find("w:tblW", namespaces=WORD_NS) if props is not None else None
        layout = props.find("w:tblLayout", namespaces=WORD_NS) if props is not None else None
        rows = table.findall("w:tr", namespaces=WORD_NS)
        cells = table.xpath(".//w:tc", namespaces=WORD_NS)
        result.append({
            "index": index,
            "row_count": len(rows),
            "max_column_count": max((len(row.findall("w:tc", namespaces=WORD_NS)) for row in rows), default=0),
            "grid_widths_cm": [_twips_cm(_attr(col, "w")) for col in (grid.findall("w:gridCol", namespaces=WORD_NS) if grid is not None else [])],
            "table_width": {"type": _attr(width, "type"), "value": _attr(width, "w")},
            "layout": _attr(layout, "type", "autofit"),
            "merged_cell_count": sum(1 for cell in cells if cell.find("w:tcPr/w:gridSpan", namespaces=WORD_NS) is not None or cell.find("w:tcPr/w:vMerge", namespaces=WORD_NS) is not None),
            "cant_split_row_count": sum(1 for row in rows if row.find("w:trPr/w:cantSplit", namespaces=WORD_NS) is not None),
            "fixed_height_row_count": sum(1 for row in rows if _attr(row.find("w:trPr/w:trHeight", namespaces=WORD_NS), "hRule") == "exact"),
        })
    return result


def _header_footer_summary(archive: ZipFile, prefix: str) -> list[Dict[str, Any]]:
    result = []
    for name in sorted(item for item in archive.namelist() if re.fullmatch(fr"word/{prefix}\d+\.xml", item)):
        root = _read_xml(archive, name)
        if root is None:
            continue
        text = _text(root)
        fields = root.xpath(".//w:instrText/text()", namespaces=WORD_NS)
        result.append({
            "part": name,
            "text_length": len(text),
            "text_sha256_16": _digest_text(text),
            "has_page_field": any("PAGE" in str(item).upper() for item in fields),
            "field_codes": sorted({re.sub(r"\s+", " ", str(item)).strip() for item in fields if str(item).strip()}),
            "image_count": len(root.xpath(".//w:drawing | .//w:pict", namespaces=WORD_NS)),
        })
    return result


def _numbering_summary(numbering_root: etree._Element | None) -> Dict[str, Any]:
    if numbering_root is None:
        return {"abstract_numbering_count": 0, "numbering_instance_count": 0, "levels": []}
    levels = []
    for level in numbering_root.xpath("//w:abstractNum/w:lvl", namespaces=WORD_NS):
        levels.append({
            "level": int(_attr(level, "ilvl", "0") or "0"),
            "format": _attr(level.find("w:numFmt", namespaces=WORD_NS), "val"),
            "text": _attr(level.find("w:lvlText", namespaces=WORD_NS), "val"),
            "start": _attr(level.find("w:start", namespaces=WORD_NS), "val"),
        })
    return {
        "abstract_numbering_count": len(numbering_root.xpath("//w:abstractNum", namespaces=WORD_NS)),
        "numbering_instance_count": len(numbering_root.xpath("//w:num", namespaces=WORD_NS)),
        "levels": levels,
    }


def _content_model(document_root: etree._Element, style_names: Mapping[str, str]) -> Dict[str, Any]:
    paragraphs = document_root.xpath("//w:body//w:p", namespaces=WORD_NS)
    lengths: list[int] = []
    style_counts: Counter[str] = Counter()
    heading_levels: Counter[int] = Counter()
    citation_count = 0
    caption_count = 0
    argument_markers = Counter()
    markers = ("首先", "其次", "再次", "因此", "然而", "一方面", "另一方面", "综上")
    for paragraph in paragraphs:
        text = _text(paragraph)
        if text:
            lengths.append(len(re.sub(r"\s+", "", text)))
            citation_count += len(re.findall(r"\[\d+(?:[-,，]\d+)*\]", text))
            for marker in markers:
                argument_markers[marker] += text.count(marker)
        style_id = _attr(paragraph.find("w:pPr/w:pStyle", namespaces=WORD_NS), "val")
        style_name = style_names.get(style_id, style_id)
        if style_name:
            style_counts[style_name] += 1
        heading_match = re.search(r"(?:heading|标题)\s*([1-9])", style_name, flags=re.IGNORECASE)
        if heading_match:
            heading_levels[int(heading_match.group(1))] += 1
        if re.search(r"caption|题注|图表标题", style_name, flags=re.IGNORECASE) or re.match(r"^(?:图|表)\s*\d+", text):
            caption_count += 1
    sorted_lengths = sorted(lengths)
    p90 = sorted_lengths[min(len(sorted_lengths) - 1, int(len(sorted_lengths) * 0.9))] if sorted_lengths else 0
    return {
        "paragraph_count": len(paragraphs),
        "nonempty_paragraph_count": len(lengths),
        "average_paragraph_chars": round(mean(lengths), 2) if lengths else 0.0,
        "paragraph_chars_p90": p90,
        "heading_count_by_level": {str(key): value for key, value in sorted(heading_levels.items())},
        "paragraph_style_usage": dict(style_counts.most_common(30)),
        "table_count": len(document_root.xpath("//w:tbl", namespaces=WORD_NS)),
        "image_count": len(document_root.xpath("//w:drawing | //w:pict", namespaces=WORD_NS)),
        "formula_count": len(document_root.xpath("//*[local-name()='oMath' or local-name()='oMathPara']")),
        "citation_marker_count": citation_count,
        "caption_count": caption_count,
        "comment_anchor_count": len(document_root.xpath("//w:commentRangeStart", namespaces=WORD_NS)),
        "insert_revision_count": len(document_root.xpath("//w:ins", namespaces=WORD_NS)),
        "delete_revision_count": len(document_root.xpath("//w:del", namespaces=WORD_NS)),
        "argumentation_markers": dict(argument_markers),
    }


def _enforceable_spec(layout: Mapping[str, Any]) -> Dict[str, Any]:
    sections = list(layout.get("sections", []) or [])
    first_section = dict(sections[0] if sections else {})
    styles = dict(layout.get("styles", {}) or {})
    payload = {
        "page": {
            "orientation": first_section.get("orientation"),
            "width_cm": first_section.get("page_width_cm"),
            "height_cm": first_section.get("page_height_cm"),
            "margins_cm": first_section.get("margins_cm", {}),
        },
        "sections": sections,
        "styles": styles,
        "numbering": dict(layout.get("numbering", {}) or {}),
        "table_layouts": list(layout.get("tables", []) or []),
        "header_footer": {
            "headers": list(layout.get("headers", []) or []),
            "footers": list(layout.get("footers", []) or []),
        },
        "pagination": dict(layout.get("pagination", {}) or {}),
    }
    return _compact_rule_values(payload)


def _compact_rule_values(value: Any) -> Any:
    """移除模板中未声明的空属性，避免把空值误当成官方硬规则。"""
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            compacted = _compact_rule_values(item)
            if compacted not in (None, "", [], {}):
                result[str(key)] = compacted
        return result
    if isinstance(value, list):
        return [item for item in (_compact_rule_values(item) for item in value) if item not in (None, "", [], {})]
    return value


def _reference_hints(content: Mapping[str, Any], layout: Mapping[str, Any], allowed_dimensions: Iterable[str]) -> Dict[str, Any]:
    dimensions = {str(item or "").strip() for item in allowed_dimensions if str(item or "").strip()}
    hints: Dict[str, Any] = {"allowed_dimensions": sorted(dimensions)}
    if dimensions.intersection({"format", "format_reference", "word_layout", "top_heading_positioning", "identity_table_structure"}):
        hints["format"] = {
            "sections": list(layout.get("sections", []) or []),
            "styles": dict(layout.get("styles", {}) or {}),
            "tables": list(layout.get("tables", []) or []),
        }
    if dimensions.intersection({"structure", "structure_reference", "section_organization", "identity_table_structure"}):
        hints["structure"] = {
            "heading_count_by_level": dict(content.get("heading_count_by_level", {}) or {}),
            "table_count": int(content.get("table_count", 0) or 0),
            "caption_count": int(content.get("caption_count", 0) or 0),
        }
    if dimensions.intersection({"content_density", "density"}):
        hints["content_density"] = {
            "average_paragraph_chars": content.get("average_paragraph_chars", 0.0),
            "paragraph_chars_p90": content.get("paragraph_chars_p90", 0),
            "nonempty_paragraph_count": content.get("nonempty_paragraph_count", 0),
        }
    if dimensions.intersection({"argumentation_method", "argumentation"}):
        hints["argumentation_method"] = {
            "argumentation_markers": dict(content.get("argumentation_markers", {}) or {}),
            "citation_marker_count": int(content.get("citation_marker_count", 0) or 0),
        }
    return hints


def analyze_docx_models(path: str | Path, *, allowed_dimensions: Iterable[str] = ()) -> Dict[str, Any]:
    """返回内容结构模型、版式模型、强制规则候选和样稿参考提示。"""
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists() or resolved.suffix.lower() != ".docx":
        raise WordDocumentAnalysisError(f"仅支持存在的 .docx 文件：{resolved}")
    try:
        with ZipFile(resolved) as archive:
            document_root = _read_xml(archive, "word/document.xml", required=True)
            assert document_root is not None
            styles_root = _read_xml(archive, "word/styles.xml")
            numbering_root = _read_xml(archive, "word/numbering.xml")
            styles, style_names = _style_catalog(styles_root)
            sections = [
                _section_model(item, index)
                for index, item in enumerate(document_root.xpath("//w:sectPr", namespaces=WORD_NS), start=1)
            ]
            layout_model = {
                "sections": sections,
                "styles": styles,
                "tables": _table_models(document_root),
                "numbering": _numbering_summary(numbering_root),
                "headers": _header_footer_summary(archive, "header"),
                "footers": _header_footer_summary(archive, "footer"),
                "pagination": {
                    "page_break_count": len(document_root.xpath("//w:br[@w:type='page']", namespaces=WORD_NS)),
                    "keep_next_count": len(document_root.xpath("//w:pPr/w:keepNext", namespaces=WORD_NS)),
                    "keep_lines_count": len(document_root.xpath("//w:pPr/w:keepLines", namespaces=WORD_NS)),
                    "page_break_before_count": len(document_root.xpath("//w:pPr/w:pageBreakBefore", namespaces=WORD_NS)),
                    "widow_control_count": len(document_root.xpath("//w:pPr/w:widowControl", namespaces=WORD_NS)),
                },
            }
            content_model = _content_model(document_root, style_names)
    except (OSError, ValueError) as exc:
        raise WordDocumentAnalysisError(f"无法读取 DOCX：{resolved}") from exc
    # 版式指纹单独保存，避免把运行级/制表位/封面单元格细节丢失在样式汇总中。
    # 指纹不包含正文和个人信息，可安全作为私有样稿参考提示。
    format_fingerprint = extract_format_fingerprint(resolved)
    return {
        "schema_version": 1,
        "source_sha256": hashlib.sha256(resolved.read_bytes()).hexdigest(),
        "content_model": content_model,
        "layout_model": layout_model,
        "enforceable_spec": _enforceable_spec(layout_model),
        "reference_hints": _reference_hints(content_model, layout_model, allowed_dimensions),
        "format_fingerprint": format_fingerprint,
        "privacy": {
            "stores_body_text": False,
            "stores_personal_information": False,
            "text_values_represented_as_counts_or_hashes": True,
        },
    }

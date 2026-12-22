"""从 DOCX 样稿提取可复用的版式指纹。

该模块只记录版式、结构和计数，不把样稿正文、个人信息或参考文献内容
复制到公共规则中。它用于生成 ``reference_hints``，最终写回仍由学校模板
和现有确定性 Word 构建链路完成。
"""

from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import re
from typing import Any, Iterable
from zipfile import ZipFile

from lxml import etree


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{" + W_NS + "}"
NS = {"w": W_NS}


class FormatFingerprintError(RuntimeError):
    """样稿不是可解析的 DOCX，或缺少必要 XML。"""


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
    return _attr(node, "val", "1").lower() not in {"0", "false", "off", "none"}


def _text(node: etree._Element) -> str:
    return "".join(node.xpath(".//w:t/text() | .//w:delText/text()", namespaces=NS)).strip()


def _classify(text: str, style_name: str, *, has_tab: bool = False) -> str:
    value = re.sub(r"\s+", " ", text or "").strip()
    style = (style_name or "").lower()
    if re.match(r"^(?:参考文献|references?)$", value, re.I):
        return "references_title"
    if re.match(r"^\[\d+\]", value):
        return "reference"
    if "toc" in style or (has_tab and re.search(r"\d+\s*$", value)):
        return "toc_entry"
    if re.search(r"摘要|abstract", value, re.I):
        return "front_matter_title"
    if re.search(r"heading|标题", style):
        match = re.search(r"([1-9])", style)
        return f"heading{match.group(1) if match else '1'}"
    if re.match(r"^(?:第[一二三四五六七八九十百]+章|[一二三四五六七八九十]+、)", value):
        return "heading1"
    return "body"


def _paragraph_format(paragraph: etree._Element) -> dict[str, Any]:
    ppr = paragraph.find("w:pPr", namespaces=NS)
    spacing = ppr.find("w:spacing", namespaces=NS) if ppr is not None else None
    ind = ppr.find("w:ind", namespaces=NS) if ppr is not None else None
    tabs = ppr.find("w:tabs", namespaces=NS) if ppr is not None else None
    tab_values = []
    if tabs is not None:
        for tab in tabs.findall("w:tab", namespaces=NS):
            tab_values.append({
                "val": _attr(tab, "val"),
                "position_cm": _twips_cm(_attr(tab, "pos")),
                "leader": _attr(tab, "leader"),
            })
    return {
        "alignment": _attr(ppr.find("w:jc", namespaces=NS), "val") if ppr is not None else "",
        "line": _attr(spacing, "line") if spacing is not None else "",
        "line_rule": _attr(spacing, "lineRule") if spacing is not None else "",
        "space_before_pt": _twentieth_points(_attr(spacing, "before")) if spacing is not None else None,
        "space_after_pt": _twentieth_points(_attr(spacing, "after")) if spacing is not None else None,
        "left_indent_cm": _twips_cm(_attr(ind, "left")) if ind is not None else None,
        "right_indent_cm": _twips_cm(_attr(ind, "right")) if ind is not None else None,
        "first_line_indent_cm": _twips_cm(_attr(ind, "firstLine")) if ind is not None else None,
        "hanging_indent_cm": _twips_cm(_attr(ind, "hanging")) if ind is not None else None,
        "tabs": tab_values,
        "keep_next": _on_off(ppr.find("w:keepNext", namespaces=NS)) if ppr is not None else None,
        "keep_lines": _on_off(ppr.find("w:keepLines", namespaces=NS)) if ppr is not None else None,
        "page_break_before": _on_off(ppr.find("w:pageBreakBefore", namespaces=NS)) if ppr is not None else None,
    }


def _run_format(run: etree._Element) -> dict[str, Any]:
    rpr = run.find("w:rPr", namespaces=NS)
    fonts = rpr.find("w:rFonts", namespaces=NS) if rpr is not None else None
    size = rpr.find("w:sz", namespaces=NS) if rpr is not None else None
    return {
        "ascii": _attr(fonts, "ascii"),
        "east_asia": _attr(fonts, "eastAsia"),
        "h_ansi": _attr(fonts, "hAnsi"),
        "size_pt": _half_points(_attr(size, "val")) if size is not None else None,
        "bold": _on_off(rpr.find("w:b", namespaces=NS)) if rpr is not None else None,
        "italic": _on_off(rpr.find("w:i", namespaces=NS)) if rpr is not None else None,
        "vert_align": _attr(rpr.find("w:vertAlign", namespaces=NS), "val") if rpr is not None else "",
    }


def _mode(values: Iterable[Any]) -> Any:
    clean = [value for value in values if value not in (None, "", [], {})]
    return Counter(clean).most_common(1)[0][0] if clean else None


def _cell_signature(cell: etree._Element) -> dict[str, Any]:
    tcpr = cell.find("w:tcPr", namespaces=NS)
    width = tcpr.find("w:tcW", namespaces=NS) if tcpr is not None else None
    paragraphs = cell.findall("w:p", namespaces=NS)
    return {
        "width_cm": _twips_cm(_attr(width, "w")),
        "grid_span": _attr(tcpr.find("w:gridSpan", namespaces=NS), "val") if tcpr is not None else "",
        "vertical_merge": _attr(tcpr.find("w:vMerge", namespaces=NS), "val") if tcpr is not None else "",
        "paragraph_count": len(paragraphs),
        "paragraph_alignments": [_paragraph_format(p)["alignment"] for p in paragraphs],
    }


def _table_signature(table: etree._Element) -> dict[str, Any]:
    tblpr = table.find("w:tblPr", namespaces=NS)
    rows = table.findall("w:tr", namespaces=NS)
    grid = table.find("w:tblGrid", namespaces=NS)
    return {
        "rows": len(rows),
        "max_columns": max((len(row.findall("w:tc", namespaces=NS)) for row in rows), default=0),
        "grid_widths_cm": [_twips_cm(_attr(item, "w")) for item in (grid.findall("w:gridCol", namespaces=NS) if grid is not None else [])],
        "width_cm": _twips_cm(_attr(tblpr.find("w:tblW", namespaces=NS), "w")) if tblpr is not None else None,
        "layout": _attr(tblpr.find("w:tblLayout", namespaces=NS), "type", "autofit") if tblpr is not None else "autofit",
        "row_heights": [
            {"value_cm": _twips_cm(_attr(row.find("w:trPr/w:trHeight", namespaces=NS), "val")),
             "rule": _attr(row.find("w:trPr/w:trHeight", namespaces=NS), "hRule")}
            for row in rows
        ],
        "cells": [_cell_signature(cell) for row in rows for cell in row.findall("w:tc", namespaces=NS)],
    }


def extract_format_fingerprint(path: str | Path) -> dict[str, Any]:
    """提取单个样稿的版式指纹。

    指纹适合存入私有样稿清单或 ``reference_hints``。正文文本仅用于角色识别，
    不会写入返回值。
    """
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists() or resolved.suffix.lower() != ".docx":
        raise FormatFingerprintError(f"仅支持存在的 .docx 文件：{resolved}")
    digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
    try:
        with ZipFile(resolved) as archive:
            document = etree.fromstring(archive.read("word/document.xml"))
            styles = etree.fromstring(archive.read("word/styles.xml")) if "word/styles.xml" in archive.namelist() else None
    except (OSError, KeyError, etree.XMLSyntaxError) as exc:
        raise FormatFingerprintError(f"无法解析 DOCX：{resolved}") from exc

    style_names: dict[str, str] = {}
    if styles is not None:
        for style in styles.xpath("//w:style", namespaces=NS):
            style_id = _attr(style, "styleId")
            style_names[style_id] = _attr(style.find("w:name", namespaces=NS), "val", style_id)

    paragraphs = []
    role_formats: dict[str, list[dict[str, Any]]] = {}
    for paragraph in document.xpath("//w:body//w:p", namespaces=NS):
        text = _text(paragraph)
        if not text:
            continue
        ppr = paragraph.find("w:pPr", namespaces=NS)
        style_id = _attr(ppr.find("w:pStyle", namespaces=NS), "val") if ppr is not None else ""
        style_name = style_names.get(style_id, style_id)
        role = _classify(text, style_name, has_tab=bool(paragraph.xpath(".//w:tab", namespaces=NS)))
        run_formats = [_run_format(run) for run in paragraph.findall("w:r", namespaces=NS)]
        profile = {
            "role": role,
            "style_id": style_id,
            "style_name": style_name,
            "paragraph": _paragraph_format(paragraph),
            "run_count": len(run_formats),
            "run_font_modes": {
                "east_asia": _mode(item["east_asia"] for item in run_formats),
                "ascii": _mode(item["ascii"] for item in run_formats),
                "size_pt": _mode(item["size_pt"] for item in run_formats),
                "bold": _mode(item["bold"] for item in run_formats),
                "italic": _mode(item["italic"] for item in run_formats),
                "vert_align": _mode(item["vert_align"] for item in run_formats),
            },
        }
        paragraphs.append(profile)
        role_formats.setdefault(role, []).append(profile)

    sections = []
    for sect in document.xpath("//w:sectPr", namespaces=NS):
        size = sect.find("w:pgSz", namespaces=NS)
        margin = sect.find("w:pgMar", namespaces=NS)
        sections.append({
            "orientation": _attr(size, "orient", "portrait"),
            "width_cm": _twips_cm(_attr(size, "w")),
            "height_cm": _twips_cm(_attr(size, "h")),
            "margins_cm": {key: _twips_cm(_attr(margin, key)) for key in ("top", "bottom", "left", "right", "header", "footer", "gutter")},
            "different_first_page": sect.find("w:titlePg", namespaces=NS) is not None,
        })

    tables = [_table_signature(table) for table in document.xpath("//w:body//w:tbl", namespaces=NS)]
    references = [item for item in paragraphs if item["role"] in {"references_title", "reference"}]
    toc_entries = [item for item in paragraphs if item["role"] == "toc_entry"]
    role_baseline = {}
    for role, items in role_formats.items():
        role_baseline[role] = {
            "style_name": _mode(item["style_name"] for item in items),
            "alignment": _mode(item["paragraph"]["alignment"] for item in items),
            "line": _mode(item["paragraph"]["line"] for item in items),
            "line_rule": _mode(item["paragraph"]["line_rule"] for item in items),
            "space_before_pt": _mode(item["paragraph"]["space_before_pt"] for item in items),
            "space_after_pt": _mode(item["paragraph"]["space_after_pt"] for item in items),
            "first_line_indent_cm": _mode(item["paragraph"]["first_line_indent_cm"] for item in items),
            "hanging_indent_cm": _mode(item["paragraph"]["hanging_indent_cm"] for item in items),
            "east_asia": _mode(item["run_font_modes"]["east_asia"] for item in items),
            "ascii": _mode(item["run_font_modes"]["ascii"] for item in items),
            "size_pt": _mode(item["run_font_modes"]["size_pt"] for item in items),
            "bold": _mode(item["run_font_modes"]["bold"] for item in items),
        }

    return {
        "schema_version": 1,
        "source_sha256": digest,
        "privacy": {"stores_body_text": False, "stores_personal_information": False},
        "paragraph_count": len(paragraphs),
        "sections": sections,
        "role_baseline": role_baseline,
        "tables": tables,
        "cover": {
            "table_count": len(tables),
            "first_table": tables[0] if tables else None,
        },
        "toc": {
            "entry_count": len(toc_entries),
            "tab_stop_modes": sorted({tab["position_cm"] for item in toc_entries for tab in item["paragraph"]["tabs"] if tab["position_cm"] is not None}),
            "leader_modes": sorted({tab["leader"] for item in toc_entries for tab in item["paragraph"]["tabs"] if tab["leader"]}),
        },
        "references": {
            "entry_count": max(0, len(references) - (1 if any(item["role"] == "references_title" for item in references) else 0)),
            "baseline": role_baseline.get("reference", {}),
            "superscript_entry_count": sum(1 for item in references if item["role"] == "reference" and item["run_font_modes"]["vert_align"] == "superscript"),
        },
    }


def aggregate_format_fingerprints(reports: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """把同一专业多个样稿压缩成版式共识。

    只保留多个样稿中可比较的结构和格式众数；不会把某一份样稿的正文、
    身份字段或参考文献内容提升为公共规则。官方模板仍应在上层作为硬基线。
    """
    items = [item for item in reports if isinstance(item, dict) and item.get("sections") is not None]
    if not items:
        return {"available": False, "sample_count": 0}

    def mode(values: Iterable[Any]) -> Any:
        clean = [value for value in values if value not in (None, "", [], {})]
        return Counter(clean).most_common(1)[0][0] if clean else None

    roles = sorted({role for item in items for role in (item.get("role_baseline") or {})})
    role_consensus: dict[str, dict[str, Any]] = {}
    for role in roles:
        keys = sorted({key for item in items for key in ((item.get("role_baseline") or {}).get(role) or {})})
        role_consensus[role] = {
            key: mode(((item.get("role_baseline") or {}).get(role) or {}).get(key) for item in items)
            for key in keys
        }

    cover_shapes = []
    for item in items:
        first_table = (item.get("cover") or {}).get("first_table") or {}
        if first_table:
            cover_shapes.append({
                "rows": first_table.get("rows"),
                "max_columns": first_table.get("max_columns"),
                "grid_widths_cm": first_table.get("grid_widths_cm", []),
            })
    cover_consensus = {
        "rows": mode(item.get("rows") for item in cover_shapes),
        "max_columns": mode(item.get("max_columns") for item in cover_shapes),
        "grid_widths_cm": mode(tuple(item.get("grid_widths_cm") or []) for item in cover_shapes),
    }
    toc_positions = [position for item in items for position in ((item.get("toc") or {}).get("tab_stop_modes") or [])]
    toc_leaders = [leader for item in items for leader in ((item.get("toc") or {}).get("leader_modes") or [])]
    return {
        "available": True,
        "sample_count": len(items),
        "section_count": mode(len(item.get("sections") or []) for item in items),
        "cover": cover_consensus,
        "role_baseline": role_consensus,
        "toc": {"tab_stop_cm": mode(toc_positions), "leader": mode(toc_leaders)},
        "references": {
            "baseline": role_consensus.get("reference", {}),
            "superscript_entry_count_mode": mode((item.get("references") or {}).get("superscript_entry_count") for item in items),
        },
    }

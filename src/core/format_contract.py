"""正式 Word 交付使用的版式契约与验收。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping
from zipfile import ZipFile
from lxml import etree

from .format_fingerprint import extract_format_fingerprint


def _cover_structure(path: str | Path) -> list:
    """提取封面表格骨架，比较合并/行列结构而不是回填后的文字属性。

    正式模板回填字段时，WPS 会给单元格内段落补写 w:ind、w:jc 等直接段落属性。
    这些属性不改变封面表格骨架，若纳入结构签名会把同一模板的正常字段回填误判为结构不一致。
    """
    namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    w = "{" + namespace + "}"
    with ZipFile(path) as archive:
        document = etree.fromstring(archive.read("word/document.xml"))
    table = document.find(f"{w}body/{w}tbl")
    if table is None:
        return []

    def node_signature(node):
        return [
            node.tag,
            sorted(
                [key, value]
                for key, value in node.attrib.items()
                if not key.startswith(w + "rsid")
            ),
            [
                node_signature(child)
                for child in node
                if child.tag in {
                    w + "tblPr",
                    w + "tblGrid",
                    w + "trPr",
                    w + "tcPr",
                }
            ],
        ]

    result = []
    structural_tags = {w + name for name in ("tbl", "tr", "tc")}
    for node in table.iter():
        if node.tag in structural_tags:
            result.append([
                node.tag,
                [
                    node_signature(child)
                    for child in node
                    if child.tag in structural_tags
                    or child.tag in {w + "tblPr", w + "tblGrid", w + "trPr", w + "tcPr"}
                ],
            ])
    return result


def build_format_contract(template_path: str | Path, *, school: str = "", major: str = "", document_type: str = "thesis") -> dict[str, Any]:
    """从官方模板生成不含正文内容的格式契约。"""
    fingerprint = extract_format_fingerprint(template_path)
    first_table = dict((fingerprint.get("cover") or {}).get("first_table") or {})
    references = dict(fingerprint.get("references") or {})
    # 这是潘涵合格样稿所体现的国开广西论文版式基线。这里只登记
    # 结构和排版特征，不读取或复制样稿中的题目、身份、正文和文献。
    # 正式 Word 仍必须从官方模板生成，样稿只作为视觉回归锚点。
    guangxi_visual_baseline = {
        "name": "国开广西本科论文版式基线（潘涵样稿视觉回归）",
        "cover_rows": first_table.get("rows"),
        "cover_xml_columns": first_table.get("max_columns"),
        "section_count": len(fingerprint.get("sections") or []),
        "toc_delivery_mode": "static_sync",
        "toc_leader": "dot",
        "reference_size_pt": (references.get("baseline") or {}).get("size_pt"),
        "content_isolation": True,
    }
    return {
        "schema_version": "1.0",
        "template_path": str(Path(template_path).resolve()),
        "template_sha256": fingerprint["source_sha256"],
        "source": "official_template",
        "school": school,
        "major": major,
        "document_type": document_type,
        "section_count": len(fingerprint.get("sections") or []),
        "cover": {
            "structure": _cover_structure(template_path),
            "rows": first_table.get("rows"),
            "max_columns": first_table.get("max_columns"),
            "grid_widths_cm": list(first_table.get("grid_widths_cm") or []),
            "layout": first_table.get("layout"),
        },
        "toc": {
            "tab_stop_cm": list((fingerprint.get("toc") or {}).get("tab_stop_modes") or []),
            "leader": list((fingerprint.get("toc") or {}).get("leader_modes") or []),
        },
        "references": {
            "size_pt": (references.get("baseline") or {}).get("size_pt"),
            "superscript_entry_count": references.get("superscript_entry_count", 0),
        },
        "guangxi_visual_baseline": guangxi_visual_baseline,
    }


def _close(a: Any, b: Any, tolerance: float = 0.06) -> bool:
    if a is None or b is None:
        return a == b
    try:
        return abs(float(a) - float(b)) <= tolerance
    except (TypeError, ValueError):
        return a == b


def verify_format_contract(document_path: str | Path, contract: Mapping[str, Any]) -> dict[str, Any]:
    """验证封面、目录和参考文献关键版式；失败时返回可读差异，不修改文档。"""
    expected = dict(contract or {})
    actual = extract_format_fingerprint(document_path)
    failures: list[str] = []
    cover_expected = dict(expected.get("cover") or {})
    cover_actual = dict((actual.get("cover") or {}).get("first_table") or {})
    if cover_expected.get("structure") and _cover_structure(document_path) != cover_expected["structure"]:
        failures.append("cover_template_structure_mismatch")
    if cover_expected.get("rows") is not None and cover_actual.get("rows") != cover_expected.get("rows"):
        failures.append(f"cover_rows:{cover_actual.get('rows')}!={cover_expected.get('rows')}")
    if cover_expected.get("max_columns") is not None and cover_actual.get("max_columns") != cover_expected.get("max_columns"):
        failures.append(f"cover_columns:{cover_actual.get('max_columns')}!={cover_expected.get('max_columns')}")
    expected_widths = list(cover_expected.get("grid_widths_cm") or [])
    actual_widths = list(cover_actual.get("grid_widths_cm") or [])
    if expected_widths and (len(expected_widths) != len(actual_widths) or any(not _close(a, b) for a, b in zip(actual_widths, expected_widths))):
        failures.append("cover_grid_widths_mismatch")
    expected_sections = expected.get("section_count")
    actual_sections = len(actual.get("sections") or [])
    # 不得将模板四节降为两节后称为模板一致；附录可合法增加分节。
    if expected_sections is not None and actual_sections < int(expected_sections):
        failures.append(f"section_count_too_few:{actual_sections}<{int(expected_sections)}")

    toc_expected = dict(expected.get("toc") or {})
    toc_actual = dict(actual.get("toc") or {})
    expected_tabs = list(toc_expected.get("tab_stop_cm") or [])
    actual_tabs = list(toc_actual.get("tab_stop_modes") or [])
    # 目录页宽会随模板页边距和题目长度变化，不能把官方模板的绝对
    # 制表位数值硬编码成唯一值；正式门禁检查“存在右对齐制表位”，
    # 可见目录页码是否同一基准线由渲染级校验负责。
    if expected_tabs and not actual_tabs:
        failures.append("toc_tab_stop_missing")
    expected_leaders = set(toc_expected.get("leader") or [])
    actual_leaders = set(toc_actual.get("leader_modes") or [])
    if expected_leaders and not expected_leaders.intersection(actual_leaders):
        failures.append("toc_leader_mismatch")

    reference_expected = dict(expected.get("references") or {})
    reference_actual = dict(actual.get("references") or {})
    expected_size = reference_expected.get("size_pt")
    actual_size = (reference_actual.get("baseline") or {}).get("size_pt")
    if expected_size is not None and actual_size is not None and not _close(actual_size, expected_size, 0.11):
        failures.append(f"reference_size:{actual_size}!={expected_size}")
    if int(reference_actual.get("superscript_entry_count", 0) or 0) > 0:
        failures.append("reference_superscript_contamination")

    # 版式回归基线：封面和目录必须保持潘涵合格样稿的结构特征。
    visual_baseline = dict(expected.get("guangxi_visual_baseline") or {})
    if visual_baseline:
        if visual_baseline.get("cover_rows") is not None and cover_actual.get("rows") != visual_baseline.get("cover_rows"):
            failures.append("guangxi_cover_rows_mismatch")
        if visual_baseline.get("cover_xml_columns") is not None and cover_actual.get("max_columns") != visual_baseline.get("cover_xml_columns"):
            failures.append("guangxi_cover_columns_mismatch")
        if visual_baseline.get("section_count") is not None and actual_sections < int(visual_baseline["section_count"]):
            failures.append("guangxi_section_count_too_few")
        baseline_leader = str(visual_baseline.get("toc_leader") or "").strip()
        if baseline_leader and baseline_leader not in set(toc_actual.get("leader_modes") or []):
            failures.append("guangxi_toc_leader_missing")
        # 静态同步目录至少要有一条真实目录项；只有目录标题或未更新的域
        # 不能被误判为合格版式。
        if str(visual_baseline.get("toc_delivery_mode") or "") == "static_sync":
            if int((actual.get("toc") or {}).get("entry_count", 0) or 0) <= 0:
                failures.append("guangxi_toc_entries_missing")

    return {
        "available": True,
        "passed": not failures,
        "failures": failures,
        "contract": expected,
        "actual": actual,
    }

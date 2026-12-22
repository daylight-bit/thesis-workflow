"""统一终稿质量门禁。

把容易在临时 Word 补丁中遗漏的检查集中到一个纯确定性模块：文件身份、
标题一致性、正文碎片段、目录制表位和参考文献上下标。该模块不修改 Word，
只生成可审计报告；正式入口在报告通过后才允许发布。
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Mapping
from zipfile import ZipFile

from docx import Document
from lxml import etree


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W_NS}


def _compact(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip()


def _paragraph_text(node: Any) -> str:
    parts: list[str] = []
    for child in node.xpath(".//w:t | .//w:tab", namespaces=NS):
        parts.append("\t" if child.tag == f"{{{W_NS}}}tab" else str(child.text or ""))
    return "".join(parts).strip()


def _body_paragraphs(root: Any) -> list[Any]:
    body = root.find(f"{{{W_NS}}}body")
    return list(body.findall(f"{{{W_NS}}}p")) if body is not None else []


def _find_reference_heading(paragraphs: list[Any]) -> int:
    for index, paragraph in enumerate(paragraphs):
        if _compact(_paragraph_text(paragraph)).lower() in {"参考文献", "references", "reference"}:
            return index
    return -1


def _reference_check(root: Any) -> dict[str, Any]:
    paragraphs = _body_paragraphs(root)
    heading_index = _find_reference_heading(paragraphs)
    if heading_index < 0:
        return {"available": False, "passed": False, "failures": ["参考文献标题缺失"], "entries": 0}
    failures: list[str] = []
    entries = 0
    superscript_entries: list[str] = []
    explicit_sizes: set[str] = set()
    for paragraph in paragraphs[heading_index + 1 :]:
        text = _paragraph_text(paragraph)
        if not text:
            continue
        if not re.match(r"^\[\d+\]", text):
            continue
        entries += 1
        if paragraph.xpath(".//w:r/w:rPr/w:vertAlign", namespaces=NS):
            superscript_entries.append(text[:30])
        explicit_sizes.update(
            str(node.get(f"{{{W_NS}}}val"))
            for node in paragraph.xpath(".//w:r/w:rPr/w:sz", namespaces=NS)
            if node.get(f"{{{W_NS}}}val")
        )
        if paragraph.xpath(".//w:r/w:rPr/w:vertAlign[@w:val='subscript']", namespaces=NS):
            failures.append(f"参考文献存在下标：{text[:30]}")
    if superscript_entries:
        failures.append("参考文献条目被误设为上标：" + "；".join(superscript_entries[:3]))
    if len(explicit_sizes) > 1:
        failures.append("参考文献条目存在多种直接字号：" + ",".join(sorted(explicit_sizes)))
    return {
        "available": True,
        "passed": not failures and entries > 0,
        "failures": failures if failures else ([] if entries else ["未找到参考文献条目"]),
        "entries": entries,
        "explicit_sizes": sorted(explicit_sizes),
        "superscript_entries": superscript_entries,
    }


def _toc_check(root: Any) -> dict[str, Any]:
    paragraphs = _body_paragraphs(root)
    toc_index = next((i for i, p in enumerate(paragraphs) if _compact(_paragraph_text(p)) in {"目录", "目 录"}), -1)
    if toc_index < 0:
        return {"available": False, "passed": False, "failures": ["目录标题缺失"], "entries": 0}
    end_index = next(
        (i for i in range(toc_index + 1, len(paragraphs)) if _compact(_paragraph_text(paragraphs[i])) in {"摘要", "摘 要"}),
        len(paragraphs),
    )
    entries = []
    failures: list[str] = []
    right_tabs: set[tuple[str, str]] = set()
    for paragraph in paragraphs[toc_index + 1 : end_index]:
        text = _paragraph_text(paragraph)
        if not text or "\t" not in text:
            continue
        title, page = text.rsplit("\t", 1)
        if not page.strip().isdigit():
            continue
        entries.append(text)
        tabs = paragraph.xpath("./w:pPr/w:tabs/w:tab", namespaces=NS)
        matching = [tab for tab in tabs if tab.get(f"{{{W_NS}}}val") == "right"]
        if len(matching) != 1:
            failures.append(f"目录页码右对齐制表位异常：{title[:30]}")
            continue
        tab = matching[0]
        right_tabs.add((str(tab.get(f"{{{W_NS}}}pos") or ""), str(tab.get(f"{{{W_NS}}}leader") or "")))
    if len(right_tabs) > 1:
        failures.append("目录页码制表位不统一：" + ",".join(f"{pos}/{leader}" for pos, leader in sorted(right_tabs)))
    if entries and any("  " in item for item in entries):
        failures.append("目录条目含疑似手动空格，不能用空格代替统一制表位")
    return {
        "available": True,
        "passed": bool(entries) and not failures,
        "failures": failures if failures else ([] if entries else ["未找到目录条目"]),
        "entries": len(entries),
        "right_tabs": [
            {"pos": pos, "leader": leader}
            for pos, leader in sorted(right_tabs)
        ],
    }


def _fragment_check(document: Document) -> dict[str, Any]:
    failures: list[str] = []
    paragraphs = document.paragraphs
    ref_started = False
    toc_started = False
    short_streak = 0
    runs: list[int] = []
    for paragraph in paragraphs:
        text = paragraph.text.strip()
        compact = _compact(text)
        if compact in {"目录", "目 录"}:
            toc_started = True
            continue
        if compact in {"摘要", "摘 要"}:
            toc_started = False
        if compact in {"参考文献", "References", "reference"}:
            ref_started = True
            continue
        if ref_started or toc_started or not text or paragraph.style.name.lower().startswith("heading"):
            continue
        if len(compact) <= 90:
            short_streak += 1
        else:
            if short_streak >= 8:
                runs.append(short_streak)
            short_streak = 0
    if short_streak >= 8:
        runs.append(short_streak)
    if runs:
        failures.append("正文存在连续碎片化短段：" + ",".join(map(str, runs)))
    return {"passed": not failures, "failures": failures, "fragmented_runs": runs}


def validate_final_docx(
    docx_path: str | Path,
    *,
    metadata: Mapping[str, Any],
    document_type: str = "thesis",
    quality_profile: str = "production",
    expected_filename: str = "",
    render_validation: Mapping[str, Any] | None = None,
    expected_cover_table_shape: tuple[int, int] | None = None,
) -> dict[str, Any]:
    path = Path(docx_path).expanduser().resolve()
    failures: list[str] = []
    warnings: list[str] = []
    if not path.exists() or path.suffix.lower() != ".docx":
        failures.append("Word 文件不存在或扩展名错误")
        return {"available": False, "passed": False, "failures": failures, "warnings": warnings, "path": str(path)}
    if expected_filename and path.name != expected_filename:
        # 构建阶段通常使用 staging 文件；由发布阶段校验最终文件名。
        warnings.append(f"staging 文件名为 {path.name}，预期交付名为 {expected_filename}")
    xml_text = ""
    try:
        document = Document(path)
        all_text = "\n".join(p.text for p in document.paragraphs)
        title = str(metadata.get("thesis_title") or metadata.get("title") or "").strip()
        fragmented = _fragment_check(document)
        failures.extend(fragmented.get("failures", []))
        if expected_cover_table_shape:
            shapes = [(len(t.rows), len(t.columns)) for t in document.tables]
            if expected_cover_table_shape not in shapes:
                failures.append(f"未找到要求的封面表格结构：{expected_cover_table_shape}，实际结构：{shapes[:4]}")
    except Exception as exc:  # pragma: no cover - 由最终门禁转成可读失败
        failures.append(f"Word 无法打开：{type(exc).__name__}")
        document = None

    with ZipFile(path) as archive:
        xml_text = archive.read("word/document.xml").decode("utf-8", errors="ignore")
        root = etree.fromstring(xml_text.encode("utf-8"))
    title = str(metadata.get("thesis_title") or metadata.get("title") or "").strip()
    if title and _compact(title) not in _compact(xml_text):
        failures.append("论文题目未在 Word 中找到")
    reference_report = _reference_check(root)
    toc_report = _toc_check(root)
    failures.extend(reference_report.get("failures", []))
    failures.extend(toc_report.get("failures", []))
    render = dict(render_validation or {})
    if str(quality_profile).lower() == "production":
        if not bool(render.get("available", False)) or not bool(render.get("passed", False)):
            failures.append("生产稿缺少通过的 WPS/LibreOffice 渲染验收")
    return {
        "available": True,
        "passed": not failures,
        "failures": failures,
        "warnings": warnings,
        "path": str(path),
        "expected_filename": expected_filename,
        "document_type": document_type,
        "quality_profile": quality_profile,
        "reference": reference_report,
        "toc": toc_report,
        "fragmented_paragraphs": fragmented if document is not None else {},
        "render_validation": render,
    }


def build_task_state(*, metadata: Mapping[str, Any], status: str, output_path: str | Path, quality_gate: Mapping[str, Any]) -> dict[str, Any]:
    """生成单一用户任务状态对象，避免不同入口各写一套阶段信息。"""
    return {
        "schema_version": 1,
        "status": str(status or "验收中"),
        "school": str(metadata.get("school_name") or "").strip(),
        "major": str(metadata.get("major") or "").strip(),
        "student_id": str(metadata.get("student_id") or "").strip(),
        "student_name": str(metadata.get("student_name") or "").strip(),
        "advisor": str(metadata.get("advisor") or "").strip(),
        "title": str(metadata.get("thesis_title") or "").strip(),
        "output_path": str(Path(output_path).expanduser().resolve()),
        "quality_gate_passed": bool(quality_gate.get("passed", False)),
        "quality_failures": list(quality_gate.get("failures", []) or []),
    }

"""批量分析用户提供的论文样稿，输出可继承的结构与版式经验。

输出含原文件名和标题，仅能保存在私有材料目录，不能作为脱敏经验直接外发。
统计对象为 document.xml 主文档（含表格），不等于正文净字数或全文语义审阅。
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

from docx import Document

from src.core.format_fingerprint import (
    FormatFingerprintError,
    aggregate_format_fingerprints,
    extract_format_fingerprint,
)

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _base_name(path: Path) -> str:
    return re.sub(r"\s*\(\d+\)(?=\.docx$)", "", path.name, flags=re.I)


def _char_count(value: str) -> int:
    return len(re.sub(r"\s+", "", value))


def _raw_text(path: Path) -> tuple[int, int, int]:
    with zipfile.ZipFile(path) as archive:
        main = ET.fromstring(archive.read("word/document.xml"))
        text = "".join(node.text or "" for node in main.findall(".//w:t", NS))
        paragraphs = len(main.findall(".//w:body/w:p", NS))
        tables = len(main.findall(".//w:body/w:tbl", NS))
        return _char_count(text), paragraphs, tables


def inspect(path: Path) -> dict[str, Any]:
    document = Document(str(path))
    paragraphs = [_clean(item.text) for item in document.paragraphs if _clean(item.text)]
    table_texts = []
    table_paragraphs = []
    seen_cells = set()

    def read_table(table):
        for row in table.rows:
            for cell in row.cells:
                # 横向/纵向合并单元格会在 row.cells 重复出现，只读底层节点一次。
                if cell._tc in seen_cells:
                    continue
                seen_cells.add(cell._tc)
                texts = [_clean(item.text) for item in cell.paragraphs if _clean(item.text)]
                table_texts.extend(texts)
                table_paragraphs.extend(texts)
                for nested in cell.tables:
                    read_table(nested)
    for table in document.tables:
        read_table(table)
    headings = []
    heading_counts: Counter[str] = Counter()
    for item in document.paragraphs:
        text = _clean(item.text)
        style = _clean(item.style.name if item.style is not None else "")
        if not text:
            continue
        if style.lower().startswith("heading") or style.startswith("标题") or re.match(r"^第[一二三四五六七八九十百]+章", text):
            headings.append({"style": style, "text": text[:120]})
            heading_counts[style or "pattern"] += 1
    raw_chars, raw_paragraphs, raw_tables = _raw_text(path)
    full_text = "\n".join(paragraphs + table_texts)
    try:
        format_fingerprint = extract_format_fingerprint(path)
    except FormatFingerprintError as exc:
        # 样稿统计仍可用于材料盘点，但版式指纹失败必须显式留下原因，
        # 不能让后续流程误以为已经完成了格式学习。
        format_fingerprint = {"available": False, "error": str(exc)}
    return {
        "file_name": path.name,
        "sample_group": _base_name(path),
        "sha256": _hash(path),
        "size_bytes": path.stat().st_size,
        "review_status": "extracted_not_semantically_verified",
        "privacy": "private_source_inventory",
        "extraction_difference_chars": raw_chars - _char_count(full_text),
        "python_docx": {
            "paragraph_count": len(paragraphs) + len(table_paragraphs),
            "char_count": len(re.sub(r"\s+", "", full_text)),
            "table_count": len(document.tables),
            "section_count": len(document.sections),
            "inline_shape_count": len(document.inline_shapes),
            "headings": headings,
            "heading_style_counts": dict(heading_counts),
        },
        "raw_ooxml": {
            "char_count": raw_chars,
            "paragraph_count": raw_paragraphs,
            "table_count": raw_tables,
        },
        "signals": {
            "has_abstract": "摘要" in full_text,
            "has_english_abstract": bool(re.search(r"\bAbstract\b", full_text, re.I)),
            "has_references": "参考文献" in full_text,
            "has_figures": bool(re.search(r"图\s*[一二三四五六七八九十0-9]+|图\s*[0-9]+[-—.]", full_text)),
            "has_tables": bool(re.search(r"表\s*[一二三四五六七八九十0-9]+|表\s*[0-9]+[-—.]", full_text)),
            "has_code_or_screenshots": bool(re.search(r"SpringBoot|Python|Vue|截图|测试用例|数据库|E-R|功能模块", full_text, re.I)),
            "chapter_six_plus_chars": None,
        },
        "format_fingerprint": format_fingerprint,
    }


def analyze(paths: list[Path]) -> dict[str, Any]:
    records = [inspect(path) for path in paths if not path.name.startswith("~$")]
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups[record["sample_group"]].append(record)
    group_summaries = []
    for name, items in sorted(groups.items()):
        char_counts = [item["python_docx"]["char_count"] for item in items]
        group_summaries.append(
            {
                "sample_group": name,
                "variant_count": len(items),
                "char_count_min": min(char_counts),
                "char_count_max": max(char_counts),
                "table_count_max": max(item["python_docx"]["table_count"] for item in items),
                "image_count_max": max(item["python_docx"]["inline_shape_count"] for item in items),
                "has_figures": any(item["signals"]["has_figures"] for item in items),
                "has_tables": any(item["signals"]["has_tables"] for item in items),
                "has_code_or_screenshots": any(item["signals"]["has_code_or_screenshots"] for item in items),
                "format_consensus": aggregate_format_fingerprints(
                    [item["format_fingerprint"] for item in items if item.get("format_fingerprint", {}).get("available", True)]
                ),
            }
        )
    major_counts = Counter()
    for record in records:
        name = record["file_name"]
        for major in ("会计学", "计算机科学与技术", "水利水电工程", "土木工程", "工程管理", "法学", "行政管理", "汉语言文学"):
            if major in name:
                major_counts[major] += 1
                break
    return {
        "schema_version": 1,
        "generated_by": "src/tools/analyze_reference_samples.py",
        "file_count": len(records),
        "major_file_counts": dict(major_counts),
        "group_count": len(group_summaries),
        "groups": group_summaries,
        "records": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    directory = Path(args.input_dir).expanduser().resolve()
    # Office 打开的临时锁文件（~$*.docx）不是用户材料，自动排除。
    paths = sorted(path for path in directory.glob("*.docx") if not path.name.startswith("~$"))
    if not paths:
        raise SystemExit(f"未找到 docx：{directory}")
    report = analyze(paths)
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output), "file_count": report["file_count"], "group_count": report["group_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

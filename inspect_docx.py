# -*- coding: utf-8 -*-
"""快速查看 Word 文档结构信息。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.core.docx_parser import quick_parse_docx


def main() -> None:
    parser = argparse.ArgumentParser(description="快速解析 .docx 并输出结构摘要")
    parser.add_argument("path", help="待分析的 .docx 文件路径")
    parser.add_argument("--json", action="store_true", dest="as_json", help="以 JSON 形式输出")
    parser.add_argument("--preview-lines", type=int, default=12, help="导入文本预览行数，默认 12")
    args = parser.parse_args()

    parsed = quick_parse_docx(args.path)
    summary = parsed.to_summary_dict()

    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    preview_lines = [
        line.strip()
        for line in str(parsed.import_text or "").splitlines()
        if line.strip()
    ][: max(1, int(args.preview_lines or 12))]

    print("=" * 60)
    print("DOCX 快速解析结果")
    print("=" * 60)
    print(f"文件: {Path(args.path).expanduser().resolve()}")
    print(f"标题: {summary.get('title') or '未识别'}")
    print(f"作者: {summary.get('creator') or '未识别'}")
    print(f"应用程序: {summary.get('application') or '未识别'}")
    print(f"页数: {summary.get('page_count') or '未知'}")
    print(f"段落数: {summary.get('paragraph_count', 0)}")
    print(f"非空段落数: {summary.get('nonempty_paragraph_count', 0)}")
    print(f"标题数: {summary.get('heading_count', 0)}")
    print(f"表格数: {summary.get('table_count', 0)}")
    print(f"字符数: {summary.get('char_count', 0)}")
    if summary.get("static_toc_mode"):
        print(
            "目录模式: 静态同步目录 "
            f"(可见目录项 {summary.get('static_toc_entry_count', 0)} 条, TOC 域数量 {summary.get('toc_field_count', 0)})"
        )
    else:
        print(f"目录域数量: {summary.get('toc_field_count', 0)}")

    headings = summary.get("headings", []) or []
    if headings:
        print("\n标题预览:")
        for item in headings[:10]:
            print(f"  L{item.get('level', 0)} [{item.get('index', 0)}] {item.get('text', '')}")

    tables = summary.get("tables", []) or []
    if tables:
        print("\n表格预览:")
        for item in tables[:5]:
            print(
                f"  表格{item.get('index', 0)}: "
                f"{item.get('row_count', 0)} 行 x {item.get('column_count', 0)} 列"
            )

    if preview_lines:
        print("\n导入文本预览:")
        for line in preview_lines:
            print(f"  {line}")


if __name__ == "__main__":
    main()

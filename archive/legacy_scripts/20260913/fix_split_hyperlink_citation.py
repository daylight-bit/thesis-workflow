from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from pathlib import Path


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_格式题注交叉引用修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\split_hyperlink_citation_fix_report.json"


def counts(path: Path) -> dict[str, int]:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(1 for n in names if n.startswith("word/media/")),
        "embeddings": sum(1 for n in names if n.startswith("word/embeddings/")),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "tables_xml": xml.count("<w:tbl>"),
        "omml": xml.count("<m:oMath"),
        "error_refs": xml.count("错误!未找到引用源"),
        "raw_22": xml.count(">22<"),
        "raw_30": xml.count(">30<"),
    }


def rewrite_member(path: Path, member: str, data: bytes) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(temp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, data if item.filename == member else src.read(item.filename))
    tmp.replace(path)


def main() -> None:
    before = counts(DOCX)
    with zipfile.ZipFile(DOCX) as z:
        xml = z.read("word/document.xml").decode("utf-8")

    # 处理“文献[22]”这种被 WPS/Word 拆成 HYPERLINK 域的旧引用。
    pattern = re.compile(
        r'(<w:r[^>]*>\s*<w:rPr>.*?</w:rPr>\s*<w:t>\[</w:t>\s*</w:r>)'
        r'\s*<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        r'\s*<w:r><w:instrText[^>]*>.*?</w:instrText></w:r>'
        r'\s*<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        r'\s*<w:r><w:rPr>.*?</w:rPr><w:t>22</w:t></w:r>'
        r'\s*<w:r><w:rPr>.*?</w:rPr><w:fldChar w:fldCharType="end"/></w:r>'
        r'\s*<w:r><w:rPr>.*?</w:rPr><w:t>\]</w:t></w:r>',
        flags=re.S,
    )
    replacement = (
        '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>[16]</w:t></w:r>'
    )
    xml, replaced = pattern.subn(replacement, xml)
    rewrite_member(DOCX, "word/document.xml", xml.encode("utf-8"))
    after = counts(DOCX)
    report = {
        "docx": str(DOCX),
        "split_hyperlink_22_replaced": replaced,
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": {k: before[k] == after[k] for k in ["media", "embeddings", "objects", "drawings", "tables_xml", "omml", "error_refs"]},
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

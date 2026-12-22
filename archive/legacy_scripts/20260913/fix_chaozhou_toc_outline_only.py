from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
SOURCE = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_引用自然化修正版.docx"
OUTPUT = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_终稿候选_目录大纲修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\toc_outline_fix_report.json"

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def qn(name: str) -> str:
    return W + name


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS)).strip()


def package_counts(path: Path) -> dict[str, int]:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(name.startswith("word/media/") for name in names),
        "embeddings": sum(name.startswith("word/embeddings/") for name in names),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "tables_xml": xml.count("<w:tbl>"),
        "omml": xml.count("<m:oMath"),
        "error_refs": xml.count("错误!未找到引用源"),
    }


def rewrite_document_xml(path: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, data if item.filename == "word/document.xml" else src.read(item.filename))
    tmp.replace(path)


def remove_child(parent: etree._Element, local: str) -> int:
    removed = 0
    tag = qn(local)
    for child in list(parent):
        if child.tag == tag:
            parent.remove(child)
            removed += 1
    return removed


def strip_toc_outline(root: etree._Element) -> dict:
    paras = root.xpath(".//w:body/w:p", namespaces=NS)
    toc_start = None
    body_intro = None
    for idx, p in enumerate(paras):
        if toc_start is None and text_of(p) in {"目录", "目    录"}:
            toc_start = idx
            continue
        if toc_start is not None and text_of(p) == "引言":
            body_intro = idx
            break
    if toc_start is None or body_intro is None or body_intro <= toc_start:
        raise RuntimeError("未能可靠定位目录区域与正文引言")

    changed = []
    for idx in range(toc_start, body_intro):
        p = paras[idx]
        ppr = p.find("./w:pPr", namespaces=NS)
        if ppr is None:
            continue
        removed_outline = remove_child(ppr, "outlineLvl")
        removed_style = 0
        pstyle = ppr.find("./w:pStyle", namespaces=NS)
        if pstyle is not None:
            val = pstyle.get(qn("val")) or ""
            if val.lower().startswith("heading") or val in {"1", "2", "3", "4", "5", "6", "7", "8", "9"}:
                ppr.remove(pstyle)
                removed_style = 1
        if removed_outline or removed_style:
            changed.append({
                "paragraph_index": idx,
                "text": text_of(p),
                "removed_outline": removed_outline,
                "removed_heading_style": removed_style,
            })

    remaining_toc_outline = []
    for idx in range(toc_start, body_intro):
        p = paras[idx]
        ol = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
        ps = p.find("./w:pPr/w:pStyle", namespaces=NS)
        if ol is not None or ps is not None:
            remaining_toc_outline.append({
                "paragraph_index": idx,
                "text": text_of(p),
                "outline": ol.get(qn("val")) if ol is not None else None,
                "style": ps.get(qn("val")) if ps is not None else None,
            })
    return {
        "toc_start_paragraph": toc_start,
        "body_intro_paragraph": body_intro,
        "changed_count": len(changed),
        "changed_sample": changed[:80],
        "remaining_toc_outline_or_style": remaining_toc_outline[:80],
        "remaining_count": len(remaining_toc_outline),
    }


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, OUTPUT)
    before = package_counts(OUTPUT)
    with zipfile.ZipFile(OUTPUT) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
    result = strip_toc_outline(root)
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_document_xml(OUTPUT, data)
    after = package_counts(OUTPUT)
    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "method": "仅清理目录区域的大纲级别/标题样式，不改正文标题、图表、公式和页眉页脚",
        "before_counts": before,
        "after_counts": after,
        "object_counts_preserved": before == after,
        **result,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

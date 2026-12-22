from __future__ import annotations

import json
import os
import tempfile
import zipfile
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_格式题注交叉引用修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\split_hyperlink_citation_lxml_report.json"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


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


def text_of(p: etree._Element) -> str:
    return "".join(t.text or "" for t in p.xpath(".//w:t", namespaces=NS)).strip()


def make_sup_run(text: str) -> etree._Element:
    r = etree.Element(W + "r")
    rpr = etree.SubElement(r, W + "rPr")
    va = etree.SubElement(rpr, W + "vertAlign")
    va.set(W + "val", "superscript")
    t = etree.SubElement(r, W + "t")
    t.text = text
    return r


def fix_paragraph(p: etree._Element) -> bool:
    children = list(p)
    changed = False
    i = 0
    while i < len(children):
        child = children[i]
        if child.tag != W + "r":
            i += 1
            continue
        texts = child.xpath("./w:t/text()", namespaces=NS)
        if texts != ["["]:
            i += 1
            continue
        end = None
        replacement = None
        for j in range(i + 1, min(i + 8, len(children))):
            cj = children[j]
            if cj.xpath("./w:t/text()", namespaces=NS) == ["22"]:
                replacement = "[16]"
            if cj.xpath("./w:t/text()", namespaces=NS) == ["30"]:
                replacement = "[15-16]"
            if cj.xpath("./w:t/text()", namespaces=NS) == ["]"]:
                end = j
                break
        if replacement and end is not None:
            insert_at = p.index(children[i])
            for old in children[i:end + 1]:
                p.remove(old)
            p.insert(insert_at, make_sup_run(replacement))
            changed = True
            children = list(p)
            i = insert_at + 1
            continue
        i += 1
    return changed


def main() -> None:
    before = counts(DOCX)
    with zipfile.ZipFile(DOCX) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    changed = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p)
        if "[22]" in text or "[30]" in text:
            changed += int(fix_paragraph(p))
    rewrite_member(DOCX, "word/document.xml", etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"))
    after = counts(DOCX)
    report = {
        "docx": str(DOCX),
        "paragraphs_changed": changed,
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": before == after,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

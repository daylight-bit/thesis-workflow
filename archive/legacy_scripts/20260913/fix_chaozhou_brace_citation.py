from __future__ import annotations

import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
SOURCE = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_终稿候选_目录大纲修正版.docx"
OUTPUT = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_终稿候选_引用残留修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\brace_citation_fix_report.json"

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def qn(name: str) -> str:
    return W + name


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS))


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


def set_superscript(run: etree._Element) -> None:
    rpr = run.find("./w:rPr", namespaces=NS)
    if rpr is None:
        rpr = etree.Element(qn("rPr"))
        run.insert(0, rpr)
    for child in list(rpr):
        if child.tag == qn("vertAlign"):
            rpr.remove(child)
    va = etree.Element(qn("vertAlign"))
    va.set(qn("val"), "superscript")
    rpr.append(va)


def clone_rpr(run: etree._Element) -> etree._Element | None:
    rpr = run.find("./w:rPr", namespaces=NS)
    return None if rpr is None else etree.fromstring(etree.tostring(rpr))


def make_run(text: str, rpr: etree._Element | None = None, superscript: bool = False) -> etree._Element:
    run = etree.Element(qn("r"))
    if rpr is not None:
        run.append(etree.fromstring(etree.tostring(rpr)))
    if superscript:
        set_superscript(run)
    t = etree.SubElement(run, qn("t"))
    t.text = text
    return run


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, OUTPUT)
    before = package_counts(OUTPUT)
    with zipfile.ZipFile(OUTPUT) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))

    changed = []
    for pidx, p in enumerate(root.xpath(".//w:p", namespaces=NS)):
        for run in list(p.xpath("./w:r", namespaces=NS)):
            txt = text_of(run)
            if "{21}" not in txt:
                continue
            parent = run.getparent()
            if parent is None:
                continue
            rpr = clone_rpr(run)
            parts = txt.split("{21}")
            insert_at = parent.index(run)
            parent.remove(run)
            offset = 0
            if parts[0]:
                parent.insert(insert_at + offset, make_run(parts[0], rpr, False))
                offset += 1
            parent.insert(insert_at + offset, make_run("[7]", rpr, True))
            offset += 1
            if len(parts) > 1 and parts[1]:
                parent.insert(insert_at + offset, make_run(parts[1], rpr, False))
            changed.append({"paragraph_index": pidx, "old": txt, "new_marker": "[7]"})

    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_document_xml(OUTPUT, data)
    after = package_counts(OUTPUT)
    with zipfile.ZipFile(OUTPUT) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "changed_count": len(changed),
        "changed": changed,
        "before_counts": before,
        "after_counts": after,
        "object_counts_preserved": before == after,
        "remaining_brace_21": "{21}" in xml,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

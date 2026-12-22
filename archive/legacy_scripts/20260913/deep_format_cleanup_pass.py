from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_格式题注交叉引用修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\format_caption_xref_cleanup_report.json"

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main", "m": "http://schemas.openxmlformats.org/officeDocument/2006/math"}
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


def has_object_or_formula(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:drawing|.//w:object|.//m:oMath", namespaces=NS))


def ensure_rpr(run: etree._Element) -> etree._Element:
    rpr = run.find(W + "rPr")
    if rpr is None:
        rpr = etree.Element(W + "rPr")
        run.insert(0, rpr)
    return rpr


def set_superscript(run: etree._Element) -> None:
    rpr = ensure_rpr(run)
    for child in list(rpr):
        if child.tag == W + "vertAlign":
            rpr.remove(child)
    va = etree.Element(W + "vertAlign")
    va.set(W + "val", "superscript")
    rpr.append(va)


def make_run(text: str, superscript: bool = False) -> etree._Element:
    r = etree.Element(W + "r")
    t = etree.SubElement(r, W + "t")
    t.text = text
    if superscript:
        set_superscript(r)
    return r


def replace_full_paragraph_text_with_cite_runs(p: etree._Element, text: str) -> int:
    if has_object_or_formula(p):
        return 0
    normalized = text.replace("[22]", "[16]").replace("[30]", "[15-16]")
    normalized = re.sub(r"\[(\d+)\s+\]", r"[\1]", normalized)
    if not re.search(r"\[\d+(?:[-,，]\d+)*\]", normalized):
        if normalized != text:
            for r in p.xpath("./w:r", namespaces=NS):
                p.remove(r)
            p.append(make_run(normalized))
            return 1
        return 0
    for r in p.xpath("./w:r", namespaces=NS):
        p.remove(r)
    pos = 0
    for m in re.finditer(r"\[\d+(?:[-,，]\d+)*\]", normalized):
        if m.start() > pos:
            p.append(make_run(normalized[pos:m.start()]))
        p.append(make_run(m.group(0), superscript=True))
        pos = m.end()
    if pos < len(normalized):
        p.append(make_run(normalized[pos:]))
    return 1


def fix_citation_runs_in_place(p: etree._Element) -> int:
    changed = 0
    for r in p.xpath(".//w:r", namespaces=NS):
        run_texts = r.xpath("./w:t", namespaces=NS)
        if not run_texts:
            continue
        joined = "".join(t.text or "" for t in run_texts)
        new_joined = joined.replace("[22]", "[16]").replace("[30]", "[15-16]")
        new_joined = re.sub(r"\[(\d+)\s+\]", r"[\1]", new_joined)
        if new_joined != joined:
            run_texts[0].text = new_joined
            for t in run_texts[1:]:
                t.text = ""
            joined = new_joined
            changed = 1
        if re.search(r"\[\d+(?:[-,，]\d+)*\]", joined):
            set_superscript(r)
            changed = 1
    return changed


def analyze(root: etree._Element) -> dict:
    cited = set()
    not_super = []
    refs = set()
    in_refs = False
    for idx, p in enumerate(root.xpath(".//w:p", namespaces=NS)):
        text = text_of(p)
        if text == "参考文献":
            in_refs = True
            continue
        if in_refs:
            m = re.match(r"^\[(\d+)\]", text)
            if m:
                refs.add(int(m.group(1)))
        normalized = text.replace("，", ",")
        for m in re.finditer(r"\[(\d+(?:[-,]\d+)*)\]", normalized):
            for part in m.group(1).split(","):
                if "-" in part:
                    a, b = part.split("-", 1)
                    if a.isdigit() and b.isdigit():
                        cited.update(range(int(a), int(b) + 1))
                elif part.isdigit():
                    cited.add(int(part))
        if re.search(r"\[\d+(?:[-,]\d+)*\]", normalized) and not p.xpath(".//w:vertAlign[@w:val='superscript']", namespaces=NS):
            not_super.append({"paragraph_index": idx, "text": text[:160]})
    return {
        "cited_numbers": sorted(cited),
        "reference_numbers": sorted(refs),
        "missing_references_for_cites": sorted(cited - refs),
        "uncited_references": sorted(refs - cited),
        "not_superscript_count": len(not_super),
        "not_superscript_samples": not_super[:30],
    }


def main() -> None:
    before = counts(DOCX)
    with zipfile.ZipFile(DOCX, "r") as z:
        root = etree.fromstring(z.read("word/document.xml"))
    changed = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p)
        if "[22]" in text or "[30]" in text or re.search(r"\[\d+(?:\s*[-,，]\s*\d+)*\]", text):
            if has_object_or_formula(p):
                changed += fix_citation_runs_in_place(p)
            else:
                changed += replace_full_paragraph_text_with_cite_runs(p, text)
    rewrite_member(DOCX, "word/document.xml", etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"))
    with zipfile.ZipFile(DOCX, "r") as z:
        final_root = etree.fromstring(z.read("word/document.xml"))
    report = {
        "docx": str(DOCX),
        "paragraphs_rebuilt_for_citations": changed,
        "citation_report": analyze(final_root),
        "package_before": before,
        "package_after": counts(DOCX),
        "package_counts_preserved": before == counts(DOCX),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

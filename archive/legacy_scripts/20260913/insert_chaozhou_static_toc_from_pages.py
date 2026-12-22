from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_preserve_layout_revision\潮州智联大厦空调工程设计_按原稿版式修订完成.docx"
PAGES_JSON = BASE / r"output\chaozhou_preserve_layout_revision\heading_pages_find.json"
REPORT = BASE / r"output\chaozhou_preserve_layout_revision\insert_static_toc_report.json"

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def qn(local: str) -> str:
    return W + local


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS)).strip()


def package_counts(path: Path) -> dict[str, int]:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "paragraphs_xml": xml.count("<w:p"),
        "tables_xml": xml.count("<w:tbl>"),
        "media": sum(1 for name in names if name.startswith("word/media/")),
        "embeddings": sum(1 for name in names if name.startswith("word/embeddings/")),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "omml": xml.count("<m:oMath"),
        "error_refs": xml.count("错误!未找到引用源"),
        "font_hits": {name: xml.count(name) for name in ["Arial", "Calibri", "等线"]},
    }


def rewrite_member(path: Path, member: str, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, data if item.filename == member else src.read(item.filename))
    tmp.replace(path)


def remove_children(parent: etree._Element, local: str) -> None:
    tag = qn(local)
    for item in list(parent):
        if item.tag == tag:
            parent.remove(item)


def ensure_child(parent: etree._Element, local: str, before: str | None = None) -> etree._Element:
    found = parent.find(qn(local))
    if found is not None:
        return found
    elem = etree.Element(qn(local))
    if before:
        before_tag = qn(before)
        for index, item in enumerate(parent):
            if item.tag == before_tag:
                parent.insert(index, elem)
                return elem
    parent.append(elem)
    return elem


def set_rfonts(rpr: etree._Element, east_asia: str, ascii_font: str = "Times New Roman") -> None:
    remove_children(rpr, "rFonts")
    rf = etree.Element(qn("rFonts"))
    rf.set(qn("eastAsia"), east_asia)
    rf.set(qn("ascii"), ascii_font)
    rf.set(qn("hAnsi"), ascii_font)
    rf.set(qn("cs"), ascii_font)
    rpr.insert(0, rf)


def set_size(rpr: etree._Element, size: str) -> None:
    remove_children(rpr, "sz")
    remove_children(rpr, "szCs")
    for local in ("sz", "szCs"):
        elem = etree.Element(qn(local))
        elem.set(qn("val"), size)
        rpr.append(elem)


def make_run(text: str, east_asia: str = "宋体", size: str = "24") -> etree._Element:
    r = etree.Element(qn("r"))
    rpr = etree.SubElement(r, qn("rPr"))
    set_rfonts(rpr, east_asia)
    set_size(rpr, size)
    t = etree.SubElement(r, qn("t"))
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return r


def make_title() -> etree._Element:
    p = etree.Element(qn("p"))
    ppr = etree.SubElement(p, qn("pPr"))
    jc = etree.SubElement(ppr, qn("jc"))
    jc.set(qn("val"), "center")
    spacing = etree.SubElement(ppr, qn("spacing"))
    spacing.set(qn("line"), "360")
    spacing.set(qn("lineRule"), "auto")
    rpr = etree.SubElement(ppr, qn("rPr"))
    set_rfonts(rpr, "黑体")
    set_size(rpr, "32")
    p.append(make_run("目录", "黑体", "32"))
    return p


def make_entry(item: dict) -> etree._Element:
    level = int(item["Level"])
    text = str(item["Text"])
    page = str(item["Page"])
    p = etree.Element(qn("p"))
    ppr = etree.SubElement(p, qn("pPr"))
    tabs = etree.SubElement(ppr, qn("tabs"))
    tab = etree.SubElement(tabs, qn("tab"))
    tab.set(qn("val"), "right")
    tab.set(qn("leader"), "dot")
    tab.set(qn("pos"), "9000")
    ind = etree.SubElement(ppr, qn("ind"))
    ind.set(qn("left"), str((level - 1) * 420))
    spacing = etree.SubElement(ppr, qn("spacing"))
    spacing.set(qn("line"), "360")
    spacing.set(qn("lineRule"), "auto")
    rpr = etree.SubElement(ppr, qn("rPr"))
    east_asia = "黑体" if level == 1 else "宋体"
    set_rfonts(rpr, east_asia)
    set_size(rpr, "24")
    p.append(make_run(text, east_asia, "24"))
    tab_run = etree.Element(qn("r"))
    tab_run.append(etree.Element(qn("tab")))
    p.append(tab_run)
    p.append(make_run(page, east_asia, "24"))
    return p


def is_old_toc_sdt(elem: etree._Element) -> bool:
    if elem.tag != qn("sdt"):
        return False
    txt = text_of(elem)
    return "目录" in txt or "工程简介" in txt or "参考文献" in txt or "冷热源的经济性" in txt


def paragraph_outline_level(elem: etree._Element) -> int | None:
    if elem.tag != qn("p"):
        return None
    ol = elem.find("./w:pPr/w:outlineLvl", namespaces=NS)
    if ol is None or ol.get(qn("val")) not in {"0", "1", "2"}:
        return None
    return int(ol.get(qn("val"))) + 1


def has_section_properties(elem: etree._Element) -> bool:
    return bool(elem.xpath(".//w:sectPr", namespaces=NS))


def find_actual_body_start(body: etree._Element) -> int | None:
    for idx, elem in enumerate(list(body)):
        if elem.tag != qn("p"):
            continue
        if text_of(elem) == "引言" and paragraph_outline_level(elem) == 1:
            return idx
    return None


def is_static_toc_title(elem: etree._Element) -> bool:
    if elem.tag != qn("p"):
        return False
    return text_of(elem) == "目录" and paragraph_outline_level(elem) is None


def main() -> None:
    toc_items = json.loads(PAGES_JSON.read_text(encoding="utf-8-sig"))
    before = package_counts(DOCX)
    with zipfile.ZipFile(DOCX) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
    body = root.find(".//w:body", namespaces=NS)
    assert body is not None
    removed = []
    actual_body_start = find_actual_body_start(body)
    first_index = None
    body_children = list(body)
    search_end = actual_body_start if actual_body_start is not None else len(body_children)
    for idx, elem in enumerate(body_children[:search_end]):
        if is_old_toc_sdt(elem) or is_static_toc_title(elem):
            if first_index is None:
                first_index = idx
    if first_index is not None:
        for idx, elem in enumerate(body_children[first_index:search_end], start=first_index):
            if has_section_properties(elem):
                continue
            elem_text = text_of(elem)
            if elem_text or elem.tag == qn("sdt"):
                removed.append({"index": idx, "text": elem_text[:120]})
                body.remove(elem)
    else:
        for idx, elem in enumerate(body_children):
            if is_old_toc_sdt(elem):
                if first_index is None:
                    first_index = idx
                elem_text = text_of(elem)
                removed.append({"index": idx, "text": text_of(elem)[:120]})
                body.remove(elem)
    if first_index is None:
        for idx, elem in enumerate(list(body)):
            if text_of(elem) == "引言":
                first_index = idx
                break
    if first_index is None:
        first_index = 47
    nodes = [make_title()] + [make_entry(item) for item in toc_items if item.get("Found", True)]
    for offset, node in enumerate(nodes):
        body.insert(first_index + offset, node)
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_member(DOCX, "word/document.xml", data)
    after = package_counts(DOCX)
    with zipfile.ZipFile(DOCX) as zf:
        final_root = etree.fromstring(zf.read("word/document.xml"))
    toc_texts = []
    in_toc = False
    for p in final_root.xpath(".//w:body/w:p", namespaces=NS):
        txt = text_of(p)
        if txt == "目录":
            in_toc = True
        elif in_toc and txt == "引言":
            break
        if in_toc and txt:
            toc_texts.append(txt)
    report = {
        "path": str(DOCX),
        "before": before,
        "after": after,
        "core_counts_preserved": {
            key: before[key] == after[key]
            for key in ["tables_xml", "media", "embeddings", "objects", "drawings", "omml", "error_refs"]
        },
        "removed_old_toc_blocks": removed,
        "insert_index": first_index,
        "toc_count": len(nodes) - 1,
        "toc_texts": toc_texts,
        "old_toc_residue": any(token in "".join(toc_texts) for token in ["B座4004", "13结论", "谢辞", "附录51", "9.3冷却水泵"]),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

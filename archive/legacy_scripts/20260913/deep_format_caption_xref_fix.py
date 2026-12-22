from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
SOURCE = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_自然语气降重检查版.docx"
OUTPUT = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_格式题注交叉引用修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\format_caption_xref_deep_fix_report.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def qn(tag: str) -> str:
    prefix, name = tag.split(":")
    return {"w": W}[prefix] + name


def package_counts(path: Path) -> dict[str, int]:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return {
        "media": sum(1 for name in names if name.startswith("word/media/")),
        "embeddings": sum(1 for name in names if name.startswith("word/embeddings/")),
        "objects": xml.count("<w:object"),
        "drawings": xml.count("<w:drawing"),
        "tables_xml": xml.count("<w:tbl>"),
        "omml": xml.count("<m:oMath"),
        "error_refs": xml.count("错误!未找到引用源"),
        "document_xml_entries": names.count("word/document.xml"),
    }


def rewrite_docx_member(path: Path, member_name: str, data: bytes) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    temp_path = Path(temp_name)
    temp_path.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            if item.filename == member_name:
                dst.writestr(item, data)
            else:
                dst.writestr(item, src.read(item.filename))
    temp_path.replace(path)


def text_of(p: etree._Element) -> str:
    return "".join(t.text or "" for t in p.xpath(".//w:t", namespaces=NS)).strip()


def is_in_table(p: etree._Element) -> bool:
    return any(a.tag == W + "tbl" for a in p.iterancestors())


def has_object_or_formula(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:drawing|.//w:object|.//m:oMath", namespaces=NS))


def has_complex_content(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:drawing|.//w:object|.//m:oMath|.//w:fldChar|.//w:instrText", namespaces=NS))


def get_or_add(parent: etree._Element, tag: str, before: str | None = None) -> etree._Element:
    found = parent.find(qn(tag))
    if found is not None:
        return found
    elem = etree.Element(qn(tag))
    if before:
        before_q = qn(before)
        for idx, child in enumerate(parent):
            if child.tag == before_q:
                parent.insert(idx, elem)
                return elem
    parent.append(elem)
    return elem


def clear_children_by_tag(parent: etree._Element, tag: str) -> None:
    q = qn(tag)
    for child in list(parent):
        if child.tag == q:
            parent.remove(child)


def set_p_style(p: etree._Element, style: str | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children_by_tag(ppr, "w:pStyle")
    if style:
        pstyle = etree.Element(W + "pStyle")
        pstyle.set(W + "val", style)
        ppr.insert(0, pstyle)


def set_outline_level(p: etree._Element, level: int | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children_by_tag(ppr, "w:outlineLvl")
    if level is not None:
        ol = etree.Element(W + "outlineLvl")
        ol.set(W + "val", str(level - 1))
        ppr.append(ol)


def set_spacing(p: etree._Element, line: str = "400", rule: str = "exact", before: str | None = None, after: str | None = None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    spacing = get_or_add(ppr, "w:spacing")
    spacing.set(W + "line", line)
    spacing.set(W + "lineRule", rule)
    if before is not None:
        spacing.set(W + "before", before)
    if after is not None:
        spacing.set(W + "after", after)


def set_indent(p: etree._Element, first_line: str | None = None, left: str | None = None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    ind = get_or_add(ppr, "w:ind")
    if first_line is None:
        ind.attrib.pop(W + "firstLine", None)
    else:
        ind.set(W + "firstLine", first_line)
    if left is None:
        ind.attrib.pop(W + "left", None)
    else:
        ind.set(W + "left", left)


def set_jc(p: etree._Element, val: str | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children_by_tag(ppr, "w:jc")
    if val:
        jc = etree.Element(W + "jc")
        jc.set(W + "val", val)
        ppr.append(jc)


def set_keep_next(p: etree._Element, keep: bool = True) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children_by_tag(ppr, "w:keepNext")
    if keep:
        ppr.append(etree.Element(W + "keepNext"))


def ensure_rpr(run: etree._Element) -> etree._Element:
    rpr = run.find(W + "rPr")
    if rpr is None:
        rpr = etree.Element(W + "rPr")
        run.insert(0, rpr)
    return rpr


def set_run_font(run: etree._Element, east_asia: str = "宋体", ascii_font: str = "Times New Roman", size: str = "24", bold: bool | None = None, superscript: bool | None = None) -> None:
    rpr = ensure_rpr(run)
    clear_children_by_tag(rpr, "w:rFonts")
    rf = etree.Element(W + "rFonts")
    rf.set(W + "ascii", ascii_font)
    rf.set(W + "hAnsi", ascii_font)
    rf.set(W + "eastAsia", east_asia)
    rf.set(W + "cs", ascii_font)
    rpr.insert(0, rf)
    for tag in ("w:sz", "w:szCs"):
        clear_children_by_tag(rpr, tag)
        elem = etree.Element(qn(tag))
        elem.set(W + "val", size)
        rpr.append(elem)
    clear_children_by_tag(rpr, "w:b")
    clear_children_by_tag(rpr, "w:bCs")
    if bold:
        rpr.append(etree.Element(W + "b"))
        rpr.append(etree.Element(W + "bCs"))
    if superscript is not None:
        clear_children_by_tag(rpr, "w:vertAlign")
        if superscript:
            va = etree.Element(W + "vertAlign")
            va.set(W + "val", "superscript")
            rpr.append(va)


def style_runs(p: etree._Element, east_asia: str, ascii_font: str, size: str, bold: bool | None = None, superscript: bool | None = None) -> None:
    for run in p.xpath("./w:r", namespaces=NS):
        if run.find(W + "t") is not None:
            set_run_font(run, east_asia=east_asia, ascii_font=ascii_font, size=size, bold=bold, superscript=superscript)


def make_run(text: str, template_rpr: etree._Element | None = None, superscript: bool = False) -> etree._Element:
    r = etree.Element(W + "r")
    if template_rpr is not None:
        r.append(deepcopy(template_rpr))
    if superscript:
        set_run_font(r, size="24", superscript=True)
    t = etree.SubElement(r, W + "t")
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return r


def rebuild_text_runs_with_superscript_citations(p: etree._Element) -> int:
    if has_object_or_formula(p):
        return 0
    runs = p.xpath("./w:r", namespaces=NS)
    if not runs:
        return 0
    full = "".join("".join(t.text or "" for t in r.xpath(".//w:t", namespaces=NS)) for r in runs)
    if not re.search(r"\[\d+(?:\s*[-,，]\s*\d+)*\]", full):
        return 0
    normalized = re.sub(r"\[(\d+)\s+\]", r"[\1]", full)
    normalized = normalized.replace("，", ",")
    first_rpr = runs[0].find(W + "rPr")
    new_runs: list[etree._Element] = []
    pos = 0
    changed = full != normalized
    for m in re.finditer(r"\[\d+(?:\s*[-,]\s*\d+)*\]", normalized):
        if m.start() > pos:
            new_runs.append(make_run(normalized[pos:m.start()], first_rpr, superscript=False))
        cite_text = re.sub(r"\s+", "", m.group(0))
        new_runs.append(make_run(cite_text, first_rpr, superscript=True))
        pos = m.end()
        changed = True
    if pos < len(normalized):
        new_runs.append(make_run(normalized[pos:], first_rpr, superscript=False))
    for r in runs:
        p.remove(r)
    for r in new_runs:
        p.append(r)
    return int(changed)


def heading_level(text: str) -> int | None:
    if re.search(r"\t\d+$", text):
        return None
    if re.search(r"[：:；;。,.，]$", text):
        return None
    if len(text) > 45:
        return None
    if text in {"引言", "结论"}:
        return 1
    if re.match(r"^\d+\.\d+\.\d+\s*\S+", text):
        return 3
    if re.match(r"^\d+\.\d+\s*\S+", text):
        return 2
    if re.match(r"^\d+\s*\S+", text):
        return 1
    if text == "11  空调系统自动化设计":
        return 1
    return None


def is_special_title(text: str) -> str | None:
    if text in {"摘要", "Abstract", "目录", "结论", "参考文献"}:
        return text
    return None


def caption_type(text: str) -> str | None:
    clean = text.replace("−", "-").replace("－", "-").strip()
    if re.match(r"^表\s*\d+\s*-\s*\d+\s*\S+", clean):
        return "table"
    if re.match(r"^图\s*\d+\s*-\s*\d+\s*(?!是)\S+", clean):
        return "figure"
    return None


def normalize_caption_text(text: str) -> str:
    text = text.replace("−", "-").replace("－", "-")
    text = re.sub(r"^([图表])\s*(\d+)\s*-\s*(\d+)\s*", r"\1\2-\3 ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def set_visible_text_preserve_first_run(p: etree._Element, text: str) -> None:
    runs = p.xpath("./w:r", namespaces=NS)
    if not runs:
        r = etree.SubElement(p, W + "r")
        etree.SubElement(r, W + "t").text = text
        return
    first = runs[0]
    texts = first.xpath(".//w:t", namespaces=NS)
    if not texts:
        etree.SubElement(first, W + "t").text = text
    else:
        texts[0].text = text
        for t in texts[1:]:
            t.text = ""
    for r in runs[1:]:
        for t in r.xpath(".//w:t", namespaces=NS):
            t.text = ""


def previous_meaningful_sibling(elem: etree._Element) -> etree._Element | None:
    prev = elem.getprevious()
    while prev is not None:
        if prev.tag == W + "p" and text_of(prev) == "":
            prev = prev.getprevious()
            continue
        return prev
    return None


def next_meaningful_sibling(elem: etree._Element) -> etree._Element | None:
    nxt = elem.getnext()
    while nxt is not None:
        if nxt.tag == W + "p" and text_of(nxt) == "":
            nxt = nxt.getnext()
            continue
        return nxt
    return nxt


def table_has_top_caption(p: etree._Element) -> bool:
    nxt = next_meaningful_sibling(p)
    return nxt is not None and nxt.tag == W + "tbl"


def figure_has_prev_object(p: etree._Element) -> bool:
    prev = previous_meaningful_sibling(p)
    if prev is None:
        return False
    return bool(prev.xpath(".//w:drawing|.//w:object", namespaces=NS))


def collect_old_toc_pages(paragraphs: list[etree._Element]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    in_toc = False
    for p in paragraphs:
        text = text_of(p)
        if text == "目录":
            in_toc = True
            continue
        if in_toc and text == "引言":
            break
        if not in_toc:
            continue
        m = re.match(r"^(.*?)(\d+)$", text)
        if m:
            mapping[m.group(1).strip()] = m.group(2)
    return mapping


def make_toc_title() -> etree._Element:
    p = etree.Element(W + "p", nsmap={"w": NS["w"]})
    r = etree.SubElement(p, W + "r")
    t = etree.SubElement(r, W + "t")
    t.text = "目    录"
    set_jc(p, "center")
    set_spacing(p, line="360", rule="auto", after="240")
    style_runs(p, "黑体", "Times New Roman", "32", bold=False)
    return p


def make_toc_entry(text: str, level: int, page: str) -> etree._Element:
    p = etree.Element(W + "p", nsmap={"w": NS["w"]})
    set_spacing(p, line="360", rule="auto")
    set_indent(p, left=str((level - 1) * 420), first_line=None)
    ppr = get_or_add(p, "w:pPr", before="w:r")
    tabs = get_or_add(ppr, "w:tabs")
    tab = etree.Element(W + "tab")
    tab.set(W + "val", "right")
    tab.set(W + "leader", "dot")
    tab.set(W + "pos", "9000")
    tabs.append(tab)
    r1 = etree.SubElement(p, W + "r")
    etree.SubElement(r1, W + "t").text = text
    set_run_font(r1, east_asia="黑体" if level < 3 else "楷体", size="28" if level == 1 else "24")
    rtab = etree.SubElement(p, W + "r")
    etree.SubElement(rtab, W + "tab")
    r2 = etree.SubElement(p, W + "r")
    etree.SubElement(r2, W + "t").text = page
    set_run_font(r2, east_asia="Times New Roman", size="24")
    return p


def replace_toc(body: etree._Element, paragraphs: list[etree._Element], headings: list[dict], old_pages: dict[str, str]) -> int:
    toc_start = toc_end = None
    for i, p in enumerate(paragraphs):
        if text_of(p) in {"目录", "目    录"}:
            toc_start = i
            break
    if toc_start is None:
        return 0
    for j in range(toc_start + 1, len(paragraphs)):
        if text_of(paragraphs[j]) == "引言":
            toc_end = j
            break
    if toc_end is None:
        return 0
    body_children = list(body)
    start_elem = paragraphs[toc_start]
    end_elem = paragraphs[toc_end]
    start_idx = body_children.index(start_elem)
    end_idx = body_children.index(end_elem)
    for elem in body_children[start_idx:end_idx]:
        body.remove(elem)
    nodes = [make_toc_title()]
    for h in headings:
        nodes.append(make_toc_entry(h["text"], h["level"], old_pages.get(h["text"], h.get("page", ""))))
    for offset, node in enumerate(nodes):
        body.insert(start_idx + offset, node)
    return len(nodes) - 1


def set_section_margins(root: etree._Element) -> int:
    count = 0
    for pgmar in root.xpath(".//w:sectPr/w:pgMar", namespaces=NS):
        pgmar.set(W + "top", "1417")
        pgmar.set(W + "bottom", "1417")
        pgmar.set(W + "left", "1417")
        pgmar.set(W + "right", "1417")
        count += 1
    return count


def analyze_citation_numbers(root: etree._Element) -> dict:
    paras = root.xpath(".//w:p", namespaces=NS)
    cited = set()
    not_super = []
    for idx, p in enumerate(paras):
        text = text_of(p)
        for m in re.finditer(r"\[(\d+(?:[-,]\d+)*)\]", text.replace("，", ",")):
            raw = m.group(1)
            for part in raw.split(","):
                if "-" in part:
                    a, b = part.split("-", 1)
                    if a.isdigit() and b.isdigit():
                        cited.update(range(int(a), int(b) + 1))
                elif part.isdigit():
                    cited.add(int(part))
        if re.search(r"\[\d+(?:[-,]\d+)*\]", text.replace("，", ",")):
            if not p.xpath(".//w:vertAlign[@w:val='superscript']", namespaces=NS):
                not_super.append({"paragraph_index": idx, "text": text[:120]})
    refs = set()
    in_refs = False
    for p in paras:
        text = text_of(p)
        if text == "参考文献":
            in_refs = True
            continue
        if in_refs:
            m = re.match(r"^\[(\d+)\]", text)
            if m:
                refs.add(int(m.group(1)))
    return {
        "cited_numbers": sorted(cited),
        "reference_numbers": sorted(refs),
        "missing_references_for_cites": sorted(cited - refs),
        "uncited_references": sorted(refs - cited),
        "citation_not_superscript_after_fix": not_super[:30],
        "citation_not_superscript_count_after_fix": len(not_super),
    }


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, OUTPUT)
    before = package_counts(SOURCE)
    with zipfile.ZipFile(OUTPUT, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = etree.fromstring(xml_bytes)
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("word/document.xml 中未找到 w:body")

    margin_sections = set_section_margins(root)
    paragraphs = root.xpath(".//w:p", namespaces=NS)
    body_direct_paragraph_ids = {id(p) for p in body.xpath("./w:p", namespaces=NS)}
    old_pages = collect_old_toc_pages(paragraphs)

    body_started = False
    in_refs = False
    format_counts = {
        "headings": 0,
        "body_paragraphs": 0,
        "caption_paragraphs": 0,
        "table_cell_paragraphs": 0,
        "citation_paragraphs_fixed": 0,
        "reference_paragraphs": 0,
        "special_titles": 0,
    }
    captions = []
    caption_position_risks = []
    headings = []

    for p in paragraphs:
        text = text_of(p)
        if not text:
            continue
        special = is_special_title(text)
        if text == "引言":
            body_started = True
        if text == "参考文献":
            in_refs = True

        fixed = rebuild_text_runs_with_superscript_citations(p)
        format_counts["citation_paragraphs_fixed"] += fixed
        text = text_of(p)

        ctype = caption_type(text)
        if ctype:
            normalized = normalize_caption_text(text)
            if normalized != text:
                set_visible_text_preserve_first_run(p, normalized)
                text = normalized
            set_p_style(p, None)
            set_outline_level(p, None)
            set_jc(p, "center")
            set_indent(p, first_line=None, left=None)
            set_spacing(p, line="300", rule="exact", before="80", after="80")
            set_keep_next(p, ctype == "table")
            style_runs(p, "黑体", "Times New Roman", "21")
            format_counts["caption_paragraphs"] += 1
            captions.append({"type": ctype, "text": text})
            if ctype == "table" and not table_has_top_caption(p):
                caption_position_risks.append({"type": ctype, "text": text, "risk": "表题后方未紧邻表格，需人工确认"})
            if ctype == "figure" and not figure_has_prev_object(p):
                caption_position_risks.append({"type": ctype, "text": text, "risk": "图题前方未紧邻图片或对象，需人工确认"})
            continue

        if special:
            set_p_style(p, None)
            set_outline_level(p, None if special in {"摘要", "Abstract", "目录"} else 1)
            set_jc(p, "center" if special != "参考文献" else None)
            set_indent(p, first_line=None, left=None)
            set_spacing(p, line="400", rule="exact", after="240")
            if special == "Abstract":
                style_runs(p, "Times New Roman", "Times New Roman", "32", bold=True)
            else:
                style_runs(p, "黑体", "Times New Roman", "32" if special in {"摘要", "Abstract", "目录"} else "28")
            format_counts["special_titles"] += 1
            continue

        level = heading_level(text) if body_started and not in_refs and id(p) in body_direct_paragraph_ids and not is_in_table(p) else None
        if level:
            set_p_style(p, f"Heading{level}")
            set_outline_level(p, level)
            set_jc(p, None)
            set_indent(p, first_line=None, left=None)
            set_spacing(p, line="400", rule="exact", before="120", after="80")
            if level == 1:
                style_runs(p, "黑体", "Times New Roman", "28")
            elif level == 2:
                style_runs(p, "黑体", "Times New Roman", "24")
            else:
                style_runs(p, "楷体", "Times New Roman", "24")
            format_counts["headings"] += 1
            headings.append({"text": text, "level": level, "page": old_pages.get(text, "")})
            continue

        if in_refs and re.match(r"^\[\d+\]", text):
            set_p_style(p, None)
            set_outline_level(p, None)
            set_jc(p, None)
            set_indent(p, first_line=None, left="420")
            set_spacing(p, line="300", rule="auto")
            style_runs(p, "宋体", "Times New Roman", "21")
            format_counts["reference_paragraphs"] += 1
            continue

        if is_in_table(p):
            set_spacing(p, line="240", rule="auto")
            style_runs(p, "宋体", "Times New Roman", "21")
            format_counts["table_cell_paragraphs"] += 1
            continue

        if body_started and not has_complex_content(p):
            set_p_style(p, None)
            set_outline_level(p, None)
            set_jc(p, "both")
            set_indent(p, first_line="480", left=None)
            set_spacing(p, line="400", rule="exact")
            # 英文段落使用 Times New Roman，其余中文正文用宋体+Times。
            if re.match(r"^[A-Za-z][A-Za-z0-9 ,.;:'\"()\\-]+$", text[:80]):
                style_runs(p, "Times New Roman", "Times New Roman", "24")
            else:
                style_runs(p, "宋体", "Times New Roman", "24")
            format_counts["body_paragraphs"] += 1

    # 重建静态目录作为字段更新失败时的稳定兜底；标题本身已设置大纲级别，可在 Word 中更新自动目录。
    paragraphs_after_format = [p for p in body.xpath("./w:p", namespaces=NS)]
    toc_entries = replace_toc(body, paragraphs_after_format, headings, old_pages)

    out_xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_docx_member(OUTPUT, "word/document.xml", out_xml)
    after = package_counts(OUTPUT)

    # 二次读取，用最终 XML 做引用/题注检查。
    with zipfile.ZipFile(OUTPUT, "r") as zf:
        final_root = etree.fromstring(zf.read("word/document.xml"))
    citation_report = analyze_citation_numbers(final_root)

    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "method": "OOXML scoped formatting; no full python-docx save",
        "toc_strategy": "static TOC fallback rebuilt from final headings; headings have outline levels for Word update",
        "margin_sections_touched": margin_sections,
        "format_counts": format_counts,
        "toc_entries": toc_entries,
        "captions": {
            "total": len(captions),
            "figure": sum(1 for c in captions if c["type"] == "figure"),
            "table": sum(1 for c in captions if c["type"] == "table"),
            "position_risks": caption_position_risks[:80],
            "position_risk_count": len(caption_position_risks),
        },
        "citation_report": citation_report,
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": before == after,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

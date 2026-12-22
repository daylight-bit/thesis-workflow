from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree

BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_格式题注交叉引用修正版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\heading_toc_citation_structure_report.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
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


def qn(local: str) -> str:
    prefix, name = local.split(":")
    return {"w": W}[prefix] + name


def get_or_add(parent: etree._Element, local: str, before: str | None = None) -> etree._Element:
    found = parent.find(qn(local))
    if found is not None:
        return found
    elem = etree.Element(qn(local))
    if before:
        before_q = qn(before)
        for idx, child in enumerate(parent):
            if child.tag == before_q:
                parent.insert(idx, elem)
                return elem
    parent.append(elem)
    return elem


def clear_children(parent: etree._Element, local: str) -> None:
    target = qn(local)
    for child in list(parent):
        if child.tag == target:
            parent.remove(child)


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS)).strip()


def has_object_or_formula(p: etree._Element) -> bool:
    return bool(p.xpath(".//w:drawing|.//w:object|.//m:oMath|.//m:oMathPara", namespaces=NS))


def set_p_style(p: etree._Element, style: str | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:pStyle")
    if style:
        pstyle = etree.Element(W + "pStyle")
        pstyle.set(W + "val", style)
        ppr.insert(0, pstyle)


def set_outline(p: etree._Element, level: int | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:outlineLvl")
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
        ind.attrib.pop(W + "firstLineChars", None)
    else:
        ind.set(W + "firstLine", first_line)
    if left is None:
        ind.attrib.pop(W + "left", None)
        ind.attrib.pop(W + "leftChars", None)
    else:
        ind.set(W + "left", left)


def set_jc(p: etree._Element, val: str | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:jc")
    if val:
        jc = etree.Element(W + "jc")
        jc.set(W + "val", val)
        ppr.append(jc)


def ensure_rpr(run: etree._Element) -> etree._Element:
    rpr = run.find(W + "rPr")
    if rpr is None:
        rpr = etree.Element(W + "rPr")
        run.insert(0, rpr)
    return rpr


def set_run_font(
    run: etree._Element,
    east_asia: str = "宋体",
    ascii_font: str = "Times New Roman",
    size: str = "24",
    bold: bool | None = None,
    superscript: bool | None = None,
) -> None:
    rpr = ensure_rpr(run)
    clear_children(rpr, "w:rFonts")
    rf = etree.Element(W + "rFonts")
    rf.set(W + "ascii", ascii_font)
    rf.set(W + "hAnsi", ascii_font)
    rf.set(W + "eastAsia", east_asia)
    rf.set(W + "cs", ascii_font)
    rpr.insert(0, rf)
    for local in ("w:sz", "w:szCs"):
        clear_children(rpr, local)
        elem = etree.Element(qn(local))
        elem.set(W + "val", size)
        rpr.append(elem)
    clear_children(rpr, "w:b")
    clear_children(rpr, "w:bCs")
    if bold:
        rpr.append(etree.Element(W + "b"))
        rpr.append(etree.Element(W + "bCs"))
    if superscript is not None:
        clear_children(rpr, "w:vertAlign")
        clear_children(rpr, "w:position")
        if superscript:
            va = etree.Element(W + "vertAlign")
            va.set(W + "val", "superscript")
            rpr.append(va)


def style_runs(p: etree._Element, east_asia: str, ascii_font: str, size: str, bold: bool | None = None) -> None:
    for run in p.xpath("./w:r", namespaces=NS):
        if run.find(W + "t") is not None:
            set_run_font(run, east_asia=east_asia, ascii_font=ascii_font, size=size, bold=bold)


def set_visible_text(p: etree._Element, new_text: str) -> None:
    texts = p.xpath(".//w:t", namespaces=NS)
    if not texts:
        run = etree.SubElement(p, W + "r")
        etree.SubElement(run, W + "t").text = new_text
        return
    texts[0].text = new_text
    for t in texts[1:]:
        t.text = ""


def make_heading(text: str, level: int) -> etree._Element:
    p = etree.Element(W + "p")
    run = etree.SubElement(p, W + "r")
    etree.SubElement(run, W + "t").text = text
    apply_heading_style(p, level)
    return p


def apply_heading_style(p: etree._Element, level: int) -> None:
    set_p_style(p, f"Heading{level}")
    set_outline(p, level)
    set_spacing(p, line="400", rule="exact", before="120", after="80")
    set_indent(p, first_line=None, left=None)
    set_jc(p, None)
    if level == 1:
        style_runs(p, "黑体", "Times New Roman", "28")
    elif level == 2:
        style_runs(p, "黑体", "Times New Roman", "24")
    else:
        style_runs(p, "楷体", "Times New Roman", "24")


def apply_body_style(p: etree._Element) -> None:
    set_p_style(p, None)
    set_outline(p, None)
    set_spacing(p, line="400", rule="exact")
    set_indent(p, first_line="480", left=None)
    set_jc(p, "both")
    style_runs(p, "宋体", "Times New Roman", "24")


def heading_level(text: str) -> int | None:
    if text in {"引言", "结论", "参考文献"}:
        return 1
    if re.match(r"^\d+\.\d+\.\d+\s*\S+", text):
        return 3
    if re.match(r"^\d+\.\d+\s*\S+", text):
        return 2
    if re.match(r"^\d+\s*\S+", text):
        return 1
    return None


def split_run_for_citations(run: etree._Element) -> list[etree._Element] | None:
    texts = run.xpath("./w:t", namespaces=NS)
    if len(texts) != 1 or not texts[0].text:
        return None
    src = texts[0].text
    if not re.search(r"\[\d+(?:[-,，]\d+)*\]", src):
        return None
    template = run.find(W + "rPr")
    new_runs: list[etree._Element] = []
    pos = 0
    for m in re.finditer(r"\[\d+(?:[-,，]\d+)*\]", src):
        if m.start() > pos:
            nr = etree.Element(W + "r")
            if template is not None:
                nr.append(deepcopy(template))
            t = etree.SubElement(nr, W + "t")
            t.text = src[pos:m.start()]
            new_runs.append(nr)
        nr = etree.Element(W + "r")
        if template is not None:
            nr.append(deepcopy(template))
        set_run_font(nr, size="24", superscript=True)
        t = etree.SubElement(nr, W + "t")
        t.text = m.group(0).replace("，", ",")
        new_runs.append(nr)
        pos = m.end()
    if pos < len(src):
        nr = etree.Element(W + "r")
        if template is not None:
            nr.append(deepcopy(template))
        t = etree.SubElement(nr, W + "t")
        t.text = src[pos:]
        new_runs.append(nr)
    return new_runs


def fix_citation_superscripts(p: etree._Element, in_refs: bool) -> int:
    text = text_of(p).replace("，", ",")
    if in_refs or not re.search(r"\[\d+(?:[-,]\d+)*\]", text):
        return 0
    changed = 0
    # 单个文本 run 中的普通引用，拆成正文 run + 上标 run。
    for run in list(p.xpath("./w:r", namespaces=NS)):
        new_runs = split_run_for_citations(run)
        if not new_runs:
            continue
        idx = p.index(run)
        p.remove(run)
        for offset, nr in enumerate(new_runs):
            p.insert(idx + offset, nr)
        changed += 1
    # 对 Word 旧超链接/域代码拆开的引用，把可见的 [n] 字符 run 统一标为上标。
    chars = []
    runs = list(p.xpath("./w:r", namespaces=NS))
    for idx, run in enumerate(runs):
        visible = "".join(t.text or "" for t in run.xpath("./w:t", namespaces=NS))
        for ch in visible:
            chars.append((ch, idx))
    joined = "".join(ch for ch, _ in chars).replace("，", ",")
    for m in re.finditer(r"\[\d+(?:[-,]\d+)*\]", joined):
        run_indexes = {chars[pos][1] for pos in range(m.start(), m.end()) if pos < len(chars)}
        for ri in run_indexes:
            set_run_font(runs[ri], size="24", superscript=True)
        changed += 1
    return changed


def make_toc_title() -> etree._Element:
    p = etree.Element(W + "p")
    run = etree.SubElement(p, W + "r")
    etree.SubElement(run, W + "t").text = "目    录"
    set_spacing(p, line="360", rule="auto", after="240")
    set_indent(p, first_line=None, left=None)
    set_jc(p, "center")
    style_runs(p, "黑体", "Times New Roman", "32")
    return p


def make_toc_entry(text: str, level: int, page: str) -> etree._Element:
    p = etree.Element(W + "p")
    set_spacing(p, line="360", rule="auto")
    set_indent(p, first_line=None, left=str((level - 1) * 420))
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


def collect_old_toc_pages(body: etree._Element) -> dict[str, str]:
    pages: dict[str, str] = {}
    in_toc = False
    for p in body.xpath("./w:p", namespaces=NS):
        text = text_of(p)
        if text in {"目录", "目    录"}:
            in_toc = True
            continue
        if in_toc and text == "引言":
            break
        if not in_toc or not text:
            continue
        m = re.match(r"^(.*?)(\d+)$", text)
        if m:
            pages[m.group(1).strip()] = m.group(2)
    return pages


def rebuild_toc(body: etree._Element, headings: list[dict], old_pages: dict[str, str]) -> int:
    paragraphs = body.xpath("./w:p", namespaces=NS)
    start = end = None
    for i, p in enumerate(paragraphs):
        if text_of(p) in {"目录", "目    录"}:
            start = i
            break
    if start is None:
        return 0
    for j in range(start + 1, len(paragraphs)):
        if text_of(paragraphs[j]) == "引言":
            end = j
            break
    if end is None:
        return 0
    children = list(body)
    start_idx = children.index(paragraphs[start])
    end_idx = children.index(paragraphs[end])
    for elem in children[start_idx:end_idx]:
        body.remove(elem)
    nodes = [make_toc_title()]
    for h in headings:
        page = old_pages.get(h["text"], "")
        if not page:
            if h["text"].startswith("8"):
                page = "31"
            elif h["text"].startswith("9.3"):
                page = old_pages.get("9.4膨胀水箱的设计", "36")
            else:
                page = h.get("page", "")
        nodes.append(make_toc_entry(h["text"], h["level"], page))
    for offset, node in enumerate(nodes):
        body.insert(start_idx + offset, node)
    return len(nodes) - 1


def main() -> None:
    before = counts(DOCX)
    with zipfile.ZipFile(DOCX) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("未找到 w:body")

    old_pages = collect_old_toc_pages(body)
    changes: list[str] = []

    # 标题文本和章节编号修正。
    heading_replacements = {
        "2.2.5设备冷负荷": "2.2.2设备冷负荷",
        "2.2.2外窗温差传热形成的逐时冷负荷": "2.2.3外窗温差传热形成的逐时冷负荷",
        "2.2.3人体负荷": "2.2.4人体负荷",
        "2.2.4照明冷负荷": "2.2.5照明冷负荷",
        "4.2.2 2001营业大厅空气处理机组选择": "4.2.2 1001营业大厅空气处理机组选择",
        "8.2洗手间排风量计算": "8.2厨房排风量计算",
        "9.4膨胀水箱的设计": "9.3膨胀水箱的设计",
        "图8-1 二期四层厨房位置示意图": "图8-1 二期一层厨房位置示意图",
    }

    for p in root.xpath(".//w:p", namespaces=NS):
        txt = text_of(p)
        if txt in heading_replacements:
            set_visible_text(p, heading_replacements[txt])
            changes.append(f"{txt} -> {heading_replacements[txt]}")

    children = list(body)
    # 插入第 8 章父标题和 8.1 小节标题，避免目录从 8.2 直接开始。
    if not any(text_of(p) == "8通风及排风系统设计" for p in body.xpath("./w:p", namespaces=NS)):
        target_idx = None
        for i, elem in enumerate(children):
            if elem.tag == W + "p" and text_of(elem).startswith("针对潮州智联大厦各层卫生间的通风需求"):
                target_idx = i
                break
        if target_idx is not None:
            body.insert(target_idx, make_heading("8通风及排风系统设计", 1))
            body.insert(target_idx + 1, make_heading("8.1卫生间排风系统设计", 2))
            changes.append("补充第8章父标题和8.1卫生间排风系统设计")

    # 清掉普通正文误带的大纲级别，避免 Word 更新目录时把正文吸进目录。
    cleared_outline = 0
    for p in body.xpath("./w:p", namespaces=NS):
        txt = text_of(p)
        lvl = heading_level(txt)
        if lvl is None and p.find("./w:pPr/w:outlineLvl", namespaces=NS) is not None:
            set_outline(p, None)
            cleared_outline += 1
            if txt:
                apply_body_style(p)
    if cleared_outline:
        changes.append(f"清理非标题段落大纲级别 {cleared_outline} 处")

    # 重新套正文标题样式，确保级别一致。
    for p in body.xpath("./w:p", namespaces=NS):
        txt = text_of(p)
        lvl = heading_level(txt)
        if lvl is not None:
            apply_heading_style(p, lvl)

    # 修正文献引用上标。参考文献列表自身不处理。
    in_refs = False
    cite_fixed = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        txt = text_of(p)
        if txt == "参考文献":
            in_refs = True
            continue
        cite_fixed += fix_citation_superscripts(p, in_refs)
    if cite_fixed:
        changes.append(f"修正文献引用上标 {cite_fixed} 处")

    # 更新静态目录，页码沿用上一版目录的页码映射；新增第8章条目按其相邻页码处理。
    headings: list[dict] = []
    for p in body.xpath("./w:p", namespaces=NS):
        txt = text_of(p)
        lvl = heading_level(txt)
        if lvl is not None and txt not in {"参考文献"}:
            headings.append({"text": txt, "level": lvl})
        if txt == "参考文献":
            headings.append({"text": txt, "level": 1})
    toc_entries = rebuild_toc(body, headings, old_pages)
    changes.append(f"重建静态目录 {toc_entries} 条")

    rewrite_member(DOCX, "word/document.xml", etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"))

    with zipfile.ZipFile(DOCX) as z:
        final_root = etree.fromstring(z.read("word/document.xml"))
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")

    # 复核正文引用上标状态。
    bad_super = []
    in_refs = False
    for i, p in enumerate(final_root.xpath(".//w:p", namespaces=NS)):
        txt = text_of(p).replace("，", ",")
        if txt == "参考文献":
            in_refs = True
            continue
        if in_refs:
            continue
        if re.search(r"\[\d+(?:[-,]\d+)*\]", txt):
            visible_cite_runs = []
            for run in p.xpath("./w:r", namespaces=NS):
                rt = "".join(t.text or "" for t in run.xpath("./w:t", namespaces=NS)).replace("，", ",")
                if re.search(r"\[|\]|\d", rt):
                    visible_cite_runs.append(run)
            if not p.xpath(".//w:vertAlign[@w:val='superscript']", namespaces=NS):
                bad_super.append({"paragraph_index": i, "text": txt[:160]})

    final_headings = [
        {"text": text_of(p), "level": heading_level(text_of(p))}
        for p in final_root.find(".//w:body", namespaces=NS).xpath("./w:p", namespaces=NS)
        if heading_level(text_of(p)) is not None
    ]

    report = {
        "docx": str(DOCX),
        "changes": changes,
        "package_before": before,
        "package_after": counts(DOCX),
        "package_counts_preserved": before == counts(DOCX),
        "final_headings": final_headings,
        "bad_superscript_count": len(bad_super),
        "bad_superscript_sample": bad_super[:20],
        "bad_30": xml.count("[30]"),
        "bad_22": xml.count("[22]"),
        "error_refs": xml.count("错误!未找到引用源"),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

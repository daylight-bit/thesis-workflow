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
REPORT = BASE / r"output\chaozhou_final_safe_revision\remaining_caption_ref_fix_report.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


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


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS)).strip()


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


def set_spacing(p: etree._Element, line: str, rule: str, before: str | None = None, after: str | None = None) -> None:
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


def set_p_style_none(p: etree._Element) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:pStyle")
    clear_children(ppr, "w:outlineLvl")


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
        if superscript:
            va = etree.Element(W + "vertAlign")
            va.set(W + "val", "superscript")
            rpr.append(va)


def style_text_runs(p: etree._Element, east_asia: str, ascii_font: str, size: str, bold: bool | None = None) -> None:
    for run in p.xpath("./w:r", namespaces=NS):
        if run.find(W + "t") is not None:
            set_run_font(run, east_asia=east_asia, ascii_font=ascii_font, size=size, bold=bold)


def make_run(text: str, template_rpr: etree._Element | None = None, superscript: bool = False) -> etree._Element:
    run = etree.Element(W + "r")
    if template_rpr is not None:
        run.append(deepcopy(template_rpr))
    set_run_font(run, size="24", superscript=superscript)
    t = etree.SubElement(run, W + "t")
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return run


def set_paragraph_text_with_superscript_cites(p: etree._Element, new_text: str) -> None:
    runs = p.xpath("./w:r", namespaces=NS)
    first_rpr = runs[0].find(W + "rPr") if runs else None
    for run in runs:
        p.remove(run)
    pos = 0
    for match in re.finditer(r"\[\d+(?:[-,]\d+)*\]", new_text):
        if match.start() > pos:
            p.append(make_run(new_text[pos:match.start()], first_rpr, superscript=False))
        p.append(make_run(match.group(0), first_rpr, superscript=True))
        pos = match.end()
    if pos < len(new_text):
        p.append(make_run(new_text[pos:], first_rpr, superscript=False))


def replace_text_in_t_nodes(root: etree._Element, old: str, new: str) -> int:
    count = 0
    for t in root.xpath(".//w:t", namespaces=NS):
        if t.text and old in t.text:
            t.text = t.text.replace(old, new)
            count += 1
    return count


def fix_pseudo_figure_intro(p: etree._Element) -> bool:
    current = text_of(p)
    if not (current.startswith("图2-1是2001电化教研室。") or current.startswith("图2-1所示房间为一期建筑2001电化教研室")):
        return False
    prefix = (
        "如图2-1所示，2001电化教研室位于一期建筑左半部分的东南侧，"
        "主要用于为教师和工作人员提供教学支持及资源建设。计算时假定该教研室工作时间为"
        "7:00-18:00，人数为17人，房间面积为67.49"
    )
    first_written = False
    math_seen = False
    trailing_done = False
    for child in p:
        if child.tag in {M + "oMath", M + "oMathPara"}:
            math_seen = True
            continue
        if child.tag != W + "r":
            continue
        texts = child.xpath(".//w:t", namespaces=NS)
        if not texts:
            continue
        if not math_seen:
            if not first_written:
                texts[0].text = prefix
                first_written = True
                for t in texts[1:]:
                    t.text = ""
            else:
                for t in texts:
                    t.text = ""
        else:
            if not trailing_done:
                texts[0].text = "。"
                trailing_done = True
                for t in texts[1:]:
                    t.text = ""
            else:
                for t in texts:
                    t.text = ""
    set_p_style_none(p)
    set_spacing(p, line="400", rule="exact")
    set_indent(p, first_line="480", left=None)
    set_jc(p, "both")
    style_text_runs(p, "宋体", "Times New Roman", "24")
    return True


def make_caption_p(text: str) -> etree._Element:
    p = etree.Element(W + "p")
    set_p_style_none(p)
    set_spacing(p, line="300", rule="exact", before="80", after="80")
    set_indent(p, first_line=None, left=None)
    set_jc(p, "center")
    run = etree.SubElement(p, W + "r")
    set_run_font(run, east_asia="黑体", ascii_font="Times New Roman", size="21")
    t = etree.SubElement(run, W + "t")
    t.text = text
    return p


def add_fig_5_2_caption(body: etree._Element) -> bool:
    if any(text_of(p) == "图5-2 2003营业大厅散流器布置图" for p in body.xpath(".//w:p", namespaces=NS)):
        return False
    children = list(body)
    for idx, elem in enumerate(children):
        if elem.tag != W + "p":
            continue
        if "2003房间散流器的布置展示于图5-2中" not in text_of(elem):
            continue
        for insert_after in range(idx + 1, min(idx + 4, len(children))):
            candidate = children[insert_after]
            if candidate.tag == W + "p" and candidate.xpath(".//w:drawing|.//w:object", namespaces=NS):
                body.insert(insert_after + 1, make_caption_p("图5-2 2003营业大厅散流器布置图"))
                return True
    return False


def normalize_num(text: str) -> str:
    return re.sub(r"\s+", "", text.replace("－", "-").replace("−", "-"))


def collect_caption_report(root: etree._Element) -> dict:
    captions = []
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p).replace("－", "-").replace("−", "-")
        for match in re.finditer(r"([图表])\s*(\d+)\s*-\s*(\d+)\s*([^图表\r\n]*)", text):
            prefix = normalize_num(match.group(0).split()[0] if " " in match.group(0) else match.group(0)[: match.group(0).find(match.group(4))])
            number = f"{match.group(1)}{match.group(2)}-{match.group(3)}"
            if text.startswith(match.group(0)) or re.match(r"^[图表]\s*\d+\s*-\s*\d+", text):
                captions.append({"number": number, "text": text})
                break
    numbers = [c["number"] for c in captions]
    dup = sorted({n for n in numbers if numbers.count(n) > 1})
    return {"caption_count": len(captions), "duplicates": dup, "captions": captions}


def collect_body_ref_report(root: etree._Element) -> dict:
    caption_numbers = set()
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p).replace("－", "-").replace("−", "-")
        if re.match(r"^[图表]\s*\d+\s*-\s*\d+", text):
            m = re.match(r"^([图表])\s*(\d+)\s*-\s*(\d+)", text)
            if m:
                caption_numbers.add(f"{m.group(1)}{m.group(2)}-{m.group(3)}")
    missing = []
    for p_idx, p in enumerate(root.xpath(".//w:p", namespaces=NS)):
        text = text_of(p).replace("－", "-").replace("−", "-")
        if re.match(r"^[图表]\s*\d+\s*-\s*\d+", text):
            continue
        for m in re.finditer(r"([图表])\s*(\d+)\s*-\s*(\d+)", text):
            number = f"{m.group(1)}{m.group(2)}-{m.group(3)}"
            prefix = text[max(0, m.start() - 12):m.start()]
            # 文献、手册页码里的图表号不是本文图表题注，不按正文交叉引用缺失处理。
            if re.search(r"(文献|手册|P|p|式)$", prefix) or "文献" in prefix or "手册" in prefix:
                continue
            if number not in caption_numbers:
                missing.append({"paragraph_index": p_idx, "number": number, "text": text[:160]})
    return {"missing_body_refs": missing, "missing_count": len(missing)}


def main() -> None:
    before = counts(DOCX)
    with zipfile.ZipFile(DOCX) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("未找到 w:body")

    changes: list[str] = []

    # 明显错字和旧编号同步，先做不会影响对象的文本节点内替换。
    replacements = {
        "测送": "侧送",
        "图5 - 2": "图5-2",
        "如下表7-2所示": "如下表7-3所示",
        "下表9-3：": "下表9-5：",
        "图5-4 散流器上送下回网格划分": "图5-4 散流器上送上回网格划分",
    }
    for old, new in replacements.items():
        n = replace_text_in_t_nodes(root, old, new)
        if n:
            changes.append(f"{old} -> {new} ({n})")

    for p in root.xpath(".//w:p", namespaces=NS):
        if fix_pseudo_figure_intro(p):
            changes.append("图2-1伪题注改为正文说明，并保留面积单位公式")

    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p)
        if "展示在表6-1中" in text and "2003营业大厅送风管" in text:
            new_text = text.replace("展示在表6-1中", "展示在表6-2中")
            set_paragraph_text_with_superscript_cites(p, new_text)
            set_spacing(p, line="400", rule="exact")
            set_indent(p, first_line="480", left=None)
            set_jc(p, "both")
            changes.append("送风管设计计算正文引用：表6-1 -> 表6-2")
        elif "根据上表6-2,回流区风速" in text:
            new_text = (
                "根据文献[6]表5-3-2，回流区风速即工作区风速需满足0.2-0.3m/s，"
                "这里取0.3m/s；又查文献[9]P394式5-3-2，可得下式："
            )
            set_paragraph_text_with_superscript_cites(p, new_text)
            set_spacing(p, line="400", rule="exact")
            set_indent(p, first_line="480", left=None)
            set_jc(p, "both")
            changes.append("气流组织段落：误写的上表6-2改为文献[6]表5-3-2")

    if add_fig_5_2_caption(body):
        changes.append("新增图5-2 2003营业大厅散流器布置图")

    rewrite_member(DOCX, "word/document.xml", etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"))

    with zipfile.ZipFile(DOCX) as z:
        final_root = etree.fromstring(z.read("word/document.xml"))
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    report = {
        "docx": str(DOCX),
        "changes": changes,
        "package_before": before,
        "package_after": counts(DOCX),
        "package_counts_preserved": before == counts(DOCX),
        "caption_report": collect_caption_report(final_root),
        "body_ref_report": collect_body_ref_report(final_root),
        "bad_30": xml.count("[30]"),
        "bad_22": xml.count("[22]"),
        "error_refs": xml.count("错误!未找到引用源"),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

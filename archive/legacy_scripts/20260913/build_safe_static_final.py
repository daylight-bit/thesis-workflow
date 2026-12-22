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
SOURCE = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_格式题注交叉引用修正版.docx"
OUTPUT = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_安全终稿_目录题注引用完成版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\safe_static_final_report.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

PAGE_MAP = {
    "引言": "1",
    "1工程简介": "2",
    "1.1建筑概况": "2",
    "1.2室外的设计相关参数": "2",
    "1.3室内的设计相关参数": "2",
    "2负荷计算": "3",
    "2.1建筑围护结构资料": "3",
    "2.2冷、湿负荷的计算": "3",
    "2.2.1外墙瞬变传热形成的逐时冷负荷": "4",
    "2.2.2设备冷负荷": "4",
    "2.2.3外窗温差传热形成的逐时冷负荷": "4",
    "2.2.4人体负荷": "6",
    "2.2.5照明冷负荷": "6",
    "2.2.6新风冷负荷": "7",
    "2.3一期2001电化教研室冷负荷汇总": "7",
    "3空调系统方案": "10",
    "4空气处理过程计算和设备选型": "10",
    "4.1风机盘管加独立新风系统": "10",
    "4.1.1夏季处理过程": "10",
    "4.1.2风机盘管供冷量校核": "10",
    "4.2一次回风系统": "10",
    "4.2.1夏季处理过程": "12",
    "4.2.2 1001营业大厅空气处理机组选择": "12",
    "4.3选取新风机": "14",
    "5气流组织设计计算及校核": "14",
    "5.1房间送、回风方式的确定": "15",
    "5.2气流组织设计与校核": "15",
    "5.2.1风机盘管加新风系统的双层百叶侧送风气流组织校核计算": "15",
    "5.2.2一次回风系统使用的散流器气流组织的校核计算": "15",
    "5.3Fluent气流组织模拟计算分析": "18",
    "5.3.1模拟方案与边界条件设定": "18",
    "5.3.2网格划分与计算方法": "18",
    "5.3.3模拟结果分析与对比": "18",
    "5.3.4结论": "18",
    "6空调风系统设计及水力计算": "24",
    "6.1风管和空气流速的确定": "24",
    "6.2 送风管水力计算": "24",
    "6.3 送风管道的校核计算": "24",
    "6.4 新风系统的水力计算": "24",
    "7空调水系统设计及水力计算": "27",
    "7.1水系统方案": "27",
    "7.2送水管管径计算": "28",
    "7.3水系统水力计算": "28",
    "7.4冷凝水管道设计计算": "30",
    "7.4.1冷凝水管选择与布置方式": "30",
    "7.4.2冷凝水管管径确定": "31",
    "8通风及排风系统设计": "31",
    "8.1卫生间排风系统设计": "31",
    "8.2厨房排风量计算": "31",
    "9冷热源系统的设计": "32",
    "9.1冷热源的选择": "32",
    "9.1.1提出冷热源方案": "32",
    "9.1.2选择冷热源设备": "33",
    "9.2冷冻水泵选择设计": "33",
    "9.2.1水泵流量计算": "34",
    "9.2.2水泵扬程计算": "34",
    "9.2.3管网特性曲线": "34",
    "9.3膨胀水箱的设计": "36",
    "10空调系统的消音、保温与减振": "37",
    "10.1空调系统的消音设计": "37",
    "10.2空调系统的保温设计": "38",
    "10.2.1保温的目的": "38",
    "10.2.2管道保温设计": "38",
    "10.3空调设备防振设计": "39",
    "10.3.1减振材料和减振器的选取": "39",
    "10.3.2设备和管道减振的设计": "39",
    "11  空调系统自动化设计": "39",
    "12空调冷热源的经济性分析": "43",
    "12.1系统方案对比选择": "44",
    "12.2制冷机组COP分析": "44",
    "12.3三种方案初投资分析": "45",
    "12.4运行效益分析": "45",
    "12.5 综合经济性对比": "45",
    "12.6总结": "46",
    "结论": "47",
    "参考文献": "48",
}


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
        "bad_30": xml.count("[30]"),
        "bad_22": xml.count("[22]"),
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


def clear_heading_format(p: etree._Element) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:pStyle")
    clear_children(ppr, "w:outlineLvl")


def ensure_rpr(run: etree._Element) -> etree._Element:
    rpr = run.find(W + "rPr")
    if rpr is None:
        rpr = etree.Element(W + "rPr")
        run.insert(0, rpr)
    return rpr


def set_run_font(run: etree._Element, east_asia: str, ascii_font: str, size: str) -> None:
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


def set_spacing(p: etree._Element, line: str = "360", rule: str = "auto", after: str | None = None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    spacing = get_or_add(ppr, "w:spacing")
    spacing.set(W + "line", line)
    spacing.set(W + "lineRule", rule)
    if after is not None:
        spacing.set(W + "after", after)


def set_indent(p: etree._Element, left: str | None = None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    ind = get_or_add(ppr, "w:ind")
    ind.attrib.pop(W + "firstLine", None)
    ind.attrib.pop(W + "firstLineChars", None)
    if left is None:
        ind.attrib.pop(W + "left", None)
    else:
        ind.set(W + "left", left)


def set_jc(p: etree._Element, val: str | None) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:jc")
    if val:
        jc = etree.Element(W + "jc")
        jc.set(W + "val", val)
        ppr.append(jc)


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


def make_toc_title() -> etree._Element:
    p = etree.Element(W + "p")
    set_spacing(p, line="360", rule="auto", after="240")
    set_indent(p, left=None)
    set_jc(p, "center")
    run = etree.SubElement(p, W + "r")
    set_run_font(run, "黑体", "Times New Roman", "32")
    etree.SubElement(run, W + "t").text = "目    录"
    return p


def make_toc_entry(text: str, level: int, page: str) -> etree._Element:
    p = etree.Element(W + "p")
    set_spacing(p, line="360", rule="auto")
    set_indent(p, left=str((level - 1) * 420))
    ppr = get_or_add(p, "w:pPr", before="w:r")
    tabs = get_or_add(ppr, "w:tabs")
    tab = etree.Element(W + "tab")
    tab.set(W + "val", "right")
    tab.set(W + "leader", "dot")
    tab.set(W + "pos", "9000")
    tabs.append(tab)
    r1 = etree.SubElement(p, W + "r")
    etree.SubElement(r1, W + "t").text = text
    set_run_font(r1, "黑体" if level < 3 else "宋体", "Times New Roman", "24")
    rtab = etree.SubElement(p, W + "r")
    etree.SubElement(rtab, W + "tab")
    r2 = etree.SubElement(p, W + "r")
    etree.SubElement(r2, W + "t").text = page
    set_run_font(r2, "Times New Roman", "Times New Roman", "24")
    return p


def collect_headings_after_intro(body: etree._Element) -> list[dict]:
    headings = []
    in_body = False
    for p in body.xpath("./w:p", namespaces=NS):
        text = text_of(p)
        if text == "引言":
            in_body = True
        if not in_body:
            continue
        level = heading_level(text)
        if level is None:
            continue
        headings.append({"text": text, "level": level, "page": PAGE_MAP.get(text, "")})
    # 去重，避免异常残留标题重复进入目录。
    seen = set()
    unique = []
    for h in headings:
        key = h["text"]
        if key in seen:
            continue
        seen.add(key)
        unique.append(h)
    return unique


def rebuild_static_toc(body: etree._Element, headings: list[dict]) -> int:
    paragraphs = body.xpath("./w:p", namespaces=NS)
    toc_start = toc_end = None
    for i, p in enumerate(paragraphs):
        if text_of(p) in {"目录", "目    录"}:
            toc_start = i
            break
    if toc_start is None:
        raise RuntimeError("未找到目录标题")
    for j in range(toc_start + 1, len(paragraphs)):
        if text_of(paragraphs[j]) == "引言":
            toc_end = j
            break
    if toc_end is None:
        raise RuntimeError("未找到引言标题，无法确定目录结束位置")
    children = list(body)
    start_idx = children.index(paragraphs[toc_start])
    end_idx = children.index(paragraphs[toc_end])
    for elem in children[start_idx:end_idx]:
        body.remove(elem)
    nodes = [make_toc_title()]
    for h in headings:
        nodes.append(make_toc_entry(h["text"], h["level"], h["page"]))
    for offset, node in enumerate(nodes):
        body.insert(start_idx + offset, node)
    return len(nodes) - 1


def inspect(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("未找到 w:body")
    headings = collect_headings_after_intro(body)
    toc = []
    in_toc = False
    for p in body.xpath("./w:p", namespaces=NS):
        text = text_of(p)
        if text in {"目录", "目    录"}:
            in_toc = True
            toc.append(text)
            continue
        if in_toc and text == "引言":
            break
        if in_toc and text:
            toc.append(text)
    captions = []
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p).replace("－", "-").replace("−", "-")
        m = re.match(r"^([图表])\s*(\d+)\s*-\s*(\d+)", text)
        if m:
            captions.append(f"{m.group(1)}{m.group(2)}-{m.group(3)}")
    bad_sup = []
    cited = set()
    refs = set()
    in_refs = False
    for i, p in enumerate(root.xpath(".//w:p", namespaces=NS)):
        text = text_of(p).replace("，", ",")
        if text == "参考文献":
            in_refs = True
            continue
        if in_refs:
            m = re.match(r"^\[(\d+)\]", text)
            if m:
                refs.add(int(m.group(1)))
            continue
        for m in re.finditer(r"\[(\d+(?:[-,]\d+)*)\]", text):
            for part in m.group(1).split(","):
                if "-" in part:
                    a, b = part.split("-", 1)
                    if a.isdigit() and b.isdigit():
                        cited.update(range(int(a), int(b) + 1))
                elif part.isdigit():
                    cited.add(int(part))
            if not p.xpath(".//w:vertAlign[@w:val='superscript']", namespaces=NS):
                bad_sup.append({"paragraph_index": i, "text": text[:160]})
    return {
        "counts": counts(path),
        "heading_count": len(headings),
        "headings": headings,
        "toc_entry_count": max(0, len(toc) - 1),
        "toc_texts": toc,
        "caption_count": len(captions),
        "duplicate_captions": sorted({x for x in captions if captions.count(x) > 1}),
        "cited_numbers": sorted(cited),
        "reference_numbers": sorted(refs),
        "missing_refs_for_cites": sorted(cited - refs),
        "uncited_refs": sorted(refs - cited),
        "bad_superscript_count": len(bad_sup),
        "bad_superscript_sample": bad_sup[:10],
        "error_refs": xml.count("错误!未找到引用源"),
    }


def main() -> None:
    shutil.copy2(SOURCE, OUTPUT)
    before = counts(OUTPUT)
    with zipfile.ZipFile(OUTPUT) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("未找到 w:body")

    changes = []
    for p in body.xpath("./w:p", namespaces=NS):
        if text_of(p) == "2026年5月20日":
            clear_heading_format(p)
            changes.append("封面日期取消标题级别")

    headings = collect_headings_after_intro(body)
    toc_count = rebuild_static_toc(body, headings)
    changes.append(f"重建安全静态目录 {toc_count} 条")

    rewrite_member(OUTPUT, "word/document.xml", etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"))
    after = counts(OUTPUT)
    final = inspect(OUTPUT)
    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "changes": changes,
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": before == after,
        "final_inspection": final,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

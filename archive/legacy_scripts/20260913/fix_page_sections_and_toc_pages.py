from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree

BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
SOURCE = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_安全终稿_目录题注引用页码完成版.docx"
OUTPUT = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_安全终稿_目录题注引用页码分页完成版.docx"
PDF = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_安全终稿_目录题注引用页码分页完成版.pdf"
REPORT = BASE / r"output\chaozhou_final_safe_revision\page_section_toc_report.json"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
W = "{" + W_NS + "}"
R = "{" + R_NS + "}"
NS = {"w": W_NS, "r": R_NS}

BODY_HEADER_RID = "rId14"  # header10.xml
TOC_HEADER_RID = "rId8"    # header4.xml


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


def rewrite_members(path: Path, replacements: dict[str, bytes]) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(temp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, replacements.get(item.filename, src.read(item.filename)))
    tmp.replace(path)


def text_of(elem: etree._Element) -> str:
    return "".join(t.text or "" for t in elem.xpath(".//w:t", namespaces=NS)).strip()


def qn(local: str) -> str:
    return W + local.split(":", 1)[1]


def clear_children(parent: etree._Element, local: str) -> None:
    target = qn(local)
    for child in list(parent):
        if child.tag == target:
            parent.remove(child)


def get_or_add(parent: etree._Element, local: str, before: str | None = None) -> etree._Element:
    found = parent.find(qn(local))
    if found is not None:
        return found
    elem = etree.Element(qn(local))
    if before:
        bq = qn(before)
        for idx, child in enumerate(parent):
            if child.tag == bq:
                parent.insert(idx, elem)
                return elem
    parent.append(elem)
    return elem


def rfonts(run: etree._Element, east_asia: str, ascii_font: str, size: str) -> None:
    rpr = etree.SubElement(run, W + "rPr")
    rf = etree.SubElement(rpr, W + "rFonts")
    rf.set(W + "ascii", ascii_font)
    rf.set(W + "hAnsi", ascii_font)
    rf.set(W + "eastAsia", east_asia)
    rf.set(W + "cs", ascii_font)
    sz = etree.SubElement(rpr, W + "sz")
    sz.set(W + "val", size)
    szcs = etree.SubElement(rpr, W + "szCs")
    szcs.set(W + "val", size)


def text_run(text: str, size: str = "18") -> etree._Element:
    run = etree.Element(W + "r")
    rfonts(run, "宋体", "Times New Roman", size)
    t = etree.SubElement(run, W + "t")
    t.text = text
    return run


def simple_field(instr: str, placeholder: str, size: str = "18") -> etree._Element:
    fld = etree.Element(W + "fldSimple")
    fld.set(W + "instr", instr)
    run = etree.SubElement(fld, W + "r")
    rfonts(run, "Times New Roman", "Times New Roman", size)
    t = etree.SubElement(run, W + "t")
    t.text = placeholder
    return fld


def make_header_xml(kind: str, body_total: str = "58") -> bytes:
    hdr = etree.Element(W + "hdr", nsmap={"w": W_NS})
    p1 = etree.SubElement(hdr, W + "p")
    ppr1 = etree.SubElement(p1, W + "pPr")
    jc1 = etree.SubElement(ppr1, W + "jc")
    jc1.set(W + "val", "center")
    sp1 = etree.SubElement(ppr1, W + "spacing")
    sp1.set(W + "line", "240")
    sp1.set(W + "lineRule", "auto")
    p1.append(text_run("桂林电子科技大学毕业设计（论文）报告用纸"))

    p2 = etree.SubElement(hdr, W + "p")
    ppr2 = etree.SubElement(p2, W + "pPr")
    jc2 = etree.SubElement(ppr2, W + "jc")
    jc2.set(W + "val", "right")
    sp2 = etree.SubElement(ppr2, W + "spacing")
    sp2.set(W + "line", "240")
    sp2.set(W + "lineRule", "auto")
    p2.append(text_run("第 "))
    p2.append(simple_field(" PAGE ", "1"))
    p2.append(text_run(" 页 共 "))
    if kind == "toc":
        p2.append(simple_field(" SECTIONPAGES ", "1"))
    else:
        p2.append(text_run(body_total))
    p2.append(text_run(" 页"))
    return etree.tostring(hdr, xml_declaration=True, encoding="UTF-8", standalone="yes")


def add_header_ref(sect: etree._Element, rid: str) -> None:
    clear_children(sect, "w:headerReference")
    href = etree.Element(W + "headerReference")
    href.set(W + "type", "default")
    href.set(R + "id", rid)
    sect.insert(0, href)


def remove_header_refs(sect: etree._Element) -> None:
    clear_children(sect, "w:headerReference")


def set_pgnum(sect: etree._Element, fmt: str | None = None, start: str | None = None) -> None:
    clear_children(sect, "w:pgNumType")
    if fmt or start:
        pg = etree.Element(W + "pgNumType")
        if fmt:
            pg.set(W + "fmt", fmt)
        if start:
            pg.set(W + "start", start)
        sect.append(pg)


def set_section_type_next_page(sect: etree._Element) -> None:
    clear_children(sect, "w:type")
    typ = etree.Element(W + "type")
    typ.set(W + "val", "nextPage")
    sect.insert(0, typ)


def find_section_template(body: etree._Element) -> etree._Element:
    for sect in body.xpath(".//w:sectPr", namespaces=NS):
        if sect.xpath("./w:headerReference", namespaces=NS):
            return deepcopy(sect)
    sect = body.xpath(".//w:sectPr", namespaces=NS)[-1]
    return deepcopy(sect)


def sectionize_document(path: Path, body_total: str = "58") -> dict:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        names = z.namelist()
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("未找到 w:body")

    paragraphs = body.xpath("./w:p", namespaces=NS)
    toc_title = intro = None
    for i, p in enumerate(paragraphs):
        txt = text_of(p)
        if txt in {"目录", "目    录"} and toc_title is None:
            toc_title = i
        if toc_title is not None and txt == "引言":
            intro = i
            break
    if toc_title is None or intro is None:
        raise RuntimeError("未找到目录或引言")

    children = list(body)
    intro_elem = paragraphs[intro]
    intro_child_idx = children.index(intro_elem)

    # 避免重复插入目录后分节符。
    prev = intro_elem.getprevious()
    if prev is None or not prev.xpath(".//w:sectPr", namespaces=NS):
        template = find_section_template(body)
        add_header_ref(template, TOC_HEADER_RID)
        set_pgnum(template, fmt="upperRoman", start="1")
        set_section_type_next_page(template)
        break_p = etree.Element(W + "p")
        ppr = etree.SubElement(break_p, W + "pPr")
        ppr.append(template)
        body.insert(intro_child_idx, break_p)

    # 重新取所有分节。目录前不加页眉；目录分节用罗马；正文从引言开始阿拉伯数字。
    sects = body.xpath(".//w:sectPr", namespaces=NS)
    # section index 0-2: 封面/摘要/Abstract，保持无页眉页码。
    for idx, sect in enumerate(sects):
        if idx <= 2:
            remove_header_refs(sect)
            set_pgnum(sect, None, None)
        elif idx == 3:
            add_header_ref(sect, TOC_HEADER_RID)
            set_pgnum(sect, fmt="upperRoman", start="1")
            set_section_type_next_page(sect)
        elif idx == 4:
            add_header_ref(sect, BODY_HEADER_RID)
            set_pgnum(sect, fmt="decimal", start="1")
        else:
            add_header_ref(sect, BODY_HEADER_RID)
            set_pgnum(sect, None, None)

    replacements = {
        "word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"),
        "word/header4.xml": make_header_xml("toc", body_total),
        "word/header10.xml": make_header_xml("body", body_total),
    }
    # 未引用的页眉也清成正文页眉，避免 Word 继承异常时出现旧页码。
    for name in names:
        if re.match(r"word/header\d+\.xml$", name) and name not in replacements:
            replacements[name] = make_header_xml("body", body_total)
    rewrite_members(path, replacements)
    return {"toc_index": toc_title, "intro_index": intro, "section_count": len(sects)}


def export_pdf(docx: Path, pdf: Path) -> dict:
    script = docx.parent / "_export_pdf_readonly.ps1"
    script.write_text(
        rf"""
$ErrorActionPreference='Stop'
$docx='{str(docx)}'
$pdf='{str(pdf)}'
$word=New-Object -ComObject Word.Application
$word.Visible=$false
$word.DisplayAlerts=0
$doc=$word.Documents.Open($docx,$false,$true)
try {{
  foreach ($field in $doc.Fields) {{ try {{ $field.Update() | Out-Null }} catch {{ }} }}
  $doc.ExportAsFixedFormat($pdf,17)
  [PSCustomObject]@{{status='ok'; pages=$doc.ComputeStatistics(2); paragraphs=$doc.Paragraphs.Count}} | ConvertTo-Json -Compress
}} finally {{
  $doc.Close($false)
  $word.Quit()
}}
""",
        encoding="utf-8-sig",
    )
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    try:
        script.unlink(missing_ok=True)
    except OSError:
        pass
    return {"returncode": proc.returncode, "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip()}


def extract_pdf_pages(pdf: Path) -> dict:
    import fitz

    doc = fitz.open(str(pdf))
    marks = []
    heading_queries = [
        "引言", "1工程简介", "1.1建筑概况", "1.2室外的设计相关参数", "1.3室内的设计相关参数",
        "2负荷计算", "2.1建筑围护结构资料", "2.2冷、湿负荷的计算", "2.2.1外墙瞬变传热形成的逐时冷负荷",
        "2.2.2设备冷负荷", "2.2.3外窗温差传热形成的逐时冷负荷", "2.2.4人体负荷",
        "2.2.5照明冷负荷", "2.2.6新风冷负荷", "2.3一期2001电化教研室冷负荷汇总",
        "3空调系统方案", "4空气处理过程计算和设备选型", "4.1风机盘管加独立新风系统",
        "4.1.1夏季处理过程", "4.1.2风机盘管供冷量校核", "4.2一次回风系统",
        "4.2.1夏季处理过程", "4.2.2 1001营业大厅空气处理机组选择", "4.3选取新风机",
        "5气流组织设计计算及校核", "5.1房间送、回风方式的确定", "5.2气流组织设计与校核",
        "5.2.1风机盘管加新风系统的双层百叶侧送风气流组织校核计算",
        "5.2.2一次回风系统使用的散流器气流组织的校核计算",
        "5.3Fluent气流组织模拟计算分析", "5.3.1模拟方案与边界条件设定",
        "5.3.2网格划分与计算方法", "5.3.3模拟结果分析与对比", "5.3.4结论",
        "6空调风系统设计及水力计算", "6.1风管和空气流速的确定", "6.2 送风管水力计算",
        "6.3 送风管道的校核计算", "6.4 新风系统的水力计算",
        "7空调水系统设计及水力计算", "7.1水系统方案", "7.2送水管管径计算", "7.3水系统水力计算",
        "7.4冷凝水管道设计计算", "7.4.1冷凝水管选择与布置方式", "7.4.2冷凝水管管径确定",
        "8通风及排风系统设计", "8.1卫生间排风系统设计", "8.2厨房排风量计算",
        "9冷热源系统的设计", "9.1冷热源的选择", "9.1.1提出冷热源方案", "9.1.2选择冷热源设备",
        "9.2冷冻水泵选择设计", "9.2.1水泵流量计算", "9.2.2水泵扬程计算", "9.2.3管网特性曲线",
        "9.3膨胀水箱的设计", "10空调系统的消音、保温与减振", "10.1空调系统的消音设计",
        "10.2空调系统的保温设计", "10.2.1保温的目的", "10.2.2管道保温设计",
        "10.3空调设备防振设计", "10.3.1减振材料和减振器的选取", "10.3.2设备和管道减振的设计",
        "11  空调系统自动化设计", "12空调冷热源的经济性分析", "12.1系统方案对比选择",
        "12.2制冷机组COP分析", "12.3三种方案初投资分析", "12.4运行效益分析",
        "12.5 综合经济性对比", "12.6总结", "结论", "参考文献",
    ]
    first_heading_page: dict[str, int] = {}
    old_static = []
    for i, page in enumerate(doc):
        txt = page.get_text("text")
        lines = [l.strip() for l in txt.splitlines() if l.strip()]
        for s in ["第2页共50页", "第3页共50页", "第6页共50页", "第12页共50页", "第18页共50页", "第25页共50页", "第26页共50页"]:
            if s in txt:
                old_static.append({"pdf_page": i + 1, "text": s})
        mark = None
        for line in lines:
            m = re.search(r"第\s*([0-9IVXLCDM]+)\s*页\s*共\s*([0-9IVXLCDM]+)\s*页", line)
            if m:
                mark = {"pdf_page": i + 1, "page": m.group(1), "total": m.group(2), "raw": line}
                break
        if mark:
            marks.append(mark)
        compact = re.sub(r"\s+", "", txt)
        compact_lines = [re.sub(r"\s+", "", line) for line in lines]
        for q in heading_queries:
            if q in first_heading_page:
                continue
            qc = re.sub(r"\s+", "", q)
            # “结论”“参考文献”太短，正文引用句或小节标题里也可能出现，
            # 必须按整行标题命中，避免把目录页或正文句子误当最终章节。
            if q in {"结论", "参考文献"}:
                matched = qc in compact_lines
            else:
                matched = qc in compact
            if not matched:
                continue
            # 跳过目录页命中。
            if i + 1 <= 6:
                continue
            page_no = int(mark["page"]) if mark and mark["page"].isdigit() else i + 1
            first_heading_page[q] = page_no
    return {
        "pdf_pages": len(doc),
        "marks": marks,
        "old_static": old_static,
        "first_heading_page": first_heading_page,
        "last_mark": marks[-1] if marks else None,
    }


def update_toc_pages(path: Path, page_map: dict[str, int], body_total: str) -> dict:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("未找到 w:body")
    in_toc = False
    changed = 0
    for p in body.xpath("./w:p", namespaces=NS):
        txt = text_of(p)
        if txt in {"目录", "目    录"}:
            in_toc = True
            continue
        if in_toc and txt == "引言":
            break
        if not in_toc or not txt:
            continue
        for heading, page in sorted(page_map.items(), key=lambda kv: -len(kv[0])):
            if txt.startswith(heading):
                texts = p.xpath(".//w:t", namespaces=NS)
                if texts:
                    texts[0].text = f"{heading}{page}"
                    for t in texts[1:]:
                        t.text = ""
                    changed += 1
                break
    rewrite_members(path, {
        "word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"),
        "word/header10.xml": make_header_xml("body", body_total),
    })
    return {"toc_entries_changed": changed}


def inspect_docx(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    body = root.find(".//w:body", namespaces=NS)
    toc = []
    in_toc = False
    for p in body.xpath("./w:p", namespaces=NS):
        txt = text_of(p)
        if txt in {"目录", "目    录"}:
            in_toc = True
            toc.append(txt)
            continue
        if in_toc and txt == "引言":
            break
        if in_toc and txt:
            toc.append(txt)
    return {
        "counts": counts(path),
        "toc_entry_count": max(0, len(toc) - 1),
        "toc_first": toc[:8],
        "toc_last": toc[-8:],
        "error_refs": xml.count("错误!未找到引用源"),
        "bad_22": xml.count("[22]"),
        "bad_30": xml.count("[30]"),
    }


def main() -> None:
    shutil.copy2(SOURCE, OUTPUT)
    before = counts(OUTPUT)
    sectionize = sectionize_document(OUTPUT, body_total="58")
    pdf1 = export_pdf(OUTPUT, PDF)
    pdf_info1 = extract_pdf_pages(PDF) if PDF.exists() else {}
    last_mark = pdf_info1.get("last_mark") or {}
    body_total = str(last_mark.get("page") or "58")
    toc_update = update_toc_pages(OUTPUT, pdf_info1.get("first_heading_page", {}), body_total)
    # Re-export after TOC + total update.
    pdf2 = export_pdf(OUTPUT, PDF)
    pdf_info2 = extract_pdf_pages(PDF) if PDF.exists() else {}
    after = counts(OUTPUT)
    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "pdf": str(PDF),
        "sectionize": sectionize,
        "first_export": pdf1,
        "first_pdf_info": pdf_info1,
        "body_total_used": body_total,
        "toc_update": toc_update,
        "second_export": pdf2,
        "second_pdf_info": pdf_info2,
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": before == after,
        "final_inspection": inspect_docx(OUTPUT),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

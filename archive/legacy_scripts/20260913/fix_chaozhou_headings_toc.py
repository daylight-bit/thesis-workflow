from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_preserve_layout_revision\潮州智联大厦空调工程设计_按原稿版式修订完成.docx"
REPORT = BASE / r"output\chaozhou_preserve_layout_revision\heading_toc_fix_report.json"
FONT_FIX_SCRIPT = BASE / r"scripts\fix_chaozhou_all_region_fonts.py"
PYTHON = r"C:\Users\28127\AppData\Local\Programs\Python\Python312\python.exe"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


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
    }


def rewrite_members(path: Path, updates: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, updates.get(item.filename, src.read(item.filename)))
    tmp.replace(path)


def child(parent: etree._Element, local: str) -> etree._Element | None:
    return parent.find(qn(local))


def ensure_child(parent: etree._Element, local: str, before: str | None = None) -> etree._Element:
    found = child(parent, local)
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


def remove_children(parent: etree._Element, local: str) -> None:
    tag = qn(local)
    for item in list(parent):
        if item.tag == tag:
            parent.remove(item)


def set_rfonts(rpr: etree._Element, east_asia: str, ascii_font: str) -> None:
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


def set_bold(rpr: etree._Element, bold: bool) -> None:
    remove_children(rpr, "b")
    remove_children(rpr, "bCs")
    if bold:
        rpr.append(etree.Element(qn("b")))
        rpr.append(etree.Element(qn("bCs")))


def paragraph_with_text(text: str, font_ea: str = "宋体", font_ascii: str = "Times New Roman", size: str = "24") -> etree._Element:
    p = etree.Element(qn("p"))
    r = etree.SubElement(p, qn("r"))
    rpr = etree.SubElement(r, qn("rPr"))
    set_rfonts(rpr, font_ea, font_ascii)
    set_size(rpr, size)
    t = etree.SubElement(r, qn("t"))
    t.text = text
    return p


def set_para_style(p: etree._Element, style_id: str | None) -> None:
    ppr = ensure_child(p, "pPr", before="r")
    remove_children(ppr, "pStyle")
    if style_id:
        pstyle = etree.Element(qn("pStyle"))
        pstyle.set(qn("val"), style_id)
        ppr.insert(0, pstyle)


def set_outline(p: etree._Element, level: int | None) -> None:
    ppr = ensure_child(p, "pPr", before="r")
    remove_children(ppr, "outlineLvl")
    if level is not None:
        ol = etree.Element(qn("outlineLvl"))
        ol.set(qn("val"), str(level - 1))
        ppr.append(ol)


def set_heading_font(p: etree._Element, level: int) -> None:
    if level == 1:
        east_asia, size = "黑体", "28"
    elif level == 2:
        east_asia, size = "黑体", "24"
    else:
        east_asia, size = "楷体", "24"
    ppr = ensure_child(p, "pPr", before="r")
    rpr = ensure_child(ppr, "rPr")
    set_rfonts(rpr, east_asia, "Times New Roman")
    set_size(rpr, size)
    set_bold(rpr, False)
    spacing = ensure_child(ppr, "spacing")
    spacing.set(qn("line"), "400")
    spacing.set(qn("lineRule"), "exact")
    for run in p.xpath("./w:r", namespaces=NS):
        if not run.xpath(".//w:t", namespaces=NS):
            continue
        rrpr = ensure_child(run, "rPr", before="t")
        set_rfonts(rrpr, east_asia, "Times New Roman")
        set_size(rrpr, size)
        set_bold(rrpr, False)


def clear_heading_font(p: etree._Element) -> None:
    ppr = ensure_child(p, "pPr", before="r")
    rpr = ensure_child(ppr, "rPr")
    set_rfonts(rpr, "宋体", "Times New Roman")
    set_size(rpr, "24")
    set_bold(rpr, False)
    for run in p.xpath("./w:r", namespaces=NS):
        if not run.xpath(".//w:t", namespaces=NS):
            continue
        rrpr = ensure_child(run, "rPr", before="t")
        set_rfonts(rrpr, "宋体", "Times New Roman")
        set_size(rrpr, "24")
        set_bold(rrpr, False)


def is_inside_sdt(elem: etree._Element) -> bool:
    parent = elem.getparent()
    while parent is not None:
        if parent.tag == qn("sdt"):
            return True
        parent = parent.getparent()
    return False


def is_inside_table(elem: etree._Element) -> bool:
    parent = elem.getparent()
    while parent is not None:
        if parent.tag == qn("tbl"):
            return True
        parent = parent.getparent()
    return False


def desired_heading_level(text: str) -> int | None:
    stripped = re.sub(r"\s+", "", text.strip())
    if not stripped:
        return None
    if stripped in {"引言", "结论", "参考文献"}:
        return 1
    if stripped == "11空调系统自动化设计":
        return 1
    # 当前正文没有单独的 8 章一级标题，保留用户已经确认的 8.2 厨房排风量标题为二级。
    if re.fullmatch(r"\d+\.\d+\.\d+.+", stripped):
        return 3
    if re.fullmatch(r"\d+\.\d+.+", stripped):
        return 2
    if re.fullmatch(r"\d+.+", stripped):
        return 1
    return None


def is_caption(text: str) -> bool:
    return bool(re.match(r"^(图|表)\s*\d+(?:\s*-\s*\d+|-?\d*)\s+.+", text.strip()))


def is_body_content_start(text: str) -> bool:
    return text.strip() == "引言"


def is_after_references(mode: str) -> bool:
    return mode == "after_refs"


def clean_headings(root: etree._Element) -> dict[str, object]:
    changed = {"set": [], "cleared": []}
    mode = "front"
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        text = text_of(p)
        if is_inside_sdt(p):
            continue
        if text == "引言":
            mode = "body"
        if text == "参考文献":
            mode = "refs"
        if mode == "front":
            continue
        if is_after_references(mode):
            continue
        current_ol = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
        current_level = int(current_ol.get(qn("val"))) + 1 if current_ol is not None and current_ol.get(qn("val")) in {"0", "1", "2"} else None
        # 目录只取正文段落，不取表格内容、图表题注、空段落和普通列表项。
        target = None
        if not is_inside_table(p) and not is_caption(text):
            target = desired_heading_level(text)
        if text == "参考文献":
            target = 1
        if target is not None:
            set_outline(p, target)
            set_heading_font(p, target)
            changed["set"].append({"text": text, "level": target})
        else:
            if current_level is not None:
                set_outline(p, None)
                clear_heading_font(p)
                changed["cleared"].append({"text": text[:120], "old_level": current_level})
        if text == "参考文献":
            mode = "after_refs"
    return changed


def remove_old_toc_and_insert_field(root: etree._Element) -> dict[str, object]:
    body = root.find(".//w:body", namespaces=NS)
    assert body is not None
    children = list(body)
    removed = []
    first_toc_index = None
    for idx, elem in enumerate(children):
        if elem.tag == qn("sdt") and ("目录" in text_of(elem) or "工程简介" in text_of(elem) or "参考文献" in text_of(elem)):
            if first_toc_index is None:
                first_toc_index = idx
            removed.append({"index": idx, "text": text_of(elem)[:120]})
            body.remove(elem)
    if first_toc_index is None:
        # 摘要、Abstract 后插入。
        first_toc_index = 47
    toc_title = paragraph_with_text("目录", "黑体", "Times New Roman", "32")
    ppr = ensure_child(toc_title, "pPr", before="r")
    jc = ensure_child(ppr, "jc")
    jc.set(qn("val"), "center")
    spacing = ensure_child(ppr, "spacing")
    spacing.set(qn("line"), "360")
    spacing.set(qn("lineRule"), "auto")

    field_p = etree.Element(qn("p"))
    ppr2 = etree.SubElement(field_p, qn("pPr"))
    rpr2 = etree.SubElement(ppr2, qn("rPr"))
    set_rfonts(rpr2, "宋体", "Times New Roman")
    set_size(rpr2, "24")
    begin = etree.SubElement(field_p, qn("r"))
    etree.SubElement(begin, qn("fldChar")).set(qn("fldCharType"), "begin")
    instr_r = etree.SubElement(field_p, qn("r"))
    instr = etree.SubElement(instr_r, qn("instrText"))
    instr.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    instr.text = r' TOC \o "1-3" \h \z \u '
    sep = etree.SubElement(field_p, qn("r"))
    etree.SubElement(sep, qn("fldChar")).set(qn("fldCharType"), "separate")
    placeholder = etree.SubElement(field_p, qn("r"))
    pr = etree.SubElement(placeholder, qn("rPr"))
    set_rfonts(pr, "宋体", "Times New Roman")
    set_size(pr, "24")
    t = etree.SubElement(placeholder, qn("t"))
    t.text = "目录将在打开文档时更新"
    end = etree.SubElement(field_p, qn("r"))
    etree.SubElement(end, qn("fldChar")).set(qn("fldCharType"), "end")

    body.insert(first_toc_index, field_p)
    body.insert(first_toc_index, toc_title)
    return {"removed_old_toc_blocks": removed, "insert_index": first_toc_index}


def update_settings(settings_data: bytes) -> bytes:
    root = etree.fromstring(settings_data)
    existing = root.find("./w:updateFields", namespaces=NS)
    if existing is None:
        existing = etree.Element(qn("updateFields"))
        root.append(existing)
    existing.set(qn("val"), "true")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")


def fix_ooxml(path: Path) -> dict[str, object]:
    before = package_counts(path)
    updates: dict[str, bytes] = {}
    with zipfile.ZipFile(path, "r") as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
        heading_changes = clean_headings(root)
        toc_changes = remove_old_toc_and_insert_field(root)
        updates["word/document.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
        if "word/settings.xml" in zf.namelist():
            updates["word/settings.xml"] = update_settings(zf.read("word/settings.xml"))
    rewrite_members(path, updates)
    after = package_counts(path)
    return {
        "before_counts": before,
        "after_counts": after,
        "core_counts_preserved": {
            key: before[key] == after[key]
            for key in ["tables_xml", "media", "embeddings", "objects", "drawings", "omml", "error_refs"]
        },
        "heading_changes": heading_changes,
        "toc_changes": toc_changes,
    }


def update_toc_with_word(path: Path) -> dict[str, object]:
    ps1 = BASE / "tmp_update_toc.ps1"
    ps1.write_text(
        f"""
$docx = '{str(path)}'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {{
  $doc = $word.Documents.Open($docx, $false, $false)
  $fieldsBefore = $doc.Fields.Count
  foreach ($field in @($doc.Fields)) {{ $null = $field.Update() }}
  foreach ($toc in @($doc.TablesOfContents)) {{ $toc.Update() }}
  $pageCount = $doc.ComputeStatistics(2)
  $tocCount = $doc.TablesOfContents.Count
  $fieldsAfter = $doc.Fields.Count
  $doc.Save()
  $doc.Close($false)
  [PSCustomObject]@{{ Opened=$true; PageCount=$pageCount; TablesOfContents=$tocCount; FieldsBefore=$fieldsBefore; FieldsAfter=$fieldsAfter }} | ConvertTo-Json -Depth 4
}} finally {{
  $word.Quit()
}}
""".strip(),
        encoding="utf-8-sig",
    )
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        return {
            "returncode": completed.returncode,
            "stdout": completed.stdout.strip(),
            "stderr": completed.stderr.strip(),
        }
    finally:
        try:
            ps1.unlink()
        except OSError:
            pass


def extract_toc_and_headings(path: Path) -> dict[str, object]:
    with zipfile.ZipFile(path) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    headings = []
    toc_texts = []
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        text = text_of(p)
        if is_inside_sdt(p):
            continue
        ol = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
        if ol is not None and ol.get(qn("val")) in {"0", "1", "2"}:
            headings.append({"level": int(ol.get(qn("val"))) + 1, "text": text})
    in_toc = False
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        text = text_of(p)
        if text == "目录":
            in_toc = True
            toc_texts.append(text)
            continue
        if in_toc and text == "引言":
            break
        if in_toc and text:
            toc_texts.append(text)
    return {
        "heading_count": len(headings),
        "headings": headings,
        "toc_texts": toc_texts,
        "old_toc_text_present": any(token in "".join(toc_texts) for token in ["B座4004", "13结论", "谢辞", "附录51"]),
        "font_name_hits_document_xml": {name: xml.count(name) for name in ["Arial", "Calibri", "等线"]},
    }


def main() -> None:
    report: dict[str, object] = {"path": str(DOCX)}
    report["ooxml_fix"] = fix_ooxml(DOCX)
    report["word_update"] = update_toc_with_word(DOCX)
    # Word 更新目录后可能重写字体，复跑字体清理。
    subprocess.run([PYTHON, str(FONT_FIX_SCRIPT)], capture_output=True, text=True, timeout=180)
    report["final_counts"] = package_counts(DOCX)
    report["toc_and_headings_after"] = extract_toc_and_headings(DOCX)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

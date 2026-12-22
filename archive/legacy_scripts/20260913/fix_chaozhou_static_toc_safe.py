from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from lxml import etree


BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
DOCX = BASE / r"output\chaozhou_preserve_layout_revision\潮州智联大厦空调工程设计_按原稿版式修订完成.docx"
REPORT = BASE / r"output\chaozhou_preserve_layout_revision\static_toc_safe_report.json"
PAGES_JSON = BASE / r"output\chaozhou_preserve_layout_revision\static_toc_heading_pages.json"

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


def ensure_ppr(p: etree._Element) -> etree._Element:
    return ensure_child(p, "pPr", before="r")


def run_text(text: str, east_asia: str = "宋体", ascii_font: str = "Times New Roman", size: str = "24") -> etree._Element:
    r = etree.Element(qn("r"))
    rpr = etree.SubElement(r, qn("rPr"))
    set_rfonts(rpr, east_asia, ascii_font)
    set_size(rpr, size)
    t = etree.SubElement(r, qn("t"))
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return r


def make_paragraph(text: str = "", east_asia: str = "宋体", size: str = "24") -> etree._Element:
    p = etree.Element(qn("p"))
    if text:
        p.append(run_text(text, east_asia=east_asia, size=size))
    return p


def set_outline(p: etree._Element, level: int | None) -> None:
    ppr = ensure_ppr(p)
    remove_children(ppr, "outlineLvl")
    if level is not None:
        ol = etree.Element(qn("outlineLvl"))
        ol.set(qn("val"), str(level - 1))
        ppr.append(ol)


def set_paragraph_text_font(p: etree._Element, east_asia: str, size: str) -> None:
    ppr = ensure_ppr(p)
    rpr = ensure_child(ppr, "rPr")
    set_rfonts(rpr, east_asia, "Times New Roman")
    set_size(rpr, size)
    set_bold(rpr, False)
    spacing = ensure_child(ppr, "spacing")
    spacing.set(qn("line"), "400")
    spacing.set(qn("lineRule"), "exact")
    for r in p.xpath("./w:r", namespaces=NS):
        if not r.xpath(".//w:t", namespaces=NS):
            continue
        rrpr = ensure_child(r, "rPr", before="t")
        set_rfonts(rrpr, east_asia, "Times New Roman")
        set_size(rrpr, size)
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


def is_caption(text: str) -> bool:
    return bool(re.match(r"^(图|表)\s*\d+(?:\s*-\s*\d+|-?\d*)\s+.+", text.strip()))


def desired_heading_level(text: str) -> int | None:
    stripped = re.sub(r"\s+", "", text.strip())
    if not stripped:
        return None
    if stripped in {"引言", "结论", "参考文献"}:
        return 1
    if re.fullmatch(r"\d+\.\d+\.\d+.+", stripped):
        return 3
    if re.fullmatch(r"\d+\.\d+.+", stripped):
        return 2
    if re.fullmatch(r"\d+.+", stripped):
        return 1
    return None


def normalize_heading_text(text: str) -> str:
    replacements = {
        "2.2.2设备冷负荷": "2.2.5设备冷负荷",
        "8.2厨房排风量计算": "8.2厨房排风量计算",
        "4.2.2 1001营业大厅空气处理机组选择": "4.2.2 1001营业大厅空气处理机组选择",
    }
    return replacements.get(text, text)


def set_text_single_run(p: etree._Element, text: str) -> None:
    for r in list(p.xpath("./w:r", namespaces=NS)):
        p.remove(r)
    level = desired_heading_level(text) or 1
    if level == 1:
        east_asia, size = "黑体", "28"
    elif level == 2:
        east_asia, size = "黑体", "24"
    else:
        east_asia, size = "楷体", "24"
    p.append(run_text(text, east_asia=east_asia, size=size))


def clean_headings(root: etree._Element) -> dict[str, object]:
    mode = "front"
    set_items = []
    cleared = []
    renamed = []
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        text = text_of(p)
        if text == "引言":
            mode = "body"
        if mode == "front" or is_inside_sdt(p):
            continue
        current_ol = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
        current_level = int(current_ol.get(qn("val"))) + 1 if current_ol is not None and current_ol.get(qn("val")) in {"0", "1", "2"} else None
        target_text = normalize_heading_text(text)
        if target_text != text and current_level is not None:
            set_text_single_run(p, target_text)
            text = target_text
            renamed.append({"old": text, "new": target_text})
        target = None
        if not is_inside_table(p) and not is_caption(text):
            target = desired_heading_level(text)
        if target is not None:
            set_outline(p, target)
            if target == 1:
                set_paragraph_text_font(p, "黑体", "28")
            elif target == 2:
                set_paragraph_text_font(p, "黑体", "24")
            else:
                set_paragraph_text_font(p, "楷体", "24")
            set_items.append({"level": target, "text": text})
        elif current_level is not None:
            set_outline(p, None)
            set_paragraph_text_font(p, "宋体", "24")
            cleared.append({"old_level": current_level, "text": text[:100]})
    return {"set": set_items, "cleared": cleared, "renamed": renamed}


def collect_headings(root: etree._Element) -> list[dict[str, object]]:
    headings = []
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        if is_inside_sdt(p):
            continue
        ol = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
        if ol is None or ol.get(qn("val")) not in {"0", "1", "2"}:
            continue
        text = text_of(p)
        if not text:
            continue
        headings.append({"level": int(ol.get(qn("val"))) + 1, "text": text})
    return headings


def read_heading_pages(path: Path) -> list[dict[str, object]]:
    ps1 = BASE / "tmp_read_heading_pages.ps1"
    ps1.write_text(
        f"""
$docx = '{str(path)}'
$out = '{str(PAGES_JSON)}'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {{
  $doc = $word.Documents.Open($docx, $false, $true)
  $items = @()
  for ($i = 1; $i -le $doc.Paragraphs.Count; $i++) {{
    $p = $doc.Paragraphs.Item($i)
    $lvl = [int]$p.OutlineLevel
    if ($lvl -ge 1 -and $lvl -le 3) {{
      $txt = $p.Range.Text
      $txt = $txt -replace "[`r`a\\x07]", ""
      $txt = $txt.Trim()
      if ($txt.Length -gt 0) {{
        $items += [PSCustomObject]@{{ Index=$i; Level=$lvl; Text=$txt; Page=[int]$p.Range.Information(3) }}
      }}
    }}
  }}
  $items | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $out -Encoding UTF8
  $doc.Close($false)
  [PSCustomObject]@{{ Opened=$true; Count=$items.Count; Out=$out }} | ConvertTo-Json -Depth 4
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
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr or completed.stdout)
        data = json.loads(PAGES_JSON.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            data = [data]
        return data
    finally:
        try:
            ps1.unlink()
        except OSError:
            pass


def make_toc_title() -> etree._Element:
    p = make_paragraph("目录", "黑体", "32")
    ppr = ensure_ppr(p)
    jc = ensure_child(ppr, "jc")
    jc.set(qn("val"), "center")
    spacing = ensure_child(ppr, "spacing")
    spacing.set(qn("line"), "360")
    spacing.set(qn("lineRule"), "auto")
    return p


def make_toc_entry(item: dict[str, object]) -> etree._Element:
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
    east_asia = "黑体" if level == 1 else ("宋体" if level == 2 else "宋体")
    set_rfonts(rpr, east_asia, "Times New Roman")
    set_size(rpr, "24")
    p.append(run_text(text, east_asia=east_asia, size="24"))
    tab_run = etree.Element(qn("r"))
    tab_run.append(etree.Element(qn("tab")))
    p.append(tab_run)
    p.append(run_text(page, east_asia=east_asia, size="24"))
    return p


def replace_toc(root: etree._Element, toc_items: list[dict[str, object]]) -> dict[str, object]:
    body = root.find(".//w:body", namespaces=NS)
    assert body is not None
    old_blocks = []
    children = list(body)
    first_index = None
    for idx, elem in enumerate(children):
        elem_text = text_of(elem)
        if elem.tag == qn("sdt") and ("目录" in elem_text or "工程简介" in elem_text or "参考文献" in elem_text):
            if first_index is None:
                first_index = idx
            old_blocks.append({"index": idx, "text": elem_text[:120]})
            body.remove(elem)
    if first_index is None:
        for idx, elem in enumerate(list(body)):
            if text_of(elem) == "引言":
                first_index = idx
                break
    if first_index is None:
        first_index = 47
    new_nodes = [make_toc_title()] + [make_toc_entry(item) for item in toc_items]
    for offset, node in enumerate(new_nodes):
        body.insert(first_index + offset, node)
    return {"old_blocks_removed": old_blocks, "insert_index": first_index, "toc_count": len(toc_items)}


def apply_ooxml(path: Path, toc_items: list[dict[str, object]]) -> dict[str, object]:
    with zipfile.ZipFile(path) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
    heading_fix = clean_headings(root)
    # toc_items 已经按清理后的标题读取；这里用页码结果替换目录。
    toc_fix = replace_toc(root, toc_items)
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_member(path, "word/document.xml", data)
    return {"heading_fix": heading_fix, "toc_fix": toc_fix}


def first_pass_clean(path: Path) -> dict[str, object]:
    with zipfile.ZipFile(path) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
    heading_fix = clean_headings(root)
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_member(path, "word/document.xml", data)
    return heading_fix


def main() -> None:
    report: dict[str, object] = {"path": str(DOCX), "before": package_counts(DOCX)}
    report["heading_first_pass"] = first_pass_clean(DOCX)
    toc_items = read_heading_pages(DOCX)
    report["word_read_pages_count"] = len(toc_items)
    report["toc_items_sample"] = toc_items[:20]
    report["ooxml_toc"] = apply_ooxml(DOCX, toc_items)
    report["after"] = package_counts(DOCX)
    with zipfile.ZipFile(DOCX) as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
    report["final_heading_count"] = len(collect_headings(root))
    report["final_headings"] = collect_headings(root)
    toc_text = []
    in_toc = False
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        txt = text_of(p)
        if txt == "目录":
            in_toc = True
        elif in_toc and txt == "引言":
            break
        if in_toc and txt:
            toc_text.append(txt)
    report["toc_texts"] = toc_text
    report["old_toc_residue"] = any(token in "".join(toc_text) for token in ["B座4004", "13结论", "谢辞", "附录51", "9.3冷却水泵"])
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

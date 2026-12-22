from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from lxml import etree

BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
SOURCE = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_格式题注交叉引用修正版.docx"
OUTPUT = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_终稿排版题注目录完成版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\final_word_toc_report.json"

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


def clear_heading_format(p: etree._Element) -> None:
    ppr = get_or_add(p, "w:pPr", before="w:r")
    clear_children(ppr, "w:pStyle")
    clear_children(ppr, "w:outlineLvl")


def preclean_ooxml(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("未找到 w:body")

    changes: list[str] = []
    # 封面日期不能作为一级标题，否则自动目录会把日期收进去。
    for p in body.xpath("./w:p", namespaces=NS):
        if text_of(p) == "2026年5月20日":
            clear_heading_format(p)
            changes.append("封面日期移出标题级别")

    # 清理可能残留的静态目录，保留一个目录标题，后面由 Word COM 生成真实目录。
    paragraphs = body.xpath("./w:p", namespaces=NS)
    toc_start = toc_end = None
    for i, p in enumerate(paragraphs):
        if text_of(p) in {"目录", "目    录"}:
            toc_start = i
            break
    if toc_start is not None:
        for j in range(toc_start + 1, len(paragraphs)):
            if text_of(paragraphs[j]) == "引言":
                toc_end = j
                break
    if toc_start is not None and toc_end is not None:
        children = list(body)
        start_idx = children.index(paragraphs[toc_start])
        end_idx = children.index(paragraphs[toc_end])
        # 删除目录标题到引言之前所有内容，再重新插入目录标题，避免旧条目混入。
        for elem in children[start_idx:end_idx]:
            body.remove(elem)
        title = etree.Element(W + "p")
        ppr = etree.SubElement(title, W + "pPr")
        jc = etree.SubElement(ppr, W + "jc")
        jc.set(W + "val", "center")
        spacing = etree.SubElement(ppr, W + "spacing")
        spacing.set(W + "line", "360")
        spacing.set(W + "lineRule", "auto")
        spacing.set(W + "after", "240")
        run = etree.SubElement(title, W + "r")
        rpr = etree.SubElement(run, W + "rPr")
        rf = etree.SubElement(rpr, W + "rFonts")
        rf.set(W + "ascii", "Times New Roman")
        rf.set(W + "hAnsi", "Times New Roman")
        rf.set(W + "eastAsia", "黑体")
        rf.set(W + "cs", "Times New Roman")
        sz = etree.SubElement(rpr, W + "sz")
        sz.set(W + "val", "32")
        szcs = etree.SubElement(rpr, W + "szCs")
        szcs.set(W + "val", "32")
        etree.SubElement(run, W + "t").text = "目    录"
        body.insert(start_idx, title)
        changes.append(f"删除旧静态目录 {end_idx - start_idx} 个节点")

    rewrite_member(path, "word/document.xml", etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"))
    return {"changes": changes}


def run_word_toc(output: Path) -> dict:
    script = output.parent / "_update_toc_word_com.ps1"
    # 这里用 PowerShell 脚本文件，避免复杂 COM 调用在命令行引号中出错。
    script.write_text(
        rf"""
$ErrorActionPreference = 'Stop'
$path = '{str(output)}'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
$doc = $word.Documents.Open($path)
try {{
    $paras = $doc.Paragraphs
    $tocTitle = $null
    $intro = $null
    for ($i = 1; $i -le $paras.Count; $i++) {{
        $txt = $paras.Item($i).Range.Text
        $clean = ($txt -replace '[\r\a]', '').Trim()
        if ($null -eq $tocTitle -and ($clean -eq '目录' -or $clean -eq '目    录')) {{
            $tocTitle = $paras.Item($i)
            continue
        }}
        if ($null -ne $tocTitle -and $clean -eq '引言') {{
            $intro = $paras.Item($i)
            break
        }}
    }}
    if ($null -eq $tocTitle -or $null -eq $intro) {{
        throw '未找到目录标题或引言段落'
    }}
    $deleteStart = $tocTitle.Range.End
    $deleteEnd = $intro.Range.Start
    if ($deleteEnd -gt $deleteStart) {{
        $rangeToDelete = $doc.Range($deleteStart, $deleteEnd)
        $rangeToDelete.Delete() | Out-Null
    }}
    $insertRange = $doc.Range($tocTitle.Range.End, $tocTitle.Range.End)
    $insertRange.InsertParagraphAfter()
    $insertRange = $doc.Range($tocTitle.Range.End, $tocTitle.Range.End)
    while ($doc.TablesOfContents.Count -gt 0) {{
        $doc.TablesOfContents.Item(1).Delete()
    }}
    $toc = $doc.TablesOfContents.Add($insertRange, $true, 1, 3, $true, '', $true, $true, '', $true, $true, $true)
    $toc.Update()
    foreach ($field in $doc.Fields) {{
        try {{ $field.Update() | Out-Null }} catch {{ }}
    }}
    $doc.Save()
    [PSCustomObject]@{{
        status = 'ok'
        toc_count = $doc.TablesOfContents.Count
        paragraphs = $doc.Paragraphs.Count
        pages = $doc.ComputeStatistics(2)
    }} | ConvertTo-Json -Compress
}}
finally {{
    $doc.Close($true)
    $word.Quit()
}}
""",
        encoding="utf-8-sig",
    )
    completed = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        script.unlink(missing_ok=True)
    except OSError:
        pass
    return {
        "returncode": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
    }


def inspect_final(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    paras = root.xpath(".//w:p", namespaces=NS)

    def pstyle(p: etree._Element) -> str:
        s = p.find("./w:pPr/w:pStyle", namespaces=NS)
        return s.get(W + "val") if s is not None else ""

    def outline(p: etree._Element) -> str:
        o = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
        return o.get(W + "val") if o is not None else ""

    heading_paras = [
        {"text": text_of(p), "style": pstyle(p), "outline": outline(p)}
        for p in paras
        if pstyle(p).startswith("Heading") or outline(p) != ""
    ]
    toc_texts = []
    in_toc = False
    for p in paras:
        txt = text_of(p)
        if txt in {"目录", "目    录"}:
            in_toc = True
            toc_texts.append(txt)
            continue
        if in_toc and txt == "引言":
            break
        if in_toc and txt:
            toc_texts.append(txt)

    cited = set()
    refs = set()
    in_refs = False
    bad_sup = []
    for i, p in enumerate(paras):
        txt = text_of(p).replace("，", ",")
        if txt == "参考文献":
            in_refs = True
            continue
        if in_refs:
            m = re.match(r"^\[(\d+)\]", txt)
            if m:
                refs.add(int(m.group(1)))
            continue
        for m in re.finditer(r"\[(\d+(?:[-,]\d+)*)\]", txt):
            for part in m.group(1).split(","):
                if "-" in part:
                    a, b = part.split("-", 1)
                    if a.isdigit() and b.isdigit():
                        cited.update(range(int(a), int(b) + 1))
                elif part.isdigit():
                    cited.add(int(part))
            if not p.xpath(".//w:vertAlign[@w:val='superscript']", namespaces=NS):
                bad_sup.append({"paragraph_index": i, "text": txt[:160]})
    return {
        "counts": counts(path),
        "heading_count": len(heading_paras),
        "heading_paras": heading_paras,
        "toc_texts": toc_texts,
        "toc_entry_count": max(0, len(toc_texts) - 1),
        "cited_numbers": sorted(cited),
        "reference_numbers": sorted(refs),
        "missing_refs_for_cites": sorted(cited - refs),
        "uncited_refs": sorted(refs - cited),
        "bad_superscript_count": len(bad_sup),
        "bad_superscript_sample": bad_sup[:10],
        "error_refs": xml.count("错误!未找到引用源"),
    }


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, OUTPUT)
    before = counts(OUTPUT)
    preclean = preclean_ooxml(OUTPUT)
    after_preclean = counts(OUTPUT)
    word_result = run_word_toc(OUTPUT)
    after_word = counts(OUTPUT)
    final = inspect_final(OUTPUT)
    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "preclean": preclean,
        "word_toc_update": word_result,
        "package_before": before,
        "package_after_preclean": after_preclean,
        "package_after_word": after_word,
        "package_counts_preserved": before == after_preclean == after_word,
        "final_inspection": final,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

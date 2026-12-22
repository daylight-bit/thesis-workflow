from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree


NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = f"{{{NS['w']}}}"


def qn(local: str) -> str:
    return W + local


def text_of(elem: etree._Element) -> str:
    return "".join(elem.xpath(".//w:t/text()", namespaces=NS)).strip()


def all_text(elem: etree._Element) -> str:
    return "".join(elem.xpath(".//w:t/text()", namespaces=NS))


def package_counts(path: Path) -> dict[str, int]:
    with ZipFile(path) as z:
        names = z.namelist()
        doc_xml = z.read("word/document.xml")
    root = etree.fromstring(doc_xml)
    return {
        "media": sum(1 for n in names if n.startswith("word/media/")),
        "embeddings": sum(1 for n in names if n.startswith("word/embeddings/")),
        "objects": doc_xml.count(b"<w:object"),
        "drawings": doc_xml.count(b"<w:drawing"),
        "tables_xml": len(root.xpath(".//w:tbl", namespaces=NS)),
        "omml": doc_xml.count(b"<m:oMath"),
        "error_refs": all_text(root).count("错误!未找到引用源") + all_text(root).count("错误！未找到引用源"),
    }


def rewrite_members(src: Path, dst: Path, replacements: dict[str, bytes]) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=str(dst.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink(missing_ok=True)
    with ZipFile(src, "r") as zin, ZipFile(tmp, "w", compression=ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, replacements.get(item.filename, zin.read(item.filename)))
    shutil.move(str(tmp), str(dst))


def read_heading_pages_with_word(docx: Path, out_json: Path) -> list[dict]:
    ps = out_json.with_suffix(".ps1")
    ps.write_text(
        "\n".join(
            [
                "$ErrorActionPreference='Stop'",
                f"$docx={json.dumps(str(docx), ensure_ascii=False)}",
                f"$out={json.dumps(str(out_json), ensure_ascii=False)}",
                "$word=New-Object -ComObject Word.Application",
                "$word.Visible=$false",
                "$word.DisplayAlerts=0",
                "$doc=$null",
                "try {",
                "  $doc=$word.Documents.Open($docx,$false,$true)",
                "  $items=@()",
                "  for ($i=1; $i -le $doc.Paragraphs.Count; $i++) {",
                "    $p=$doc.Paragraphs.Item($i)",
                "    $lvl=[int]$p.OutlineLevel",
                "    if ($lvl -ge 1 -and $lvl -le 3) {",
                "      $txt=$p.Range.Text",
                "      $txt=$txt -replace \"[`r`a\\x07]\", \"\"",
                "      $txt=$txt.Trim()",
                "      if ($txt.Length -gt 0) {",
                "        $items += [PSCustomObject]@{Index=$i; Level=$lvl; Text=$txt; Page=[int]$p.Range.Information(3)}",
                "      }",
                "    }",
                "  }",
                "  $items | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $out -Encoding UTF8",
                "} finally {",
                "  if ($doc -ne $null) { $doc.Close($false) }",
                "  $word.Quit()",
                "}",
            ]
        ),
        encoding="utf-8-sig",
    )
    cp = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)],
        text=True,
        capture_output=True,
        timeout=180,
    )
    if cp.returncode != 0:
        raise RuntimeError(cp.stderr or cp.stdout)
    data = json.loads(out_json.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = [data]
    # The document has cover/abstract/Abstract + 3 TOC pages before body.
    # Word COM returns absolute rendered pages; displayed body page = absolute - 6.
    for item in data:
        if int(item["Page"]) >= 7:
            item["DisplayPage"] = int(item["Page"]) - 6
        else:
            item["DisplayPage"] = int(item["Page"])
    return data


def clean_heading_items(items: list[dict]) -> list[dict]:
    cleaned: list[dict] = []
    seen: set[str] = set()
    for item in items:
        text = str(item["Text"]).strip()
        if not text or text == "目    录" or text == "目录":
            continue
        if re.search(r"\.{3,}", text):
            continue
        if text in seen:
            continue
        if text in {"引言", "结论", "参考文献"} or re.match(r"^\d+(?:\.\d+){0,3}\s*[\u4e00-\u9fffA-Za-z]", text):
            cleaned.append(item)
            seen.add(text)
    return cleaned


def run_template(text: str, template: etree._Element | None = None) -> etree._Element:
    if template is not None:
        r = etree.fromstring(etree.tostring(template))
        for child in list(r):
            if child.tag != qn("rPr"):
                r.remove(child)
    else:
        r = etree.Element(qn("r"))
    t = etree.SubElement(r, qn("t"))
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return r


def make_toc_entry(text: str, page: int, level: int, template_p: etree._Element) -> etree._Element:
    p = etree.fromstring(etree.tostring(template_p))
    runs = p.xpath("./w:r", namespaces=NS)
    template_text_run = next((r for r in runs if any(t.text for t in r.xpath("./w:t", namespaces=NS))), None)
    for child in list(p):
        if child.tag != qn("pPr"):
            p.remove(child)
    # Keep the existing TOC paragraph properties, but normalize indentation per level.
    ppr = p.find("w:pPr", NS)
    if ppr is None:
        ppr = etree.Element(qn("pPr"))
        p.insert(0, ppr)
    ind = ppr.find("w:ind", NS)
    if ind is None:
        ind = etree.SubElement(ppr, qn("ind"))
    ind.set(qn("left"), str((level - 1) * 420))
    p.append(run_template(text, template_text_run))
    tab_run = etree.Element(qn("r"))
    tab_run.append(etree.Element(qn("tab")))
    p.append(tab_run)
    p.append(run_template(str(page), template_text_run))
    return p


def fix_document_xml(doc_xml: bytes, heading_items: list[dict]) -> tuple[bytes, dict]:
    root = etree.fromstring(doc_xml)
    body = root.find(".//w:body", NS)
    if body is None:
        raise RuntimeError("body not found")
    children = list(body)
    toc_start = None
    body_start = None
    for i, child in enumerate(children):
        if child.tag == qn("p") and text_of(child) in {"目    录", "目录"} and toc_start is None:
            toc_start = i
        if child.tag == qn("p") and text_of(child) == "引言":
            ol = child.find("./w:pPr/w:outlineLvl", NS)
            if ol is not None:
                body_start = i
                break
    if toc_start is None or body_start is None or body_start <= toc_start:
        raise RuntimeError(f"could not locate toc/body start: toc={toc_start}, body={body_start}")

    old_toc_nodes = children[toc_start:body_start]
    title_template = old_toc_nodes[0]
    entry_template = next((n for n in old_toc_nodes[1:] if n.tag == qn("p") and text_of(n)), title_template)
    for node in old_toc_nodes:
        body.remove(node)

    new_nodes = [etree.fromstring(etree.tostring(title_template))]
    for item in heading_items:
        new_nodes.append(make_toc_entry(str(item["Text"]), int(item["DisplayPage"]), int(item["Level"]), entry_template))
    for offset, node in enumerate(new_nodes):
        body.insert(toc_start + offset, node)

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"), {
        "old_toc_count": len(old_toc_nodes),
        "new_toc_count": len(new_nodes),
        "toc_start": toc_start,
        "body_start": body_start,
        "toc_entries": [{"text": i["Text"], "page": i["DisplayPage"], "level": i["Level"]} for i in heading_items],
    }


def fix_headers(members: dict[str, bytes], body_total: int) -> tuple[dict[str, bytes], list[dict]]:
    changed = []
    out = dict(members)
    for name, data in members.items():
        if not re.match(r"word/header\d+\.xml$", name):
            continue
        root = etree.fromstring(data)
        texts = root.xpath(".//w:t", namespaces=NS)
        before = "".join(t.text or "" for t in texts)
        # Only body headers contain the old total 57 in the currently rendered file.
        for t in texts:
            if t.text:
                t.text = t.text.replace("共 57 页", f"共 {body_total} 页").replace("共57页", f"共{body_total}页")
        after = "".join(t.text or "" for t in texts)
        if after != before:
            out[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
            changed.append({"header": name, "before": before, "after": after})
    return out, changed


def main() -> int:
    if len(sys.argv) != 5:
        print("usage: fix_chaozhou_final_header_and_toc.py <src.docx> <dst.docx> <work-dir> <report.json>")
        return 2
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    work = Path(sys.argv[3])
    report_path = Path(sys.argv[4])
    work.mkdir(parents=True, exist_ok=True)

    heading_raw = read_heading_pages_with_word(src, work / "heading_pages_word.json")
    heading_items = clean_heading_items(heading_raw)
    body_total = max(int(i["DisplayPage"]) for i in heading_items if int(i["DisplayPage"]) > 0)
    before = package_counts(src)

    with ZipFile(src) as z:
        members = {item.filename: z.read(item.filename) for item in z.infolist()}
    doc_xml, toc_report = fix_document_xml(members["word/document.xml"], heading_items)
    members["word/document.xml"] = doc_xml
    members, header_changes = fix_headers(members, body_total)
    rewrite_members(src, dst, members)
    after = package_counts(dst)
    report = {
        "src": str(src),
        "dst": str(dst),
        "body_total": body_total,
        "heading_raw_count": len(heading_raw),
        "heading_used_count": len(heading_items),
        "toc": toc_report,
        "header_changes": header_changes,
        "before_counts": before,
        "after_counts": after,
        "counts_preserved": before == after,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report_path)
    print(f"body_total={body_total}, headings={len(heading_items)}, headers_changed={len(header_changes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

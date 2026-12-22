from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from lxml import etree

BASE = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29")
SOURCE = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_安全终稿_目录题注引用完成版.docx"
OUTPUT = BASE / r"output\chaozhou_final_safe_revision\潮州智联大厦空调工程设计_安全终稿_目录题注引用页码完成版.docx"
REPORT = BASE / r"output\chaozhou_final_safe_revision\dynamic_header_page_report.json"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{" + W_NS + "}"
NS = {"w": W_NS}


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


def text_run(text: str, east_asia: str = "宋体", ascii_font: str = "Times New Roman", size: str = "18") -> etree._Element:
    run = etree.Element(W + "r")
    rfonts(run, east_asia, ascii_font, size)
    t = etree.SubElement(run, W + "t")
    t.text = text
    return run


def simple_field(instr: str, placeholder: str) -> etree._Element:
    fld = etree.Element(W + "fldSimple")
    fld.set(W + "instr", instr)
    run = etree.SubElement(fld, W + "r")
    rfonts(run, "Times New Roman", "Times New Roman", "18")
    t = etree.SubElement(run, W + "t")
    t.text = placeholder
    return fld


def make_header_xml() -> bytes:
    hdr = etree.Element(W + "hdr", nsmap={"w": W_NS})

    p1 = etree.SubElement(hdr, W + "p")
    ppr1 = etree.SubElement(p1, W + "pPr")
    jc1 = etree.SubElement(ppr1, W + "jc")
    jc1.set(W + "val", "center")
    spacing1 = etree.SubElement(ppr1, W + "spacing")
    spacing1.set(W + "line", "240")
    spacing1.set(W + "lineRule", "auto")
    p1.append(text_run("桂林电子科技大学毕业设计（论文）报告用纸", "宋体", "Times New Roman", "18"))

    p2 = etree.SubElement(hdr, W + "p")
    ppr2 = etree.SubElement(p2, W + "pPr")
    jc2 = etree.SubElement(ppr2, W + "jc")
    jc2.set(W + "val", "right")
    spacing2 = etree.SubElement(ppr2, W + "spacing")
    spacing2.set(W + "line", "240")
    spacing2.set(W + "lineRule", "auto")
    p2.append(text_run("第 ", "宋体", "Times New Roman", "18"))
    p2.append(simple_field(" PAGE ", "1"))
    p2.append(text_run(" 页 共 ", "宋体", "Times New Roman", "18"))
    p2.append(simple_field(" NUMPAGES ", "1"))
    p2.append(text_run(" 页", "宋体", "Times New Roman", "18"))

    return etree.tostring(hdr, xml_declaration=True, encoding="UTF-8", standalone="yes")


def inspect_headers(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        header_files = sorted(n for n in z.namelist() if re.match(r"word/header\d+\.xml$", n))
        data = []
        for fn in header_files:
            root = etree.fromstring(z.read(fn))
            txt = "".join(t.text or "" for t in root.xpath(".//w:t", namespaces=NS))
            instr = " | ".join(t.get(W + "instr", "") for t in root.xpath(".//w:fldSimple", namespaces=NS))
            data.append({"file": fn, "text": txt, "fields": instr})
    return {"header_count": len(data), "headers": data}


def main() -> None:
    shutil.copy2(SOURCE, OUTPUT)
    before = counts(OUTPUT)
    with zipfile.ZipFile(OUTPUT) as z:
        header_files = sorted(n for n in z.namelist() if re.match(r"word/header\d+\.xml$", n))
    header_xml = make_header_xml()
    rewrite_members(OUTPUT, {fn: header_xml for fn in header_files})
    after = counts(OUTPUT)
    report = {
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "headers_rebuilt": header_files,
        "package_before": before,
        "package_after": after,
        "package_counts_preserved": before == after,
        "header_inspection": inspect_headers(OUTPUT),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

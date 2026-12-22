from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zipfile import ZipFile

from lxml import etree


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}


BAD_TEXT_PATTERNS = [
    "错误!未找到引用源",
    "错误！未找到引用源",
    "{21}",
    "[22]",
    "[27]",
    "[28]",
    "[29]",
    "[30]",
    "测送",
    "二期建筑建筑",
]

BAD_VISIBLE_FONTS = {
    "Arial",
    "Calibri",
    "等线",
    "等线 Light",
    "Aptos",
    "Aptos Display",
    "Cambria",
}


def expand_citation_group(group: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"[,，、]", group):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,2})\s*[-－]\s*(\d{1,2})", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b:
                nums.extend(range(a, b + 1))
            else:
                nums.extend(range(b, a + 1))
            continue
        if re.fullmatch(r"\d{1,2}", part):
            nums.append(int(part))
    return nums


def extract_citation_numbers(text: str) -> list[int]:
    nums: set[int] = set()
    for group in re.findall(r"\[([0-9,\-－，、\s]+)\]", text):
        nums.update(expand_citation_group(group))
    return sorted(nums)


def text_of(node: etree._Element) -> str:
    return "".join(node.xpath(".//w:t/text()", namespaces=NS))


def direct_text_of_run(run: etree._Element) -> str:
    return "".join(run.xpath("./w:t/text()", namespaces=NS))


def audit_docx_package(docx: Path) -> dict:
    with ZipFile(docx) as zf:
        names = zf.namelist()
        doc_xml = zf.read("word/document.xml")
    root = etree.fromstring(doc_xml)
    body_text = text_of(root)

    ref_start = body_text.rfind("参考文献")
    ref_section = body_text[ref_start:] if ref_start >= 0 else ""
    ref_nums = sorted({int(x) for x in re.findall(r"\[(\d{1,2})\]", ref_section)})
    before_refs = body_text[:ref_start] if ref_start >= 0 else body_text
    cited_nums = extract_citation_numbers(before_refs)

    bad_superscripts = []
    bad_positions = []
    visible_bad_fonts = []

    for p_idx, p in enumerate(root.xpath(".//w:p", namespaces=NS)):
        p_text = text_of(p)
        stripped_p_text = p_text.strip()
        is_ref_entry = bool(re.match(r"^\s*\[\d+\]", p_text))
        is_caption = bool(re.match(r"^(图|表)\d+(?:-\d+)?", stripped_p_text))
        for run in p.xpath("./w:r", namespaces=NS):
            run_text = direct_text_of_run(run)
            if not run_text:
                continue
            rpr = run.find("w:rPr", NS)
            vanish = rpr.find("w:vanish", NS) is not None if rpr is not None else False
            if not vanish:
                rfonts = rpr.find("w:rFonts", NS) if rpr is not None else None
                if rfonts is not None:
                    attrs = {k.rsplit("}", 1)[-1]: v for k, v in rfonts.attrib.items()}
                    hit_fonts = sorted(set(attrs.values()) & BAD_VISIBLE_FONTS)
                    if hit_fonts:
                        visible_bad_fonts.append({"p_idx": p_idx, "text": run_text[:80], "fonts": hit_fonts, "paragraph": p_text[:160]})

            for m in re.finditer(r"\[(\d{1,2}(?:[-,]\d{1,2})*)\]", run_text):
                if is_ref_entry:
                    continue
                vert = rpr.find("w:vertAlign", NS) if rpr is not None else None
                is_super = vert is not None and vert.get(f"{{{NS['w']}}}val") == "superscript"
                if not is_super:
                    bad_superscripts.append({"p_idx": p_idx, "citation": m.group(0), "paragraph": p_text[:180]})
                before = p_text[: p_text.find(m.group(0))]
                if (not is_caption) and re.search(r"(文献|手册|规范|标准|查表|按表|由表|参见)$", before[-12:]):
                    bad_positions.append({"p_idx": p_idx, "citation": m.group(0), "paragraph": p_text[:180]})

    return {
        "docx": str(docx),
        "counts": {
            "media": sum(1 for n in names if n.startswith("word/media/")),
            "embeddings": sum(1 for n in names if n.startswith("word/embeddings/")),
            "objects": doc_xml.count(b"<w:object"),
            "drawings": doc_xml.count(b"<w:drawing"),
            "tables_xml": len(root.xpath(".//w:tbl", namespaces=NS)),
            "omml": doc_xml.count(b"<m:oMath"),
            "error_refs": body_text.count("错误!未找到引用源") + body_text.count("错误！未找到引用源"),
        },
        "bad_text_hits": [pat for pat in BAD_TEXT_PATTERNS if pat in body_text],
        "cited_numbers": cited_nums,
        "reference_numbers": ref_nums,
        "missing_refs": [n for n in cited_nums if n not in ref_nums],
        "uncited_refs": [n for n in ref_nums if n not in cited_nums],
        "bad_superscript_count": len(bad_superscripts),
        "bad_superscript_sample": bad_superscripts[:20],
        "bad_position_count": len(bad_positions),
        "bad_position_sample": bad_positions[:20],
        "visible_bad_font_count": len(visible_bad_fonts),
        "visible_bad_font_sample": visible_bad_fonts[:20],
    }


def export_pdf_readonly(docx: Path, pdf: Path, workdir: Path) -> dict:
    ps = workdir / "_export_word_pdf_readonly.ps1"
    log = workdir / "_export_word_pdf_readonly.log"
    ps.write_text(
        "\n".join(
            [
                "$ErrorActionPreference='Stop'",
                f"$docx={json.dumps(str(docx), ensure_ascii=False)}",
                f"$pdf={json.dumps(str(pdf), ensure_ascii=False)}",
                "$word=New-Object -ComObject Word.Application",
                "$word.Visible=$false",
                "$word.DisplayAlerts=0",
                "$doc=$null",
                "try {",
                "  $doc=$word.Documents.Open($docx,$false,$true)",
                "  $doc.ExportAsFixedFormat($pdf,17)",
                "  $stats=[ordered]@{",
                "    pages=$doc.ComputeStatistics(2);",
                "    paragraphs=$doc.Paragraphs.Count;",
                "    tables=$doc.Tables.Count;",
                "    sections=$doc.Sections.Count;",
                "    inline_shapes=$doc.InlineShapes.Count;",
                "    shapes=$doc.Shapes.Count;",
                "    fields=$doc.Fields.Count",
                "  }",
                "  $stats | ConvertTo-Json -Compress | Set-Content -LiteralPath " + json.dumps(str(log), ensure_ascii=False) + " -Encoding UTF8",
                "} finally {",
                "  if ($doc -ne $null) { $doc.Close($false) }",
                "  $word.Quit()",
                "}",
            ]
        ),
        encoding="utf-8-sig",
    )
    if pdf.exists():
        pdf.unlink()
    cp = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)],
        cwd=str(workdir),
        text=True,
        capture_output=True,
        timeout=180,
    )
    result = {"returncode": cp.returncode, "stdout": cp.stdout, "stderr": cp.stderr, "pdf": str(pdf)}
    if log.exists():
        result["word_stats_readonly"] = json.loads(log.read_text(encoding="utf-8-sig"))
    result["pdf_exists"] = pdf.exists()
    result["pdf_size"] = pdf.stat().st_size if pdf.exists() else 0
    return result


def inspect_pdf(pdf: Path, png_dir: Path, render_pages: list[int]) -> dict:
    import fitz

    doc = fitz.open(str(pdf))
    items = []
    blank_like_pages = []
    page_marks = []
    heading_pages: dict[str, int] = {}
    heading_re = re.compile(r"^(\d+(?:\.\d+){0,3}[^.\s][^\n]{0,80}|引言|结论|参考文献)$")
    for i, page in enumerate(doc):
        text = page.get_text("text")
        stripped = re.sub(r"\s+", " ", text).strip()
        if len(stripped) < 35:
            blank_like_pages.append(i + 1)
        marks = re.findall(r"第\s*([IVXLC]+|\d+)\s*页\s*共\s*([IVXLC]+|\d+)\s*页", text)
        if marks:
            page_marks.append({"pdf_page": i + 1, "marks": marks})
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        for line in lines:
            clean = re.sub(r"\s+", "", line)
            if clean in {"引言", "结论", "参考文献"} or re.match(r"^\d+(\.\d+){0,3}[\u4e00-\u9fffA-Za-z]", clean):
                # Filter obvious header/footer and table/figure captions.
                if clean.startswith(("图", "表", "第")) or "桂林电子科技大学" in clean:
                    continue
                heading_pages.setdefault(clean, i + 1)
        flags = []
        for token in ["图2-1", "图4-1", "表4-5", "式6-5", "参考文献", "摘要", "目    录", "引言"]:
            if token in text:
                flags.append(token)
        if flags or i + 1 in render_pages:
            items.append({"pdf_page": i + 1, "flags": flags, "marks": marks, "text_head": stripped[:1000]})

    png_dir.mkdir(parents=True, exist_ok=True)
    pngs = []
    for page_no in render_pages:
        if page_no < 1 or page_no > len(doc):
            continue
        page = doc[page_no - 1]
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        out = png_dir / f"page-{page_no:04d}.png"
        pix.save(str(out))
        pngs.append(str(out))
    return {
        "pdf": str(pdf),
        "pdf_pages": len(doc),
        "blank_like_pages": blank_like_pages,
        "page_marks": page_marks,
        "heading_pages": heading_pages,
        "items": items,
        "pngs": pngs,
    }


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: render_and_audit_chaozhou_docx.py <docx> <out-dir>")
        return 2
    docx = Path(sys.argv[1]).resolve()
    out_dir = Path(sys.argv[2]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = out_dir / "rendered.pdf"
    audit = audit_docx_package(docx)
    export = export_pdf_readonly(docx, pdf, out_dir)
    render_pages = [1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 16, 22, 23, 28, 30, 45, 51, 62, 63]
    if export.get("pdf_exists"):
        pdf_info = inspect_pdf(pdf, out_dir / "pages_png", render_pages)
    else:
        pdf_info = {}
    report = {
        "docx": str(docx),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "audit": audit,
        "export": export,
        "pdf_info": pdf_info,
    }
    report_path = out_dir / "render_audit.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

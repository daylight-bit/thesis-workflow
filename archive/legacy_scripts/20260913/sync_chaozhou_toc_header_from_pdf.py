from __future__ import annotations

import json
import os
import re
import shutil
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


def norm(text: str) -> str:
    text = text.replace("（", "(").replace("）", ")")
    return re.sub(r"\s+", "", text)


def package_counts(path: Path) -> dict[str, int]:
    with ZipFile(path) as zf:
        names = zf.namelist()
        doc_xml = zf.read("word/document.xml")
    root = etree.fromstring(doc_xml)
    whole_text = "".join(root.xpath(".//w:t/text()", namespaces=NS))
    return {
        "media": sum(1 for n in names if n.startswith("word/media/")),
        "embeddings": sum(1 for n in names if n.startswith("word/embeddings/")),
        "objects": doc_xml.count(b"<w:object"),
        "drawings": doc_xml.count(b"<w:drawing"),
        "tables_xml": len(root.xpath(".//w:tbl", namespaces=NS)),
        "omml": doc_xml.count(b"<m:oMath"),
        "error_refs": whole_text.count("错误!未找到引用源") + whole_text.count("错误！未找到引用源"),
    }


def rewrite_members(src: Path, dst: Path, replacements: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=str(dst.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink(missing_ok=True)
    with ZipFile(src, "r") as zin, ZipFile(tmp, "w", compression=ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, replacements.get(item.filename, zin.read(item.filename)))
    shutil.move(str(tmp), str(dst))


def pdf_pages_text(pdf: Path) -> list[str]:
    import fitz

    doc = fitz.open(str(pdf))
    return [page.get_text("text") for page in doc]


def locate_heading_pages(pdf: Path, headings: list[str], body_start_pdf_page: int = 7) -> dict[str, int | None]:
    pages = pdf_pages_text(pdf)
    normalized_pages = [norm(t) for t in pages]
    normalized_lines = [[norm(line) for line in page.splitlines() if norm(line)] for page in pages]
    result: dict[str, int | None] = {}
    for heading in headings:
        target = norm(heading)
        found = None
        for pdf_page in range(body_start_pdf_page, len(pages) + 1):
            lines = normalized_lines[pdf_page - 1]
            if heading in {"引言", "结论", "参考文献"}:
                matched = any(line == target for line in lines)
            else:
                matched = any(line == target or line.startswith(target) for line in lines)
                if not matched:
                    matched = target in normalized_pages[pdf_page - 1]
            if matched:
                found = pdf_page - (body_start_pdf_page - 1)
                break
        result[heading] = found
    return result


def split_toc_entry(text: str) -> tuple[str, int] | None:
    m = re.match(r"^(.*?)(\d+)$", text.strip())
    if not m:
        return None
    title = m.group(1).strip()
    if not title or title in {"目    录", "目录"}:
        return None
    return title, int(m.group(2))


def make_run_from_template(text: str, template: etree._Element | None) -> etree._Element:
    if template is not None:
        run = etree.fromstring(etree.tostring(template))
        for child in list(run):
            if child.tag != qn("rPr"):
                run.remove(child)
    else:
        run = etree.Element(qn("r"))
    t = etree.SubElement(run, qn("t"))
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return run


def rebuild_toc_entry(p: etree._Element, title: str, page: int) -> None:
    first_text_run = None
    for run in p.xpath("./w:r", namespaces=NS):
        if text_of(run):
            first_text_run = run
            break
    for child in list(p):
        if child.tag != qn("pPr"):
            p.remove(child)
    p.append(make_run_from_template(title, first_text_run))
    tab_run = etree.Element(qn("r"))
    tab_run.append(etree.Element(qn("tab")))
    p.append(tab_run)
    p.append(make_run_from_template(str(page), first_text_run))


def sync_document_xml(doc_xml: bytes, page_map: dict[str, int | None]) -> tuple[bytes, dict]:
    root = etree.fromstring(doc_xml)
    body = root.find(".//w:body", NS)
    if body is None:
        raise RuntimeError("body not found")
    paras = body.xpath("./w:p", namespaces=NS)
    in_toc = False
    changes = []
    unresolved = []
    for p in paras:
        txt = text_of(p)
        if txt in {"目    录", "目录"}:
            in_toc = True
            continue
        if in_toc and txt == "引言":
            break
        if not in_toc or not txt:
            continue
        entry = split_toc_entry(txt)
        if entry is None:
            continue
        title, old_page = entry
        new_page = page_map.get(title)
        if new_page is None:
            unresolved.append({"title": title, "old_page": old_page})
            continue
        if new_page != old_page:
            rebuild_toc_entry(p, title, new_page)
            changes.append({"title": title, "old_page": old_page, "new_page": new_page})
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes"), {
        "toc_page_changes": changes,
        "toc_unresolved": unresolved,
    }


def sync_headers(members: dict[str, bytes], body_total: int) -> tuple[dict[str, bytes], list[dict]]:
    out = dict(members)
    changes = []
    for name, data in members.items():
        if not re.match(r"word/header\d+\.xml$", name):
            continue
        root = etree.fromstring(data)
        before = "".join(root.xpath(".//w:t/text()", namespaces=NS))
        text_nodes = root.xpath(".//w:t", namespaces=NS)
        for idx, t in enumerate(text_nodes):
            if not t.text:
                continue
            t.text = t.text.replace("共 57 页", f"共 {body_total} 页").replace("共57页", f"共{body_total}页")
            if t.text.strip() == "57":
                prev_text = "".join((node.text or "") for node in text_nodes[max(0, idx - 2):idx])
                next_text = "".join((node.text or "") for node in text_nodes[idx + 1:idx + 3])
                if "共" in prev_text and "页" in next_text:
                    t.text = str(body_total)
        after = "".join(root.xpath(".//w:t/text()", namespaces=NS))
        if after != before:
            out[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
            changes.append({"header": name, "before": before, "after": after})
    return out, changes


def extract_toc_titles(doc_xml: bytes) -> list[tuple[str, int]]:
    root = etree.fromstring(doc_xml)
    body = root.find(".//w:body", NS)
    if body is None:
        return []
    titles = []
    in_toc = False
    for p in body.xpath("./w:p", namespaces=NS):
        txt = text_of(p)
        if txt in {"目    录", "目录"}:
            in_toc = True
            continue
        if in_toc and txt == "引言":
            break
        if in_toc:
            entry = split_toc_entry(txt)
            if entry is not None:
                titles.append(entry)
    return titles


def main() -> int:
    if len(sys.argv) != 6:
        print("usage: sync_chaozhou_toc_header_from_pdf.py <src.docx> <pdf> <dst.docx> <body-total> <report.json>")
        return 2
    src = Path(sys.argv[1])
    pdf = Path(sys.argv[2])
    dst = Path(sys.argv[3])
    body_total = int(sys.argv[4])
    report_path = Path(sys.argv[5])

    before = package_counts(src)
    with ZipFile(src) as zf:
        members = {item.filename: zf.read(item.filename) for item in zf.infolist()}
    toc_titles = extract_toc_titles(members["word/document.xml"])
    page_map = locate_heading_pages(pdf, [title for title, _ in toc_titles])
    members["word/document.xml"], toc_report = sync_document_xml(members["word/document.xml"], page_map)
    members, header_changes = sync_headers(members, body_total)
    rewrite_members(src, dst, members)
    after = package_counts(dst)

    report = {
        "src": str(src),
        "pdf": str(pdf),
        "dst": str(dst),
        "body_total": body_total,
        "toc_title_count": len(toc_titles),
        "page_map": page_map,
        "toc": toc_report,
        "header_changes": header_changes,
        "before_counts": before,
        "after_counts": after,
        "counts_preserved": before == after,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report_path)
    print(f"toc_changes={len(toc_report['toc_page_changes'])}, unresolved={len(toc_report['toc_unresolved'])}, headers={len(header_changes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

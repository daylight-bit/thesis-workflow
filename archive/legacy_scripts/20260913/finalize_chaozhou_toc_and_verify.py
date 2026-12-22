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
DOCX = BASE / r"output\chaozhou_preserve_layout_revision\潮州智联大厦空调工程设计_按原稿版式修订完成.docx"
REPORT = BASE / r"output\chaozhou_preserve_layout_revision\final_word_only_verification.json"
PAGE_MAP = BASE / r"output\chaozhou_preserve_layout_revision\heading_page_map.json"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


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


def rewrite_members(path: Path, replacements: dict[str, bytes]) -> None:
    fd, temp_name = tempfile.mkstemp(suffix=".docx", dir=str(path.parent))
    os.close(fd)
    tmp = Path(temp_name)
    tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, replacements.get(item.filename, src.read(item.filename)))
    tmp.replace(path)


def load_root(path: Path) -> etree._Element:
    with zipfile.ZipFile(path) as zf:
        return etree.fromstring(zf.read("word/document.xml"))


def save_root(path: Path, root: etree._Element) -> None:
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")
    rewrite_members(path, {"word/document.xml": data})


def get_page_map_via_word(path: Path) -> list[dict]:
    import win32com.client

    xml_headings = collect_outline_headings(path)
    wanted = [row["text"] for row in xml_headings]
    wanted_set = set(wanted)
    outline_by_text = {row["text"]: row["outline"] for row in xml_headings}

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    rows: list[dict] = []
    doc = None
    try:
        doc = word.Documents.Open(str(path), False, False)
        for para in doc.Paragraphs:
            text = para.Range.Text.replace("\r", "").replace("\x07", "").strip()
            if not text or text not in wanted_set:
                continue
            page = int(para.Range.Information(3))  # wdActiveEndPageNumber
            rows.append({"text": text, "page": page, "outline": outline_by_text.get(text, level_of(text))})
        doc.Save()
        doc.Close(False)
    finally:
        if doc is not None:
            try:
                doc.Close(False)
            except Exception:
                pass
        word.Quit()
    # 去掉误识别的封面日期等，仅保留正文从“引言”开始后的标题。
    filtered: list[dict] = []
    started = False
    seen = set()
    for row in rows:
        if row["text"] == "引言":
            started = True
        if not started:
            continue
        key = row["text"]
        if key in seen:
            continue
        seen.add(key)
        filtered.append(row)
    PAGE_MAP.write_text(json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8")
    return filtered


def collect_outline_headings(path: Path) -> list[dict]:
    root = load_root(path)
    rows: list[dict] = []
    started = False
    seen = set()
    for p in root.xpath(".//w:body/w:p", namespaces=NS):
        text = text_of(p)
        if text == "引言":
            started = True
        if not started:
            continue
        if not text or text in {"目    录", "目录"}:
            continue
        ol = p.find("./w:pPr/w:outlineLvl", namespaces=NS)
        if ol is None:
            continue
        val = ol.get(W + "val")
        if val not in {"0", "1", "2"}:
            continue
        if len(text) > 70 or text.endswith(("。", "；", ";", "：", ":")):
            continue
        if text in seen:
            continue
        seen.add(text)
        rows.append({"text": text, "outline": int(val) + 1})
    return rows


def level_of(text: str) -> int:
    if text in {"引言", "结论", "参考文献"}:
        return 1
    if re.match(r"^\d+\.\d+\.\d+", text):
        return 3
    if re.match(r"^\d+\.\d+", text):
        return 2
    return 1


def clone_para_with_text(template: etree._Element, text: str) -> etree._Element:
    p = deepcopy(template)
    for child in list(p):
        if child.tag != W + "pPr":
            p.remove(child)
    r = etree.Element(W + "r")
    rpr = template.find(".//w:rPr", namespaces=NS)
    if rpr is not None:
        r.append(deepcopy(rpr))
    t = etree.SubElement(r, W + "t")
    t.text = text
    p.append(r)
    return p


def insert_static_toc(path: Path, headings: list[dict]) -> dict:
    root = load_root(path)
    body = root.find(".//w:body", namespaces=NS)
    if body is None:
        raise RuntimeError("缺少 w:body")
    children = list(body)
    direct_paras = [child for child in children if child.tag == W + "p"]
    intro_para = next((p for p in direct_paras if text_of(p) == "引言"), None)
    if intro_para is None:
        raise RuntimeError("未找到引言段落")
    intro_index = list(body).index(intro_para)
    # 删除 Abstract 与引言之间原本空白段，避免目录前有十几行空白。
    start_index = intro_index
    while start_index > 0 and body[start_index - 1].tag == W + "p" and not text_of(body[start_index - 1]):
        start_index -= 1
    for child in list(body)[start_index:intro_index]:
        body.remove(child)
    intro_index = list(body).index(intro_para)

    title_template = deepcopy(intro_para)
    entry_template = deepcopy(intro_para)
    toc_nodes = [clone_para_with_text(title_template, "目    录")]
    for row in headings:
        level = int(row.get("outline") or level_of(row["text"]))
        indent = "    " if level == 2 else ("        " if level == 3 else "")
        dots = " " + "." * max(8, 46 - len(row["text"])) + " "
        toc_nodes.append(clone_para_with_text(entry_template, f"{indent}{row['text']}{dots}{row['page']}"))
    for offset, node in enumerate(toc_nodes):
        body.insert(intro_index + offset, node)
    save_root(path, root)
    return {"toc_entries": len(toc_nodes) - 1, "inserted_before": "引言"}


def fix_remaining_superscript(path: Path) -> int:
    root = load_root(path)
    changed = 0
    for p in root.xpath(".//w:p", namespaces=NS):
        text = text_of(p)
        if "[6]" not in text:
            continue
        runs = p.xpath("./w:r", namespaces=NS)
        non_empty = [(idx, text_of(run)) for idx, run in enumerate(runs) if text_of(run)]
        for i in range(len(non_empty) - 2):
            left_idx, left = non_empty[i]
            num_idx, num = non_empty[i + 1]
            right_idx, right = non_empty[i + 2]
            if left == "[" and num == "6" and right == "]":
                for idx in (left_idx, num_idx, right_idx):
                    rpr = runs[idx].find(W + "rPr")
                    if rpr is None:
                        rpr = etree.Element(W + "rPr")
                        runs[idx].insert(0, rpr)
                    for child in list(rpr):
                        if child.tag == W + "vertAlign":
                            rpr.remove(child)
                    va = etree.Element(W + "vertAlign")
                    va.set(W + "val", "superscript")
                    rpr.append(va)
                changed += 1
    if changed:
        save_root(path, root)
    return changed


def verify(path: Path) -> dict:
    root = load_root(path)
    old_refs = []
    cited = set()
    refs = set()
    bad_sup = []
    in_refs = False
    for index, p in enumerate(root.xpath(".//w:p", namespaces=NS)):
        text = text_of(p).replace("，", ",")
        if re.search(r"\[(22|27|28|29|30)\]", text):
            old_refs.append({"index": index, "text": text[:160]})
        if text == "参考文献":
            in_refs = True
            continue
        for marker in re.finditer(r"\[(\d+(?:[-,]\d+)*)\]", text):
            raw = marker.group(1)
            if in_refs:
                if raw.isdigit():
                    refs.add(int(raw))
                continue
            for part in raw.split(","):
                if "-" in part:
                    a, b = part.split("-", 1)
                    if a.isdigit() and b.isdigit():
                        cited.update(range(int(a), int(b) + 1))
                elif part.isdigit():
                    cited.add(int(part))
            sup = "".join(
                t.text or ""
                for t in p.xpath(".//w:r[w:rPr/w:vertAlign[@w:val='superscript']]//w:t", namespaces=NS)
            ).replace("，", ",")
            if marker.group(0) not in sup:
                bad_sup.append({"index": index, "marker": marker.group(0), "text": text[:160]})
    toc_present = any(text_of(p) == "目    录" for p in root.xpath(".//w:body/w:p", namespaces=NS))
    return {
        "path": str(path),
        "package_counts": package_counts(path),
        "old_reference_markers": old_refs,
        "old_reference_marker_count": len(old_refs),
        "cited_numbers": sorted(cited),
        "reference_numbers": sorted(refs),
        "missing_reference_numbers": sorted(cited - refs),
        "uncited_reference_numbers": sorted(refs - cited),
        "bad_superscript_count": len(bad_sup),
        "bad_superscript_sample": bad_sup[:20],
        "toc_present": toc_present,
    }


def main() -> None:
    before = package_counts(DOCX)
    headings = get_page_map_via_word(DOCX)
    sup_fixed = fix_remaining_superscript(DOCX)
    toc_result = insert_static_toc(DOCX, headings)
    after = package_counts(DOCX)
    result = {
        "word_only": True,
        "pdf_generated": False,
        "before_counts": before,
        "after_counts": after,
        "core_object_counts_preserved": {
            key: before[key] == after[key]
            for key in ["tables_xml", "media", "embeddings", "objects", "drawings", "omml", "error_refs"]
        },
        "superscript_fixed": sup_fixed,
        "toc_result": toc_result,
        "verify": verify(DOCX),
    }
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

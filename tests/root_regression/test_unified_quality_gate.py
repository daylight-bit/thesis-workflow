from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.core.unified_quality_gate import validate_final_docx


def _make_doc(path: Path, *, bad_reference: bool = False, bad_toc: bool = False) -> None:
    doc = Document()
    doc.add_paragraph("测试论文")
    doc.add_paragraph("目录")
    for index, title in enumerate(("一、绪论", "（一）研究背景与意义")):
        p = doc.add_paragraph()
        p.add_run(title)
        p.add_run("\t1")
        p._p.get_or_add_pPr().append(OxmlElement("w:tabs"))
        tabs = p._p.pPr.find(qn("w:tabs"))
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "right")
        tab.set(qn("w:pos"), "9000" if not bad_toc else ("8000" if index == 0 else "8100"))
        tab.set(qn("w:leader"), "dot")
        tabs.append(tab)
    doc.add_paragraph("摘要")
    doc.add_paragraph("这是一个足够长的正文段落，用于确保正文碎片检查不会把正常段落误判为短段。该段落包含研究对象、分析内容和结论说明。")
    doc.add_paragraph("参考文献")
    p = doc.add_paragraph("[1] 测试文献. 2024.")
    if bad_reference:
        for run in p.runs:
            run.font.superscript = True
    doc.save(path)


def _meta():
    return {"thesis_title": "测试论文"}


def test_reference_superscript_is_hard_failure(tmp_path):
    path = tmp_path / "paper.docx"
    _make_doc(path, bad_reference=True)
    report = validate_final_docx(path, metadata=_meta(), quality_profile="demo")
    assert not report["passed"]
    assert any("上标" in item for item in report["failures"])


def test_toc_tab_position_is_hard_failure(tmp_path):
    path = tmp_path / "paper.docx"
    _make_doc(path, bad_toc=True)
    report = validate_final_docx(path, metadata=_meta(), quality_profile="demo")
    assert not report["passed"]
    assert any("制表位" in item for item in report["failures"])


def test_normal_doc_passes_structural_gate(tmp_path):
    path = tmp_path / "paper.docx"
    _make_doc(path)
    report = validate_final_docx(path, metadata=_meta(), quality_profile="demo")
    assert report["passed"], report

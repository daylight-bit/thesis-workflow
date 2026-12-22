from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from src.core.citation_alignment import build_citation_alignment_report


def _create_citation_docx(path: Path, *, superscript: bool = True, include_reference: bool = True) -> None:
    doc = Document()
    paragraph = doc.add_paragraph("县域政务服务研究通常关注协同治理机制")
    run = paragraph.add_run("[1]")
    run.font.superscript = superscript
    paragraph.add_run("。")
    doc.add_paragraph("参考文献", style="Heading 1")
    if include_reference:
        doc.add_paragraph("[1] 张三. 县域政务服务协同治理研究[J]. 行政论坛, 2024(01): 10-15.")
    doc.save(str(path))


def test_citation_alignment_report_passes_for_ordered_superscript_citation() -> None:
    with TemporaryDirectory(prefix="citation_alignment_pass_") as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        _create_citation_docx(docx_path)

        report = build_citation_alignment_report(docx_path, required_numbers=[1])

        assert report["available"] is True
        assert report["passed"] is True
        assert report["citation_first_appearance_order"] == [1]
        assert report["reference_numbers"] == [1]
        assert report["bad_superscript_numbers"] == []
        assert report["structural_failures"] == []


def test_citation_alignment_report_fails_for_non_superscript_or_missing_reference() -> None:
    with TemporaryDirectory(prefix="citation_alignment_fail_") as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        _create_citation_docx(docx_path, superscript=False, include_reference=False)

        report = build_citation_alignment_report(docx_path, required_numbers=[1])

        assert report["passed"] is False
        assert "citation_not_superscript" in report["structural_failures"]
        assert "missing_reference_entries" in report["structural_failures"]


if __name__ == "__main__":
    test_citation_alignment_report_passes_for_ordered_superscript_citation()
    test_citation_alignment_report_fails_for_non_superscript_or_missing_reference()
    print("test_citation_alignment: PASS")


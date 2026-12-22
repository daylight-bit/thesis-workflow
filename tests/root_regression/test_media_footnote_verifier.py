"""图表位置、编号和正文引用的最小回归样本。"""

from __future__ import annotations

from base64 import b64decode
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.media_footnote_verifier import inspect_media_and_footnotes


PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScL0GQAAAABJRU5ErkJggg=="
)


def _write_image(path: Path) -> Path:
    path.write_bytes(PNG)
    return path


def _add_caption(document: Document, text: str) -> None:
    paragraph = document.add_paragraph(text)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _add_figure(document: Document, image: Path, number: str) -> None:
    document.add_paragraph(f"系统设计如图{number}所示。")
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(image), width=Inches(0.2))
    _add_caption(document, f"图{number}  系统功能结构图")


def _add_table(document: Document, number: str) -> None:
    document.add_paragraph(f"字段结构见表{number}。")
    _add_caption(document, f"表{number}  用户资料表")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "字段"
    table.cell(0, 1).text = "说明"
    table.cell(1, 0).text = "id"
    table.cell(1, 1).text = "主键"


def test_valid_media_sequence_and_cross_references_pass(tmp_path: Path) -> None:
    image = _write_image(tmp_path / "figure.png")
    document = Document()
    _add_figure(document, image, "1")
    _add_figure(document, image, "2")
    _add_table(document, "1")
    _add_table(document, "2")
    path = tmp_path / "valid.docx"
    document.save(path)

    report = inspect_media_and_footnotes(path, require_caption_cross_references=True)
    assert report["failures"] == []
    assert report["figure_count"] == 2
    assert report["table_caption_count"] == 2


def test_duplicate_figure_number_is_blocked(tmp_path: Path) -> None:
    image = _write_image(tmp_path / "figure.png")
    document = Document()
    _add_figure(document, image, "1")
    _add_figure(document, image, "1")
    path = tmp_path / "duplicate_figure.docx"
    document.save(path)

    report = inspect_media_and_footnotes(path)
    assert any("图编号重复" in item for item in report["failures"])


def test_skipped_table_number_is_blocked(tmp_path: Path) -> None:
    document = Document()
    _add_table(document, "1")
    _add_table(document, "3")
    path = tmp_path / "skipped_table.docx"
    document.save(path)

    report = inspect_media_and_footnotes(path)
    assert any("表编号不连续" in item for item in report["failures"])


def test_caption_position_is_enforced(tmp_path: Path) -> None:
    image = _write_image(tmp_path / "figure.png")
    document = Document()
    _add_caption(document, "图1  错误位置的图题")
    paragraph = document.add_paragraph()
    paragraph.add_run().add_picture(str(image), width=Inches(0.2))
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "数据"
    _add_caption(document, "表1  错误位置的表题")
    path = tmp_path / "wrong_position.docx"
    document.save(path)

    report = inspect_media_and_footnotes(path)
    assert any("图1题未紧接在对应图片下方" in item for item in report["failures"])
    assert any("表1题未紧接在对应表格上方" in item for item in report["failures"])


def test_computer_science_media_without_prior_reference_is_blocked(tmp_path: Path) -> None:
    image = _write_image(tmp_path / "figure.png")
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run().add_picture(str(image), width=Inches(0.2))
    _add_caption(document, "图1  系统功能结构图")
    _add_caption(document, "表1  用户资料表")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "数据"
    path = tmp_path / "missing_reference.docx"
    document.save(path)

    report = inspect_media_and_footnotes(path, require_caption_cross_references=True)
    assert any("正文未在图1前明确引用该图" in item for item in report["failures"])
    assert any("正文未在表1前明确引用该表" in item for item in report["failures"])


def test_leading_cover_decorations_do_not_require_figure_captions(tmp_path: Path) -> None:
    image = _write_image(tmp_path / "cover_decoration.png")
    document = Document()
    for _ in range(2):
        paragraph = document.add_paragraph()
        paragraph.add_run().add_picture(str(image), width=Inches(0.2))
    document.add_paragraph("本科毕业论文封面")
    document.add_paragraph("摘要")
    document.add_paragraph("这是摘要正文。")
    path = tmp_path / "cover_decorations.docx"
    document.save(path)

    report = inspect_media_and_footnotes(path)
    assert report["failures"] == []
    assert report["body_image_count"] == 0


if __name__ == "__main__":
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix="media_verifier_") as directory:
        root = Path(directory)
        cases = (
            test_valid_media_sequence_and_cross_references_pass,
            test_duplicate_figure_number_is_blocked,
            test_skipped_table_number_is_blocked,
            test_caption_position_is_enforced,
            test_computer_science_media_without_prior_reference_is_blocked,
            test_leading_cover_decorations_do_not_require_figure_captions,
        )
        for index, case in enumerate(cases, start=1):
            case_dir = root / f"case_{index}"
            case_dir.mkdir()
            case(case_dir)
    print("test_media_footnote_verifier: PASS")

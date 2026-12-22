"""脱敏样稿经验登记册和批量分析器回归。"""

from __future__ import annotations

from pathlib import Path

from docx import Document

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.sample_lessons import (  # noqa: E402
    build_lesson_guidance,
    load_sample_lesson_registry,
    validate_sample_lesson_registry,
)
from src.tools.analyze_reference_samples import analyze  # noqa: E402


def test_public_registry_is_valid_and_major_isolated() -> None:
    root = Path(__file__).resolve().parents[2]
    report = validate_sample_lesson_registry(root)
    assert report["passed"] is True
    assert report["major_count"] == 9
    accounting = build_lesson_guidance(root, "会计学")
    literature = build_lesson_guidance(root, "汉语言文学")
    assert accounting["privacy_safe"] is True
    assert accounting["sample_groups"] == 2
    assert any("财务" in item for item in accounting["lessons"])
    assert not any("财务" in item for item in literature["lessons"])
    assert build_lesson_guidance(root, "汉语言文学（师范方向）")["lessons"] == literature["lessons"]
    assert build_lesson_guidance(root, "工程管理")["sample_groups"] == 1
    assert build_lesson_guidance(root, "未知专业")["lessons"] == []


def test_registry_forbids_private_exemplar_fields() -> None:
    root = Path(__file__).resolve().parents[2]
    registry = load_sample_lesson_registry(root)
    import json
    import re
    serialized = json.dumps(registry, ensure_ascii=False)
    assert not re.search(r"(?<!\d)\d{13}(?!\d)", serialized)
    for marker in ('"student_name"', '"student_id"', '"password"', '"cookie"'):
        assert marker not in serialized
    assert registry["global_lessons"]["forbidden_inheritance"]


def test_reference_analyzer_reads_table_and_raw_ooxml_and_ignores_lock_files(tmp_path: Path) -> None:
    path = tmp_path / "脱敏样稿_会计学.docx"
    document = Document()
    document.add_paragraph("摘要")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "财务指标分析内容"
    document.save(path)
    lock_path = tmp_path / "~$脱敏样稿_会计学.docx"
    lock_path.write_bytes(path.read_bytes())

    report = analyze([path, lock_path])
    assert report["file_count"] == 1
    record = report["records"][0]
    assert record["python_docx"]["table_count"] == 1
    assert record["raw_ooxml"]["table_count"] == 1
    assert record["python_docx"]["char_count"] >= 8


def test_merged_cells_are_counted_once(tmp_path: Path) -> None:
    path = tmp_path / "合并单元格.docx"
    document = Document()
    document.add_paragraph("摘要 关键词")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(1, 1)).text = "财务指标分析"
    document.save(path)
    record = analyze([path])["records"][0]
    assert record["extraction_difference_chars"] == 0
    assert record["signals"]["has_english_abstract"] is False
    assert record["review_status"] == "extracted_not_semantically_verified"


def test_accounting_intake_and_literature_suffix(tmp_path: Path) -> None:
    from src.tools.review_cross_major_samples import build_cross_major_sample_manifest, _is_revision_version
    path = tmp_path / "示范企业_会计学.docx"
    doc = Document()
    doc.add_paragraph("研究计划")
    doc.save(path)
    (tmp_path / "~$示范企业_会计学.docx").write_bytes(b"locked")
    report = build_cross_major_sample_manifest(tmp_path, tmp_path / "manifest.json")
    assert report["review_scope"]["major_counts"]["会计学"] == 1
    assert not _is_revision_version(Path("样稿_汉语言文学(师范方向).docx"))
    assert _is_revision_version(Path("样稿_汉语言文学(师范方向) (2).docx"))

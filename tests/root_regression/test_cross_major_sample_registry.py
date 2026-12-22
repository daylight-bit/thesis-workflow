"""跨专业三版本样稿和导师截图登记回归。"""

from __future__ import annotations

from base64 import b64decode
from pathlib import Path

from docx import Document

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.tools.review_cross_major_samples import build_cross_major_sample_manifest


PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScL0GQAAAABJRU5ErkJggg=="
)


def _write_docx(path: Path, text: str) -> None:
    document = Document()
    document.add_paragraph(text)
    document.save(path)


def test_water_and_computer_versions_and_feedback_are_registered(tmp_path: Path) -> None:
    names = [
        "脱敏样稿_工程案例_水利水电工程.docx",
        "脱敏样稿_工程案例_水利水电工程 (1).docx",
        "脱敏样稿_工程案例_水利水电工程 (2).docx",
        "脱敏样稿_真实系统_计算机科学与技术.docx",
        "脱敏样稿_真实系统_计算机科学与技术 (1).docx",
        "脱敏样稿_真实系统_计算机科学与技术 (2).docx",
    ]
    for name in names:
        _write_docx(tmp_path / name, "仅用于测试材料角色和版本标签。")
    feedback = tmp_path / "advisor_feedback.png"
    feedback.write_bytes(PNG)

    report = build_cross_major_sample_manifest(
        tmp_path,
        tmp_path / "manifest.json",
        set(names),
        [feedback],
    )

    assert report["review_scope"]["sample_count"] == 7
    assert report["review_scope"]["feedback_count"] == 1
    assert report["review_scope"]["major_counts"]["水利水电工程"] == 3
    assert report["review_scope"]["major_counts"]["计算机科学与技术"] == 3
    versions = {item["sample_version"] for item in report["materials"]}
    assert {"proposal_baseline", "revision_1", "revision_2", "advisor_feedback"}.issubset(versions)
    feedback_records = [item for item in report["materials"] if item["sample_version"] == "advisor_feedback"]
    assert len(feedback_records) == 1
    assert feedback_records[0]["role"] == "advisor_feedback"


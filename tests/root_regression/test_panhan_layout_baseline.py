from __future__ import annotations

from pathlib import Path

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.format_contract import build_format_contract, verify_format_contract
from src.core.format_fingerprint import extract_format_fingerprint


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PANHAN_SAMPLE = (
    PROJECT_ROOT
    / "output"
    / "潘涵"
    / "2445001250595_潘涵_会计学_广西柳工机械股份有限公司存货核算与管理问题研究 .docx"
)
OFFICIAL_TEMPLATE = PROJECT_ROOT / "templates" / "guokaida_template.docx"


def test_official_template_keeps_panhan_cover_and_toc_baseline() -> None:
    template = extract_format_fingerprint(OFFICIAL_TEMPLATE)
    assert len(template["sections"]) == 4
    assert template["cover"]["first_table"]["rows"] == 5
    assert template["cover"]["first_table"]["max_columns"] == 6
    assert "dot" in template["toc"]["leader_modes"]


def test_panhan_sample_and_official_template_share_cover_shape() -> None:
    if not PANHAN_SAMPLE.exists():
        return
    sample = extract_format_fingerprint(PANHAN_SAMPLE)
    template = extract_format_fingerprint(OFFICIAL_TEMPLATE)
    sample_cover = sample["cover"]["first_table"]
    template_cover = template["cover"]["first_table"]
    assert sample_cover["rows"] == template_cover["rows"] == 5
    assert sample_cover["max_columns"] == template_cover["max_columns"] == 6
    assert sample_cover["grid_widths_cm"] == template_cover["grid_widths_cm"]
    assert "dot" in sample["toc"]["leader_modes"]


def test_static_toc_baseline_rejects_directory_title_without_entries(tmp_path: Path) -> None:
    from docx import Document

    target = tmp_path / "empty_toc.docx"
    document = Document(str(OFFICIAL_TEMPLATE))
    for paragraph in document.paragraphs:
        if paragraph.style.name.lower().startswith("toc"):
            paragraph.text = ""
    document.save(str(target))
    report = verify_format_contract(
        target,
        build_format_contract(OFFICIAL_TEMPLATE, school="国家开放大学广西分部", major="会计学"),
    )
    assert report["passed"] is False
    assert "guangxi_toc_entries_missing" in report["failures"]


"""格式契约失败样本回归。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from src.core.format_contract import build_format_contract, verify_format_contract
from src.core.guokai_template_policy import get_guokai_official_template_path


def test_official_template_satisfies_its_own_format_contract() -> None:
    template = get_guokai_official_template_path()
    contract = build_format_contract(template)
    report = verify_format_contract(template, contract)
    assert report["passed"] is True


def test_format_contract_rejects_reference_superscript_contamination() -> None:
    with TemporaryDirectory(prefix="format_contract_ref_") as temp_dir:
        output = Path(temp_dir) / "reference_superscript.docx"
        document = Document(str(get_guokai_official_template_path()))
        for paragraph in document.paragraphs:
            if paragraph.text.startswith("[1]"):
                for run in paragraph.runs:
                    run.font.superscript = True
                break
        document.save(str(output))
        report = verify_format_contract(output, build_format_contract(get_guokai_official_template_path()))
        assert report["passed"] is False
        assert "reference_superscript_contamination" in report["failures"]


def test_format_contract_rejects_wrong_cover_shape() -> None:
    with TemporaryDirectory(prefix="format_contract_cover_") as temp_dir:
        output = Path(temp_dir) / "wrong_cover.docx"
        document = Document(str(get_guokai_official_template_path()))
        first_table = document.tables[0]._element
        first_table.getparent().remove(first_table)
        document.add_table(rows=5, cols=7)
        document.save(str(output))
        report = verify_format_contract(output, build_format_contract(get_guokai_official_template_path()))
        assert report["passed"] is False
        assert any(item.startswith("cover_columns:") for item in report["failures"])

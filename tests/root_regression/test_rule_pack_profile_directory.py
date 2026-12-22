from pathlib import Path

import pytest

from src.core.format_profiles import resolve_school_format_profile


def test_rule_pack_directory_loads_its_profile(tmp_path: Path) -> None:
    rule_pack = tmp_path / "administration"
    rule_pack.mkdir()
    (rule_pack / "profile.yaml").write_text(
        "name: test_administration\n"
        "thesis_template_name: guokaida_template.docx\n"
        "thesis_template_docx: guokaida_template.docx\n"
        "toc_delivery_mode: static_sync\n"
        "toc_entry_line_spacing_mode: exact\n"
        "toc_entry_line_spacing_exact_pt: 20.0\n",
        encoding="utf-8",
    )

    profile = resolve_school_format_profile(rule_pack)

    assert profile.name == "test_administration"
    assert profile.toc_entry_line_spacing_mode == "exact"


def test_rule_pack_directory_without_profile_fails(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="缺少格式档案"):
        resolve_school_format_profile(tmp_path)

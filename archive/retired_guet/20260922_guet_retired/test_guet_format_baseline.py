from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path

from src.core.guet_format_policy import (
    collect_guet_format_baseline_report,
    is_guet_building_environment_profile,
)
from src.core.rule_packs import load_rule_pack


RULE_PACK_PATH = Path("config/rule_packs/guet/building_environment_2024_undergrad")


def test_guet_official_doc_is_converted_and_locked() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    assert is_guet_building_environment_profile(rule_pack.profile) is True

    report = collect_guet_format_baseline_report(
        profile=rule_pack.profile,
        rule_pack_root=rule_pack.root_dir,
    )

    assert report["required"] is True
    assert report["available"] is True
    assert report["passed"] is True
    assert report["format_baseline_check"] == "PASS"
    assert report["official_format_doc"].endswith("毕业设计（论文）撰写格式要求(建环2024年版）.doc")
    assert Path(str(report["official_format_mirror_docx"])).exists()
    assert report["official_format_sha256"]
    assert report["official_format_signature"]["table_count"] >= 1
    assert report["official_format_signature"]["section_count"] >= 1
    assert report["official_format_signature"]["required_text_checks"]["binding_order"] is True
    assert report["official_format_signature"]["required_text_checks"]["reference_count"] is True
    assert report["official_format_signature"]["required_text_checks"]["header_image"] is True


if __name__ == "__main__":
    test_guet_official_doc_is_converted_and_locked()
    print("test_guet_format_baseline: PASS")

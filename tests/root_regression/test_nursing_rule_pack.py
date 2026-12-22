"""护理学国开广西规则包回归。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

import json
from pathlib import Path

from src.core.guokai_template_policy import file_sha256
from src.core.rule_packs import load_rule_pack, validate_rule_pack_scope
from src.tools.build_portable_package import CONFIG_DIRECTORIES


RULE_PACK_PATH = Path("config/rule_packs/guokai_guangxi/nursing_undergrad")


def test_nursing_rule_pack_uses_current_official_attachments_and_strict_scope() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)

    assert rule_pack.profile.name == "guokai_guangxi_nursing_undergrad"
    assert rule_pack.profile.major_scope_name == "护理学"
    assert rule_pack.profile.degree_level == "本科"
    assert rule_pack.profile.toc_depth_policy == 3
    assert Path(rule_pack.profile.proposal_template_docx).name == "附件3：广西开放大学毕业论文开题报告.docx"
    assert Path(rule_pack.profile.writing_spec_docx).name == "附件4：国家开放大学非学位毕业论文（设计）写作规范.docx"
    assert validate_rule_pack_scope(
        rule_pack,
        school_name="国家开放大学广西分部",
        major_name="护理学",
        education_level="本科",
        strict=True,
    )["passed"] is True


def test_nursing_official_attachment_hashes_match_manifest() -> None:
    manifest = json.loads((RULE_PACK_PATH / "official_template_manifest.json").read_text(encoding="utf-8"))
    expected = {item["file"]: item["sha256"] for item in manifest["official_materials"]}
    for relative_path, expected_hash in expected.items():
        assert file_sha256(RULE_PACK_PATH / relative_path) == expected_hash


def test_nursing_rule_pack_requires_low_complexity_public_evidence_topics() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    policy = rule_pack.constraints["nursing_topic_complexity_policy"]

    assert policy["default_level"] == "low_public_evidence"
    assert "健康教育" in policy["required_focus_terms"]
    assert "满意度" in policy["prohibited_without_original_data"]
    assert policy["permitted_methods_without_original_data"] == [
        "文献研究法",
        "指南与规范文本分析法",
        "公开案例资料分析法",
    ]


def test_portable_package_includes_nursing_rule_pack() -> None:
    assert "config/rule_packs/guokai_guangxi/nursing_undergrad" in CONFIG_DIRECTORIES


if __name__ == "__main__":
    test_nursing_rule_pack_uses_current_official_attachments_and_strict_scope()
    test_nursing_official_attachment_hashes_match_manifest()
    test_nursing_rule_pack_requires_low_complexity_public_evidence_topics()
    test_portable_package_includes_nursing_rule_pack()
    print("test_nursing_rule_pack: PASS")

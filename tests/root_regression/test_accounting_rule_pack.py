"""会计学材料基线和内容门禁回归。"""

from __future__ import annotations

from pathlib import Path

from _bootstrap import ensure_repo_root_on_path

ROOT = ensure_repo_root_on_path()

from config.major_profiles import get_major_profile
from src.core.accounting_content_quality import validate_accounting_content_quality
from src.core.rule_packs import load_rule_pack


RULE_PACK_PATH = ROOT / "config" / "rule_packs" / "guokai_guangxi" / "accounting_undergrad"


def _policy() -> dict:
    return load_rule_pack(RULE_PACK_PATH).constraints["accounting_content_policy"]


def _valid_inputs() -> tuple[str, list[dict], dict]:
    raw = """# 绪论
本文采用案例分析法、财务指标分析法和趋势分析法，研究中兴通讯公开财务资料。
# 财务数据与指标分析
表3-1 中兴通讯主要财务指标（单位：万元）
2021 2022 2023 2024 营业收入 净利润 资产负债率
资料来源：中兴通讯年度报告。
"""
    sections = [{"title": "财务数据与指标分析", "content": raw}]
    metadata = {
        "research_scope": {"entity_name": "中兴通讯", "location": "中国", "timeframe": "2021—2024"},
        "declared_research_methods": ["案例分析法", "财务指标分析法", "趋势分析法"],
        "source_evidence": [
            {"title": "中兴通讯2024年年度报告", "url": "https://example.com/report", "source_excerpt": "营业收入"},
        ],
    }
    return raw, sections, metadata


def test_accounting_profile_uses_public_financial_methods() -> None:
    methods = get_major_profile("会计学")["research_methods"]
    assert "财务指标分析法" in methods
    assert "问卷调查法" not in methods
    assert "趋势分析法" in methods


def test_accounting_rule_pack_is_material_baseline_until_official_template_is_supplied() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    assert rule_pack.profile.name == "guokai_guangxi_accounting_undergrad"
    assert rule_pack.constraints["build_status"] == "material_baseline_pending_official_template"
    assert rule_pack.constraints["formal_build_enabled"] is False


def test_valid_accounting_content_passes() -> None:
    raw, sections, metadata = _valid_inputs()
    report = validate_accounting_content_quality(
        thesis_title="中兴通讯营运资金管理研究",
        raw_text=raw,
        body_sections=sections,
        metadata=metadata,
        policy=_policy(),
    )
    assert report["passed"] is True, report
    assert report["detected_entity"] == "中兴通讯"
    assert report["table_count"] == 1
    assert report["data_years"] == [2021, 2022, 2023, 2024]


def test_generalized_title_and_missing_table_are_blocked() -> None:
    raw = "# 绪论\n本文采用案例分析法和财务指标分析法。"
    report = validate_accounting_content_quality(
        thesis_title="企业财务管理问题研究",
        raw_text=raw,
        body_sections=[{"title": "绪论", "content": raw}],
        metadata={"declared_research_methods": ["案例分析法", "财务指标分析法"]},
        policy=_policy(),
    )
    codes = {item["code"] for item in report["blockers"]}
    assert {"named_entity_missing", "financial_table_missing", "financial_source_cards_missing"} <= codes


def test_accounting_metric_typo_is_blocked() -> None:
    raw, sections, metadata = _valid_inputs()
    raw = raw.replace("资产负债率", "资产负载率")
    sections[0]["content"] = raw
    report = validate_accounting_content_quality(
        thesis_title="中兴通讯营运资金管理研究",
        raw_text=raw,
        body_sections=sections,
        metadata=metadata,
        policy=_policy(),
    )
    assert any(item["code"] == "metric_term_error" for item in report["blockers"])


def test_alias_conflict_requires_relationship_explanation() -> None:
    raw, sections, metadata = _valid_inputs()
    raw = raw.replace("中兴通讯", "贝瑞和康 贝瑞基因 天兴仪表")
    sections[0]["content"] = raw
    metadata["research_scope"] = {"entity_name": "贝瑞和康"}
    report = validate_accounting_content_quality(
        thesis_title="贝瑞和康财务绩效分析研究",
        raw_text=raw,
        body_sections=sections,
        metadata=metadata,
        policy=_policy(),
    )
    assert any(item["code"] == "subject_alias_conflict" for item in report["blockers"])


def test_questionnaire_without_source_material_is_blocked() -> None:
    raw, sections, metadata = _valid_inputs()
    metadata["declared_research_methods"] = ["财务指标分析法", "问卷调查法"]
    report = validate_accounting_content_quality(
        thesis_title="中兴通讯营运资金管理研究",
        raw_text=raw,
        body_sections=sections,
        metadata=metadata,
        policy=_policy(),
    )
    assert any(item["code"] == "original_data_method_without_evidence" for item in report["blockers"])


def test_duplicate_table_caption_is_blocked() -> None:
    raw, sections, metadata = _valid_inputs()
    raw = raw.replace("表3-1 中兴通讯主要财务指标", "表3-1 中兴通讯主要财务指标\n表3-1 中兴通讯营运资金指标")
    sections[0]["content"] = raw
    report = validate_accounting_content_quality(
        thesis_title="中兴通讯营运资金管理研究",
        raw_text=raw,
        body_sections=sections,
        metadata=metadata,
        policy=_policy(),
    )
    assert any(item["code"] == "duplicate_table_caption" for item in report["blockers"])

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from src.core.thesis_truth_guard import ThesisTruthGuardError, validate_real_research_scope


TITLE = "南宁市青秀区政务服务中心跨部门协同机制研究"
BODY = "本文以南宁市青秀区政务服务中心为研究对象，分析2022-2025年跨部门事项联办中的流程衔接问题。"
SCOPE = {
    "entity_name": "南宁市青秀区政务服务中心",
    "entity_type": "政务服务中心",
    "location": "广西壮族自治区南宁市青秀区",
    "timeframe": "2022-2025",
    "scope_source_urls": [
        "https://www.example.gov.cn/service-center",
        "https://www.example.gov.cn/service-report",
    ],
}
EVIDENCE = [
    {
        "url": "https://www.example.gov.cn/service-center",
        "title": "南宁市青秀区政务服务中心简介",
        "claim": "南宁市青秀区政务服务中心承担政务服务事项办理。",
        "body_anchor": "本文以南宁市青秀区政务服务中心为研究对象",
    },
    {
        "url": "https://www.example.gov.cn/service-report",
        "title": "南宁市青秀区政务服务中心年度工作报告",
        "claim": "南宁市青秀区政务服务中心发布年度工作情况。",
        "body_anchor": "分析2022-2025年跨部门事项联办中的流程衔接问题",
    },
]


def _validate(*, title: str = TITLE, body: str = BODY, scope: dict = SCOPE, evidence: list = EVIDENCE) -> dict:
    return validate_real_research_scope(
        thesis_title=title,
        abstract_text="本文围绕真实政务服务中心开展研究。",
        body_text=body,
        research_scope=scope,
        source_evidence=evidence,
    )


def test_real_scope_passes_when_entity_and_sources_are_explicit() -> None:
    report = _validate()
    assert report["passed"] is True
    assert report["matched_scope_source_url_count"] == 2


def test_truth_guard_blocks_placeholder_county() -> None:
    try:
        _validate(title="甲县政务服务协同机制研究", body="本文以甲县政务服务中心为研究对象。")
    except ThesisTruthGuardError as exc:
        assert "占位" in str(exc)
        return
    raise AssertionError("甲县必须被正式论文门禁拦截")


def test_truth_guard_blocks_ambiguous_organization() -> None:
    try:
        _validate(body="本文以某单位为研究对象，分析其流程协同问题。")
    except ThesisTruthGuardError as exc:
        assert "占位" in str(exc)
        return
    raise AssertionError("某单位必须被正式论文门禁拦截")


def test_truth_guard_requires_entity_in_title_and_body() -> None:
    try:
        _validate(title="基层政务服务协同机制研究")
    except ThesisTruthGuardError as exc:
        assert "题目" in str(exc)
        return
    raise AssertionError("题目缺少真实对象时必须拦截")


def test_truth_guard_requires_scope_source_cards_to_name_entity() -> None:
    invalid_evidence = [
        {**item, "title": "政务服务公开信息", "claim": "公开信息", "body_anchor": "公开信息"}
        for item in EVIDENCE
    ]
    try:
        _validate(evidence=invalid_evidence)
    except ThesisTruthGuardError as exc:
        assert "明确提及" in str(exc)
        return
    raise AssertionError("来源卡未写真实对象时必须拦截")


if __name__ == "__main__":
    test_real_scope_passes_when_entity_and_sources_are_explicit()
    test_truth_guard_blocks_placeholder_county()
    test_truth_guard_blocks_ambiguous_organization()
    test_truth_guard_requires_entity_in_title_and_body()
    test_truth_guard_requires_scope_source_cards_to_name_entity()
    print("test_thesis_truth_guard: PASS")

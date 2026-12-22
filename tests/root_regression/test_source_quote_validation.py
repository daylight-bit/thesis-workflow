from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from src.core.final_build_service import (
    FinalBuildError,
    _source_quote_matches,
    _validate_production_source_evidence,
)


BODY = "南宁市青秀区政务服务中心在2024年推进跨部门事项联办，并发布年度工作报告[1]。"


def _record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "title": "南宁市青秀区政务服务中心年度工作报告",
        "url": "https://www.example.gov.cn/report",
        "claim": "年度工作报告公开了跨部门事项联办情况。",
        "body_anchor": "南宁市青秀区政务服务中心在2024年推进跨部门事项联办，并发布年度工作报告[1]。",
        "source_quote": "2024年推进跨部门事项联办",
        "accessed_on": "2026-07-19",
        "reference_numbers": [1],
    }
    record.update(overrides)
    return record


def test_source_quote_matches_html_with_whitespace_and_tags() -> None:
    source = "<html><body><p>2024年推进 <strong>跨部门事项联办</strong>。</p></body></html>"
    assert _source_quote_matches(source, "2024年推进跨部门事项联办") is True


def test_source_quote_validation_requires_quote() -> None:
    try:
        _validate_production_source_evidence(
            [_record(source_quote="")],
            minimum_count=1,
            reference_count=1,
            body_text=BODY,
        )
    except FinalBuildError as exc:
        assert "来源原文摘录" in str(exc)
        return
    raise AssertionError("缺少 source_quote 必须拦截")


def test_source_quote_validation_keeps_verified_quote_for_fetch_stage() -> None:
    report = _validate_production_source_evidence(
        [_record()],
        minimum_count=1,
        reference_count=1,
        body_text=BODY,
    )
    assert report["records"][0]["source_quote"] == "2024年推进跨部门事项联办"


def test_source_quote_validation_requires_exact_citation_binding() -> None:
    try:
        _validate_production_source_evidence(
            [_record(body_anchor="南宁市青秀区政务服务中心在2024年推进跨部门事项联办。")],
            minimum_count=1,
            reference_count=1,
            body_text=BODY,
        )
    except FinalBuildError as exc:
        assert "精确引文绑定" in str(exc)
        return
    raise AssertionError("来源卡正文原句缺少对应引用编号时必须拦截")


def test_source_quote_validation_blocks_claim_not_directly_supported_by_quote() -> None:
    try:
        _validate_production_source_evidence(
            [_record(claim="年度工作报告证明跨部门联办显著提升群众满意度。")],
            minimum_count=1,
            reference_count=1,
            body_text=BODY,
        )
    except FinalBuildError as exc:
        assert "来源卡" in str(exc)
        return
    raise AssertionError("来源原文没有直接支撑的夸大结论必须拦截")


if __name__ == "__main__":
    test_source_quote_matches_html_with_whitespace_and_tags()
    test_source_quote_validation_requires_quote()
    test_source_quote_validation_keeps_verified_quote_for_fetch_stage()
    test_source_quote_validation_requires_exact_citation_binding()
    test_source_quote_validation_blocks_claim_not_directly_supported_by_quote()
    print("test_source_quote_validation: PASS")

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from src.core.thesis_fact_audit import ThesisFactAuditError, audit_numeric_facts, extract_numeric_facts


SENTENCE = "2024年，南宁市青秀区政务服务中心办理跨部门事项1.8万件，同比增长18.6%。"
EVIDENCE = [{
    "body_anchor": SENTENCE,
    "source_quote": "2024年该中心办理跨部门事项1.8万件，同比增长18.6%。",
    "reference_numbers": [1],
}]


def test_extract_numeric_facts_ignores_citation_numbers() -> None:
    facts = extract_numeric_facts(SENTENCE + "[1]")
    assert len(facts) == 1
    assert facts[0]["tokens"] == ["2024年", "1.8万件", "18.6%"]


def test_numeric_fact_audit_passes_when_quote_contains_all_numbers() -> None:
    report = audit_numeric_facts(body_text=SENTENCE, source_evidence=EVIDENCE)
    assert report["passed"] is True
    assert report["numeric_fact_count"] == 1
    assert report["matched_facts"][0]["reference_numbers"] == [1]


def test_numeric_fact_audit_blocks_invented_percentage() -> None:
    invented = "2024年，南宁市青秀区政务服务中心办理跨部门事项1.8万件，同比增长25.0%。"
    try:
        audit_numeric_facts(body_text=invented, source_evidence=EVIDENCE)
    except ThesisFactAuditError as exc:
        assert "数值事实" in str(exc)
        return
    raise AssertionError("来源摘录未包含 25.0% 时必须拦截")


def test_numeric_fact_audit_blocks_unanchored_year() -> None:
    body = "2025年，该中心继续推进跨部门事项联办。"
    try:
        audit_numeric_facts(body_text=body, source_evidence=EVIDENCE)
    except ThesisFactAuditError as exc:
        assert "数值事实" in str(exc)
        return
    raise AssertionError("无来源原文支撑的年份必须拦截")


def test_numeric_fact_audit_delegates_visual_marker_numbers() -> None:
    body = (
        SENTENCE
        + '\n\n<!--FIGURE_REQ:{"type":"bar_chart","title":"变化图",'
        '"data":{"labels":["2022年","2023年"],"values":[10,12]}}-->'
    )
    report = audit_numeric_facts(body_text=body, source_evidence=EVIDENCE)
    assert report["passed"] is True
    assert report["numeric_fact_count"] == 1


if __name__ == "__main__":
    test_extract_numeric_facts_ignores_citation_numbers()
    test_numeric_fact_audit_passes_when_quote_contains_all_numbers()
    test_numeric_fact_audit_blocks_invented_percentage()
    test_numeric_fact_audit_blocks_unanchored_year()
    print("test_thesis_fact_audit: PASS")

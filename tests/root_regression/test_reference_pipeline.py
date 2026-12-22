from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

"""参考文献池与风格 lint 回归测试。"""

from src.core.reference_compiler import (
    build_reference_pool,
    compile_citations_in_text,
    compile_reference_list,
    normalize_reference_lines,
)
from src.core.style_lint import lint_thesis_style
from src.core.final_build_service import FinalBuildError, _validate_production_source_evidence


def test_reference_pool_dedupes_and_compiles_only_used_items() -> None:
    reference_details = [
        {
            "title": "平陆运河沿线水土保持措施研究",
            "authors": "张三",
            "year": "2024",
            "journal": "水利研究",
            "formatted": "[1] 张三. 平陆运河沿线水土保持措施研究[J]. 水利研究, 2024(01): 1-6.",
            "doi": "10.1234/test.001",
        },
        {
            "title": "平陆运河沿线水土保持措施研究",
            "authors": "张三",
            "year": "2024",
            "journal": "水利研究",
            "formatted": "[2] 张三. 平陆运河沿线水土保持措施研究[J]. 水利研究, 2024(01): 1-6.",
            "doi": "10.1234/test.001",
        },
        {
            "title": "大型水利工程生态保护协同路径",
            "authors": "李四",
            "year": "2025",
            "journal": "生态工程",
            "formatted": "[3] 李四. 大型水利工程生态保护协同路径[J]. 生态工程, 2025(02): 10-15.",
        },
    ]

    pool_result = build_reference_pool(reference_details, recent_years_window=5, min_recent_ratio=0.5)
    assert pool_result.total_count == 2
    assert pool_result.duplicate_count == 1

    compiled_text, order = compile_citations_in_text(
        "该措施已在工程治理中验证有效{cite_001}，并在生态协同层面形成补充机制{cite_002}。",
        pool_result.pool,
    )
    assert "[1]" in compiled_text and "[2]" in compiled_text
    references = compile_reference_list(pool_result.pool, order)
    assert len(references) == 2


def test_normalize_reference_lines_removes_duplicates() -> None:
    normalized, pool_result = normalize_reference_lines(
        [
            "[1] 张三. 平陆运河沿线水土保持措施研究[J]. 水利研究, 2024(01): 1-6.",
            "[2] 张三. 平陆运河沿线水土保持措施研究[J]. 水利研究, 2024(01): 1-6.",
            "[3] 李四. 大型水利工程生态保护协同路径[J]. 生态工程, 2025(02): 10-15.",
        ]
    )
    assert len(normalized) == 2
    assert pool_result.duplicate_count == 1


def test_style_lint_blocks_transition_word_overuse() -> None:
    text = (
        "首先，本文说明研究背景。其次，本文分析现实问题。再次，本文讨论形成原因。"
        "最后，本文提出对策建议。综上所述，本文具有重要意义。值得注意的是，研究还具有实践意义。"
    )
    report = lint_thesis_style(text)
    assert report.passed is False
    assert any(item.issue_type == "transition_overuse" for item in report.issues)


def test_production_source_evidence_rejects_one_url_counted_as_multiple_references() -> None:
    body_text = "甲主张有公开依据[1]。乙主张也有公开依据[2]。"
    records = [
        {
            "title": "公开文件",
            "url": "https://example.gov.cn/policy",
            "claim": "公开依据",
            "claim_evidence_terms": ["公开依据"],
            "body_anchor": "甲主张有公开依据[1]。",
            "source_quote": "该公开依据已经发布并实施。",
            "accessed_on": "2026-07-20",
            "reference_numbers": [1],
        },
        {
            "title": "公开文件的另一条款",
            "url": "https://example.gov.cn/policy",
            "claim": "公开依据",
            "claim_evidence_terms": ["公开依据"],
            "body_anchor": "乙主张也有公开依据[2]。",
            "source_quote": "该公开依据已经发布并实施。",
            "accessed_on": "2026-07-20",
            "reference_numbers": [2],
        },
    ]
    try:
        _validate_production_source_evidence(
            records,
            minimum_count=2,
            reference_count=2,
            body_text=body_text,
        )
    except FinalBuildError as exc:
        assert "同一公开来源" in str(exc)
    else:
        raise AssertionError("同一 URL 被拆分为两条参考文献时必须阻断生产构建")


def test_production_source_evidence_rejects_one_law_split_across_urls() -> None:
    body_text = "生产记录应当依法保存[1]。收购环节应当查验合格证[2]。"
    records = [
        {
            "title": "中华人民共和国农产品质量安全法：生产记录条款",
            "url": "https://example.gov.cn/law/records",
            "claim": "生产记录应当依法保存",
            "claim_evidence_terms": ["生产记录"],
            "body_anchor": "生产记录应当依法保存[1]。",
            "source_quote": "生产记录应当依法保存并如实记载。",
            "accessed_on": "2026-07-20",
            "reference_numbers": [1],
        },
        {
            "title": "中华人民共和国农产品质量安全法：承诺达标合格证条款",
            "url": "https://example.gov.cn/law/certificate",
            "claim": "收购环节应当查验合格证",
            "claim_evidence_terms": ["合格证"],
            "body_anchor": "收购环节应当查验合格证[2]。",
            "source_quote": "收购农产品时应当查验承诺达标合格证。",
            "accessed_on": "2026-07-20",
            "reference_numbers": [2],
        },
    ]
    try:
        _validate_production_source_evidence(
            records,
            minimum_count=2,
            reference_count=2,
            body_text=body_text,
        )
    except FinalBuildError as exc:
        assert "同一法律或政策文件" in str(exc)
    else:
        raise AssertionError("同一法律按不同网页或条款拆分时必须阻断生产构建")


def test_production_source_evidence_rejects_rule_pack_blocked_url() -> None:
    record = {
        "title": "已禁用来源",
        "url": "https://example.gov.cn/blocked",
        "claim": "已禁用来源",
        "claim_evidence_terms": ["已禁用来源"],
        "body_anchor": "正文引用已禁用来源[1]。",
        "source_quote": "已禁用来源已发布。",
        "accessed_on": "2026-07-20",
        "reference_numbers": [1],
    }
    try:
        _validate_production_source_evidence(
            [record],
            minimum_count=1,
            reference_count=1,
            body_text="正文引用已禁用来源[1]。",
            disallowed_source_urls=[record["url"]],
        )
    except FinalBuildError as exc:
        assert "禁止的 URL" in str(exc)
    else:
        raise AssertionError("规则包禁止的来源 URL 必须阻断生产构建")


def test_case_scope_source_quote_must_name_local_entity() -> None:
    record = {
        "title": "南宁市通用管护办法",
        "url": "https://example.gov.cn/general-policy",
        "claim": "隆安县适用该管护办法",
        "claim_evidence_terms": ["管护办法"],
        "body_anchor": "隆安县适用该管护办法[1]。",
        "source_quote": "本管护办法适用于全市高标准农田工程设施。",
        "accessed_on": "2026-07-20",
        "reference_numbers": [1],
    }
    try:
        _validate_production_source_evidence(
            [record],
            minimum_count=1,
            reference_count=1,
            body_text="隆安县适用该管护办法[1]。",
            research_scope={
                "entity_name": "南宁市隆安县",
                "scope_source_urls": [record["url"]],
            },
        )
    except FinalBuildError as exc:
        assert "未提及研究对象" in str(exc)
        assert "南宁市隆安县" in str(exc)
    else:
        raise AssertionError("市级通用政策未提及案例县时不得作为真实案例来源")



if __name__ == "__main__":
    test_reference_pool_dedupes_and_compiles_only_used_items()
    test_normalize_reference_lines_removes_duplicates()
    test_style_lint_blocks_transition_word_overuse()
    test_production_source_evidence_rejects_one_url_counted_as_multiple_references()
    test_production_source_evidence_rejects_one_law_split_across_urls()
    test_production_source_evidence_rejects_rule_pack_blocked_url()
    test_case_scope_source_quote_must_name_local_entity()
    print("test_reference_pipeline: PASS")


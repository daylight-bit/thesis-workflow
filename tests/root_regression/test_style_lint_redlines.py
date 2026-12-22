from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

"""论文正文风格红线测试。"""

from src.core.style_lint import lint_thesis_style


def test_style_lint_blocks_overlong_paragraph() -> None:
    text = (
        "平陆运河沿线水土保持措施在施工组织和生态保护之间存在复杂耦合关系，"
        "施工区裸露面扩大后如果临时覆盖和截排水体系没有同步到位，就会在短时强降雨中迅速形成面蚀与沟蚀风险。"
    ) * 5
    report = lint_thesis_style(text)
    assert report.passed is False
    assert any(item.issue_type == "overlong_paragraph" for item in report.issues)


def test_style_lint_blocks_duplicate_assertions() -> None:
    text = (
        "本文构建了家校社协同干预框架，并将桂林市七星区作为典型案例加以论证。\n\n"
        "本文构建了家校社协同干预框架，并将桂林市七星区作为典型案例加以论证。\n\n"
        "在此基础上，研究进一步分析多主体联动的运行堵点。"
    )
    report = lint_thesis_style(text)
    assert report.passed is False
    assert any(item.issue_type == "duplicate_assertion" for item in report.issues)


def test_style_lint_blocks_empty_claim_cluster() -> None:
    text = (
        "本研究具有重要意义。本研究具有实践意义。"
        "在此基础上，研究还提出后续优化方向。"
    )
    report = lint_thesis_style(text)
    assert report.passed is False
    assert any(item.issue_type == "empty_claim_cluster" for item in report.issues)


def test_style_lint_allows_protected_topic_phrases() -> None:
    text = (
        "地理标志产品法律保护是本文讨论的核心议题。地理标志产品法律保护关系到区域品牌、市场秩序与产业治理的稳定衔接。\n\n"
        "在富川脐橙产业的发展实践中，地理标志产品法律保护不仅体现为权利确认，也体现为质量控制与协同监管。"
    )
    report = lint_thesis_style(
        text,
        protected_phrases=["地理标志产品法律保护", "富川脐橙产业"],
    )
    assert not any(item.issue_type == "repetition" for item in report.issues)


def test_style_lint_allows_term_like_domain_phrases() -> None:
    text = (
        "县级市场监督管理部门承担富川脐橙地理标志监管职责，市场监督管理局在日常巡查、执法取证和质量抽检中发挥核心作用。\n\n"
        "与此同时，脐橙产业协会负责行业自律与品牌维护，公共法律服务平台则为种植户和合作社提供公共法律服务支持。"
    )
    report = lint_thesis_style(text)
    assert not any(item.issue_type == "repetition" for item in report.issues)


def test_style_lint_ignores_punctuation_ngram_noise_in_english() -> None:
    text = (
        "The thesis compares load response, comfort balance, and maintenance feasibility in a campus HVAC system. "
        "It also explains how staged control settings support stable operation during class periods.\n\n"
        "A second paragraph discusses equipment matching, schedule tuning, and monitoring feedback in practical terms. "
        "The wording is intentionally varied and should not be treated as mechanical repetition."
    )
    report = lint_thesis_style(text)
    assert not any(item.issue_type == "repetition" for item in report.issues)


def test_style_lint_blocks_user_reported_ai_redlines() -> None:
    text = (
        "围绕数字政府建设背景下县域政务服务效能提升这一主题，本文先交代选题背景、研究意义与研究思路，再说明全文的分析路径。"
        "富川瑶族自治县近年来持续推进政务服务改革，但基层办理体验仍有提升空间。"
    )
    report = lint_thesis_style(text)
    assert report.passed is False
    assert any(item.issue_type == "ai_redline_phrase" for item in report.issues)


def test_style_lint_blocks_meta_narration_opening() -> None:
    text = (
        "本文按照“背景提出、理论分析、现状观察、问题诊断、对策提出”的逻辑推进。"
        "富川瑶族自治县政务服务改革已经进入更加重视群众体验的阶段。"
    )
    report = lint_thesis_style(text)
    assert report.passed is False
    assert any(item.issue_type == "meta_narration_opening" for item in report.issues)


if __name__ == "__main__":
    test_style_lint_blocks_overlong_paragraph()
    test_style_lint_blocks_duplicate_assertions()
    test_style_lint_blocks_empty_claim_cluster()
    test_style_lint_allows_protected_topic_phrases()
    test_style_lint_allows_term_like_domain_phrases()
    test_style_lint_ignores_punctuation_ngram_noise_in_english()
    test_style_lint_blocks_user_reported_ai_redlines()
    test_style_lint_blocks_meta_narration_opening()
    print("test_style_lint_redlines: PASS")


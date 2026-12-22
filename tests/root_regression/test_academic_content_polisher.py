from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

"""论文正文润色与重复风险调整回归测试。"""

from src.core.academic_content_polisher import polish_thesis_content
from src.core.style_lint import lint_thesis_style, rewrite_thesis_style


def test_polisher_rewrites_template_opening_and_reduces_repetition() -> None:
    source = (
        "围绕建筑环境与能源应用工程毕业设计这一主题，本文先交代选题背景、研究意义与研究思路，再说明全文的分析路径。"
        "校园综合楼暖通空调系统设计需要结合桂林地区气候条件、教学空间使用规律和设备运行管理条件。"
        "校园综合楼暖通空调系统设计需要结合桂林地区气候条件、教学空间使用规律和设备运行管理条件。"
        "首先，本文说明研究背景。其次，本文分析现实问题。再次，本文讨论形成原因。"
        "最后，本文提出优化建议。综上所述，本文具有重要意义。"
    )

    result = polish_thesis_content(
        source,
        protected_terms=["建筑环境与能源应用工程", "暖通空调系统", "桂林地区"],
    )

    assert "本文先交代" not in result.text
    assert "全文的分析路径" not in result.text
    assert result.text.count("校园综合楼暖通空调系统设计需要结合") == 1
    assert result.metrics["duplicate_sentence_removed_count"] >= 1
    assert result.metrics["template_rewrite_count"] >= 1
    assert result.metrics["transition_rewrite_count"] >= 1
    assert result.metrics["similarity_risk_after"] < result.metrics["similarity_risk_before"]


def test_polisher_preserves_structural_lines_and_reference_entries() -> None:
    source = (
        "# 引言\n\n"
        "首先，校园综合楼暖通空调系统设计需要说明工程背景和运行边界。\n\n"
        "<!--TABLE_REQ:{\"title\":\"主要设备参数\"}-->\n\n"
        "[[FIGURE_1]]\n\n"
        "[1] 王强. 建筑节能设计研究[J]. 暖通空调, 2025(2): 10-16."
    )

    result = polish_thesis_content(source, protected_terms=["暖通空调系统"])

    assert "# 引言" in result.text
    assert "<!--TABLE_REQ:" in result.text
    assert "[[FIGURE_1]]" in result.text
    assert "[1] 王强. 建筑节能设计研究[J]. 暖通空调, 2025(2): 10-16." in result.text


def test_rewrite_thesis_style_uses_content_polisher_for_lint_redlines() -> None:
    source = (
        "本文按照“背景提出、理论分析、现状观察、问题诊断、对策提出”的逻辑推进。"
        "首先，校园综合楼暖通空调系统设计需要说明工程背景。其次，校园综合楼暖通空调系统设计需要说明工程背景。"
        "再次，校园综合楼暖通空调系统设计需要说明工程背景。最后，校园综合楼暖通空调系统设计需要说明工程背景。"
    )

    rewritten = rewrite_thesis_style(source)
    report = lint_thesis_style(rewritten, protected_phrases=["校园综合楼暖通空调系统设计"])

    assert "本文按照" not in rewritten
    assert report.passed is True


if __name__ == "__main__":
    test_polisher_rewrites_template_opening_and_reduces_repetition()
    test_polisher_preserves_structural_lines_and_reference_entries()
    test_rewrite_thesis_style_uses_content_polisher_for_lint_redlines()
    print("test_academic_content_polisher: PASS")

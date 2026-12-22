from src.core.style_lint import lint_thesis_style


def test_template_bridge_placeholder_is_blocked():
    report = lint_thesis_style("以下内容围绕研究背景与意义展开。")
    assert not report.passed
    assert any(item.issue_type == "ai_redline_phrase" for item in report.issues)


from src.core.style_lint import lint_thesis_style


def test_fragmented_short_paragraph_run_is_blocked():
    text = "\n\n".join(f"第{i}点提出一项措施。" for i in range(10))
    report = lint_thesis_style(text)
    assert not report.passed
    assert any(item.issue_type == "fragmented_paragraphs" for item in report.issues)


"""页面级标题与图表题注孤立风险测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from src.core.render_validator import (
    _collect_sparse_body_continuation_issues,
    _looks_like_heading_line,
)


def test_heading_detector_recognizes_common_thesis_headings() -> None:
    assert _looks_like_heading_line("一、绪论") is True
    assert _looks_like_heading_line("第3章 现状分析") is True
    assert _looks_like_heading_line("这是普通正文段落") is False


def test_sparse_body_tail_before_references_is_blocked() -> None:
    metrics = [
        {"page_number": 12, "lines": ["9", "六、完善路径", "正文较为充实"], "image_count": 0},
        {
            "page_number": 13,
            "lines": ["10", "也具有一定推广意义。", "应完善制度衔接。", "应加强监督问效。"],
            "image_count": 0,
        },
        {"page_number": 14, "lines": ["11", "参考文献", "[1] 示例文献"], "image_count": 0},
    ]
    issues = _collect_sparse_body_continuation_issues(metrics)
    assert [item["page_number"] for item in issues] == [13]


def test_sparse_page_with_figure_is_not_misclassified_as_body_tail() -> None:
    metrics = [
        {"page_number": 8, "lines": ["7", "正文"], "image_count": 0},
        {"page_number": 9, "lines": ["8", "图 3-1 运行流程"], "image_count": 1},
        {"page_number": 10, "lines": ["9", "参考文献", "[1] 示例文献"], "image_count": 0},
    ]
    assert _collect_sparse_body_continuation_issues(metrics) == []


if __name__ == "__main__":
    test_heading_detector_recognizes_common_thesis_headings()
    test_sparse_body_tail_before_references_is_blocked()
    test_sparse_page_with_figure_is_not_misclassified_as_body_tail()
    print("test_render_layout_risks: PASS")

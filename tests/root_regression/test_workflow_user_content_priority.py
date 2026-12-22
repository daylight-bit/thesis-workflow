from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

# -*- coding: utf-8 -*-
"""验证用户原文优先与参考文献年份校验逻辑。"""

from src.core.format_profiles import get_school_format_profile
from src.core.workflow import ThesisConfig, ThesisWorkflow


def main() -> None:
    workflow = ThesisWorkflow(init_generator=False)
    thesis_config = ThesisConfig(
        title="用户原文优先测试",
        topic="用户原文优先测试",
        major="行政管理",
        author="测试学生",
        student_id="TEST20260410",
        chapters=[
            {"title": "绪论"},
            {"title": "对策建议"},
        ],
        sections={
            "绪论": "这是一段旧的概括稿，不应该在正式构建时继续被优先使用。",
            "对策建议": "这是一段旧的对策概括稿。",
        },
        references=[
            "[1] 示例文献一[J]. 测试期刊, 2017(01): 1-5.",
            "[2] 示例文献二[J]. 测试期刊, 2020(02): 6-10.",
            "[3] 示例文献三[J]. 测试期刊, 2024(03): 11-15.",
        ],
        school_profile="guokai_default",
    )
    thesis_config.user_content_text = (
        "# 绪论\n"
        "## 研究背景\n"
        "这是用户直接导入的原始正文第一段。\n\n"
        "这是用户直接导入的原始正文第二段。\n\n"
        "# 对策建议\n"
        "## 优化路径\n"
        "这是用户原文中的对策段落。"
    )
    thesis_config.user_content_sections = {
        "raw_text": thesis_config.user_content_text,
        "chapters": {},
        "global_notes": [],
    }

    resolved = workflow._resolve_document_sections_for_build(thesis_config)
    assert "用户直接导入的原始正文第一段" in resolved["绪论"]
    assert "旧的概括稿" not in resolved["绪论"]
    assert "## 研究背景" in resolved["绪论"]
    assert "## 优化路径" in resolved["对策建议"]

    profile = get_school_format_profile("guokai_default")
    workflow._warn_if_references_outdated(thesis_config, profile)
    summary = getattr(thesis_config, "reference_quality_summary", {})
    assert summary["parsed_count"] == 3
    assert summary["recent_count"] == 1
    assert 0 < summary["recent_ratio"] < summary["min_recent_ratio"]

    print("test_workflow_user_content_priority: PASS")


if __name__ == "__main__":
    main()


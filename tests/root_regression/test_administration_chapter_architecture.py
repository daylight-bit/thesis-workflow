"""行政管理论文章节职责、篇幅平衡和三级目录门禁回归。"""

from __future__ import annotations

import re

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.administration_chapter_architecture import (
    AdministrationChapterArchitectureError,
    validate_administration_chapter_architecture,
)
from config.major_profiles import get_major_profile
from src.core.legacy_text_generator import ThesisGenerator
from src.core.legacy_remote_generator import GeminiThesisGenerator
import src.core.final_build_service as final_build_service
from src.core.final_build_service import FinalBuildError, ImportedSection, ImportedThesisPayload
from src.core.rule_packs import load_rule_pack
from src.core.thesis_uniqueness import extract_outline_headings
from src.core.workflow import ThesisWorkflow


RULE_PACK_PATH = "config/rule_packs/guokai_guangxi/administration_undergrad"


def _policy() -> dict:
    return load_rule_pack(RULE_PACK_PATH).constraints["chapter_architecture_policy"]


def _text(size: int, prefix: str = "本节围绕真实公开资料展开分析，") -> str:
    unit = prefix + "明确责任边界并说明证据依据。"
    text = ""
    while len(re.findall(r"[\u4e00-\u9fff]", text)) < size:
        text += unit
    return text


def _normal_markdown() -> str:
    chapters = [
        ("一、绪论", ["研究背景与意义", "国内外研究现状", "研究内容与方法", "论文结构安排"], 1500),
        ("二、制度基础与协同责任边界", ["制度依据", "责任主体", "运行边界"], 900),
        ("三、隆安县高标准农田建后管护运行现状", ["移交场景", "设施台账", "巡查流程"], 1000),
        ("四、隆安县高标准农田建后管护主要问题", ["责任衔接", "信息记录", "报修响应"], 900),
        ("五、隆安县高标准农田建后管护成因分析", ["权责因素", "资源因素", "机制因素"], 1000),
        ("六、隆安县高标准农田建后管护完善路径", ["明确责任", "完善台账", "健全反馈"], 1100),
        ("七、结论", [], 550),
    ]
    lines: list[str] = []
    for chapter_index, (chapter, subtitles, size) in enumerate(chapters):
        lines.append(f"# {chapter}")
        if not subtitles:
            lines.append(_text(size, "本文依据公开资料归纳研究发现，"))
        for subtitle_index, subtitle in enumerate(subtitles):
            lines.append(f"## {subtitle}")
            if chapter_index == 0 and subtitle_index == 0:
                lines.append("### 案例资料边界")
            focus = "协同治理与部门协同" if chapter_index in {1, 2, 3} else "公开资料与责任链条"
            lines.append(_text(max(120, size // max(1, len(subtitles))), f"本节围绕{focus}展开，"))
    return "\n".join(lines)


def _historical_failure_markdown() -> str:
    """对应导师反馈的最小失败样本：无三级标题、问题/成因过薄、概念跨章蔓延。"""
    blocks = [
        ("一、绪论", 2600),
        ("二、制度基础与协同责任边界", 1200),
        ("三、运行现状", 1600),
        ("四、主要协同堵点", 620),
        ("五、协同堵点成因分析", 640),
        ("六、协同机制完善路径", 1080),
        ("七、结论", 470),
    ]
    lines: list[str] = []
    for title, size in blocks:
        lines.append(f"# {title}")
        lines.append(_text(size, "协同治理、部门协同、建设验收、移交、台账、巡查、报修、维修、闭环、资金与农户参与反复出现，"))
    return "\n".join(lines)


def test_historical_structure_is_blocked() -> None:
    try:
        validate_administration_chapter_architecture(
            raw_text=_historical_failure_markdown(),
            policy=_policy(),
        )
    except AdministrationChapterArchitectureError as exc:
        message = str(exc)
        assert "标题层级不足" in message
        assert "主要问题" in message
        assert "成因分析" in message
        assert "概念组" in message
        return
    raise AssertionError("历史结构问题必须在写入 Word 前阻断")


def test_balanced_structure_with_third_level_heading_passes() -> None:
    report = validate_administration_chapter_architecture(
        raw_text=_normal_markdown(),
        policy=_policy(),
    )
    assert report["passed"] is True
    assert report["maximum_heading_level"] == 3
    assert report["chapter_count"] == 7
    assert report["concept_spread"] == []


def test_theory_title_without_independent_theory_subsection_is_blocked() -> None:
    markdown = _normal_markdown().replace(
        "# 二、制度基础与协同责任边界",
        "# 二、相关概念与理论基础：案例监管的制度依据与分析框架",
    )
    try:
        validate_administration_chapter_architecture(raw_text=markdown, policy=_policy())
    except AdministrationChapterArchitectureError as exc:
        message = str(exc)
        assert "标题标注“理论”" in message
        assert "没有独立的理论二级标题" in message
        return
    raise AssertionError("章节标题声称理论基础但没有理论专节时必须阻断")


def test_theory_title_with_substantive_theory_subsection_passes() -> None:
    markdown = _normal_markdown().replace(
        "# 二、制度基础与协同责任边界",
        "# 二、相关概念与理论基础：案例监管的制度依据与分析框架",
    ).replace(
        "## 制度依据",
        "## 协同治理理论及其在本文中的适用",
    )
    report = validate_administration_chapter_architecture(raw_text=markdown, policy=_policy())
    assert report["passed"] is True


def test_status_problem_and_problem_cause_combined_chapters_trigger_adaptive_warnings() -> None:
    markdown = _normal_markdown().replace(
        "# 三、隆安县高标准农田建后管护运行现状",
        "# 三、隆安县高标准农田建后管护运行现状与问题",
    ).replace(
        "# 四、隆安县高标准农田建后管护主要问题",
        "# 四、隆安县高标准农田建后管护问题及成因",
    )
    report = validate_administration_chapter_architecture(raw_text=markdown, policy=_policy())
    assert report["passed"] is True
    assert report["gate_mode"] == "adaptive"
    assert report["manual_review_recommended"] is True
    warnings = "；".join(report["warnings"])
    assert "把现状与问题合并在同一章" in warnings
    assert "把问题与成因合并在同一章" in warnings
    assert "优先按老师确认的大纲判断是否需要拆分" in warnings


def test_near_target_variation_warns_instead_of_blocking() -> None:
    markdown = _normal_markdown().replace(
        "# 二、制度基础与协同责任边界",
        _text(900, "补充案例背景资料，") + "\n# 二、制度基础与协同责任边界",
    ).replace(
        "## 运行边界",
        "### 运行边界",
    )
    report = validate_administration_chapter_architecture(raw_text=markdown, policy=_policy())
    assert report["passed"] is True
    assert report["manual_review_recommended"] is True
    warnings = "；".join(report["warnings"])
    assert "建议控制在26.0%左右" in warnings
    assert "通常建议3-4个" in warnings


def test_non_core_role_can_be_merged_when_outline_is_coherent() -> None:
    markdown = _normal_markdown()
    start = markdown.index("# 二、制度基础与协同责任边界")
    end = markdown.index("# 三、隆安县高标准农田建后管护运行现状")
    markdown = markdown[:start] + markdown[end:]
    report = validate_administration_chapter_architecture(raw_text=markdown, policy=_policy())
    assert report["passed"] is True
    warnings = "；".join(report["warnings"])
    assert "未识别到独立“制度与责任基础”章节" in warnings
    assert "结合题目类型和老师确认大纲复核" in warnings


class _CaptureClient:
    def __init__(self) -> None:
        self.prompt = ""

    def generate(self, prompt: str, *args, **kwargs) -> str:
        self.prompt = prompt
        return "已捕获"


def test_administration_generation_defaults_use_complete_logic_chain() -> None:
    expected = ["绪论", "制度", "现状", "问题", "成因", "路径", "结论"]

    profile_titles = [item["title"] for item in get_major_profile("行政管理")["chapter_structure"]]
    workflow = ThesisWorkflow.__new__(ThesisWorkflow)
    workflow_titles = [item["title"] for item in workflow._get_default_chapters("行政管理")]

    assert len(profile_titles) == 7
    assert len(workflow_titles) == 7
    for keyword, profile_title, workflow_title in zip(expected, profile_titles, workflow_titles):
        assert keyword in profile_title
        assert keyword in workflow_title
    assert all("现状与问题" not in title for title in profile_titles + workflow_titles)
    assert all("问题及成因" not in title for title in profile_titles + workflow_titles)


def test_outline_generators_do_not_request_combined_administration_chapters() -> None:
    claude_capture = _CaptureClient()
    ThesisGenerator(client=claude_capture).generate_outline("脱敏案例研究", "行政管理")
    assert "七章逻辑链" in claude_capture.prompt
    assert "不得把现状、问题、成因合并" in claude_capture.prompt

    gemini_capture = _CaptureClient()
    GeminiThesisGenerator(client=gemini_capture).generate_outline("脱敏案例研究", "行政管理")
    assert "共七章" in gemini_capture.prompt
    assert "第三章只呈现" in gemini_capture.prompt
    assert "不得把“现状—问题”或“问题—成因”合并" in gemini_capture.prompt
    assert "必须恰好5章" not in gemini_capture.prompt


def test_default_subsections_keep_status_problem_and_cause_separate() -> None:
    workflow = ThesisWorkflow.__new__(ThesisWorkflow)
    status = workflow._default_subsections_for_chapter("北流荔枝质量安全监管运行现状")
    problem = workflow._default_subsections_for_chapter("北流荔枝质量安全协同监管主要问题")
    cause = workflow._default_subsections_for_chapter("北流荔枝质量安全协同监管成因分析")
    assert all("问题" not in item and "成因" not in item for item in status)
    assert any("问题" in item for item in problem)
    assert all("现状" not in item for item in problem)
    assert any("成因" in item for item in cause)
    assert all("现状" not in item and "问题识别" not in item for item in cause)


def test_production_build_preflight_calls_architecture_guard_before_word_write() -> None:
    chapter_specs = [
        ("绪论", ["研究背景与意义", "国内外研究现状", "研究内容与方法", "论文结构安排"], 1600),
        ("县域公共设施管护制度基础与责任边界", ["制度依据", "责任主体", "责任边界"], 1100),
        ("县域公共设施管护运行现状", ["移交现状", "维护现状", "反馈现状"], 1200),
        ("县域公共设施管护主要问题", ["责任问题", "记录问题", "响应问题"], 800),
        ("县域公共设施管护成因分析", ["权责成因", "资源成因", "机制成因"], 800),
        ("县域公共设施管护完善路径", ["明确责任", "规范流程", "健全监督"], 1600),
        ("结论", [], 900),
    ]
    raw_lines: list[str] = []
    sections: list[ImportedSection] = []
    for title, subtitles, size in chapter_specs:
        content_lines: list[str] = []
        for subtitle in subtitles:
            content_lines.extend([f"## {subtitle}", _text(max(120, size // max(1, len(subtitles))))])
        if not subtitles:
            content_lines.append(_text(size))
        content = "\n".join(content_lines)
        raw_lines.extend([f"# {title}", content])
        sections.append(ImportedSection(title=title, level=1, content=content))
    raw_text = "\n".join(raw_lines)
    outline = extract_outline_headings(raw_text)
    payload = ImportedThesisPayload(
        content_source_path="architecture_regression.md",
        source_type="md",
        raw_text=raw_text,
        keywords=["基层治理", "责任机制", "县域管护"],
        body_sections=sections,
        references=[f"[{index}] 回归参考文献{index}[J]. 测试, 2025(01): 1-2." for index in range(1, 13)],
    )
    metadata = {
        "quality_profile": "production",
        "require_proposal_teacher_approval": False,
        "thesis_title": "县域公共设施管护结构回归研究",
        "major": "行政管理",
        "student_id": "architecture-regression",
        "approval": {
            "approved_title": "县域公共设施管护结构回归研究",
            "approved_outline": outline,
            "confirmed_at": "2026-08-17T12:00:00+08:00",
            "confirmation_note": "脱敏回归样本确认。",
        },
    }
    original_loader = final_build_service.load_approved_thesis_registry
    final_build_service.load_approved_thesis_registry = lambda: []
    try:
        final_build_service._validate_payload_constraints(
            payload,
            metadata=metadata,
            rule_pack=load_rule_pack(RULE_PACK_PATH),
        )
    except FinalBuildError as exc:
        assert "行政管理论文章节架构门禁未通过" in str(exc)
        assert "标题层级不足" in str(exc)
    else:
        raise AssertionError("production 构建必须在 Word 写入前调用章节架构门禁")
    finally:
        final_build_service.load_approved_thesis_registry = original_loader


if __name__ == "__main__":
    test_historical_structure_is_blocked()
    test_balanced_structure_with_third_level_heading_passes()
    test_theory_title_without_independent_theory_subsection_is_blocked()
    test_theory_title_with_substantive_theory_subsection_passes()
    test_status_problem_and_problem_cause_combined_chapters_trigger_adaptive_warnings()
    test_near_target_variation_warns_instead_of_blocking()
    test_non_core_role_can_be_merged_when_outline_is_coherent()
    test_administration_generation_defaults_use_complete_logic_chain()
    test_outline_generators_do_not_request_combined_administration_chapters()
    test_default_subsections_keep_status_problem_and_cause_separate()
    test_production_build_preflight_calls_architecture_guard_before_word_write()
    print("test_administration_chapter_architecture: PASS")

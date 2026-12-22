"""生产论文大纲的结构与具体性门禁。"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Sequence


class OutlinePolicyError(RuntimeError):
    """论文大纲不符合学校或专业生产规则时抛出。"""


DEFAULT_STANDARD_INTRO = (
    "研究背景与意义",
    "国内外研究现状",
    "研究内容与方法",
    "论文结构安排",
)
DEFAULT_GENERIC_CHAPTER_TITLES = {
    "相关概念与理论基础",
    "理论基础",
    "现状分析",
    "问题分析",
    "现状与问题分析",
    "对策与建议",
    "对策建议",
    "分析框架",
}


def _compact(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(value or "").lower())


def _split_heading(item: Any) -> tuple[int, str]:
    level_text, separator, title = str(item or "").partition(":")
    if not separator or not level_text.isdigit():
        raise OutlinePolicyError("大纲标题必须使用 extract_outline_headings 产生的层级格式")
    return int(level_text), _compact(title)


def _topic_anchors(thesis_title: str) -> List[str]:
    """提取题目中的案例或核心议题，供中间章节排除空泛标题。"""
    title = re.split(r"[———]", str(thesis_title or ""), maxsplit=1)[0]
    title = re.sub(r"^.*?(?:背景下|视角下|导向下|框架下)", "", title)
    title = re.sub(r"(?:研究|探析|路径分析|机制分析)$", "", title)
    compact = _compact(title)
    anchors: List[str] = []
    for length in (8, 6, 4):
        if len(compact) >= length:
            token = compact[:length]
            if token not in anchors:
                anchors.append(token)
    case_match = re.search(r"以(.+?)为例", str(thesis_title or ""))
    if case_match:
        case = _compact(case_match.group(1))
        for length in (6, 4, 3):
            if len(case) >= length and case[:length] not in anchors:
                anchors.append(case[:length])
    return anchors


def validate_outline_contract(
    outline_headings: Sequence[str],
    *,
    thesis_title: str,
    policy: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """验证标准绪论、二级标题密度和中间章节的题目关联性。"""
    settings = dict(policy or {})
    standard_intro = tuple(
        _compact(item)
        for item in settings.get("standard_intro_subheadings", DEFAULT_STANDARD_INTRO)
        if _compact(item)
    )
    min_second_level = int(settings.get("min_second_level_per_case_chapter", 3) or 3)
    max_second_level = int(settings.get("max_second_level_per_chapter", 4) or 4)
    generic_titles = {
        _compact(item)
        for item in settings.get("generic_chapter_titles", DEFAULT_GENERIC_CHAPTER_TITLES)
        if _compact(item)
    }

    chapters: List[Dict[str, Any]] = []
    current: Dict[str, Any] | None = None
    for raw_heading in outline_headings or []:
        level, title = _split_heading(raw_heading)
        if level == 1:
            current = {"title": title, "second_level": []}
            chapters.append(current)
        elif level == 2 and current is not None:
            current["second_level"].append(title)

    if not chapters:
        raise OutlinePolicyError("正式论文大纲缺少一级标题")
    if chapters[0]["title"] != "绪论":
        raise OutlinePolicyError("第一章必须使用标准标题“绪论”，不得添加案例副标题")
    if tuple(chapters[0]["second_level"]) != standard_intro:
        raise OutlinePolicyError(
            "绪论必须且只能包含四个标准二级标题："
            + "、".join(settings.get("standard_intro_subheadings", DEFAULT_STANDARD_INTRO))
        )

    conclusion_indexes = [index for index, chapter in enumerate(chapters) if chapter["title"] == "结论"]
    if len(conclusion_indexes) != 1 or conclusion_indexes[0] != len(chapters) - 1:
        raise OutlinePolicyError("正式论文必须以“结论”作为最后一章")

    anchors = _topic_anchors(thesis_title)
    for chapter in chapters[1:-1]:
        chapter_title = str(chapter["title"])
        second_level = list(chapter["second_level"])
        if chapter_title in generic_titles:
            raise OutlinePolicyError(f"中间章节标题过于泛化：{chapter_title}")
        if anchors and not any(anchor in chapter_title for anchor in anchors):
            raise OutlinePolicyError(
                f"中间章节标题必须紧扣论文案例或核心议题，当前标题：{chapter_title}"
            )
        if not min_second_level <= len(second_level) <= max_second_level:
            raise OutlinePolicyError(
                f"章节“{chapter_title}”的二级标题必须为 {min_second_level}-{max_second_level} 个，当前为 {len(second_level)} 个"
            )

    if len(chapters[-1]["second_level"]) > max_second_level:
        raise OutlinePolicyError(f"结论的二级标题不得超过 {max_second_level} 个")

    return {
        "passed": True,
        "chapter_count": len(chapters),
        "standard_intro": list(standard_intro),
        "topic_anchors": anchors,
        "second_level_counts": [len(chapter["second_level"]) for chapter in chapters],
    }

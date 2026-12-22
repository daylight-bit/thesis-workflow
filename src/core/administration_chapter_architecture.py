"""国开广西行政管理论文的章节职责、篇幅与概念蔓延门禁。

该门禁针对导师反馈中最容易被生成器遗漏的结构性问题：章节职责重复、
问题/成因章节过薄、绪论比例过高，以及目录只有一、二级标题。它只读取
标题和正文字符统计，不保存学生正文，也不把关键词出现一次误判为重复。
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence


class AdministrationChapterArchitectureError(ValueError):
    """行政管理论文的章节架构未达到生产门禁。"""


@dataclass(frozen=True)
class HeadingNode:
    """从 Markdown/导入文本中提取的标题节点。"""

    level: int
    title: str
    line_index: int


def _compact(value: Any) -> str:
    return re.sub(r"[\s:：()（）【】\[\]、，,.;；。·]+", "", str(value or "").strip().lower())


def _count_chinese(value: Any) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", str(value or "")))


def _heading_title(value: Any) -> str:
    text = re.sub(r"^\s*#+\s*", "", str(value or "").strip())
    return re.sub(r"\s+", " ", text).strip()


def _strip_heading_number(value: Any) -> str:
    text = _heading_title(value)
    patterns = (
        r"^第[一二三四五六七八九十百千万0-9]+章\s*",
        r"^[一二三四五六七八九十百千万0-9]+[、.．]\s*",
        r"^\d+(?:\.\d+){0,3}[、.．]?\s*",
    )
    for pattern in patterns:
        text = re.sub(pattern, "", text)
    return text.strip()


def _extract_markdown_headings(raw_text: str) -> List[HeadingNode]:
    nodes: List[HeadingNode] = []
    for index, line in enumerate(str(raw_text or "").replace("\r\n", "\n").split("\n")):
        match = re.match(r"^\s*(#{1,6})\s+(.+?)\s*$", line)
        if not match:
            continue
        nodes.append(HeadingNode(len(match.group(1)), _heading_title(match.group(2)), index))
    return nodes


def _section_values(body_sections: Iterable[Any]) -> List[tuple[str, str]]:
    result: List[tuple[str, str]] = []
    for item in body_sections or []:
        if isinstance(item, Mapping):
            title = str(item.get("title") or "").strip()
            content = str(item.get("content") or "")
        else:
            title = str(getattr(item, "title", "") or "").strip()
            content = str(getattr(item, "content", "") or "")
        if title:
            result.append((title, content))
    return result


def _is_non_body_heading(title: str, policy: Mapping[str, Any]) -> bool:
    compact = _compact(title)
    excluded = {
        _compact(item)
        for item in (policy.get("excluded_headings") or [
            "摘要", "中文摘要", "abstract", "关键词", "关键字", "keywords",
            "参考文献", "参考资料", "致谢", "谢辞", "附录",
        ])
    }
    if compact in excluded:
        return True
    return compact.startswith("参考文献") or compact.startswith("关键词")


def _role_matches(title: str, patterns: Sequence[str], exclude_patterns: Sequence[str] = ()) -> bool:
    value = _compact(_strip_heading_number(title))
    if any(re.search(str(pattern), value, flags=re.IGNORECASE) for pattern in exclude_patterns if str(pattern).strip()):
        return False
    return any(re.search(str(pattern), value, flags=re.IGNORECASE) for pattern in patterns if str(pattern).strip())


def _parse_policy_roles(policy: Mapping[str, Any]) -> List[dict]:
    configured = policy.get("chapter_roles")
    if isinstance(configured, list) and configured:
        return [dict(item) for item in configured if isinstance(item, Mapping)]
    return [
        {"name": "绪论", "patterns": [r"^绪论", r"^引言", r"^前言"]},
        {"name": "制度与责任基础", "patterns": [r"制度基础", r"责任边界", r"理论基础", r"概念与理论"]},
        {"name": "案例运行现状", "patterns": [r"运行现状", r"现状", r"基本情况", r"案例概况"]},
        {"name": "主要问题", "patterns": [r"问题", r"堵点", r"困境", r"障碍", r"不足"]},
        {"name": "成因分析", "patterns": [r"成因", r"原因", r"影响因素"]},
        {"name": "完善路径", "patterns": [r"完善", r"优化", r"路径", r"对策", r"建议"]},
        {"name": "结论", "patterns": [r"^结论", r"^结语"]},
    ]


def _chapter_nodes(nodes: Sequence[HeadingNode], body_sections: Iterable[Any], policy: Mapping[str, Any]) -> List[dict]:
    """以一级标题为章节边界，保留二、三级标题及章节正文字符数。"""
    top = [node for node in nodes if node.level == 1 and not _is_non_body_heading(node.title, policy)]
    if not top:
        # 兼容直接调用 guard 的结构化测试；正式导入通常会带 Markdown 标题。
        top = [HeadingNode(1, title, index) for index, (title, _) in enumerate(_section_values(body_sections))]
    lines = str(policy.get("_raw_text", "") or "").replace("\r\n", "\n").split("\n")
    chapters: List[dict] = []
    for index, node in enumerate(top):
        next_line = top[index + 1].line_index if index + 1 < len(top) else len(lines)
        children = [item for item in nodes if node.line_index < item.line_index < next_line and item.level == 2]
        third_level = [item for item in nodes if node.line_index < item.line_index < next_line and item.level >= 3]
        second_level_sections: List[dict] = []
        for child in children:
            following = [
                item.line_index for item in nodes
                if child.line_index < item.line_index < next_line and item.level <= 2
            ]
            child_end = min(following) if following else next_line
            child_content = "\n".join(
                line for line in lines[child.line_index + 1:child_end]
                if not re.match(r"^\s*#{1,6}\s+", line)
            )
            second_level_sections.append({
                "title": child.title,
                "body_characters": _count_chinese(child_content),
            })
        content = "\n".join(
            line for line_index, line in enumerate(lines[node.line_index + 1:next_line], start=node.line_index + 1)
            if not re.match(r"^\s*#{1,6}\s+", line)
        )
        # 直接传入 body_sections 时用其内容覆盖空的 Markdown 片段。
        if not content.strip():
            values = _section_values(body_sections)
            if index < len(values):
                content = values[index][1]
        chapters.append({
            "index": index + 1,
            "title": node.title,
            "level": node.level,
            "body_characters": _count_chinese(content),
            "second_level_count": len(children),
            "third_level_count": len(third_level),
            "second_level_titles": [item.title for item in children],
            "second_level_sections": second_level_sections,
            "content": content,
        })
    return chapters


def _concept_spread(chapters: Sequence[dict], policy: Mapping[str, Any]) -> List[dict]:
    findings: List[dict] = []
    configured = policy.get("concept_groups") or []
    for raw_group in configured:
        if not isinstance(raw_group, Mapping):
            continue
        name = str(raw_group.get("name") or "").strip()
        keywords = [str(item or "").strip() for item in (raw_group.get("keywords") or []) if str(item or "").strip()]
        minimum_hits = int(raw_group.get("minimum_distinct_hits", 2) or 2)
        spread_limit = int(raw_group.get("max_explanatory_chapters", policy.get("max_concept_chapters", 3)) or 3)
        hard_spread_limit = int(
            raw_group.get(
                "hard_max_explanatory_chapters",
                policy.get("adaptive_severity_policy", {}).get("concept_hard_max_chapters", 5),
            )
            or 5
        )
        touched: List[str] = []
        for chapter in chapters:
            text = str(chapter.get("content") or "")
            hits = sorted({word for word in keywords if word in text})
            # 只有同一章节同时出现多个概念词且有足够正文，才算概念性覆盖；
            # 单次事实引用或标题中的关键词不会触发。
            if len(hits) >= minimum_hits and _count_chinese(text) >= int(policy.get("minimum_explanatory_characters", 60) or 60):
                touched.append(str(chapter.get("title") or ""))
        if len(touched) > spread_limit:
            findings.append({
                "name": name,
                "chapters": touched,
                "chapter_count": len(touched),
                "max_explanatory_chapters": spread_limit,
                "hard_max_explanatory_chapters": max(spread_limit, hard_spread_limit),
            })
    return findings


def validate_administration_chapter_architecture(
    *,
    raw_text: str,
    body_sections: Iterable[Any] = (),
    policy: Mapping[str, Any] | None = None,
) -> dict:
    """核验行政管理 production 论文的章节角色、篇幅和重复概念分布。"""
    config = dict(policy or {})
    nodes = _extract_markdown_headings(raw_text)
    config["_raw_text"] = str(raw_text or "")
    chapters = _chapter_nodes(nodes, body_sections, config)
    errors: List[str] = []
    warnings: List[str] = []
    roles = _parse_policy_roles(config)
    adaptive = dict(config.get("adaptive_severity_policy", {}) or {})

    def add_issue(message: str, severity: str = "error") -> None:
        if str(severity or "error").strip().lower() in {"warning", "warn", "提示"}:
            warnings.append(message)
        else:
            errors.append(message)

    if not chapters:
        errors.append("正文未识别到一级章节标题，无法进行行政管理论文结构验收")
    required_level = int(config.get("required_min_heading_level", 3) or 3)
    max_level = max((node.level for node in nodes), default=0)
    if max_level < required_level:
        errors.append(f"目录/正文标题层级不足：生产论文至少需要{required_level}级标题，当前最高为{max_level}级")

    role_hits: Dict[str, List[int]] = {}
    for role in roles:
        name = str(role.get("name") or "").strip()
        patterns = [str(item or "") for item in (role.get("patterns") or [])]
        exclude_patterns = [str(item or "") for item in (role.get("exclude_patterns") or [])]
        matches = [
            chapter["index"] for chapter in chapters
            if _role_matches(chapter["title"], patterns, exclude_patterns)
        ]
        role_hits[name] = matches
        if bool(role.get("required", True)) and not matches:
            add_issue(
                f"未识别到独立“{name}”章节，请结合题目类型和老师确认大纲复核是否确有缺失",
                str(role.get("missing_severity", "error")),
            )
        if len(matches) > 1:
            add_issue(
                f"“{name}”章节出现{len(matches)}次，建议复核是否存在职责重复",
                str(adaptive.get("duplicate_role_severity", "warning")),
            )

    roles_by_chapter: Dict[int, List[str]] = {}
    for role_name, matches in role_hits.items():
        for chapter_index in matches:
            roles_by_chapter.setdefault(chapter_index, []).append(role_name)
    for chapter_index, matched_roles in roles_by_chapter.items():
        if len(matched_roles) <= 1:
            continue
        chapter_title = chapters[chapter_index - 1]["title"] if 0 < chapter_index <= len(chapters) else ""
        add_issue(
            f"第{chapter_index}章“{chapter_title}”同时承担"
            + "、".join(f"“{item}”" for item in matched_roles)
            + "，优先按老师确认的大纲判断是否需要拆分",
            str(adaptive.get("role_overlap_severity", "warning")),
        )

    combined_pairs = config.get("combined_role_pairs", config.get("forbidden_combined_role_pairs", []))
    for raw_pair in combined_pairs or []:
        if not isinstance(raw_pair, Mapping):
            continue
        pair_name = str(raw_pair.get("name") or "复合章节").strip()
        left_patterns = [str(item or "") for item in (raw_pair.get("left_patterns") or [])]
        right_patterns = [str(item or "") for item in (raw_pair.get("right_patterns") or [])]
        for chapter in chapters:
            title = _compact(_strip_heading_number(chapter["title"]))
            left_hit = any(re.search(pattern, title) for pattern in left_patterns if pattern)
            right_hit = any(re.search(pattern, title) for pattern in right_patterns if pattern)
            if left_hit and right_hit:
                add_issue(
                    f"第{chapter['index']}章“{chapter['title']}”把{pair_name}合并在同一章，建议复核逻辑链条是否清楚",
                    str(adaptive.get("combined_role_severity", "warning")),
                )

    theory_policy = config.get("theory_subsection_policy", {})
    if isinstance(theory_policy, Mapping) and bool(theory_policy.get("enabled", True)):
        trigger_patterns = [str(item or "") for item in (theory_policy.get("title_trigger_patterns") or ["理论"])]
        heading_patterns = [str(item or "") for item in (theory_policy.get("subheading_patterns") or ["理论"])]
        minimum = int(theory_policy.get("min_subsection_characters", 250) or 250)
        hard_minimum = int(theory_policy.get("hard_min_subsection_characters", 150) or 150)
        for chapter in chapters:
            chapter_title = _compact(_strip_heading_number(chapter["title"]))
            if not any(re.search(pattern, chapter_title) for pattern in trigger_patterns if pattern):
                continue
            matching_sections = [
                item for item in chapter.get("second_level_sections", [])
                if any(
                    re.search(pattern, _compact(item.get("title", "")))
                    for pattern in heading_patterns if pattern
                )
            ]
            if not matching_sections:
                errors.append(
                    f"第{chapter['index']}章标题标注“理论”，但没有独立的理论二级标题，标题与正文内容不一致"
                )
                continue
            strongest = max(int(item.get("body_characters", 0) or 0) for item in matching_sections)
            if strongest < hard_minimum:
                errors.append(
                    f"第{chapter['index']}章理论专节正文仅{strongest}字，低于基本完整性下限{hard_minimum}字"
                )
            elif strongest < minimum:
                warnings.append(
                    f"第{chapter['index']}章理论专节正文为{strongest}字，建议接近{minimum}字并强化理论在本文中的具体应用"
                )

    if chapters:
        intro_role = next((role for role in roles if str(role.get("name")) == "绪论"), None)
        intro_indices = role_hits.get("绪论", [])
        if intro_role and intro_indices and intro_indices[0] != 1:
            errors.append("绪论必须作为正文第一章")
        intro = chapters[intro_indices[0] - 1] if intro_indices else None
        total_chars = sum(int(item.get("body_characters", 0) or 0) for item in chapters)
        if intro and total_chars:
            share = float(intro["body_characters"]) / total_chars
            max_share = float(config.get("intro_max_share", 0.26) or 0.26)
            hard_max_share = float(adaptive.get("intro_hard_max_share", 0.32) or 0.32)
            intro["body_share"] = round(share, 4)
            if share > hard_max_share:
                errors.append(
                    f"绪论正文占比明显失衡：{share:.1%}，硬上限为{hard_max_share:.1%}，已挤压核心分析章节"
                )
            elif share > max_share:
                warnings.append(
                    f"绪论正文占比为{share:.1%}，建议控制在{max_share:.1%}左右；可结合题目和老师要求灵活调整"
                )

        min_second = int(config.get("min_second_level_per_chapter", 3) or 3)
        max_second = int(config.get("max_second_level_per_chapter", 4) or 4)
        hard_min_second = int(adaptive.get("hard_min_second_level_per_chapter", 2) or 2)
        hard_max_second = int(adaptive.get("hard_max_second_level_per_chapter", 6) or 6)
        exempt_second_level_indices = {
            index
            for role in roles
            if bool(role.get("second_level_exempt", False))
            for index in role_hits.get(str(role.get("name") or ""), [])
        }
        for chapter in chapters:
            if chapter["index"] in exempt_second_level_indices:
                continue
            count = int(chapter.get("second_level_count", 0) or 0)
            if count < hard_min_second or count > hard_max_second:
                errors.append(
                    f"第{chapter['index']}章“{chapter['title']}”二级标题数量为{count}，超出基本合理范围{hard_min_second}-{hard_max_second}个"
                )
            elif count < min_second or count > max_second:
                warnings.append(
                    f"第{chapter['index']}章“{chapter['title']}”二级标题数量为{count}，通常建议{min_second}-{max_second}个"
                )

        for role in roles:
            name = str(role.get("name") or "").strip()
            matches = role_hits.get(name, [])
            if not matches:
                continue
            chapter = chapters[matches[0] - 1]
            minimum = int(role.get("min_characters", config.get("default_min_chapter_characters", 0)) or 0)
            if minimum and chapter["body_characters"] < minimum:
                floor_ratio = float(role.get("hard_floor_ratio", adaptive.get("chapter_hard_floor_ratio", 0.72)) or 0.72)
                hard_minimum = max(1, int(round(minimum * floor_ratio)))
                if chapter["body_characters"] < hard_minimum:
                    errors.append(
                        f"“{name}”正文明显过薄：{chapter['body_characters']}字，低于基本下限{hard_minimum}字；建议目标约{minimum}字"
                    )
                else:
                    warnings.append(
                        f"“{name}”正文为{chapter['body_characters']}字，建议目标约{minimum}字；可按案例材料和老师要求调整"
                    )

    spread = _concept_spread(chapters, config)
    for finding in spread:
        message = (
            f"概念组“{finding['name']}”在{finding['chapter_count']}个章节中反复承担解释功能："
            + "、".join(finding["chapters"])
            + f"；通常建议不超过{finding['max_explanatory_chapters']}个章节"
        )
        if finding["chapter_count"] > finding["hard_max_explanatory_chapters"]:
            errors.append(message + "，当前已形成明显跨章重复")
        else:
            warnings.append(message + "，请结合各章功能人工复核")

    report = {
        "passed": not errors,
        "gate_mode": "adaptive",
        "manual_review_recommended": bool(warnings),
        "chapter_count": len(chapters),
        "maximum_heading_level": max_level,
        "chapters": [{key: value for key, value in chapter.items() if key != "content"} for chapter in chapters],
        "role_hits": role_hits,
        "concept_spread": spread,
        "errors": errors,
        "warnings": warnings,
        "policy": {key: value for key, value in config.items() if not str(key).startswith("_")},
    }
    if errors:
        raise AdministrationChapterArchitectureError("行政管理论文章节架构门禁未通过：" + "；".join(errors))
    return report

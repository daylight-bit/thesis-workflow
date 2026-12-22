"""按专业检查论文内容闭环，同时保留老师已确认大纲的合理弹性。"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Sequence


ORIGINAL_DATA_METHODS = (
    "问卷调查法",
    "问卷调查",
    "访谈法",
    "访谈",
    "实地调研法",
    "实地调研",
    "临床观察法",
    "临床观察",
    "对照实验法",
    "对照实验",
    "随机对照",
    "数值模拟法",
    "数值模拟",
    "实验分析法",
    "实验分析",
    "满意度调查",
)

PROBLEM_HEADING_TERMS = ("问题", "困境", "不足", "障碍", "风险", "难点")
RESPONSE_HEADING_TERMS = ("对策", "路径", "措施", "完善", "优化", "解决", "建议")
LITERARY_ANALYSIS_TERMS = (
    "作品", "文本", "诗", "词", "小说", "散文", "意象", "人物", "叙事",
    "语言", "修辞", "审美", "象征", "主题", "艺术", "文体", "章法",
)
REPORT_STYLE_HEADING_TERMS = ("研究现状", "现存问题", "存在问题", "对策建议", "优化措施")
ENGINEERING_OVERVIEW_TERMS = ("工程概况", "项目概况", "管理实践", "管理现状", "施工概况", "施工管理场景分析")
ENGINEERING_MAJORS = {"土木工程", "工程管理", "水利水电工程"}
ENGINEERING_CASE_MARKERS = ("工程", "项目", "产业园区", "住宅", "枢纽", "水库", "灌区")
CONTRACT_CASE_TERMS = ("标段", "合同条款", "合同签订", "合同履行", "合同变更", "工程结算", "索赔")
LARGE_WATER_PROJECT_TERMS = ("投资规模", "标段", "技术复杂", "建设周期", "参建单位", "枢纽等级")
SMALL_IRRIGATION_CONTEXT_TERMS = ("分布分散", "地形复杂", "施工队伍", "材料运输", "点多面广", "施工成本")


def _normalize_major(major: str) -> str:
    text = str(major or "").strip()
    if text.startswith("汉语言文学"):
        return "汉语言文学"
    return text


def _section_value(section: Any, key: str) -> str:
    if isinstance(section, Mapping):
        return str(section.get(key, "") or "")
    return str(getattr(section, key, "") or "")


def _collect_headings(raw_text: str, body_sections: Iterable[Any]) -> list[str]:
    headings: list[str] = []
    for section in body_sections or []:
        title = _section_value(section, "title").strip()
        if title and title not in headings:
            headings.append(title)
    for line in str(raw_text or "").splitlines():
        matched = re.match(r"^#{1,6}\s+(.+?)\s*$", line.strip())
        if matched:
            title = matched.group(1).strip()
            if title and title not in headings:
                headings.append(title)
    return headings


def _declared_methods(raw_text: str, metadata: Mapping[str, Any]) -> list[str]:
    declared = metadata.get("declared_research_methods", [])
    if isinstance(declared, str):
        values = re.split(r"[、,，;；\s]+", declared)
    elif isinstance(declared, Sequence):
        values = [str(item or "") for item in declared]
    else:
        values = []
    result = [item.strip() for item in values if item.strip()]

    # 兼容旧任务：只在明确表述“本文采用/研究方法包括”的语句中识别，
    # 不把文献综述里提到的他人方法误认为本研究方法。
    for sentence in re.split(r"[。；;\n]", str(raw_text or "")):
        if not re.search(r"本文(?:采用|运用|使用)|本研究(?:采用|运用|使用)|研究方法(?:包括|主要有|为)", sentence):
            continue
        for method in ORIGINAL_DATA_METHODS + (
            "文献研究法", "政策文本分析法", "案例分析法", "比较分析法",
            "规范分析法", "文本细读法", "作品比较分析法", "工程案例分析法",
            "施工过程分析法", "项目过程分析法",
        ):
            if method in sentence and method not in result:
                result.append(method)
    return result


def _verified_evidence_item(item: Any) -> bool:
    if isinstance(item, (str, Path)):
        raw = str(item or "").strip()
        return bool(raw and Path(raw).expanduser().exists())
    if not isinstance(item, Mapping):
        return False
    path = str(item.get("path", "") or "").strip()
    if path and Path(path).expanduser().exists():
        return True
    verified = bool(item.get("verified", False))
    fingerprint = str(item.get("sha256") or item.get("artifact_hash") or "").strip()
    return bool(verified and len(fingerprint) >= 12)


def _method_has_evidence(method: str, metadata: Mapping[str, Any]) -> bool:
    method_evidence = metadata.get("method_evidence", {})
    candidates: list[Any] = []
    if isinstance(method_evidence, Mapping):
        for key, value in method_evidence.items():
            if str(key or "") in method or method in str(key or ""):
                candidates.extend(value if isinstance(value, list) else [value])
    materials = metadata.get("research_materials", [])
    if isinstance(materials, list):
        for item in materials:
            if not isinstance(item, Mapping):
                continue
            label = str(item.get("method") or item.get("type") or "")
            if label in method or method in label:
                candidates.append(item)
    return any(_verified_evidence_item(item) for item in candidates)


def _case_text_from_title(title: str) -> str:
    matched = re.search(r"[—-]{1,2}\s*以(.+?)为例\s*$", str(title or "").strip())
    if matched:
        return matched.group(1).strip()
    # 部分老师已确认的工程题目直接把具体水库/项目写入题名，未使用“以……为例”后缀；
    # 只要同时包含地域性工程对象和工程管理研究词，即视为具体案例，不强制改题。
    value = str(title or "").strip()
    if re.search(r"(?:[\u4e00-\u9fff]{2,}(?:市|县|区|镇)).{0,20}(?:水库|枢纽|工程|项目)", value):
        return value
    return ""


def _distinct_case_anchors(case_text: str) -> list[str]:
    anchors = re.findall(
        r"[\u4e00-\u9fff]{2,16}(?:自治县|县|区|市|镇|街道|村|社区|产业园区|园区|工程|项目|住宅)",
        str(case_text or ""),
    )
    if not anchors:
        anchors = [item for item in re.split(r"[，、\s]+", str(case_text or "")) if len(item) >= 4]
    return sorted(set(anchors), key=len, reverse=True)


def _has_verified_collection(metadata: Mapping[str, Any], key: str) -> bool:
    value = metadata.get(key, [])
    items = value if isinstance(value, list) else [value]
    return any(_verified_evidence_item(item) for item in items)


def _issue(code: str, message: str, *, severity: str, policy: Mapping[str, Any]) -> dict[str, str]:
    overrides = dict(policy.get("severity_overrides", {}) or {})
    effective = str(overrides.get(code, severity) or severity).strip().lower()
    if effective not in {"blocker", "warning"}:
        effective = severity
    return {"code": code, "severity": effective, "message": message}


def _law_principle_errors(text: str) -> list[str]:
    failures: list[str] = []
    for sentence in re.split(r"[。！？!?\n]", str(text or "")):
        compact = re.sub(r"\s+", "", sentence)
        if "工伤" not in compact:
            continue
        if any(negation in compact for negation in ("不应", "不能", "并非", "不以", "无过错责任")):
            continue
        if re.search(r"(?:按照|依据|根据).{0,10}过错(?:程度)?.{0,12}(?:确定|划分|承担).{0,8}(?:赔偿|责任)", compact):
            failures.append(sentence.strip())
    return failures


def validate_major_content_quality(
    *,
    major: str,
    thesis_title: str,
    raw_text: str,
    body_sections: Iterable[Any],
    metadata: Mapping[str, Any] | None = None,
    policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """返回分专业内容报告；明显事实/结构错误阻断，轻微偏离只警告。"""
    active_metadata = dict(metadata or {})
    active_policy = dict(policy or {})
    normalized_major = _normalize_major(major)
    sections = list(body_sections or [])
    headings = _collect_headings(raw_text, sections)
    visible_text = "\n".join(
        [str(raw_text or "")]
        + [_section_value(item, "title") + "\n" + _section_value(item, "content") for item in sections]
    )
    issues: list[dict[str, str]] = []

    declared_methods = _declared_methods(visible_text, active_metadata)
    unsupported_methods = [
        method for method in declared_methods
        if any(token in method or method in token for token in ORIGINAL_DATA_METHODS)
        and not _method_has_evidence(method, active_metadata)
    ]
    if unsupported_methods:
        issues.append(_issue(
            "method_evidence_missing",
            "声明使用问卷、访谈、实地调研、临床观察、实验或模拟，但任务包没有可核验原始材料："
            + "、".join(unsupported_methods),
            severity="blocker",
            policy=active_policy,
        ))

    has_problem_heading = any(any(term in heading for term in PROBLEM_HEADING_TERMS) for heading in headings)
    has_response_heading = any(any(term in heading for term in RESPONSE_HEADING_TERMS) for heading in headings)
    if has_problem_heading and not has_response_heading:
        issues.append(_issue(
            "problem_response_chain_missing",
            "正文提出了问题或困境，但没有形成对应的解决、完善或优化路径章节。",
            severity="blocker",
            policy=active_policy,
        ))

    if normalized_major == "法学":
        case_method_declared = any("案例分析" in method for method in declared_methods)
        compare_method_declared = any("比较" in method for method in declared_methods)
        has_case_in_text = bool(re.search(r"(?:指导性案例第\d+号|典型案例|\(20\d{2}\).{0,24}号|（20\d{2}）.{0,24}号)", visible_text))
        if case_method_declared and not (has_case_in_text or _has_verified_collection(active_metadata, "case_evidence")):
            issues.append(_issue(
                "law_case_method_not_implemented",
                "开题或正文声明案例分析法，但没有案号、权威典型案例或已核验案例材料。",
                severity="blocker",
                policy=active_policy,
            ))
        has_comparison = bool(re.search(r"(?:域外|比较法|美国|德国|日本|英国|欧盟|法国).{0,30}(?:法律|制度|规则|判例)", visible_text))
        if compare_method_declared and not (has_comparison or _has_verified_collection(active_metadata, "comparative_sources")):
            issues.append(_issue(
                "law_comparative_method_not_implemented",
                "开题或正文声明比较分析法，但没有明确比较法域及可核验规范来源。",
                severity="blocker",
                policy=active_policy,
            ))
        principle_errors = _law_principle_errors(visible_text)
        if principle_errors:
            issues.append(_issue(
                "law_current_principle_conflict",
                "正文把工伤保险责任错误建立在过错程度上，与无过错责任原则冲突。",
                severity="blocker",
                policy=active_policy,
            ))

    if normalized_major == "汉语言文学":
        core_headings = [
            heading for heading in headings
            if not re.search(r"绪论|引言|前言|结论|结语|参考文献|摘要", heading)
        ]
        literary_heading_count = sum(
            1 for heading in core_headings if any(term in heading for term in LITERARY_ANALYSIS_TERMS)
        )
        report_style_count = sum(
            1 for heading in core_headings if any(term in heading for term in REPORT_STYLE_HEADING_TERMS)
        )
        if report_style_count >= 2 and literary_heading_count == 0:
            issues.append(_issue(
                "literature_report_template_misuse",
                "文学论文核心章节仍是“现状—问题—对策”报告模板，没有作品、人物、意象、叙事或审美分析。",
                severity="blocker",
                policy=active_policy,
            ))
        elif literary_heading_count < 2:
            issues.append(_issue(
                "literature_text_analysis_thin",
                "文学论文的作品细读型核心标题偏少，请复核文本、意象、人物、叙事或审美分析是否充分。",
                severity="warning",
                policy=active_policy,
            ))

    if normalized_major in ENGINEERING_MAJORS:
        case_text = _case_text_from_title(thesis_title)
        if not case_text or not any(term in case_text for term in ENGINEERING_CASE_MARKERS):
            issues.append(_issue(
                "engineering_case_not_specific",
                "工程类题目必须落实到可核验的具体工程、枢纽、水库或建设项目。",
                severity="blocker",
                policy=active_policy,
            ))
        else:
            anchors = _distinct_case_anchors(case_text)
            if not any(anchor in visible_text for anchor in anchors):
                issues.append(_issue(
                    "engineering_case_body_mismatch",
                    "题目中的案例工程没有在正文中得到实际分析。",
                    severity="blocker",
                    policy=active_policy,
                ))
        if not any(any(term in heading for term in ENGINEERING_OVERVIEW_TERMS) for heading in headings):
            issues.append(_issue(
                "engineering_overview_missing",
                "正文缺少案例工程/项目概况与管理实践，无法证明问题来自该工程。",
                severity="blocker",
                policy=active_policy,
            ))
        if not has_problem_heading:
            issues.append(_issue(
                "engineering_problem_chapter_missing",
                "正文缺少案例工程的具体问题章节。",
                severity="blocker",
                policy=active_policy,
            ))
        if not has_response_heading:
            issues.append(_issue(
                "engineering_response_chapter_missing",
                "正文缺少与工程问题逐项对应的优化措施章节。",
                severity="blocker",
                policy=active_policy,
            ))
        has_theory_or_standard = any("理论" in heading or "规范" in heading or "标准" in heading for heading in headings)
        has_project_characteristics = any("工程特点" in heading or "项目特性" in heading or "施工特点" in heading for heading in headings)
        if not (has_theory_or_standard and has_project_characteristics):
            issues.append(_issue(
                "engineering_theory_characteristics_incomplete",
                "理论/规范与案例工程特点的衔接不够明确；若老师已确认其他结构，可保留为人工复核项。",
                severity="warning",
                policy=active_policy,
            ))

        if "合同" in thesis_title:
            contract_case_term_count = sum(1 for term in CONTRACT_CASE_TERMS if term in visible_text)
            if contract_case_term_count < 2:
                issues.append(_issue(
                    "engineering_contract_case_thin",
                    "合同管理论文必须落到具体标段、合同条款、签订履行、变更结算或索赔场景，不能只泛述整体情况。",
                    severity="blocker",
                    policy=active_policy,
                ))

        has_case_evidence = _has_verified_collection(active_metadata, "engineering_case_evidence")
        has_case_detail = bool(re.search(r"(?:具体工程|典型标段|合同编号|项目名称|工程编号)", visible_text))
        if not has_case_evidence and not has_case_detail:
            issues.append(_issue(
                "engineering_case_detail_thin",
                "尚未登记具体项目/标段材料，需复核案例分析是否仍停留在项目名称和概况层面。",
                severity="warning",
                policy=active_policy,
            ))

        if normalized_major == "水利水电工程":
            if any(term in thesis_title for term in ("大型", "枢纽", "大藤峡")):
                matched_terms = [term for term in LARGE_WATER_PROJECT_TERMS if term in visible_text]
                if len(matched_terms) < 2:
                    issues.append(_issue(
                        "large_water_project_context_thin",
                        "大型水利枢纽研究应结合投资规模、标段数量、技术复杂性、建设周期或参建单位等特征，避免套用小型水利工程背景。",
                        severity="warning",
                        policy=active_policy,
                    ))
            if "小型农田水利" in thesis_title:
                matched_terms = [term for term in SMALL_IRRIGATION_CONTEXT_TERMS if term in visible_text]
                if len(matched_terms) < 2:
                    issues.append(_issue(
                        "small_irrigation_context_thin",
                        "小型农田水利工程应结合点多面广、分布分散、地形、施工队伍和材料运输等本地施工特征提出可操作措施。",
                        severity="warning",
                        policy=active_policy,
                    ))

    blockers = [item for item in issues if item["severity"] == "blocker"]
    warnings = [item for item in issues if item["severity"] == "warning"]
    return {
        "schema_version": 1,
        "major": normalized_major,
        "passed": not blockers,
        "declared_research_methods": declared_methods,
        "heading_count": len(headings),
        "headings": headings,
        "blockers": blockers,
        "warnings": warnings,
        "adaptive_gate": {
            "hard_block_scope": "明显事实错误、方法无材料、专业结构缺失和题目正文矛盾",
            "warning_scope": "轻微章节差异、分析密度偏薄或老师可确认的结构变化",
        },
    }

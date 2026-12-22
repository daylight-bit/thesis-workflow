"""会计学论文的内容质量检查。

该模块只检查能从任务包和正文直接判断的内容闭环，不替代财务数据真实性核验，
也不把会计样稿中的个人信息、原句和数据带入新任务。
"""

from __future__ import annotations

from datetime import date
import re
from typing import Any, Iterable, Mapping, Sequence


_DEFAULT_ALLOWED_METHODS = (
    "文献研究法", "案例分析法", "财务指标分析法", "财务分析法",
    "比率分析法", "趋势分析法", "比较分析法", "营运资金分析法",
    "杜邦分析法", "EVA分析法",
)
_ORIGINAL_DATA_METHODS = ("问卷调查法", "问卷调查", "访谈法", "访谈", "实地调研法", "调查分析法")
_FINANCIAL_TERMS = (
    "营业收入", "净利润", "资产总额", "资产负债率", "流动资产", "流动负债",
    "应收账款", "存货", "经营活动现金流", "营业成本", "研发投入", "营运资金",
)
_UNIT_PATTERN = re.compile(r"(?:单位|计量单位|金额单位)\s*[:：]\s*(?:人民币)?\s*(?:元|万元|亿元|千元|%|百分比)")
_YEAR_PATTERN = re.compile(r"20\d{2}")
_TABLE_PATTERN = re.compile(r"表\s*\d+(?:[-—]\d+)?")
_SOURCE_PATTERN = re.compile(r"(?:资料|数据|信息)来源\s*[:：]", re.IGNORECASE)
_OVERCLAIM_TERMS = ("证明", "说明制度有效", "成功实现", "显著提升", "利益输送", "违规", "盈余管理")


def _text_from_sections(raw_text: str, body_sections: Iterable[Any]) -> str:
    sections = list(body_sections or [])
    # final_build_service 同时保留 raw_text 和拆分后的章节；优先使用章节内容，
    # 避免同一张表被输入层复制一次后被误判为“表题重复”。
    parts = [] if sections else [str(raw_text or "")]
    for section in sections:
        if isinstance(section, Mapping):
            parts.extend((str(section.get("title", "") or ""), str(section.get("content", "") or "")))
        else:
            parts.extend((str(getattr(section, "title", "") or ""), str(getattr(section, "content", "") or "")))
    return "\n".join(parts)


def _issue(code: str, message: str, *, severity: str = "blocker", policy: Mapping[str, Any]) -> dict[str, str]:
    overrides = policy.get("severity_overrides", {})
    if isinstance(overrides, Mapping):
        severity = str(overrides.get(code, severity) or severity).strip().lower()
    if severity not in {"blocker", "warning"}:
        severity = "blocker"
    return {"code": code, "severity": severity, "message": message}


def _metadata_methods(metadata: Mapping[str, Any]) -> list[str]:
    raw = metadata.get("declared_research_methods", [])
    if isinstance(raw, str):
        values: Sequence[Any] = re.split(r"[、,，;；\s]+", raw)
    elif isinstance(raw, Sequence):
        values = raw
    else:
        values = []
    return [str(item or "").strip() for item in values if str(item or "").strip()]


def _verified_source_count(metadata: Mapping[str, Any]) -> int:
    records = metadata.get("source_evidence", metadata.get("sources", []))
    if not isinstance(records, list):
        return 0
    count = 0
    for item in records:
        if isinstance(item, Mapping):
            title = str(item.get("title") or item.get("source_title") or "").strip()
            url = str(item.get("url") or item.get("source_url") or "").strip()
            excerpt = str(item.get("source_excerpt") or item.get("excerpt") or item.get("原文摘录") or "").strip()
            if title and (url or excerpt):
                count += 1
        elif str(item or "").strip():
            count += 1
    return count


def _table_count(metadata: Mapping[str, Any], text: str) -> int:
    explicit = metadata.get("financial_tables") or metadata.get("tables")
    if isinstance(explicit, list) and explicit:
        return len(explicit)
    manifest = metadata.get("source_manifest")
    if isinstance(manifest, Mapping):
        value = manifest.get("table_count")
        if isinstance(value, int) and value > 0:
            return value
    return len(set(_TABLE_PATTERN.findall(text)))


def _entity_from_scope_or_title(title: str, metadata: Mapping[str, Any]) -> str:
    scope = metadata.get("research_scope")
    if isinstance(scope, Mapping):
        entity = str(scope.get("entity_name") or scope.get("entity") or "").strip()
        if entity:
            return entity
    matched = re.search(r"以\s*(.+?)\s*为例", str(title or ""))
    if matched:
        return matched.group(1).strip(" ，、")
    # 会计题目没有统一的“以……为例”格式，但企业名称通常带有企业主体词。
    matched = re.search(r"([\u4e00-\u9fffA-Za-z0-9]{2,30}(?:公司|集团|股份|银行|证券|通讯|科技|药业|能源|汽车))", title)
    return matched.group(1) if matched else ""


def validate_accounting_content_quality(
    *,
    thesis_title: str,
    raw_text: str,
    body_sections: Iterable[Any],
    metadata: Mapping[str, Any] | None = None,
    policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """检查会计论文是否形成“真实企业—财务数据—指标分析—来源”闭环。"""
    active_metadata = dict(metadata or {})
    active_policy = dict(policy or {})
    text = _text_from_sections(raw_text, body_sections)
    compact = re.sub(r"\s+", "", text)
    blockers: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    entity = _entity_from_scope_or_title(thesis_title, active_metadata)
    require_entity = bool(active_policy.get("require_named_entity", True))
    if require_entity and not entity:
        blockers.append(_issue("named_entity_missing", "题目未落实到可核验的具体企业或真实研究对象。", policy=active_policy))
    elif bool(active_policy.get("require_entity_in_body", True)) and entity and entity not in compact:
        blockers.append(_issue("entity_missing_in_body", f"研究对象“{entity}”未在正文中实际出现。", policy=active_policy))

    table_count = _table_count(active_metadata, text)
    financial_term_hits = [term for term in _FINANCIAL_TERMS if term in compact]
    if bool(active_policy.get("require_financial_data_tables", True)) and table_count == 0:
        blockers.append(_issue("financial_table_missing", "正文缺少财务数据表，不能支撑会计学的指标分析。", policy=active_policy))
    elif table_count and not financial_term_hits:
        blockers.append(_issue("financial_metrics_missing", "已有表格但未出现营业收入、净利润、资产负债率等财务指标。", policy=active_policy))

    years = sorted({int(item) for item in _YEAR_PATTERN.findall(text)})
    min_years = int(active_policy.get("minimum_distinct_data_years", 4) or 4)
    if len(years) < min_years:
        blockers.append(_issue("financial_years_insufficient", f"财务数据年份不足，至少需要 {min_years} 个不同年度。", policy=active_policy))
    latest_year = max(years) if years else None
    current_year = date.today().year
    latest_offset = int(active_policy.get("minimum_latest_year_offset", -2) or -2)
    if latest_year is not None and latest_year < current_year + latest_offset:
        warnings.append(_issue("financial_data_needs_update", f"最新财务数据为 {latest_year} 年，建议更新到近五年数据。", severity="warning", policy=active_policy))

    if bool(active_policy.get("require_table_units_and_years", True)) and table_count:
        if not years:
            blockers.append(_issue("table_year_missing", "财务数据表未标明数据年度。", policy=active_policy))
        if not _UNIT_PATTERN.search(text):
            blockers.append(_issue("table_unit_missing", "财务数据表未标明金额单位或计量口径。", policy=active_policy))
    source_line_count = len(_SOURCE_PATTERN.findall(text))
    if bool(active_policy.get("require_table_source_lines", True)) and table_count and source_line_count == 0:
        blockers.append(_issue("table_source_missing", "财务数据表缺少“资料来源/数据来源”说明。", policy=active_policy))
    if bool(active_policy.get("require_reference_data_source", True)) and _verified_source_count(active_metadata) == 0:
        blockers.append(_issue("financial_source_cards_missing", "未提供能支撑财务数据的来源卡或公开来源记录。", policy=active_policy))

    allowed_methods = tuple(active_policy.get("allowed_financial_methods") or _DEFAULT_ALLOWED_METHODS)
    declared_methods = _metadata_methods(active_metadata)
    if not declared_methods:
        declared_methods = [method for method in allowed_methods if method in compact]
    if bool(active_policy.get("require_financial_analysis_method", True)) and not any(
        any(method in declared or declared in method for method in allowed_methods) for declared in declared_methods
    ):
        blockers.append(_issue("financial_method_missing", "未明确采用财务指标、比率、趋势或比较等与题目匹配的分析方法。", policy=active_policy))

    unsupported = [method for method in declared_methods if any(token in method for token in _ORIGINAL_DATA_METHODS)]
    if unsupported:
        evidence = active_metadata.get("method_evidence", {})
        has_evidence = isinstance(evidence, Mapping) and any(evidence.get(method) for method in unsupported)
        if not has_evidence:
            blockers.append(_issue("original_data_method_without_evidence", "声明了问卷、访谈或调查方法，但未提供真实原始材料：" + "、".join(unsupported), policy=active_policy))

    metric_errors: list[dict[str, str]] = []
    for wrong, correct in dict(active_policy.get("prohibited_metric_terms", {}) or {}).items():
        if wrong in compact:
            metric_errors.append({"term": wrong, "replacement": str(correct)})
    if metric_errors:
        blockers.append(_issue("metric_term_error", "发现不规范财务指标名称：" + "；".join(f"{item['term']}应为{item['replacement']}" for item in metric_errors), policy=active_policy))

    alias_conflicts: list[str] = []
    for group in active_policy.get("subject_alias_conflicts", []) or []:
        if not isinstance(group, Mapping):
            continue
        aliases = [str(item or "") for item in group.get("aliases", []) if str(item or "")]
        present = [item for item in aliases if item in compact]
        relationships = [str(item or "") for item in group.get("relationship_terms", []) if str(item or "")]
        if len(present) >= 2 and not any(term in compact for term in relationships):
            alias_conflicts.append("、".join(present))
    if alias_conflicts:
        blockers.append(_issue("subject_alias_conflict", "企业主体名称混用且未说明历史沿革或借壳关系：" + "；".join(alias_conflicts), policy=active_policy))

    overclaims = [term for term in _OVERCLAIM_TERMS if term in compact]
    if overclaims:
        # 没有审计报告、监管公告或来源卡时，不把作者推断升级为事实，交给人工复核。
        evidence_terms = ("审计报告", "监管公告", "处罚决定", "证监会", "来源卡")
        if not any(term in compact for term in evidence_terms) and _verified_source_count(active_metadata) < 2:
            warnings.append(_issue("accounting_overclaim_without_evidence", "发现可能把财务指标变化直接写成确定性结论的表述：" + "、".join(overclaims) + "；请补充证据或改为审慎推断。", severity="warning", policy=active_policy))

    if table_count and financial_term_hits:
        interpretation_markers = ("分析", "表明", "原因", "趋势", "说明", "指标")
        if not any(marker in compact for marker in interpretation_markers):
            warnings.append(_issue("accounting_table_not_interpreted", "财务数据表已提供，但正文尚未出现对应指标解释段落。", severity="warning", policy=active_policy))

    table_numbers = _TABLE_PATTERN.findall(text)
    duplicates = sorted({number for number in table_numbers if table_numbers.count(number) > 1})
    if duplicates:
        blockers.append(_issue("duplicate_table_caption", "表题编号重复：" + "、".join(duplicates), policy=active_policy))

    return {
        "passed": not any(item["severity"] == "blocker" for item in blockers),
        "blockers": blockers,
        "warnings": warnings,
        "detected_entity": entity,
        "data_years": years,
        "latest_data_year": latest_year,
        "table_count": table_count,
        "source_line_count": source_line_count,
        "source_card_count": _verified_source_count(active_metadata),
        "metric_errors": metric_errors,
        "declared_methods": declared_methods,
    }

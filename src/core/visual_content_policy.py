"""论文图表、流程图和程序框图的条件性需求计划与交付验收。"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping

from docx import Document

from .media_footnote_verifier import CAPTION_PATTERN, inspect_media_and_footnotes


FIGURE_PATTERN = re.compile(r"<!--FIGURE_REQ:(.*?)-->", flags=re.DOTALL)
TABLE_PATTERN = re.compile(r"<!--TABLE_REQ:(.*?)-->", flags=re.DOTALL)

DATA_CHART_TYPES = {"bar", "bar_chart", "line", "line_chart", "pie", "pie_chart"}
DIAGRAM_TYPES = {
    "flow", "flow_chart", "program_flowchart", "structure", "structure_chart",
    "system_function_diagram", "architecture_diagram", "er_diagram",
}

# 只对文字已经明确声称存在某种可视化的情况自动触发，避免给纯理论论文硬塞装饰图。
EXPLICIT_VISUAL_TRIGGERS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("program_flowchart", r"程序框图|程序流程图", ("program_flowchart", "flow_chart", "flow")),
    ("system_function_diagram", r"系统功能(?:结构)?图", ("system_function_diagram", "structure_chart", "structure")),
    ("er_diagram", r"(?:E\s*[-－—]?\s*R|ER)\s*图", ("er_diagram",)),
    ("architecture_diagram", r"系统架构图|技术架构图", ("architecture_diagram", "structure_chart", "structure")),
    (
        "flow_chart",
        r"(?:护理|业务|审批|报修|处置|监管|施工|招投标|合同|随访|出院|操作|工作|服务)流程图",
        ("flow_chart", "flow", "program_flowchart"),
    ),
    ("structure_chart", r"机制框架图|协同机制图|组织结构图|责任结构图", ("structure_chart", "structure")),
    ("figure_reference", r"(?:如|见)图\s*\d+(?:[-－.]\d+)*", ("*figure",)),
    ("table_reference", r"(?:如|见)表\s*\d+(?:[-－.]\d+)*", ("*table",)),
)

class VisualContentPolicyError(RuntimeError):
    """应有图表缺失、图表来源不清或渲染结果不完整。"""


def _compact(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def _as_mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _parse_markers(raw_text: str) -> tuple[list[dict[str, Any]], list[str]]:
    items: list[dict[str, Any]] = []
    failures: list[str] = []
    marker_specs = (("figure", FIGURE_PATTERN), ("table", TABLE_PATTERN))
    for kind, pattern in marker_specs:
        for index, matched in enumerate(pattern.finditer(str(raw_text or "")), start=1):
            try:
                payload = json.loads(matched.group(1).strip())
            except (TypeError, ValueError):
                failures.append(f"第{index}个{kind}需求标记不是有效 JSON")
                continue
            if not isinstance(payload, Mapping):
                failures.append(f"第{index}个{kind}需求标记必须是 JSON 对象")
                continue
            item = dict(payload)
            title = str(item.get("title") or "").strip()
            if len(title) < 4:
                failures.append(f"第{index}个{kind}需求缺少具体标题")
            item.update({
                "kind": kind,
                "title": title,
                "type": str(item.get("type") or ("table" if kind == "table" else "")).strip().lower(),
                "source": str(item.get("source") or "").strip(),
                "source_refs": [
                    str(value or "").strip()
                    for value in _as_list(item.get("source_refs") or item.get("data_source_refs"))
                    if str(value or "").strip()
                ],
                "marker_start": matched.start(),
            })
            items.append(item)
    return items, failures


def _source_lookup(records: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    lookup: dict[str, Mapping[str, Any]] = {}
    for index, raw in enumerate(records, start=1):
        if not isinstance(raw, Mapping):
            continue
        aliases = {
            str(index), f"S{index:02d}", f"S{index}",
            str(raw.get("id") or "").strip(),
            str(raw.get("source_id") or "").strip(),
            str(raw.get("evidence_id") or "").strip(),
        }
        reference_numbers = raw.get("reference_numbers")
        if isinstance(reference_numbers, int):
            reference_numbers = [reference_numbers]
        for number in _as_list(reference_numbers):
            if str(number or "").strip():
                aliases.update({str(number).strip(), f"R{number}", f"[{number}]"})
        for alias in aliases:
            if alias:
                lookup[alias.upper()] = raw
    return lookup


def _numeric_tokens(value: Any) -> list[str]:
    if isinstance(value, Mapping):
        values: list[Any] = []
        for item in value.values():
            values.extend(_numeric_tokens(item))
        return [str(item) for item in values]
    if isinstance(value, (list, tuple)):
        values = []
        for item in value:
            values.extend(_numeric_tokens(item))
        return [str(item) for item in values]
    return re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?%?", str(value or ""))


def _validate_marker_sources(
    item: Mapping[str, Any],
    *,
    source_lookup: Mapping[str, Mapping[str, Any]],
    clean_body_text: str,
) -> list[str]:
    title = str(item.get("title") or "未命名图表")
    failures: list[str] = []
    source = str(item.get("source") or "").strip()
    refs = [str(value or "").strip() for value in _as_list(item.get("source_refs")) if str(value or "").strip()]
    if not source:
        failures.append(f"“{title}”缺少将在 Word 中显示的数据/整理来源")
    if not refs:
        failures.append(f"“{title}”缺少 source_refs/data_source_refs，无法追溯到真实来源卡")
        return failures
    unresolved = [ref for ref in refs if ref.upper() not in source_lookup]
    if unresolved:
        failures.append(f"“{title}”引用了不存在的来源卡：{'、'.join(unresolved)}")
        return failures

    linked_records = [source_lookup[ref.upper()] for ref in refs]
    source_text = _compact("\n".join(
        str(record.get("source_quote") or "") + "\n" + str(record.get("body_anchor") or "")
        for record in linked_records
    ))
    kind = str(item.get("kind") or "")
    visual_type = str(item.get("type") or "").lower()
    if kind == "figure" and visual_type in DATA_CHART_TYPES:
        tokens = _numeric_tokens(item.get("data"))
        missing = [token for token in tokens if _compact(token) not in source_text]
        if missing:
            failures.append(f"“{title}”中的数值未在所绑定来源卡原文中命中：{'、'.join(sorted(set(missing)))}")
    elif kind == "table":
        tokens = _numeric_tokens({"headers": item.get("headers"), "rows": item.get("rows")})
        missing = [token for token in tokens if _compact(token) not in source_text]
        if missing:
            failures.append(f"“{title}”表格数值未在所绑定来源卡原文中命中：{'、'.join(sorted(set(missing)))}")
    elif kind == "figure" and visual_type in DIAGRAM_TYPES:
        nodes = [str(value or "").strip() for value in _as_list(_as_mapping(item.get("data")).get("nodes")) if str(value or "").strip()]
        if len(nodes) < 2:
            failures.append(f"“{title}”流程/结构图至少需要两个真实节点")
        missing_nodes = [node for node in nodes if _compact(node) not in _compact(clean_body_text)]
        if missing_nodes:
            failures.append(f"“{title}”含正文未解释的节点：{'、'.join(missing_nodes)}")
    return failures


def _visual_type_matches(item: Mapping[str, Any], accepted_types: Iterable[str]) -> bool:
    accepted = set(accepted_types)
    if "*figure" in accepted:
        return item.get("kind") == "figure"
    if "*table" in accepted:
        return item.get("kind") == "table"
    return str(item.get("type") or "").lower() in accepted


def _computer_project_items(
    software_project_evidence: Any,
    computer_report: Any,
) -> list[dict[str, Any]]:
    evidence = _as_mapping(software_project_evidence)
    report = _as_mapping(computer_report)
    if not report.get("passed"):
        return []
    items: list[dict[str, Any]] = []
    artifacts = _as_mapping(report.get("design_artifacts"))
    for key, default_title in (
        ("system_function_diagram", "系统功能结构图"),
        ("architecture_diagram", "系统架构图"),
        ("er_diagram", "系统 E-R 图"),
    ):
        artifact = _as_mapping(artifacts.get(key))
        if artifact:
            items.append({"kind": "figure", "type": key, "title": str(artifact.get("title") or default_title), "origin": "software_project_evidence"})
    for raw in _as_list(evidence.get("runtime_screenshots")):
        item = _as_mapping(raw)
        module = str(item.get("module") or item.get("module_name") or "").strip()
        if module:
            items.append({"kind": "figure", "type": "runtime_screenshot", "title": f"{module}运行界面", "origin": "software_project_evidence"})
    for raw in _as_list(artifacts.get("database_tables")):
        table = _as_mapping(raw)
        title = str(table.get("title") or "").strip()
        if title:
            items.append({"kind": "table", "type": "database_design_table", "title": title, "origin": "software_project_evidence"})
    if int(report.get("test_case_count", 0) or 0) > 0:
        items.append({"kind": "table", "type": "test_case_table", "title": "系统功能测试记录", "origin": "software_project_evidence"})
    return items


def compile_visual_requirement_plan(
    *,
    raw_text: str,
    metadata: Mapping[str, Any],
    policy: Mapping[str, Any] | None = None,
    source_evidence: Iterable[Mapping[str, Any]] = (),
    computer_project_report: Mapping[str, Any] | None = None,
    strict: bool = True,
) -> dict[str, Any]:
    """把“应有图表”转成可验证计划；不为没有证据的论文凭空造图。"""
    config = dict(policy or {})
    enabled = bool(config.get("enabled", True))
    if not enabled:
        return {"required": False, "passed": True, "decision": "disabled", "expected_figure_count": 0, "expected_table_count": 0, "required_items": []}

    text = str(raw_text or "")
    markers, failures = _parse_markers(text)
    clean_body = TABLE_PATTERN.sub("", FIGURE_PATTERN.sub("", text))
    lookup = _source_lookup(source_evidence)
    for item in markers:
        failures.extend(_validate_marker_sources(item, source_lookup=lookup, clean_body_text=clean_body))

    computer_items = _computer_project_items(
        metadata.get("software_project_evidence"), computer_project_report,
    )
    actual_items = [
        {
            "kind": str(item.get("kind") or ""),
            "type": str(item.get("type") or ""),
            "title": str(item.get("title") or ""),
            "source_refs": list(item.get("source_refs") or []),
            "origin": "content_marker",
        }
        for item in markers
    ] + computer_items

    triggers: list[dict[str, Any]] = []
    for trigger_id, pattern, accepted_types in EXPLICIT_VISUAL_TRIGGERS:
        if not re.search(pattern, clean_body, flags=re.IGNORECASE):
            continue
        satisfied = any(_visual_type_matches(item, accepted_types) for item in actual_items)
        triggers.append({"id": trigger_id, "pattern": pattern, "satisfied": satisfied})
        if not satisfied:
            failures.append(f"正文已明确需要“{trigger_id}”，但未提供对应图表标记或真实项目图件")

    declared = _as_mapping(metadata.get("visual_requirements"))
    declared_decision = str(declared.get("decision") or "auto").strip().lower()
    if declared_decision not in {"auto", "required", "not_required"}:
        failures.append("visual_requirements.decision 只能是 auto、required 或 not_required")
    declared_items = [_as_mapping(item) for item in _as_list(declared.get("items"))]
    for index, requirement in enumerate(declared_items, start=1):
        kind = str(requirement.get("kind") or "").strip().lower()
        visual_type = str(requirement.get("type") or "").strip().lower()
        title = _compact(requirement.get("title"))
        matched = any(
            (not kind or str(item.get("kind")) == kind)
            and (not visual_type or str(item.get("type")) == visual_type)
            and (not title or title in _compact(item.get("title")))
            for item in actual_items
        )
        if not matched:
            failures.append(f"visual_requirements 第{index}项未在正文图表或真实项目图件中落实")

    required_now = bool(actual_items or triggers or declared_items or declared_decision == "required")
    if declared_decision == "not_required" and required_now:
        failures.append("论文已出现明确图表需求，却被声明为 not_required")
    if declared_decision == "required" and not actual_items:
        failures.append("visual_requirements 已声明 required，但没有任何可写入 Word 的图表/图件")

    failures = list(dict.fromkeys(failures))
    plan = {
        "schema_version": 1,
        "required": bool(required_now),
        "decision": declared_decision if declared_decision != "auto" else ("required" if required_now else "not_required"),
        "decision_source": "metadata" if declared else "automatic_content_policy",
        "reason": str(declared.get("reason") or ("正文或专业规则触发图表要求" if required_now else "正文未出现必须可视化的对象，避免添加装饰性图表")),
        "expected_figure_count": sum(1 for item in actual_items if item.get("kind") == "figure"),
        "expected_table_count": sum(1 for item in actual_items if item.get("kind") == "table"),
        "required_items": actual_items,
        "content_triggers": triggers,
        "marker_count": len(markers),
        "source_bound_marker_count": sum(1 for item in markers if item.get("source_refs") and item.get("source")),
        "failures": failures,
        "passed": not failures,
    }
    if strict and failures:
        raise VisualContentPolicyError("图表需求计划未通过：" + "；".join(failures))
    return plan


def validate_rendered_visual_plan(
    path: str | Path,
    plan: Mapping[str, Any],
    *,
    require_cross_references: bool = True,
) -> dict[str, Any]:
    """核验计划中的图表确实进入 Word，而非只停留在标记或说明中。"""
    docx_path = Path(path).expanduser().resolve()
    media = inspect_media_and_footnotes(
        docx_path,
        require_caption_cross_references=bool(require_cross_references and plan.get("required")),
    )
    document = Document(str(docx_path))
    captions: list[dict[str, str]] = []
    placeholders: list[str] = []
    for paragraph in document.paragraphs:
        compact = _compact(paragraph.text)
        matched = CAPTION_PATTERN.match(compact)
        if matched:
            captions.append({"kind": "figure" if matched.group(1) == "图" else "table", "title": matched.group(3)})
        if re.search(r"\[(?:图|表)[^\]]*(?:图片未找到|插入失败|暂无数据)[^\]]*\]", paragraph.text or ""):
            placeholders.append(paragraph.text.strip())

    expected_figures = int(plan.get("expected_figure_count", 0) or 0)
    expected_tables = int(plan.get("expected_table_count", 0) or 0)
    failures = list(media.get("failures", []) or [])
    if int(media.get("figure_count", 0) or 0) < expected_figures:
        failures.append(f"计划要求至少 {expected_figures} 幅图，Word 实际仅 {media.get('figure_count', 0)} 幅")
    if int(media.get("table_caption_count", 0) or 0) < expected_tables:
        failures.append(f"计划要求至少 {expected_tables} 张表，Word 实际仅 {media.get('table_caption_count', 0)} 张")

    missing_titles: list[str] = []
    for item in _as_list(plan.get("required_items")):
        requirement = _as_mapping(item)
        title = _compact(requirement.get("title"))
        kind = str(requirement.get("kind") or "")
        if title and not any(
            caption.get("kind") == kind
            and (title in _compact(caption.get("title")) or _compact(caption.get("title")) in title)
            for caption in captions
        ):
            missing_titles.append(str(requirement.get("title") or ""))
    if missing_titles:
        failures.append("Word 缺少计划图表题注：" + "、".join(missing_titles))
    if placeholders:
        failures.append("Word 中仍有图表失败占位符，不能交付")

    failures = list(dict.fromkeys(failures))
    return {
        "available": True,
        "required": bool(plan.get("required")),
        "passed": not failures,
        "expected_figure_count": expected_figures,
        "actual_figure_count": int(media.get("figure_count", 0) or 0),
        "expected_table_count": expected_tables,
        "actual_table_count": int(media.get("table_caption_count", 0) or 0),
        "missing_titles": missing_titles,
        "placeholder_count": len(placeholders),
        "media_report": media,
        "failures": failures,
    }

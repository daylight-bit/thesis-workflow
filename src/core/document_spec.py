"""合并论文排版与交付规则，并显式暴露需要人工确认的冲突。"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Dict, Iterable, Mapping


class DocumentSpecError(ValueError):
    """规则层无效或试图把参考样稿当成强制规则。"""


SCOPE_PRIORITIES = {
    "global_word": 10,
    "school": 20,
    "major": 30,
    "document_type": 40,
    "advisor": 50,
    "task": 60,
    "exemplar": 0,
}


@dataclass(frozen=True)
class SpecLayer:
    scope: str
    source_id: str
    values: Mapping[str, Any]
    official: bool = False
    reference_only: bool = False
    priority: int | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def resolved_priority(self) -> int:
        if self.scope not in SCOPE_PRIORITIES:
            raise DocumentSpecError(f"未知规则层级: {self.scope}")
        return int(self.priority if self.priority is not None else SCOPE_PRIORITIES[self.scope])


def _flatten(payload: Mapping[str, Any], prefix: str = "") -> Dict[str, Any]:
    flattened: Dict[str, Any] = {}
    for key, value in payload.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            flattened.update(_flatten(value, path))
        else:
            flattened[path] = value
    return flattened


def _unflatten(payload: Mapping[str, Any]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for path, value in payload.items():
        cursor = result
        parts = str(path).split(".")
        for part in parts[:-1]:
            cursor = cursor.setdefault(part, {})
        cursor[parts[-1]] = value
    return result


def _conflict_id(field: str, existing_source: Mapping[str, Any], incoming_source: Mapping[str, Any]) -> str:
    payload = {
        "field": field,
        "existing": dict(existing_source),
        "incoming": dict(incoming_source),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "spec_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:14]


def merge_document_spec(
    layers: Iterable[SpecLayer],
    *,
    confirmations: Mapping[str, str] | None = None,
) -> Dict[str, Any]:
    """按层级合并规则；参考样稿只输出 reference_hints，不能覆盖强制规则。"""
    normalized = sorted(list(layers), key=lambda item: item.resolved_priority())
    resolved: Dict[str, Any] = {}
    provenance: Dict[str, Dict[str, Any]] = {}
    reference_hints: Dict[str, Any] = {}
    conflicts = []
    confirmed_resolutions = dict(confirmations or {})

    for layer in normalized:
        flat_values = _flatten(dict(layer.values or {}))
        if layer.scope == "exemplar" or layer.reference_only:
            for key, value in flat_values.items():
                reference_hints.setdefault(key, []).append({"source_id": layer.source_id, "value": value})
            continue

        for key, value in flat_values.items():
            previous = provenance.get(key)
            if previous is None or resolved.get(key) == value:
                resolved[key] = value
                provenance[key] = {
                    "scope": layer.scope,
                    "source_id": layer.source_id,
                    "official": bool(layer.official),
                    "priority": layer.resolved_priority(),
                }
                continue

            incoming_source = {
                "scope": layer.scope,
                "source_id": layer.source_id,
                "official": bool(layer.official),
                "priority": layer.resolved_priority(),
            }
            conflict_id = _conflict_id(key, previous, incoming_source)
            conflict = {
                "conflict_id": conflict_id,
                "field": key,
                "existing_value": resolved[key],
                "existing_source": previous,
                "incoming_value": value,
                "incoming_source": incoming_source,
                "requires_confirmation": False,
                "resolution": "incoming",
                "confirmed": False,
            }
            # 导师是当前论文的直接审核者。经材料分类确认的导师要求可以
            # 覆盖学校/专业模板中的可变格式、章节和进度项；真实性、引用、
            # 学生身份和文件可打开性仍由独立硬门禁保护，不能靠导师层绕过。
            if layer.scope == "advisor" and bool(previous.get("official")):
                conflict["requires_confirmation"] = False
                conflict["resolution"] = "incoming_teacher_override"
            elif bool(previous.get("official")) and not layer.official:
                conflict["requires_confirmation"] = True
                conflict["resolution"] = "keep_official"
            elif bool(previous.get("official")) and layer.official:
                conflict["requires_confirmation"] = True
                conflict["resolution"] = "keep_existing_until_confirmed"
            elif layer.official:
                conflict["resolution"] = "incoming_official"

            confirmed = str(confirmed_resolutions.get(conflict_id, "") or "").strip()
            if confirmed in {"keep_existing", "keep_official"}:
                conflict["confirmed"] = True
                conflict["resolution"] = "keep_official" if bool(previous.get("official")) else "keep_existing"
            elif confirmed == "accept_incoming":
                conflict["confirmed"] = True
                conflict["resolution"] = "incoming_confirmed"
            conflicts.append(conflict)
            if conflict["resolution"] in {"keep_official", "keep_existing_until_confirmed"}:
                continue
            resolved[key] = value
            provenance[key] = conflict["incoming_source"]

    return {
        "schema_version": 2,
        "resolved": _unflatten(resolved),
        "provenance": provenance,
        "reference_hints": reference_hints,
        "conflicts": conflicts,
        "requires_confirmation": any(item["requires_confirmation"] and not item.get("confirmed") for item in conflicts),
        "ready_for_final_build": not any(item["requires_confirmation"] and not item.get("confirmed") for item in conflicts),
    }


def _profile_values(profile: object | None, document_type: str) -> Dict[str, Any]:
    from .format_profiles import resolve_school_format_profile

    resolved = resolve_school_format_profile(profile)
    return {
        "page": {
            "margins_cm": {
                "top": getattr(resolved, "page_margin_top_cm", None),
                "bottom": getattr(resolved, "page_margin_bottom_cm", None),
                "left": getattr(resolved, "page_margin_left_cm", None),
                "right": getattr(resolved, "page_margin_right_cm", None),
                "header": getattr(resolved, "page_header_distance_cm", None),
                "footer": getattr(resolved, "page_footer_distance_cm", None),
            }
        },
        "body": {
            "first_line_indent_cm": getattr(resolved, "body_first_line_indent_cm", None),
            "line_spacing": getattr(resolved, "body_line_spacing", None),
            "line_spacing_mode": getattr(resolved, "body_line_spacing_mode", None),
        },
        "headings": {
            f"level_{level}": {
                "font_size_pt": getattr(resolved, f"heading{level}_font_size_pt", None),
                "bold": getattr(resolved, f"heading{level}_bold", None),
                "alignment": getattr(resolved, f"heading{level}_alignment", None),
                "font_east_asia": getattr(resolved, f"heading{level}_font_east_asia", None),
            }
            for level in range(1, 5)
        },
        "page_number": dict(getattr(resolved, "page_number_policy", {}) or {}),
        "toc": dict(getattr(resolved, "toc_policy", {}) or {}),
        "document_type": str(document_type or getattr(resolved, "document_type", "") or ""),
    }


def build_document_spec(
    *,
    profile: object | None,
    material_manifest: Mapping[str, Any],
    extra_layers: Iterable[SpecLayer] = (),
    task_rules: Mapping[str, Any] | None = None,
    advisor_rules: Mapping[str, Any] | None = None,
    confirmations: Mapping[str, str] | None = None,
    document_type: str = "",
) -> Dict[str, Any]:
    """从格式档案、官方材料、导师要求、当前任务与样稿提示编译唯一规范。"""
    from .format_profiles import resolve_school_format_profile

    resolved_profile = resolve_school_format_profile(profile)
    layers: list[SpecLayer] = [
        SpecLayer(
            scope="school",
            source_id=f"profile:{resolved_profile.name}",
            values=_profile_values(resolved_profile, document_type),
            official=False,
        )
    ]
    for material in material_manifest.get("materials", []) or []:
        record = dict(material or {})
        role = str(record.get("role", "") or "")
        models = dict(record.get("document_models", {}) or {})
        source_id = f"material:{str(record.get('sha256', '') or '')[:16]}"
        if role == "official_template" and models.get("enforceable_spec"):
            layers.append(SpecLayer(
                scope="document_type",
                source_id=source_id,
                values=dict(models.get("enforceable_spec", {}) or {}),
                official=True,
            ))
        elif role == "exemplar" and models.get("reference_hints"):
            layers.append(SpecLayer(
                scope="exemplar",
                source_id=source_id,
                values=dict(models.get("reference_hints", {}) or {}),
                reference_only=True,
            ))
    if advisor_rules:
        layers.append(SpecLayer(scope="advisor", source_id="advisor:current", values=dict(advisor_rules)))
    if task_rules:
        layers.append(SpecLayer(scope="task", source_id="task:current", values=dict(task_rules)))
    layers.extend(extra_layers)
    merged = merge_document_spec(layers, confirmations=confirmations)
    merged["profile_name"] = resolved_profile.name
    merged["document_type"] = str(document_type or "")
    merged["layer_count"] = len(layers)
    return merged


def validate_document_spec(spec: Mapping[str, Any]) -> Dict[str, Any]:
    failures: list[str] = []
    if not spec:
        failures.append("document_spec_missing")
    if not isinstance(spec.get("resolved"), Mapping):
        failures.append("document_spec_resolved_missing")
    if spec.get("requires_confirmation", False):
        failures.append("document_spec_confirmation_required")
    return {"passed": not failures, "failures": failures}


def require_document_spec(spec: Mapping[str, Any]) -> None:
    report = validate_document_spec(spec)
    if not report["passed"]:
        raise DocumentSpecError("文档规范未通过：" + "、".join(report["failures"]))

"""统一记录论文任务材料的用途、权威性和文件指纹。"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping


class MaterialManifestError(ValueError):
    """材料清单不完整、分类冲突或文件不可用。"""


MATERIAL_POLICIES: Dict[str, Dict[str, Any]] = {
    "official_guideline": {
        "authority": "official",
        "allowed_uses": ["format_rules", "structure_rules", "delivery_rules"],
        "forbidden_uses": ["content_copy"],
    },
    "official_template": {
        "authority": "official",
        "allowed_uses": ["word_layout", "styles", "sections", "headers_footers"],
        "forbidden_uses": ["content_copy"],
    },
    "exemplar": {
        "authority": "reference_only",
        "allowed_uses": ["format_reference", "structure_reference", "content_density", "argumentation_method"],
        "forbidden_uses": ["sentence_copy", "data_copy", "case_conclusion_copy", "reference_copy", "override_official_rules"],
    },
    "user_draft": {
        "authority": "user_content",
        "allowed_uses": ["content_revision", "layout_preservation", "fact_inventory"],
        "forbidden_uses": ["treat_as_official_rule"],
    },
    "advisor_feedback": {
        "authority": "task_instruction",
        "allowed_uses": ["revision_instruction", "acceptance_criteria"],
        "forbidden_uses": ["silent_school_rule_promotion"],
    },
    "task_metadata": {
        "authority": "task_instruction",
        "allowed_uses": ["identity_fields", "approval_record", "build_configuration"],
        "forbidden_uses": ["treat_as_official_rule", "unsupported_fact_source"],
    },
    "reference_source": {
        "authority": "evidence",
        "allowed_uses": ["claim_support", "citation", "fact_verification"],
        "forbidden_uses": ["treat_as_format_rule", "unsupported_extension"],
    },
    "other": {
        "authority": "unclassified",
        "allowed_uses": ["inventory_only"],
        "forbidden_uses": ["content_generation", "rule_inference", "final_build"],
    },
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class MaterialRecord:
    """单份输入材料的最小可追溯记录，不保存材料正文。"""

    path: str
    role: str
    sha256: str
    size_bytes: int
    authority: str
    allowed_uses: tuple[str, ...]
    forbidden_uses: tuple[str, ...]
    school: str = ""
    major: str = ""
    document_type: str = ""
    source_label: str = ""
    parsing_status: str = "pending"
    notes: tuple[str, ...] = field(default_factory=tuple)
    allowed_dimensions: tuple[str, ...] = field(default_factory=tuple)
    classification_method: str = "declared"
    document_models: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "role": self.role,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "authority": self.authority,
            "allowed_uses": list(self.allowed_uses),
            "forbidden_uses": list(self.forbidden_uses),
            "school": self.school,
            "major": self.major,
            "document_type": self.document_type,
            "source_label": self.source_label,
            "parsing_status": self.parsing_status,
            "notes": list(self.notes),
            "allowed_dimensions": list(self.allowed_dimensions),
            "classification_method": self.classification_method,
            "document_models": dict(self.document_models or {}),
        }


def inspect_material(
    path: str | Path,
    *,
    role: str,
    school: str = "",
    major: str = "",
    document_type: str = "",
    source_label: str = "",
    parsing_status: str = "pending",
    notes: Iterable[str] = (),
    allowed_dimensions: Iterable[str] = (),
    classification_method: str = "declared",
    document_models: Mapping[str, Any] | None = None,
) -> MaterialRecord:
    """按显式用途登记文件并计算指纹；不根据文件名猜测用途。"""
    normalized_role = str(role or "").strip()
    if normalized_role not in MATERIAL_POLICIES:
        raise MaterialManifestError(f"未知材料用途: {normalized_role or '未提供'}")
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists() or not resolved.is_file():
        raise MaterialManifestError(f"材料文件不存在: {resolved}")
    policy = MATERIAL_POLICIES[normalized_role]
    return MaterialRecord(
        path=str(resolved),
        role=normalized_role,
        sha256=_sha256(resolved),
        size_bytes=resolved.stat().st_size,
        authority=str(policy["authority"]),
        allowed_uses=tuple(policy["allowed_uses"]),
        forbidden_uses=tuple(policy["forbidden_uses"]),
        school=str(school or "").strip(),
        major=str(major or "").strip(),
        document_type=str(document_type or "").strip(),
        source_label=str(source_label or "").strip(),
        parsing_status=str(parsing_status or "pending").strip(),
        notes=tuple(str(item or "").strip() for item in notes if str(item or "").strip()),
        allowed_dimensions=tuple(str(item or "").strip() for item in allowed_dimensions if str(item or "").strip()),
        classification_method=str(classification_method or "declared").strip(),
        document_models=dict(document_models or {}),
    )


def build_material_manifest(
    materials: Iterable[MaterialRecord | Mapping[str, Any]],
    *,
    task_id: str = "",
) -> Dict[str, Any]:
    """生成任务材料包，并阻止同一文件同时充当官方材料和优秀样稿。"""
    records = [item if isinstance(item, MaterialRecord) else MaterialRecord(**dict(item)) for item in materials]
    by_hash: Dict[str, set[str]] = {}
    for record in records:
        by_hash.setdefault(record.sha256, set()).add(record.role)

    conflicts = []
    for digest, roles in by_hash.items():
        if "exemplar" in roles and roles.intersection({"official_guideline", "official_template"}):
            conflicts.append({"sha256": digest, "roles": sorted(roles), "reason": "same_file_has_official_and_exemplar_roles"})

    unclassified = [record.path for record in records if record.role == "other"]
    return {
        "schema_version": 2,
        "task_id": str(task_id or "").strip(),
        "materials": [record.to_dict() for record in records],
        "conflicts": conflicts,
        "unclassified_paths": unclassified,
        "ready_for_final_build": bool(records and not conflicts and not unclassified),
    }

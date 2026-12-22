"""论文文档统一请求、结果与 Trellis 扩展模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class DocumentBuildRequest:
    """统一的文档构建请求。"""

    mode: str
    school_profile: str
    task_id: str = ""
    memory_bucket: str = ""
    source_docx: str = ""
    output_path: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    content: Dict[str, Any] = field(default_factory=dict)
    references: List[str] = field(default_factory=list)
    revision_instructions: List[str] = field(default_factory=list)
    rule_pack_path: str = ""
    content_source_path: str = ""
    rewrite_policy: Dict[str, Any] = field(default_factory=dict)
    import_options: Dict[str, Any] = field(default_factory=dict)
    truth_sources: Dict[str, Any] = field(default_factory=dict)
    preloaded_rule_refs: List[str] = field(default_factory=list)
    material_manifest: Dict[str, Any] = field(default_factory=dict)
    document_spec: Dict[str, Any] = field(default_factory=dict)
    task_package: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "school_profile": self.school_profile,
            "task_id": self.task_id,
            "memory_bucket": self.memory_bucket,
            "source_docx": self.source_docx,
            "output_path": self.output_path,
            "metadata": dict(self.metadata or {}),
            "content": dict(self.content or {}),
            "references": list(self.references or []),
            "revision_instructions": list(self.revision_instructions or []),
            "rule_pack_path": self.rule_pack_path,
            "content_source_path": self.content_source_path,
            "rewrite_policy": dict(self.rewrite_policy or {}),
            "import_options": dict(self.import_options or {}),
            "truth_sources": dict(self.truth_sources or {}),
            "preloaded_rule_refs": list(self.preloaded_rule_refs or []),
            "material_manifest": dict(self.material_manifest or {}),
            "document_spec": dict(self.document_spec or {}),
            "task_package": dict(self.task_package or {}),
        }


@dataclass
class RevisionRequest:
    """导师意见修订请求。"""

    source_docx: str
    school_profile: str = "guokai_default"
    task_id: str = ""
    proposal_docx_path: str = ""
    instruction_text: str = ""
    revision_type: str = "auto"
    metadata: Dict[str, Any] = field(default_factory=dict)
    generated_replacements: Dict[str, str] = field(default_factory=dict)
    revision_instructions: List[str] = field(default_factory=list)
    preloaded_rule_refs: List[str] = field(default_factory=list)
    memory_bucket: str = ""
    truth_sources: Dict[str, Any] = field(default_factory=dict)
    material_manifest: Dict[str, Any] = field(default_factory=dict)
    document_spec: Dict[str, Any] = field(default_factory=dict)
    task_package: Dict[str, Any] = field(default_factory=dict)

    def normalized_instructions(self) -> List[str]:
        items = [str(item or "").strip() for item in (self.revision_instructions or [])]
        if items:
            return [item for item in items if item]
        text = str(self.instruction_text or "").strip()
        if not text:
            return []
        return [item.strip() for item in text.replace("\r", "\n").split("\n") if item.strip()]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_docx": self.source_docx,
            "school_profile": self.school_profile,
            "task_id": self.task_id,
            "proposal_docx_path": self.proposal_docx_path,
            "instruction_text": self.instruction_text,
            "revision_type": self.revision_type,
            "metadata": dict(self.metadata or {}),
            "generated_replacements": dict(self.generated_replacements or {}),
            "revision_instructions": self.normalized_instructions(),
            "preloaded_rule_refs": list(self.preloaded_rule_refs or []),
            "memory_bucket": self.memory_bucket,
            "truth_sources": dict(self.truth_sources or {}),
            "material_manifest": dict(self.material_manifest or {}),
            "document_spec": dict(self.document_spec or {}),
            "task_package": dict(self.task_package or {}),
        }


@dataclass
class DocumentSemanticModel:
    """统一的文档语义模型。"""

    mode: str
    school_profile: str
    source_docx: str = ""
    cover_metadata: Dict[str, str] = field(default_factory=dict)
    front_matter_blocks: List[Dict[str, Any]] = field(default_factory=list)
    body_sections: List[Dict[str, Any]] = field(default_factory=list)
    references: List[str] = field(default_factory=list)
    revision_marks: List[Dict[str, Any]] = field(default_factory=list)
    validation_context: Dict[str, Any] = field(default_factory=dict)
    rewrite_trace: List[Dict[str, Any]] = field(default_factory=list)
    source_manifest: Dict[str, Any] = field(default_factory=dict)
    required_section_status: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "school_profile": self.school_profile,
            "source_docx": self.source_docx,
            "cover_metadata": dict(self.cover_metadata or {}),
            "front_matter_blocks": [dict(item or {}) for item in (self.front_matter_blocks or [])],
            "body_sections": [dict(item or {}) for item in (self.body_sections or [])],
            "references": list(self.references or []),
            "revision_marks": [dict(item or {}) for item in (self.revision_marks or [])],
            "validation_context": dict(self.validation_context or {}),
            "rewrite_trace": [dict(item or {}) for item in (self.rewrite_trace or [])],
            "source_manifest": dict(self.source_manifest or {}),
            "required_section_status": dict(self.required_section_status or {}),
        }


@dataclass
class DocumentBuildResult:
    """统一的文档构建结果。"""

    mode: str
    school_profile: str
    output_path: str
    verification_path: str = ""
    artifact_paths: Dict[str, str] = field(default_factory=dict)
    overall_result: str = ""
    warnings: List[str] = field(default_factory=list)
    cover_metadata: Dict[str, str] = field(default_factory=dict)
    style_lint_passed: bool | None = None
    render_validation_passed: bool | None = None
    reference_recent_ratio: float | None = None
    verification_gate_summary: Dict[str, Any] = field(default_factory=dict)
    memory_updates: Dict[str, Any] = field(default_factory=dict)
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "school_profile": self.school_profile,
            "output_path": self.output_path,
            "verification_path": self.verification_path,
            "artifact_paths": dict(self.artifact_paths or {}),
            "overall_result": self.overall_result,
            "warnings": list(self.warnings or []),
            "cover_metadata": dict(self.cover_metadata or {}),
            "style_lint_passed": self.style_lint_passed,
            "render_validation_passed": self.render_validation_passed,
            "reference_recent_ratio": self.reference_recent_ratio,
            "verification_gate_summary": dict(self.verification_gate_summary or {}),
            "memory_updates": dict(self.memory_updates or {}),
            "extra": dict(self.extra or {}),
        }

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]


@dataclass
class FeedbackMemoryRecord:
    """Trellis 反馈记忆记录。"""

    rule_id: str
    task_id: str
    school_scope_key: str
    major_scope_key: str
    document_type: str
    error_type: str
    mentor_instruction: str = ""
    detection_signal: str = ""
    fix_strategy: str = ""
    artifact_refs: Dict[str, str] = field(default_factory=dict)
    status: str = "observed"
    success_count: int = 0
    failure_count: int = 0
    constraint_summary: str = ""
    source: str = "trellis_runtime"
    first_seen_at: str = ""
    last_seen_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "task_id": self.task_id,
            "school_scope_key": self.school_scope_key,
            "major_scope_key": self.major_scope_key,
            "document_type": self.document_type,
            "error_type": self.error_type,
            "mentor_instruction": self.mentor_instruction,
            "detection_signal": self.detection_signal,
            "fix_strategy": self.fix_strategy,
            "artifact_refs": dict(self.artifact_refs or {}),
            "status": self.status,
            "success_count": int(self.success_count or 0),
            "failure_count": int(self.failure_count or 0),
            "constraint_summary": self.constraint_summary,
            "source": self.source,
            "first_seen_at": self.first_seen_at,
            "last_seen_at": self.last_seen_at,
        }


@dataclass
class SpecPromotionRecord:
    """规则晋升记录。"""

    rule_id: str
    task_id: str
    memory_bucket: str
    promoted_to: str
    reason: str
    artifact_refs: Dict[str, str] = field(default_factory=dict)
    created_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "task_id": self.task_id,
            "memory_bucket": self.memory_bucket,
            "promoted_to": self.promoted_to,
            "reason": self.reason,
            "artifact_refs": dict(self.artifact_refs or {}),
            "created_at": self.created_at,
        }


@dataclass
class TrellisTaskSnapshot:
    """Trellis 任务快照。"""

    task_id: str
    mode: str
    status: str
    memory_bucket: str
    task_dir: str
    truth_sources: Dict[str, Any] = field(default_factory=dict)
    source_inputs: Dict[str, Any] = field(default_factory=dict)
    artifact_paths: Dict[str, str] = field(default_factory=dict)
    memory_hits: List[str] = field(default_factory=list)
    promoted_rule_ids: List[str] = field(default_factory=list)
    mirror_paths: Dict[str, str] = field(default_factory=dict)
    full_render_regression_confirmed: bool = False
    updated_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "mode": self.mode,
            "status": self.status,
            "memory_bucket": self.memory_bucket,
            "task_dir": self.task_dir,
            "truth_sources": dict(self.truth_sources or {}),
            "source_inputs": dict(self.source_inputs or {}),
            "artifact_paths": dict(self.artifact_paths or {}),
            "memory_hits": list(self.memory_hits or []),
            "promoted_rule_ids": list(self.promoted_rule_ids or []),
            "mirror_paths": dict(self.mirror_paths or {}),
            "full_render_regression_confirmed": self.full_render_regression_confirmed,
            "updated_at": self.updated_at,
        }

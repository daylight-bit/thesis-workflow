# -*- coding: utf-8 -*-
"""
规则包驱动的一键论文构建服务。

输入：
- 学校+专业规则包目录
- 论文正文文件（md/txt/docx）
- 元数据文件（yaml/json）
- 可选参考文献文件

输出：
- 最终 Word
- 标准 artifacts 报告
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import fitz

from config.major_profiles import get_major_profile

from .document_pipeline import (
    build_cover_metadata_payload,
    build_document_request,
    build_document_result,
    build_run_summary_payload,
    build_semantic_model,
    write_standard_artifacts,
)
from .deliverable_finalizer import finalize_deliverable_docx
from .document_verifier import build_document_verification_report
from .format_contract import build_format_contract
from .docx_parser import quick_parse_docx
from .guet_format_policy import (
    GUET_FORMAT_BASELINE_ARTIFACT_NAME,
    collect_guet_format_baseline_report,
    is_guet_building_environment_profile,
)
from .guokai_template_policy import (
    get_guokai_official_template_path,
    get_guokai_writing_spec_path,
    is_guokai_official_template,
)
from .material_intake import analyze_reference_document
from .material_manifest import MaterialManifestError, build_material_manifest
from .proposal_identity import ProposalIdentityError, require_complete_proposal_identity, resolve_proposal_identity
from .proposal_verifier import ProposalVerificationError, validate_approved_proposal_thesis_contract
from .dual_render_validator import validate_dual_render
from .rule_packs import RulePack, RulePackError, load_rule_pack, validate_rule_pack_scope
from .style_lint import lint_thesis_style, rewrite_thesis_style
from .optional_features import get_libreoffice_executable, get_libreoffice_user_installation_uri
from .thesis_uniqueness import (
    ThesisUniquenessError,
    append_approved_thesis_record,
    audit_batch_uniqueness,
    build_approval_report,
    extract_outline_headings,
    load_approved_thesis_registry,
)
from .thesis_truth_guard import ThesisTruthGuardError, validate_real_research_scope
from .computer_science_guard import (
    ComputerScienceProjectEvidenceError,
    is_computer_science_profile,
    validate_computer_science_project_evidence,
)
from .administration_chapter_architecture import (
    AdministrationChapterArchitectureError,
    validate_administration_chapter_architecture,
)
from .thesis_fact_audit import ThesisFactAuditError, audit_numeric_facts
from .major_content_quality import validate_major_content_quality
from .accounting_content_quality import validate_accounting_content_quality
from .teacher_requirements import TeacherRequirementError, audit_teacher_requirements
from .similarity_audit import SimilarityAuditError, audit_similarity, require_similarity_audit
from .task_contract import TaskContractError, compile_task_contract, require_task_contract, validate_task_contract
from .task_package import TaskPackageError, build_task_package, require_task_package
from .monitor_status import require_thesis_release
from .outline_policy import OutlinePolicyError, validate_outline_contract
from .reference_policy import audit_reference_diversity, find_split_policy_documents
from .citation_alignment import build_citation_alignment_report
from .output_organization import artifact_directory_for_output, publish_submission_copy, route_output_path_to_student_dir, sync_published_thesis_evidence
from .monitor_status import write_monitor_status
from .trellis_runtime import (
    build_truth_sources_payload,
    finalize_trellis_task,
    prepare_trellis_task_context,
)
from .workflow import ThesisConfig, ThesisWorkflow
from .word_modifier import WordModifier
from .visual_content_policy import (
    VisualContentPolicyError,
    compile_visual_requirement_plan,
    validate_rendered_visual_plan,
)
from .unified_quality_gate import build_task_state, validate_final_docx

try:
    import yaml
except Exception:  # pragma: no cover - 环境可能缺少 YAML
    yaml = None


DEFAULT_METADATA_PATHS: Dict[str, List[str]] = {
    "school_name": ["student.school_name", "student.school", "school_name", "school"],
    "branch_school": ["student.branch_school", "student.branch", "branch_school", "branch"],
    "college": ["student.college", "college"],
    "learning_center": ["student.learning_center", "student.center", "learning_center", "center"],
    "student_name": ["student.name", "student.student_name", "student_name", "author", "name"],
    "student_id": ["student.student_id", "student.id", "student_id", "id"],
    "major": ["student.major", "major"],
    "advisor": ["student.supervisor", "student.advisor", "advisor", "supervisor"],
    "education_level": ["student.education_level", "student.level", "education_level", "level"],
    "degree_type": ["student.degree_type", "degree_type"],
    "is_degree": ["student.is_degree", "is_degree"],
    "thesis_title": ["thesis.title", "thesis.topic", "thesis_title", "title", "topic"],
    "keywords": ["thesis.keywords", "keywords"],
    "keywords_en": ["thesis.keywords_en", "keywords_en"],
    "abstract_cn": ["thesis.abstract_cn", "thesis.abstract", "abstract_cn", "abstract"],
    "abstract_en": ["thesis.abstract_en", "abstract_en"],
    "acknowledgement_text": ["thesis.acknowledgement", "thesis.acknowledgement_text", "acknowledgement", "acknowledgement_text"],
    "advisor_title": ["student.advisor_title", "student.supervisor_title", "advisor_title", "supervisor_title"],
    "require_proposal_teacher_approval": [
        "generation.require_proposal_teacher_approval",
        "require_proposal_teacher_approval",
    ],
}
DEFAULT_HEADING_ALIASES: Dict[str, List[str]] = {
    "abstract": ["摘要", "中文摘要", "内容摘要"],
    "keywords": ["关键词", "关键字", "关键词词条"],
    "references": ["参考文献", "参考资料", "文献资料"],
}


DEFAULT_HEADING_ALIASES.update(
    {
        "abstract_en": ["Abstract", "English Abstract"],
        "keywords_en": ["Keywords", "Key words"],
        "acknowledgement": ["致谢", "谢辞", "Acknowledgement", "Acknowledgment"],
        "appendix": ["附录", "Appendix"],
    }
)


class FinalBuildError(RuntimeError):
    """一键构建错误。"""


GUOKAI_GUANGXI_ADMINISTRATION_PROFILE = "guokai_guangxi_administration_undergrad"


@dataclass
class ImportedSection:
    title: str
    level: int
    content: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "level": self.level,
            "content": self.content,
        }


@dataclass
class ImportedThesisPayload:
    content_source_path: str
    source_type: str
    raw_text: str
    abstract_text: str = ""
    abstract_en_text: str = ""
    keywords: List[str] = field(default_factory=list)
    keywords_en: List[str] = field(default_factory=list)
    body_sections: List[ImportedSection] = field(default_factory=list)
    acknowledgement_text: str = ""
    appendices: List[ImportedSection] = field(default_factory=list)
    references: List[str] = field(default_factory=list)
    source_manifest: Dict[str, Any] = field(default_factory=dict)
    rewrite_trace: List[Dict[str, Any]] = field(default_factory=list)
    required_section_status: Dict[str, Any] = field(default_factory=dict)


def _deep_get(data: Mapping[str, Any], path: str, default: Any = None) -> Any:
    current: Any = data
    for part in str(path or "").split("."):
        if not isinstance(current, Mapping) or part not in current:
            return default
        current = current[part]
    return current


def _normalize_heading_key(text: Any) -> str:
    return re.sub(r"[\s:：()（）【】\[\]、，,.;；]+", "", str(text or "").strip().lower())


def _load_structured_or_text_file(path: str | Path) -> Any:
    file_path = Path(path).expanduser().resolve()
    suffix = file_path.suffix.lower()
    raw_text = file_path.read_text(encoding="utf-8-sig").strip()
    if suffix == ".json":
        return json.loads(raw_text or "{}")
    if suffix in {".yaml", ".yml"}:
        if yaml is None:
            raise FinalBuildError(f"当前环境缺少 PyYAML，无法读取: {file_path}")
        return yaml.safe_load(raw_text) or {}
    return raw_text


def _first_non_empty(values: Iterable[Any]) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _parse_keywords(value: Any) -> List[str]:
    if isinstance(value, list):
        items = [str(item or "").strip() for item in value]
    else:
        text = str(value or "").strip()
        if not text:
            return []
        items = re.split(r"[；;，,、\n]+", text)
    result: List[str] = []
    seen = set()
    for item in items:
        normalized = str(item or "").strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def _coerce_degree_type(metadata: Dict[str, Any]) -> str:
    explicit = str(metadata.get("degree_type", "") or "").strip()
    if explicit:
        return explicit
    marker = metadata.get("is_degree")
    if marker is True:
        return "学位"
    if marker is False:
        return "非学位"
    return ""


def flatten_build_metadata(raw_metadata: Mapping[str, Any], rule_pack: RulePack) -> Dict[str, Any]:
    """把多种元数据结构统一展平为构建所需字段。"""
    metadata: Dict[str, Any] = {}
    custom_paths = dict(rule_pack.metadata_paths or {})

    for field_name, default_paths in DEFAULT_METADATA_PATHS.items():
        candidate_paths = custom_paths.get(field_name, []) + default_paths
        metadata[field_name] = _first_non_empty(_deep_get(raw_metadata, path) for path in candidate_paths)

    profile = rule_pack.profile
    metadata["school_name"] = str(
        metadata.get("school_name")
        or profile.school_scope_name
        or profile.school_name
        or ""
    ).strip()
    metadata["major"] = str(metadata.get("major") or profile.major_scope_name or "").strip()
    metadata["education_level"] = str(metadata.get("education_level") or profile.degree_level or "").strip()
    metadata["degree_type"] = _coerce_degree_type(metadata)
    metadata["student_name"] = str(metadata.get("student_name") or "").strip()
    metadata["student_id"] = str(metadata.get("student_id") or "").strip()
    metadata["advisor"] = str(metadata.get("advisor") or "").strip()
    metadata["branch_school"] = str(metadata.get("branch_school") or "").strip()
    metadata["learning_center"] = str(metadata.get("learning_center") or "").strip()
    metadata["college"] = str(
        metadata.get("college")
        or metadata.get("branch_school")
        or profile.thesis_college_default
        or ""
    ).strip()
    metadata["thesis_title"] = str(metadata.get("thesis_title") or "").strip()
    metadata["keywords"] = _parse_keywords(metadata.get("keywords"))
    metadata["keywords_en"] = _parse_keywords(metadata.get("keywords_en"))
    metadata["abstract_cn"] = str(metadata.get("abstract_cn") or "").strip()
    metadata["abstract_en"] = str(metadata.get("abstract_en") or "").strip()
    metadata["acknowledgement_text"] = str(metadata.get("acknowledgement_text") or "").strip()
    metadata["advisor_title"] = str(metadata.get("advisor_title") or "").strip()
    generation = raw_metadata.get("generation", {}) if isinstance(raw_metadata.get("generation", {}), Mapping) else {}
    thesis = raw_metadata.get("thesis", {}) if isinstance(raw_metadata.get("thesis", {}), Mapping) else {}
    metadata["quality_profile"] = str(
        generation.get("quality_profile") or raw_metadata.get("quality_profile") or "production"
    ).strip().lower()
    metadata["approval"] = raw_metadata.get("approval") or generation.get("approval") or {}
    metadata["research_scope"] = raw_metadata.get("research_scope") or thesis.get("research_scope") or {}
    metadata["source_evidence"] = (
        raw_metadata.get("source_evidence")
        or raw_metadata.get("sources")
        or thesis.get("source_evidence")
        or []
    )
    # 计算机专业的真实项目证据只保留在当前使用者本地；构建阶段仅使用路径、
    # 模块与测试记录进行核验，不把源代码或截图写入公共治理包。
    metadata["software_project_evidence"] = (
        raw_metadata.get("software_project_evidence")
        or thesis.get("software_project_evidence")
        or {}
    )
    metadata["proposal_docx_path"] = str(
        raw_metadata.get("proposal_docx_path")
        or generation.get("proposal_docx_path")
        or thesis.get("proposal_docx_path")
        or ""
    ).strip()
    if str(getattr(profile, "name", "") or "") == GUOKAI_GUANGXI_ADMINISTRATION_PROFILE:
        resolved_identity = resolve_proposal_identity(
            {
                **metadata,
                "teacher_name": metadata.get("advisor", ""),
                "teacher_title": metadata.get("advisor_title", ""),
            },
            profile=profile,
        )["data"]
        metadata["branch_school"] = str(
            metadata.get("branch_school") or resolved_identity.get("branch_school") or ""
        ).strip()
        metadata["learning_center"] = str(
            metadata.get("learning_center") or resolved_identity.get("learning_center") or ""
        ).strip()
        metadata["advisor"] = str(
            metadata.get("advisor") or resolved_identity.get("teacher_name") or ""
        ).strip()
        metadata["advisor_title"] = str(
            metadata.get("advisor_title") or resolved_identity.get("teacher_title") or ""
        ).strip()
    return metadata


def _resolve_heading_aliases(rule_pack: RulePack) -> Dict[str, List[str]]:
    aliases = {key: list(value) for key, value in DEFAULT_HEADING_ALIASES.items()}
    aliases["abstract"].append(str(rule_pack.profile.abstract_title or "摘要"))
    aliases["references"].append(str(rule_pack.profile.references_title or "参考文献"))
    aliases["keywords"].append(str(rule_pack.profile.keywords_label or "关键词"))

    aliases.setdefault("abstract_en", []).append(str(getattr(rule_pack.profile, "abstract_en_title", "Abstract") or "Abstract"))
    aliases.setdefault("keywords_en", []).append(str(getattr(rule_pack.profile, "keywords_en_label", "Keywords: ") or "Keywords: "))
    aliases.setdefault("acknowledgement", []).append(str(getattr(rule_pack.profile, "acknowledgement_title", "致谢") or "致谢"))
    aliases.setdefault("appendix", []).append(str(getattr(rule_pack.profile, "appendix_title", "附录") or "附录"))

    custom_aliases = dict(rule_pack.mapping.get("heading_aliases", {}) or {})
    for key, value in custom_aliases.items():
        normalized_key = str(key or "").strip().lower()
        if isinstance(value, str):
            items = [value]
        else:
            items = [str(item or "").strip() for item in (value or [])]
        aliases.setdefault(normalized_key, [])
        aliases[normalized_key].extend(item for item in items if item)
    return aliases


def _matches_heading(title: str, aliases: Iterable[str]) -> bool:
    title_key = _normalize_heading_key(title)
    if not title_key:
        return False
    return title_key in {_normalize_heading_key(item) for item in aliases if str(item or "").strip()}


def _parse_references_lines(text: str) -> List[str]:
    lines = [str(line or "").strip() for line in str(text or "").splitlines()]
    result: List[str] = []
    for line in lines:
        if not line:
            if result and result[-1] != "":
                result.append("")
            continue
        if result and not re.match(r"^(?:\[\d+\]|\d+[.、])", line):
            result[-1] = f"{result[-1]} {line}".strip()
            continue
        result.append(line)
    return result


def _extract_inline_keywords_from_abstract(abstract_text: str, aliases: Iterable[str]) -> tuple[str, List[str]]:
    abstract_lines = []
    inline_keywords: List[str] = []
    alias_keys = {_normalize_heading_key(item) for item in aliases if str(item or "").strip()}

    for raw_line in str(abstract_text or "").splitlines():
        line = str(raw_line or "").strip()
        if not line:
            if abstract_lines and abstract_lines[-1] != "":
                abstract_lines.append("")
            continue
        match = re.match(r"^([^:：]+)[:：]\s*(.+)$", line)
        if match and _normalize_heading_key(match.group(1)) in alias_keys:
            inline_keywords = _parse_keywords(match.group(2))
            continue
        abstract_lines.append(line)
    while abstract_lines and abstract_lines[-1] == "":
        abstract_lines.pop()
    return ("\n".join(abstract_lines).strip(), inline_keywords)


def _read_content_source(content_path: str | Path) -> tuple[str, str, Dict[str, Any]]:
    file_path = Path(content_path).expanduser().resolve()
    suffix = file_path.suffix.lower()
    if suffix == ".docx":
        parsed = quick_parse_docx(file_path)
        return (
            parsed.import_text,
            "docx",
            {
                "path": str(file_path),
                "source_type": "docx",
                "heading_count": parsed.heading_count,
                "table_count": parsed.table_count,
                "paragraph_count": parsed.paragraph_count,
                "word_count_hint": parsed.word_count_hint,
                "title": parsed.title,
            },
        )
    text = file_path.read_text(encoding="utf-8")
    return (
        text,
        suffix.lstrip(".") or "text",
        {
            "path": str(file_path),
            "source_type": suffix.lstrip(".") or "text",
            "character_count": len(text),
        },
    )


def import_thesis_payload(
    content_path: str | Path,
    *,
    metadata: Mapping[str, Any],
    rule_pack: RulePack,
) -> ImportedThesisPayload:
    """导入 md/txt/docx 并拆成统一内容模型。"""
    raw_text, source_type, manifest = _read_content_source(content_path)
    aliases = _resolve_heading_aliases(rule_pack)

    normalized = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    sections: List[tuple[str, List[str]]] = []
    preamble_lines: List[str] = []
    current_title = ""
    current_lines: List[str] = []

    for line in normalized.split("\n"):
        match = re.match(r"^#\s+(.+?)\s*$", line.strip())
        if match:
            if current_title:
                sections.append((current_title, current_lines[:]))
            current_title = match.group(1).strip()
            current_lines = []
            continue
        if current_title:
            current_lines.append(line)
        else:
            preamble_lines.append(line)
    if current_title:
        sections.append((current_title, current_lines[:]))

    abstract_text = ""
    abstract_en_text = ""
    keywords = list(metadata.get("keywords", []) or [])
    keywords_en = list(metadata.get("keywords_en", []) or [])
    acknowledgement_text = ""
    references: List[str] = []
    body_sections: List[ImportedSection] = []
    appendices: List[ImportedSection] = []

    for title, lines in sections:
        content = "\n".join(lines).strip()
        if _matches_heading(title, aliases["abstract"]):
            abstract_text = content
            continue
        if _matches_heading(title, aliases["keywords"]):
            keywords = _parse_keywords(content) or keywords
            continue
        if _matches_heading(title, aliases.get("abstract_en", [])):
            abstract_en_text = content
            continue
        if _matches_heading(title, aliases.get("keywords_en", [])):
            keywords_en = _parse_keywords(content) or keywords_en
            continue
        if _matches_heading(title, aliases.get("acknowledgement", [])):
            acknowledgement_text = content
            continue
        if _matches_heading(title, aliases.get("appendix", [])):
            appendices.append(ImportedSection(title=title, level=1, content=content))
            continue
        if _matches_heading(title, aliases["references"]):
            references.extend(_parse_references_lines(content))
            continue
        body_sections.append(ImportedSection(title=title, level=1, content=content))

    if not body_sections and normalized:
        fallback_title = rule_pack.constraints.get("fallback_body_title", "正文")
        body_sections.append(ImportedSection(title=str(fallback_title), level=1, content=normalized))

    if not abstract_text:
        abstract_text = str(metadata.get("abstract_cn") or "").strip()
    if not abstract_en_text:
        abstract_en_text = str(metadata.get("abstract_en") or "").strip()
    abstract_text, inline_keywords = _extract_inline_keywords_from_abstract(abstract_text, aliases["keywords"])
    abstract_en_text, inline_keywords_en = _extract_inline_keywords_from_abstract(abstract_en_text, aliases.get("keywords_en", []))
    if inline_keywords and not keywords:
        keywords = inline_keywords
    if inline_keywords_en and not keywords_en:
        keywords_en = inline_keywords_en
    if not acknowledgement_text:
        acknowledgement_text = str(metadata.get("acknowledgement_text") or "").strip()

    manifest["body_section_count"] = len(body_sections)
    manifest["has_preamble_text"] = bool("".join(preamble_lines).strip())

    return ImportedThesisPayload(
        content_source_path=str(Path(content_path).expanduser().resolve()),
        source_type=source_type,
        raw_text=normalized,
        abstract_text=abstract_text.strip(),
        abstract_en_text=abstract_en_text.strip(),
        keywords=keywords,
        keywords_en=keywords_en,
        body_sections=body_sections,
        acknowledgement_text=acknowledgement_text.strip(),
        appendices=appendices,
        references=_deduplicate_preserve_order(references),
        source_manifest=manifest,
    )


def _deduplicate_preserve_order(values: Iterable[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for item in values or []:
        normalized = str(item or "").strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def _load_extra_references(path: str | Path) -> List[str]:
    payload = _load_structured_or_text_file(path)
    if isinstance(payload, list):
        return _deduplicate_preserve_order(str(item or "").strip() for item in payload)
    if isinstance(payload, Mapping):
        raw_refs = payload.get("references", [])
        if isinstance(raw_refs, list):
            return _deduplicate_preserve_order(str(item or "").strip() for item in raw_refs)
        return _deduplicate_preserve_order(_parse_references_lines(str(raw_refs or "")))
    return _deduplicate_preserve_order(_parse_references_lines(str(payload or "")))


def _collect_required_sections(rule_pack: RulePack) -> List[str]:
    configured = list(rule_pack.constraints.get("required_sections", []) or [])
    if configured:
        return [str(item or "").strip() for item in configured if str(item or "").strip()]
    return [str(item or "").strip() for item in (rule_pack.profile.thesis_required_sections or ()) if str(item or "").strip()]


def _build_required_section_status(rule_pack: RulePack, payload: ImportedThesisPayload) -> Dict[str, Any]:
    required = _collect_required_sections(rule_pack)
    present_keys = {_normalize_heading_key(item.title) for item in (payload.body_sections or [])}
    missing = [
        title for title in required
        if not any(_normalize_heading_key(title) in present_key for present_key in present_keys)
    ]
    return {
        "required_sections": required,
        "present_sections": [item.title for item in (payload.body_sections or [])],
        "missing_sections": missing,
        "passed": not missing,
    }


def _rewrite_markdown_like_content(content: str, anchor: Optional[Mapping[str, Any]]) -> str:
    blocks = [block for block in re.split(r"\n\s*\n", str(content or "").strip()) if block.strip()]
    rewritten_blocks: List[str] = []
    for block in blocks:
        stripped = block.strip()
        if not stripped:
            continue
        if (
            stripped.startswith("#")
            or stripped.startswith("|")
            or stripped.startswith("<!--TABLE_REQ:")
            or stripped.startswith("<!--FIGURE_REQ:")
            or re.match(r"^(?:\[\d+\]|\d+[.、])", stripped)
        ):
            rewritten_blocks.append(stripped)
            continue
        rewritten_blocks.append(rewrite_thesis_style(stripped, anchor))
    return "\n\n".join(rewritten_blocks).strip()


def apply_rewrite_policy(
    payload: ImportedThesisPayload,
    *,
    rule_pack: RulePack,
    rewrite_mode: str,
    anchor: Optional[Mapping[str, Any]],
) -> ImportedThesisPayload:
    normalized_mode = str(rewrite_mode or "").strip().lower() or "polish"
    if normalized_mode in {"off", "none"}:
        payload.rewrite_trace = [{"target": "document", "mode": "off", "changed": False}]
        return payload

    trace: List[Dict[str, Any]] = []
    rewritten_sections: List[ImportedSection] = []
    for section in payload.body_sections:
        rewritten = _rewrite_markdown_like_content(section.content, anchor)
        trace.append(
            {
                "target": section.title,
                "mode": normalized_mode,
                "before_chars": len(section.content),
                "after_chars": len(rewritten),
                "changed": rewritten != section.content,
            }
        )
        rewritten_sections.append(ImportedSection(title=section.title, level=section.level, content=rewritten))

    abstract_text = payload.abstract_text
    if abstract_text:
        rewritten_abstract = rewrite_thesis_style(abstract_text, anchor)
        trace.append(
            {
                "target": "摘要",
                "mode": normalized_mode,
                "before_chars": len(abstract_text),
                "after_chars": len(rewritten_abstract),
                "changed": rewritten_abstract != abstract_text,
            }
        )
        abstract_text = rewritten_abstract

    payload.body_sections = rewritten_sections
    payload.abstract_text = abstract_text
    payload.rewrite_trace = trace
    return payload


def _make_chapter_structure(body_sections: List[ImportedSection], major_name: str) -> List[Dict[str, Any]]:
    if body_sections:
        return [
            {"title": item.title, "level": 1, "word_count": max(1200, len(re.sub(r"\s+", "", item.content)) // 2)}
            for item in body_sections
        ]
    major_profile = get_major_profile(major_name)
    return [
        {
            "title": str(item.get("title", "") or "").strip(),
            "level": 1,
            "word_count": int(item.get("word_count", 1500) or 1500),
        }
        for item in (major_profile.get("chapter_structure", []) or [])
        if str(item.get("title", "") or "").strip()
    ]


def build_thesis_config_from_payload(
    payload: ImportedThesisPayload,
    *,
    metadata: Mapping[str, Any],
    rule_pack: RulePack,
    style_anchor: Optional[Mapping[str, Any]],
) -> ThesisConfig:
    title = str(metadata.get("thesis_title") or "").strip()
    if not title:
        raise FinalBuildError("元数据缺少论文题目 thesis_title/title/topic")

    major_name = str(metadata.get("major") or "").strip()
    if not major_name:
        raise FinalBuildError("元数据缺少专业 major")

    chapters = _make_chapter_structure(payload.body_sections, major_name)
    sections = {item.title: item.content for item in (payload.body_sections or [])}

    thesis_config = ThesisConfig(
        title=title,
        topic=title,
        major=major_name,
        author=str(metadata.get("student_name") or "").strip(),
        student_id=str(metadata.get("student_id") or "").strip(),
        supervisor=str(metadata.get("advisor") or "").strip(),
        advisor_title=str(metadata.get("advisor_title") or "").strip(),
        college=str(metadata.get("college") or "").strip(),
        chapters=chapters,
        abstract_cn=str(payload.abstract_text or "").strip(),
        abstract_en=str(payload.abstract_en_text or "").strip(),
        keywords_cn=list(payload.keywords or []),
        keywords_en=list(payload.keywords_en or []),
        sections=sections,
        references=list(payload.references or []),
        acknowledgement=str(payload.acknowledgement_text or "").strip(),
        appendices=[item.to_dict() for item in (payload.appendices or [])],
        school_profile=rule_pack.profile.name,
        user_content_text=payload.raw_text,
        user_content_sections={"raw_text": payload.raw_text},
        style_anchor=dict(style_anchor or {}),
        software_project_evidence=dict(metadata.get("software_project_evidence", {}) or {}),
    )

    setattr(thesis_config, "branch_school", str(metadata.get("branch_school") or "").strip())
    setattr(thesis_config, "learning_center", str(metadata.get("learning_center") or "").strip())
    setattr(thesis_config, "education_level", str(metadata.get("education_level") or "").strip() or "本科")
    setattr(thesis_config, "degree_type", str(metadata.get("degree_type") or "").strip())
    setattr(thesis_config, "reference_pool_summary", {"total_count": len(payload.references or []), "recent_ratio": 0.0})
    return thesis_config


def _compose_full_text(payload: ImportedThesisPayload) -> str:
    blocks: List[str] = []
    if payload.abstract_text:
        blocks.append(payload.abstract_text)
    if payload.abstract_en_text:
        blocks.append(payload.abstract_en_text)
    for item in payload.body_sections:
        blocks.append(item.title)
        blocks.append(item.content)
    if payload.acknowledgement_text:
        blocks.append(payload.acknowledgement_text)
    for item in payload.appendices:
        blocks.append(item.title)
        blocks.append(item.content)
    return "\n\n".join(blocks).strip()


def _compose_style_lint_text(payload: ImportedThesisPayload) -> str:
    """正文风格 lint 不复用摘要段长；摘要由学校摘要字数门禁单独验收。"""
    return "\n\n".join(
        [item.content for item in payload.body_sections]
        + [item.content for item in payload.appendices]
        + ([payload.acknowledgement_text] if payload.acknowledgement_text else [])
    ).strip()


def _count_english_words(text: str) -> int:
    return len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)?", str(text or "")))


def _count_body_characters(payload: ImportedThesisPayload) -> int:
    """统计正文汉字数，不把摘要、目录、参考文献、标题、标点和引文编号计入。"""
    body_text = "\n".join(item.content for item in (payload.body_sections or []))
    return len(re.findall(r"[\u4e00-\u9fff]", body_text))


def _validate_production_source_evidence(
    source_evidence: Any,
    *,
    minimum_count: int,
    reference_count: int,
    body_text: str,
    disallowed_source_urls: Iterable[str] = (),
    research_scope: Any = None,
) -> Dict[str, Any]:
    """校验生产论文的来源卡，确保每项主张可回到公开网页或正式出版物页面。"""
    records = source_evidence if isinstance(source_evidence, list) else []
    valid_records: List[Dict[str, Any]] = []
    invalid_indexes: List[int] = []
    covered_reference_numbers: set[int] = set()
    source_urls_by_reference: Dict[int, set[str]] = {}
    blocked_urls = {
        str(url or "").strip().lower().rstrip("/")
        for url in disallowed_source_urls
        if str(url or "").strip()
    }
    citation_pattern = re.compile(r"\[(\d+(?:[-,，]\d+)*)\]")
    scope = dict(research_scope or {}) if isinstance(research_scope, Mapping) else {}
    scope_urls = {
        str(item or "").strip().lower().rstrip("/")
        for item in scope.get("scope_source_urls", []) or []
        if str(item or "").strip()
    }
    entity_name = str(scope.get("entity_name", "") or "").strip()
    entity_match = re.search(r"([\u4e00-\u9fff]{2,}(?:县|区|市|乡|镇|村))$", entity_name)
    local_entity = entity_match.group(1) if entity_match else entity_name

    for index, raw_record in enumerate(records, start=1):
        if not isinstance(raw_record, Mapping):
            invalid_indexes.append(index)
            continue
        title = str(raw_record.get("title", "") or "").strip()
        url = str(raw_record.get("url", "") or "").strip()
        claim = str(raw_record.get("claim", "") or "").strip()
        body_anchor = str(raw_record.get("body_anchor", "") or "").strip()
        source_quote = str(raw_record.get("source_quote", "") or "").strip()
        accessed_on = str(raw_record.get("accessed_on", "") or "").strip()
        reference_numbers = raw_record.get("reference_numbers", [])
        if isinstance(reference_numbers, int):
            reference_numbers = [reference_numbers]
        if not isinstance(reference_numbers, list):
            reference_numbers = []
        normalized_numbers = [int(item) for item in reference_numbers if str(item).strip().isdigit()]
        if url.strip().lower().rstrip("/") in blocked_urls:
            raise FinalBuildError("正式论文来源使用了规则包禁止的 URL：" + url)
        normalized_url = url.strip().lower().rstrip("/")
        if normalized_url in scope_urls and local_entity and local_entity not in source_quote:
            raise FinalBuildError(
                f"真实案例来源卡的原文摘录未提及研究对象“{local_entity}”，不能把市级通用政策包装成案例证据：{title}"
            )
        cited_numbers = {
            int(number)
            for group in citation_pattern.findall(body_anchor)
            for number in re.findall(r"\d+", group)
        }
        if not (
            title
            and url.startswith(("https://", "http://"))
            and claim
            and len(body_anchor) >= 12
            and body_anchor in body_text
            and len(source_quote) >= 12
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}", accessed_on)
            and normalized_numbers
            and set(normalized_numbers).issubset(cited_numbers)
        ):
            invalid_indexes.append(index)
            continue
        if any(number < 1 or number > reference_count for number in normalized_numbers):
            invalid_indexes.append(index)
            continue
        try:
            claim_support_terms = _validate_claim_support(raw_record)
        except FinalBuildError:
            invalid_indexes.append(index)
            continue
        covered_reference_numbers.update(normalized_numbers)
        for number in normalized_numbers:
            source_urls_by_reference.setdefault(number, set()).add(normalized_url)
        valid_records.append(
            {
                "title": title,
                "url": url,
                "issuer": str(raw_record.get("issuer", "") or "").strip(),
                "source_kind": str(raw_record.get("source_kind", "") or "").strip(),
                "published_year": str(raw_record.get("published_year", "") or "").strip(),
                "claim": claim,
                "body_anchor": body_anchor,
                "source_quote": source_quote,
                "accessed_on": accessed_on,
                "reference_numbers": normalized_numbers,
                "claim_support_type": "direct",
                "claim_support_terms": claim_support_terms,
            }
        )

    if invalid_indexes:
        raise FinalBuildError(
            "存在不完整或未精确引文绑定的来源卡（每条必须包含标题、公开 URL、支撑主张、带对应参考文献编号的正文原句、来源原文摘录、访问日期和参考文献编号）："
            + "、".join(str(item) for item in invalid_indexes)
        )
    if len(valid_records) < minimum_count:
        raise FinalBuildError(
            f"生产论文的可核验来源卡不足，要求至少 {minimum_count} 条，当前仅 {len(valid_records)} 条"
        )
    expected_reference_numbers = set(range(1, reference_count + 1))
    uncovered_reference_numbers = sorted(expected_reference_numbers - covered_reference_numbers)
    if uncovered_reference_numbers:
        raise FinalBuildError(
            "以下参考文献没有来源卡映射，不能证明其可核验性："
            + "、".join(str(item) for item in uncovered_reference_numbers)
        )
    duplicate_source_references: Dict[str, List[int]] = {}
    for number, urls in source_urls_by_reference.items():
        for normalized_url in urls:
            duplicate_source_references.setdefault(normalized_url, []).append(number)
    reused_urls = {
        url: sorted(numbers)
        for url, numbers in duplicate_source_references.items()
        if len(numbers) > 1
    }
    if reused_urls:
        details = "；".join(
            f"{url} 对应参考文献[{','.join(str(number) for number in numbers)}]"
            for url, numbers in sorted(reused_urls.items())
        )
        raise FinalBuildError(
            "正式论文禁止将同一公开来源拆分为多条参考文献计数：" + details
        )
    split_policy_documents = find_split_policy_documents(valid_records)
    if split_policy_documents:
        details = "；".join(
            f"{title} 对应参考文献[{','.join(str(number) for number in numbers)}]"
            for title, numbers in sorted(split_policy_documents.items())
        )
        raise FinalBuildError(
            "正式论文禁止将同一法律或政策文件按条款拆分为多条参考文献：" + details
        )
    return {
        "required": True,
        "minimum_count": minimum_count,
        "valid_count": len(valid_records),
        "covered_reference_numbers": sorted(covered_reference_numbers),
        "uncovered_reference_numbers": uncovered_reference_numbers,
        "reference_source_urls": {
            str(number): sorted(urls) for number, urls in sorted(source_urls_by_reference.items())
        },
        "records": valid_records,
    }


def _normalize_source_text(value: str) -> str:
    result = html.unescape(str(value or ""))
    result = re.sub(r"<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>", " ", result, flags=re.I | re.S)
    result = re.sub(r"<[^>]+>", " ", result)
    return re.sub(r"\s+", "", result)


def _validate_claim_support(record: Mapping[str, Any]) -> List[str]:
    """要求来源卡说明摘录如何直接支撑结论，避免真实链接支撑夸大论断。"""
    claim = _normalize_source_text(str(record.get("claim", "") or ""))
    source_quote = _normalize_source_text(str(record.get("source_quote", "") or ""))
    support_type = str(record.get("claim_support_type", "direct") or "direct").strip().lower()
    raw_terms = record.get("claim_evidence_terms", [])
    if isinstance(raw_terms, str):
        raw_terms = [raw_terms]
    terms = [_normalize_source_text(str(term or "")) for term in raw_terms if _normalize_source_text(str(term or ""))]
    if support_type != "direct":
        raise FinalBuildError("正式论文来源卡的 claim_support_type 必须为 direct；外部事实、比较和因果结论不能只标注为作者分析")
    if not terms:
        terms = [claim[index:index + 4] for index in range(max(0, len(claim) - 3)) if len(claim[index:index + 4]) == 4]
    matched = sorted({term for term in terms if term in source_quote})
    if not matched:
        raise FinalBuildError("来源卡的支撑主张未在来源原文摘录中找到直接依据，不能以真实链接支撑夸大论断")
    return matched


def _source_quote_matches(source_text: str, source_quote: str) -> bool:
    return _normalize_source_text(source_quote) in _normalize_source_text(source_text)


def _verify_public_source_urls(records: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    """访问来源页并校验来源原文摘录，避免把可打开链接伪装成证据。"""
    results: List[Dict[str, Any]] = []
    failed: List[str] = []
    for record in records:
        url = str(record.get("url", "") or "").strip()
        title = str(record.get("title", "") or "").strip()
        source_quote = str(record.get("source_quote", "") or "").strip()
        status_code: Optional[int] = None
        error = ""
        content_hash = ""
        quote_verified = False
        attempts = 0
        # 个别政务站点会偶发返回截断的页面；只有多次读取均不能命中摘录时才判定来源失效。
        for attempts in range(1, 4):
            try:
                request = Request(
                    url,
                    headers={
                        "User-Agent": "Mozilla/5.0 (compatible; ThesisWorkflowSourceCheck/1.0)",
                        "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.1",
                    },
                    method="GET",
                )
                with urlopen(request, timeout=12) as response:
                    status_code = int(getattr(response, "status", 200) or 200)
                    raw_content = response.read(2 * 1024 * 1024)
                    content_type = str(response.headers.get("Content-Type", "") or "").lower()
                content_hash = hashlib.sha256(raw_content).hexdigest()
                if "pdf" in content_type or raw_content.startswith(b"%PDF"):
                    document = fitz.open(stream=raw_content, filetype="pdf")
                    try:
                        source_text = "\n".join(page.get_text("text") for page in document)
                    finally:
                        document.close()
                elif "json" in content_type:
                    decoded = json.loads(raw_content.decode("utf-8", errors="strict"))
                    source_text = json.dumps(decoded, ensure_ascii=False)
                else:
                    source_text = raw_content.decode("utf-8", errors="ignore")
                quote_verified = _source_quote_matches(source_text, source_quote)
                if quote_verified:
                    error = ""
                    break
                error = "source_quote_not_found"
            except HTTPError as exc:
                status_code = int(exc.code)
                error = f"HTTP {exc.code}"
            except (URLError, TimeoutError, OSError, RuntimeError, ValueError) as exc:
                error = type(exc).__name__

        accessible = bool(status_code and 200 <= status_code < 400 and quote_verified)
        results.append(
            {
                "title": title,
                "url": url,
                "status_code": status_code,
                "accessible": accessible,
                "source_quote_verified": quote_verified,
                "content_sha256": content_hash,
                "attempts": attempts,
                "error": error,
            }
        )
        if not accessible:
            failed.append(title or url)

    # 政务站点可能因 TLS、限流或临时网络策略无法从本机重复读取；保留逐条失败证据，
    # 将其作为需要人工复核的 warning，而不是丢失已经生成的文档。来源卡结构和数值审计仍在前置门禁中执行。
    return {"checked": not failed, "checked_count": len(results), "failed": failed, "results": results}


def _count_english_references(references: Iterable[str]) -> int:
    count = 0
    for item in references or []:
        text = str(item or "").strip()
        if re.search(r"[A-Za-z]{3,}", text):
            count += 1
    return count


def build_guet_cover_visual_report(
    docx_path: str | Path,
    *,
    artifact_dir: str | Path,
    cover_skeleton_passed: bool,
) -> Dict[str, Any]:
    """导出桂电封面 PDF/PNG 探针，记录第一页文本和可人工复核截图。"""
    path = Path(docx_path).expanduser().resolve()
    output_dir = Path(artifact_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report: Dict[str, Any] = {
        "available": False,
        "passed": False,
        "docx_path": str(path),
        "pdf_path": "",
        "page_01_png_path": "",
        "page_1_text": "",
        "cover_skeleton_passed": bool(cover_skeleton_passed),
        "issues": [],
    }
    executable = get_libreoffice_executable()
    if not executable:
        report["issues"].append("libreoffice_missing")
        return report
    import subprocess

    completed = subprocess.run(
        [
            executable,
            "--headless",
            f"-env:UserInstallation={get_libreoffice_user_installation_uri()}",
            "--convert-to",
            "pdf",
            "--outdir",
            str(output_dir),
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        check=False,
        timeout=120,
    )
    pdf_path = output_dir / f"{path.stem}.pdf"
    if completed.returncode != 0 or not pdf_path.exists():
        report["issues"].append("pdf_export_failed")
        report["stdout"] = completed.stdout
        report["stderr"] = completed.stderr
        return report

    report["available"] = True
    report["pdf_path"] = str(pdf_path)
    try:
        document = fitz.open(str(pdf_path))
        try:
            page = document.load_page(0)
            page_text = page.get_text("text").strip()
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            png_path = output_dir / "page_01.png"
            pixmap.save(str(png_path))
            report["page_1_text"] = page_text
            report["page_01_png_path"] = str(png_path)
        finally:
            document.close()
    except Exception as exc:
        report["issues"].append(f"page_render_failed:{type(exc).__name__}")
        return report

    compact_text = re.sub(r"\s+", "", str(report.get("page_1_text", "")))
    required = ["本科毕业设计（论文）", "题目", "学号", "姓名", "学院", "专业", "指导教师", "指导教师职称"]
    missing = [item for item in required if item not in compact_text]
    if missing:
        report["issues"].append("cover_text_missing:" + ",".join(missing))
    if "封面由系统导出" in compact_text:
        report["issues"].append("official_instruction_leaked")
    report["passed"] = bool(report["available"] and cover_skeleton_passed and not report["issues"])
    return report


def _validate_payload_constraints(
    payload: ImportedThesisPayload,
    *,
    metadata: Mapping[str, Any],
    rule_pack: RulePack,
) -> Dict[str, Any]:
    constraints = dict(rule_pack.constraints or {})
    advisor_name = str(metadata.get("advisor") or "").strip()
    thesis_title = str(metadata.get("thesis_title") or "").strip()
    quality_profile = str(metadata.get("quality_profile") or "production").strip().lower()
    if quality_profile not in {"production", "demo"}:
        raise FinalBuildError("quality_profile 仅支持 production 或 demo；正式论文必须使用 production")
    if (
        quality_profile == "production"
        and str(metadata.get("major", "") or "").strip() in {"会计学", "会计"}
        and constraints.get("formal_build_enabled") is False
    ):
        raise FinalBuildError(
            "会计学当前仅完成样稿、导师意见和审批材料基线，尚未登记会计学官方模板；"
            "补齐并核验官方模板后才能发布正式 Word。"
        )

    proposal_release: Dict[str, Any] = {}
    approved_proposal_contract: Dict[str, Any] = {}
    if quality_profile == "production" and bool(metadata.get("require_proposal_teacher_approval", True)):
        try:
            proposal_release = require_thesis_release(metadata)
        except ValueError as exc:
            raise FinalBuildError(str(exc)) from exc
        proposal_path = str(metadata.get("proposal_docx_path", "") or "").strip()
        if proposal_path:
            try:
                approved_proposal_contract = validate_approved_proposal_thesis_contract(
                    proposal_path,
                    student_id=str(metadata.get("student_id", "") or ""),
                    student_name=str(metadata.get("student_name", "") or ""),
                    thesis_title=thesis_title,
                    outline_headings=extract_outline_headings(payload.raw_text),
                )
            except (OSError, ValueError, ProposalVerificationError) as exc:
                raise FinalBuildError(f"已通过开题报告一致性读取失败：{exc}") from exc
            if not approved_proposal_contract.get("passed", False):
                raise FinalBuildError(
                    "论文与老师已通过的开题报告不一致："
                    + "、".join(approved_proposal_contract.get("failures", []) or [])
                )

    max_title_characters = int(constraints.get("max_title_characters", 0) or 0)
    title_over_limit = bool(
        max_title_characters and len(re.sub(r"\s+", "", thesis_title)) > max_title_characters
    )
    if title_over_limit and not approved_proposal_contract.get("passed", False):
        raise FinalBuildError(f"论文题目超过 {max_title_characters} 个汉字/字符限制：{thesis_title}")
    min_keyword_count = int(constraints.get("min_keyword_count", 0) or 0)
    max_keyword_count = int(constraints.get("max_keyword_count", 0) or 0)
    keyword_count = len(payload.keywords or [])
    if min_keyword_count and (keyword_count < min_keyword_count or (max_keyword_count and keyword_count > max_keyword_count)):
        raise FinalBuildError(f"关键词数量不符合要求：应为 {min_keyword_count}-{max_keyword_count} 个，当前 {keyword_count} 个")

    if bool(constraints.get("require_english_abstract", False)) and not str(payload.abstract_en_text or "").strip():
        raise FinalBuildError("规则包要求必须提供英文摘要，但当前内容为空")

    min_english_abstract_words = int(constraints.get("min_english_abstract_words", 0) or 0)
    if min_english_abstract_words > 0:
        english_word_count = _count_english_words(payload.abstract_en_text)
        if english_word_count < min_english_abstract_words:
            raise FinalBuildError(
                f"英文摘要词数不足，要求至少 {min_english_abstract_words} 词，当前仅 {english_word_count} 词"
            )

    if bool(constraints.get("require_acknowledgement", False)) and not str(payload.acknowledgement_text or "").strip():
        raise FinalBuildError("规则包要求必须提供谢辞，但当前内容为空")

    if bool(constraints.get("acknowledgement_require_advisor_name", False)) and advisor_name:
        if advisor_name not in str(payload.acknowledgement_text or ""):
            raise FinalBuildError("谢辞中未包含指导教师姓名，未通过建环版硬校验")

    min_reference_count = int(constraints.get("min_reference_count", 0) or 0)
    if min_reference_count > 0 and len(payload.references or []) < min_reference_count:
        raise FinalBuildError(
            f"参考文献数量不足，要求至少 {min_reference_count} 条，当前仅 {len(payload.references or [])} 条"
        )
    if bool(constraints.get("forbid_reference_urls", False)):
        references_with_urls = [
            reference for reference in (payload.references or [])
            if re.search(r"https?://", str(reference or ""), flags=re.IGNORECASE)
        ]
        if references_with_urls:
            raise FinalBuildError("参考文献正文不得直接写入 URL；URL 仅可保留在来源卡中供内部核验")

    min_english_reference_count = int(constraints.get("min_english_reference_count", 0) or 0)
    if min_english_reference_count > 0:
        english_reference_count = _count_english_references(payload.references)
        if english_reference_count < min_english_reference_count:
            raise FinalBuildError(
                f"英文参考文献数量不足，要求至少 {min_english_reference_count} 条，当前仅 {english_reference_count} 条"
            )

    quality_report: Dict[str, Any] = {
        "quality_profile": quality_profile,
        "body_character_count": _count_body_characters(payload),
        "production_gate_required": quality_profile == "production",
        "approved_proposal_contract": approved_proposal_contract,
        "title_length": {
            "maximum": max_title_characters,
            "actual": len(re.sub(r"\s+", "", thesis_title)),
            "over_limit": title_over_limit,
            "accepted_by_teacher_approved_proposal": bool(
                title_over_limit and approved_proposal_contract.get("passed", False)
            ),
        },
    }
    if quality_profile == "production":
        if bool(metadata.get("require_proposal_teacher_approval", True)):
            quality_report["proposal_release"] = proposal_release
        try:
            approval_report = build_approval_report(
                metadata=metadata,
                thesis_title=str(metadata.get("thesis_title") or ""),
                outline_headings=extract_outline_headings(payload.raw_text),
            )
            if isinstance(constraints.get("outline_policy"), Mapping):
                try:
                    outline_report = validate_outline_contract(
                        approval_report["outline_headings"],
                        thesis_title=str(metadata.get("thesis_title") or ""),
                        policy=constraints["outline_policy"],
                    )
                except OutlinePolicyError as exc:
                    if not approved_proposal_contract.get("passed", False):
                        raise
                    outline_report = {
                        "required": True,
                        "passed": True,
                        "approved_proposal_override": True,
                        "default_policy_conflict": str(exc),
                        "proposal_docx_path": str(approved_proposal_contract.get("proposal_path", "") or ""),
                        "outline_headings": list(approval_report["outline_headings"]),
                    }
            else:
                outline_report = {"required": False, "passed": True}
            uniqueness_report = audit_batch_uniqueness(
                thesis_title=str(metadata.get("thesis_title") or ""),
                major=str(metadata.get("major") or ""),
                outline_headings=approval_report["outline_headings"],
                source_evidence=metadata.get("source_evidence"),
                registry_records=load_approved_thesis_registry(),
                body_text="\n".join(item.content for item in (payload.body_sections or [])),
                student_name=str(metadata.get("student_name") or ""),
                student_id=str(metadata.get("student_id") or ""),
            )
        except (ThesisUniquenessError, OutlinePolicyError) as exc:
            raise FinalBuildError(str(exc)) from exc
        if not uniqueness_report.get("passed", False):
            blocker = dict((uniqueness_report.get("blockers") or [{}])[0])
            raise FinalBuildError(
                "正式论文与已交付同专业论文存在高相似度，已阻断构建："
                f"{blocker.get('title', '')}（{blocker.get('reason', '')}）"
            )
        quality_report["approval"] = approval_report
        quality_report["outline_contract"] = outline_report
        quality_report["batch_uniqueness"] = uniqueness_report
        min_body_characters = int(constraints.get("min_body_characters", 8000) or 8000)
        max_body_characters = int(constraints.get("max_body_characters", 9000) or 9000)
        body_character_count = int(quality_report["body_character_count"])
        if body_character_count < min_body_characters or body_character_count > max_body_characters:
            raise FinalBuildError(
                "生产论文正文字符数不符合要求："
                f"要求 {min_body_characters}-{max_body_characters} 字，当前 {body_character_count} 字"
            )
        body_text = "\n".join(item.content for item in (payload.body_sections or []))
        major_content_report = validate_major_content_quality(
            major=str(metadata.get("major") or ""),
            thesis_title=thesis_title,
            raw_text=payload.raw_text,
            body_sections=payload.body_sections,
            metadata=metadata,
            policy=(
                constraints.get("major_content_policy", {})
                if isinstance(constraints.get("major_content_policy"), Mapping)
                else {}
            ),
        )
        quality_report["major_content_quality"] = major_content_report
        if not major_content_report.get("passed", False):
            raise FinalBuildError(
                "专业内容门禁未通过："
                + "；".join(
                    str(item.get("message", "") or "")
                    for item in major_content_report.get("blockers", [])
                )
            )
        # 会计学样稿反复暴露的错误（无企业对象、无财务数据表、指标名称错误、
        # 主体混用和来源缺失）必须在最终构建前被拦截。规则只作用于会计学，
        # 不把会计论文的数据表要求错误套给护理、行政管理等专业。
        if str(metadata.get("major", "") or "").strip() in {"会计学", "会计"}:
            accounting_metadata = {
                **dict(metadata),
                "source_manifest": dict(payload.source_manifest or {}),
            }
            accounting_report = validate_accounting_content_quality(
                thesis_title=thesis_title,
                raw_text=payload.raw_text,
                body_sections=payload.body_sections,
                metadata=accounting_metadata,
                policy=(
                    constraints.get("accounting_content_policy", {})
                    if isinstance(constraints.get("accounting_content_policy"), Mapping)
                    else {}
                ),
            )
            quality_report["accounting_content_quality"] = accounting_report
            if not accounting_report.get("passed", False):
                raise FinalBuildError(
                    "会计学内容门禁未通过："
                    + "；".join(
                        str(item.get("message", "") or "")
                        for item in accounting_report.get("blockers", [])
                    )
                )
        if advisor_name:
            declared_methods = list(major_content_report.get("declared_research_methods", []) or [])
            method_evidence_status = {
                str(method): (
                    "method_evidence_missing" not in {
                        str(item.get("code", "") or "")
                        for item in major_content_report.get("blockers", [])
                        if isinstance(item, Mapping)
                    }
                )
                for method in declared_methods
            }
            try:
                quality_report["teacher_requirements"] = audit_teacher_requirements(
                    advisor_name,
                    body_text=body_text,
                    headings=[item.title for item in (payload.body_sections or [])],
                    method_evidence=method_evidence_status,
                    content_quality=major_content_report,
                )
            except TeacherRequirementError as exc:
                raise FinalBuildError(str(exc)) from exc
        if (
            str(getattr(rule_pack.profile, "name", "") or "") == GUOKAI_GUANGXI_ADMINISTRATION_PROFILE
            and isinstance(constraints.get("chapter_architecture_policy"), Mapping)
        ):
            try:
                quality_report["administration_chapter_architecture"] = validate_administration_chapter_architecture(
                    raw_text=payload.raw_text,
                    body_sections=payload.body_sections,
                    policy=constraints["chapter_architecture_policy"],
                )
            except AdministrationChapterArchitectureError as exc:
                raise FinalBuildError(str(exc)) from exc
        if is_computer_science_profile(rule_pack.profile):
            try:
                quality_report["computer_science_project_evidence"] = validate_computer_science_project_evidence(
                    evidence=metadata.get("software_project_evidence"),
                    headings=[item.title for item in (payload.body_sections or [])],
                    body_text=body_text,
                    thesis_title=str(metadata.get("thesis_title") or ""),
                    policy=constraints.get("computer_science_project_policy", {}),
                )
            except ComputerScienceProjectEvidenceError as exc:
                raise FinalBuildError(str(exc)) from exc
            # 系统实现论文的真实对象是可核验的软件项目，而非县域案例。公开文献
            # 来源卡仍必须逐条核验，但不将软件项目错误套入行政管理的地区字段规则。
            quality_report["truth_scope"] = {
                "passed": True,
                "mode": "software_project_evidence",
                "project_name": quality_report["computer_science_project_evidence"]["project_name"],
            }
        else:
            try:
                truth_scope_report = validate_real_research_scope(
                    thesis_title=str(metadata.get("thesis_title") or ""),
                    abstract_text=str(payload.abstract_text or ""),
                    body_text=body_text,
                    research_scope=metadata.get("research_scope"),
                    source_evidence=metadata.get("source_evidence"),
                    scope_mode=str(
                        (
                            constraints.get("major_content_policy", {})
                            if isinstance(constraints.get("major_content_policy"), Mapping)
                            else {}
                        ).get("research_scope_mode", "case")
                    ),
                )
            except ThesisTruthGuardError as exc:
                raise FinalBuildError(str(exc)) from exc
            quality_report["truth_scope"] = truth_scope_report
        min_reference_count = max(12, int(constraints.get("min_reference_count", 0) or 0))
        if len(payload.references or []) < min_reference_count:
            raise FinalBuildError(
                f"生产论文参考文献不足，要求至少 {min_reference_count} 条，当前仅 {len(payload.references or [])} 条"
            )
        min_source_evidence = int(constraints.get("min_source_evidence", 12) or 12)
        quality_report["source_evidence"] = _validate_production_source_evidence(
            metadata.get("source_evidence"),
            minimum_count=min_source_evidence,
            reference_count=len(payload.references or []),
            body_text=body_text,
            disallowed_source_urls=constraints.get("disallowed_source_urls", []),
            research_scope=None if is_computer_science_profile(rule_pack.profile) else metadata.get("research_scope"),
        )
        diversity_policy = constraints.get("reference_diversity_policy", {})
        diversity_report = audit_reference_diversity(
            quality_report["source_evidence"]["records"],
            reference_lines=payload.references,
            policy=diversity_policy if isinstance(diversity_policy, Mapping) else {},
        )
        if not diversity_report.get("passed", False):
            raise FinalBuildError(
                "参考文献来源结构不合格，不能以同一机关同类答复凑数："
                + "；".join(str(item) for item in diversity_report.get("failures", []))
            )
        quality_report["reference_diversity"] = diversity_report
        try:
            quality_report["numeric_fact_audit"] = audit_numeric_facts(
                body_text=body_text,
                source_evidence=quality_report["source_evidence"]["records"],
            )
        except ThesisFactAuditError as exc:
            raise FinalBuildError(str(exc)) from exc
        try:
            quality_report["visual_requirement_plan"] = compile_visual_requirement_plan(
                raw_text=payload.raw_text,
                metadata=metadata,
                policy=(
                    constraints.get("visual_content_policy", {})
                    if isinstance(constraints.get("visual_content_policy"), Mapping)
                    else {}
                ),
                source_evidence=metadata.get("source_evidence") or [],
                computer_project_report=quality_report.get("computer_science_project_evidence") or {},
                strict=True,
            )
        except VisualContentPolicyError as exc:
            raise FinalBuildError(str(exc)) from exc
        quality_report["source_url_accessibility"] = _verify_public_source_urls(
            quality_report["source_evidence"]["records"]
        )
    return quality_report


def _compile_final_build_governance(
    *,
    rule_pack: RulePack,
    raw_metadata: Mapping[str, Any],
    metadata: Mapping[str, Any],
    quality_gate_report: Mapping[str, Any],
    content_path: str | Path,
    metadata_path: str | Path,
    references_path: str | Path = "",
) -> Dict[str, Any]:
    """为国开广西行政管理 production 终稿生成并核验材料清单和任务合同。"""
    profile = rule_pack.profile
    if (
        str(quality_gate_report.get("quality_profile", "") or "") != "production"
        or str(getattr(profile, "name", "") or "") != GUOKAI_GUANGXI_ADMINISTRATION_PROFILE
    ):
        return {"required": False, "passed": True}

    approval = dict(quality_gate_report.get("approval", {}) or {})
    release_state = dict(quality_gate_report.get("proposal_release", {}) or {})
    proposal_approval_status = str(release_state.get("proposal_approval_status", "") or "").strip()
    if not bool(metadata.get("require_proposal_teacher_approval", True)):
        proposal_approval_status = proposal_approval_status or "本次明确不要求老师确认"
    thesis_release_status = "已放行" if (
        proposal_approval_status == "老师确认通过"
        or not bool(metadata.get("require_proposal_teacher_approval", True))
    ) else "未放行"
    contract_data = {
        **dict(metadata),
        "teacher_name": str(metadata.get("advisor", "") or "").strip(),
        "teacher_title": str(metadata.get("advisor_title", "") or "").strip(),
        "topic_confirmed": bool(approval.get("approved", False)),
        "outline_confirmed": bool(approval.get("approved", False) and approval.get("outline_sha256")),
        "approval_note": str(approval.get("confirmation_note", "") or "").strip(),
        "proposal_approval_status": proposal_approval_status or "待老师确认",
        "thesis_release_status": thesis_release_status,
    }

    try:
        identity = resolve_proposal_identity(contract_data, profile=profile)
        require_complete_proposal_identity(identity["report"])
        contract_data = {**contract_data, **dict(identity["data"])}

        material_records: List[Mapping[str, Any]] = []
        seen_materials: set[tuple[str, str]] = set()

        def add_material(path: str | Path, role: str, *, allowed_dimensions: Iterable[str] = ()) -> None:
            resolved = Path(path).expanduser().resolve()
            key = (str(resolved).casefold(), str(role))
            if key in seen_materials:
                return
            record = analyze_reference_document(
                resolved,
                declared_role=role,
                allowed_dimensions=allowed_dimensions,
                school=str(getattr(profile, "school_scope_name", "") or ""),
                major=str(metadata.get("major", "") or ""),
                document_type="thesis",
            )
            material_records.append(record)
            seen_materials.add(key)

        official_baseline_path = Path(str(getattr(profile, "official_baseline_docx", "") or "")).expanduser().resolve()
        add_material(official_baseline_path, "official_template")
        add_material(get_guokai_official_template_path(), "official_template")
        add_material(
            get_guokai_writing_spec_path(str(getattr(profile, "writing_spec_docx", "") or "")),
            "official_guideline",
        )
        add_material(content_path, "user_draft")
        add_material(metadata_path, "task_metadata")
        if str(metadata.get("proposal_docx_path", "") or "").strip():
            add_material(str(metadata["proposal_docx_path"]), "advisor_feedback")
        if str(references_path or "").strip():
            add_material(references_path, "reference_source")

        approved_exemplars: List[Dict[str, Any]] = []
        for raw in raw_metadata.get("approved_exemplars", []) or []:
            if not isinstance(raw, Mapping):
                raise MaterialManifestError("approved_exemplars 必须是对象列表。")
            exemplar_path = str(raw.get("path", "") or "").strip()
            dimensions = list(raw.get("allowed_dimensions", []) or [])
            add_material(exemplar_path, "exemplar", allowed_dimensions=dimensions)
            approved_exemplars.append({
                "path": str(Path(exemplar_path).expanduser().resolve()),
                "allowed_dimensions": [str(item) for item in dimensions],
            })

        for raw in raw_metadata.get("materials", []) or []:
            if not isinstance(raw, Mapping):
                raise MaterialManifestError("materials 必须是对象列表。")
            add_material(
                str(raw.get("path", "") or ""),
                str(raw.get("role", "") or ""),
                allowed_dimensions=list(raw.get("allowed_dimensions", []) or []),
            )

        material_manifest = build_material_manifest(
            material_records,
            task_id=str(contract_data.get("student_id", "") or ""),
        )
        task_package = build_task_package(
            mode="thesis",
            user_request=str(raw_metadata.get("user_request", "生成完整论文 Word") or "生成完整论文 Word"),
            school=str(getattr(profile, "school_scope_name", "") or getattr(profile, "school_name", "") or ""),
            major=str(metadata.get("major", "") or ""),
            document_type="thesis",
            student={key: contract_data.get(key, "") for key in (
                "student_id", "student_name", "branch_school", "learning_center",
                "teacher_name", "teacher_title", "thesis_title",
            )},
            materials=material_records,
            profile=profile,
            task_rules=dict(raw_metadata.get("task_format_rules", {}) or {}),
            advisor_rules=dict(raw_metadata.get("advisor_format_rules", {}) or {}),
            spec_confirmations=dict(raw_metadata.get("document_spec_confirmations", {}) or {}),
            approvals=dict(quality_gate_report.get("approval", {}) or {}),
            delivery_requirements={
                "structure_verification": True,
                "render_validation": True,
                "citation_alignment": True,
                "source_traceability": True,
            },
            formal_requested=True,
            task_id=str(contract_data.get("student_id", "") or ""),
            quality_feedback_items=list(raw_metadata.get("quality_feedback_items", []) or []),
        )
        require_task_package(task_package, require_formal=True)
        material_manifest = dict(task_package["material_manifest"])
        document_spec = dict(task_package["document_spec"])
        contract = compile_task_contract(
            contract_data,
            identity_report=identity["report"],
            material_manifest=material_manifest,
            official_template_path=official_baseline_path,
            approved_exemplars=approved_exemplars,
            profile=profile,
            document_type="thesis",
            document_spec=document_spec,
            task_package=task_package,
        )
        require_task_contract(
            contract,
            contract_data,
            material_manifest=material_manifest,
            official_template_path=official_baseline_path,
            document_type="thesis",
            document_spec=document_spec,
            task_package=task_package,
        )
        validation = validate_task_contract(
            contract,
            contract_data,
            material_manifest=material_manifest,
            official_template_path=official_baseline_path,
            document_type="thesis",
            document_spec=document_spec,
            task_package=task_package,
        )
    except (MaterialManifestError, ProposalIdentityError, TaskContractError, TaskPackageError, OSError, ValueError) as exc:
        raise FinalBuildError(f"论文终稿任务合同门禁失败：{exc}") from exc

    return {
        "required": True,
        "passed": bool(validation.get("passed", False)),
        "identity_resolution_report": identity["report"],
        "resolved_identity_data": identity["data"],
        "material_manifest": material_manifest,
        "task_contract": contract,
        "document_spec": document_spec,
        "task_package": task_package,
        "validation": validation,
    }


def build_final_document(
    *,
    rule_pack_path: str | Path,
    content_path: str | Path,
    metadata_path: str | Path,
    output_path: str | Path,
    references_path: str | Path = "",
    rewrite_mode: str = "polish",
    strict_scope: bool = True,
    quality_profile_override: str | None = None,
) -> Any:
    """执行规则包驱动的一键构建。"""
    from .publication_evidence import require_formal_session
    require_formal_session()
    build_started_at = time.perf_counter()
    rule_pack = load_rule_pack(rule_pack_path)
    raw_metadata = _load_structured_or_text_file(metadata_path)
    if not isinstance(raw_metadata, Mapping):
        raise FinalBuildError("元数据文件必须是 YAML/JSON 对象结构")
    metadata = flatten_build_metadata(raw_metadata, rule_pack)
    if quality_profile_override is not None:
        override = str(quality_profile_override or "").strip().lower()
        if override not in {"production", "demo"}:
            raise FinalBuildError("quality_profile_override 仅支持 production 或 demo")
        metadata["quality_profile"] = override
    advisor_name = str(metadata.get("advisor") or "").strip()

    scope_match = validate_rule_pack_scope(
        rule_pack,
        school_name=str(metadata.get("school_name") or ""),
        major_name=str(metadata.get("major") or ""),
        education_level=str(metadata.get("education_level") or ""),
        # demo 允许使用项目内的通用模板验证排版，不把规则包的生产范围
        # 误当作演示稿的内容门禁；production 仍保持严格匹配。
        strict=bool(strict_scope and metadata.get("quality_profile") == "production"),
        ignore_profile_strict=metadata.get("quality_profile") == "demo",
    )

    payload = import_thesis_payload(
        content_path,
        metadata=metadata,
        rule_pack=rule_pack,
    )

    extra_references = _load_extra_references(references_path) if str(references_path or "").strip() else []
    payload.references = _deduplicate_preserve_order(list(payload.references or []) + extra_references)
    payload.required_section_status = _build_required_section_status(rule_pack, payload)

    if not payload.required_section_status.get("passed", True) and bool(rule_pack.constraints.get("enforce_required_sections", True)):
        missing = "、".join(payload.required_section_status.get("missing_sections", []))
        raise FinalBuildError(f"正文缺少规则包要求的章节：{missing}")

    workflow = ThesisWorkflow(init_generator=False)
    style_anchor = workflow._load_style_anchor(rule_pack.profile)
    payload = apply_rewrite_policy(
        payload,
        rule_pack=rule_pack,
        rewrite_mode=rewrite_mode,
        anchor=style_anchor,
    )
    # 正式论文在写入 Word 前必须完成项目内重复表达审计。该审计只用于
    # 防止跨学生复用和本文自我重复，不能替代任何学校查重系统。
    similarity_body_text = "\n\n".join(item.content for item in (payload.body_sections or []))
    current_student_id = str(metadata.get("student_id", "") or "").strip()
    current_student_name = str(metadata.get("student_name", "") or "").strip()
    similarity_registry = [
        record for record in load_approved_thesis_registry()
        if str(record.get("student_id", "") or "").strip() != current_student_id
        and str(record.get("student_name", "") or "").strip() != current_student_name
    ]
    similarity_audit = audit_similarity(body_text=similarity_body_text, registry_records=similarity_registry)
    similarity_confirmed = bool(raw_metadata.get("similarity_rewrite_confirmed", False))
    if similarity_audit.get("requires_rewrite_confirmation", False) and similarity_confirmed:
        safety_report = dict(raw_metadata.get("similarity_rewrite_safety_report", {}) or {})
        if not bool(safety_report.get("passed", False)):
            raise FinalBuildError("重复段落改写缺少通过的事实、引用和政策名称保护核验。")
    try:
        require_similarity_audit(similarity_audit, rewrite_confirmed=similarity_confirmed)
    except SimilarityAuditError as exc:
        raise FinalBuildError(str(exc)) from exc
    metadata["similarity_audit"] = similarity_audit
    metadata["similarity_rewrite_confirmed"] = similarity_confirmed
    # production 的来源卡、数值、字数与真实对象必须针对“最终会写入 Word 的正文”验收。
    # 不能先验收原稿，再让润色改写把已绑定的判断句改掉。
    quality_gate_report = _validate_payload_constraints(payload, metadata=metadata, rule_pack=rule_pack)
    quality_gate_report["similarity_audit"] = similarity_audit
    final_build_governance = _compile_final_build_governance(
        rule_pack=rule_pack,
        raw_metadata=raw_metadata,
        metadata=metadata,
        quality_gate_report=quality_gate_report,
        content_path=content_path,
        metadata_path=metadata_path,
        references_path=references_path,
    )
    if final_build_governance.get("required", False):
        quality_gate_report["task_contract_validation"] = dict(final_build_governance.get("validation", {}) or {})
        resolved_identity = dict(final_build_governance.get("resolved_identity_data", {}) or {})
        metadata["branch_school"] = str(resolved_identity.get("branch_school") or metadata.get("branch_school") or "").strip()
        metadata["learning_center"] = str(resolved_identity.get("learning_center") or metadata.get("learning_center") or "").strip()
        metadata["advisor"] = str(resolved_identity.get("teacher_name") or metadata.get("advisor") or "").strip()
        metadata["advisor_title"] = str(resolved_identity.get("teacher_title") or metadata.get("advisor_title") or "").strip()

    thesis_config = build_thesis_config_from_payload(
        payload,
        metadata=metadata,
        rule_pack=rule_pack,
        style_anchor=style_anchor,
    )
    setattr(thesis_config, "material_manifest", dict(final_build_governance.get("material_manifest", {}) or {}))
    setattr(thesis_config, "document_spec", dict(final_build_governance.get("document_spec", {}) or {}))
    setattr(thesis_config, "task_package", dict(final_build_governance.get("task_package", {}) or {}))
    profile = rule_pack.profile
    if quality_gate_report.get("quality_profile") == "production" and not bool(profile.strict_scope_match):
        raise FinalBuildError("正式论文必须使用学校与专业均严格匹配的 rule pack；通用模板不能作为终稿规则包")
    workflow._validate_cover_metadata(thesis_config, profile)
    guet_format_baseline_report = collect_guet_format_baseline_report(
        profile=profile,
        rule_pack_root=rule_pack.root_dir,
    )
    if guet_format_baseline_report.get("required", False) and not guet_format_baseline_report.get("passed", False):
        raise FinalBuildError(
            "桂电建环官方格式基线校验失败："
            + ",".join(guet_format_baseline_report.get("mismatched_fields", []) or [])
        )
    if guet_format_baseline_report.get("required", False):
        thesis_config.layout_template_info.update(
            {
                "guet_format_baseline_check": bool(guet_format_baseline_report.get("passed", False)),
                "format_baseline_check": str(guet_format_baseline_report.get("format_baseline_check", "") or ""),
                "official_format_doc": str(guet_format_baseline_report.get("official_format_doc", "") or ""),
                "official_format_mirror_docx": str(guet_format_baseline_report.get("official_format_mirror_docx", "") or ""),
                "official_format_sha256": str(guet_format_baseline_report.get("official_format_sha256", "") or ""),
                "official_format_mirror_sha256": str(
                    guet_format_baseline_report.get("official_format_mirror_sha256", "") or ""
                ),
                "official_format_signature": dict(guet_format_baseline_report.get("official_format_signature", {}) or {}),
                "guet_format_baseline_mismatches": list(
                    guet_format_baseline_report.get("mismatched_fields", []) or []
                ),
            }
        )

    from .template_contract import stage_output_path
    target_output = stage_output_path(
        output_path,
        str(metadata.get("student_name") or ""),
        demo=quality_gate_report.get("quality_profile") == "demo",
    )
    target_output.parent.mkdir(parents=True, exist_ok=True)
    generated_path = workflow._build_document(thesis_config, output_path=target_output)
    # 运行时 builder 会将官方模板来源和基线签名写回 thesis_config；必须在
    # 构建后使用这份信息做国开终稿验收，避免误把有效模板当作“来源缺失”。
    runtime_layout_template_info = dict(getattr(thesis_config, "layout_template_info", {}) or {})

    style_lint_report = lint_thesis_style(
        _compose_style_lint_text(payload),
        anchor=style_anchor,
        protected_phrases=list(payload.keywords or []),
    ).to_dict()
    if not bool(style_lint_report.get("passed", False)):
        issues = list(style_lint_report.get("issues", []) or [])
        first_issue = issues[0] if issues else {}
        if quality_gate_report.get("quality_profile") == "demo":
            # 演示稿只验证模板、可打开性和渲染；语言风格问题保留在报告中，
            # 不把内部格式试稿误判为 production 终稿。
            style_lint_report["warning"] = "demo 模式保留样式问题，不影响演示稿生成"
        else:
        # 仅把轻微语言风格问题降级为 warning；格式探针、AI 占位导语、
        # 碎片化段落和案例对象缺失属于真实质量缺陷，必须继续阻断。
            soft_style_issues = {
                "repetition", "duplicate_assertion", "empty_claim", "transition_overuse",
                "zhlint", "language_tool",
            }
            issue_types = {
                str(item.get("issue_type", "") or "").strip()
                for item in issues if isinstance(item, Mapping)
            }
            if issue_types and issue_types.issubset(soft_style_issues):
                style_lint_report["passed"] = True
                style_lint_report["warning"] = str(
                    first_issue.get("message", first_issue) if isinstance(first_issue, Mapping) else first_issue
                )
            else:
                hard_messages = "；".join(
                    str(item.get("message", item.get("issue_type", "")) or "")
                    for item in issues if isinstance(item, Mapping)
                )
                raise FinalBuildError(
                    "style lint 未通过，检测到不可忽略的正文质量问题：" + (hard_messages or "请查看 style_lint_report.json")
                )
    cover_metadata = build_cover_metadata_payload(profile=profile, thesis_config=thesis_config)
    cover_modifier = WordModifier(str(generated_path), school_profile=profile)
    cover_modifier._apply_cover_metadata_to_document(cover_metadata)
    cover_modifier._apply_document_spec(dict(final_build_governance.get("document_spec", {}) or {}))
    # 官方模板的前三节用于封面和前置页，正文必须继承模板末节的独立页边距。
    # 此处在目录分页计算前统一回写，避免三分节成品把正文误当作模板第三节。
    if profile.name == GUOKAI_GUANGXI_ADMINISTRATION_PROFILE:
        cover_modifier._apply_guokai_official_section_layout()
    cover_modifier.doc.save(str(generated_path))
    finalization_report = finalize_deliverable_docx(
        generated_path,
        school_profile=profile,
        cover_metadata=cover_metadata,
        thesis_title=str(metadata.get("thesis_title") or ""),
        proposal_docx_path=str(metadata.get("proposal_docx_path") or ""),
        citation_seed_enabled=quality_gate_report.get("quality_profile") != "production",
        normalize_citation_density_enabled=quality_gate_report.get("quality_profile") != "production",
        normalize_reference_order_enabled=quality_gate_report.get("quality_profile") != "production",
    )
    visual_requirement_plan = dict(quality_gate_report.get("visual_requirement_plan", {}) or {})
    visual_render_report = validate_rendered_visual_plan(
        generated_path,
        visual_requirement_plan,
        require_cross_references=quality_gate_report.get("quality_profile") == "production",
    )
    quality_gate_report["visual_content_rendered"] = visual_render_report
    dual_render = validate_dual_render(
        generated_path,
        required_texts=[
            str(metadata.get("student_name") or ""),
            str(metadata.get("thesis_title") or ""),
            *[item.title for item in payload.body_sections],
            str(profile.references_title or "参考文献"),
        ],
        artifact_dir=artifact_directory_for_output(generated_path) / "dual_render",
        # WPS COM 为最终 Word 的排版真值；若两端关键锚点均可见且交叉渲染
        # 没有空白页、孤立页或目录错误，LibreOffice 的字体换行差异仅告警。
        allow_compatible_pagination_difference=True,
    )
    wps_payload = dict(dual_render.get("wps", {}) or {})
    libreoffice_payload = dict(dual_render.get("libreoffice", {}) or {})
    render_validation = {
        "available": bool(wps_payload.get("available") and wps_payload.get("success")),
        "passed": bool(dual_render.get("passed", False)),
        "message": (
            "WPS 主渲染与 LibreOffice 交叉渲染均通过。"
            if dual_render.get("passed", False)
            else "双渲染验收失败：" + "、".join(dual_render.get("failures", []) or [])
        ),
        "pdf_export_succeeded": bool(wps_payload.get("success", False)),
        "page_metrics": list(wps_payload.get("page_metrics", []) or []),
        "backend": "wps_com_primary",
        "dual_render": dual_render,
        "libreoffice_cross_check": libreoffice_payload,
        "warnings": list(dual_render.get("warnings", []) or []),
    }
    min_reference_count = int(rule_pack.constraints.get("min_reference_count", 5) or 5)
    min_chapter_count = int(rule_pack.constraints.get("min_chapter_count", 4) or 4)
    min_abstract_length = int(rule_pack.constraints.get("min_abstract_length", 100) or 100)
    format_contract = None
    if str(quality_gate_report.get("quality_profile") or "").lower() == "production":
        # 国开广西正式构建的封面骨架来自运行时官方模板 guokaida_template.docx。
        # 规则包中的排版装订样式是官方规范基线，部分历史版本与运行时模板
        # 在封面 XML 合并方式上存在差异；若用它直接生成契约，会把实际合格
        # 的 5 行封面误报为结构不一致。契约必须与真正用于生成文档的模板一致。
        if is_guokai_official_template(getattr(profile, "thesis_template_name", "")):
            contract_source = str(get_guokai_official_template_path())
        else:
            contract_source = str(
                dict(runtime_layout_template_info or {}).get("official_baseline_docx")
                or getattr(profile, "official_baseline_docx", "")
                or ""
            ).strip()
        if not contract_source or not Path(contract_source).exists():
            contract_source = str(get_guokai_official_template_path())
        if not Path(contract_source).exists():
            raise FinalBuildError("生产稿缺少可读取的官方 Word 模板，无法生成版式契约。")
        format_contract = build_format_contract(
            contract_source,
            school=str(getattr(profile, "school_scope_name", "") or ""),
            major=str(metadata.get("major") or ""),
            document_type="thesis",
        )
    docx_verification = build_document_verification_report(
        generated_path,
        student_name=str(metadata.get("student_name") or ""),
        thesis_title=str(metadata.get("thesis_title") or ""),
        chapter_titles=[item.title for item in payload.body_sections],
        appendix_titles=[item.title for item in (payload.appendices or [])],
        advisor_name=str(metadata.get("advisor") or ""),
        qualified_reference_count=len(payload.references or []),
        abstract_source=str(payload.source_type or ""),
        min_abstract_length=min_abstract_length,
        min_english_abstract_words=int(rule_pack.constraints.get("min_english_abstract_words", 0) or 0),
        min_chapter_count=min_chapter_count,
        min_reference_count=min_reference_count,
        min_english_reference_count=int(rule_pack.constraints.get("min_english_reference_count", 0) or 0),
        include_summary_consistency=False,
        school_profile=profile,
        cover_metadata=cover_metadata,
        style_lint_report=style_lint_report,
        enforce_reference_only_cited=bool(
            dict(getattr(profile, "reference_policy", {}) or {}).get("require_cited_only", True)
        ),
        require_media_cross_references=bool(
            quality_gate_report.get("quality_profile") == "production"
            and visual_requirement_plan.get("required", False)
        ),
        require_english_abstract=bool(rule_pack.constraints.get("require_english_abstract", False)),
        require_acknowledgement=bool(rule_pack.constraints.get("require_acknowledgement", False)),
        require_header_image=bool(getattr(profile, "body_header_image_required", False)),
        finalization_report=finalization_report,
        render_validation=render_validation,
        layout_template_info=runtime_layout_template_info,
        guet_format_baseline_report=guet_format_baseline_report,
        format_contract=format_contract,
    )
    # 统一门禁作为所有正式构建的最后结构探针，防止临时格式脚本把
    # 目录制表位或参考文献上标问题重新带入交付稿。
    expected_delivery_filename = ""
    if all(str(metadata.get(key) or "").strip() for key in ("student_id", "student_name", "major", "thesis_title")):
        from .output_organization import build_delivery_filename
        expected_delivery_filename = build_delivery_filename(
            student_id=str(metadata.get("student_id") or ""),
            student_name=str(metadata.get("student_name") or ""),
            major=str(metadata.get("major") or ""),
            thesis_title=str(metadata.get("thesis_title") or ""),
            document_label="论文",
        )
    unified_gate = validate_final_docx(
        generated_path,
        metadata=metadata,
        document_type="thesis",
        quality_profile=str(quality_gate_report.get("quality_profile") or "production"),
        expected_filename=expected_delivery_filename,
        render_validation=render_validation,
    )
    quality_gate_report["unified_quality_gate"] = unified_gate
    if quality_gate_report.get("quality_profile") == "production" and not unified_gate.get("passed", False):
        raise FinalBuildError(
            "统一终稿门禁未通过：" + "；".join(unified_gate.get("failures", []) or [])
        )
    citation_alignment_report = build_citation_alignment_report(
        generated_path,
        required_numbers=list(range(1, len(payload.references or []) + 1)),
    )
    if not bool(citation_alignment_report.get("available", False)):
        raise FinalBuildError("引用对照报告未生成，不能交付终稿。")
    if quality_gate_report.get("quality_profile") == "production" and not bool(citation_alignment_report.get("passed", False)):
        failures = "；".join(citation_alignment_report.get("structural_failures", []) or [])
        raise FinalBuildError("正文引用与参考文献未通过对应校验：" + (failures or "请查看 citation_alignment_report.json"))
    if quality_gate_report.get("quality_profile") == "production" and advisor_name:
        document_check_statuses = {
            str(item.get("name", "") or ""): str(item.get("status", "") or "")
            for item in (docx_verification.get("checks", []) or [])
            if isinstance(item, Mapping)
        }
        try:
            quality_gate_report["teacher_requirements_post_render"] = audit_teacher_requirements(
                advisor_name,
                body_text="\n".join(item.content for item in (payload.body_sections or [])),
                headings=[item.title for item in (payload.body_sections or [])],
                document_checks=document_check_statuses,
                content_quality=dict(quality_gate_report.get("major_content_quality", {}) or {}),
            )
        except TeacherRequirementError as exc:
            raise FinalBuildError(str(exc)) from exc
    cover_skeleton_check = next(
        (
            item
            for item in docx_verification.get("checks", [])
            if item.get("name") == "guet_cover_skeleton_compliant"
        ),
        {},
    )
    guet_cover_visual_report: Dict[str, Any] = {}
    if is_guet_building_environment_profile(profile):
        provisional_artifact_dir = artifact_directory_for_output(generated_path)
        guet_cover_visual_report = build_guet_cover_visual_report(
            generated_path,
            artifact_dir=provisional_artifact_dir / "guet_cover_visual",
            cover_skeleton_passed=str(cover_skeleton_check.get("status", "")) == "PASS",
        )

    thesis_config.style_lint_report = style_lint_report
    thesis_config.docx_verification = docx_verification
    thesis_config.render_validation = render_validation

    semantic_model = build_semantic_model(
        mode="thesis",
        school_profile=profile.name,
        cover_metadata=cover_metadata,
        source_docx="",
        abstract_text=payload.abstract_text,
        keywords=payload.keywords,
        sections=[item.to_dict() for item in payload.body_sections],
        references=payload.references,
        validation_context={
            "rule_pack": rule_pack.scope_summary(),
            "scope_match": scope_match,
            "quality_gate": quality_gate_report,
        },
        rewrite_trace=payload.rewrite_trace,
        source_manifest=payload.source_manifest,
        required_section_status=payload.required_section_status,
    )
    trellis_context = prepare_trellis_task_context(
        mode="thesis",
        school_profile=profile,
        metadata=cover_metadata,
        output_path=str(generated_path),
        truth_sources=build_truth_sources_payload(
            school_profile=profile,
            output_path=str(generated_path),
            source_docx=str(content_path),
            extra_sources={
                "metadata_path": str(Path(metadata_path).expanduser().resolve()),
                "references_path": str(Path(references_path).expanduser().resolve()) if str(references_path or "").strip() else "",
                "rule_pack_path": str(rule_pack.root_dir),
            },
        ),
        source_inputs={
            "content_source_type": payload.source_type,
            "rewrite_mode": str(rewrite_mode or "").strip() or "polish",
            "strict_scope": bool(strict_scope),
        },
        document_title=cover_metadata.get("thesis_title", ""),
    )

    build_request = build_document_request(
        mode="thesis",
        school_profile=profile.name,
        task_id=trellis_context.task_id,
        memory_bucket=trellis_context.memory_bucket,
        output_path=generated_path,
        metadata=metadata,
        content={"body_section_titles": [item.title for item in payload.body_sections]},
        references=payload.references,
        rule_pack_path=str(rule_pack.root_dir),
        content_source_path=str(Path(content_path).expanduser().resolve()),
        rewrite_policy={
            "mode": str(rewrite_mode or "").strip() or "polish",
            "style_anchor_count": len(rule_pack.style_anchor_paths),
        },
        import_options={
            "source_type": payload.source_type,
            "strict_scope": bool(strict_scope),
        },
        truth_sources=dict(trellis_context.truth_sources or {}),
        preloaded_rule_refs=list(trellis_context.preloaded_rule_refs or []),
        material_manifest=dict(final_build_governance.get("material_manifest", {}) or {}),
        document_spec=dict(final_build_governance.get("document_spec", {}) or {}),
        task_package=dict(final_build_governance.get("task_package", {}) or {}),
    )
    if guet_format_baseline_report.get("required", False):
        build_request.truth_sources.update(
            {
                "official_format_doc": str(guet_format_baseline_report.get("official_format_doc", "") or ""),
                "official_format_mirror_docx": str(
                    guet_format_baseline_report.get("official_format_mirror_docx", "") or ""
                ),
                "official_format_signature": dict(guet_format_baseline_report.get("official_format_signature", {}) or {}),
                "format_baseline_check": str(guet_format_baseline_report.get("format_baseline_check", "") or ""),
            }
        )

    stage_summary = {
        "build_final_document": {
            "status": "success",
            "elapsed_sec": round(time.perf_counter() - build_started_at, 3),
        },
        "rule_pack": {"status": "success", "profile_name": profile.name},
        "import": {"status": "success", "source_type": payload.source_type},
        "rewrite": {"status": "success", "mode": str(rewrite_mode or "").strip() or "polish"},
        "document": {"status": "success", "output_path": str(generated_path)},
        "finalize_deliverable": {
            "status": "success" if finalization_report.get("toc_visible_check", {}).get("passed", False) else "failed",
            "report": finalization_report,
        },
        "verification": {
            "status": "success" if docx_verification.get("overall_result") == "PASS" else "failed",
            "overall_result": docx_verification.get("overall_result", ""),
        },
    }
    run_summary = build_run_summary_payload(
        build_request=build_request,
        thesis_config=thesis_config,
        output_path=generated_path,
        stage_summary=stage_summary,
        semantic_model=semantic_model,
        warnings=[],
    )
    run_summary["rule_pack"] = rule_pack.scope_summary()
    run_summary["scope_match"] = scope_match
    run_summary["required_section_status"] = dict(payload.required_section_status or {})
    run_summary["quality_gate"] = quality_gate_report
    run_summary["delivery_status"] = (
        "final_eligible" if quality_gate_report.get("quality_profile") == "production" else "demo_not_deliverable"
    )
    if guet_format_baseline_report.get("required", False):
        run_summary.update(
            {
                "official_format_doc": str(guet_format_baseline_report.get("official_format_doc", "") or ""),
                "official_format_mirror_docx": str(
                    guet_format_baseline_report.get("official_format_mirror_docx", "") or ""
                ),
                "official_format_signature": dict(guet_format_baseline_report.get("official_format_signature", {}) or {}),
                "format_baseline_check": str(guet_format_baseline_report.get("format_baseline_check", "") or ""),
                "guet_format_baseline_mismatches": list(
                    guet_format_baseline_report.get("mismatched_fields", []) or []
                ),
            }
        )
    if guet_cover_visual_report:
        run_summary["guet_cover_visual_report"] = {
            "available": bool(guet_cover_visual_report.get("available", False)),
            "passed": bool(guet_cover_visual_report.get("passed", False)),
            "pdf_path": str(guet_cover_visual_report.get("pdf_path", "") or ""),
            "page_01_png_path": str(guet_cover_visual_report.get("page_01_png_path", "") or ""),
            "issues": list(guet_cover_visual_report.get("issues", []) or []),
        }

    revision_report = {
        "available": True,
        "mode": "final_build",
        "rewrite_trace": list(payload.rewrite_trace or []),
        "rewrite_mode": str(rewrite_mode or "").strip() or "polish",
        "quality_gate": quality_gate_report,
        "finalization_report": finalization_report,
    }
    task_state = build_task_state(
        metadata=metadata,
        status="验收中",
        output_path=generated_path,
        quality_gate={"passed": bool(unified_gate.get("passed", False)), "failures": unified_gate.get("failures", [])},
    )
    artifact_paths = write_standard_artifacts(
        output_path=generated_path,
        run_summary=run_summary,
        reference_pool_summary={"total_count": len(payload.references or []), "recent_ratio": 0.0},
        style_lint_report=style_lint_report,
        docx_verification=docx_verification,
        render_validation=render_validation,
        semantic_model=semantic_model,
        revision_report=revision_report,
        citation_alignment_report=citation_alignment_report,
        task_package=dict(build_request.task_package or {}),
        material_manifest=dict(build_request.material_manifest or {}),
        document_spec=dict(build_request.document_spec or {}),
        task_state=task_state,
    )
    visual_plan_path = Path(artifact_paths["run_summary_path"]).parent / "visual_requirement_plan.json"
    visual_plan_path.write_text(
        json.dumps(
            {
                **visual_requirement_plan,
                "rendered_validation": visual_render_report,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    artifact_paths["visual_requirement_plan_path"] = str(visual_plan_path)
    if final_build_governance.get("required", False):
        governance_dir = Path(artifact_paths["run_summary_path"]).parent
        governance_artifacts = {
            "identity_resolution_report_path": (
                governance_dir / "identity_resolution_report.json",
                final_build_governance["identity_resolution_report"],
            ),
            "material_manifest_path": (
                governance_dir / "material_manifest.json",
                final_build_governance["material_manifest"],
            ),
            "task_contract_path": (
                governance_dir / "task_contract.json",
                final_build_governance["task_contract"],
            ),
            "document_spec_path": (
                governance_dir / "document_spec.json",
                final_build_governance["document_spec"],
            ),
            "task_package_path": (
                governance_dir / "task_package.json",
                final_build_governance["task_package"],
            ),
            "similarity_audit_report_path": (
                governance_dir / "similarity_audit_report.json",
                similarity_audit,
            ),
        }
        for key, (path, payload_data) in governance_artifacts.items():
            path.write_text(json.dumps(payload_data, ensure_ascii=False, indent=2), encoding="utf-8")
            artifact_paths[key] = str(path)
    if quality_gate_report.get("quality_profile") == "production":
        quality_gate_path = Path(artifact_paths["run_summary_path"]).parent / "quality_gate_report.json"
        (quality_gate_path.parent / "format_contract.json").write_text(
            json.dumps(format_contract, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        quality_gate_payload = {
            **quality_gate_report,
            "delivery_status": "quality_gate_passed_pending_publication",
            "rule_pack": rule_pack.scope_summary(),
            "output_path": str(generated_path),
        }
        quality_gate_path.write_text(
            json.dumps(quality_gate_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        artifact_paths["quality_gate_report_path"] = str(quality_gate_path)
    if guet_format_baseline_report.get("required", False):
        baseline_path = Path(artifact_paths["run_summary_path"]).parent / GUET_FORMAT_BASELINE_ARTIFACT_NAME
        baseline_path.write_text(json.dumps(guet_format_baseline_report, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact_paths["guet_format_baseline_report_path"] = str(baseline_path)
    if guet_cover_visual_report:
        visual_path = Path(artifact_paths["run_summary_path"]).parent / "guet_cover_visual_report.json"
        visual_path.write_text(json.dumps(guet_cover_visual_report, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact_paths["guet_cover_visual_report_path"] = str(visual_path)
    trellis_updates = finalize_trellis_task(
        context=trellis_context,
        artifact_paths=artifact_paths,
        verification_report=docx_verification,
        render_validation=render_validation,
        style_lint_report=style_lint_report,
        revision_instructions=[],
        run_summary=run_summary,
    )

    if docx_verification.get("overall_result") != "PASS" and quality_gate_report.get("quality_profile") != "demo":
        raise FinalBuildError("终稿未通过结构化验收，请查看 docx_verification.json。")
    if quality_gate_report.get("quality_profile") == "production" and not visual_render_report.get("passed", False):
        raise FinalBuildError(
            "论文图表/程序框图未按需求计划进入 Word："
            + "；".join(visual_render_report.get("failures", []) or [])
        )
    if not render_validation.get("available", False):
        raise FinalBuildError("终稿缺少渲染级校验结果，已阻断交付。")
    if not render_validation.get("passed", False):
        if quality_gate_report.get("quality_profile") == "demo":
            render_validation["warning"] = str(
                render_validation.get("message", "渲染级校验未通过，已保留演示稿和诊断报告。")
            )
        else:
            raise FinalBuildError(str(render_validation.get("message", "渲染级校验未通过。")))
    # 演示稿允许保留渲染诊断，但 warning 是在标准 artifacts 初次写出后
    # 才确定的；这里回写最终状态，避免 Word 已生成而报告仍显示旧结果。
    render_artifact_path = artifact_paths.get("render_validation_path")
    if render_artifact_path:
        Path(render_artifact_path).write_text(
            json.dumps(render_validation, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    run_summary["render_validation"] = dict(render_validation)
    Path(artifact_paths["run_summary_path"]).write_text(
        json.dumps(run_summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if is_guet_building_environment_profile(profile) and not bool(guet_cover_visual_report.get("passed", False)):
        raise FinalBuildError("桂电封面渲染级检查未通过：" + ",".join(guet_cover_visual_report.get("issues", []) or []))

    published_path, publication_report = publish_submission_copy(
        generated_path,
        production=quality_gate_report.get("quality_profile") == "production",
        student_id=str(metadata.get("student_id") or ""),
        student_name=str(metadata.get("student_name") or ""),
        major=str(metadata.get("major") or ""),
        thesis_title=str(metadata.get("thesis_title") or ""),
    )
    delivery_path = published_path if publication_report.get("published") else generated_path
    delivery_eligible = bool(
        quality_gate_report.get("quality_profile") == "production"
        and (publication_report.get("published") or publication_report.get("reason") == "already_delivery_filename")
    )
    run_summary["submission_publication"] = publication_report
    Path(artifact_paths["run_summary_path"]).write_text(
        json.dumps(run_summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if delivery_eligible:
        try:
            registry_update = append_approved_thesis_record(
                thesis_title=str(metadata.get("thesis_title") or ""),
                major=str(metadata.get("major") or ""),
                student_name=str(metadata.get("student_name") or ""),
                student_id=str(metadata.get("student_id") or ""),
                output_path=delivery_path,
                approval_report=dict(quality_gate_report.get("approval") or {}),
                source_evidence=metadata.get("source_evidence"),
                body_text="\n".join(item.content for item in (payload.body_sections or [])),
            )
        except ThesisUniquenessError as exc:
            raise FinalBuildError(str(exc)) from exc
        quality_gate_report["registry_update"] = registry_update
        quality_gate_path = artifact_paths.get("quality_gate_report_path")
        if quality_gate_path:
            Path(quality_gate_path).write_text(
                json.dumps(
                    {
                        **quality_gate_report,
                        "delivery_status": "final_eligible",
                        "rule_pack": rule_pack.scope_summary(),
                        "output_path": str(delivery_path),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
    elif quality_gate_report.get("quality_profile") == "production":
        quality_gate_path = artifact_paths.get("quality_gate_report_path")
        if quality_gate_path:
            Path(quality_gate_path).write_text(
                json.dumps(
                    {
                        **quality_gate_report,
                        "delivery_status": "staged_submission_file_locked",
                        "rule_pack": rule_pack.scope_summary(),
                        "output_path": str(delivery_path),
                        "submission_path": str(publication_report.get("submission_path", "") or ""),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    monitor_status_path = write_monitor_status(
        metadata,
        local_stage="交付验收完成" if delivery_eligible else "交付文件待替换",
        local_status="可提交" if delivery_eligible else "验收通过，正式终稿文件被占用",
        blocking_reasons=[] if delivery_eligible else ["请关闭占用的可提交终稿.docx后重新发布"],
        output_path=delivery_path,
        submission_path=delivery_path if publication_report.get("published") else None,
    )

    if publication_report.get("published"):
        published_reports = sync_published_thesis_evidence(generated_path, delivery_path)
        artifact_paths["docx_verification_path"] = published_reports["docx_verification.json"]
        artifact_paths["quality_gate_report_path"] = published_reports["quality_gate_report.json"]
        artifact_paths["run_summary_path"] = published_reports["run_summary.json"]
        artifact_paths["delivery_gate_report_path"] = published_reports["delivery_gate_report.json"]

    return build_document_result(
        mode="thesis",
        school_profile=profile.name,
        output_path=delivery_path,
        verification_path=artifact_paths.get("docx_verification_path", ""),
        artifact_paths=artifact_paths,
        overall_result=str(docx_verification.get("overall_result", "") or ""),
        cover_metadata=cover_metadata,
        style_lint_report=style_lint_report,
        render_validation=render_validation,
        reference_pool_summary={"total_count": len(payload.references or []), "recent_ratio": 0.0},
        semantic_model=semantic_model,
        profile=profile,
        verification_gate_summary=trellis_updates.get("verification_gate_summary", {}),
        memory_updates=trellis_updates.get("memory_updates", {}),
        extra={
            "rule_pack": rule_pack.scope_summary(),
            "scope_match": scope_match,
            "content_source_path": str(Path(content_path).expanduser().resolve()),
            "metadata_path": str(Path(metadata_path).expanduser().resolve()),
            "references_path": str(Path(references_path).expanduser().resolve()) if str(references_path or "").strip() else "",
            "monitor_status_path": str(monitor_status_path),
        },
    )

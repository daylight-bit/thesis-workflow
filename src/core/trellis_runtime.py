"""Trellis 风格的任务、记忆与镜像收口层。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from .document_pipeline_models import (
    FeedbackMemoryRecord,
    RevisionRequest,
    SpecPromotionRecord,
    TrellisTaskSnapshot,
)
from .final_candidate_gate import inspect_final_candidate_integrity
from .format_profiles import resolve_school_format_profile
from .guokai_template_policy import (
    collect_guokai_official_template_baseline_report,
    collect_guokai_writing_spec_report,
    get_guokai_official_template_path,
    is_guokai_profile,
)
from .project_paths import get_project_paths
from .project_continuity import continuity_guidance, load_continuity_state, refresh_project_continuity
from .sample_lessons import SampleLessonRegistryError, build_lesson_guidance

TRELLIS_ROOT_ENV = "THESIS_TRELLIS_ROOT"
TRELLIS_RULE_PACK_MIRROR_ROOT_ENV = "THESIS_TRELLIS_RULE_PACK_MIRROR_ROOT"
TRELLIS_WORKFLOW_STATE_MIRROR_ROOT_ENV = "THESIS_TRELLIS_WORKFLOW_STATE_MIRROR_ROOT"
TRELLIS_DEV_LOG_PATH_ENV = "THESIS_TRELLIS_DEV_LOG_PATH"

MEMORY_STATUSES = ("observed", "verified", "regressed")
DEFAULT_DOCUMENT_TYPE = "thesis"

VERIFICATION_CONSTRAINT_MAP = {
    "toc_visible_matches_body": "目录必须与最终正文标题和页码保持一致，静态同步目录失败时直接阻断。",
    "heading_has_body_content": "每个标题后必须紧跟正文内容，不允许出现空挂标题。",
    "body_citation_superscript_compliant": "正文中的引用必须在具体引用处使用右上角上标。",
    "citation_density_compliant": "同一句中最多只允许出现一个引用组，不得堆叠多个引用序号。",
    "proposal_alignment_compliant": "论文题目、研究对象和章节链条必须与开题报告保持一致。",
    "reference_only_cited_items": "参考文献列表只能保留正文中实际引用过的条目。",
    "cover_metadata_complete": "封面字段必须完整落盘，不允许遗漏学校、姓名、学号、专业或指导老师。",
    "layout_template_source_locked": "国开终稿必须以官方模板链为版式真值，不允许回退到旧范文或通用模板。",
    "official_template_baseline_locked": "国开论文构建前必须证明仓库镜像模板与外部官方样式文档结构一致，关键签名不一致时必须阻断。",
}

STYLE_CONSTRAINT_MAP = {
    "ai_redline_phrase": "正文禁止出现明显 AI 套话和章首桥接句，第一段必须直接进入研究对象或问题本身。",
    "meta_narration_opening": "章首和节首不得先解释写作路径，必须直接进入事实、对象、概念或问题分析。",
    "overlong_paragraph": "正文段落不得过长，必须按自然论点拆分成多个段落。",
    "duplicate_assertion": "相同论断不得机械重复，需要围绕不同层面展开。",
    "empty_claim_cluster": "连续抽象空泛判断句应被改写为结合对象、机制和场景的分析。",
    "repetition": "高频重复短语需要改写，避免模板化表达。",
}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _slug(value: Any) -> str:
    text = re.sub(r"[^\w\u4e00-\u9fff]+", "_", str(value or "").strip().lower())
    text = re.sub(r"_+", "_", text).strip("_")
    return text or "unknown"


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _paths() -> Any:
    return get_project_paths()


def _trellis_root() -> Path:
    override = str(os.getenv(TRELLIS_ROOT_ENV, "") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return _paths().repo_root / ".trellis"


def _trellis_spec_root() -> Path:
    return _trellis_root() / "spec"


def _trellis_tasks_root() -> Path:
    return _trellis_root() / "tasks"


def _trellis_workspace_root() -> Path:
    return _trellis_root() / "workspace" / "daylight"


def _trellis_memory_root() -> Path:
    return _trellis_root() / "memory"


def _rule_pack_mirror_root() -> Path:
    override = str(os.getenv(TRELLIS_RULE_PACK_MIRROR_ROOT_ENV, "") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return _paths().config_dir / "rule_packs" / "trellis_generated"


def _workflow_state_mirror_root() -> Path:
    override = str(os.getenv(TRELLIS_WORKFLOW_STATE_MIRROR_ROOT_ENV, "") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return _paths().workflow_states_dir / "trellis_tasks"


def _dev_log_path() -> Path:
    override = str(os.getenv(TRELLIS_DEV_LOG_PATH_ENV, "") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return _paths().repo_root / ".claude" / "dev-log.md"


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default
    if payload is None:
        return default
    return payload


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _append_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(content)
        return
    except PermissionError:
        try:
            os.chmod(path, 0o666)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(content)
            return
        except Exception:
            fallback_path = path.with_name(f"{path.stem}.fallback{path.suffix}")
            with fallback_path.open("a", encoding="utf-8") as handle:
                handle.write(content)


def _memory_status_path(bucket: str, status: str) -> Path:
    return _trellis_memory_root() / bucket / f"{status}.json"


def _bucket_summary_path(bucket: str) -> Path:
    return _trellis_memory_root() / bucket / "summary.json"


def ensure_trellis_project_structure() -> Dict[str, str]:
    """确保 Trellis 主目录和镜像目录存在。"""
    roots = {
        "trellis_root": _trellis_root(),
        "spec_root": _trellis_spec_root(),
        "tasks_root": _trellis_tasks_root(),
        "workspace_root": _trellis_workspace_root(),
        "memory_root": _trellis_memory_root(),
        "rule_pack_mirror_root": _rule_pack_mirror_root(),
        "workflow_state_mirror_root": _workflow_state_mirror_root(),
    }
    for path in roots.values():
        path.mkdir(parents=True, exist_ok=True)
    _dev_log_path().parent.mkdir(parents=True, exist_ok=True)
    _export_spec_index()
    return {key: str(value) for key, value in roots.items()}


def _export_spec_index() -> None:
    spec_root = _trellis_spec_root()
    spec_files = [
        str(path.relative_to(spec_root)).replace("\\", "/")
        for path in sorted(spec_root.rglob("*.md"))
        if path.is_file()
    ]
    _write_json(
        _rule_pack_mirror_root() / "_spec_index.json",
        {
            "source_of_truth": str(spec_root),
            "file_count": len(spec_files),
            "files": spec_files,
            "updated_at": _now_iso(),
        },
    )


def _derive_scope_keys(profile: Any, metadata: Optional[Mapping[str, Any]] = None) -> Dict[str, str]:
    profile = resolve_school_format_profile(profile)
    metadata_map = dict(metadata or {})
    school_scope_key = _clean_text(getattr(profile, "school_scope_key", "")) or _slug(
        metadata_map.get("school_name")
        or metadata_map.get("branch_school")
        or getattr(profile, "school_scope_name", "")
        or getattr(profile, "school_name", "")
        or "school"
    )
    major_scope_key = _clean_text(getattr(profile, "major_scope_key", "")) or _slug(
        metadata_map.get("major")
        or getattr(profile, "major_scope_name", "")
        or "major"
    )
    return {
        "school_scope_key": school_scope_key,
        "major_scope_key": major_scope_key,
    }


def derive_memory_bucket(
    *,
    profile: Any,
    metadata: Optional[Mapping[str, Any]] = None,
    document_type: str = DEFAULT_DOCUMENT_TYPE,
) -> str:
    scopes = _derive_scope_keys(profile, metadata=metadata)
    return "__".join(
        [
            scopes["school_scope_key"],
            scopes["major_scope_key"],
            _slug(document_type or DEFAULT_DOCUMENT_TYPE),
        ]
    )


def _load_memory_records(bucket: str, status: str) -> List[Dict[str, Any]]:
    if status not in MEMORY_STATUSES:
        return []
    payload = _read_json(_memory_status_path(bucket, status), default=[])
    if not isinstance(payload, list):
        return []
    return [dict(item or {}) for item in payload if isinstance(item, Mapping)]


def _save_memory_records(bucket: str, status: str, records: Sequence[Mapping[str, Any]]) -> None:
    _write_json(
        _memory_status_path(bucket, status),
        [dict(item or {}) for item in records],
    )


def _update_bucket_summary(bucket: str) -> None:
    summary = {
        "bucket": bucket,
        "updated_at": _now_iso(),
    }
    for status in MEMORY_STATUSES:
        summary[f"{status}_count"] = len(_load_memory_records(bucket, status))
    _write_json(_bucket_summary_path(bucket), summary)


def _constraint_for_verification_check(name: str) -> str:
    return VERIFICATION_CONSTRAINT_MAP.get(name, f"必须通过终稿校验：{name}。")


def _constraint_for_style_issue(issue_type: str) -> str:
    return STYLE_CONSTRAINT_MAP.get(issue_type, f"必须规避正文风格问题：{issue_type}。")


def _classify_instruction(text: str) -> str:
    normalized = _clean_text(text)
    if not normalized:
        return "generic_revision"
    if any(token in normalized for token in ("目录", "页码", "封面", "标题", "格式", "排版", "缩进", "字体", "行距")):
        return "format_layout"
    if any(token in normalized for token in ("引用", "参考文献", "上标")):
        return "citation_rule"
    if any(token in normalized for token in ("开题", "框架", "研究对象", "题目", "章节")):
        return "proposal_alignment"
    if any(token in normalized for token in ("ai", "套话", "模板", "人味", "桥接句", "导语")):
        return "humanization"
    if any(token in normalized for token in ("增加", "补充", "工程概况", "内容", "无内容", "空标题")):
        return "content_structure"
    return "generic_revision"


def _fingerprint(bucket: str, error_type: str, constraint_summary: str) -> str:
    raw = "|".join([bucket, _slug(error_type), _clean_text(constraint_summary)])
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()
    return f"rule_{digest[:12]}"


def _merge_memory_records(
    existing: Sequence[Mapping[str, Any]],
    incoming: Sequence[FeedbackMemoryRecord],
    *,
    target_status: str,
) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {
        str(item.get("rule_id", "") or ""): dict(item or {})
        for item in existing
        if str(item.get("rule_id", "") or "").strip()
    }
    for record in incoming:
        payload = record.to_dict()
        current = dict(merged.get(record.rule_id, {}))
        if current:
            payload["first_seen_at"] = current.get("first_seen_at", payload["first_seen_at"])
            payload["success_count"] = int(current.get("success_count", 0) or 0) + int(payload.get("success_count", 0) or 0)
            payload["failure_count"] = int(current.get("failure_count", 0) or 0) + int(payload.get("failure_count", 0) or 0)
        payload["status"] = target_status
        payload["last_seen_at"] = _now_iso()
        merged[record.rule_id] = payload
    return list(merged.values())


def _derive_task_id(mode: str, document_title: str) -> str:
    base = _slug(document_title or "untitled")
    return f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{_slug(mode)}_{base[:40]}"


def _build_default_truth_sources(
    *,
    profile: Any,
    source_docx: str = "",
    proposal_docx_path: str = "",
    mentor_instructions: Optional[Iterable[str]] = None,
    output_path: str = "",
) -> Dict[str, Any]:
    profile = resolve_school_format_profile(profile)
    payload = {
        "school_profile": profile.name,
        "official_template_docx": str(getattr(profile, "thesis_template_name", "") or getattr(profile, "thesis_template_docx", "") or ""),
        "source_docx": str(source_docx or "").strip(),
        "proposal_docx_path": str(proposal_docx_path or "").strip(),
        "mentor_instructions": [str(item or "").strip() for item in (mentor_instructions or []) if str(item or "").strip()],
        "expected_output_path": str(output_path or "").strip(),
    }
    if is_guokai_profile(profile):
        baseline_report = collect_guokai_official_template_baseline_report(
            profile=profile,
            official_baseline_docx=str(getattr(profile, "official_baseline_docx", "") or ""),
            runtime_template_docx=get_guokai_official_template_path(),
        )
        if not baseline_report.get("available", False):
            raise FileNotFoundError(str(baseline_report.get("error", "国开官方样式模板基线不可用")))
        if not baseline_report.get("passed", False):
            raise AssertionError(
                "仓库内 guokaida_template.docx 与国开官方样式文档结构不一致："
                + ",".join(baseline_report.get("mismatched_fields", []))
            )
        payload.update(
            {
                "official_baseline_docx": str(baseline_report.get("official_baseline_docx", "") or ""),
                "official_baseline_signature": dict(baseline_report.get("official_baseline_signature", {}) or {}),
                "runtime_template_docx": str(baseline_report.get("runtime_template_docx", "") or ""),
                "runtime_template_signature": dict(baseline_report.get("runtime_template_signature", {}) or {}),
                "official_template_baseline_check": bool(baseline_report.get("passed", False)),
                "official_template_baseline_mismatches": list(baseline_report.get("mismatched_fields", []) or []),
            }
        )
        writing_spec_report = collect_guokai_writing_spec_report()
        payload.update(
            {
                "writing_spec_docx": str(writing_spec_report.get("writing_spec_docx", "") or ""),
                "writing_spec_available": bool(writing_spec_report.get("available", False)),
                "writing_spec_sha256": str(writing_spec_report.get("sha256", "") or ""),
                "writing_spec_mode": str(writing_spec_report.get("mode", "") or ""),
            }
        )
    return payload


def _build_memory_guidance(
    verified_rules: Sequence[Mapping[str, Any]],
    observed_rules: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    verified_lines: List[str] = []
    verified_ids: List[str] = []
    for item in verified_rules[:8]:
        rule_id = str(item.get("rule_id", "") or "").strip()
        summary = _clean_text(item.get("constraint_summary") or item.get("mentor_instruction") or "")
        strategy = _clean_text(item.get("fix_strategy", ""))
        if not summary:
            continue
        verified_lines.append(
            f"- {summary}" + (f" 修复策略：{strategy}" if strategy else "")
        )
        if rule_id:
            verified_ids.append(rule_id)

    observed_lines: List[str] = []
    for item in observed_rules[:5]:
        summary = _clean_text(item.get("constraint_summary") or item.get("mentor_instruction") or "")
        if summary:
            observed_lines.append(f"- {summary}")

    global_constraints = ""
    if verified_lines:
        global_constraints = "已验证历史规则：\n" + "\n".join(verified_lines)
    if observed_lines:
        observed_block = "近期观察到的问题：\n" + "\n".join(observed_lines)
        global_constraints = (global_constraints + "\n\n" + observed_block).strip()

    return {
        "memory_hits": verified_ids,
        "global_constraints": global_constraints,
        "current_stage_requirements": "\n".join(observed_lines),
        "verified_rule_count": len(verified_rules),
        "observed_rule_count": len(observed_rules),
    }


@dataclass
class TrellisRuntimeContext:
    """运行中的 Trellis 任务上下文。"""

    task_id: str
    mode: str
    memory_bucket: str
    task_dir: str
    school_scope_key: str
    major_scope_key: str
    document_type: str
    truth_sources: Dict[str, Any] = field(default_factory=dict)
    source_inputs: Dict[str, Any] = field(default_factory=dict)
    preloaded_rule_refs: List[str] = field(default_factory=list)
    guidance: Dict[str, Any] = field(default_factory=dict)
    mirror_paths: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "mode": self.mode,
            "memory_bucket": self.memory_bucket,
            "task_dir": self.task_dir,
            "school_scope_key": self.school_scope_key,
            "major_scope_key": self.major_scope_key,
            "document_type": self.document_type,
            "truth_sources": dict(self.truth_sources or {}),
            "source_inputs": dict(self.source_inputs or {}),
            "preloaded_rule_refs": list(self.preloaded_rule_refs or []),
            "guidance": dict(self.guidance or {}),
            "mirror_paths": dict(self.mirror_paths or {}),
        }


def prepare_trellis_task_context(
    *,
    mode: str,
    school_profile: Any,
    metadata: Optional[Mapping[str, Any]] = None,
    source_docx: str = "",
    output_path: str = "",
    revision_instructions: Optional[Iterable[str]] = None,
    proposal_docx_path: str = "",
    task_id: str = "",
    truth_sources: Optional[Mapping[str, Any]] = None,
    source_inputs: Optional[Mapping[str, Any]] = None,
    document_type: str = DEFAULT_DOCUMENT_TYPE,
    document_title: str = "",
) -> TrellisRuntimeContext:
    """创建或绑定 Trellis 任务，并预加载当前学校+专业的 verified 规则。"""
    ensure_trellis_project_structure()
    profile = resolve_school_format_profile(school_profile)
    metadata_map = dict(metadata or {})
    scopes = _derive_scope_keys(profile, metadata=metadata_map)
    bucket = derive_memory_bucket(profile=profile, metadata=metadata_map, document_type=document_type)
    verified_rules = _load_memory_records(bucket, "verified")
    observed_rules = _load_memory_records(bucket, "observed")
    guidance = _build_memory_guidance(verified_rules, observed_rules)
    # 每次任务自动加载本专业脱敏样稿经验；缺失时不伪造经验，也不阻断已有流程。
    try:
        sample_lessons = build_lesson_guidance(
            _paths().repo_root,
            str(metadata_map.get("major", "") or getattr(profile, "major_scope_name", "") or scopes["major_scope_key"]),
        )
    except (SampleLessonRegistryError, OSError, ValueError):
        sample_lessons = {"privacy_safe": False, "lessons": [], "inherit_dimensions": [], "sample_groups": 0}
    lesson_lines = [str(item).strip() for item in sample_lessons.get("lessons", []) if str(item).strip()]
    if lesson_lines:
        guidance["global_constraints"] = (
            str(guidance.get("global_constraints", "") or "")
            + "\n\n本专业脱敏样稿经验（仅限白名单维度）：\n- "
            + "\n- ".join(lesson_lines)
        ).strip()
    continuity_state = load_continuity_state()
    continuity = continuity_guidance(
        continuity_state,
        school_scope_key=scopes["school_scope_key"],
        major_scope_key=scopes["major_scope_key"],
        document_type=document_type,
    )
    if continuity.get("guidance"):
        guidance["global_constraints"] = (
            str(guidance.get("global_constraints", "") or "")
            + "\n\n持续纠错门禁：\n"
            + str(continuity["guidance"])
        ).strip()
    resolved_task_id = str(task_id or "").strip() or _derive_task_id(mode, document_title or metadata_map.get("thesis_title") or metadata_map.get("student_name") or mode)
    task_dir = _trellis_tasks_root() / resolved_task_id
    task_dir.mkdir(parents=True, exist_ok=True)
    refresh_project_continuity(
        school_scope_key=scopes["school_scope_key"],
        major_scope_key=scopes["major_scope_key"],
        document_type=document_type,
        task_id=resolved_task_id,
        memory_bucket=bucket,
        memory_hits=guidance.get("memory_hits", []),
        task_status="planning",
    )

    truth_payload = dict(truth_sources or {})
    if not truth_payload:
        truth_payload = _build_default_truth_sources(
            profile=profile,
            source_docx=source_docx,
            proposal_docx_path=proposal_docx_path,
            mentor_instructions=revision_instructions,
            output_path=output_path,
        )
    input_payload = dict(source_inputs or {})
    input_payload.setdefault("source_docx", str(source_docx or "").strip())
    input_payload.setdefault("output_path", str(output_path or "").strip())
    input_payload.setdefault("revision_instructions", [str(item or "").strip() for item in (revision_instructions or []) if str(item or "").strip()])

    _write_json(
        task_dir / "task_state.json",
        {
            "task_id": resolved_task_id,
            "mode": str(mode or "").strip(),
            "status": "planning",
            "memory_bucket": bucket,
            "school_scope_key": scopes["school_scope_key"],
            "major_scope_key": scopes["major_scope_key"],
            "document_type": document_type,
            "updated_at": _now_iso(),
        },
    )
    _write_json(task_dir / "metadata.json", metadata_map)
    _write_json(task_dir / "truth_sources.json", truth_payload)
    _write_json(task_dir / "source_inputs.json", input_payload)
    _write_json(
        task_dir / "memory_context.json",
        {
            "memory_bucket": bucket,
            "preloaded_rule_refs": list(guidance.get("memory_hits", []) or []),
            "verified_rule_count": int(guidance.get("verified_rule_count", 0) or 0),
            "observed_rule_count": int(guidance.get("observed_rule_count", 0) or 0),
            "guidance": {
                "global_constraints": str(guidance.get("global_constraints", "") or ""),
                "current_stage_requirements": str(guidance.get("current_stage_requirements", "") or ""),
                "continuity": continuity,
                "sample_lessons": sample_lessons,
            },
        },
    )

    return TrellisRuntimeContext(
        task_id=resolved_task_id,
        mode=str(mode or "").strip(),
        memory_bucket=bucket,
        task_dir=str(task_dir),
        school_scope_key=scopes["school_scope_key"],
        major_scope_key=scopes["major_scope_key"],
        document_type=document_type,
        truth_sources=truth_payload,
        source_inputs=input_payload,
        preloaded_rule_refs=list(guidance.get("memory_hits", []) or []),
        guidance={
            "global_constraints": str(guidance.get("global_constraints", "") or ""),
            "current_stage_requirements": str(guidance.get("current_stage_requirements", "") or ""),
            "continuity": continuity,
            "sample_lessons": sample_lessons,
        },
    )


def build_truth_sources_payload(
    *,
    school_profile: Any,
    source_docx: str = "",
    output_path: str = "",
    proposal_docx_path: str = "",
    mentor_instructions: Optional[Iterable[str]] = None,
    extra_sources: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    payload = _build_default_truth_sources(
        profile=school_profile,
        source_docx=source_docx,
        proposal_docx_path=proposal_docx_path,
        mentor_instructions=mentor_instructions,
        output_path=output_path,
    )
    for key, value in dict(extra_sources or {}).items():
        if value not in (None, "", [], {}):
            payload[str(key)] = value
    return payload


def _collect_observed_records(
    *,
    context: TrellisRuntimeContext,
    revision_instructions: Sequence[str],
    artifact_paths: Mapping[str, str],
    verification_report: Optional[Mapping[str, Any]],
    style_lint_report: Optional[Mapping[str, Any]],
) -> List[FeedbackMemoryRecord]:
    records: List[FeedbackMemoryRecord] = []
    seen_rule_ids: set[str] = set()

    for instruction in revision_instructions:
        summary = _clean_text(instruction)
        if not summary:
            continue
        error_type = _classify_instruction(summary)
        rule_id = _fingerprint(context.memory_bucket, error_type, summary)
        if rule_id in seen_rule_ids:
            continue
        seen_rule_ids.add(rule_id)
        records.append(
            FeedbackMemoryRecord(
                rule_id=rule_id,
                task_id=context.task_id,
                school_scope_key=context.school_scope_key,
                major_scope_key=context.major_scope_key,
                document_type=context.document_type,
                error_type=error_type,
                mentor_instruction=summary,
                detection_signal="mentor_instruction",
                fix_strategy="优先按导师意见自动修订，失败则阻断终稿。",
                artifact_refs={str(key): str(value) for key, value in dict(artifact_paths or {}).items()},
                status="observed",
                constraint_summary=summary,
                first_seen_at=_now_iso(),
                last_seen_at=_now_iso(),
            )
        )

    for item in list(dict(verification_report or {}).get("checks", []) or []):
        status = str(item.get("status", "") or "").strip().upper()
        if status == "PASS":
            continue
        check_name = str(item.get("name", "") or "").strip()
        if not check_name:
            continue
        summary = _constraint_for_verification_check(check_name)
        rule_id = _fingerprint(context.memory_bucket, f"verification_{check_name}", summary)
        if rule_id in seen_rule_ids:
            continue
        seen_rule_ids.add(rule_id)
        records.append(
            FeedbackMemoryRecord(
                rule_id=rule_id,
                task_id=context.task_id,
                school_scope_key=context.school_scope_key,
                major_scope_key=context.major_scope_key,
                document_type=context.document_type,
                error_type=f"verification_{check_name}",
                detection_signal=f"verification:{check_name}",
                fix_strategy="命中同类终稿校验失败时，优先复用已验证修复规则并继续硬拦截。",
                artifact_refs={str(key): str(value) for key, value in dict(artifact_paths or {}).items()},
                status="observed",
                constraint_summary=summary,
                first_seen_at=_now_iso(),
                last_seen_at=_now_iso(),
            )
        )

    for issue in list(dict(style_lint_report or {}).get("issues", []) or [])[:10]:
        issue_type = str(issue.get("issue_type", "") or "").strip()
        if not issue_type:
            continue
        summary = _constraint_for_style_issue(issue_type)
        rule_id = _fingerprint(context.memory_bucket, f"style_{issue_type}", summary)
        if rule_id in seen_rule_ids:
            continue
        seen_rule_ids.add(rule_id)
        records.append(
            FeedbackMemoryRecord(
                rule_id=rule_id,
                task_id=context.task_id,
                school_scope_key=context.school_scope_key,
                major_scope_key=context.major_scope_key,
                document_type=context.document_type,
                error_type=f"style_{issue_type}",
                detection_signal=f"style_lint:{issue_type}",
                fix_strategy="将该风格问题转换为下次生成前置约束，并在 style lint 中继续阻断。",
                artifact_refs={str(key): str(value) for key, value in dict(artifact_paths or {}).items()},
                status="observed",
                constraint_summary=summary,
                first_seen_at=_now_iso(),
                last_seen_at=_now_iso(),
            )
        )

    return records


def build_verification_gate_summary(
    *,
    artifact_paths: Mapping[str, str],
    verification_report: Optional[Mapping[str, Any]],
    render_validation: Optional[Mapping[str, Any]],
    style_lint_report: Optional[Mapping[str, Any]],
    run_summary: Optional[Mapping[str, Any]] = None,
    expected_output_path: str | Path = "",
) -> Dict[str, Any]:
    checks = list(dict(verification_report or {}).get("checks", []) or [])
    failed_checks = [
        str(item.get("name", "") or "").strip()
        for item in checks
        if str(item.get("status", "") or "").strip().upper() != "PASS"
    ]
    missing_artifacts = [
        str(key)
        for key, value in dict(artifact_paths or {}).items()
        if not Path(str(value)).exists()
    ]
    final_candidate_integrity = inspect_final_candidate_integrity(
        artifact_paths=artifact_paths,
        run_summary=run_summary,
        expected_output_path=expected_output_path,
    )
    passed = (
        str(dict(verification_report or {}).get("overall_result", "") or "").upper() == "PASS"
        and int(len(checks)) > 0
        and bool(dict(render_validation or {}).get("available", False))
        and bool(dict(render_validation or {}).get("passed", False))
        and bool(dict(style_lint_report or {}).get("passed", False))
        and not missing_artifacts
        and bool(final_candidate_integrity.get("passed", False))
    )
    return {
        "passed": passed,
        "overall_result": str(dict(verification_report or {}).get("overall_result", "") or ""),
        "check_count": len(checks),
        "failed_checks": failed_checks,
        "render_validation_required": bool(dict(render_validation or {}).get("available", False)),
        "render_validation_passed": bool(dict(render_validation or {}).get("passed", False)),
        "style_lint_passed": bool(dict(style_lint_report or {}).get("passed", False)),
        "artifact_complete": (not missing_artifacts) and bool(final_candidate_integrity.get("artifact_complete", False)),
        "missing_artifacts": missing_artifacts or list(final_candidate_integrity.get("missing_artifacts", []) or []),
        "final_candidate_integrity": final_candidate_integrity,
    }


def _promote_verified_rules(
    bucket: str,
    observed_records: Sequence[FeedbackMemoryRecord],
) -> List[SpecPromotionRecord]:
    existing_verified = _load_memory_records(bucket, "verified")
    promoted_records = [
        FeedbackMemoryRecord(
            **{
                **record.to_dict(),
                "status": "verified",
                "success_count": int(record.success_count or 0) + 1,
                "last_seen_at": _now_iso(),
            }
        )
        for record in observed_records
    ]
    merged_verified = _merge_memory_records(existing_verified, promoted_records, target_status="verified")
    _save_memory_records(bucket, "verified", merged_verified)
    return [
        SpecPromotionRecord(
            rule_id=record.rule_id,
            task_id=record.task_id,
            memory_bucket=bucket,
            promoted_to="verified",
            reason="终稿通过结构化验收、渲染验收和 style lint，自动晋升为 verified 规则。",
            artifact_refs=dict(record.artifact_refs or {}),
            created_at=_now_iso(),
        )
        for record in observed_records
    ]


def _mark_regressed_rules(
    bucket: str,
    *,
    task_id: str,
    rule_ids: Sequence[str],
    artifact_paths: Mapping[str, str],
) -> List[Dict[str, Any]]:
    if not rule_ids:
        return []
    existing_verified = _load_memory_records(bucket, "verified")
    existing_regressed = _load_memory_records(bucket, "regressed")
    regressed_payloads: List[FeedbackMemoryRecord] = []
    remaining_verified: List[Dict[str, Any]] = []
    hit_rule_ids = set(str(item) for item in rule_ids if str(item).strip())
    for item in existing_verified:
        if str(item.get("rule_id", "") or "").strip() not in hit_rule_ids:
            remaining_verified.append(dict(item))
            continue
        regressed_payloads.append(
            FeedbackMemoryRecord(
                rule_id=str(item.get("rule_id", "") or "").strip(),
                task_id=task_id,
                school_scope_key=str(item.get("school_scope_key", "") or "").strip(),
                major_scope_key=str(item.get("major_scope_key", "") or "").strip(),
                document_type=str(item.get("document_type", DEFAULT_DOCUMENT_TYPE) or DEFAULT_DOCUMENT_TYPE),
                error_type=str(item.get("error_type", "") or "").strip(),
                mentor_instruction=str(item.get("mentor_instruction", "") or "").strip(),
                detection_signal="preloaded_verified_rule_failed",
                fix_strategy=str(item.get("fix_strategy", "") or "").strip(),
                artifact_refs={str(key): str(value) for key, value in dict(artifact_paths or {}).items()},
                status="regressed",
                success_count=int(item.get("success_count", 0) or 0),
                failure_count=int(item.get("failure_count", 0) or 0) + 1,
                constraint_summary=str(item.get("constraint_summary", "") or "").strip(),
                source=str(item.get("source", "trellis_runtime") or "trellis_runtime"),
                first_seen_at=str(item.get("first_seen_at", "") or ""),
                last_seen_at=_now_iso(),
            )
        )
    if not regressed_payloads:
        return []
    _save_memory_records(bucket, "verified", remaining_verified)
    merged_regressed = _merge_memory_records(existing_regressed, regressed_payloads, target_status="regressed")
    _save_memory_records(bucket, "regressed", merged_regressed)
    return [record.to_dict() for record in regressed_payloads]


def _export_memory_mirror(bucket: str) -> Dict[str, str]:
    mirror_dir = _rule_pack_mirror_root() / bucket
    mirror_dir.mkdir(parents=True, exist_ok=True)
    mirror_paths = {
        "observed": mirror_dir / "observed_rules.json",
        "verified": mirror_dir / "verified_rules.json",
        "regressed": mirror_dir / "regressed_rules.json",
        "summary": mirror_dir / "summary.json",
    }
    for status in MEMORY_STATUSES:
        _write_json(mirror_paths[status], _load_memory_records(bucket, status))
    _write_json(mirror_paths["summary"], _read_json(_bucket_summary_path(bucket), default={}))
    return {key: str(value) for key, value in mirror_paths.items()}


def _write_task_snapshot(
    *,
    context: TrellisRuntimeContext,
    status: str,
    artifact_paths: Mapping[str, str],
    memory_updates: Mapping[str, Any],
    verification_gate_summary: Mapping[str, Any],
) -> TrellisTaskSnapshot:
    task_dir = Path(context.task_dir)
    mirror_paths = {
        "workflow_state": str((_workflow_state_mirror_root() / f"{context.task_id}.json").resolve()),
    }
    snapshot = TrellisTaskSnapshot(
        task_id=context.task_id,
        mode=context.mode,
        status=status,
        memory_bucket=context.memory_bucket,
        task_dir=str(task_dir),
        truth_sources=context.truth_sources,
        source_inputs=context.source_inputs,
        artifact_paths={str(key): str(value) for key, value in dict(artifact_paths or {}).items()},
        memory_hits=list(context.preloaded_rule_refs or []),
        promoted_rule_ids=list(memory_updates.get("promoted_rule_ids", []) or []),
        mirror_paths=mirror_paths,
        full_render_regression_confirmed=bool(verification_gate_summary.get("full_render_regression_confirmed", False)),
        updated_at=_now_iso(),
    )
    _write_json(task_dir / "task_snapshot.json", snapshot.to_dict())
    _write_json(
        task_dir / "task_state.json",
        {
            "task_id": context.task_id,
            "mode": context.mode,
            "status": status,
            "memory_bucket": context.memory_bucket,
            "school_scope_key": context.school_scope_key,
            "major_scope_key": context.major_scope_key,
            "document_type": context.document_type,
            "verification_gate_summary": dict(verification_gate_summary or {}),
            "full_render_regression_confirmed": bool(verification_gate_summary.get("full_render_regression_confirmed", False)),
            "updated_at": _now_iso(),
        },
    )
    _write_json(Path(mirror_paths["workflow_state"]), snapshot.to_dict())
    return snapshot


def _append_dev_log(context: TrellisRuntimeContext, memory_updates: Mapping[str, Any], verification_gate_summary: Mapping[str, Any]) -> None:
    entry = (
        f"\n## {_now_iso()} - Trellis 任务 {context.task_id}\n\n"
        f"- 模式: `{context.mode}`\n"
        f"- 记忆桶: `{context.memory_bucket}`\n"
        f"- 终稿门禁: `{'PASS' if verification_gate_summary.get('passed') else 'FAIL'}`\n"
        f"- 命中 verified 规则: {len(context.preloaded_rule_refs or [])}\n"
        f"- 新晋升规则: {len(memory_updates.get('promoted_rule_ids', []) or [])}\n"
    )
    _append_text(_dev_log_path(), entry)


def finalize_trellis_task(
    *,
    context: TrellisRuntimeContext,
    artifact_paths: Mapping[str, str],
    verification_report: Optional[Mapping[str, Any]],
    render_validation: Optional[Mapping[str, Any]],
    style_lint_report: Optional[Mapping[str, Any]],
    revision_instructions: Optional[Iterable[str]] = None,
    run_summary: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """在终稿 artifacts 落盘后，回写 Trellis 记忆、镜像和任务快照。"""
    ensure_trellis_project_structure()
    revision_items = [str(item or "").strip() for item in (revision_instructions or []) if str(item or "").strip()]
    gate_summary = build_verification_gate_summary(
        artifact_paths=artifact_paths,
        verification_report=verification_report,
        render_validation=render_validation,
        style_lint_report=style_lint_report,
        run_summary=run_summary,
    )
    full_render_regression_confirmed = bool(dict(run_summary or {}).get("full_render_regression_confirmed", False))
    gate_summary["full_render_regression_confirmed"] = full_render_regression_confirmed
    observed_records = _collect_observed_records(
        context=context,
        revision_instructions=revision_items,
        artifact_paths=artifact_paths,
        verification_report=verification_report,
        style_lint_report=style_lint_report,
    )
    existing_observed = _load_memory_records(context.memory_bucket, "observed")
    merged_observed = _merge_memory_records(existing_observed, observed_records, target_status="observed")
    _save_memory_records(context.memory_bucket, "observed", merged_observed)

    promotion_records: List[SpecPromotionRecord] = []
    regressed_rule_payloads: List[Dict[str, Any]] = []
    if gate_summary.get("passed", False):
        promotion_records = _promote_verified_rules(context.memory_bucket, observed_records)
    else:
        regressed_rule_payloads = _mark_regressed_rules(
            context.memory_bucket,
            task_id=context.task_id,
            rule_ids=context.preloaded_rule_refs,
            artifact_paths=artifact_paths,
        )
    _update_bucket_summary(context.memory_bucket)
    mirror_paths = _export_memory_mirror(context.memory_bucket)

    memory_updates = {
        "task_id": context.task_id,
        "memory_bucket": context.memory_bucket,
        "memory_hits": list(context.preloaded_rule_refs or []),
        "observed_rule_ids": [record.rule_id for record in observed_records],
        "promoted_rule_ids": [record.rule_id for record in promotion_records],
        "regressed_rule_ids": [str(item.get("rule_id", "") or "").strip() for item in regressed_rule_payloads],
        "mirror_paths": mirror_paths,
    }

    continuity_state = refresh_project_continuity(
        school_scope_key=context.school_scope_key,
        major_scope_key=context.major_scope_key,
        document_type=context.document_type,
        task_id=context.task_id,
        memory_bucket=context.memory_bucket,
        memory_hits=context.preloaded_rule_refs,
        observed_rule_ids=memory_updates["observed_rule_ids"],
        promoted_rule_ids=memory_updates["promoted_rule_ids"],
        regressed_rule_ids=memory_updates["regressed_rule_ids"],
        task_status="completed" if gate_summary.get("passed", False) else "check_failed",
    )
    memory_updates["continuity_state_path"] = str(continuity_state.get("path", "") or "")

    snapshot = _write_task_snapshot(
        context=context,
        status="completed" if gate_summary.get("passed", False) else "check_failed",
        artifact_paths=artifact_paths,
        memory_updates=memory_updates,
        verification_gate_summary=gate_summary,
    )
    _append_dev_log(context, memory_updates, gate_summary)

    memory_ingest_report = {
        "task_id": context.task_id,
        "memory_bucket": context.memory_bucket,
        "memory_hits": list(context.preloaded_rule_refs or []),
        "observed_count": len(observed_records),
        "observed_rule_ids": [record.rule_id for record in observed_records],
        "verification_gate_summary": gate_summary,
        "updated_at": _now_iso(),
    }
    spec_promotion_report = {
        "task_id": context.task_id,
        "memory_bucket": context.memory_bucket,
        "promoted_rules": [record.to_dict() for record in promotion_records],
        "regressed_rules": regressed_rule_payloads,
        "updated_at": _now_iso(),
    }

    for key, payload in (
        ("memory_ingest_report_path", memory_ingest_report),
        ("spec_promotion_report_path", spec_promotion_report),
        ("trellis_task_snapshot_path", snapshot.to_dict()),
    ):
        path = str(dict(artifact_paths or {}).get(key, "") or "").strip()
        if path:
            _write_json(Path(path), payload)

    run_summary_path = str(dict(artifact_paths or {}).get("run_summary_path", "") or "").strip()
    updated_run_summary = dict(run_summary or {})
    if updated_run_summary:
        layout_template = dict(updated_run_summary.get("layout_template", {}) or {})
        updated_run_summary["trellis_task_id"] = context.task_id
        updated_run_summary["memory_hits"] = list(context.preloaded_rule_refs or [])
        updated_run_summary["promoted_rule_ids"] = list(memory_updates.get("promoted_rule_ids", []) or [])
        updated_run_summary["verification_gate_summary"] = gate_summary
        updated_run_summary["layout_template_source"] = str(layout_template.get("layout_template_source", "") or "")
        updated_run_summary["layout_template_mode"] = str(layout_template.get("layout_template_mode", "") or "")
        updated_run_summary["legacy_reference_sample_used"] = bool(layout_template.get("legacy_reference_sample_used", False))
        updated_run_summary["full_render_regression_confirmed"] = full_render_regression_confirmed
        if run_summary_path:
            _write_json(Path(run_summary_path), updated_run_summary)

    return {
        "memory_updates": memory_updates,
        "verification_gate_summary": gate_summary,
        "memory_ingest_report": memory_ingest_report,
        "spec_promotion_report": spec_promotion_report,
        "task_snapshot": snapshot.to_dict(),
        "updated_run_summary": updated_run_summary,
    }


def build_revision_request_context(
    request: RevisionRequest,
    *,
    school_profile: Any,
    output_path: str = "",
) -> TrellisRuntimeContext:
    """为导师修订请求准备 Trellis 上下文。"""
    truth_sources = build_truth_sources_payload(
        school_profile=school_profile,
        source_docx=request.source_docx,
        output_path=output_path,
        proposal_docx_path=request.proposal_docx_path,
        mentor_instructions=request.normalized_instructions(),
        extra_sources=dict(request.truth_sources or {}),
    )
    return prepare_trellis_task_context(
        mode="revision",
        school_profile=school_profile,
        metadata=dict(request.metadata or {}),
        source_docx=request.source_docx,
        output_path=output_path,
        revision_instructions=request.normalized_instructions(),
        proposal_docx_path=request.proposal_docx_path,
        task_id=request.task_id,
        truth_sources=truth_sources,
        source_inputs={
            "generated_replacement_count": len(dict(request.generated_replacements or {})),
            "revision_type": request.revision_type,
        },
        document_title=str(dict(request.metadata or {}).get("thesis_title", "") or ""),
    )

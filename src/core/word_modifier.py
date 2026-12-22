"""基于 python-docx 的论文 Word 定向修改工具。"""

from __future__ import annotations

from copy import deepcopy
import os
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph
from lxml import etree

from src.core.document_pipeline import (
    build_cover_metadata_payload,
    build_document_request,
    build_document_result,
    build_revision_report_payload,
    build_run_summary_payload,
    build_semantic_model,
    write_standard_artifacts,
)
from src.core.document_pipeline_models import DocumentBuildResult, RevisionRequest
from src.core.material_intake import analyze_reference_document
from src.core.task_package import build_task_package, require_task_package
from src.core.citation_alignment import build_citation_alignment_report
from src.core.deliverable_finalizer import finalize_deliverable_docx
from src.core.document_verifier import build_document_verification_report, write_document_verification_report
from src.core.docx_parser import quick_parse_docx
from src.core.format_profiles import resolve_school_format_profile
from src.core.guokai_template_policy import (
    build_layout_template_info,
    ensure_guokai_official_template_baseline,
    get_guokai_official_template_path,
    get_guokai_writing_spec_path,
    is_guokai_profile,
)
from src.core.guet_format_policy import is_guet_building_environment_profile
from src.core.output_organization import route_output_path_to_student_dir
from src.core.output_organization import verification_report_path_for_output
from src.core.render_validator import render_validation_to_payload, validate_blank_numbered_pages
from src.core.style_lint import lint_thesis_style
from src.core.trellis_runtime import (
    build_revision_request_context,
    finalize_trellis_task,
)
from src.utils.word_fields import best_effort_update_word_fields


SECTION_ALIASES = {
    "绪论": ["绪论", "前言", "引言", "研究背景"],
    "第1章": ["第1章", "第一章", "绪论"],
    "第2章": ["第2章", "第二章", "相关概念", "理论基础"],
    "第3章": ["第3章", "第三章", "现状问题", "问题及成因"],
    "第4章": ["第4章", "第四章", "对策建议", "系统设计", "系统实现"],
    "第5章": ["第5章", "第五章", "结论", "展望"],
    "可视化模块": ["可视化模块", "可视化", "展示模块", "图表展示"],
    "系统需求分析": ["系统需求分析", "需求分析", "需求模块"],
    "系统架构设计": ["系统架构设计", "架构设计", "系统设计", "技术架构"],
}

FORMAT_KEYWORDS = (
    "排版",
    "格式",
    "首行缩进",
    "缩进",
    "行距",
    "字号",
    "字体",
    "段落",
    "目录",
    "页码",
    "空白页",
    "空白段",
    "空行",
    "标题样式",
    "标题格式",
    "参考文献",
    "另起一页",
    "另起页",
    "新起一页",
    "新起页",
    "分页",
)

CONTENT_KEYWORDS = (
    "补充",
    "增加",
    "完善",
    "修改",
    "改写",
    "重写",
    "替换",
    "润色",
    "丰富",
    "精简",
    "压缩",
    "删除",
    "删去",
    "调整表述",
    "补写",
)

REPLACE_KEYWORDS = ("替换", "改写", "重写", "删除", "删去")


@dataclass
class SectionMatch:
    title: str
    paragraph_index: int
    score: int


@dataclass
class InstructionPlan:
    apply_content: bool = False
    replace_mode: bool = False
    normalize_body: bool = False
    normalize_references: bool = False
    ensure_reference_new_page: bool = False
    cleanup_blank_paragraphs: bool = False
    normalize_headings: bool = False
    update_fields: bool = False
    global_scope: bool = False


class WordModifier:
    """根据导师意见定位 Word 章节并执行内容与排版修改。"""

    def __init__(self, docx_path: str, school_profile: Any = None):
        self.docx_path = Path(docx_path).expanduser().resolve()
        if not self.docx_path.exists():
            raise FileNotFoundError(f"未找到待修改 Word 文件: {self.docx_path}")
        if self.docx_path.suffix.lower() != ".docx":
            raise ValueError("仅支持 .docx 文件")
        self.doc = Document(str(self.docx_path))
        self.profile = resolve_school_format_profile(school_profile)
        self._needs_field_update = False
        self._applied_steps: List[Dict[str, Any]] = []

    def _current_layout_template_info(self) -> Dict[str, Any]:
        runtime_template_path = (
            get_guokai_official_template_path()
            if is_guokai_profile(self.profile)
            else self.docx_path
        )
        return build_layout_template_info(
            profile=self.profile,
            layout_template_mode="revision_existing_docx",
            runtime_template_path=runtime_template_path,
            legacy_reference_sample_used=False,
        )

    def split_instructions(self, instruction_text: str) -> List[str]:
        raw_items = re.split(r"(?:\r?\n|；|;)+", str(instruction_text or ""))
        return [item.strip() for item in raw_items if item.strip()]

    def instruction_requires_generated_text(self, instruction: str) -> bool:
        return self.plan_instruction(instruction).apply_content

    def plan_instruction(self, instruction: str) -> InstructionPlan:
        normalized = str(instruction or "").strip()
        format_hit = any(keyword in normalized for keyword in FORMAT_KEYWORDS)
        content_hit = any(keyword in normalized for keyword in CONTENT_KEYWORDS)

        normalize_body = format_hit and any(
            keyword in normalized
            for keyword in ("排版", "格式", "首行缩进", "缩进", "行距", "字号", "字体", "段落")
        )
        normalize_references = "参考文献" in normalized
        ensure_reference_new_page = bool(
            re.search(r"参考文献.*(?:另起一页|另起页|新起一页|新起页|分页)", normalized)
            or ("参考文献" in normalized and "另起" in normalized)
        )
        cleanup_blank_paragraphs = any(
            keyword in normalized for keyword in ("空白页", "空白段", "空行", "多余空白", "删除空白")
        )
        normalize_headings = any(keyword in normalized for keyword in ("标题样式", "标题格式", "一级标题", "二级标题", "三级标题"))
        update_fields = any(keyword in normalized for keyword in ("目录", "页码", "自动目录", "更新目录", "更新页码", "更新域"))
        apply_content = content_hit or (not format_hit and bool(normalized))
        replace_mode = any(keyword in normalized for keyword in REPLACE_KEYWORDS)

        if normalize_references:
            update_fields = True
        if normalize_body or ensure_reference_new_page or cleanup_blank_paragraphs or normalize_headings:
            update_fields = True
        global_scope = self._instruction_targets_global_layout(
            instruction=normalized,
            normalize_body=normalize_body,
            normalize_references=normalize_references,
            ensure_reference_new_page=ensure_reference_new_page,
            cleanup_blank_paragraphs=cleanup_blank_paragraphs,
            normalize_headings=normalize_headings,
        )

        return InstructionPlan(
            apply_content=apply_content,
            replace_mode=replace_mode,
            normalize_body=normalize_body,
            normalize_references=normalize_references,
            ensure_reference_new_page=ensure_reference_new_page,
            cleanup_blank_paragraphs=cleanup_blank_paragraphs,
            normalize_headings=normalize_headings,
            update_fields=update_fields,
            global_scope=global_scope,
        )

    def _instruction_targets_global_layout(
        self,
        *,
        instruction: str,
        normalize_body: bool,
        normalize_references: bool,
        ensure_reference_new_page: bool,
        cleanup_blank_paragraphs: bool,
        normalize_headings: bool,
    ) -> bool:
        if not any(
            (
                normalize_body,
                normalize_references,
                ensure_reference_new_page,
                cleanup_blank_paragraphs,
                normalize_headings,
            )
        ):
            return False

        normalized = str(instruction or "").strip()
        if not normalized:
            return False

        if any(keyword in normalized for keyword in ("全文", "全篇", "整体", "统一", "通篇", "全局")):
            return True

        if not self._extract_target_labels(normalized) and not re.search(
            r"第\s*([0-9一二三四五六七八九十]+)\s*章", normalized
        ):
            return True

        return False

    def find_best_section(self, instruction: str) -> Dict[str, Any]:
        instruction = str(instruction or "").strip()
        if not instruction:
            return {}

        headings = self._collect_heading_candidates()
        if not headings:
            return {}

        target_labels = self._extract_target_labels(instruction)
        best: Optional[SectionMatch] = None

        for idx, paragraph in headings:
            text = paragraph.text.strip()
            score = self._score_heading(text, target_labels, instruction)
            if score <= 0:
                continue
            candidate = SectionMatch(title=text, paragraph_index=idx, score=score)
            if best is None or candidate.score > best.score:
                best = candidate

        if best is None:
            idx, paragraph = headings[0]
            best = SectionMatch(title=paragraph.text.strip(), paragraph_index=idx, score=0)

        return {
            "title": best.title,
            "paragraph_index": best.paragraph_index,
            "score": best.score,
        }

    def apply_instruction(
        self,
        instruction: str,
        generated_text: str = "",
        replace_mode: bool = False,
    ) -> None:
        plan = self.plan_instruction(instruction)
        section = {} if plan.global_scope else self.find_best_section(instruction)
        paragraphs = self.doc.paragraphs
        if not paragraphs:
            raise ValueError("目标 Word 文档没有可编辑段落")

        if section:
            heading_index = int(section["paragraph_index"])
            tail_index = self._find_section_tail_index(heading_index)
        else:
            heading_index = 0
            tail_index = len(paragraphs) - 1

        if plan.apply_content and str(generated_text or "").strip():
            target_style = self._choose_body_style(heading_index, tail_index)
            effective_replace_mode = replace_mode or plan.replace_mode
            if effective_replace_mode:
                replacement_index = self._find_last_nonempty_in_section(heading_index, tail_index)
                replacement_paragraph = self.doc.paragraphs[replacement_index]
                replacement_paragraph.text = ""
                if target_style is not None:
                    replacement_paragraph.style = target_style
                self._write_text_to_paragraph(replacement_paragraph, generated_text, target_style)
            else:
                anchor_paragraph = self.doc.paragraphs[tail_index]
                self._insert_text_block_after(anchor_paragraph, generated_text, target_style)

        if plan.normalize_headings:
            self._normalize_heading_styles()
        if plan.cleanup_blank_paragraphs:
            self._remove_redundant_empty_paragraphs()
        if plan.normalize_body:
            self._normalize_body_layout(None if plan.global_scope else section)
            self._normalize_body_citation_superscript(None if plan.global_scope else section)
        if plan.ensure_reference_new_page:
            self._ensure_reference_heading_new_page()
        if plan.normalize_references:
            self._normalize_reference_section()

        self._needs_field_update = self._needs_field_update or plan.update_fields or plan.apply_content
        self._applied_steps.append(
            {
                "instruction": instruction,
                "target_section": section.get("title", "") if section else "",
                "replace_mode": bool(replace_mode or plan.replace_mode),
                "generated_text_supplied": bool(str(generated_text or "").strip()),
                "plan": {
                    "apply_content": plan.apply_content,
                    "replace_mode": plan.replace_mode,
                    "normalize_body": plan.normalize_body,
                    "normalize_references": plan.normalize_references,
                    "ensure_reference_new_page": plan.ensure_reference_new_page,
                    "cleanup_blank_paragraphs": plan.cleanup_blank_paragraphs,
                    "normalize_headings": plan.normalize_headings,
                    "update_fields": plan.update_fields,
                    "global_scope": plan.global_scope,
                },
            }
        )

    def save_versioned(self, verify: bool = True) -> Path:
        request = RevisionRequest(
            source_docx=str(self.docx_path),
            school_profile=self.profile.name,
        )
        return Path(self.save_revision_result(request, verify=verify).output_path)

    def apply_revision_request(self, request: RevisionRequest) -> None:
        """按结构化修订请求执行修改。"""
        for instruction in request.normalized_instructions():
            self.apply_instruction(
                instruction=instruction,
                generated_text=str(request.generated_replacements.get(instruction, "") or ""),
                replace_mode=False,
            )

    def save_revision_result(
        self,
        request: RevisionRequest,
        verify: bool = True,
    ) -> DocumentBuildResult:
        """保存修订版，并输出统一 artifacts 与修订报告。"""
        save_started_at = time.perf_counter()
        if not request.task_package:
            material_records = [
                analyze_reference_document(
                    self.docx_path,
                    declared_role="user_draft",
                    school=str(getattr(self.profile, "school_scope_name", "") or getattr(self.profile, "school_name", "") or ""),
                    major=str(request.metadata.get("major", "") or ""),
                    document_type="revision",
                )
            ]
            if is_guokai_profile(self.profile):
                material_records.append(analyze_reference_document(
                    get_guokai_official_template_path(),
                    declared_role="official_template",
                    school=str(getattr(self.profile, "school_scope_name", "") or ""),
                    major=str(request.metadata.get("major", "") or ""),
                    document_type="revision",
                ))
                writing_spec = get_guokai_writing_spec_path()
                if writing_spec.exists():
                    material_records.append(analyze_reference_document(
                        writing_spec,
                        declared_role="official_guideline",
                        school=str(getattr(self.profile, "school_scope_name", "") or ""),
                        major=str(request.metadata.get("major", "") or ""),
                        document_type="revision",
                    ))
            request.task_package = build_task_package(
                mode="revision",
                user_request=str(request.metadata.get("user_request", "修订现有论文 Word") or "修订现有论文 Word"),
                school=str(getattr(self.profile, "school_scope_name", "") or getattr(self.profile, "school_name", "") or ""),
                major=str(request.metadata.get("major", "") or ""),
                document_type="revision",
                student=request.metadata,
                materials=material_records,
                profile=self.profile,
                task_rules=dict(request.metadata.get("task_format_rules", {}) or {}),
                advisor_rules=dict(request.metadata.get("advisor_format_rules", {}) or {}),
                spec_confirmations=dict(request.metadata.get("document_spec_confirmations", {}) or {}),
                approvals={"revision_instructions_confirmed": bool(request.normalized_instructions())},
                delivery_requirements={"preserve_media": True, "structure_verification": True, "render_validation": True},
                formal_requested=bool(request.metadata.get("formal_requested", False)),
                modifies_existing_formal_doc=bool(request.metadata.get("modifies_existing_formal_doc", False)),
                user_confirmed_formal_revision=bool(request.metadata.get("user_confirmed_formal_revision", False)),
                task_id=str(request.task_id or request.metadata.get("student_id", "") or ""),
            )
            request.material_manifest = dict(request.task_package["material_manifest"])
            request.document_spec = dict(request.task_package["document_spec"])
        require_task_package(
            request.task_package,
            require_formal=bool(request.metadata.get("formal_requested", False)),
        )
        parent = self.docx_path.parent
        stem = self.docx_path.stem
        output_dir = parent
        output_stem = stem
        proposal_docx_path = ""
        if isinstance(request.metadata, dict):
            raw_output_dir = str(request.metadata.get("output_dir", "") or "").strip()
            raw_output_stem = str(request.metadata.get("output_stem", "") or "").strip()
            proposal_docx_path = str(request.metadata.get("proposal_docx_path", "") or "").strip()
            if raw_output_dir:
                output_dir = Path(raw_output_dir).expanduser().resolve()
            if raw_output_stem:
                output_stem = raw_output_stem
        # 默认写到 output 根目录时，自动归入学生目录；显式目录保持原意。
        output_dir = route_output_path_to_student_dir(
            output_dir / f"{output_stem}.docx",
            str(request.metadata.get("student_name", "") or "") if isinstance(request.metadata, dict) else "",
        ).parent
        output_dir.mkdir(parents=True, exist_ok=True)
        request.proposal_docx_path = request.proposal_docx_path or proposal_docx_path
        ensure_guokai_official_template_baseline(profile=self.profile)
        trellis_context = build_revision_request_context(
            request,
            school_profile=self.profile,
            output_path=str(output_dir / f"{output_stem}.docx"),
        )
        request.task_id = trellis_context.task_id
        request.memory_bucket = trellis_context.memory_bucket
        request.preloaded_rule_refs = list(trellis_context.preloaded_rule_refs or [])
        request.truth_sources = dict(trellis_context.truth_sources or {})
        for version in range(1, 1000):
            candidate = output_dir / f"{output_stem}_v{version}.docx"
            if candidate.exists():
                continue
            guokai_heading_sequence = self._collect_guokai_heading_sequence()
            cover_metadata = self._build_cover_metadata(request)
            self._apply_cover_metadata_to_document(cover_metadata)
            if is_guokai_profile(self.profile):
                self._ensure_body_section_boundary()
                self._apply_guokai_official_section_layout()
            self._normalize_body_layout()
            self._normalize_body_citation_superscript()
            self._cleanup_front_matter_page_breaks()
            if is_guokai_profile(self.profile):
                self._normalize_guokai_official_typography()
            self._apply_document_spec(request.document_spec)
            self.doc.save(str(candidate))
            if is_guokai_profile(self.profile):
                self._sync_guokai_official_package_settings(candidate)
            best_effort_update_word_fields(candidate)
            heading_intro_overrides = {}
            include_front_matter_titles_in_toc: List[str] = []
            if isinstance(request.metadata, dict):
                raw_overrides = request.metadata.get("heading_intro_overrides", {})
                if isinstance(raw_overrides, dict):
                    heading_intro_overrides = raw_overrides
                include_front_matter_titles_in_toc = [
                    str(item or "").strip()
                    for item in list(request.metadata.get("include_front_matter_titles_in_toc") or [])
                    if str(item or "").strip()
                ]
            finalization_report = finalize_deliverable_docx(
                candidate,
                school_profile=self.profile,
                cover_metadata=cover_metadata,
                thesis_title=cover_metadata.get("thesis_title", ""),
                proposal_docx_path=proposal_docx_path,
                heading_intro_overrides=heading_intro_overrides,
                include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
                citation_seed_enabled=False,
                normalize_citation_density_enabled=False,
            )
            if is_guokai_profile(self.profile):
                self.doc = Document(str(candidate))
                self._apply_guokai_official_section_layout()
                self._apply_cover_metadata_to_document(cover_metadata)
                self._reapply_guokai_heading_sequence(guokai_heading_sequence)
                self._normalize_heading_styles()
                self._normalize_guokai_official_typography()
                self.doc.save(str(candidate))
                self._sync_guokai_official_package_settings(candidate)
                best_effort_update_word_fields(candidate)
                finalization_report = finalize_deliverable_docx(
                    candidate,
                    school_profile=self.profile,
                    cover_metadata=cover_metadata,
                    thesis_title=cover_metadata.get("thesis_title", ""),
                    proposal_docx_path=proposal_docx_path,
                    heading_intro_overrides=heading_intro_overrides,
                    include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
                    citation_seed_enabled=False,
                    normalize_citation_density_enabled=False,
                )
                self.doc = Document(str(candidate))
            style_lint_report = self._build_style_lint_report(candidate)
            style_lint_report = self._finalize_style_lint_report(style_lint_report, request)
            render_validation_result = validate_blank_numbered_pages(candidate)
            render_validation = render_validation_to_payload(render_validation_result)
            # 格式修订不改变用户已有的参考文献选择，文献时效性不应阻断
            # 封面、目录或导师格式意见的交付。
            verification_profile = replace(self.profile, references_min_recent_ratio=0.0)
            verification_report = build_document_verification_report(
                candidate,
                student_name=cover_metadata.get("student_name", ""),
                thesis_title=cover_metadata.get("thesis_title", ""),
                chapter_titles=self._collect_primary_headings(candidate),
                include_summary_consistency=False,
                school_profile=verification_profile,
                cover_metadata=cover_metadata,
                style_lint_report=style_lint_report,
                enforce_reference_only_cited=bool(
                    dict(getattr(self.profile, "reference_policy", {}) or {}).get("require_cited_only", True)
                ),
                finalization_report=finalization_report,
                render_validation=render_validation,
                layout_template_info=self._current_layout_template_info(),
            )
            semantic_model = self._build_semantic_model_for_target(
                candidate,
                request=request,
                cover_metadata=cover_metadata,
                style_lint_report=style_lint_report,
            )
            build_request = build_document_request(
                mode="revision",
                school_profile=self.profile.name,
                task_id=request.task_id,
                memory_bucket=request.memory_bucket,
                source_docx=str(self.docx_path),
                output_path=str(candidate),
                metadata=cover_metadata,
                content={
                    "title": cover_metadata.get("thesis_title", ""),
                    "instruction_count": len(request.normalized_instructions()),
                    "target_docx": str(candidate),
                },
                references=list(semantic_model.references or []),
                revision_instructions=request.normalized_instructions(),
                truth_sources=dict(request.truth_sources or {}),
                preloaded_rule_refs=list(request.preloaded_rule_refs or []),
                material_manifest=dict(request.material_manifest or {}),
                document_spec=dict(request.document_spec or {}),
                task_package=dict(request.task_package or {}),
            )
            stage_summary = {
                "save_revision_result": {
                    "status": "success",
                    "elapsed_sec": round(time.perf_counter() - save_started_at, 3),
                },
                "revision_plan": {
                    "status": "success",
                    "instruction_count": len(request.normalized_instructions()),
                },
                "document": {
                    "status": "success",
                    "thesis_path": str(candidate),
                },
                "verification": {
                    "status": (
                        "success"
                        if verification_report.get("overall_result") == "PASS"
                        else "failed"
                    ),
                    "overall_result": verification_report.get("overall_result", ""),
                },
            }
            reference_summary = {
                "source": "word_modifier",
                "total_count": len(semantic_model.references or []),
                "recent_ratio": 0.0,
            }
            citation_alignment_report = build_citation_alignment_report(
                candidate,
                writing_spec_docx=str(
                    request.truth_sources.get("writing_spec_docx", "")
                    or get_guokai_writing_spec_path()
                ),
            )
            run_summary = build_run_summary_payload(
                build_request=build_request,
                thesis_config=None,
                output_path=candidate,
                stage_summary=stage_summary,
                semantic_model=semantic_model,
                reference_summary=reference_summary,
                style_lint_report=style_lint_report,
                render_validation=render_validation,
                docx_verification=verification_report,
                layout_template_info=self._current_layout_template_info(),
            )
            revision_report = build_revision_report_payload(
                request=request,
                applied_steps=self._applied_steps,
                output_path=candidate,
                style_lint_report=style_lint_report,
                verification_overall_result=verification_report.get("overall_result", ""),
            )
            artifact_paths = write_standard_artifacts(
                output_path=candidate,
                run_summary=run_summary,
                reference_pool_summary=reference_summary,
                style_lint_report=style_lint_report,
                docx_verification=verification_report,
                render_validation=render_validation,
                citation_alignment_report=citation_alignment_report,
                semantic_model=semantic_model,
                revision_report=revision_report,
                task_package=dict(request.task_package or {}),
                material_manifest=dict(request.material_manifest or {}),
                document_spec=dict(request.document_spec or {}),
            )
            trellis_updates = finalize_trellis_task(
                context=trellis_context,
                artifact_paths=artifact_paths,
                verification_report=verification_report,
                render_validation=render_validation,
                style_lint_report=style_lint_report,
                revision_instructions=request.normalized_instructions(),
                run_summary=run_summary,
            )
            return build_document_result(
                mode="revision",
                school_profile=self.profile.name,
                output_path=candidate,
                verification_path=artifact_paths.get("docx_verification_path", ""),
                artifact_paths=artifact_paths,
                overall_result=verification_report.get("overall_result", ""),
                cover_metadata=cover_metadata,
                style_lint_report=style_lint_report,
                render_validation=render_validation,
                reference_pool_summary=reference_summary,
                semantic_model=semantic_model,
                profile=self.profile,
                verification_gate_summary=trellis_updates.get("verification_gate_summary", {}),
                memory_updates=trellis_updates.get("memory_updates", {}),
                extra={
                    "instruction_count": len(request.normalized_instructions()),
                    "applied_step_count": len(self._applied_steps),
                    "finalization_report": finalization_report,
                },
            )
        raise RuntimeError("无法为修改后的 Word 分配新版本文件名")

    def _apply_document_spec(self, spec: Dict[str, Any]) -> None:
        """把统一规范中的确定性页面、正文和标题属性写入当前文档。"""
        resolved = dict((spec or {}).get("resolved", {}) or {})
        page = dict(resolved.get("page", {}) or {})
        margins = dict(page.get("margins_cm", {}) or {})
        for section in self.doc.sections:
            if margins.get("top") is not None:
                section.top_margin = Cm(float(margins["top"]))
            if margins.get("bottom") is not None:
                section.bottom_margin = Cm(float(margins["bottom"]))
            if margins.get("left") is not None:
                section.left_margin = Cm(float(margins["left"]))
            if margins.get("right") is not None:
                section.right_margin = Cm(float(margins["right"]))
            if margins.get("header") is not None:
                section.header_distance = Cm(float(margins["header"]))
            if margins.get("footer") is not None:
                section.footer_distance = Cm(float(margins["footer"]))

        body_spec = dict(resolved.get("body", {}) or {})
        heading_specs = dict(resolved.get("headings", {}) or {})
        for paragraph in self.doc.paragraphs:
            level = self._paragraph_heading_level(paragraph)
            if level is None:
                if body_spec.get("first_line_indent_cm") is not None and paragraph.text.strip():
                    paragraph.paragraph_format.first_line_indent = Cm(float(body_spec["first_line_indent_cm"]))
                if body_spec.get("line_spacing") is not None:
                    paragraph.paragraph_format.line_spacing = float(body_spec["line_spacing"])
                continue
            level_spec = dict(heading_specs.get(f"level_{level}", {}) or {})
            if level_spec.get("font_size_pt") is not None:
                for run in paragraph.runs:
                    run.font.size = Pt(float(level_spec["font_size_pt"]))
            if level_spec.get("bold") is not None:
                for run in paragraph.runs:
                    run.bold = bool(level_spec["bold"])

    def _collect_heading_candidates(self) -> List[tuple[int, Paragraph]]:
        candidates: List[tuple[int, Paragraph]] = []
        for idx, paragraph in enumerate(self.doc.paragraphs):
            text = paragraph.text.strip()
            if not text:
                continue
            style_name = getattr(paragraph.style, "name", "") or ""
            if style_name.lower().startswith("heading"):
                candidates.append((idx, paragraph))
                continue
            if self._looks_like_heading(text):
                candidates.append((idx, paragraph))
        return candidates

    def _extract_target_labels(self, instruction: str) -> List[str]:
        labels: List[str] = []
        for label, aliases in SECTION_ALIASES.items():
            if any(alias in instruction for alias in aliases):
                labels.append(label)
        chapter_match = re.search(r"第\s*([0-9一二三四五六七八九十]+)\s*章", instruction)
        if chapter_match:
            labels.append(f"第{chapter_match.group(1)}章")
        return labels

    def _score_heading(self, heading_text: str, labels: List[str], instruction: str) -> int:
        score = 0
        for label in labels:
            aliases = SECTION_ALIASES.get(label, [label])
            if any(alias in heading_text for alias in aliases):
                score += 10
        if "可视化" in instruction and "可视化" in heading_text:
            score += 8
        if "绪论" in instruction and ("绪论" in heading_text or "引言" in heading_text):
            score += 8
        if "对策" in instruction and ("对策" in heading_text or "建议" in heading_text):
            score += 8
        if "系统" in instruction and "系统" in heading_text:
            score += 4
        return score

    def _find_section_tail_index(self, heading_index: int) -> int:
        paragraphs = self.doc.paragraphs
        tail_index = heading_index
        current_level = self._paragraph_heading_level(paragraphs[heading_index]) or 9
        for idx in range(heading_index + 1, len(paragraphs)):
            paragraph = paragraphs[idx]
            text = paragraph.text.strip()
            next_level = self._paragraph_heading_level(paragraph)
            if text and next_level is not None and next_level <= current_level:
                break
            tail_index = idx
        return tail_index

    def _find_last_nonempty_in_section(self, heading_index: int, tail_index: int) -> int:
        for idx in range(tail_index, heading_index, -1):
            if self.doc.paragraphs[idx].text.strip():
                return idx
        return heading_index

    def _choose_body_style(self, heading_index: int, tail_index: int):
        for idx in range(heading_index + 1, tail_index + 1):
            paragraph = self.doc.paragraphs[idx]
            if self._is_body_paragraph(paragraph):
                return paragraph.style
        try:
            return self.doc.styles["Normal"]
        except Exception:
            return self.doc.paragraphs[heading_index].style

    def _write_text_to_paragraph(self, paragraph: Paragraph, text: str, style=None) -> None:
        blocks = self._split_text_blocks(text)
        first_block = blocks[0] if blocks else ""
        if style is not None:
            paragraph.style = style
        self._clear_paragraph_content_keep_format(paragraph)
        self._write_inline_text(paragraph, first_block)

        anchor = paragraph
        for block in blocks[1:]:
            anchor = self._insert_paragraph_after(anchor, block, style)

    def _insert_text_block_after(self, paragraph: Paragraph, text: str, style=None) -> Paragraph:
        blocks = self._split_text_blocks(text)
        anchor = paragraph
        for block in blocks:
            anchor = self._insert_paragraph_after(anchor, block, style)
        return anchor

    def _split_text_blocks(self, text: str) -> List[str]:
        normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not normalized:
            return []
        blocks = re.split(r"\n\s*\n", normalized)
        return [re.sub(r"\s+", " ", block).strip() for block in blocks if block.strip()]

    def _write_inline_text(self, paragraph: Paragraph, text: str) -> None:
        if not str(text or ""):
            return
        pattern = r'(\[\d+(?:-\d+)?\](?:\[\d+(?:-\d+)?\])*)'
        for part in re.split(pattern, str(text)):
            if not part:
                continue
            run = paragraph.add_run(part)
            if re.match(r'^\[\d+(?:-\d+)?\](?:\[\d+(?:-\d+)?\])*$', part):
                run.font.superscript = True

    def _clear_paragraph_content_keep_format(self, paragraph: Paragraph) -> None:
        for child in list(paragraph._p):
            if child.tag == qn("w:pPr"):
                continue
            paragraph._p.remove(child)

    def _compact_text(self, text: str) -> str:
        return re.sub(r"\s+", "", str(text or "")).strip().upper()

    def _resolve_paragraph_alignment(
        self,
        raw_value: Optional[str],
        default: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
    ) -> WD_ALIGN_PARAGRAPH:
        normalized = str(raw_value or "").strip().lower()
        mapping = {
            "left": WD_ALIGN_PARAGRAPH.LEFT,
            "center": WD_ALIGN_PARAGRAPH.CENTER,
            "right": WD_ALIGN_PARAGRAPH.RIGHT,
            "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
            "distributed": WD_ALIGN_PARAGRAPH.DISTRIBUTE,
        }
        return mapping.get(normalized, default)

    def _set_run_font(
        self,
        run,
        *,
        font_name: str,
        east_asia_font: str,
        size_pt: float,
        bold: Optional[bool] = None,
    ) -> None:
        if run is None:
            return
        run.font.name = font_name
        run.font.size = Pt(float(size_pt or 12.0))
        if bold is not None:
            run.bold = bold
            run.font.bold = bold

        r_pr = run._element.get_or_add_rPr()
        r_fonts = r_pr.rFonts
        if r_fonts is None:
            r_fonts = OxmlElement("w:rFonts")
            r_pr.append(r_fonts)
        r_fonts.set(qn("w:ascii"), font_name)
        r_fonts.set(qn("w:hAnsi"), font_name)
        r_fonts.set(qn("w:eastAsia"), east_asia_font)
        r_fonts.set(qn("w:cs"), east_asia_font)

    def _apply_line_spacing(
        self,
        paragraph: Paragraph,
        *,
        mode: str = "multiple",
        multiple: float = 1.5,
        exact_pt: float = 20.0,
    ) -> None:
        normalized = str(mode or "multiple").strip().lower()
        if normalized == "exactly":
            paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            paragraph.paragraph_format.line_spacing = Pt(float(exact_pt or 20.0))
            return
        paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
        paragraph.paragraph_format.line_spacing = float(multiple or 1.5)

    def _apply_paragraph_run_fonts(
        self,
        paragraph: Paragraph,
        *,
        font_name: str,
        east_asia_font: str,
        size_pt: float,
        bold: Optional[bool] = None,
    ) -> None:
        for run in paragraph.runs:
            self._set_run_font(
                run,
                font_name=font_name,
                east_asia_font=east_asia_font,
                size_pt=size_pt,
                bold=bold,
            )

    def _is_toc_title(self, text: str) -> bool:
        return self._compact_text(text) in {"目录", "目 录".replace(" ", "")}

    def _extract_toc_entry_title(self, text: str) -> str:
        normalized = str(text or "").strip()
        if not normalized:
            return ""
        match = re.match(r"^(.*?)[\t .．…·•]*([0-9]+|[IVXLCDMivxlcdm]+)\s*$", normalized)
        if match:
            return str(match.group(1) or "").strip(" .．…·•\t")
        return normalized

    def _infer_toc_entry_level_from_text(self, text: str) -> int:
        level = self._infer_heading_level(self._extract_toc_entry_title(text))
        if level is None:
            return 1
        return max(1, min(int(level), 3))

    def _is_abstract_title(self, text: str) -> bool:
        return self._compact_text(text) == "摘要"

    def _is_english_abstract_title(self, text: str) -> bool:
        return self._compact_text(text) == "ABSTRACT"

    def _is_keywords_line(self, text: str) -> bool:
        stripped = str(text or "").strip()
        return stripped.startswith(("关键词", "关键字", "Keywords", "KEYWORDS"))

    def _is_table_or_figure_title(self, text: str) -> bool:
        normalized = str(text or "").strip()
        return bool(re.match(r"^(表|图)\s*\d+(?:[-－—]\d+)?", normalized))

    def _is_source_note_line(self, text: str) -> bool:
        normalized = str(text or "").strip()
        return normalized.startswith(("数据来源", "资料来源", "注：", "注:", "说明：", "说明:"))

    def _apply_body_font_layout(
        self,
        paragraph: Paragraph,
        *,
        font_size_pt: float,
        first_line_indent_cm: float,
        line_spacing: float,
        line_spacing_mode: str = "multiple",
        line_spacing_exact_pt: float = 20.0,
        alignment: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
        bold: Optional[bool] = None,
    ) -> None:
        paragraph.alignment = alignment
        paragraph.paragraph_format.first_line_indent = Cm(float(first_line_indent_cm or 0.0))
        paragraph.paragraph_format.left_indent = None
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        self._apply_line_spacing(
            paragraph,
            mode=line_spacing_mode,
            multiple=float(line_spacing or 1.5),
            exact_pt=float(line_spacing_exact_pt or 20.0),
        )
        self._apply_paragraph_run_fonts(
            paragraph,
            font_name="Times New Roman",
            east_asia_font="宋体",
            size_pt=float(font_size_pt or 12.0),
            bold=bold,
        )

    def _apply_heading_format(self, paragraph: Paragraph, level: int) -> None:
        if level == 1:
            paragraph.alignment = self._resolve_paragraph_alignment(
                getattr(self.profile, "heading1_alignment", "left"),
                default=WD_ALIGN_PARAGRAPH.LEFT,
            )
            paragraph.paragraph_format.first_line_indent = Cm(
                float(getattr(self.profile, "heading1_first_line_indent_cm", 0.0) or 0.0)
            )
            paragraph.paragraph_format.left_indent = None
            paragraph.paragraph_format.space_before = Pt(
                float(getattr(self.profile, "heading1_space_before_pt", 24.0) or 24.0)
            )
            paragraph.paragraph_format.space_after = Pt(
                float(getattr(self.profile, "heading1_space_after_pt", 24.0) or 24.0)
            )
            self._apply_line_spacing(
                paragraph,
                multiple=float(getattr(self.profile, "heading1_line_spacing", 1.0) or 1.0),
                exact_pt=20.0,
            )
            self._apply_paragraph_run_fonts(
                paragraph,
                font_name="Times New Roman",
                east_asia_font="黑体",
                size_pt=float(getattr(self.profile, "heading1_font_size_pt", 18.0) or 18.0),
                bold=bool(getattr(self.profile, "heading1_bold", True)),
            )
            return

        if level == 2:
            paragraph.alignment = self._resolve_paragraph_alignment(
                getattr(self.profile, "heading2_alignment", "left"),
                default=WD_ALIGN_PARAGRAPH.LEFT,
            )
            paragraph.paragraph_format.first_line_indent = Cm(
                float(getattr(self.profile, "heading2_first_line_indent_cm", 0.0) or 0.0)
            )
            paragraph.paragraph_format.left_indent = None
            paragraph.paragraph_format.space_before = Pt(
                float(getattr(self.profile, "heading2_space_before_pt", 18.0) or 18.0)
            )
            paragraph.paragraph_format.space_after = Pt(
                float(getattr(self.profile, "heading2_space_after_pt", 18.0) or 18.0)
            )
            self._apply_line_spacing(
                paragraph,
                multiple=float(getattr(self.profile, "heading2_line_spacing", 1.0) or 1.0),
                exact_pt=20.0,
            )
            self._apply_paragraph_run_fonts(
                paragraph,
                font_name="Times New Roman",
                east_asia_font="黑体",
                size_pt=float(getattr(self.profile, "heading2_font_size_pt", 15.0) or 15.0),
                bold=bool(getattr(self.profile, "heading2_bold", True)),
            )
            return

        if level == 3:
            paragraph.alignment = self._resolve_paragraph_alignment(
                getattr(self.profile, "heading3_alignment", "left"),
                default=WD_ALIGN_PARAGRAPH.LEFT,
            )
            paragraph.paragraph_format.left_indent = Cm(
                float(getattr(self.profile, "heading3_left_indent_cm", 0.74) or 0.74)
            )
            paragraph.paragraph_format.first_line_indent = Cm(
                float(getattr(self.profile, "heading3_first_line_indent_cm", 0.0) or 0.0)
            )
            paragraph.paragraph_format.space_before = Pt(
                float(getattr(self.profile, "heading3_space_before_pt", 0.0) or 0.0)
            )
            paragraph.paragraph_format.space_after = Pt(
                float(getattr(self.profile, "heading3_space_after_pt", 0.0) or 0.0)
            )
            self._apply_line_spacing(
                paragraph,
                multiple=float(getattr(self.profile, "heading3_line_spacing", 1.5) or 1.5),
                exact_pt=20.0,
            )
            self._apply_paragraph_run_fonts(
                paragraph,
                font_name="Times New Roman",
                east_asia_font=str(getattr(self.profile, "heading3_font_east_asia", "黑体") or "黑体"),
                size_pt=float(getattr(self.profile, "heading3_font_size_pt", 12.0) or 12.0),
                bold=bool(getattr(self.profile, "heading3_bold", True)),
            )
            return

        if level == 4:
            paragraph.alignment = self._resolve_paragraph_alignment(
                getattr(self.profile, "heading4_alignment", "left"),
                default=WD_ALIGN_PARAGRAPH.LEFT,
            )
            paragraph.paragraph_format.left_indent = Cm(
                float(getattr(self.profile, "heading4_left_indent_cm", 0.0) or 0.0)
            )
            paragraph.paragraph_format.first_line_indent = Cm(
                float(getattr(self.profile, "heading4_first_line_indent_cm", 0.74) or 0.74)
            )
            paragraph.paragraph_format.space_before = Pt(
                float(getattr(self.profile, "heading4_space_before_pt", 6.0) or 6.0)
            )
            paragraph.paragraph_format.space_after = Pt(
                float(getattr(self.profile, "heading4_space_after_pt", 6.0) or 6.0)
            )
            self._apply_line_spacing(
                paragraph,
                multiple=float(getattr(self.profile, "heading4_line_spacing", 1.5) or 1.5),
                exact_pt=20.0,
            )
            self._apply_paragraph_run_fonts(
                paragraph,
                font_name="Times New Roman",
                east_asia_font=str(getattr(self.profile, "heading4_font_east_asia", "楷体") or "楷体"),
                size_pt=float(getattr(self.profile, "heading4_font_size_pt", 12.0) or 12.0),
                bold=bool(getattr(self.profile, "heading4_bold", True)),
            )

    def _normalize_guokai_official_typography(self) -> None:
        paragraphs = list(self.doc.paragraphs)
        abstract_index = next(
            (idx for idx, paragraph in enumerate(paragraphs) if self._is_abstract_title(paragraph.text)),
            None,
        )
        toc_title_index = next(
            (idx for idx, paragraph in enumerate(paragraphs) if self._is_toc_title(paragraph.text)),
            None,
        )
        reference_heading_index = self._find_reference_heading_index()
        body_heading_search_start = (abstract_index + 1) if abstract_index is not None else 0
        first_body_heading_index = next(
            (
                idx
                for idx, paragraph in enumerate(paragraphs[body_heading_search_start:], start=body_heading_search_start)
                if self._paragraph_heading_level(paragraph) == 1
                and not self._is_reference_heading(paragraph.text)
                and not self._is_abstract_title(paragraph.text)
                and not self._is_toc_title(paragraph.text)
            ),
            None,
        )
        has_static_toc = (
            toc_title_index is not None
            and abstract_index is not None
            and toc_title_index < abstract_index
        )

        for idx, paragraph in enumerate(paragraphs):
            text = str(paragraph.text or "").strip()
            if not text:
                continue

            # 旧模板的正文运行往往只有字号，没有显式东亚字体；WPS 与
            # LibreOffice 会因此采用不同回退字体，导致分页和目录页码漂移。
            # 在国开正式稿中统一写入宋体/黑体字体映射，保持两种渲染器一致。
            if not (has_static_toc and toc_title_index <= idx < abstract_index):
                heading_level = self._paragraph_heading_level(paragraph)
                east_asia_font = "黑体" if heading_level in (1, 2, 3, 4) or self._is_abstract_title(text) else "宋体"
                self._apply_paragraph_run_fonts(
                    paragraph,
                    font_name="Times New Roman",
                    east_asia_font=east_asia_font,
                    size_pt=float(paragraph.runs[0].font.size.pt if paragraph.runs and paragraph.runs[0].font.size else 12.0),
                )

            if has_static_toc and toc_title_index <= idx < abstract_index:
                if idx == toc_title_index:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    paragraph.paragraph_format.first_line_indent = Cm(0)
                    paragraph.paragraph_format.left_indent = None
                    paragraph.paragraph_format.space_before = Pt(
                        float(getattr(self.profile, "toc_title_space_before_pt", 24.0) or 24.0)
                    )
                    paragraph.paragraph_format.space_after = Pt(
                        float(getattr(self.profile, "toc_title_space_after_pt", 24.0) or 24.0)
                    )
                    self._apply_line_spacing(
                        paragraph,
                        multiple=float(getattr(self.profile, "toc_title_line_spacing", 1.0) or 1.0),
                        exact_pt=float(getattr(self.profile, "toc_entry_line_spacing_exact_pt", 20.0) or 20.0),
                    )
                    self._apply_paragraph_run_fonts(
                        paragraph,
                        font_name="Times New Roman",
                        east_asia_font="黑体",
                        size_pt=float(getattr(self.profile, "toc_title_font_size_pt", 18.0) or 18.0),
                        bold=bool(getattr(self.profile, "toc_title_bold", True)),
                    )
                else:
                    toc_style_match = re.fullmatch(r"toc\s+(\d+)", paragraph.style.name, re.IGNORECASE)
                    toc_level = int(toc_style_match.group(1)) if toc_style_match else self._infer_toc_entry_level_from_text(text)
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    paragraph.paragraph_format.first_line_indent = Cm(0)
                    paragraph.paragraph_format.left_indent = Cm(0)
                    paragraph.paragraph_format.first_line_indent = Cm(0)
                    paragraph.paragraph_format.space_before = Pt(0)
                    paragraph.paragraph_format.space_after = Pt(0)
                    self._apply_line_spacing(
                        paragraph,
                        mode=str(getattr(self.profile, "toc_entry_line_spacing_mode", "multiple") or "multiple"),
                        multiple=float(getattr(self.profile, "body_line_spacing", 1.5) or 1.5),
                        exact_pt=float(getattr(self.profile, "toc_entry_line_spacing_exact_pt", 20.0) or 20.0),
                    )
                    self._apply_paragraph_run_fonts(
                        paragraph,
                        font_name="Times New Roman",
                        east_asia_font="宋体",
                        size_pt=12.0,
                    )
                continue

            if self._is_abstract_title(text):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.paragraph_format.first_line_indent = Cm(0)
                paragraph.paragraph_format.left_indent = None
                paragraph.paragraph_format.space_before = Pt(
                    float(getattr(self.profile, "abstract_title_space_before_pt", 24.0) or 24.0)
                )
                paragraph.paragraph_format.space_after = Pt(
                    float(getattr(self.profile, "abstract_title_space_after_pt", 24.0) or 24.0)
                )
                self._apply_line_spacing(paragraph, multiple=1.0, exact_pt=20.0)
                self._apply_paragraph_run_fonts(
                    paragraph,
                    font_name="Times New Roman",
                    east_asia_font="黑体",
                    size_pt=float(getattr(self.profile, "abstract_title_font_size_pt", 18.0) or 18.0),
                    bold=True,
                )
                continue

            if self._is_english_abstract_title(text):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.paragraph_format.first_line_indent = Cm(0)
                paragraph.paragraph_format.left_indent = None
                paragraph.paragraph_format.space_before = Pt(24)
                paragraph.paragraph_format.space_after = Pt(24)
                self._apply_line_spacing(paragraph, multiple=1.0, exact_pt=20.0)
                self._apply_paragraph_run_fonts(
                    paragraph,
                    font_name="Times New Roman",
                    east_asia_font="Times New Roman",
                    size_pt=float(getattr(self.profile, "abstract_en_title_font_size_pt", 18.0) or 18.0),
                    bold=bool(getattr(self.profile, "abstract_en_title_bold", True)),
                )
                continue

            if self._is_keywords_line(text):
                font_name = "Times New Roman" if self._compact_text(text).startswith("KEYWORDS") else "Times New Roman"
                east_asia_font = "Times New Roman" if self._compact_text(text).startswith("KEYWORDS") else "宋体"
                font_size = (
                    float(getattr(self.profile, "keywords_en_value_font_size_pt", 14.0) or 14.0)
                    if self._compact_text(text).startswith("KEYWORDS")
                    else float(getattr(self.profile, "keywords_value_font_size_pt", 14.0) or 14.0)
                )
                indent = (
                    float(getattr(self.profile, "keywords_en_first_line_indent_cm", 0.74) or 0.74)
                    if self._compact_text(text).startswith("KEYWORDS")
                    else float(getattr(self.profile, "keywords_first_line_indent_cm", 0.74) or 0.74)
                )
                paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                paragraph.paragraph_format.first_line_indent = Cm(indent)
                paragraph.paragraph_format.left_indent = None
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                self._apply_line_spacing(
                    paragraph,
                    mode=str(
                        getattr(
                            self.profile,
                            "keywords_en_line_spacing_mode" if self._compact_text(text).startswith("KEYWORDS") else "keywords_line_spacing_mode",
                            "multiple",
                        )
                        or "multiple"
                    ),
                    multiple=float(
                        getattr(
                            self.profile,
                            "keywords_en_line_spacing" if self._compact_text(text).startswith("KEYWORDS") else "keywords_line_spacing",
                            1.5,
                        )
                        or 1.5
                    ),
                    exact_pt=float(
                        getattr(
                            self.profile,
                            "keywords_en_line_spacing_exact_pt" if self._compact_text(text).startswith("KEYWORDS") else "keywords_line_spacing_exact_pt",
                            20.0,
                        )
                        or 20.0
                    ),
                )
                self._apply_paragraph_run_fonts(
                    paragraph,
                    font_name=font_name,
                    east_asia_font=east_asia_font,
                    size_pt=font_size,
                )
                label_match = re.match(r"^(关键词|关键字|Keywords|KEYWORDS)(\s*[：:])", text)
                if label_match:
                    label = label_match.group(0)
                    value = text[len(label):]
                    self._clear_paragraph_content_keep_format(paragraph)
                    label_run = paragraph.add_run(label)
                    value_run = paragraph.add_run(value)
                    self._set_run_font(
                        label_run,
                        font_name=font_name,
                        east_asia_font=east_asia_font,
                        size_pt=font_size,
                        bold=True,
                    )
                    self._set_run_font(
                        value_run,
                        font_name=font_name,
                        east_asia_font=east_asia_font,
                        size_pt=font_size,
                        bold=False,
                    )
                continue

            if self._is_reference_heading(text):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.paragraph_format.first_line_indent = Cm(0)
                paragraph.paragraph_format.left_indent = None
                paragraph.paragraph_format.space_before = Pt(
                    float(getattr(self.profile, "references_title_space_before_pt", 24.0) or 24.0)
                )
                paragraph.paragraph_format.space_after = Pt(
                    float(getattr(self.profile, "references_title_space_after_pt", 24.0) or 24.0)
                )
                self._apply_line_spacing(paragraph, multiple=1.0, exact_pt=20.0)
                self._apply_paragraph_run_fonts(
                    paragraph,
                    font_name="Times New Roman",
                    east_asia_font="黑体",
                    size_pt=float(getattr(self.profile, "references_title_font_size_pt", 18.0) or 18.0),
                    bold=bool(getattr(self.profile, "references_title_bold", True)),
                )
                continue

            level = self._paragraph_heading_level(paragraph)
            if level in {1, 2, 3, 4}:
                self._apply_heading_format(paragraph, level)
                continue

            if (
                abstract_index is not None
                and first_body_heading_index is not None
                and abstract_index < idx < first_body_heading_index
            ):
                if not self._is_keywords_line(text):
                    self._apply_body_font_layout(
                        paragraph,
                        font_size_pt=float(getattr(self.profile, "abstract_body_font_size_pt", 14.0) or 14.0),
                        first_line_indent_cm=float(getattr(self.profile, "abstract_body_first_line_indent_cm", 0.74) or 0.74),
                        line_spacing=float(getattr(self.profile, "abstract_body_line_spacing", 1.5) or 1.5),
                        line_spacing_mode=str(getattr(self.profile, "abstract_body_line_spacing_mode", "multiple") or "multiple"),
                        line_spacing_exact_pt=float(getattr(self.profile, "abstract_body_line_spacing_exact_pt", 20.0) or 20.0),
                    )
                continue

            if reference_heading_index is not None and idx > reference_heading_index and re.match(r"^\[\d+\]", text):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                paragraph.paragraph_format.first_line_indent = Cm(0)
                paragraph.paragraph_format.left_indent = Cm(0)
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                self._apply_line_spacing(
                    paragraph,
                    mode=str(getattr(self.profile, "references_line_spacing_mode", "multiple") or "multiple"),
                    multiple=float(getattr(self.profile, "references_line_spacing", 1.5) or 1.5),
                    exact_pt=float(getattr(self.profile, "references_line_spacing_exact_pt", 20.0) or 20.0),
                )
                self._apply_paragraph_run_fonts(
                    paragraph,
                    font_name="Times New Roman",
                    east_asia_font="宋体",
                    size_pt=float(getattr(self.profile, "references_body_font_size_pt", 12.0) or 12.0),
                )
                continue

            if first_body_heading_index is not None and idx > first_body_heading_index:
                if self._is_table_or_figure_title(text) or self._is_source_note_line(text):
                    continue
                self._apply_body_font_layout(
                    paragraph,
                    font_size_pt=12.0,
                    first_line_indent_cm=float(getattr(self.profile, "body_first_line_indent_cm", 0.74) or 0.74),
                    line_spacing=float(getattr(self.profile, "body_line_spacing", 1.5) or 1.5),
                    line_spacing_mode=str(getattr(self.profile, "body_line_spacing_mode", "multiple") or "multiple"),
                    line_spacing_exact_pt=float(getattr(self.profile, "body_line_spacing_exact_pt", 20.0) or 20.0),
                )

    def _normalize_body_layout(self, section: Optional[Dict[str, Any]] = None) -> None:
        target_indent_cm = float(getattr(self.profile, "body_first_line_indent_cm", 0.74) or 0.74)
        target_line_spacing = float(getattr(self.profile, "body_line_spacing", 1.5) or 1.5)
        target_space_before = Pt(float(getattr(self.profile, "body_space_before_pt", 0.0) or 0.0))
        target_space_after = Pt(float(getattr(self.profile, "body_space_after_pt", 0.0) or 0.0))

        paragraphs = self._collect_body_paragraphs(section)
        for paragraph in paragraphs:
            paragraph.paragraph_format.first_line_indent = Cm(target_indent_cm)
            paragraph.paragraph_format.line_spacing = target_line_spacing
            paragraph.paragraph_format.space_before = target_space_before
            paragraph.paragraph_format.space_after = target_space_after
            if paragraph.alignment in (None, WD_ALIGN_PARAGRAPH.LEFT):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    def _normalize_body_citation_superscript(self, section: Optional[Dict[str, Any]] = None) -> None:
        for paragraph in self._collect_body_paragraphs(section):
            text = str(paragraph.text or "").strip()
            if not text or not re.search(r"\[\d+(?:-\d+)?\]", text):
                continue
            normalized_text = re.sub(r"([。；！？])\s*(\[\d+(?:-\d+)?\])", r"\2\1", text)
            # 同一句连续引用用中文顿号分隔，避免正文出现 [1][2] 的堆叠。
            normalized_text = re.sub(
                r"\[(\d+)\]\s*\[(\d+)\]",
                lambda match: f"[{match.group(1)}]、[{match.group(2)}]",
                normalized_text,
            )
            if normalized_text == text and self._paragraph_citation_runs_compliant(paragraph):
                continue
            original_style = paragraph.style
            self._clear_paragraph_content_keep_format(paragraph)
            if original_style is not None:
                paragraph.style = original_style
            self._write_inline_text(paragraph, normalized_text)

    def _paragraph_citation_runs_compliant(self, paragraph: Paragraph) -> bool:
        inspected = False
        for run in paragraph.runs:
            run_text = str(run.text or "")
            if not re.search(r"\[\d+(?:-\d+)?\]", run_text):
                continue
            inspected = True
            if run.font.superscript is not True:
                return False
        return inspected

    def _normalize_reference_section(self) -> None:
        paragraphs = self.doc.paragraphs
        reference_heading_index = self._find_reference_heading_index()
        if reference_heading_index is None:
            return

        target_line_spacing = float(getattr(self.profile, "body_line_spacing", 1.5) or 1.5)
        target_space_before = Pt(0)
        target_space_after = Pt(0)

        for idx in range(reference_heading_index + 1, len(paragraphs)):
            paragraph = paragraphs[idx]
            text = str(paragraph.text or "").strip()
            if not text:
                continue
            if self._looks_like_heading(text):
                break
            if not re.match(r"^\[\d+\]", text):
                continue
            paragraph.paragraph_format.first_line_indent = Cm(0)
            paragraph.paragraph_format.line_spacing = target_line_spacing
            paragraph.paragraph_format.space_before = target_space_before
            paragraph.paragraph_format.space_after = target_space_after
            paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    def _ensure_reference_heading_new_page(self) -> None:
        reference_heading_index = self._find_reference_heading_index()
        if reference_heading_index is None:
            return

        reference_heading = self.doc.paragraphs[reference_heading_index]
        reference_heading.paragraph_format.page_break_before = True

        # 清理参考文献标题前无意义的空段，避免人为多按回车造成的假空白页。
        for idx in range(reference_heading_index - 1, -1, -1):
            paragraph = self.doc.paragraphs[idx]
            if paragraph.text.strip():
                break
            if self._paragraph_has_page_break(paragraph):
                continue
            self._delete_paragraph(paragraph)

    def _normalize_heading_styles(self) -> None:
        for paragraph in self.doc.paragraphs:
            text = str(paragraph.text or "").strip()
            if not text:
                continue
            level = self._paragraph_heading_level(paragraph)
            if level is None:
                continue
            style = self._resolve_heading_style(level)
            if style is not None:
                paragraph.style = style

    def _collect_body_paragraphs(self, section: Optional[Dict[str, Any]] = None) -> List[Paragraph]:
        paragraphs = self.doc.paragraphs
        body_paragraphs: List[Paragraph] = []

        if section:
            heading_index = int(section.get("paragraph_index", 0) or 0)
            tail_index = self._find_section_tail_index(heading_index)
            for idx in range(heading_index + 1, tail_index + 1):
                paragraph = paragraphs[idx]
                if self._is_body_paragraph(paragraph):
                    body_paragraphs.append(paragraph)
            return body_paragraphs

        body_started = False
        for paragraph in paragraphs:
            text = str(paragraph.text or "").strip()
            if not text:
                continue
            if self._is_reference_heading(text):
                break
            if self._looks_like_heading(text):
                body_started = True
                continue
            if not body_started:
                continue
            if self._is_body_paragraph(paragraph):
                body_paragraphs.append(paragraph)
        return body_paragraphs

    def _is_body_paragraph(self, paragraph: Paragraph) -> bool:
        text = str(paragraph.text or "").strip()
        if not text:
            return False
        if self._looks_like_heading(text):
            return False
        if self._is_reference_heading(text):
            return False
        if re.match(r"^\[\d+\]", text):
            return False
        if text.startswith(("关键词", "关键字", "摘要", "目录", "注：", "说明：", "•", "-", "·")):
            return False
        return len(re.sub(r"\s+", "", text)) >= 12

    def _remove_redundant_empty_paragraphs(self) -> None:
        paragraphs = list(self.doc.paragraphs)
        previous_nonempty = False
        for paragraph in reversed(paragraphs):
            text = str(paragraph.text or "").strip()
            if text:
                previous_nonempty = True
                continue
            if not previous_nonempty:
                self._delete_paragraph(paragraph)
                continue
            if not self._paragraph_has_page_break(paragraph):
                self._delete_paragraph(paragraph)

    def _cleanup_front_matter_page_breaks(self) -> int:
        def _compact(text: str) -> str:
            return re.sub(r"\s+", "", str(text or "")).strip().upper()

        paragraphs = list(self.doc.paragraphs)
        abstract_index = next(
            (
                idx
                for idx, paragraph in enumerate(paragraphs)
                if _compact(paragraph.text) in {"摘要", "ABSTRACT"}
            ),
            None,
        )
        if abstract_index is None:
            return 0

        removed_count = 0
        for idx in range(abstract_index - 1, -1, -1):
            paragraph = paragraphs[idx]
            if str(paragraph.text or "").strip():
                break
            if paragraph._p.xpath("./w:pPr/w:sectPr"):
                break
            self._delete_paragraph(paragraph)
            removed_count += 1

        paragraphs = list(self.doc.paragraphs)
        adjusted_index = max(0, abstract_index - removed_count)
        if adjusted_index < len(paragraphs):
            paragraphs[adjusted_index].paragraph_format.page_break_before = True
        return removed_count

    def _find_reference_heading_index(self) -> Optional[int]:
        for idx, paragraph in enumerate(self.doc.paragraphs):
            if self._is_reference_heading(paragraph.text):
                return idx
        return None

    def _resolve_heading_style(self, level: int):
        candidates = [f"Heading {level}", f"heading {level}", f"标题 {level}"]
        for name in candidates:
            try:
                return self.doc.styles[name]
            except Exception:
                continue
        created_style = self._ensure_heading_style(level)
        if created_style is not None:
            return created_style
        return None

    def _ensure_heading_style(self, level: int):
        if level < 1 or level > 9:
            return None

        style_name = f"Heading {level}"
        try:
            return self.doc.styles[style_name]
        except Exception:
            pass

        try:
            style = self.doc.styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)
        except Exception:
            try:
                return self.doc.styles[style_name]
            except Exception:
                return None

        base_candidates = [f"Heading {level - 1}", "Normal"] if level > 1 else ["Normal"]
        for candidate in base_candidates:
            try:
                style.base_style = self.doc.styles[candidate]
                break
            except Exception:
                continue
        return style

    def _infer_heading_level(self, text: str) -> Optional[int]:
        normalized = str(text or "").strip()
        if not normalized:
            return None
        if re.match(r"^(第[一二三四五六七八九十百千万零〇0-9]+章|绪论|引言|前言|结论|结语|参考文献)$", normalized):
            return 1
        if re.match(r"^[一二三四五六七八九十]+、", normalized):
            return 1
        if re.match(r"^[（(]\d+[）)]", normalized):
            return 4
        if re.match(r"^[（(][一二三四五六七八九十百千万零〇]+[）)]", normalized):
            return 2
        if re.match(r"^\d+(?:\.\d+){0,3}[、.]", normalized):
            return 3
        if normalized.startswith(("## ", "### ", "#### ")):
            return min(normalized.count("#"), 4)
        return None

    def _paragraph_heading_level(self, paragraph: Paragraph) -> Optional[int]:
        style_name = str(getattr(paragraph.style, "name", "") or "").strip().lower()
        match = re.search(r"heading\s+(\d+)", style_name)
        if match:
            return int(match.group(1))
        return self._infer_heading_level(str(paragraph.text or "").strip())

    def _guess_student_name(self) -> str:
        parts = self.docx_path.stem.split("_")
        if len(parts) >= 2 and parts[1].strip():
            return parts[1].strip()
        return ""

    def _guess_thesis_title(self) -> str:
        stem = self.docx_path.stem
        cleanup_patterns = (
            r"_modified_v\d+$",
            r"_终稿(?:_\d{8})?(?:_v\d+)?$",
            r"_定稿(?:_\d{8})?(?:_v\d+)?$",
            r"_修订版(?:_\d+)?$",
            r"_修改版(?:_\d+)?$",
        )
        changed = True
        while changed:
            changed = False
            for pattern in cleanup_patterns:
                updated = re.sub(pattern, "", stem, flags=re.IGNORECASE)
                if updated != stem:
                    stem = updated
                    changed = True
        parts = stem.split("_")
        if len(parts) >= 4:
            title = "_".join(parts[3:]).strip()
            return re.sub(r"_+", "——", title)
        return ""

    def _should_enforce_style_lint(self, request: RevisionRequest) -> bool:
        revision_type = str(getattr(request, "revision_type", "") or "").strip().lower()
        if revision_type in {"content", "rewrite", "polish", "ai_rewrite"}:
            return True
        if revision_type in {"format", "layout", "structure_only"}:
            return False

        instructions = request.normalized_instructions()
        if not instructions:
            return True
        return any(self.plan_instruction(instruction).apply_content for instruction in instructions)

    def _finalize_style_lint_report(
        self,
        style_lint_report: Dict[str, object],
        request: RevisionRequest,
    ) -> Dict[str, object]:
        report = dict(style_lint_report or {})
        if self._should_enforce_style_lint(request):
            report.setdefault("gating_enabled", True)
            return report

        observed_passed = bool(report.get("passed", False))
        report["observed_passed"] = observed_passed
        report["gating_enabled"] = False
        report["passed"] = True
        report.setdefault("message", "当前为纯格式修订，style lint 结果保留但不纳入硬门禁。")
        return report

    def _apply_cover_metadata_to_document(self, cover_metadata: Dict[str, str]) -> None:
        if not cover_metadata:
            return
        if self._rebuild_guokai_cover_table(cover_metadata):
            return
        if self._apply_guokai_cover_table_metadata(cover_metadata):
            return
        if is_guet_building_environment_profile(self.profile):
            return
        self._apply_generic_cover_metadata(cover_metadata)

    def _cover_value(self, value: Optional[str], fallback: str = "") -> str:
        normalized = str(value or "").strip()
        if normalized:
            return normalized
        return fallback or "\u3000"

    def _replace_first_table(self, replacement_tbl) -> None:
        if self.doc.tables:
            current_tbl = self.doc.tables[0]._tbl
            current_tbl.addprevious(replacement_tbl)
            parent = current_tbl.getparent()
            if parent is not None:
                parent.remove(current_tbl)
            return

        body = self.doc._body._body
        anchor = next((child for child in body if child.tag != qn("w:sectPr")), None)
        if anchor is not None:
            anchor.addprevious(replacement_tbl)
        else:
            body.append(replacement_tbl)

    def _resolve_guokai_cover_nested_tables(self, table) -> tuple[Optional[Any], Optional[Any]]:
        if table is None or len(getattr(table, "rows", [])) < 5:
            return None, None

        def _find_nested_table(cells: List[Any]) -> Optional[Any]:
            for cell in cells:
                nested_tables = list(getattr(cell, "tables", []) or [])
                if nested_tables:
                    return nested_tables[0]
            return None

        title_table = _find_nested_table(list(table.rows[2].cells))
        info_table = _find_nested_table(list(table.rows[4].cells))
        return title_table, info_table

    def _prepare_single_cell_paragraph(self, cell) -> Paragraph:
        paragraphs = list(cell.paragraphs)
        if paragraphs:
            paragraph = paragraphs[0]
            for extra_paragraph in reversed(paragraphs[1:]):
                self._delete_paragraph(extra_paragraph)
        else:
            paragraph = cell.add_paragraph()
        self._clear_paragraph_content_keep_format(paragraph)
        return paragraph

    def _write_guokai_cover_cell_value(
        self,
        cell,
        value: str,
        *,
        size_pt: float,
        bold: Optional[bool] = None,
        alignment: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
    ) -> None:
        paragraph = self._prepare_single_cell_paragraph(cell)
        paragraph.alignment = alignment
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.left_indent = Cm(0)
        paragraph.paragraph_format.right_indent = Cm(0)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        run = paragraph.add_run(str(value or ""))
        self._set_run_font(
            run,
            font_name="Times New Roman",
            east_asia_font="宋体",
            size_pt=size_pt,
            bold=bold,
        )

    def _set_cover_title_text_node_style(self, text_node) -> None:
        """为参考封面表格中的题目节点显式写入宋体小四，避免继承错误字号。"""
        run_node = text_node.getparent()
        if run_node is None:
            return
        run_properties = run_node.find(qn("w:rPr"))
        if run_properties is None:
            run_properties = OxmlElement("w:rPr")
            run_node.insert(0, run_properties)
        for tag_name in ("w:rFonts", "w:sz", "w:szCs", "w:b"):
            existing = run_properties.find(qn(tag_name))
            if existing is not None:
                run_properties.remove(existing)
        fonts = OxmlElement("w:rFonts")
        fonts.set(qn("w:ascii"), "Times New Roman")
        fonts.set(qn("w:hAnsi"), "Times New Roman")
        fonts.set(qn("w:eastAsia"), "宋体")
        size = OxmlElement("w:sz")
        size.set(qn("w:val"), "24")
        size_cs = OxmlElement("w:szCs")
        size_cs.set(qn("w:val"), "24")
        # 题目字段固定为宋体小四、常规字重，与正式封面模板保持一致。
        run_properties.extend([fonts, size, size_cs])

    def _fill_guokai_official_cover_table(self, table, cover_metadata: Dict[str, str]) -> bool:
        title_table, info_table = self._resolve_guokai_cover_nested_tables(table)
        if title_table is None or info_table is None:
            return False
        if len(title_table.rows) < 1 or len(title_table.rows[0].cells) < 2:
            return False
        if len(info_table.rows) < 4 or any(len(row.cells) < 4 for row in info_table.rows[:4]):
            return False
        # 标签不能继承正文首行缩进，否则窄单元格会把汉字挤成多行。
        label_cells = [title_table.rows[0].cells[0]] + [
            row.cells[column] for row in info_table.rows[:4] for column in (0, 2)
        ]
        for cell in label_cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.first_line_indent = Cm(0)
                paragraph.paragraph_format.left_indent = Cm(0)
                paragraph.paragraph_format.right_indent = Cm(0)
                paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT

        education_value = self._cover_value(
            cover_metadata.get("education_level") or cover_metadata.get("degree_type"),
            fallback="本科",
        )
        branch_value = self._cover_value(
            cover_metadata.get("college")
            or cover_metadata.get("branch_school")
            or getattr(self.profile, "thesis_college_default", ""),
            fallback="广西开放大学",
        )
        college_value = self._cover_value(
            cover_metadata.get("branch_school") or cover_metadata.get("college")
        )

        self._write_guokai_cover_cell_value(
            title_table.rows[0].cells[1],
            self._cover_value(cover_metadata.get("thesis_title")),
            size_pt=12.0,
            bold=False,
        )
        info_mapping = (
            (info_table.rows[0].cells[1], self._cover_value(cover_metadata.get("student_name"))),
            (info_table.rows[0].cells[3], education_value),
            (info_table.rows[1].cells[1], self._cover_value(cover_metadata.get("student_id"))),
            (info_table.rows[1].cells[3], branch_value),
            (info_table.rows[2].cells[1], self._cover_value(cover_metadata.get("major"))),
            (info_table.rows[2].cells[3], college_value),
            (info_table.rows[3].cells[1], self._cover_value(cover_metadata.get("advisor"))),
            (info_table.rows[3].cells[3], self._cover_value(cover_metadata.get("learning_center"))),
        )
        for cell, value in info_mapping:
            self._write_guokai_cover_cell_value(cell, value, size_pt=12.0)
        return True

    def _ensure_body_section_boundary(self) -> None:
        """摘要与正文分节，避免正文第一页沿用摘要页码。"""
        paragraphs = list(self.doc.paragraphs)
        abstract = next((i for i, p in enumerate(paragraphs) if self._is_abstract_title(p.text)), None)
        if abstract is None:
            return
        body_index = next((i for i in range(abstract + 1, len(paragraphs))
                           if self._paragraph_heading_level(paragraphs[i]) == 1
                           and not self._is_reference_heading(paragraphs[i].text)), None)
        if body_index is None:
            return
        if any(p._p.xpath('./w:pPr/w:sectPr') for p in paragraphs[abstract:body_index]):
            return
        boundary = OxmlElement('w:p')
        properties = OxmlElement('w:pPr')
        section = deepcopy(self.doc.sections[-1]._sectPr)
        section_type = section.find(qn('w:type'))
        if section_type is None:
            section_type = OxmlElement('w:type')
            section.append(section_type)
        section_type.set(qn('w:val'), 'nextPage')
        number = section.find(qn('w:pgNumType'))
        if number is None:
            number = OxmlElement('w:pgNumType')
            section.append(number)
        number.set(qn('w:fmt'), 'upperRoman')
        number.attrib.pop(qn('w:start'), None)
        properties.append(section)
        boundary.append(properties)
        paragraphs[body_index]._p.addprevious(boundary)
        paragraphs[body_index].paragraph_format.page_break_before = False

    def _apply_guokai_official_section_layout(self) -> None:
        if not is_guokai_profile(self.profile):
            return
        if not self.doc.sections:
            return

        template_doc = Document(str(get_guokai_official_template_path()))
        if not template_doc.sections:
            return

        template_front_section = template_doc.sections[0]
        template_body_section = template_doc.sections[-1]
        total_sections = len(self.doc.sections)

        for index, section in enumerate(self.doc.sections):
            use_body_layout = total_sections > 1 and index == total_sections - 1
            template_section = template_body_section if use_body_layout else template_front_section
            section.page_width = template_section.page_width
            section.page_height = template_section.page_height
            section.orientation = template_section.orientation
            section.left_margin = template_section.left_margin
            section.right_margin = template_section.right_margin
            section.top_margin = template_section.top_margin
            section.bottom_margin = template_section.bottom_margin
            section.header_distance = template_section.header_distance
            section.footer_distance = template_section.footer_distance
            section.gutter = template_section.gutter
            section.start_type = template_section.start_type
            section.different_first_page_header_footer = template_section.different_first_page_header_footer

    def _collect_guokai_heading_sequence(self) -> List[Dict[str, Any]]:
        if not is_guokai_profile(self.profile):
            return []
        paragraphs = list(self.doc.paragraphs)
        if not paragraphs:
            return []

        abstract_index = next(
            (idx for idx, paragraph in enumerate(paragraphs) if self._is_abstract_title(paragraph.text)),
            None,
        )
        start_index = (abstract_index + 1) if abstract_index is not None else 0
        heading_sequence: List[Dict[str, Any]] = []
        for paragraph in paragraphs[start_index:]:
            text = str(paragraph.text or "").strip()
            if not text:
                continue
            level = self._paragraph_heading_level(paragraph)
            if level is None and self._is_reference_heading(text):
                level = 1
            if level is None:
                continue
            heading_sequence.append({"text": text, "level": int(level)})
        return heading_sequence

    def _reapply_guokai_heading_sequence(self, heading_sequence: List[Dict[str, Any]]) -> None:
        if not is_guokai_profile(self.profile) or not heading_sequence:
            return
        paragraphs = list(self.doc.paragraphs)
        if not paragraphs:
            return

        abstract_index = next(
            (idx for idx, paragraph in enumerate(paragraphs) if self._is_abstract_title(paragraph.text)),
            None,
        )
        search_index = (abstract_index + 1) if abstract_index is not None else 0
        for item in heading_sequence:
            target_text = str(item.get("text", "") or "").strip()
            level = int(item.get("level", 0) or 0)
            if not target_text or level <= 0:
                continue
            style = self._resolve_heading_style(level)
            if style is None:
                continue
            for index in range(search_index, len(paragraphs)):
                paragraph = paragraphs[index]
                if str(paragraph.text or "").strip() != target_text:
                    continue
                paragraph.style = style
                search_index = index + 1
                break

    def _sync_guokai_official_package_settings(self, target_path: Path) -> None:
        if not is_guokai_profile(self.profile):
            return
        path = Path(target_path).expanduser().resolve()
        if not path.exists():
            return

        template_path = Path(get_guokai_official_template_path()).expanduser().resolve()
        with ZipFile(template_path, "r") as template_zip:
            template_payloads: Dict[str, bytes] = {}
            for filename in (
                "word/settings.xml",
                "word/fontTable.xml",
                "word/theme/theme1.xml",
                "word/webSettings.xml",
            ):
                if filename in template_zip.namelist():
                    template_payloads[filename] = template_zip.read(filename)

        temp_path = path.with_name(f"{path.stem}.__settings_sync__.docx")
        with ZipFile(path, "r") as source_zip, ZipFile(temp_path, "w", ZIP_DEFLATED) as target_zip:
            if (
                "word/styles.xml" in template_payloads
                and "word/document.xml" in source_zip.namelist()
                and "word/styles.xml" in source_zip.namelist()
            ):
                try:
                    template_payloads["word/styles.xml"] = self._merge_missing_used_paragraph_styles(
                        source_document_xml=source_zip.read("word/document.xml"),
                        source_styles_xml=source_zip.read("word/styles.xml"),
                        template_styles_xml=template_payloads["word/styles.xml"],
                    )
                except Exception:
                    pass
            for item in source_zip.infolist():
                payload = template_payloads.get(item.filename, source_zip.read(item.filename))
                target_zip.writestr(item, payload)
            existing_names = {item.filename for item in source_zip.infolist()}
            for filename, payload in template_payloads.items():
                if filename not in existing_names:
                    target_zip.writestr(filename, payload)
        os.replace(temp_path, path)

    def _merge_missing_used_paragraph_styles(
        self,
        *,
        source_document_xml: bytes,
        source_styles_xml: bytes,
        template_styles_xml: bytes,
    ) -> bytes:
        namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        document_root = etree.fromstring(source_document_xml)
        source_styles_root = etree.fromstring(source_styles_xml)
        template_styles_root = etree.fromstring(template_styles_xml)

        used_style_ids = {
            str(node.get(f"{{{namespace['w']}}}val", "") or "").strip()
            for node in document_root.xpath("//w:pPr/w:pStyle", namespaces=namespace)
            if str(node.get(f"{{{namespace['w']}}}val", "") or "").strip()
        }
        if not used_style_ids:
            return template_styles_xml

        template_style_ids = {
            str(node.get(f"{{{namespace['w']}}}styleId", "") or "").strip()
            for node in template_styles_root.xpath("//w:style[@w:type='paragraph']", namespaces=namespace)
            if str(node.get(f"{{{namespace['w']}}}styleId", "") or "").strip()
        }
        if used_style_ids.issubset(template_style_ids):
            return template_styles_xml

        source_style_map = {
            str(node.get(f"{{{namespace['w']}}}styleId", "") or "").strip(): node
            for node in source_styles_root.xpath("//w:style[@w:type='paragraph']", namespaces=namespace)
            if str(node.get(f"{{{namespace['w']}}}styleId", "") or "").strip()
        }

        appended = False
        for style_id in sorted(used_style_ids):
            if not style_id or style_id in template_style_ids:
                continue
            style_node = source_style_map.get(style_id)
            if style_node is None:
                continue
            template_styles_root.append(deepcopy(style_node))
            template_style_ids.add(style_id)
            appended = True

        if not appended:
            return template_styles_xml
        return etree.tostring(template_styles_root, xml_declaration=True, encoding="UTF-8", standalone="yes")

    def _rebuild_guokai_cover_table(self, cover_metadata: Dict[str, str]) -> bool:
        if not is_guokai_profile(self.profile):
            return False

        template_path = get_guokai_official_template_path()
        template_doc = Document(str(template_path))
        if not template_doc.tables:
            return False

        replacement_tbl = deepcopy(template_doc.tables[0]._tbl)
        self._replace_first_table(replacement_tbl)
        if not self._apply_guokai_cover_table_metadata(cover_metadata):
            return False

        self._cleanup_front_cover_text_before_front_matter()
        return True

    def _apply_guokai_cover_table_metadata(self, cover_metadata: Dict[str, str]) -> bool:
        if not self.doc.tables:
            return False

        table = self.doc.tables[0]
        if self._fill_guokai_official_cover_table(table, cover_metadata):
            return True
        text_nodes = list(table._tbl.xpath(".//w:t"))
        if len(text_nodes) < 26:
            return False

        replacements = {
            4: self._cover_value(cover_metadata.get("thesis_title")),
            10: self._cover_value(cover_metadata.get("student_name")),
            12: self._cover_value(
                cover_metadata.get("education_level") or cover_metadata.get("degree_type"),
                fallback="本科",
            ),
            14: self._cover_value(cover_metadata.get("student_id")),
            16: self._cover_value(
                cover_metadata.get("branch_school") or getattr(self.profile, "thesis_college_default", ""),
                fallback="广西开放大学",
            ),
            18: self._cover_value(cover_metadata.get("major")),
            21: self._cover_value(cover_metadata.get("college") or cover_metadata.get("branch_school")),
            23: self._cover_value(cover_metadata.get("advisor")),
            25: self._cover_value(cover_metadata.get("learning_center")),
        }

        for index, value in replacements.items():
            text_nodes[index].text = value
            if index == 4:
                self._set_cover_title_text_node_style(text_nodes[index])
        return True

    def _cleanup_front_cover_text_before_front_matter(self) -> None:
        front_anchor_index = next(
            (
                index
                for index, paragraph in enumerate(self.doc.paragraphs)
                if self._is_toc_title(paragraph.text)
                or self._is_abstract_title(paragraph.text)
                or self._paragraph_heading_level(paragraph) is not None
            ),
            None,
        )
        if front_anchor_index is None:
            return
        for paragraph in reversed(self.doc.paragraphs[:front_anchor_index]):
            if str(paragraph.text or "").strip():
                self._delete_paragraph(paragraph)

    def _apply_generic_cover_metadata(self, cover_metadata: Dict[str, str]) -> None:
        searchable = "\n".join(str(paragraph.text or "").strip() for paragraph in self.doc.paragraphs)
        missing_lines: List[str] = []
        label_map = {
            "student_name": "姓名",
            "student_id": "学号",
            "major": "专业",
            "advisor": "指导老师",
            "college": "分部/学院（分校）",
            "branch_school": "分校",
            "learning_center": "学习中心",
            "thesis_title": "题目",
        }
        for key, label in label_map.items():
            value = str(cover_metadata.get(key, "") or "").strip()
            if not value or value in searchable:
                continue
            missing_lines.append(f"{label}：{value}")

        if not missing_lines:
            return

        headings = self._collect_heading_candidates()
        anchor_index = headings[0][0] - 1 if headings else len(self.doc.paragraphs) - 1
        if anchor_index < 0:
            anchor_index = 0
        anchor_paragraph = self.doc.paragraphs[anchor_index]
        for line in missing_lines:
            anchor_paragraph = self._insert_paragraph_after(anchor_paragraph, line)

    def _build_cover_metadata(self, request: RevisionRequest) -> Dict[str, str]:
        """构建修改链的封面元数据。"""
        fallback_metadata = {
            "student_name": self._guess_student_name(),
            "thesis_title": self._guess_thesis_title(),
        }
        merged_metadata = dict(request.metadata or {})
        for key, value in fallback_metadata.items():
            if value and not str(merged_metadata.get(key, "") or "").strip():
                merged_metadata[key] = value
        return build_cover_metadata_payload(profile=self.profile, metadata=merged_metadata)

    def _build_semantic_model_for_target(
        self,
        target_path: Path,
        *,
        request: RevisionRequest,
        cover_metadata: Dict[str, str],
        style_lint_report: Dict[str, object],
    ):
        """从修订后的 Word 构建统一语义模型。"""
        parsed = quick_parse_docx(target_path)
        paragraphs = [str(item or "").strip() for item in (parsed.paragraphs or [])]

        def _compact(text: str) -> str:
            return re.sub(r"\s+", "", str(text or "")).strip().upper()

        chapter_headings = [
            (int(getattr(heading, "index", 0) or 0), str(heading.text or "").strip())
            for heading in parsed.headings
            if int(getattr(heading, "level", 0) or 0) == 1
            and _compact(str(heading.text or "").strip()) not in {"目录", "摘要", "参考文献", "REFERENCES", "REFERENCE"}
        ]
        reference_start = next(
            (
                idx
                for idx, text in enumerate(paragraphs)
                if _compact(text) in {"参考文献", "REFERENCES", "REFERENCE"}
            ),
            len(paragraphs),
        )
        abstract_start = next(
            (
                idx
                for idx, text in enumerate(paragraphs)
                if _compact(text) in {"摘要", "摘 要"}
            ),
            None,
        )
        first_heading_index = chapter_headings[0][0] if chapter_headings else len(paragraphs)
        abstract_blocks: List[str] = []
        keywords: List[str] = []
        if abstract_start is not None:
            for text in paragraphs[abstract_start + 1:first_heading_index]:
                if not text:
                    continue
                if text.startswith(("关键词", "关键字")):
                    keywords = [item.strip() for item in re.split(r"[；;、,，]", text.split("：", 1)[-1]) if item.strip()]
                    continue
                abstract_blocks.append(text)

        sections: List[Dict[str, Any]] = []
        for idx, (start_index, title) in enumerate(chapter_headings):
            end_index = chapter_headings[idx + 1][0] if idx + 1 < len(chapter_headings) else reference_start
            content_lines = [text for text in paragraphs[start_index + 1:end_index] if text]
            sections.append(
                {
                    "title": title,
                    "level": 1,
                    "content": "\n\n".join(content_lines).strip(),
                }
            )

        references = [
            text
            for text in paragraphs[reference_start + 1:]
            if re.match(r"^\[\d+\]", text)
        ]

        return build_semantic_model(
            mode="revision",
            school_profile=self.profile.name,
            cover_metadata=cover_metadata,
            source_docx=str(target_path),
            abstract_text="\n\n".join(abstract_blocks).strip(),
            keywords=keywords,
            sections=sections,
            references=references,
            revision_marks=self._applied_steps,
            validation_context={
                "chapter_titles": [item["title"] for item in sections],
                "style_lint_report": style_lint_report,
                "instruction_count": len(request.normalized_instructions()),
            },
        )

    def _collect_primary_headings(self, target_path: Path) -> List[str]:
        parsed = quick_parse_docx(target_path)
        ignored = {"目录", "目 录", "摘要", "摘 要", "参考文献"}
        titles: List[str] = []
        for heading in parsed.headings:
            text = str(heading.text or "").strip()
            if heading.level != 1 or not text or text in ignored:
                continue
            titles.append(text)
        return titles

    def _build_style_lint_report(self, target_path: Path) -> Dict[str, object]:
        parsed = quick_parse_docx(target_path)
        paragraphs = [str(item or "").strip() for item in (parsed.paragraphs or [])]
        if not paragraphs:
            return {"passed": True, "issue_count": 0, "issues": [], "paragraph_count": 0}

        def _compact(text: str) -> str:
            return re.sub(r"\s+", "", str(text or "")).strip().upper()

        reference_start = next(
            (
                idx
                for idx, text in enumerate(paragraphs)
                if _compact(text) in {"参考文献", "REFERENCES", "REFERENCE"}
            ),
            len(paragraphs),
        )
        abstract_index = next(
            (
                idx
                for idx, text in enumerate(paragraphs)
                if _compact(text) in {"摘要", "ABSTRACT"}
            ),
            -1,
        )
        keywords_index = next(
            (
                idx
                for idx, text in enumerate(paragraphs)
                if _compact(text).startswith("关键词") or _compact(text).startswith("KEYWORDS")
            ),
            -1,
        )
        front_matter_boundary = max(abstract_index, keywords_index)
        chapter_headings = [
            (int(getattr(heading, "index", 0) or 0), str(heading.text or "").strip())
            for heading in parsed.headings
            if heading.level == 1
            and _compact(str(heading.text or "").strip()) not in {"目录", "摘要", "参考文献", "REFERENCES", "REFERENCE"}
        ]
        if front_matter_boundary >= 0:
            chapter_headings = [
                (start_index, title)
                for start_index, title in chapter_headings
                if start_index > front_matter_boundary
            ]
        if not chapter_headings:
            return {"passed": True, "issue_count": 0, "issues": [], "paragraph_count": 0}

        chapter_reports: Dict[str, Dict[str, object]] = {}
        merged_issues: List[Dict[str, object]] = []
        for idx, (start_index, title) in enumerate(chapter_headings):
            end_index = chapter_headings[idx + 1][0] if idx + 1 < len(chapter_headings) else reference_start
            chapter_lines = [text for text in paragraphs[start_index:end_index] if text]
            chapter_text = "\n\n".join(chapter_lines).strip()
            if not chapter_text:
                continue
            chapter_report = lint_thesis_style(
                chapter_text, protected_phrases=[self._guess_thesis_title()]
            ).to_dict()
            chapter_reports[title] = chapter_report
            for issue in chapter_report.get("issues", []) or []:
                merged_issue = dict(issue)
                merged_issue.setdefault("chapter", title)
                merged_issues.append(merged_issue)

        if not chapter_reports:
            return {"passed": True, "issue_count": 0, "issues": [], "paragraph_count": 0}
        return {
            "passed": all(bool(report.get("passed", False)) for report in chapter_reports.values()),
            "issue_count": len(merged_issues),
            "issues": merged_issues,
            "chapter_count": len(chapter_reports),
            "chapters": chapter_reports,
            "source": "word_modifier",
        }

    def _write_verification_report(self, target_path: Path) -> None:
        try:
            report = build_document_verification_report(
                target_path,
                student_name=self._guess_student_name(),
                thesis_title=self._guess_thesis_title(),
                chapter_titles=self._collect_primary_headings(target_path),
                include_summary_consistency=False,
                school_profile=self.profile,
                style_lint_report=self._build_style_lint_report(target_path),
                layout_template_info=self._current_layout_template_info(),
            )
            write_document_verification_report(report, verification_report_path_for_output(target_path))
        except Exception:
            # 修改链路的主目标是产出修订版 Word，验收报告失败不应阻断保存。
            return

    def _looks_like_heading(self, text: str) -> bool:
        normalized = str(text or "").strip()
        if not normalized:
            return False
        return bool(
            re.match(
                r"^(第[一二三四五六七八九十百千万零〇0-9]+章|[一二三四五六七八九十]+、|[（(][一二三四五六七八九十0-9]+[)）]|\d+(?:\.\d+){0,3}[、.]|绪论|引言|前言|结论|结语|参考文献)",
                normalized,
            )
        )

    def _is_reference_heading(self, text: str) -> bool:
        return re.sub(r"\s+", "", str(text or "")).upper() in {"参考文献", "REFERENCES", "REFERENCE"}

    def _paragraph_has_page_break(self, paragraph: Paragraph) -> bool:
        xml_text = str(getattr(paragraph, "_p").xml or "")
        return 'w:type="page"' in xml_text or "<w:br/>" in xml_text

    def _delete_paragraph(self, paragraph: Paragraph) -> None:
        element = paragraph._element
        parent = element.getparent()
        if parent is not None:
            parent.remove(element)

    def _insert_paragraph_after(self, paragraph: Paragraph, text: str, style=None) -> Paragraph:
        new_p = OxmlElement("w:p")
        paragraph._p.addnext(new_p)
        new_paragraph = Paragraph(new_p, paragraph._parent)
        if style is not None:
            new_paragraph.style = style
        self._write_inline_text(new_paragraph, text)
        return new_paragraph

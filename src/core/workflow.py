# -*- coding: utf-8 -*-
"""
主工作流模块
整合所有模块，提供完整的论文生成工作流
适配国家开放大学本科毕业论文格式
"""

import difflib
import json
import logging
import re
from pathlib import Path
from typing import Optional, List, Dict, Any, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.panel import Panel

from config.major_profiles import get_major_profile

from .config import get_config
from .legacy_text_generator import ClaudeClient, ThesisGenerator
from .chart_processor import ChartProcessor
from .docx_builder import DocxBuilder
from .content_filter import ContentFilter
from .hybrid_data_fetcher import get_hybrid_data
from .cs_thesis_template import ComputerScienceTemplate, CSThesisConfig
from .document_verifier import (
    build_document_verification_report,
    write_document_verification_report,
)
from .deliverable_finalizer import finalize_deliverable_docx
from .citation_alignment import build_citation_alignment_report
from .document_pipeline import (
    build_cover_metadata_payload,
    build_document_request,
    build_run_summary_payload,
    build_semantic_model_from_thesis_config,
    build_standard_artifact_paths,
    write_standard_artifacts,
)
from .output_organization import verification_report_path_for_output
from .format_profiles import resolve_school_format_profile
from .output_coordinator import DocumentOutputCoordinator
from .project_paths import get_project_paths
from .reference_compiler import (
    build_reference_pool,
    compile_citations_in_text,
    compile_reference_list,
)
from .render_validator import render_validation_to_payload, validate_blank_numbered_pages
from .style_lint import (
    build_style_anchor_from_paths,
    lint_thesis_style,
    rewrite_thesis_style,
)
from .template_renderer import render_thesis_with_template
from .trellis_runtime import (
    build_truth_sources_payload,
    finalize_trellis_task,
    prepare_trellis_task_context,
)
from .guokai_template_policy import ensure_guokai_official_template_baseline, get_guokai_writing_spec_path
from .word_modifier import WordModifier

# 在 Streamlit 环境下禁用 rich 的终端输出，避免 Windows 编码问题
import sys
import io

# 检测是否在 Streamlit 环境中运行
_in_streamlit = 'streamlit' in sys.modules

if _in_streamlit:
    # Streamlit 环境：使用静默的 Console（输出到 StringIO）
    console = Console(file=io.StringIO(), force_terminal=False)
else:
    # 正常终端环境
    console = Console()

logger = logging.getLogger(__name__)


@dataclass
class ChapterConfig:
    """章节配置"""
    title: str  # 章节标题（不含编号，如"绪论"而非"一、绪论"）
    requirements: str = ""  # 章节要求
    word_count: int = 1500  # 目标字数
    subsections: List[dict] = field(default_factory=list)  # 子章节


@dataclass
class ThesisConfig:
    """论文配置"""

    # 基本信息
    title: str
    topic: str
    major: str

    # 作者信息
    author: str = ""
    student_id: str = ""
    supervisor: str = ""
    advisor_title: str = ""
    college: str = ""

    # 论文要求
    word_count: int = 10000
    requirements: str = ""

    # 章节配置
    chapters: List[dict] = field(default_factory=list)

    # 生成的内容
    outline: str = ""
    abstract_cn: str = ""
    abstract_en: str = ""
    keywords_cn: List[str] = field(default_factory=list)
    keywords_en: List[str] = field(default_factory=list)
    sections: dict = field(default_factory=dict)  # {章节标题: 内容}
    references: List[str] = field(default_factory=list)
    reference_details: List[dict] = field(default_factory=list)  # 【新增】带摘要的文献详情
    reference_pool: List[dict] = field(default_factory=list)
    used_citation_ids: List[str] = field(default_factory=list)
    reference_pool_summary: Dict[str, Any] = field(default_factory=dict)
    style_anchor: Dict[str, Any] = field(default_factory=dict)
    style_lint_report: Dict[str, Any] = field(default_factory=dict)
    run_summary: Dict[str, Any] = field(default_factory=dict)
    docx_verification: Dict[str, Any] = field(default_factory=dict)
    render_validation: Dict[str, Any] = field(default_factory=dict)
    layout_template_info: Dict[str, Any] = field(default_factory=dict)
    acknowledgement: str = ""
    appendices: List[Dict[str, str]] = field(default_factory=list)
    user_content_text: str = ""
    user_content_sections: Dict[str, Any] = field(default_factory=dict)
    reference_source_note: str = ""
    generation_mode: str = "auto"
    use_topic_lit_finder: bool = False
    school_profile: str = "guokai_default"
    extra_document_note: str = ""
    trellis_task_id: str = ""
    trellis_memory_bucket: str = ""
    trellis_preloaded_rule_refs: List[str] = field(default_factory=list)
    trellis_guidance: Dict[str, Any] = field(default_factory=dict)
    trellis_truth_sources: Dict[str, Any] = field(default_factory=dict)
    software_project_evidence: Dict[str, Any] = field(default_factory=dict)

    # 【新增】开题报告上下文（用于从开题报告生成论文时传递学术内容）
    proposal_context: str = ""  # 开题报告的研究背景/目的/方法等完整上下文


    chapter_summaries: Dict[str, str] = field(default_factory=dict)


class ThesisWorkflow:
    """论文生成工作流。"""

    def __init__(self, use_cli: bool = True, api_key: str = None,
                 base_url: str = None, model: str = None,
                 init_generator: bool = True):
        """
        初始化工作流

        Args:
            use_cli: 是否使用CLI模式（默认True，使用Claude Code登录态）
            api_key: 已弃用，不再使用
            base_url: 已弃用，不再使用
            model: 模型名称（可选）

        注意：现在强制使用 Claude Code CLI 登录态，无需 API Key
        """
        self.config = get_config()
        self.project_paths = get_project_paths()
        self.output_coordinator = DocumentOutputCoordinator(self.project_paths)
        self.client = None
        self.generator = None

        if init_generator:
            self.client = ClaudeClient(use_cli=True, model=model)  # 强制使用 CLI
            self.generator = ThesisGenerator(self.client)

    def _ensure_generator(self, model: str = None) -> None:
        """按需初始化默认生成器，避免 helper-only 场景强制拉起 Claude。"""
        if self.generator is None:
            self.client = ClaudeClient(use_cli=True, model=model)
            self.generator = ThesisGenerator(self.client)

    def generate_topics(self, major: str, direction: str = "", count: int = 5,
                         exclude_topics: List[str] = None) -> List[str]:
        """
        根据专业和研究方向生成与广西相关的论文主题

        Args:
            major: 专业名称
            direction: 研究方向
            count: 生成主题数量
            exclude_topics: 需要排除的历史题目列表

        Returns:
            主题列表
        """
        self._ensure_generator()
        console.print(f"[blue]正在为 {major} 专业（方向：{direction}）生成广西特色论文选题...[/blue]")
        topics = self.generator.generate_topics(major, direction, count,
                                                 exclude_topics=exclude_topics)
        console.print(f"[green][OK][/green] 生成了 {len(topics)} 个广西特色选题")
        return topics

    def generate_thesis(self, thesis_config: ThesisConfig, progress_callback=None) -> Path:
        """生成完整论文，并串联文献池、风格 lint、模板渲染与验收。"""
        self._ensure_generator()
        profile = resolve_school_format_profile(thesis_config.school_profile)
        initial_cover_metadata = build_cover_metadata_payload(
            profile=profile,
            thesis_config=thesis_config,
        )
        proposal_docx_path = self._extract_proposal_docx_path(thesis_config)
        trellis_context = prepare_trellis_task_context(
            mode="thesis",
            school_profile=profile,
            metadata=initial_cover_metadata,
            proposal_docx_path=proposal_docx_path,
            task_id=thesis_config.trellis_task_id,
            truth_sources=build_truth_sources_payload(
                school_profile=profile,
                proposal_docx_path=proposal_docx_path,
                extra_sources={
                    "proposal_context_available": bool(str(thesis_config.proposal_context or "").strip()),
                    "generation_mode": str(thesis_config.generation_mode or "").strip(),
                },
            ),
            source_inputs={
                "use_topic_lit_finder": bool(thesis_config.use_topic_lit_finder),
                "reference_source_note": str(thesis_config.reference_source_note or "").strip(),
            },
            document_title=thesis_config.title or thesis_config.topic,
        )
        thesis_config.trellis_task_id = trellis_context.task_id
        thesis_config.trellis_memory_bucket = trellis_context.memory_bucket
        thesis_config.trellis_preloaded_rule_refs = list(trellis_context.preloaded_rule_refs or [])
        thesis_config.trellis_guidance = dict(trellis_context.guidance or {})
        thesis_config.trellis_truth_sources = dict(trellis_context.truth_sources or {})
        stage_summary: Dict[str, Dict[str, Any]] = {}

        def update_progress(progress: int, step: str):
            if progress_callback:
                progress_callback(progress, step)

        def mark_stage(stage: str, status: str, **payload: Any) -> None:
            stage_summary[stage] = {"status": status, **payload}

        console.print(Panel.fit(
            f"[bold blue]开始生成论文[/bold blue]\n"
            f"主题：{thesis_config.topic}\n"
            f"专业：{thesis_config.major}",
            title="论文工作流"
        ))

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            update_progress(5, "正在生成论文大纲...")
            task = progress.add_task("生成论文大纲...", total=None)
            thesis_config.outline = self.generator.generate_outline(
                thesis_config.topic,
                thesis_config.major,
                thesis_config.requirements,
            )
            progress.remove_task(task)
            mark_stage("outline", "success", outline_length=len(thesis_config.outline or ""))
            console.print("[green][OK][/green] 大纲生成完成")
            update_progress(10, "大纲生成完成")

            if not thesis_config.chapters:
                thesis_config.chapters = self._get_default_chapters(thesis_config.major)

            update_progress(15, "正在获取真实参考文献...")
            task = progress.add_task("获取真实参考文献...", total=None)
            try:
                if not thesis_config.reference_details:
                    from src.core.reference_manager import (
                        ReferenceManager,
                        ReferenceValidationError,
                    )
                    manager = ReferenceManager(headless=True)
                    thesis_config.reference_details = manager.fetch_chinese_papers(
                        thesis_config.topic,
                        limit=13,
                        mode="auto",
                        major=thesis_config.major,
                        generation_mode=getattr(thesis_config, "generation_mode", "auto"),
                        use_topic_lit_finder=bool(getattr(thesis_config, "use_topic_lit_finder", False)),
                    )
            except ReferenceValidationError as exc:
                progress.remove_task(task)
                mark_stage("references", "failed", reason=str(exc))
                raise RuntimeError(
                    exc.validation_result.get("recommendation", str(exc))
                ) from exc
            except Exception as exc:
                progress.remove_task(task)
                mark_stage("references", "failed", reason=str(exc))
                raise RuntimeError(f"参考文献抓取失败：{exc}") from exc

            reference_policy = dict(getattr(profile, "reference_policy", {}) or {})
            reference_pool_result = build_reference_pool(
                thesis_config.reference_details,
                recent_years_window=int(reference_policy.get("recent_years_window", getattr(profile, "references_recent_years_window", 5)) or 5),
                min_recent_ratio=float(reference_policy.get("min_recent_ratio", getattr(profile, "references_min_recent_ratio", 1.0)) or 1.0),
            )
            thesis_config.reference_pool = [item.to_dict() for item in reference_pool_result.pool]
            thesis_config.reference_pool_summary = reference_pool_result.to_dict()
            thesis_config.references = compile_reference_list(
                reference_pool_result.pool,
                [item.cite_id for item in reference_pool_result.pool],
            )
            if not reference_pool_result.passed:
                progress.remove_task(task)
                mark_stage(
                    "references",
                    "failed",
                    reason="recent_ratio_below_threshold",
                    reference_summary=reference_pool_result.to_dict(),
                )
                raise RuntimeError(
                    "参考文献近五年占比未达学校要求："
                    f"当前 {reference_pool_result.recent_ratio:.1%}，"
                    f"要求至少 {reference_pool_result.min_recent_ratio:.1%}。"
                )
            progress.remove_task(task)
            mark_stage(
                "references",
                "success",
                qualified_count=reference_pool_result.total_count,
                duplicate_count=reference_pool_result.duplicate_count,
                recent_ratio=round(reference_pool_result.recent_ratio, 4),
            )
            console.print(
                "[green][OK][/green] 参考文献获取完成"
                f"（去重后 {reference_pool_result.total_count} 条）"
            )
            update_progress(20, "参考文献获取完成")

            style_anchor = self._load_style_anchor(profile)
            thesis_config.style_anchor = style_anchor or {}

            total_chapters = len(thesis_config.chapters)
            all_style_reports: Dict[str, Any] = {}
            citation_order: List[str] = []
            used_citation_ids: List[str] = []
            previous_sections: List[Dict[str, str]] = []

            for idx, chapter in enumerate(thesis_config.chapters):
                chapter_title = chapter["title"]
                chapter_progress = 20 + int((idx / max(total_chapters, 1)) * 60)
                update_progress(chapter_progress, f"正在生成章节：{chapter_title}...")
                task = progress.add_task(f"生成章节：{chapter_title}...", total=None)

                context_package = self._build_context(
                    thesis_config,
                    chapter_title=chapter_title,
                )
                draft = self.generator.generate_section(
                    section_title=chapter_title,
                    topic=thesis_config.topic,
                    major=thesis_config.major,
                    outline=thesis_config.outline,
                    chapter_requirements=chapter.get("requirements", ""),
                    previous_sections=previous_sections,
                    references=thesis_config.references,
                    reference_details=thesis_config.reference_details,
                    proposal_context=thesis_config.proposal_context,
                    context_package=context_package,
                    reference_pool=reference_pool_result.pool,
                    style_anchor=style_anchor,
                    target_word_count=int(chapter.get("word_count", 1500) or 1500),
                )
                rewritten = rewrite_thesis_style(draft, style_anchor)
                lint_report = lint_thesis_style(rewritten, style_anchor)
                if not lint_report.passed:
                    polish_issues = [item.message for item in lint_report.issues]
                    polished = self.generator.polish_section(
                        chapter_title,
                        rewritten,
                        topic=thesis_config.topic,
                        major=thesis_config.major,
                        issues=polish_issues,
                        style_anchor=style_anchor,
                        reference_pool=reference_pool_result.pool,
                    )
                    rewritten = rewrite_thesis_style(polished, style_anchor)
                    lint_report = lint_thesis_style(rewritten, style_anchor)
                if not lint_report.passed:
                    progress.remove_task(task)
                    mark_stage(
                        "chapters",
                        "failed",
                        chapter_title=chapter_title,
                        style_lint=lint_report.to_dict(),
                    )
                    raise RuntimeError(
                        f"章节《{chapter_title}》未通过风格校验："
                        + "；".join(item.message for item in lint_report.issues[:3])
                    )

                compiled_content, citation_order = compile_citations_in_text(
                    rewritten,
                    reference_pool_result.pool,
                    citation_order=citation_order,
                )
                for cite_id in citation_order:
                    if cite_id not in used_citation_ids:
                        used_citation_ids.append(cite_id)

                thesis_config.sections[chapter_title] = compiled_content
                thesis_config.chapter_summaries[chapter_title] = (
                    self.generate_chapter_summary(chapter_title, compiled_content)
                )
                previous_sections.append(
                    {
                        "title": chapter_title,
                        "summary": thesis_config.chapter_summaries[chapter_title],
                    }
                )
                all_style_reports[chapter_title] = lint_report.to_dict()
                progress.remove_task(task)
                console.print(f"[green][OK][/green] {chapter_title} 生成完成")

            if reference_policy.get("require_cited_only", True) and not used_citation_ids:
                mark_stage("chapters", "failed", reason="no_citations_emitted")
                raise RuntimeError("正文未生成任何 cite_id 引文，已阻断参考文献编译。")

            thesis_config.used_citation_ids = list(used_citation_ids)
            thesis_config.references = compile_reference_list(
                reference_pool_result.pool,
                thesis_config.used_citation_ids,
            )
            thesis_config.style_lint_report = {
                "passed": True,
                "chapters": all_style_reports,
            }
            mark_stage(
                "chapters",
                "success",
                chapter_count=len(thesis_config.sections),
                cited_reference_count=len(thesis_config.used_citation_ids),
            )

            update_progress(85, "正在生成摘要...")
            task = progress.add_task("生成摘要...", total=None)
            thesis_summary = self._summarize_content(thesis_config.sections)
            thesis_config.abstract_cn = rewrite_thesis_style(
                self.generator.generate_abstract(
                    thesis_summary,
                    thesis_config.major,
                ),
                style_anchor,
            )
            thesis_config.keywords_cn = self.generator.generate_keywords(
                thesis_summary,
                5,
            )
            progress.remove_task(task)
            mark_stage("abstract", "success", keyword_count=len(thesis_config.keywords_cn))
            console.print("[green][OK][/green] 摘要生成完成")
            update_progress(90, "摘要生成完成")

            update_progress(92, "正在构建Word文档...")
            task = progress.add_task("构建Word文档...", total=None)
            self._validate_cover_metadata(thesis_config, profile)
            output_path = self._build_document(thesis_config)
            progress.remove_task(task)
            console.print(f"[green][OK][/green] 文档保存至：{output_path}")
            mark_stage("document", "success", thesis_path=str(output_path))
            update_progress(96, "正在执行文档验收...")

            cover_metadata = build_cover_metadata_payload(
                profile=profile,
                thesis_config=thesis_config,
            )
            cover_modifier = WordModifier(str(output_path), school_profile=profile)
            cover_modifier._apply_cover_metadata_to_document(cover_metadata)
            cover_modifier.doc.save(str(output_path))
            best_effort_update_word_fields(output_path)
            finalization_report = finalize_deliverable_docx(
                output_path,
                school_profile=profile,
                cover_metadata=cover_metadata,
                thesis_title=thesis_config.title,
                proposal_docx_path=proposal_docx_path,
            )
            mark_stage(
                "finalize_deliverable",
                "success" if finalization_report.get("toc_visible_check", {}).get("passed", False) else "failed",
                finalization_report=finalization_report,
            )

            render_validation_result = validate_blank_numbered_pages(output_path)
            render_validation = render_validation_to_payload(render_validation_result)
            verification_report = build_document_verification_report(
                output_path,
                student_name=thesis_config.author,
                thesis_title=thesis_config.title,
                chapter_titles=[chapter["title"] for chapter in thesis_config.chapters],
                qualified_reference_count=len(thesis_config.references),
                abstract_source="workflow",
                include_summary_consistency=False,
                school_profile=profile,
                cover_metadata=cover_metadata,
                style_lint_report=thesis_config.style_lint_report,
                enforce_reference_only_cited=bool(reference_policy.get("require_cited_only", True)),
                used_citation_ids=thesis_config.used_citation_ids,
                finalization_report=finalization_report,
                render_validation=render_validation,
                layout_template_info=thesis_config.layout_template_info,
            )
            thesis_config.docx_verification = verification_report
            thesis_config.render_validation = render_validation
            thesis_config.run_summary = self._build_generation_run_summary(
                thesis_config=thesis_config,
                output_path=output_path,
                stage_summary=stage_summary,
            )
            artifact_paths = self._write_generation_artifacts(
                thesis_config=thesis_config,
                output_path=output_path,
                stage_summary=stage_summary,
            )
            trellis_updates = finalize_trellis_task(
                context=trellis_context,
                artifact_paths=artifact_paths,
                verification_report=verification_report,
                render_validation=render_validation,
                style_lint_report=thesis_config.style_lint_report,
                revision_instructions=[],
                run_summary=thesis_config.run_summary,
            )
            thesis_config.run_summary = dict(
                trellis_updates.get("updated_run_summary", thesis_config.run_summary) or {}
            )
            write_document_verification_report(
                verification_report,
                artifact_paths["docx_verification_path"],
            )
            if verification_report.get("overall_result") != "PASS":
                raise RuntimeError("生成的 Word 未通过结构化验收，请查看 docx_verification.json。")
            if not render_validation.get("available", False):
                raise RuntimeError("终稿缺少渲染级校验结果，已阻断交付。")
            if not render_validation.get("passed", False):
                raise RuntimeError(str(render_validation.get("message", "渲染级校验未通过。")))
            update_progress(100, "论文生成完成")

        console.print(Panel.fit(
            f"[bold green]论文生成完成[/bold green]\n"
            f"文件位置：{output_path}",
            title="完成"
        ))
        return output_path

    def _resolve_style_anchor_paths(self, profile: Any) -> List[Path]:
        """把 profile 中的风格锚点文档解析成绝对路径。"""
        resolved_paths: List[Path] = []
        for raw_path in getattr(profile, "style_anchor_docs", ()) or ():
            candidate = Path(str(raw_path or "").strip())
            if not str(candidate):
                continue
            if not candidate.is_absolute():
                candidate = self.project_paths.template_path(candidate.name)
            if candidate.exists():
                resolved_paths.append(candidate)
        return resolved_paths

    def _load_style_anchor(self, profile: Any) -> Dict[str, Any]:
        """从学校 profile 的范文锚点中提取写作风格基线。"""
        anchor = build_style_anchor_from_paths(self._resolve_style_anchor_paths(profile))
        if anchor is None:
            return {}
        return {
            "source_path": anchor.source_path,
            "average_paragraph_length": anchor.average_paragraph_length,
            "paragraph_length_p90": anchor.paragraph_length_p90,
            "average_sentence_count": anchor.average_sentence_count,
            "heading_level_counts": anchor.heading_level_counts,
            "transition_frequency": anchor.transition_frequency,
            "banned_phrases": anchor.banned_phrases,
        }

    def _artifact_dir_for_output(self, output_path: str | Path) -> Path:
        """为每篇论文创建独立的产物目录。"""
        return build_standard_artifact_paths(output_path)["run_summary_path"].parent

    def _validate_cover_metadata(self, thesis_config: ThesisConfig, profile: Any) -> None:
        """在生成 Word 前硬校验封面必填字段。"""
        cover_values = build_cover_metadata_payload(
            profile=profile,
            thesis_config=thesis_config,
        )
        missing_labels = [
            label
            for key, label in dict(getattr(profile, "required_cover_fields", {}) or {}).items()
            if not str(cover_values.get(key, "") or "").strip()
        ]
        if missing_labels:
            raise RuntimeError("封面必填字段缺失：" + "、".join(missing_labels))

    def _build_generation_run_summary(
        self,
        *,
        thesis_config: ThesisConfig,
        output_path: str | Path,
        stage_summary: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        """构建运行摘要。"""
        semantic_model = self._build_semantic_model(thesis_config)
        request = self._build_document_request(
            thesis_config=thesis_config,
            mode="thesis",
            output_path=output_path,
        )
        return build_run_summary_payload(
            build_request=request,
            thesis_config=thesis_config,
            output_path=output_path,
            stage_summary=stage_summary,
            semantic_model=semantic_model,
        )

    def _write_generation_artifacts(
        self,
        *,
        thesis_config: ThesisConfig,
        output_path: str | Path,
        stage_summary: Dict[str, Dict[str, Any]],
    ) -> Dict[str, str]:
        """输出本次生成的结构化产物。"""
        semantic_model = self._build_semantic_model(thesis_config)
        request = self._build_document_request(
            thesis_config=thesis_config,
            mode="thesis",
            output_path=output_path,
        )
        thesis_config.run_summary = thesis_config.run_summary or self._build_generation_run_summary(
            thesis_config=thesis_config,
            output_path=output_path,
            stage_summary=stage_summary,
        )
        citation_alignment_report = build_citation_alignment_report(
            output_path,
            writing_spec_docx=str(get_guokai_writing_spec_path()),
        )
        return write_standard_artifacts(
            output_path=output_path,
            run_summary=thesis_config.run_summary,
            reference_pool_summary=thesis_config.reference_pool_summary,
            style_lint_report=thesis_config.style_lint_report,
            docx_verification=thesis_config.docx_verification,
            render_validation=thesis_config.render_validation,
            citation_alignment_report=citation_alignment_report,
            semantic_model=semantic_model,
            revision_report={
                "available": False,
                "mode": request.mode,
                "request_summary": request.to_dict(),
            },
            task_package=dict(request.task_package or {}),
            material_manifest=dict(request.material_manifest or {}),
            document_spec=dict(request.document_spec or {}),
        )

    def _build_document_request(
        self,
        *,
        thesis_config: ThesisConfig,
        mode: str,
        source_docx: str = "",
        output_path: str | Path = "",
        revision_instructions: Optional[List[str]] = None,
    ):
        """构建统一的文档请求对象。"""
        return build_document_request(
            mode=mode,
            school_profile=thesis_config.school_profile,
            task_id=str(getattr(thesis_config, "trellis_task_id", "") or ""),
            memory_bucket=str(getattr(thesis_config, "trellis_memory_bucket", "") or ""),
            source_docx=source_docx,
            output_path=str(output_path or ""),
            metadata=build_cover_metadata_payload(
                profile=thesis_config.school_profile,
                thesis_config=thesis_config,
            ),
            content={
                "title": thesis_config.title,
                "topic": thesis_config.topic,
                "chapter_titles": [item.get("title", "") for item in (thesis_config.chapters or [])],
                "section_count": len(thesis_config.sections or {}),
            },
            references=list(thesis_config.references or []),
            revision_instructions=list(revision_instructions or []),
            truth_sources=dict(getattr(thesis_config, "trellis_truth_sources", {}) or {}),
            preloaded_rule_refs=list(getattr(thesis_config, "trellis_preloaded_rule_refs", []) or []),
            material_manifest=dict(getattr(thesis_config, "material_manifest", {}) or {}),
            document_spec=dict(getattr(thesis_config, "document_spec", {}) or {}),
            task_package=dict(getattr(thesis_config, "task_package", {}) or {}),
        )

    def _build_semantic_model(
        self,
        thesis_config: ThesisConfig,
        *,
        mode: str = "thesis",
        source_docx: str = "",
        revision_marks: Optional[List[Dict[str, Any]]] = None,
    ):
        """构建统一语义模型。"""
        return build_semantic_model_from_thesis_config(
            thesis_config,
            mode=mode,
            school_profile=thesis_config.school_profile,
            source_docx=source_docx,
            revision_marks=revision_marks,
        )

    def _get_default_chapters(self, major: str) -> List[dict]:
        """
        获取默认章节结构（根据专业类型自动选择）

        Args:
            major: 专业名称

        Returns:
            章节配置列表
        """
        # 计算机相关专业使用专用模板
        cs_majors = ["计算机", "软件工程", "信息技术", "网络工程", "数据科学", "人工智能"]
        if any(cs in major for cs in cs_majors):
            return self._get_cs_chapters()

        # 行政管理默认采用完整的“绪论—基础/理论—现状—问题—成因—路径—结论”
        # 逻辑链。老师已确认的其他大纲仍由任务合同保留，不在这里强行覆盖。
        if "行政管理" in major:
            return [
                {
                    "title": "绪论",
                    "requirements": "研究背景与意义、国内外研究现状、研究内容与方法、论文结构安排",
                    "word_count": 1500,
                },
                {
                    "title": "制度基础、概念界定与理论框架",
                    "requirements": "界定核心概念，梳理制度依据，设置独立理论专节并说明理论如何用于分析案例",
                    "word_count": 1000,
                },
                {
                    "title": "案例运行现状",
                    "requirements": "只呈现真实案例的公开可核验运行场景、责任主体和流程，不提前把问题与成因写进现状章",
                    "word_count": 1150,
                },
                {
                    "title": "案例治理中的主要问题",
                    "requirements": "在现状证据基础上独立列出具体问题，问题表述必须与案例对象和公开材料对应",
                    "word_count": 1100,
                },
                {
                    "title": "主要问题的成因分析",
                    "requirements": "独立解释问题形成机制，从制度、权责、资源和协作流程等维度分析，不重复问题章描述",
                    "word_count": 1100,
                },
                {
                    "title": "协同治理的完善路径",
                    "requirements": "对每项问题和成因逐项回应，提出责任清单、协作流程、信息共享和保障措施",
                    "word_count": 1450,
                },
                {
                    "title": "结论",
                    "requirements": "总结研究发现，说明公开资料边界、研究不足和后续方向",
                    "word_count": 700,
                },
            ]

        # 其他专业直接使用已登记的专业画像，避免全部退化为
        # “理论—现状与问题—对策”的同一套文科模板。
        profile = get_major_profile(major)
        chapters = []
        for item in profile.get("chapter_structure", []) or []:
            title = str(item.get("title", "") or "").strip()
            if not title:
                continue
            chapters.append({
                "title": title,
                "requirements": str(item.get("focus", "") or item.get("requirements", "") or "").strip(),
                "word_count": int(item.get("word_count", 1200) or 1200),
            })
        if chapters:
            return chapters
        raise ValueError(f"专业“{major}”没有可用章节配置，不能使用空白通用模板生成论文。")

    def _get_cs_chapters(self) -> List[dict]:
        """获取计算机专业论文章节结构（系统设计与实现类）"""
        # 2026-02-13 大幅下调字数，预留AI膨胀30%缓冲
        # 总计: 800+1000+1400+1800+1800 = 6800 字（膨胀30%后约8840字，不超9000字）
        return [
            {
                "title": "前言",
                "requirements": "介绍研究背景及意义、研究内容及思路、研究方法",
                "word_count": 800
            },
            {
                "title": "系统开发的技术",
                "requirements": "介绍开发环境、编程语言、数据库、架构模式等技术（详细介绍技术栈）",
                "word_count": 1000
            },
            {
                "title": "系统需求分析",
                "requirements": "可行性分析、功能需求分析（含用例图）、非功能需求（增加细节）",
                "word_count": 1400,
                "has_figure": True,
                "figure_type": "use_case"
            },
            {
                "title": "系统框架设计",
                "requirements": "设计目标原则、架构设计（含架构图）、功能模块设计、数据库设计（含E-R图）",
                "word_count": 1800,
                "has_figure": True,
                "figure_type": "architecture"
            },
            {
                "title": "系统实现及测试分析",
                "requirements": "环境搭建、核心模块实现（含代码）、测试分析",
                "word_count": 1800,
                "has_code": True
            }
        ]

    def _extract_sentences(self, text: str) -> List[str]:
        cleaned = re.sub(r"#+\s*", "", str(text or ""))
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            return []
        parts = re.split(r"(?<=[。！？；!?;])", cleaned)
        return [part.strip() for part in parts if part.strip()]

    def _extract_proposal_field(self, proposal_text: str, labels: List[str]) -> str:
        if not proposal_text:
            return ""
        normalized = proposal_text.replace("\r", "")
        all_labels = [
            "研究背景",
            "研究目的",
            "研究方法",
            "论文框架",
            "研究内容",
            "技术路线",
            "文献综述",
        ]
        for label in labels:
            pattern = rf"{re.escape(label)}[:：]?\s*(.*?)(?=(?:{'|'.join(map(re.escape, all_labels))})[:：]|\Z)"
            match = re.search(pattern, normalized, re.S)
            if match:
                value = re.sub(r"\s+", " ", match.group(1)).strip(" ：:\n")
                if value:
                    return value[:220]
        sentences = self._extract_sentences(normalized)
        if sentences:
            return " ".join(sentences[:2])[:220]
        return ""

    def _extract_proposal_summary(self, thesis_config: ThesisConfig) -> str:
        proposal_text = str(getattr(thesis_config, "proposal_context", "") or "")
        if not proposal_text:
            return (
                "研究背景：未提供。"
                " 研究目的：未提供。"
                " 研究方法：未提供。"
                " 论文框架：未提供。"
            )

        background = self._extract_proposal_field(proposal_text, ["研究背景", "选题背景", "背景"])
        objective = self._extract_proposal_field(proposal_text, ["研究目的", "研究目标", "目的"])
        methods = self._extract_proposal_field(proposal_text, ["研究方法", "研究思路", "方法"])
        framework = self._extract_proposal_field(proposal_text, ["论文框架", "研究内容", "论文结构", "提纲"])

        return (
            f"研究背景：{background or '未提供。'} "
            f"研究目的：{objective or '未提供。'} "
            f"研究方法：{methods or '未提供。'} "
            f"论文框架：{framework or '未提供。'}"
        )

    def _build_student_profile(self, thesis_config: ThesisConfig) -> Dict[str, Any]:
        profile = {
            "author": thesis_config.author,
            "student_id": thesis_config.student_id,
            "supervisor": thesis_config.supervisor,
            "major": thesis_config.major,
        }
        optional_fields = [
            "school",
            "branch_school",
            "learning_center",
            "level",
            "degree_type",
        ]
        for field_name in optional_fields:
            value = getattr(thesis_config, field_name, "")
            if value:
                profile[field_name] = value
        return profile

    def _extract_proposal_docx_path(self, thesis_config: ThesisConfig) -> str:
        raw_context = str(getattr(thesis_config, "proposal_context", "") or "").strip()
        if not raw_context or not raw_context.startswith("{"):
            return ""
        try:
            payload = json.loads(raw_context) or {}
        except Exception:
            return ""
        return str(payload.get("proposal_docx_path", "") or "").strip()

    def _build_global_constraints(self, thesis_config: ThesisConfig) -> str:
        parts = [
            f"论文题目：{thesis_config.title or thesis_config.topic}",
            f"研究题目：{thesis_config.topic}",
            f"专业：{thesis_config.major}",
        ]
        for label, attr in [
            ("作者", "author"),
            ("学号", "student_id"),
            ("指导教师", "supervisor"),
            ("学校", "school"),
            ("分校", "branch_school"),
            ("学习中心", "learning_center"),
            ("层次", "level"),
        ]:
            value = getattr(thesis_config, attr, "")
            if value:
                parts.append(f"{label}：{value}")
        return "；".join(parts)

    def _get_chapter_config(self, thesis_config: ThesisConfig, chapter_title: str = "") -> Dict[str, Any]:
        for chapter in thesis_config.chapters or []:
            if chapter.get("title") == chapter_title:
                return chapter
        return {}

    def _build_outline_constraints(self, thesis_config: ThesisConfig, chapter_title: str = "") -> str:
        chapter = self._get_chapter_config(thesis_config, chapter_title)
        parts: List[str] = []
        if thesis_config.outline:
            outline_text = re.sub(r"\s+", " ", thesis_config.outline).strip()
            parts.append(f"论文大纲摘要：{outline_text[:400]}")
        if chapter_title:
            parts.append(f"当前章节：{chapter_title}")
        if chapter.get("requirements"):
            parts.append(f"章节要求：{chapter.get('requirements')}")
        if chapter.get("subsections"):
            subsection_titles = [
                str(item.get("title", "")).strip()
                for item in chapter.get("subsections", [])
                if str(item.get("title", "")).strip()
            ]
            if subsection_titles:
                parts.append(f"二级标题：{'、'.join(subsection_titles)}")
        return "\n".join(parts)

    def _tokenize_topic_terms(self, text: str) -> List[str]:
        raw = re.split(r"[\s,，。；;：:（）()、《》/\\-]+", str(text or ""))
        return [item.strip().lower() for item in raw if item.strip()]

    def _select_reference_support(
        self,
        thesis_config: ThesisConfig,
        chapter_title: str = "",
        limit: int = 8,
    ) -> List[Dict[str, Any]]:
        qualified_refs = [
            ref for ref in (thesis_config.reference_details or [])
            if int(ref.get("reliability_score", 0) or 0) >= 70
        ]
        selected_pool = qualified_refs
        if not selected_pool:
            selected_pool = [
                ref for ref in (thesis_config.reference_details or [])
                if str(ref.get("abstract_snippet", ref.get("abstract", "")) or "").strip()
                and (
                    ref.get("topic_lit_finder_source")
                    or int(ref.get("reliability_score", 0) or 0) >= 50
                )
            ]
        if not selected_pool:
            return []

        terms = self._tokenize_topic_terms(f"{thesis_config.topic} {chapter_title}")
        scored_refs = []
        for index, ref in enumerate(selected_pool):
            haystack = " ".join([
                str(ref.get("title", "")),
                str(ref.get("abstract_snippet", ref.get("abstract", ""))),
                str(ref.get("journal", "")),
            ]).lower()
            match_count = sum(1 for term in terms if term and term in haystack)
            scored_refs.append((match_count, index, ref))

        scored_refs.sort(key=lambda item: (-item[0], item[1]))
        selected = [item[2] for item in scored_refs if item[0] > 0][:limit]
        if not selected:
            selected = selected_pool[:limit]

        result = []
        for ref in selected[:limit]:
            source_label = "topic_lit_finder检索" if ref.get("topic_lit_finder_source") else (
                "用户提供材料" if ref.get("user_supplied") else str(ref.get("source", "") or "")
            )
            result.append({
                "title": str(ref.get("title", "") or ""),
                "authors": str(ref.get("authors", "") or ""),
                "year": str(ref.get("year", "") or ""),
                "journal": str(ref.get("journal", "") or ""),
                "abstract_snippet": str(
                    ref.get("abstract_snippet", ref.get("abstract", "")) or ""
                ),
                "source": str(ref.get("source", "") or ""),
                "source_label": source_label,
                "url": str(ref.get("url", "") or ""),
                "reliability_score": int(ref.get("reliability_score", 0) or 0),
                "verification_status": str(ref.get("verification_status", "unverified") or "unverified"),
            })
        return result

    def _get_completed_section_summaries(
        self,
        thesis_config: ThesisConfig,
        chapter_title: str = "",
    ) -> List[Dict[str, str]]:
        summaries: List[Dict[str, str]] = []
        chapter_summaries = getattr(thesis_config, "chapter_summaries", {}) or {}
        for title, summary in chapter_summaries.items():
            if not summary or title == chapter_title:
                continue
            summaries.append({
                "chapter_title": title,
                "chapter_summary": summary,
            })
        return summaries

    def _build_user_content_support(
        self,
        thesis_config: ThesisConfig,
        chapter_title: str = "",
        limit: int = 4,
    ) -> List[Dict[str, str]]:
        if getattr(thesis_config, "generation_mode", "auto") != "semi_auto":
            return []
        payload = getattr(thesis_config, "user_content_sections", {}) or {}
        chapter_payload = (payload.get("chapters", {}) or {}).get(chapter_title, []) or []
        global_notes = payload.get("global_notes", []) or []
        candidates = list(chapter_payload) + list(global_notes)
        results: List[Dict[str, str]] = []
        for item in candidates[:limit]:
            results.append(
                {
                    "heading": str(item.get("heading", "") or ""),
                    "content": str(item.get("content", "") or "")[:1600],
                }
            )
        return results

    def _normalize_section_key(self, text: str) -> str:
        """标准化章节键，便于在用户导入内容与生成章节之间做匹配。"""
        value = str(text or "").strip()
        value = re.sub(r"^第[一二三四五六七八九十百千]+章\s*", "", value)
        value = re.sub(r"^[一二三四五六七八九十]+、\s*", "", value)
        value = re.sub(r"\s+", "", value)
        return value

    def _build_markdown_from_user_chapter_entries(self, entries: List[Dict[str, Any]]) -> str:
        """把用户导入的章节结构转回 Markdown，供 Word 构建阶段直接复用。"""
        markdown_blocks: List[str] = []

        for item in entries or []:
            heading = str(item.get("heading", "") or "").strip()
            content = str(item.get("content", "") or "").strip()
            level = int(item.get("level", 2) or 2)
            level = max(2, min(4, level))

            if heading:
                markdown_blocks.append(f'{"#" * level} {heading}')

            if content:
                normalized_content = (
                    content.replace("\r\n", "\n")
                    .replace("\r", "\n")
                    .replace("\n\n\n", "\n\n")
                    .replace("\n", "\n\n")
                    .strip()
                )
                markdown_blocks.append(normalized_content)

        return "\n\n".join(block for block in markdown_blocks if block).strip()

    def _extract_sections_from_raw_user_markdown(self, raw_text: str) -> Dict[str, str]:
        """从用户导入的原始 Markdown 正文中切分一级章节。"""
        raw = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
        if not raw.strip():
            return {}

        sections: Dict[str, List[str]] = {}
        current_title = ""

        for line in raw.split("\n"):
            stripped = line.strip()
            if stripped.startswith("# "):
                current_title = stripped[2:].strip()
                sections.setdefault(current_title, [])
                continue

            if current_title:
                sections[current_title].append(line.rstrip())

        return {
            title: "\n".join(lines).strip()
            for title, lines in sections.items()
            if title and "\n".join(lines).strip()
        }

    def _resolve_document_sections_for_build(self, thesis_config: ThesisConfig) -> Dict[str, str]:
        """构建 Word 时优先使用用户导入的原始正文结构，避免被中间概括稿覆盖。"""
        resolved_sections = dict(getattr(thesis_config, "sections", {}) or {})
        payload = getattr(thesis_config, "user_content_sections", {}) or {}
        chapter_payload = payload.get("chapters", {}) or {}

        raw_sections = self._extract_sections_from_raw_user_markdown(
            payload.get("raw_text", "") or getattr(thesis_config, "user_content_text", "")
        )
        if raw_sections:
            normalized_raw_sections = {
                self._normalize_section_key(key): value
                for key, value in raw_sections.items()
            }
            for chapter in getattr(thesis_config, "chapters", []) or []:
                title = str(chapter.get("title", "") or "").strip()
                if not title:
                    continue
                raw_markdown = normalized_raw_sections.get(self._normalize_section_key(title))
                if raw_markdown:
                    resolved_sections[title] = raw_markdown
            return resolved_sections

        if not chapter_payload:
            return resolved_sections

        normalized_payload = {
            self._normalize_section_key(key): value
            for key, value in chapter_payload.items()
        }

        for chapter in getattr(thesis_config, "chapters", []) or []:
            title = str(chapter.get("title", "") or "").strip()
            if not title:
                continue

            entries = normalized_payload.get(self._normalize_section_key(title))
            if not entries:
                continue

            markdown_content = self._build_markdown_from_user_chapter_entries(entries)
            if markdown_content:
                resolved_sections[title] = markdown_content

        return resolved_sections

    def _extract_reference_year(self, reference: str) -> Optional[int]:
        """从参考文献字符串中提取年份。"""
        matches = re.findall(r"(20\d{2}|19\d{2})", str(reference or ""))
        if not matches:
            return None
        try:
            return int(matches[-1])
        except ValueError:
            return None

    def _warn_if_references_outdated(self, thesis_config: ThesisConfig, profile: Any) -> None:
        """对参考文献的近五年占比做轻量校验，至少在生成阶段给出告警。"""
        references = list(getattr(thesis_config, "references", []) or [])
        if not references:
            return

        current_year = datetime.now().year
        recent_window = int(getattr(profile, "references_recent_years_window", 5) or 5)
        min_recent_ratio = float(getattr(profile, "references_min_recent_ratio", 1.0) or 1.0)
        min_year = current_year - max(1, recent_window) + 1

        parsed_years = [year for year in (self._extract_reference_year(ref) for ref in references) if year]
        if not parsed_years:
            logger.warning("参考文献年份校验跳过：未能从当前文献列表中解析出年份。")
            return

        recent_count = sum(1 for year in parsed_years if year >= min_year)
        recent_ratio = recent_count / max(1, len(parsed_years))
        setattr(
            thesis_config,
            "reference_quality_summary",
            {
                "current_year": current_year,
                "recent_window": recent_window,
                "recent_count": recent_count,
                "parsed_count": len(parsed_years),
                "recent_ratio": round(recent_ratio, 4),
                "min_recent_ratio": min_recent_ratio,
            },
        )

        if recent_ratio < min_recent_ratio:
            logger.warning(
                "参考文献近%d年占比偏低：当前 %.0f%%，要求至少 %.0f%%。建议补充 %d-%d 年文献。",
                recent_window,
                recent_ratio * 100,
                min_recent_ratio * 100,
                min_year,
                current_year,
            )

    def _build_current_stage_requirements(
        self,
        thesis_config: ThesisConfig,
        chapter_title: str = "",
    ) -> str:
        chapter = self._get_chapter_config(thesis_config, chapter_title)
        parts = [
            f"当前阶段：撰写《{chapter_title or '未命名章节'}》。",
            "写作要求：学术正式、逻辑严密、段落清晰、与开题报告保持一致。",
            "长度约束：按二级小节生成时每节 800-1200 字。",
        ]
        if chapter.get("word_count"):
            parts.append(f"当前章节目标字数：{chapter['word_count']} 字。")
        if chapter.get("requirements"):
            parts.append(f"当前章节重点：{chapter['requirements']}")
        if getattr(thesis_config, "generation_mode", "auto") == "semi_auto":
            parts.append("写作策略：优先吸收用户提供材料中的核心观点、案例和数据，在此基础上做学术化润色。")
        elif getattr(thesis_config, "use_topic_lit_finder", False):
            parts.append("写作策略：优先依据 topic_lit_finder 检索到的真实题录与摘要归纳论证，不得虚构摘要之外的事实来源。")
        return "\n".join(parts)

    def _default_subsections_for_chapter(self, chapter_title: str) -> List[str]:
        title = str(chapter_title or "")
        default_mapping = [
            (["绪论", "引言"], ["研究背景与意义", "研究现状综述", "研究内容与方法", "论文结构安排"]),
            (["理论", "文献"], ["相关理论基础", "核心概念界定", "文献综述与评价", "理论框架构建"]),
            (["成因", "原因"], ["制度与权责成因", "资源与能力成因", "协作流程成因", "成因小结"]),
            (["问题", "堵点", "困境", "不足"], ["责任衔接问题", "信息共享问题", "执行反馈问题", "问题小结"]),
            (["现状", "运行情况", "基本情况"], ["责任主体与运行边界", "主要运行流程", "公开资料反映的实施场景", "现状小结"]),
            (["对策", "建议", "措施"], ["总体思路与原则", "具体对策建议", "实施路径与保障", "小结"]),
            (["结论", "总结"], ["研究结论", "研究创新点", "研究局限与展望"]),
        ]
        for keywords, subsections in default_mapping:
            if any(keyword in title for keyword in keywords):
                return subsections
        return ["概述", "核心内容一", "核心内容二", "小结"]

    def _extract_outline_subsections(self, chapter_title: str, outline: str) -> List[str]:
        outline_text = str(outline or "")
        if not outline_text.strip():
            return []

        normalized_lines = [
            line.strip()
            for line in re.split(r"[\r\n]+", outline_text)
            if line.strip()
        ]

        chapter_index = None
        for idx, line in enumerate(normalized_lines):
            if chapter_title and chapter_title in line:
                chapter_index = idx
                break
        if chapter_index is None:
            return []

        subsection_lines: List[str] = []
        subsection_pattern = re.compile(
            r"^((\d+\.\d+)|([（(]?[一二三四五六七八九十]+[）)])|(\d+[.)]))"
        )
        chapter_pattern = re.compile(
            r"^((第[一二三四五六七八九十]+章)|([一二三四五六七八九十]+、)|(\d+[.、]))"
        )

        for line in normalized_lines[chapter_index + 1:]:
            if chapter_pattern.match(line):
                break
            if subsection_pattern.match(line):
                cleaned = re.sub(
                    r"^((\d+\.\d+)|([（(]?[一二三四五六七八九十]+[）)])|(\d+[.)]))\s*",
                    "",
                    line,
                ).strip()
                if cleaned:
                    subsection_lines.append(cleaned)

        return subsection_lines

    def parse_subsections(self, chapter: dict, outline: str) -> List[dict]:
        """解析章节二级标题，优先显式配置，其次从大纲提取，最后回退默认模板。"""
        raw_subsections = chapter.get("subsections") or []
        normalized: List[dict] = []

        if raw_subsections:
            for item in raw_subsections:
                if isinstance(item, dict):
                    title = str(item.get("title", "")).strip()
                    if not title:
                        continue
                    normalized.append({
                        "title": title,
                        "requirements": str(item.get("requirements", chapter.get("requirements", "")) or ""),
                        "target_words": int(item.get("target_words", 900) or 900),
                    })
                else:
                    title = str(item).strip()
                    if not title:
                        continue
                    normalized.append({
                        "title": title,
                        "requirements": str(chapter.get("requirements", "") or ""),
                        "target_words": 900,
                    })
            if normalized:
                return normalized

        outline_subsections = self._extract_outline_subsections(
            chapter.get("title", ""),
            outline,
        )
        if outline_subsections:
            return [
                {
                    "title": title,
                    "requirements": str(chapter.get("requirements", "") or ""),
                    "target_words": 900,
                }
                for title in outline_subsections
            ]

        return [
            {
                "title": title,
                "requirements": str(chapter.get("requirements", "") or ""),
                "target_words": 900,
            }
            for title in self._default_subsections_for_chapter(chapter.get("title", ""))
        ]

    def validate_subsection(
        self,
        content: str,
        subsection_title: str,
        prev_content: str = "",
    ) -> Dict[str, Any]:
        """校验小节文本质量，输出结构化警告。"""
        text = str(content or "").strip()
        plain_text = re.sub(r"\s+", "", text)
        word_count = len(plain_text)
        warnings: List[str] = []

        if word_count < 600:
            warnings.append("字数偏少")
        elif word_count > 1500:
            warnings.append("字数偏多")

        ai_residue_patterns = [
            "当然可以",
            "以下是",
            "作为AI",
            "作为一个AI",
            "下面将",
            "接下来",
        ]
        residue_hits = [token for token in ai_residue_patterns if token in text]
        if residue_hits:
            warnings.append("发现AI残留表达")

        overlap_ratio = 0.0
        prev_plain = re.sub(r"\s+", "", str(prev_content or ""))
        if plain_text and prev_plain:
            overlap_ratio = difflib.SequenceMatcher(
                None,
                plain_text[:800],
                prev_plain[:800],
            ).ratio()
            if overlap_ratio > 0.4:
                warnings.append("与上一节重复率偏高")

        return {
            "subsection_title": subsection_title,
            "word_count": word_count,
            "ai_residue_hits": residue_hits,
            "overlap_ratio": round(overlap_ratio, 4),
            "warnings": warnings,
            "passed": not warnings,
        }

    def _build_context(
        self,
        thesis_config: ThesisConfig,
        chapter_title: str = None,
    ) -> Dict[str, Any]:
        """返回结构化上下文包，供章节流水线和兼容包装共用。"""
        return {
            "global_constraints": self._build_global_constraints(thesis_config)
            + (
                ("\n" + str(dict(getattr(thesis_config, "trellis_guidance", {}) or {}).get("global_constraints", "") or "").strip())
                if str(dict(getattr(thesis_config, "trellis_guidance", {}) or {}).get("global_constraints", "") or "").strip()
                else ""
            ),
            "student_profile": self._build_student_profile(thesis_config),
            "proposal_summary": self._extract_proposal_summary(thesis_config),
            "outline_constraints": self._build_outline_constraints(
                thesis_config,
                chapter_title=chapter_title or "",
            ),
            "reference_support": self._select_reference_support(
                thesis_config,
                chapter_title=chapter_title or "",
                limit=8,
            ),
            "user_content_support": self._build_user_content_support(
                thesis_config,
                chapter_title=chapter_title or "",
                limit=4,
            ),
            "completed_section_summaries": self._get_completed_section_summaries(
                thesis_config,
                chapter_title=chapter_title or "",
            ),
            "current_stage_requirements": self._build_current_stage_requirements(
                thesis_config,
                chapter_title=chapter_title or "",
            )
            + (
                ("\n" + str(dict(getattr(thesis_config, "trellis_guidance", {}) or {}).get("current_stage_requirements", "") or "").strip())
                if str(dict(getattr(thesis_config, "trellis_guidance", {}) or {}).get("current_stage_requirements", "") or "").strip()
                else ""
            ),
        }

    def _build_context_str(
        self,
        context_package: Optional[Dict[str, Any]] = None,
        thesis_config: Optional[ThesisConfig] = None,
        chapter_title: str = None,
    ) -> str:
        """兼容旧调用方，将结构化上下文包装成字符串。"""
        if context_package is None:
            if thesis_config is None:
                raise ValueError("thesis_config 或 context_package 至少需要提供一个")
            context_package = self._build_context(
                thesis_config,
                chapter_title=chapter_title,
            )

        parts = [
            context_package.get("global_constraints", ""),
            f"学生信息：{context_package.get('student_profile', {})}",
            f"开题摘要：{context_package.get('proposal_summary', '')}",
            f"大纲约束：{context_package.get('outline_constraints', '')}",
            f"当前阶段要求：{context_package.get('current_stage_requirements', '')}",
        ]

        if thesis_config is not None:
            try:
                real_data_context = get_hybrid_data(
                    topic=thesis_config.topic,
                    major=thesis_config.major,
                    chapter_title=chapter_title or "",
                    try_dynamic=True,
                )
                if real_data_context:
                    parts.append(f"真实数据支撑：\n{real_data_context}")
            except Exception as exc:
                logger.warning("get_hybrid_data failed for %s: %s", chapter_title or thesis_config.topic, exc)

        reference_support = context_package.get("reference_support", []) or []
        if reference_support:
            ref_lines = []
            for index, ref in enumerate(reference_support, 1):
                ref_lines.append(
                    f"[{index}] {ref.get('title', '')} | {ref.get('authors', '')} | "
                    f"{ref.get('journal', '')} | {ref.get('year', '')} | 来源：{ref.get('source_label', ref.get('source', ''))}\n"
                    f"摘要：{ref.get('abstract_snippet', '')}"
                )
            parts.append("参考文献支撑：\n" + "\n".join(ref_lines))

        user_content_support = context_package.get("user_content_support", []) or []
        if user_content_support:
            support_lines = []
            for item in user_content_support:
                support_lines.append(
                    f"{item.get('heading', '')}\n{item.get('content', '')}"
                )
            parts.append("用户强参考材料：\n" + "\n\n".join(support_lines))

        completed_summaries = context_package.get("completed_section_summaries", []) or []
        if completed_summaries:
            summary_lines = [
                f"{item.get('chapter_title', '')}：{item.get('chapter_summary', '')}"
                for item in completed_summaries
            ]
            parts.append("已完成章节摘要：\n" + "\n".join(summary_lines))

        return "\n\n".join(part for part in parts if part)

    def generate_chapter_summary(self, chapter_title: str, content: str) -> str:
        """规则化提取章节摘要，长度控制在 150-250 字。"""
        paragraphs = [
            re.sub(r"\s+", " ", para).strip()
            for para in str(content or "").splitlines()
            if para.strip() and not para.strip().startswith("#")
        ]
        sentence_candidates: List[str] = []
        for paragraph in paragraphs:
            sentences = self._extract_sentences(paragraph)
            if sentences:
                sentence_candidates.append(sentences[0])
        if paragraphs:
            last_sentences = self._extract_sentences(paragraphs[-1])
            if last_sentences:
                sentence_candidates.append(last_sentences[-1])

        deduped: List[str] = []
        seen = set()
        for sentence in sentence_candidates:
            normalized = re.sub(r"\s+", "", sentence)
            if normalized and normalized not in seen:
                seen.add(normalized)
                deduped.append(sentence)

        summary = ""
        for sentence in deduped:
            candidate = f"{summary}{sentence}".strip()
            if len(candidate) > 250 and summary:
                break
            summary = candidate
            if len(summary) >= 150:
                break

        if not summary:
            summary = re.sub(r"\s+", " ", str(content or "")).strip()[:250]
        elif len(summary) < 150:
            remaining_text = re.sub(r"\s+", " ", str(content or "")).strip()
            summary = (summary + " " + remaining_text[len(summary):]).strip()[:250]

        if len(summary) > 250:
            summary = summary[:250].rstrip("，,；;。") + "。"
        return summary

    def _summarize_content(self, sections: dict) -> str:
        """汇总论文内容用于生成摘要"""
        return "\n\n".join(
            f"## {title}\n{content[:800]}"
            for title, content in sections.items()
        )

    def _get_media_value(self, item: Any, key: str, default=None):
        """兼容字典与数据对象两种内容载体。"""
        if isinstance(item, dict):
            return item.get(key, default)
        return getattr(item, key, default)

    def _populate_thesis_body(
        self,
        *,
        builder: DocxBuilder,
        thesis_config: ThesisConfig,
        chart_processor: ChartProcessor,
    ) -> None:
        """向 builder 写入正文、图表、参考文献与说明。"""
        cs_majors = ["计算机", "软件工程", "信息技术", "网络工程", "数据科学", "人工智能"]
        is_cs_major = any(cs in thesis_config.major for cs in cs_majors)
        cs_media = self._resolve_cs_media(thesis_config) if is_cs_major else {}
        figures = dict(cs_media.get("design_figures", {}) or {})
        runtime_screenshots = list(cs_media.get("runtime_screenshots", []) or [])
        database_tables = list(cs_media.get("database_tables", []) or [])
        test_cases = list(cs_media.get("test_cases", []) or [])

        resolved_sections = self._resolve_document_sections_for_build(thesis_config)
        figure_counter = 1
        table_counter = 1
        inserted_design_keys: set[str] = set()
        runtime_screenshots_inserted = False
        database_tables_inserted = False
        test_cases_inserted = False
        introduction_titles = {
            str(item or "").strip()
            for item in (getattr(builder.profile, "introduction_titles", ()) or ())
            if str(item or "").strip()
        }
        introduction_auto_number = bool(getattr(builder.profile, "introduction_auto_number", True))
        for chapter_index, chapter in enumerate(thesis_config.chapters, start=1):
            title = chapter["title"]
            raw_content = resolved_sections.get(title, "")
            processed_content = chart_processor.parse_content(raw_content)
            if processed_content.figures:
                processed_content.figures = chart_processor.generate_figures(processed_content.figures)

            auto_number = introduction_auto_number or title not in introduction_titles
            builder.add_heading1(title, auto_number=auto_number)
            chapter_media_number = max(1, getattr(builder, "_caption_chapter_number", 0) or chapter_index)
            self._add_chapter_content(
                builder,
                processed_content.text,
                figures=processed_content.figures,
                tables=processed_content.tables,
                chapter_number=chapter_media_number,
            )
            figure_counter = max(figure_counter, chart_processor.figure_counter + 1)
            table_counter = max(table_counter, int(getattr(chart_processor, "table_counter", 0) or 0) + 1)

            if is_cs_major:
                if "需求分析" in title or "总体设计" in title:
                    figure_counter = self._add_cs_design_figure(
                        builder, figures, "system_function_diagram", inserted_design_keys, figure_counter,
                    )
                if any(term in title for term in ("总体设计", "框架设计", "架构", "数据库设计")):
                    figure_counter = self._add_cs_design_figure(
                        builder, figures, "architecture_diagram", inserted_design_keys, figure_counter,
                    )
                    figure_counter = self._add_cs_design_figure(
                        builder, figures, "er_diagram", inserted_design_keys, figure_counter,
                    )
                    if database_tables and not database_tables_inserted:
                        for table in database_tables:
                            builder.add_paragraph(f"{table['title']}的字段结构见表{table_counter}。")
                            builder.add_table(
                                title=str(table["title"]),
                                headers=list(table["headers"]),
                                rows=list(table["rows"]),
                                number=table_counter,
                            )
                            table_counter += 1
                        database_tables_inserted = True
                if any(term in title for term in ("核心功能实现", "功能实现", "系统实现", "详细设计与实现")) and not runtime_screenshots_inserted:
                    for screenshot in runtime_screenshots:
                        builder.add_paragraph(f"{screenshot['module']}的实际运行界面如图{figure_counter}所示。")
                        builder.add_figure(
                            image_path=str(screenshot["path"]),
                            title=f"{screenshot['module']}运行界面",
                            number=figure_counter,
                        )
                        figure_counter += 1
                    runtime_screenshots_inserted = True
                if "测试" in title and test_cases and not test_cases_inserted:
                    builder.add_paragraph(f"当前项目的核心功能测试记录见表{table_counter}。")
                    builder.add_table(
                        title="系统功能测试记录",
                        headers=["测试编号", "模块", "测试环境", "测试步骤", "预期结果", "实际结果", "结论"],
                        rows=[
                            [
                                str(item.get("id") or ""),
                                str(item.get("module") or ""),
                                str(item.get("environment") or ""),
                                str(item.get("steps") or ""),
                                str(item.get("expected") or ""),
                                str(item.get("actual") or ""),
                                str(item.get("conclusion") or ""),
                            ]
                            for item in test_cases
                        ],
                        number=table_counter,
                    )
                    table_counter += 1
                    test_cases_inserted = True

        if thesis_config.references:
            if getattr(thesis_config, "acknowledgement", ""):
                builder.add_acknowledgement(str(thesis_config.acknowledgement or ""), page_break_before=True)
            self._warn_if_references_outdated(thesis_config, builder.profile)
            builder.add_references(
                thesis_config.references,
                source_note=getattr(thesis_config, "reference_source_note", ""),
            )
        elif getattr(thesis_config, "acknowledgement", ""):
            builder.add_acknowledgement(str(thesis_config.acknowledgement or ""), page_break_before=True)

        for appendix_index, appendix in enumerate(list(getattr(thesis_config, "appendices", []) or []), start=1):
            builder.start_section(
                section_start=str(getattr(builder.profile, "appendix_section_start", "new_page") or "new_page"),
                page_number_start=int(getattr(builder.profile, "appendix_page_number_start", 1) or 1),
                enable_page_number=bool(getattr(builder.profile, "appendix_page_number_enabled", False)),
                page_number_alignment=builder.profile.body_page_number_alignment,
                page_number_format=str(getattr(builder.profile, "appendix_page_number_format", "decimal") or "decimal"),
                header_image=str(getattr(builder.profile, "body_header_image", "") or ""),
            )
            appendix_title = str((appendix or {}).get("title", "") or "").strip() or f"附录{appendix_index}"
            appendix_content = str((appendix or {}).get("content", "") or "").strip()
            builder.add_appendix(appendix_title, appendix_content, page_break_before=False)

    def _build_document(self, thesis_config: ThesisConfig, output_path: Optional[Path] = None) -> Path:
        """构建论文 Word 文档。"""
        profile = resolve_school_format_profile(thesis_config.school_profile)
        ensure_guokai_official_template_baseline(profile=profile)
        self._validate_cover_metadata(thesis_config, profile)
        chart_processor = ChartProcessor(output_dir=str(self.config.output_dir / "charts"))
        chart_processor.reset_counters()

        target_output_path = output_path
        if target_output_path is None:
            target_output_path = self.output_coordinator.thesis_output_path(
                student_name=thesis_config.author or "未命名学生",
                major=thesis_config.major or "未知专业",
                title=thesis_config.title or thesis_config.topic or "未命名论文",
                student_id=thesis_config.student_id or "",
            )

        if str(getattr(profile, "thesis_render_mode", "builder")).strip().lower() == "docxtpl":
            body_builder = DocxBuilder(profile=profile)
            try:
                rendered_path = render_thesis_with_template(
                    thesis_title=thesis_config.title,
                    student_name=thesis_config.author,
                    student_id=thesis_config.student_id,
                    major=thesis_config.major,
                    advisor=thesis_config.supervisor,
                    abstract_cn=ContentFilter.clean_markdown_symbols(thesis_config.abstract_cn),
                    keywords_cn="；".join(thesis_config.keywords_cn or []),
                    school_profile=profile,
                    body_builder=body_builder,
                    output_path=target_output_path,
                    branch_school=getattr(thesis_config, "branch_school", "") or thesis_config.college,
                    college_name=thesis_config.college,
                    learning_center=getattr(thesis_config, "learning_center", ""),
                    education_level=getattr(thesis_config, "education_level", "") or getattr(thesis_config, "level", "") or "本科",
                    populate_body_callback=lambda builder: self._populate_thesis_body(
                        builder=builder,
                        thesis_config=thesis_config,
                        chart_processor=chart_processor,
                    ),
                )
                thesis_config.layout_template_info = dict(getattr(body_builder, "layout_template_info", {}) or {})
                return rendered_path
            except Exception as exc:
                logger.warning("docxtpl 模板渲染失败，已降级回 builder 模式：%s", exc)

        builder = DocxBuilder.create_thesis_builder(profile=profile)
        builder.add_thesis_cover_page(
            title=thesis_config.title,
            major=thesis_config.major,
            student_name=thesis_config.author if thesis_config.author else None,
            student_id=thesis_config.student_id if thesis_config.student_id else None,
            advisor=thesis_config.supervisor if thesis_config.supervisor else None,
            advisor_title=getattr(thesis_config, "advisor_title", "") or None,
            college=thesis_config.college if thesis_config.college else None,
            branch_school=(
                getattr(thesis_config, "branch_school", "")
                or thesis_config.college
                or None
            ),
            learning_center=getattr(thesis_config, "learning_center", "") or None,
            education_level=(
                getattr(thesis_config, "education_level", "")
                or getattr(thesis_config, "level", "")
                or None
            ),
            degree_type=(
                getattr(thesis_config, "degree_type", "")
                or (
                    "学位"
                    if getattr(thesis_config, "is_degree", None) is True
                    else "非学位"
                    if getattr(thesis_config, "is_degree", None) is False
                    else ""
                )
                or None
            ),
        )

        abstract_rendered = False
        toc_rendered = False
        front_matter_order = [
            str(item or "").strip()
            for item in (getattr(builder.profile, "thesis_front_matter_order", ()) or ())
            if str(item or "").strip()
        ]
        if not front_matter_order:
            front_matter_order = ["toc", "abstract_cn", "abstract_en"]

        for block_name in front_matter_order:
            if block_name in {"abstract_cn", "abstract_en"} and not abstract_rendered:
                builder.start_section(
                    section_start="new_page",
                    page_number_start=builder.profile.thesis_front_matter_page_number_start,
                    enable_page_number=False,
                    page_number_alignment=builder.profile.body_page_number_alignment,
                    page_number_format=builder.profile.thesis_front_matter_page_number_format,
                    header_image="",
                )
                builder.add_abstract(
                    ContentFilter.clean_markdown_symbols(thesis_config.abstract_cn),
                    thesis_config.keywords_cn,
                    abstract_en=ContentFilter.clean_markdown_symbols(thesis_config.abstract_en),
                    keywords_en=thesis_config.keywords_en,
                    page_break_between_languages=True,
                    page_break_after=False,
                )
                abstract_rendered = True
                continue

            if block_name == "toc" and not toc_rendered:
                builder.start_section(
                    section_start=str(getattr(builder.profile, "thesis_toc_section_start", "new_page") or "new_page"),
                    page_number_start=builder.profile.thesis_front_matter_page_number_start,
                    enable_page_number=builder.profile.thesis_front_matter_has_page_number,
                    page_number_alignment=builder.profile.body_page_number_alignment,
                    page_number_format=builder.profile.thesis_front_matter_page_number_format,
                    header_image=str(getattr(builder.profile, "toc_header_image", "") or ""),
                )
                builder.add_toc(page_break_after=False)
                toc_rendered = True

        builder.start_section(
            section_start=str(getattr(builder.profile, "thesis_body_section_start", "new_page") or "new_page"),
            page_number_start=builder.profile.thesis_body_page_number_start,
            enable_page_number=builder.profile.thesis_body_page_number_enabled,
            page_number_alignment=builder.profile.body_page_number_alignment,
            page_number_format=builder.profile.body_page_number_format,
            header_image=str(getattr(builder.profile, "body_header_image", "") or ""),
        )

        self._populate_thesis_body(
            builder=builder,
            thesis_config=thesis_config,
            chart_processor=chart_processor,
        )
        thesis_config.layout_template_info = dict(getattr(builder, "layout_template_info", {}) or {})
        return builder.save_to_path(target_output_path)

    def _resolve_cs_media(self, thesis_config: ThesisConfig) -> Dict[str, Any]:
        """只读取当前真实项目已登记的图表证据，不再按题目编造通用系统图。"""
        evidence = dict(getattr(thesis_config, "software_project_evidence", {}) or {})
        if not evidence:
            raise RuntimeError("计算机专业 Word 构建缺少真实 software_project_evidence，已禁止自动生成通用系统图。")
        artifacts = dict(evidence.get("design_artifacts", {}) or {})
        design_figures: Dict[str, Dict[str, str]] = {}
        for key in ("system_function_diagram", "architecture_diagram", "er_diagram"):
            item = dict(artifacts.get(key, {}) or {})
            path = str(item.get("path") or item.get("image_path") or item.get("artifact_path") or "").strip()
            title = str(item.get("title") or item.get("caption") or "").strip()
            if path and title:
                design_figures[key] = {"path": path, "title": title}
        runtime_screenshots = []
        for raw in list(evidence.get("runtime_screenshots", []) or []):
            item = dict(raw or {}) if isinstance(raw, dict) else {}
            path = str(item.get("path") or item.get("screenshot_path") or "").strip()
            module = str(item.get("module") or item.get("module_name") or "").strip()
            if path and module:
                runtime_screenshots.append({"path": path, "module": module})
        test_cases = []
        for raw in list(evidence.get("test_cases", []) or []):
            item = dict(raw or {}) if isinstance(raw, dict) else {}
            test_cases.append({
                "id": str(item.get("id") or item.get("case_id") or item.get("测试编号") or "").strip(),
                "module": str(item.get("module") or item.get("module_name") or item.get("测试模块") or "").strip(),
                "environment": str(item.get("environment") or item.get("test_environment") or item.get("测试环境") or "").strip(),
                "steps": str(item.get("steps") or item.get("test_steps") or item.get("测试步骤") or "").strip(),
                "expected": str(item.get("expected") or item.get("expected_result") or item.get("预期结果") or "").strip(),
                "actual": str(item.get("actual") or item.get("actual_result") or item.get("实际结果") or "").strip(),
                "conclusion": str(item.get("conclusion") or item.get("result") or item.get("结论") or "").strip(),
            })
        return {
            "design_figures": design_figures,
            "runtime_screenshots": runtime_screenshots,
            "database_tables": list(artifacts.get("database_tables", []) or []),
            "test_cases": test_cases,
        }

    def _add_cs_design_figure(
        self,
        builder: DocxBuilder,
        figures: Mapping[str, Mapping[str, str]],
        key: str,
        inserted_keys: set[str],
        figure_number: int,
    ) -> int:
        item = dict(figures.get(key, {}) or {})
        if not item or key in inserted_keys:
            return figure_number
        title = str(item.get("title") or "").strip()
        builder.add_paragraph(f"{title}如图{figure_number}所示。")
        builder.add_figure(
            image_path=str(item.get("path") or ""),
            title=title,
            number=figure_number,
        )
        inserted_keys.add(key)
        return figure_number + 1

    def _add_chapter_content(
        self,
        builder: DocxBuilder,
        content: str,
        figures: list = None,
        tables: list = None,
        chapter_number: int = 1,
    ) -> None:
        """
        解析章节内容并添加到文档

        优化后的层级解析逻辑：
        - H2: "## ", "（一）", "(一)"
        - H3: "### ", "1. ", "1、", "1 ", "（1）" (如果被错误识别为顶级)
        - H4: "#### ", "（1）", "(1)"
        - 粗体: "**xxx**" -> 视作 H3 或 H4，取决于上下文，默认 H3
        """
        # 先应用内容过滤器
        content = ContentFilter.filter_content(content)
        content = ContentFilter.fix_title_numbering(content)

        # 构建图表查找字典
        figure_map = {}
        if figures:
            for fig in figures:
                figure_map[self._get_media_value(fig, 'number', 0)] = fig

        table_map = {}
        if tables:
            for table in tables:
                table_map[self._get_media_value(table, 'number', 0)] = table

        lines = content.strip().split('\n')
        current_paragraph = []
        last_visible_text = ""
        chapter_figure_index = 0
        chapter_table_index = 0

        for line in lines:
            line = line.strip()

            if not line:
                if current_paragraph:
                    last_visible_text = ' '.join(current_paragraph)
                    builder.add_paragraph(last_visible_text)
                    current_paragraph = []
                continue

            # 0. 检查图表占位符
            import re
            figure_match = re.match(r'^\[\[FIGURE_(\d+)\]\]$', line)
            if figure_match:
                if current_paragraph:
                    last_visible_text = ' '.join(current_paragraph)
                    builder.add_paragraph(last_visible_text)
                    current_paragraph = []

                fig_num = int(figure_match.group(1))
                if fig_num in figure_map:
                    fig_info = figure_map[fig_num]
                    image_path = self._get_media_value(fig_info, 'image_path')
                    if image_path:
                        chapter_figure_index += 1
                        caption_number = (
                            f"{chapter_number}-{chapter_figure_index}"
                            if bool(getattr(builder.profile, "figure_number_by_chapter", False))
                            else str(fig_num)
                        )
                        title = self._get_media_value(fig_info, 'title', '')
                        if not re.search(rf"图\s*{re.escape(caption_number)}(?:\D|$)", last_visible_text):
                            last_visible_text = f"{title}如图{caption_number}所示。"
                            builder.add_paragraph(last_visible_text)
                        builder.add_figure(
                            image_path=image_path,
                            title=title,
                            number=caption_number,
                            source=self._get_media_value(fig_info, 'source', '')
                        )
                continue

            table_match = re.match(r'^\[\[TABLE_(\d+)\]\]$', line)
            if table_match:
                if current_paragraph:
                    last_visible_text = ' '.join(current_paragraph)
                    builder.add_paragraph(last_visible_text)
                    current_paragraph = []

                table_num = int(table_match.group(1))
                if table_num in table_map:
                    table_info = table_map[table_num]
                    chapter_table_index += 1
                    caption_number = (
                        f"{chapter_number}-{chapter_table_index}"
                        if bool(getattr(builder.profile, "table_number_by_chapter", False))
                        else str(table_num)
                    )
                    title = self._get_media_value(table_info, 'title', '')
                    if not re.search(rf"表\s*{re.escape(caption_number)}(?:\D|$)", last_visible_text):
                        last_visible_text = f"{title}见表{caption_number}。"
                        builder.add_paragraph(last_visible_text)
                    builder.add_table(
                        title=title,
                        headers=self._get_media_value(table_info, 'headers', []) or [],
                        rows=self._get_media_value(table_info, 'rows', []) or [],
                        number=caption_number,
                        source=self._get_media_value(table_info, 'source', ''),
                    )
                continue

            # ---------------------------------------------------------
            # 核心修复：调整正则优先级，确保层级正确
            # ---------------------------------------------------------

            # 预处理：移除行首的 Markdown 加粗标记，避免干扰正则
            clean_line_for_check = line.replace('**', '').strip()

            # 1. 识别 H2 (二级标题)
            # 模式: "## 标题", "（一）标题"
            if line.startswith('## ') or re.match(r'^[（(][一二三四五六七八九十]+[)）]', clean_line_for_check):
                if current_paragraph:
                    builder.add_paragraph(' '.join(current_paragraph))
                    current_paragraph = []

                title_text = line
                if line.startswith('## '):
                    title_text = line[3:]
                else:
                    # 提取标题文本
                    m = re.match(r'^[（(][一二三四五六七八九十]+[)）](.+)$', clean_line_for_check)
                    if m:
                        title_text = m.group(1)
                    else:
                        title_text = clean_line_for_check

                builder.add_heading2(title_text.strip())
                continue

            # 2. 识别 H3 (三级标题)
            # 模式: "### 标题", "1. 标题", "1、标题"
            # 注意：排除 "1.5倍行距" 这种非标题
            is_h3 = False
            title_text = ""

            if line.startswith('### '):
                is_h3 = True
                title_text = line[4:]
            elif re.match(r'^(\d+)[.、]([^\d].+)$', clean_line_for_check):
                # 确保不是 "2023.5" 这种数字
                m = re.match(r'^(\d+)[.、]([^\d].+)$', clean_line_for_check)
                title_text = m.group(2)
                # 只有短文本才被视为标题
                if len(title_text) < 50:
                    is_h3 = True

            if is_h3:
                if current_paragraph:
                    builder.add_paragraph(' '.join(current_paragraph))
                    current_paragraph = []
                builder.add_heading3(title_text.strip())
                continue

            # 3. 识别 H4 (四级标题)
            # 模式: "#### 标题", "（1）标题"
            if line.startswith('#### ') or re.match(r'^[（(]\d+[)）]', clean_line_for_check):
                if current_paragraph:
                    builder.add_paragraph(' '.join(current_paragraph))
                    current_paragraph = []

                title_text = line
                if line.startswith('#### '):
                    title_text = line[5:]
                else:
                    m = re.match(r'^[（(]\d+[)）](.+)$', clean_line_for_check)
                    if m:
                        title_text = m.group(1)
                    else:
                        title_text = clean_line_for_check

                builder.add_heading4(title_text.strip())
                continue

            # 4. 处理独立行的粗体文本 (原逻辑错误地将其全部设为 H2)
            # 修正：将独立粗体视为 H3 (如果它看起来像个小标题)
            if re.match(r'^\*\*(.+)\*\*$', line) and len(line) < 40:
                if current_paragraph:
                    builder.add_paragraph(' '.join(current_paragraph))
                    current_paragraph = []

                title_text = re.match(r'^\*\*(.+)\*\*$', line).group(1).strip()
                # 降级为 H3，而不是 H2
                builder.add_heading3(title_text)
                continue

            # 5. 普通段落
            # 移除加粗标记，保持纯文本 (或者保留加粗? Word add_paragraph 支持 rich text 比较麻烦，这里先清理)
            # 如果需要保留行内加粗，需要更复杂的解析。DocxBuilder.add_paragraph 目前不支持行内样式解析。
            # 暂时清理 Markdown 标记以保持整洁
            clean_line = line.replace('**', '')
            current_paragraph.append(clean_line)

        # 处理最后一个段落
        if current_paragraph:
            builder.add_paragraph(' '.join(current_paragraph))


def quick_generate(
    topic: str,
    major: str,
    author: str = "",
    **kwargs
) -> Path:
    """
    快速生成论文

    Args:
        topic: 论文主题
        major: 专业
        author: 作者
        **kwargs: 其他配置

    Returns:
        生成的文件路径
    """
    thesis_config = ThesisConfig(
        title=topic,
        topic=topic,
        major=major,
        author=author,
        **kwargs
    )

    workflow = ThesisWorkflow()
    return workflow.generate_thesis(thesis_config)

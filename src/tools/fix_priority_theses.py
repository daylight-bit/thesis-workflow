"""LEGACY ONLY：历史批量修复脚本，不得作为正式交付入口。

正式生成、旧稿重建和导师修订必须走统一管线；真实导师意见修订优先使用
src/tools/run_safe_revision.py，并通过 UTF-8 metadata/spec 文件输入中文信息。
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence

import yaml
from docx import Document

from src.core.document_pipeline import build_cover_metadata_payload
from src.core.document_pipeline_models import RevisionRequest
from src.core.deliverable_finalizer import finalize_deliverable_docx
from src.core.document_verifier import (
    build_document_verification_report,
    write_document_verification_report,
)
from src.core.format_profiles import resolve_school_format_profile
from src.core.reference_compiler import normalize_reference_lines
from src.core.render_validator import validate_blank_numbered_pages
from src.core.style_lint import lint_thesis_style
from src.core.word_modifier import WordModifier
from src.core.workflow import ThesisConfig, ThesisWorkflow
from src.tools.rebuild_existing_thesis_docx import build_config_from_existing_docx
from src.utils.word_fields import best_effort_update_word_fields


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OFFICIAL_GUOKAI_FORMAT_DOCX = Path(
    r"F:\xwechat_files\wxid_4l2l13085fgc22_96f6\msg\file\2026-04\附件4：国家开放大学非学位毕业论文（设计）写作规范.docx"
)

WANG_HEADING_INTRO_OVERRIDES: Dict[str, str] = {
    "一、绪论": "围绕桂林市七星区小学生心理危机干预这一现实议题，本文先交代研究背景、研究意义、已有研究和研究方法，再为后文展开个案分析做好铺垫。",
    "二、相关概念与理论基础": "为避免后文讨论失焦，本章先对小学生心理危机、家校社协同等概念作出界定，并说明本文分析所依据的理论基础和研究框架。",
    "三、桂林市七星区家校社协同参与小学生心理危机干预的现状与存在的问题": "结合桂林市七星区学校、家庭与社区的实际做法，本章重点梳理心理危机干预的运行现状，并据此归纳协同过程中的现实堵点。",
    "四、对策建议": "前文已经呈现七星区家校社协同干预中的主要短板，本章据此从职责划分、队伍建设、跟踪评估和制度保障四个方面提出改进思路。",
    "五、结论与展望": "在前述分析基础上，本文对研究结论进行归纳，并对样本范围、资料获取和后续研究方向作出说明。",
}

YUAN_HEADING_INTRO_OVERRIDES: Dict[str, str] = {
    "一、绪论：广西平陆运河沿线水土保持研究的背景、意义与研究设计": "本章先说明平陆运河沿线开展水土保持研究的现实背景和研究价值，再交代文献基础、研究内容、研究方法及全文结构。",
    "（一）研究背景与意义": "平陆运河工程体量大、施工扰动强、生态约束多，决定了水土保持问题既关系工程推进，也关系沿线生态安全，本节据此说明选题背景和研究意义。",
    "（三）研究内容与方法": "围绕平陆运河沿线水土保持措施的应用问题，本文先明确研究内容，再说明支撑全文分析的具体研究方法。",
    "二、平陆运河工程概况与沿线生态环境特征": "要分析水土保持措施是否适配，必须先把工程区位、施工活动和沿线生态环境讲清楚，本章即围绕这一基础展开。",
    "三、平陆运河沿线水土保持的理论基础与研究评述": "本章从理论基础、核心概念和既有研究评述三个层面展开，为识别平陆运河沿线水土保持问题提供分析依据。",
    "（一）相关理论基础": "结合平陆运河沿线水土保持研究的需要，本文选取可持续发展、恢复生态学和生态产品价值转化等理论作为分析支撑。",
    "（二）核心概念界定": "为了统一后文的分析口径，本节对水利工程水土保持、弃渣堆存场和生态敏感区等核心概念作出界定。",
    "四、平陆运河沿线水土保持现状、问题及成因分析": "在工程概况和理论分析的基础上，本章进一步梳理平陆运河沿线水土保持的治理现状，并分析突出问题及其形成原因。",
    "五、平陆运河沿线水土保持优化对策与实施保障": "针对前文识别出的风险点和成因，本章从工程治理、生态修复和管理保障三个层面提出可落地的优化路径。",
    "（二）面向关键风险点的工程与生态治理对策": "围绕弃渣场防护、极端降雨应对和生态敏感区施工保护等关键环节，下面分别提出针对性的治理措施。",
    "（三）优化措施落地的实施路径与保障机制": "除了技术措施本身，水土保持成效还取决于价值转化、监测手段和责任落实，本节围绕这些保障条件展开。",
    "六、研究结论、存在局限与后续展望": "本章对全文研究结论进行归纳，同时说明本文的研究局限和后续仍需深入的问题。",
}

LUO_HEADING_INTRO_OVERRIDES: Dict[str, str] = {
    "一、绪论": "围绕数字政府建设背景下县域政务服务效能提升这一主题，本文先交代选题背景、研究意义与研究思路，再说明全文的分析路径。",
    "二、数字政府与政务服务效能提升的相关概念界定及理论基础": "为便于后文分析，本章先界定数字政府、政务服务效能和县域政务服务等概念，再说明文章所依据的理论基础和分析框架。",
    "（一）相关概念界定": "围绕研究主题，先把数字政府、政务服务效能和县域政务服务三个概念界定清楚，避免后文讨论出现口径混乱。",
    "（二）理论基础": "在概念界定的基础上，本文引入服务型政府理论、整体性治理理论和流程再造理论，为后续问题诊断和对策提出提供分析支撑。",
    "三、贺州市富川瑶族自治县政务服务体系建设概况与数字化运行现状": "本章把富川瑶族自治县政务服务体系放在数字政府建设进程中观察，先说明区域背景，再梳理当前运行状态及其阶段性变化。",
    "四、富川瑶族自治县政务服务效能提升中存在的主要问题及成因分析": "在现状梳理之后，本文进一步把富川瑶族自治县政务服务效能提升中的突出矛盾拆开分析，分别讨论问题表现及其形成原因。",
    "（一）主要问题": "结合前文现状观察，本节从线上线下衔接、部门协同、基层承接和数据反馈四个方面概括当前的主要问题。",
    "（二）成因分析": "上述问题并非孤立出现，而是与县域统筹、基层资源、流程再造和考核导向等因素相互交织，本节对此作进一步分析。",
    "五、数字政府建设背景下提升富川瑶族自治县政务服务效能的对策与实施保障": "针对前文归纳的问题与成因，本文从统筹协调、流程再造、基层承接、评价闭环和实施保障几个层面提出改进路径。",
    "（一）强化县域政务服务改革的统筹协调机制": "县域政务服务改革要真正提效，首先要把县乡村三级服务体系与跨部门协同机制理顺，本节围绕统筹协调展开。",
    "（二）深化流程再造与“一件事”集成办理": "流程是否真正简化，直接决定群众对改革成效的感受，本节重点讨论高频事项的流程重构和线上线下一体化规则。",
    "（三）提升基层承接能力与便民服务覆盖面": "县域政务服务的最终落点在基层，本节围绕乡镇承接能力和村级便民服务覆盖面提出改进措施。",
    "（四）健全数据共享、绩效评估与反馈闭环": "要让改革形成持续改进的机制，必须把数据共享、评价导向和问题整改真正串联起来，本节围绕这一点展开。",
    "六、结论与展望": "本章对全文分析所得结论作出归纳，并对研究仍存在的不足和未来可继续深化的方向进行说明。",
}


def _load_yaml(path: Path) -> Dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(payload, dict):
        raise ValueError(f"YAML 内容不是对象结构: {path}")
    return payload


def _clean_heading_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _next_versioned_docx_path(preferred_path: Path) -> Path:
    preferred_path = preferred_path.resolve()
    if not preferred_path.exists():
        return preferred_path

    stem = preferred_path.stem
    suffix = preferred_path.suffix
    match = re.search(r"_v(\d+)$", stem)
    if match:
        base_stem = stem[: match.start()]
        start_version = int(match.group(1)) + 1
    else:
        base_stem = stem
        start_version = 2

    for version in range(start_version, 1000):
        candidate = preferred_path.with_name(f"{base_stem}_v{version}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"无法为输出文件分配新版本号: {preferred_path}")


def _docx_candidate_score(path: Path) -> tuple[int, int, float]:
    name = path.name
    verification_exists = int(path.with_suffix(".verification.json").exists())
    final_like = int(("_终稿核验版_" in name) or ("_终稿_" in name) or ("modified_v" in name))
    return (verification_exists, final_like, path.stat().st_mtime)


def _find_docx(
    student_id: str,
    *,
    include_keywords: Sequence[str] | None = None,
    exclude_keywords: Sequence[str] | None = None,
) -> Path:
    include_keywords = [str(item) for item in (include_keywords or []) if str(item).strip()]
    exclude_keywords = [str(item) for item in (exclude_keywords or []) if str(item).strip()]

    candidates = list(PROJECT_ROOT.joinpath("output").rglob(f"*{student_id}*.docx"))
    for keyword in include_keywords:
        candidates = [path for path in candidates if keyword in path.name]
    for keyword in exclude_keywords:
        candidates = [path for path in candidates if keyword not in path.name]
    candidates = sorted(set(candidates), key=_docx_candidate_score, reverse=True)
    if not candidates:
        raise FileNotFoundError(f"未找到学号 {student_id} 对应的目标 Word 文件。")
    return candidates[0]


def _normalize_match_key(value: str) -> str:
    normalized = str(value or "").strip()
    normalized = re.sub(r"[\(（]开题报告[\)）](?:_\d+)?$", "", normalized)
    normalized = re.sub(r"_终稿核验版_v\d+$", "", normalized)
    normalized = re.sub(r"_终稿_\d{8,}_v\d+$", "", normalized)
    normalized = re.sub(r"_modified_v\d+$", "", normalized)
    return re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", normalized.lower())


def _find_best_matching_proposal_docx(student_id: str, thesis_title: str) -> Path:
    target_key = _normalize_match_key(thesis_title)
    candidates = [
        path
        for path in PROJECT_ROOT.joinpath("output").rglob(f"*{student_id}*.docx")
        if "开题报告" in path.name
    ]
    if not candidates:
        raise FileNotFoundError(f"未找到学号 {student_id} 对应的开题报告 Word。")

    def _score(path: Path) -> tuple[float, float]:
        candidate_key = _normalize_match_key(path.stem)
        if not candidate_key or not target_key:
            return (0.0, path.stat().st_mtime)
        if candidate_key in target_key or target_key in candidate_key:
            return (1.0, path.stat().st_mtime)
        return (SequenceMatcher(None, candidate_key, target_key).ratio(), path.stat().st_mtime)

    return sorted(candidates, key=_score, reverse=True)[0]


def _find_yuan_source() -> Path:
    candidates = sorted(PROJECT_ROOT.joinpath("output").rglob("*2445001250583*.docx"))
    preferred = [
        path
        for path in candidates
        if "开题报告" not in path.name and "advisor_revision" not in path.name and path.name.endswith("应用研究 .docx")
    ]
    if preferred:
        return preferred[0]

    fallback = [
        path
        for path in candidates
        if "开题报告" not in path.name and "advisor_revision" not in path.name
    ]
    if fallback:
        return fallback[0]
    raise FileNotFoundError("未找到原达鹏可用于重建的源稿。")


def _chunk_text_by_sentence(text: str, limit: int = 220) -> List[str]:
    sentence_parts = [
        part.strip()
        for part in re.split(r"(?<=[。！？；])", str(text or "").strip())
        if part.strip()
    ]
    normalized_units: List[str] = []
    for sentence in sentence_parts:
        if len(sentence) <= limit:
            normalized_units.append(sentence)
            continue

        clauses = [
            clause.strip()
            for clause in re.split(r"(?<=[，：])", sentence)
            if clause.strip()
        ]
        if not clauses:
            normalized_units.append(sentence)
            continue

        current = ""
        for clause in clauses:
            if not current:
                current = clause
                continue
            if len(current) + len(clause) <= limit:
                current += clause
            else:
                normalized_units.append(current.strip())
                current = clause
        if current:
            normalized_units.append(current.strip())

    chunks: List[str] = []
    current = ""
    for unit in normalized_units:
        if not current:
            current = unit
            continue
        if len(current) + len(unit) <= limit:
            current += unit
        else:
            chunks.append(current.strip())
            current = unit
    if current:
        chunks.append(current.strip())
    return [chunk for chunk in chunks if chunk]


def _replace_paragraph_text(modifier: WordModifier, paragraph, text: str) -> None:
    modifier._clear_paragraph_content_keep_format(paragraph)
    modifier._write_inline_text(paragraph, text)


def _replace_first_paragraph_containing(modifier: WordModifier, needle: str, replacement: str) -> bool:
    for paragraph in modifier.doc.paragraphs:
        if needle and needle in str(paragraph.text or ""):
            _replace_paragraph_text(modifier, paragraph, replacement)
            return True
    return False


def _replace_reference_lines(modifier: WordModifier, replacements: Mapping[int, str]) -> None:
    reference_heading_index = modifier._find_reference_heading_index()
    if reference_heading_index is None:
        raise RuntimeError("未找到参考文献标题，无法替换参考文献条目。")

    for paragraph in modifier.doc.paragraphs[reference_heading_index + 1 :]:
        text = str(paragraph.text or "").strip()
        if not text:
            continue
        if modifier._looks_like_heading(text):
            break
        match = re.match(r"^\[(\d+)\]", text)
        if not match:
            continue
        index = int(match.group(1))
        if index not in replacements:
            continue
        _replace_paragraph_text(modifier, paragraph, replacements[index])


def _split_long_body_paragraphs(modifier: WordModifier, *, max_len: int = 260, chunk_limit: int = 220) -> int:
    inserted_count = 0
    for paragraph in list(modifier._collect_body_paragraphs()):
        text = str(paragraph.text or "").strip()
        if not text or len(text) <= max_len:
            continue
        if modifier._looks_like_heading(text):
            continue
        chunks = _chunk_text_by_sentence(text, limit=chunk_limit)
        if len(chunks) <= 1:
            continue

        style = paragraph.style
        _replace_paragraph_text(modifier, paragraph, chunks[0])
        if style is not None:
            paragraph.style = style

        current = paragraph
        for chunk in chunks[1:]:
            current = modifier._insert_paragraph_after(current, chunk, style=style)
            inserted_count += 1
    return inserted_count


def _build_style_lint_report(
    thesis_config: ThesisConfig,
    style_anchor: Mapping[str, object],
    chapter_rules: Mapping[str, Mapping[str, object]] | None = None,
) -> Dict[str, object]:
    chapter_reports: Dict[str, Dict[str, object]] = {}
    issues: List[Dict[str, object]] = []
    for chapter in thesis_config.chapters or []:
        title = str((chapter or {}).get("title", "") or "").strip()
        if not title:
            continue
        content = str((thesis_config.sections or {}).get(title, "") or "").strip()
        if not content:
            continue
        rule = dict((chapter_rules or {}).get(title, {}) or {})
        report = lint_thesis_style(
            content,
            style_anchor,
            protected_phrases=rule.get("protected_phrases"),
            required_context_terms=rule.get("required_context_terms"),
        ).to_dict()
        chapter_reports[title] = report
        for item in report.get("issues", []) or []:
            issue_payload = dict(item)
            issue_payload.setdefault("chapter", title)
            issues.append(issue_payload)
    return {
        "passed": all(bool(item.get("passed", False)) for item in chapter_reports.values()) if chapter_reports else True,
        "issue_count": len(issues),
        "issues": issues,
        "chapter_count": len(chapter_reports),
        "chapters": chapter_reports,
        "source": "manual_rebuild",
    }


def _apply_section_overrides(thesis_config: ThesisConfig, overrides: Mapping[str, str]) -> List[str]:
    applied_titles: List[str] = []
    if not overrides:
        return applied_titles
    updated_sections = dict(thesis_config.sections or {})
    for title, content in overrides.items():
        normalized_title = str(title or "").strip()
        normalized_content = str(content or "").strip()
        if not normalized_title or not normalized_content:
            continue
        if normalized_title not in updated_sections:
            continue
        updated_sections[normalized_title] = _rewrite_section_text_for_build(
            normalized_content,
            max_len=240,
            chunk_limit=200,
        )
        applied_titles.append(normalized_title)
    thesis_config.sections = updated_sections
    return applied_titles


def _build_humanization_report(
    *,
    original_sections: Mapping[str, str],
    rewritten_sections: Mapping[str, str],
    chapter_rules: Mapping[str, Mapping[str, object]] | None = None,
) -> Dict[str, object]:
    details: List[Dict[str, object]] = []
    removed_redline_total = 0
    for title, rewritten_content in rewritten_sections.items():
        original_content = str((original_sections or {}).get(title, "") or "").strip()
        if not original_content or not str(rewritten_content or "").strip():
            continue
        rule = dict((chapter_rules or {}).get(title, {}) or {})
        before = lint_thesis_style(
            original_content,
            protected_phrases=rule.get("protected_phrases"),
            required_context_terms=rule.get("required_context_terms"),
        ).to_dict()
        after = lint_thesis_style(
            rewritten_content,
            protected_phrases=rule.get("protected_phrases"),
            required_context_terms=rule.get("required_context_terms"),
        ).to_dict()
        before_redlines = [
            item for item in (before.get("issues", []) or [])
            if item.get("issue_type") in {"ai_redline_phrase", "meta_narration_opening"}
        ]
        after_redlines = [
            item for item in (after.get("issues", []) or [])
            if item.get("issue_type") in {"ai_redline_phrase", "meta_narration_opening"}
        ]
        removed_redline_total += max(0, len(before_redlines) - len(after_redlines))
        details.append(
            {
                "title": title,
                "before_issue_count": int(before.get("issue_count", 0) or 0),
                "after_issue_count": int(after.get("issue_count", 0) or 0),
                "before_redline_count": len(before_redlines),
                "after_redline_count": len(after_redlines),
            }
        )
    return {
        "available": True,
        "rewritten_section_count": len(details),
        "removed_redline_count": removed_redline_total,
        "rewritten_sections": details,
        "strategy": "按开题逐章重写，优先删除桥接句、模板导语和泛化分析。",
    }


def _write_humanization_report(artifact_dir: Path, payload: Mapping[str, object]) -> Path:
    report_path = artifact_dir / "humanization_report.json"
    report_path.write_text(
        json.dumps(dict(payload or {}), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report_path


def _write_render_validation(output_path: Path, render_validation_path: Path) -> Dict[str, object]:
    validation = validate_blank_numbered_pages(output_path)
    payload = {
        "available": validation.available,
        "passed": validation.passed,
        "message": validation.message,
        "page_metrics": validation.page_metrics,
    }
    render_validation_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return payload


def _patch_legacy_guokai_cover(docx_path: Path, cover_metadata: Mapping[str, str], education_level: str = "本科") -> bool:
    """矫正旧版国开封面 26 个文本节点的字段映射。"""
    document = Document(str(docx_path))
    if not document.tables:
        return False
    text_nodes = list(document.tables[0]._tbl.xpath(".//w:t"))
    if len(text_nodes) != 26:
        return False

    college_display = (
        str(cover_metadata.get("college", "") or "").strip()
        or str(cover_metadata.get("branch_school", "") or "").strip()
    )
    replacements = {
        0: str(cover_metadata.get("school_name", "") or "国家开放大学"),
        4: str(cover_metadata.get("thesis_title", "") or ""),
        10: str(cover_metadata.get("student_name", "") or ""),
        12: str(education_level or "本科"),
        14: str(cover_metadata.get("student_id", "") or ""),
        16: college_display,
        18: str(cover_metadata.get("major", "") or ""),
        21: college_display,
        23: str(cover_metadata.get("advisor", "") or ""),
        25: str(cover_metadata.get("learning_center", "") or ""),
    }
    for index, value in replacements.items():
        text_nodes[index].text = value
    document.save(str(docx_path))
    best_effort_update_word_fields(docx_path)
    return True


def _rewrite_section_text_for_build(text: str, *, max_len: int = 260, chunk_limit: int = 220) -> str:
    """将 case YAML 中过长正文段落拆分为更自然的段落，保留标题和图表标记。"""
    lines = [str(line or "").rstrip() for line in str(text or "").splitlines()]
    blocks: List[str] = []
    current_paragraph: List[str] = []

    def flush_paragraph() -> None:
        if not current_paragraph:
            return
        compact = " ".join(part.strip() for part in current_paragraph if part.strip()).strip()
        if compact:
            blocks.append(compact)
        current_paragraph.clear()

    special_line_pattern = re.compile(
        r"^(?:#{1,6}\s+|[一二三四五六七八九十]+、|\d+、|[（(][一二三四五六七八九十0-9]+[）)]|表\d|数据来源[:：]|注[:：])"
    )

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            flush_paragraph()
            continue
        if line.startswith("<!--TABLE_REQ:") or line.startswith("<!--FIGURE_REQ:") or special_line_pattern.match(line):
            flush_paragraph()
            blocks.append(line)
            continue
        current_paragraph.append(line)
    flush_paragraph()

    rewritten_blocks: List[str] = []
    for block in blocks:
        if (
            block.startswith("<!--TABLE_REQ:")
            or block.startswith("<!--FIGURE_REQ:")
            or special_line_pattern.match(block)
        ):
            rewritten_blocks.append(block)
            continue
        if len(block) <= max_len:
            rewritten_blocks.append(block)
            continue
        rewritten_blocks.extend(_chunk_text_by_sentence(block, limit=chunk_limit))
    return "\n\n".join(rewritten_blocks).strip()


def _split_markdown_level2_blocks(text: str) -> Dict[str, str]:
    blocks: Dict[str, List[str]] = {}
    current_title = ""
    current_lines: List[str] = []

    def flush() -> None:
        nonlocal current_title, current_lines
        if not current_title:
            current_lines = []
            return
        blocks[current_title] = [line.rstrip() for line in current_lines]
        current_lines = []

    for raw_line in str(text or "").splitlines():
        line = raw_line.rstrip()
        match = re.match(r"^##\s+(.+?)\s*$", line)
        if match:
            flush()
            current_title = _clean_heading_text(match.group(1))
            continue
        if current_title:
            current_lines.append(line)
    flush()
    return {
        title: "\n".join(lines).strip()
        for title, lines in blocks.items()
        if title.strip()
    }


def _compose_markdown_section(blocks: Sequence[tuple[str, str]]) -> str:
    parts: List[str] = []
    for title, body in blocks:
        heading = _clean_heading_text(title)
        content = str(body or "").strip()
        if not heading or not content:
            continue
        parts.append(f"## {heading}")
        parts.append(content)
    return "\n\n".join(parts).strip()


def _as_level3_block(title: str, body: str) -> str:
    clean_title = _clean_heading_text(title)
    clean_body = str(body or "").strip()
    if not clean_title:
        return clean_body
    if not clean_body:
        return f"### {clean_title}"
    return f"### {clean_title}\n\n{clean_body}"


def _load_thesis_assistant():
    from thesis_assistant import ThesisAssistant

    return ThesisAssistant()


def _find_yuan_proposal_docx() -> Path:
    dataset_root = Path(r"F:\Data Set")
    preferred = sorted(dataset_root.glob("*2445001250583* (1).docx"))
    if preferred:
        return preferred[0].resolve()

    fallbacks = sorted(dataset_root.glob("*2445001250583*.docx"))
    if fallbacks:
        return fallbacks[0].resolve()
    raise FileNotFoundError("未找到原达鹏对应的开题报告 Word。")


def _find_yuan_reference_source() -> Path:
    preferred_names = [
        "*2445001250583*_终稿核验版_v3.docx",
        "*2445001250583*_终稿核验版_v2.docx",
        "*2445001250583*_终稿核验版_v1.docx",
    ]
    for pattern in preferred_names:
        matches = sorted(PROJECT_ROOT.joinpath("output").rglob(pattern))
        if matches:
            return matches[0].resolve()
    return _find_yuan_source().resolve()


def _get_required_block(blocks: Mapping[str, str], title: str) -> str:
    normalized_target = _clean_heading_text(title)
    for key, value in (blocks or {}).items():
        if _clean_heading_text(key) == normalized_target:
            content = str(value or "").strip()
            if content:
                return content
    raise KeyError(f"未找到二级标题块：{title}")


def _load_yuan_metadata() -> Dict[str, str]:
    payload = _load_yaml(PROJECT_ROOT / "configs" / "yuan_dapeng_pinglu_student.yaml")
    student = dict(payload.get("student", {}) or {})
    task = dict(payload.get("task", {}) or {})
    supervisor = str(student.get("supervisor", "") or "").strip() or "卢先程"
    return {
        "school_name": str(student.get("school", "") or "国家开放大学"),
        "branch_school": str(student.get("branch_school", "") or ""),
        "learning_center": str(student.get("learning_center", "") or ""),
        "student_name": str(student.get("name", "") or ""),
        "student_id": str(student.get("student_id", "") or ""),
        "major": str(student.get("major", "") or ""),
        "education_level": str(student.get("education_level", "") or "本科"),
        "degree_type": str(student.get("is_degree", "") or "非学位"),
        "supervisor": supervisor,
        "thesis_title": str(task.get("topic", "") or ""),
    }


def _build_yuan_abstract() -> str:
    return (
        "平陆运河建设跨越航道开挖、枢纽施工、弃渣堆存和生态敏感区保护等多重场景，"
        "施工扰动强、沿线治理点位分散，水土保持成效直接关系工程安全与区域生态稳定。"
        "本文以广西平陆运河沿线水土保持措施在水利工程建设中的应用为对象，依据公开资料、现有研究和工程实践信息，"
        "围绕工程区位、施工活动特征、沿线生态条件和水土保持实施情况展开分析。"
        "在梳理相关理论和研究成果的基础上，归纳出弃渣场动态防护衔接不足、极端降雨条件下排水体系承压明显、"
        "生态敏感区施工保护要求高等问题，并从自然条件、施工组织、管理协同和监测保障等方面分析成因。"
        "结合平陆运河建设实际，文章提出源头预防、分区治理、工程措施与生态修复并重、数字化监测和责任闭环同步推进等优化建议。"
        "研究认为，平陆运河沿线水土保持应当贯穿施工组织全过程，既要守住工程安全底线，也要兼顾沿线生态环境的持续修复与长效管理。"
    )


def _build_yuan_config_from_proposal_docx(proposal_docx_path: str | Path = "") -> tuple[ThesisConfig, Path, Path]:
    proposal_path = (
        Path(proposal_docx_path).expanduser().resolve()
        if str(proposal_docx_path or "").strip()
        else _find_yuan_proposal_docx()
    )
    assistant = _load_thesis_assistant()
    proposal_data = assistant._read_proposal_docx(str(proposal_path))
    outline_text = str(proposal_data.get("thesis_outline", "") or "").strip()
    if not outline_text:
        raise ValueError(f"开题报告缺少论文提纲：{proposal_path}")
    assistant._extract_chapters_from_outline(outline_text)

    metadata = _load_yuan_metadata()
    source_path = _find_yuan_reference_source()
    source_config, _ = build_config_from_existing_docx(source_path, school_profile="guokai_default")

    chapter_sources: Dict[str, str] = {}
    for chapter in source_config.chapters or []:
        title = _clean_heading_text(str((chapter or {}).get("title", "") or ""))
        content = str((source_config.sections or {}).get(str((chapter or {}).get("title", "") or ""), "") or "").strip()
        if not title or not content or re.search(r"\s\d+$", title):
            continue
        chapter_sources[title] = content

    intro_blocks = _split_markdown_level2_blocks(chapter_sources["绪论"])
    theory_blocks = _split_markdown_level2_blocks(chapter_sources["平陆运河沿线水土保持的理论基础与研究评述"])
    overview_blocks = _split_markdown_level2_blocks(chapter_sources["平陆运河工程概况与沿线生态环境特征"])
    current_blocks = _split_markdown_level2_blocks(chapter_sources["平陆运河沿线水土保持现状、问题及成因分析"])
    strategy_blocks = _split_markdown_level2_blocks(chapter_sources["平陆运河沿线水土保持优化对策与实施保障"])
    conclusion_blocks = _split_markdown_level2_blocks(chapter_sources["研究结论、存在局限与后续展望"])

    current_status_body = "\n\n".join(
        [
            _as_level3_block("工程区位、建设目标与综合功能", _get_required_block(overview_blocks, "工程区位、建设目标与综合功能")),
            _as_level3_block("工程组成、施工内容与土石方活动特征", _get_required_block(overview_blocks, "工程组成、施工内容与土石方活动特征")),
            _as_level3_block("沿线生态环境条件与水土保持重点部位", _get_required_block(overview_blocks, "沿线生态环境条件与水土保持重点部位")),
            _as_level3_block("沿线水土保持现状与阶段性治理成效", _get_required_block(current_blocks, "沿线水土保持现状与阶段性治理成效")),
        ]
    ).strip()
    current_summary = (
        "综合来看，平陆运河沿线水土保持并非单一的施工配套事项，而是与工程组织、气候条件、生态保护边界和现场管理能力同步联动的系统工作。"
        "只有把工程概况、沿线环境特征和阶段性治理成效放在同一分析框架下，后续问题识别和对策设计才具备现实针对性。"
    )
    strategy_summary = (
        "上述对策的核心不在于单项技术叠加，而在于把源头预防、过程控制、末端修复和责任落实贯通起来。"
        "对平陆运河这类长距离、大扰动、强约束的重大水利工程而言，只有形成全过程、分区化、可追踪的治理链条，"
        "水土保持措施才能真正落到现场并持续见效。"
    )

    sections = {
        "绪论": _compose_markdown_section(
            [
                ("（一）研究背景与意义", _get_required_block(intro_blocks, "研究背景与意义")),
                ("（二）研究现状综述", _get_required_block(intro_blocks, "研究现状综述")),
                ("（三）研究内容与方法", _get_required_block(intro_blocks, "研究内容与方法")),
                ("（四）论文结构安排", _get_required_block(intro_blocks, "论文总体结构安排")),
            ]
        ),
        "理论基础与文献综述": _compose_markdown_section(
            [
                ("（一）相关理论基础", _get_required_block(theory_blocks, "相关理论基础")),
                ("（二）核心概念界定", _get_required_block(theory_blocks, "核心概念界定")),
                ("（三）文献综述与评价", _get_required_block(theory_blocks, "现有研究成果与不足评述")),
                ("（四）理论框架构建", _get_required_block(theory_blocks, "问题识别与响应分析框架")),
            ]
        ),
        "现状与问题分析": _compose_markdown_section(
            [
                ("（一）现状描述与数据", current_status_body),
                ("（二）主要问题识别", _get_required_block(current_blocks, "施工期水土保持的突出问题识别")),
                ("（三）问题成因分析", _get_required_block(current_blocks, "问题形成的自然与管理成因")),
                ("（四）小结", current_summary),
            ]
        ),
        "对策建议": _compose_markdown_section(
            [
                ("（一）总体思路与原则", _get_required_block(strategy_blocks, "优化水土保持措施的总体思路与基本原则")),
                ("（二）具体对策建议", _get_required_block(strategy_blocks, "面向关键风险点的工程与生态治理对策")),
                ("（三）实施路径与保障", _get_required_block(strategy_blocks, "优化措施落地的实施路径与保障机制")),
                ("（四）小结", strategy_summary),
            ]
        ),
        "结论": _compose_markdown_section(
            [
                ("（一）研究结论", _get_required_block(conclusion_blocks, "研究结论")),
                ("（二）研究创新点", _get_required_block(conclusion_blocks, "研究创新点")),
                ("（三）研究局限与展望", _get_required_block(conclusion_blocks, "研究局限与展望")),
            ]
        ),
    }

    thesis_config = ThesisConfig(
        title=metadata["thesis_title"] or str(proposal_data.get("thesis_title", "") or ""),
        topic=metadata["thesis_title"] or str(proposal_data.get("thesis_title", "") or ""),
        major=metadata["major"] or str(proposal_data.get("major", "") or ""),
        author=metadata["student_name"] or str(proposal_data.get("student_name", "") or ""),
        student_id=metadata["student_id"] or str(proposal_data.get("student_id", "") or ""),
        supervisor=metadata["supervisor"],
        college=metadata["branch_school"],
        chapters=[dict(item) for item in (assistant.state.chapters or [])],
        outline=outline_text,
        abstract_cn=_build_yuan_abstract(),
        keywords_cn=["平陆运河", "水土保持", "水利工程", "生态保护", "实施保障"],
        sections=sections,
        references=[str(item or "").strip() for item in (source_config.references or []) if str(item or "").strip()],
        school_profile="guokai_default",
        proposal_context=json.dumps(
            {
                "proposal_docx_path": str(proposal_path),
                "thesis_title": str(proposal_data.get("thesis_title", "") or ""),
                "research_background": str(proposal_data.get("research_background", "") or ""),
                "research_purpose": str(proposal_data.get("research_purpose", "") or ""),
                "research_content": str(proposal_data.get("research_content", "") or ""),
                "research_methods": str(proposal_data.get("research_methods", "") or ""),
                "thesis_outline": outline_text,
            },
            ensure_ascii=False,
        ),
    )
    setattr(thesis_config, "branch_school", metadata["branch_school"])
    setattr(thesis_config, "learning_center", metadata["learning_center"])
    setattr(thesis_config, "education_level", metadata["education_level"])
    setattr(thesis_config, "degree_type", metadata["degree_type"])
    setattr(thesis_config, "is_degree", False)
    thesis_config.sections = {
        title: _rewrite_section_text_for_build(content, max_len=240, chunk_limit=200)
        for title, content in sections.items()
    }
    return thesis_config, proposal_path, source_path


def _finalize_manual_build(
    thesis_config: ThesisConfig,
    *,
    output_path: Path,
    stage_summary: Mapping[str, Mapping[str, object]] | None = None,
    heading_intro_overrides: Mapping[str, str] | None = None,
    proposal_docx_path: str | Path = "",
    chapter_rules: Mapping[str, Mapping[str, object]] | None = None,
    humanization_report: Mapping[str, object] | None = None,
) -> Dict[str, object]:
    workflow = ThesisWorkflow(init_generator=False)
    profile = resolve_school_format_profile(thesis_config.school_profile)

    style_anchor = workflow._load_style_anchor(profile)
    thesis_config.style_anchor = style_anchor or {}
    thesis_config.style_lint_report = _build_style_lint_report(
        thesis_config,
        thesis_config.style_anchor,
        chapter_rules=chapter_rules,
    )

    normalized_references, pool_result = normalize_reference_lines(
        thesis_config.references or [],
        recent_years_window=int(getattr(profile, "references_recent_years_window", 5) or 5),
    )
    thesis_config.references = normalized_references
    thesis_config.reference_pool_summary = pool_result.to_dict()

    generated_path = workflow._build_document(thesis_config, output_path=output_path)
    cover_metadata = build_cover_metadata_payload(profile=profile, thesis_config=thesis_config)
    _patch_legacy_guokai_cover(
        generated_path,
        cover_metadata,
        education_level=str(getattr(thesis_config, "education_level", "") or "本科"),
    )
    finalization_report = finalize_deliverable_docx(
        generated_path,
        school_profile=profile,
        cover_metadata=cover_metadata,
        thesis_title=thesis_config.title,
        proposal_docx_path=proposal_docx_path,
        heading_intro_overrides=heading_intro_overrides,
    )
    thesis_config.render_validation = _write_render_validation(
        generated_path,
        workflow._artifact_dir_for_output(generated_path) / "render_validation.json",
    )
    verification_report = build_document_verification_report(
        generated_path,
        student_name=thesis_config.author,
        thesis_title=thesis_config.title,
        chapter_titles=[str((item or {}).get("title", "") or "").strip() for item in (thesis_config.chapters or [])],
        qualified_reference_count=len(thesis_config.references or []),
        abstract_source="manual_rebuild",
        include_summary_consistency=False,
        school_profile=profile,
        cover_metadata=cover_metadata,
        style_lint_report=thesis_config.style_lint_report,
        enforce_reference_only_cited=bool(
            dict(getattr(profile, "reference_policy", {}) or {}).get("require_cited_only", True)
        ),
        finalization_report=finalization_report,
        render_validation=thesis_config.render_validation,
        layout_template_info=thesis_config.layout_template_info,
    )
    thesis_config.docx_verification = verification_report

    stages = dict(stage_summary or {})
    stages.setdefault("document", {"status": "success", "thesis_path": str(generated_path)})
    stages.setdefault(
        "verification",
        {
            "status": "success" if verification_report.get("overall_result") == "PASS" else "failed",
            "overall_result": verification_report.get("overall_result", ""),
        },
    )
    thesis_config.run_summary = workflow._build_generation_run_summary(
        thesis_config=thesis_config,
        output_path=generated_path,
        stage_summary=stages,
    )
    artifact_paths = workflow._write_generation_artifacts(
        thesis_config=thesis_config,
        output_path=generated_path,
        stage_summary=stages,
    )
    humanization_report_path = ""
    if humanization_report:
        humanization_report_path = str(
            _write_humanization_report(
                Path(artifact_paths["run_summary_path"]).parent,
                humanization_report,
            )
        )
    write_document_verification_report(verification_report, Path(artifact_paths["docx_verification_path"]))
    write_document_verification_report(verification_report, generated_path.with_suffix(".verification.json"))

    render_payload = thesis_config.render_validation

    return {
        "output_path": str(generated_path),
        "verification_path": str(generated_path.with_suffix(".verification.json")),
        "artifact_paths": artifact_paths,
        "overall_result": verification_report.get("overall_result", ""),
        "style_lint_passed": bool(thesis_config.style_lint_report.get("passed", False)),
        "render_validation_passed": bool(render_payload.get("passed", False)),
        "humanization_report_path": humanization_report_path,
    }


def _load_wang_metadata() -> Dict[str, str]:
    payload = _load_yaml(PROJECT_ROOT / "configs" / "wang_shuhang_qixing_student.yaml")
    student = dict(payload.get("student", {}) or {})
    task = dict(payload.get("task", {}) or {})
    return {
        "school_name": str(student.get("school", "") or ""),
        "branch_school": str(student.get("branch_school", "") or ""),
        "college": str(student.get("branch_school", "") or ""),
        "learning_center": str(student.get("learning_center", "") or ""),
        "student_name": str(student.get("name", "") or ""),
        "student_id": str(student.get("student_id", "") or ""),
        "major": str(student.get("major", "") or ""),
        "thesis_title": str(task.get("topic", "") or ""),
        "advisor": str(student.get("supervisor", "") or ""),
    }


def fix_wang_shuhang() -> Dict[str, object]:
    source = _find_docx(
        "2445001250550",
        include_keywords=["modified_v4"],
        exclude_keywords=["modified_v4_modified", "_终稿核验版"],
    )
    metadata = _load_wang_metadata()
    proposal_docx = _find_best_matching_proposal_docx(
        metadata["student_id"],
        metadata["thesis_title"],
    )
    modifier = WordModifier(str(source), school_profile="guokai_default")

    modifier.apply_instruction("全文按国家开放大学非学位论文格式统一排版")
    modifier.apply_instruction("正文引用保持右上角上标格式")
    modifier.apply_instruction("参考文献另起一页并规范排版")

    inserted_count = _split_long_body_paragraphs(modifier, max_len=260, chunk_limit=220)

    replacements = {
        1: "[1] 教育部等十七部门. 关于印发《全面加强和改进新时代学生心理健康工作专项行动计划（2023—2025年）》的通知[Z]. 北京: 教育部, 2023.",
        6: "[6] 戴斌荣, 杜思佳, 邱慧燕, 等. 中小学生心理健康问题家校协同预防的现状及对策[J]. 教育理论与实践, 2024, 44(10): 23-29.",
        10: "[10] 陈鹏, 蔡超群. 多系统协同，打造学生心理健康教育的区域名片[J]. 中小学管理, 2024(6): 40-43.",
        12: "[12] 彭敏, 黄莹. 家校社协同推进青少年心理健康教育：问题审视与纾解路径——基于互动仪式链理论的分析[J]. 当代教育论坛, 2023(6): 96-104.",
    }
    _replace_reference_lines(modifier, replacements)
    modifier._normalize_reference_section()
    modifier._ensure_reference_heading_new_page()
    modifier._normalize_body_layout()
    modifier._normalize_body_citation_superscript()
    _replace_first_paragraph_containing(
        modifier,
        "本部分围绕相关概念与理论基础展开",
        "本章先界定核心概念，再说明生态系统理论和协同治理理论，并交代后文分析所依据的框架。",
    )
    _replace_first_paragraph_containing(
        modifier,
        "本部分围绕桂林市七星区家校社协同参与小学生心理危机干预的现状与存在的问题展开",
        "本章结合桂林市七星区的学校、家庭和社区实践，梳理协同干预的运行现状，并归纳当前推进过程中的主要堵点。",
    )
    _replace_first_paragraph_containing(
        modifier,
        "本部分围绕对策建议展开",
        "针对前文识别出的协同短板，本章从联动机制、专业队伍、跟踪评估和制度保障四个方面提出改进思路。",
    )
    _replace_first_paragraph_containing(
        modifier,
        "本部分围绕结论与展望展开",
        "本章概括全文结论，并说明研究样本、资料获取与后续研究仍需继续完善的方面。",
    )

    request = RevisionRequest(
        source_docx=str(source),
        school_profile="guokai_default",
        instruction_text=(
            "1. 注意论文格式，正文首行缩进规范；\n"
            "2. 正文引用内容在具体引用处使用右上角上标；\n"
            "3. 将参考文献更新为近五年文献，并拆分过长段落。"
        ),
        revision_type="content_and_format",
        metadata={
            **metadata,
            "output_dir": str(PROJECT_ROOT / "output" / metadata["student_name"]),
            "output_stem": (
                "2445001250550_王书航_小学教育_家校社协同视角下小学生心理危机干预的实践逻辑研究_基于桂林市七星区的个案考察_终稿核验版"
            ),
            "format_requirement_docx": str(OFFICIAL_GUOKAI_FORMAT_DOCX) if OFFICIAL_GUOKAI_FORMAT_DOCX.exists() else "",
            "proposal_docx_path": str(proposal_docx),
        },
    )
    result = modifier.save_revision_result(request, verify=True)
    render_payload = json.loads(
        Path(result.artifact_paths["render_validation_path"]).read_text(encoding="utf-8")
    )

    return {
        "student_name": metadata["student_name"],
        "source_path": str(source),
        "output_path": result.output_path,
        "verification_path": result.verification_path,
        "artifact_paths": result.artifact_paths,
        "overall_result": result.overall_result,
        "render_validation": render_payload,
        "paragraph_inserted_count": inserted_count,
        "proposal_docx_path": str(proposal_docx),
    }


def _rename_titles_and_sections(thesis_config: ThesisConfig, mapping: Mapping[str, str]) -> None:
    new_chapters: List[Dict[str, object]] = []
    new_sections: Dict[str, str] = {}
    for chapter in thesis_config.chapters or []:
        original_title = str((chapter or {}).get("title", "") or "").strip()
        if not original_title:
            continue
        new_title = str(mapping.get(original_title, original_title))
        chapter_payload = dict(chapter or {})
        chapter_payload["title"] = new_title
        new_chapters.append(chapter_payload)
        new_sections[new_title] = str((thesis_config.sections or {}).get(original_title, "") or "")
    thesis_config.chapters = new_chapters
    thesis_config.sections = new_sections


def rebuild_yuan_dapeng() -> Dict[str, object]:
    thesis_config, proposal_path, source = _build_yuan_config_from_proposal_docx()

    target = _next_versioned_docx_path(source.parent / (
        "2445001250583_原达鹏_水利水电工程_广西平陆运河沿线水土保持措施在水利工程建设中的应用研究_终稿核验版_v1.docx"
    ))
    summary = _finalize_manual_build(
        thesis_config,
        output_path=target,
        stage_summary={
            "proposal_docx": {
                "status": "success",
                "source_docx": str(proposal_path),
                "note": "按开题报告提纲重组为五章结构",
            },
            "source_rebuild": {
                "status": "success",
                "source_docx": str(source),
                "note": "复用既有正文素材并按开题报告重组",
            },
        },
        heading_intro_overrides=None,
        proposal_docx_path=proposal_path,
    )
    summary["student_name"] = thesis_config.author
    summary["source_path"] = str(source)
    summary["proposal_docx_path"] = str(proposal_path)
    return summary


def _flatten_reference_line(item: object) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, Mapping):
        values = list(item.items())
        if len(values) == 1:
            left, right = values[0]
            return f"{str(left).strip()}: {str(right).strip()}".strip()
        return " ".join(f"{str(key).strip()}: {str(value).strip()}" for key, value in values if str(key).strip())
    return str(item or "").strip()


def _build_luo_config_from_case() -> ThesisConfig:
    payload = _load_yaml(PROJECT_ROOT / "configs" / "luo_yongliang_case.yaml")
    metadata = dict(payload.get("metadata", {}) or {})
    thesis = dict(payload.get("thesis", {}) or {})
    case = dict(payload.get("case", {}) or {})

    thesis_config = ThesisConfig(
        title=str(metadata.get("thesis_title", "") or ""),
        topic=str(metadata.get("thesis_title", "") or ""),
        major=str(metadata.get("major", "") or ""),
        author=str(metadata.get("student_name", "") or ""),
        student_id=str(metadata.get("student_id", "") or ""),
        supervisor=str(metadata.get("advisor", "") or ""),
        college=str(metadata.get("branch_school", "") or ""),
        chapters=[{"title": str(item.get("title", "") or "")} for item in (thesis.get("chapters", []) or [])],
        abstract_cn=str(thesis.get("abstract_cn", "") or ""),
        keywords_cn=[str(item or "").strip() for item in (thesis.get("keywords_cn", []) or []) if str(item or "").strip()],
        sections={str(key): str(value or "") for key, value in dict(thesis.get("sections", {}) or {}).items()},
        references=[_flatten_reference_line(item) for item in (thesis.get("references", []) or [])],
        school_profile=str(case.get("school_profile", "guokai_default") or "guokai_default"),
    )
    setattr(thesis_config, "branch_school", str(metadata.get("branch_school", "") or ""))
    setattr(thesis_config, "learning_center", str(metadata.get("learning_center", "") or ""))
    setattr(thesis_config, "education_level", str(metadata.get("education_level", "") or "本科"))
    setattr(thesis_config, "degree_type", str(metadata.get("degree_type", "") or "非学位"))
    setattr(thesis_config, "is_degree", bool(metadata.get("is_degree", False)))
    thesis_config.sections = {
        title: _rewrite_section_text_for_build(content)
        for title, content in (thesis_config.sections or {}).items()
    }
    return thesis_config


def _build_luo_chapter_rules() -> Dict[str, Dict[str, object]]:
    case_terms = ["富川瑶族自治县", "县域政务服务", "数字政府"]
    return {
        "绪论": {
            "required_context_terms": ["富川瑶族自治县", "政务服务"],
            "protected_phrases": case_terms,
        },
        "贺州市富川瑶族自治县政务服务体系建设概况与数字化运行现状": {
            "required_context_terms": ["富川瑶族自治县", "政务服务"],
            "protected_phrases": case_terms,
        },
        "富川瑶族自治县政务服务效能提升中存在的主要问题及成因分析": {
            "required_context_terms": ["富川瑶族自治县", "政务服务"],
            "protected_phrases": case_terms,
        },
        "数字政府建设背景下提升富川瑶族自治县政务服务效能的对策与实施保障": {
            "required_context_terms": ["富川瑶族自治县", "政务服务"],
            "protected_phrases": case_terms,
        },
    }


def _build_luo_section_overrides() -> Dict[str, str]:
    return {
        "绪论": """
## 研究背景与问题提出
数字政府建设持续推进之后，群众评价政务服务的标准已经发生了明显变化。过去更多看事项能不能办、窗口能不能收件，现在更看重办理过程是否顺畅、材料是否清楚、跑动次数能不能减少。对县域政府来说，这种变化来得尤其直接，因为群众对服务好坏的感受，往往集中体现在县、乡两级办事环节[1][2]。

富川瑶族自治县地处广西东北部，既有民族地区和山区县域的共性特征，也面临基层服务半径较长、群众办事场景分散、部分事项需要多层级承接的现实情况。随着统一平台、综合窗口和基层便民服务网络逐步铺开，富川瑶族自治县的政务服务改革已经具备了一定的数字化基础，但平台建起来之后，流程是否真正简化、后台是否真正协同、基层是否真正接得住，仍然是影响效能提升的关键问题。

把富川瑶族自治县作为研究对象，重点不在于重复介绍数字政府的一般概念，而在于通过一个具体县域观察改革落地时最容易被忽略的环节。对群众而言，系统是否稳定、材料是否反复提交、窗口解释是否一致，决定的是办事体验；对政府而言，流程是否打通、部门是否联动、反馈是否形成闭环，决定的是改革成效能否沉淀下来。

## 研究目的与研究意义
本文希望把富川瑶族自治县政务服务运行中的真实堵点梳理清楚，并进一步说明这些堵点是怎样形成的、又该怎样化解。文章关注的不是抽象意义上的“数字化转型”，而是县域场景下更具体的问题，例如综合窗口和后台部门之间是否顺畅衔接，乡镇便民服务机构是否具备稳定承接能力，群众意见能否进入后续整改。

从理论上看，县域政务服务效能提升涉及服务型政府、整体性治理和流程再造三个层面的讨论：既要回应公共服务导向，也要解释跨部门协同和流程重构的实际困难[3][4]。从实践上看，富川瑶族自治县的情况与广西不少山区县、民族地区存在相似之处，围绕这一案例展开分析，有助于为类似地区改进基层政务服务提供更贴近末端运行的参考。

## 研究思路、研究方法与论文结构
全文围绕“现状是什么、问题卡在哪、成因如何解释、对策怎样落地”这一主线展开。文章先从县域政务服务改革的现实背景切入，再界定相关概念并引入分析所需的理论工具，随后转入富川瑶族自治县的运行现状观察，在此基础上归纳问题和成因，最后提出改进路径。

研究方法以文献研究法、案例分析法、比较分析法和归纳总结法为主。文献研究法主要用于梳理数字政府、政务服务效能与县域治理相关成果；案例分析法用于还原富川瑶族自治县政务服务改革的具体场景；比较分析法帮助识别不同环节之间的短板差异；归纳总结法则用于形成相互衔接的对策建议。全文共分六章，章节安排与开题报告中的研究链条保持一致[5][6]。
""".strip(),
        "数字政府与政务服务效能提升的相关概念界定及理论基础": """
## 相关概念界定
### 数字政府
数字政府不是简单把线下事项搬到线上，而是运用数字技术、数据资源和平台规则，重新组织行政运行、公共服务和部门协同的过程。就县域层面而言，它的意义在于让事项受理、后台流转、材料共享和结果反馈形成更紧密的联动，而不是把原有流程换一种呈现方式[2]。

### 政务服务效能
政务服务效能既包括行政机关内部的办理效率，也包括群众在办事过程中的真实体验。办理时限缩短、材料减少、窗口答复一致、问题反馈及时，都是效能的重要体现。若只看办件数量或办结时限，而不看群众是否少跑腿、少重复提交材料，就难以准确判断改革是否真正见效。

### 县域政务服务
县域政务服务是县级政府围绕企业和群众需求，通过政务服务中心、乡镇便民服务机构、村级帮办代办网络和数字化平台提供的综合性服务活动。它具有事项多、对象广、承接链条长的特点，因此最能体现制度统筹、流程协同和基层承接之间是否顺畅衔接。

## 理论基础
### 服务型政府理论
服务型政府理论强调政府应把回应公共需求、便利群众办事和提升公共价值放在更突出的位置。放到富川瑶族自治县的案例中，这一理论提醒我们，政务服务改革不能只追求表格合规、程序完成，还要把群众办事感受作为衡量改革质量的重要标准[4]。

### 整体性治理理论
整体性治理理论关注部门边界、资源整合与责任协同问题。县域政务服务中的不少堵点，并不是某一个窗口单独造成的，而是前台受理、后台审批、基层承接和信息反馈没有真正打通。用这一理论观察富川瑶族自治县，更容易看到“前台集成、后台分散”背后的组织成因[5]。

### 流程再造理论
流程再造理论强调从目标出发对原有环节进行重组，而不是在既有流程上做局部修补。对县域政务服务而言，真正能改善群众体验的，往往不是新增一个系统入口，而是减少重复提交、压缩流转节点、统一审核口径，让事项办理链条变短、变清楚。

## 本文分析框架
结合富川瑶族自治县政务服务运行实际，本文把观察重点放在四个方面：制度统筹是否顺畅、办理流程是否真正简化、基层承接是否稳定、群众反馈能否进入整改闭环。后文围绕这四个维度展开现状描述、问题归纳、成因解释和对策提出，使研究对象、分析工具和章节安排保持一一对应[6]。
""".strip(),
    }


def _prepare_luo_humanization(thesis_config: ThesisConfig) -> tuple[Dict[str, str], Dict[str, object], Dict[str, Dict[str, object]]]:
    original_sections = dict(thesis_config.sections or {})
    overrides = _build_luo_section_overrides()
    chapter_rules = _build_luo_chapter_rules()
    applied_titles = _apply_section_overrides(thesis_config, overrides)
    rewritten_sections = {
        title: str((thesis_config.sections or {}).get(title, "") or "")
        for title in applied_titles
    }
    report = _build_humanization_report(
        original_sections=original_sections,
        rewritten_sections=rewritten_sections,
        chapter_rules=chapter_rules,
    )
    return rewritten_sections, report, chapter_rules


def rebuild_luo_yongliang() -> Dict[str, object]:
    thesis_config = _build_luo_config_from_case()
    _, humanization_report, chapter_rules = _prepare_luo_humanization(thesis_config)
    proposal_docx = _find_best_matching_proposal_docx(
        str(getattr(thesis_config, "student_id", "") or ""),
        thesis_config.title,
    )
    target = _next_versioned_docx_path(PROJECT_ROOT / "output" / "罗永良" / (
        "2445001250600_罗永良_行政管理_数字政府建设背景下县域政务服务效能提升研究_以贺州市富川瑶族自治县为例_终稿核验版_v1.docx"
    ))
    summary = _finalize_manual_build(
        thesis_config,
        output_path=target,
        stage_summary={
            "case_yaml": {
                "status": "success",
                "source_path": str(PROJECT_ROOT / "configs" / "luo_yongliang_case.yaml"),
                "note": "按开题与论文统一内容重建",
            },
            "format_requirement": {
                "status": "success" if OFFICIAL_GUOKAI_FORMAT_DOCX.exists() else "failed",
                "source_docx": str(OFFICIAL_GUOKAI_FORMAT_DOCX),
            },
        },
        heading_intro_overrides=None,
        proposal_docx_path=proposal_docx,
        chapter_rules=chapter_rules,
        humanization_report=humanization_report,
    )
    summary["student_name"] = thesis_config.author
    summary["source_path"] = str(PROJECT_ROOT / "configs" / "luo_yongliang_case.yaml")
    summary["proposal_docx_path"] = str(proposal_docx)
    return summary


def _load_feng_metadata() -> Dict[str, str]:
    payload = _load_yaml(PROJECT_ROOT / "configs" / "feng_hao_student.yaml")
    student = dict(payload.get("student", {}) or {})
    task = dict(payload.get("task", {}) or {})
    return {
        "school_name": str(student.get("school", "") or "国家开放大学"),
        "branch_school": str(student.get("branch_school", "") or ""),
        "college": str(student.get("branch_school", "") or ""),
        "learning_center": str(student.get("learning_center", "") or ""),
        "student_name": str(student.get("name", "") or "封浩"),
        "student_id": str(student.get("student_id", "") or "2445001250606"),
        "major": str(student.get("major", "") or ""),
        "thesis_title": str(task.get("topic", "") or ""),
        "advisor": "王浩",
    }


def _build_feng_chapter_rules() -> Dict[str, Dict[str, object]]:
    case_terms = ["宜州区", "铜鼓传承保护中心", "公共文化服务", "绩效考核"]
    return {
        "绪论": {
            "required_context_terms": ["宜州区", "铜鼓传承保护中心"],
            "protected_phrases": case_terms,
        },
        "宜州区铜鼓传承保护中心公共文化服务绩效考核现状、问题及成因": {
            "required_context_terms": ["宜州区", "铜鼓传承保护中心"],
            "protected_phrases": case_terms,
        },
        "宜州区铜鼓传承保护中心公共文化服务绩效考核改革的对策建议": {
            "required_context_terms": ["宜州区", "铜鼓传承保护中心"],
            "protected_phrases": case_terms,
        },
        "结论与展望": {
            "required_context_terms": ["宜州区", "铜鼓传承保护中心"],
            "protected_phrases": case_terms,
        },
    }


def _build_feng_section_overrides() -> Dict[str, str]:
    return {
        "绪论": """
## 研究背景
新型城镇化进入提质增效阶段以后，基层公共文化服务不再只是解决场地有没有、活动办没办的问题，而是越来越强调服务是否贴近居民生活、文化资源是否真正形成持续供给。对民族地区而言，公共文化服务还有一层更具体的任务，就是在满足日常文化需求的同时，把具有地方代表性的非物质文化遗产保护好、传承好。

宜州区铜鼓传承保护中心正处在这样的双重任务之中。一方面，它需要承担展陈宣传、公共教育、文化惠民活动等一般性公共服务职责；另一方面，它又要面对铜鼓文化资料整理、技艺传承、社会传播和地方认同维系等长期工作。现行绩效考核如果仍然沿用一般文化事业单位的通用模板，就很容易把真正重要、却不容易量化的工作边缘化。

把宜州区铜鼓传承保护中心作为个案，能够更具体地看到基层文化机构在绩效管理中遇到的真实矛盾。问题不只是分数怎么打，更在于考核指挥棒会把资源、人力和工作重心引向哪里。如果考核长期偏重活动场次和材料留痕，机构就容易把精力放在短期可见的任务上，难以长期投入传承保护这一类慢变量工作。

## 研究目的与意义
本文希望围绕宜州区铜鼓传承保护中心的工作实际，分析当前绩效考核在指标设置、评价程序和结果运用上的主要偏差，并据此提出更符合非遗类公共文化机构特点的改革思路。文章关注的重点，不是抽象讨论绩效管理概念，而是把考核制度放回具体机构运行场景中，判断哪些指标真正反映工作成效，哪些做法又在无形中削弱了传承保护工作的质量。

从理论层面看，基层非遗保护机构兼具公共服务属性与文化传承属性，适合用来检验一般绩效管理工具在特殊文化治理场景中的适用边界[2][3]。从实践层面看，宜州区铜鼓传承保护中心的改革经验不仅关系本机构自身运行，也能为广西同类基层文化机构调整考核方式、改进资源配置提供参考。

## 国内外研究现状
现有关于公共文化服务绩效考核的研究，已经从单纯强调效率和投入产出，逐步转向兼顾公共价值、群众感受和服务质量。国外研究更强调评价体系的多元参与和社会反馈机制，国内研究则较多关注公共文化服务均等化、基层文化治理和绩效工具本土化的问题[4][5]。

不过，聚焦非物质文化遗产保护机构的研究仍然不算多。已有成果更多集中在宏观保护政策、文化生态建设或一般文化馆站评价，对像宜州区铜鼓传承保护中心这样同时承担传承保护和公共服务任务的基层事业单位，缺少更细的管理分析。正因为如此，围绕该中心展开讨论，既有现实针对性，也能补足案例层面的观察。

## 研究内容与方法
全文按照“现状梳理、问题识别、成因分析、对策提出”的顺序展开。先对宜州区铜鼓传承保护中心的绩效考核运行情况进行概括，再具体分析考核中存在哪些偏差，以及这些偏差为何持续存在，最后提出更有针对性的改革建议。

研究方法以文献研究法、案例分析法和比较分析法为主。文献研究法用于整理公共文化服务和绩效考核相关成果；案例分析法用于还原宜州区铜鼓传承保护中心的具体运行场景；比较分析法用于区分一般文化机构与非遗保护机构在考核逻辑上的差异，使文章提出的结论更贴近基层实践[6]。
""".strip(),
        "宜州区铜鼓传承保护中心公共文化服务绩效考核现状、问题及成因": """
## 宜州区铜鼓传承保护中心公共文化服务绩效考核现状
宜州区铜鼓传承保护中心既承担铜鼓文化资料整理、技艺展示和传承推广任务，也承担面向社会公众的公共文化服务职能。从实际运行看，该中心的年度考核主要依附于地方文旅系统的目标责任考核体系，由上级主管部门按照年度任务书、阶段督查和年终验收的方式组织实施。

当前考核指标以容易统计的事项为主，例如活动开展次数、服务覆盖人数、资料建档数量、经费执行进度等。这套办法在维持机构基本运转、督促常规任务完成方面有一定作用，但对于传承保护工作的长期性、专业性和社会影响力，反映得并不充分。铜鼓文化的传承效果往往不是一年之内就能完整体现出来，而现行考核更偏向于年度台账和阶段留痕。

从执行方式看，中心日常工作资料需要不断沉淀到台账、照片、签到表和总结材料中，以便在考核周期内形成可核验的记录。这样的做法便于行政管理，但也容易让工作人员把更多精力放在“材料是否齐全”上，而不是放在“服务是否有效、传承是否扎实”上。

## 宜州区铜鼓传承保护中心公共文化服务绩效考核存在的问题
### 指标设置沿用通用模板，机构特色体现不足
当前考核对铜鼓传承保护中心的评价，仍然较多套用一般公共文化机构的通用口径，最常见的是活动场次、参与人数、经费执行率等指标。问题在于，这些指标能够反映工作有无开展，却很难体现铜鼓文化保护和传承工作的深度。像传承人培养、资料整理质量、地方文化传播效果这类更能体现机构核心职能的内容，在现有考核中分量不够。

### 考核过程偏重留痕，长周期工作难以被看见
铜鼓文化传承往往要靠持续积累，很多工作当年看不出明显产出，但几年以后才会显现效果。现行考核更重视年度节点上的可视成果，因此中心容易优先完成那些短期内便于展示、便于检查的任务。长周期工作并不是没有做，而是在评分体系里不容易转化成优势。

### 评价主体偏向行政内部，群众和专业力量参与有限
公共文化服务最终面向的是群众，非遗保护又离不开传承人、研究者和社会组织的参与，但目前考核的主导权仍主要掌握在行政系统内部。群众满意度、传承人评价和社会反馈虽然偶有体现，却还没有形成稳定、独立、可持续的评价通道。这会让考核结果更像行政自评，而不是面向公共服务质量的综合判断。

### 结果运用力度不足，难以形成持续激励
绩效考核如果只停留在年终评分或常规奖惩层面，就很难真正影响机构的工作重心。对宜州区铜鼓传承保护中心而言，考核结果与预算安排、项目支持、岗位激励之间的联动还不够紧密。这样一来，考核即使发现了问题，也未必能及时转化为资源调整和内部改进。

## 宜州区铜鼓传承保护中心公共文化服务绩效考核问题成因分析
### 一般文化管理逻辑仍在主导考核设计
地方文旅系统长期以来更熟悉的是综合性文化机构管理逻辑，因而在设计考核时，往往首先想到通用、稳定、容易比较的指标。对宜州区铜鼓传承保护中心这样的非遗类机构来说，这种做法虽然便于操作，却容易忽略其专业属性和长期任务。

### 非遗保护成效量化基础薄弱
铜鼓文化传承涉及技艺延续、地方认同、社会传播和文化影响力等内容，其中很多并不能像工程项目那样直接量化。量化基础薄弱并不意味着不能评价，而是说明评价需要更细的分类和更长的观察周期。当前基层在这方面的工具储备和数据支撑还不充分，于是只能退回到容易统计的表层指标。

### 部门协同和社会参与机制还不顺
绩效考核改革不仅是中心内部的事，也涉及文旅、财政、人社等部门的规则配合，还涉及传承人、专家和群众如何稳定参与。只要这些主体之间没有形成常态化协同机制，考核就很难从单向行政评价转向多元综合评价。

### 预算、人事等制度约束削弱了结果传导
基层事业单位的预算安排、人事管理和岗位晋升本身受到较强制度约束。即便考核发现了问题，或者某一项工作做得特别突出，如果后续在资金支持、岗位激励和资源配置上反映不出来，考核结果就容易停留在纸面，难以持续推动机构调整工作重心。
""".strip(),
        "宜州区铜鼓传承保护中心公共文化服务绩效考核改革的对策建议": """
## 优化绩效考核指标体系
### 区分基础服务指标和传承保护指标
宜州区铜鼓传承保护中心的绩效考核不能只看一般公共文化服务任务，还要把铜鼓文化传承保护的核心工作单列出来。基础服务指标可以继续关注展陈开放、活动组织和群众参与情况；传承保护指标则应突出资料整理质量、传承人培养情况、研究传播成果和社会影响力。只有把两类任务分开看，考核结果才不会把机构的核心职责冲淡。

### 设置年度指标和周期性指标
对日常活动、公共服务供给等事项，可以继续采用年度评价办法；对传承梯队建设、数字档案整理、专题研究传播等事项，则更适合设置跨年度观察指标。这样既能保留考核的日常管理功能，也能让长期工作不再因为短期看不出成效而被低估。

## 健全绩效考核实施机制
### 引入多元评价主体
宜州区铜鼓传承保护中心的考核应适度引入专家、传承人代表、服务对象和基层群众的意见。专业性较强的部分可以提高专家和传承人评价权重，公共服务质量则应更多听取群众感受。这样做不是为了增加程序，而是为了让评价结果更贴近机构真实工作状态。

### 减少留痕型考核，增加现场核验和过程跟踪
对非遗保护类工作，单靠照片、签到表和总结材料很难说明问题。考核实施时应减少对形式性材料的依赖，把更多精力放在现场查看、过程抽查和成果跟踪上。比如看展陈内容是否持续更新、看传承活动是否形成稳定梯队、看群众是否真正参与，而不是只看材料是否装订完整。

## 强化绩效考核结果运用
### 将考核结果与预算安排、项目支持衔接
如果考核结果与下一年度项目安排、专项支持和资源配置建立起更明确的关系，中心就会更重视考核反映出来的问题。对绩效较好的项目可以适度增加支持，对长期反复暴露问题的环节则应提出明确整改要求，让考核结果真正影响资源流向。

### 将考核结果与岗位激励、整改复盘衔接
中心内部也应建立与考核结果相匹配的激励和复盘机制。对在基层推广、资料整理、传承培养等方面表现突出的岗位，可以在评优评先、绩效分配和岗位发展上体现差异；对考核发现的问题，要形成整改清单、责任分工和后续复盘，而不是年终打完分就结束。

## 完善绩效考核改革保障机制
### 完善制度规则与业务培训
绩效考核改革要长期见效，首先需要制度层面的明确规则。地方文旅主管部门应尽快细化适用于基层非遗类公共文化机构的考核口径，同时加强对管理人员和业务骨干的培训，使大家对指标内涵、评价方式和结果运用形成统一理解。

### 拓宽公众参与和数字反馈渠道
宜州区铜鼓传承保护中心的服务对象分布广，公共反馈应尽量常态化。可以依托线上平台、活动现场意见收集和重点人群回访等方式，积累更连续的群众评价数据。这样既有助于改进服务，也能让绩效考核更接近公众实际感受。
""".strip(),
        "结论与展望": """
## 研究结论
围绕宜州区铜鼓传承保护中心这一具体案例可以看到，基层非遗类公共文化机构的绩效考核，不能简单套用一般文化单位的通用模板。该中心既承担公共文化服务任务，又承担铜鼓文化传承保护职责，考核如果长期只看活动数量和材料留痕，就会削弱对长期传承工作的支持力度。

文章认为，当前宜州区铜鼓传承保护中心绩效考核的突出问题，主要集中在指标同质化、评价主体偏内部化、结果运用偏弱以及长周期工作难以被充分识别等方面。要改变这种状况，需要同时调整指标设计、评价程序和结果传导方式，把公共文化服务质量与非遗保护成效放在同一套更合理的框架中考察。

## 研究不足与展望
本文主要依据公开资料、制度逻辑和案例分析展开讨论，对中心内部更细的考核数据和长期运行资料掌握还不够充分，因此在量化分析深度上仍有不足。后续如果能够结合更连续的业务数据、预算信息和群众评价样本，相关结论会更扎实。

今后的研究还可以把宜州区铜鼓传承保护中心与其他基层非遗保护机构放在一起比较，进一步观察不同地区在指标设计、公众参与和结果运用上的差异。这样既有助于完善基层公共文化绩效管理研究，也能为民族地区公共文化服务改革提供更具可操作性的经验。
""".strip(),
    }


def _build_feng_config_from_existing_docx() -> tuple[
    ThesisConfig,
    Path,
    Path,
    Dict[str, object],
    Dict[str, Dict[str, object]],
]:
    metadata = _load_feng_metadata()
    source = _find_docx(
        metadata["student_id"],
        include_keywords=["_终稿核验版_v2"],
        exclude_keywords=["开题报告"],
    )
    cover_override = {
        "school_name": metadata["school_name"],
        "branch_school": metadata["branch_school"],
        "college": metadata["college"],
        "learning_center": metadata["learning_center"],
        "student_name": metadata["student_name"],
        "student_id": metadata["student_id"],
        "major": metadata["major"],
        "title": metadata["thesis_title"],
        "advisor": metadata["advisor"],
        "thesis_title": metadata["thesis_title"],
    }
    thesis_config, _ = build_config_from_existing_docx(
        source,
        school_profile="guokai_default",
        cover_metadata_override=cover_override,
    )
    thesis_config.title = metadata["thesis_title"]
    thesis_config.topic = metadata["thesis_title"]
    thesis_config.author = metadata["student_name"]
    thesis_config.student_id = metadata["student_id"]
    thesis_config.supervisor = metadata["advisor"]
    thesis_config.major = metadata["major"]
    thesis_config.college = metadata["branch_school"]
    setattr(thesis_config, "branch_school", metadata["branch_school"])
    setattr(thesis_config, "learning_center", metadata["learning_center"])
    setattr(thesis_config, "education_level", "本科")
    setattr(thesis_config, "degree_type", "非学位")
    setattr(thesis_config, "is_degree", False)

    chapter_rules = _build_feng_chapter_rules()
    original_sections = dict(thesis_config.sections or {})
    overrides = _build_feng_section_overrides()
    applied_titles = _apply_section_overrides(thesis_config, overrides)
    rewritten_sections = {
        title: str((thesis_config.sections or {}).get(title, "") or "")
        for title in applied_titles
    }
    humanization_report = _build_humanization_report(
        original_sections=original_sections,
        rewritten_sections=rewritten_sections,
        chapter_rules=chapter_rules,
    )
    proposal_docx = _find_best_matching_proposal_docx(
        metadata["student_id"],
        metadata["thesis_title"],
    )
    return thesis_config, proposal_docx, source, humanization_report, chapter_rules


def fix_feng_hao() -> Dict[str, object]:
    thesis_config, proposal_docx, source, humanization_report, chapter_rules = _build_feng_config_from_existing_docx()
    target = _next_versioned_docx_path(PROJECT_ROOT / "output" / "封浩" / (
        "2445001250606_封浩_行政管理_新型城镇化推进中公共文化服务绩效考核改革研究_以宜州区铜鼓传承保护中心为例_终稿核验版_v1.docx"
    ))
    summary = _finalize_manual_build(
        thesis_config,
        output_path=target,
        stage_summary={
            "source_docx": {
                "status": "success",
                "source_docx": str(source),
                "note": "以现有终稿核验版为基础，按开题框架做人味化重写",
            },
            "format_requirement": {
                "status": "success" if OFFICIAL_GUOKAI_FORMAT_DOCX.exists() else "failed",
                "source_docx": str(OFFICIAL_GUOKAI_FORMAT_DOCX),
            },
        },
        heading_intro_overrides=None,
        proposal_docx_path=proposal_docx,
        chapter_rules=chapter_rules,
        humanization_report=humanization_report,
    )
    summary["student_name"] = thesis_config.author
    summary["source_path"] = str(source)
    summary["proposal_docx_path"] = str(proposal_docx)
    return summary


def main() -> None:
    results = {
        "wang_shuhang": fix_wang_shuhang(),
        "yuan_dapeng": rebuild_yuan_dapeng(),
        "luo_yongliang": rebuild_luo_yongliang(),
        "feng_hao": fix_feng_hao(),
    }
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

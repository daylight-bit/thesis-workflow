"""基于 UTF-8 元数据文件的安全修订入口。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping

try:
    import yaml
except ModuleNotFoundError:  # JSON 修订任务不应被可选 YAML 依赖阻断
    yaml = None
from docx import Document

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.core.document_pipeline_models import RevisionRequest
from src.core.citation_alignment import build_citation_alignment_report
from src.core.deliverable_finalizer import collect_visible_toc_entries
from src.core.docx_parser import quick_parse_docx
from src.core.guokai_template_policy import (
    GUOKAI_OFFICIAL_BASELINE_DOCX,
    ensure_guokai_official_template_baseline,
    get_guokai_official_template_path,
    get_guokai_writing_spec_path,
)
from src.core.reference_compiler import extract_used_reference_numbers
from src.core.advisor_feedback_loop import (
    AdvisorFeedbackError,
    build_feedback_closure_report,
    normalize_feedback_items,
)
from src.core.teacher_requirements import TeacherRequirementError, record_closed_teacher_requirements
from src.core.word_modifier import WordModifier
from src.core.word_feedback_extractor import WordFeedbackExtractionError, extract_word_feedback
from src.core.monitor_status import write_monitor_status
from src.core.dual_render_validator import validate_dual_render
from src.core.format_contract import build_format_contract, verify_format_contract


DEFAULT_GUOKAI_BASELINE = Path(GUOKAI_OFFICIAL_BASELINE_DOCX)
CITATION_PATTERN = re.compile(r"\[\d+(?:-\d+)?\]")
CHECKED_METADATA_KEYS = (
    "school_name",
    "branch_school",
    "college",
    "learning_center",
    "student_name",
    "student_id",
    "major",
    "thesis_title",
    "advisor",
)


def _load_structured_payload(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"未找到配置文件：{path}")
    raw_text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix == ".json":
        payload = json.loads(raw_text)
    elif suffix in {".yml", ".yaml"}:
        if yaml is None:
            raise RuntimeError("读取 YAML 配置需要 PyYAML；请改用 JSON 配置或补齐项目私有运行依赖。")
        payload = yaml.safe_load(raw_text)
    else:
        raise ValueError(f"暂不支持的配置文件格式：{path}")
    if not isinstance(payload, dict):
        raise ValueError(f"配置文件必须是对象结构：{path}")
    return payload


def _normalize_metadata(payload: Mapping[str, Any]) -> Dict[str, Any]:
    metadata = {str(key): value for key, value in dict(payload or {}).items()}
    if "school_name" not in metadata:
        student = dict(metadata.get("student") or {})
        task = dict(metadata.get("task") or {})
        metadata = {
            "school_name": student.get("school", ""),
            "branch_school": student.get("branch_school", ""),
            "college": student.get("college", student.get("branch_school", "")),
            "learning_center": student.get("learning_center", ""),
            "student_name": student.get("name", ""),
            "student_id": student.get("student_id", ""),
            "major": student.get("major", ""),
            "thesis_title": task.get("topic", ""),
            "advisor": student.get("supervisor", ""),
            "education_level": student.get("education_level", ""),
            "degree_type": student.get("is_degree", ""),
            **{str(key): value for key, value in metadata.items() if key not in {"student", "task"}},
        }
    return metadata


def _build_revision_request(
    *,
    source_docx: Path,
    metadata: Mapping[str, Any],
    spec: Mapping[str, Any],
) -> RevisionRequest:
    request_metadata = dict(metadata or {})
    include_front_matter_titles_in_toc = [
        str(item or "").strip()
        for item in list(spec.get("include_front_matter_titles_in_toc") or [])
        if str(item or "").strip()
    ]
    if include_front_matter_titles_in_toc:
        request_metadata["include_front_matter_titles_in_toc"] = include_front_matter_titles_in_toc
    for key in (
        "user_request",
        "task_format_rules",
        "advisor_format_rules",
        "document_spec_confirmations",
        "formal_requested",
        "modifies_existing_formal_doc",
        "user_confirmed_formal_revision",
    ):
        if key in spec:
            request_metadata[key] = spec[key]
    instructions = [
        str(item or "").strip()
        for item in list(spec.get("revision_instructions") or [])
        if str(item or "").strip()
    ]
    return RevisionRequest(
        source_docx=str(source_docx),
        school_profile=str(spec.get("school_profile", "guokai_default") or "guokai_default"),
        proposal_docx_path=str(
            spec.get("proposal_docx_path")
            or metadata.get("proposal_docx_path")
            or ""
        ).strip(),
        instruction_text=str(spec.get("instruction_text", "") or "").strip(),
        revision_type=str(spec.get("revision_type", "auto") or "auto"),
        metadata=request_metadata,
        generated_replacements=dict(spec.get("generated_replacements") or {}),
        revision_instructions=instructions,
    )


def _inject_before_terminal_punctuation(text: str, citations: str) -> str:
    if citations in text:
        return text
    # 调整同一句已有相邻编号，避免反复修订越叠越长。
    compact = re.sub(r"\[(\d+)\]\s*\[(\d+)\]", r"[\1]、[\2]", str(text or ""))
    if compact != text:
        text = compact
    stripped = str(text or "").rstrip()
    if not stripped:
        return citations
    last_char = stripped[-1]
    if last_char in "。；！？":
        return stripped[:-1] + citations + last_char
    return stripped + citations


def _apply_citation_edits(modifier: WordModifier, citation_edits: List[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    applied_summary: List[Dict[str, Any]] = []
    for raw_item in citation_edits:
        item = dict(raw_item or {})
        paragraph_index = int(item.get("paragraph_index"))
        citations = str(item.get("citations", "") or "").strip()
        anchor_text = str(item.get("anchor_text", "") or "").strip()
        if not citations:
            raise ValueError(f"citation_edits 缺少 citations：{item}")
        if paragraph_index >= len(modifier.doc.paragraphs):
            raise IndexError(f"段落索引超出范围：{paragraph_index}")

        paragraph = modifier.doc.paragraphs[paragraph_index]
        original_text = str(paragraph.text or "")
        if anchor_text:
            if anchor_text not in original_text:
                raise ValueError(f"段落 {paragraph_index} 中未找到锚点文本：{anchor_text}")
            replacement_anchor = _inject_before_terminal_punctuation(anchor_text, citations)
            updated_text = original_text.replace(anchor_text, replacement_anchor, 1)
        else:
            updated_text = _inject_before_terminal_punctuation(original_text, citations)

        if updated_text != original_text:
            modifier._clear_paragraph_content_keep_format(paragraph)
            modifier._write_inline_text(paragraph, updated_text)

        applied_summary.append(
            {
                "paragraph_index": paragraph_index,
                "citations": citations,
                "anchor_text": anchor_text,
                "changed": updated_text != original_text,
                "text_preview": updated_text[:80],
            }
        )
    return applied_summary


def _assert_template_signature(baseline_docx: Path) -> Dict[str, Any]:
    return ensure_guokai_official_template_baseline(
        official_baseline_docx=baseline_docx,
        runtime_template_docx=get_guokai_official_template_path(),
    )


def _collect_table_text(document: Document) -> str:
    if not document.tables:
        return ""
    text_nodes = list(document.tables[0]._tbl.xpath(".//w:t"))
    return "\n".join(str(node.text or "") for node in text_nodes if str(node.text or "").strip())


def _collect_body_citation_superscript_summary(document: Document) -> Dict[str, Any]:
    reference_index = next(
        (idx for idx, paragraph in enumerate(document.paragraphs) if str(paragraph.text or "").strip() == "参考文献"),
        None,
    )
    body_runs: List[Dict[str, Any]] = []
    for idx, paragraph in enumerate(document.paragraphs):
        if reference_index is not None and idx >= reference_index:
            break
        for run in paragraph.runs:
            text = str(run.text or "")
            if CITATION_PATTERN.search(text):
                body_runs.append(
                    {
                        "paragraph_index": idx,
                        "text": text,
                        "superscript": bool(run.font.superscript),
                    }
                )
    failures = [item for item in body_runs if item["superscript"] is not True]
    return {
        "checked_run_count": len(body_runs),
        "failed_run_count": len(failures),
        "failures": failures[:20],
    }


def _iter_document_paragraphs(document: Document):
    """按可见顺序遍历正文和所有表格中的段落，支持封面与嵌套表格。"""
    for paragraph in document.paragraphs:
        yield paragraph

    def iter_table_paragraphs(table):
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    yield paragraph
                for nested_table in cell.tables:
                    yield from iter_table_paragraphs(nested_table)

    for table in document.tables:
        yield from iter_table_paragraphs(table)


def _collect_feedback_evidence_locations(document: Document, expected_texts: List[str]) -> Dict[str, Dict[str, Any]]:
    """定位正文和表格中的修订证据，并确认引用原句所在段落确有右上角引用。"""
    locations: Dict[str, Dict[str, Any]] = {}
    for expected_text in expected_texts:
        normalized_expected = _normalize_probe_text(expected_text)
        matches: List[Dict[str, Any]] = []
        for index, paragraph in enumerate(_iter_document_paragraphs(document)):
            normalized_paragraph = _normalize_probe_text(str(paragraph.text or ""))
            if normalized_expected and normalized_expected in normalized_paragraph:
                citation_runs = [
                    run
                    for run in paragraph.runs
                    if CITATION_PATTERN.search(str(run.text or ""))
                ]
                matches.append(
                    {
                        "paragraph_index": index,
                        "has_superscript_citation": bool(citation_runs) and all(
                            bool(run.font.superscript) for run in citation_runs
                        ),
                    }
                )
        locations[expected_text] = {
            "found": bool(matches),
            "has_superscript_citation": any(
                bool(match["has_superscript_citation"]) for match in matches
            ),
            "matches": matches,
        }
    return locations


def _collect_run_summary_checks(run_summary_path: Path, expected_metadata: Mapping[str, Any]) -> Dict[str, Any]:
    run_summary = json.loads(run_summary_path.read_text(encoding="utf-8"))
    request_metadata = dict(run_summary.get("request_summary", {}).get("metadata", {}) or {})
    failures: List[str] = []
    for key in CHECKED_METADATA_KEYS:
        expected = str(expected_metadata.get(key, "") or "").strip()
        actual = str(request_metadata.get(key, "") or "").strip()
        if expected and actual != expected:
            failures.append(f"{key}:{actual} != {expected}")
        if "?" in actual:
            failures.append(f"{key}:contains_question_mark")
    return {
        "metadata": request_metadata,
        "failure_count": len(failures),
        "failures": failures,
    }


def _collect_cover_checks(document: Document, expected_metadata: Mapping[str, Any], spec: Mapping[str, Any]) -> Dict[str, Any]:
    cover_text = _collect_table_text(document)
    check_keys = [str(item) for item in list(spec.get("verify_cover_fields") or []) if str(item).strip()]
    failures: List[str] = []
    if spec.get("forbid_question_marks_in_cover", True):
        if "?" in cover_text:
            failures.append("cover_contains_question_mark")
    for key in check_keys:
        expected = str(expected_metadata.get(key, "") or "").strip()
        if expected and expected not in cover_text:
            failures.append(f"missing_cover_field:{key}")
    return {
        "cover_text_preview": cover_text[:300],
        "failure_count": len(failures),
        "failures": failures,
    }


def _normalize_probe_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _find_paragraph_by_text(document: Document, target_text: str):
    normalized_target = _normalize_probe_text(target_text)
    for paragraph in document.paragraphs:
        if _normalize_probe_text(str(paragraph.text or "")) == normalized_target:
            return paragraph
    return None


def _apply_required_heading_levels(modifier: WordModifier, required_heading_levels: List[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    applied: List[Dict[str, Any]] = []
    for raw_item in required_heading_levels:
        item = dict(raw_item or {})
        text = str(item.get("text", "") or "").strip()
        expected_level = int(item.get("level", 0) or 0)
        if not text or expected_level <= 0:
            continue
        paragraph = _find_paragraph_by_text(modifier.doc, text)
        if paragraph is None:
            raise ValueError(f"未找到需要调整标题级别的段落：{text}")
        style = modifier._resolve_heading_style(expected_level)
        if style is not None:
            paragraph.style = style
        modifier._apply_heading_format(paragraph, expected_level)
        applied.append({"text": text, "level": expected_level, "style_name": getattr(paragraph.style, "name", "")})
    return applied


def _apply_abstract_override(modifier: WordModifier, spec: Mapping[str, Any]) -> Dict[str, Any]:
    abstract_text = str(spec.get("abstract_text", "") or "").strip()
    keywords_line = str(spec.get("keywords_line", "") or "").strip()
    if not abstract_text and not keywords_line:
        return {"applied": False, "abstract_replaced": False, "keywords_replaced": False}

    document = modifier.doc
    abstract_heading = next(
        (
            paragraph
            for paragraph in document.paragraphs
            if str(paragraph.text or "").strip() in {"摘要", "摘 要"}
        ),
        None,
    )
    if abstract_heading is None:
        raise ValueError("未找到摘要标题，无法应用摘要修订。")

    paragraphs = list(document.paragraphs)
    abstract_index = next(
        index for index, paragraph in enumerate(paragraphs) if paragraph._p is abstract_heading._p
    )
    end_index = len(paragraphs)
    for index in range(abstract_index + 1, len(paragraphs)):
        text = str(paragraphs[index].text or "").strip()
        if not text:
            continue
        if text.startswith(("关键词", "关键字", "Keywords", "KEYWORDS")):
            end_index = index
            break
        if modifier._paragraph_heading_level(paragraphs[index]) is not None:
            end_index = index
            break

    removed = 0
    keyword_paragraph = paragraphs[end_index] if end_index < len(paragraphs) and str(paragraphs[end_index].text or "").strip().startswith(("关键词", "关键字", "Keywords", "KEYWORDS")) else None
    for paragraph in reversed(paragraphs[abstract_index + 1:end_index]):
        if paragraph is keyword_paragraph:
            continue
        modifier._delete_paragraph(paragraph)
        removed += 1

    try:
        body_style = document.styles["Normal"]
    except Exception:
        body_style = abstract_heading.style

    abstract_body_paragraph = modifier._insert_paragraph_after(abstract_heading, "", body_style)
    modifier._clear_paragraph_content_keep_format(abstract_body_paragraph)
    if abstract_text:
        modifier._write_inline_text(abstract_body_paragraph, abstract_text)
    else:
        modifier._write_inline_text(abstract_body_paragraph, "")

    keywords_replaced = False
    if keywords_line:
        if keyword_paragraph is None:
            keyword_paragraph = modifier._insert_paragraph_after(abstract_body_paragraph, "", body_style)
        modifier._clear_paragraph_content_keep_format(keyword_paragraph)
        modifier._write_inline_text(keyword_paragraph, keywords_line)
        keywords_replaced = True

    return {
        "applied": True,
        "abstract_replaced": bool(abstract_text),
        "keywords_replaced": keywords_replaced,
        "removed_paragraph_count": removed,
    }


def _apply_paragraph_replacements(
    modifier: WordModifier,
    replacements: List[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """按唯一文本锚点修订段落，保留修改前后证据。"""
    applied: List[Dict[str, Any]] = []
    for raw_item in replacements:
        item = dict(raw_item or {})
        contains = str(item.get("contains", "") or "").strip()
        blocks = [
            str(value or "").strip()
            for value in list(item.get("blocks") or [])
            if str(value or "").strip()
        ]
        if not contains or not blocks:
            raise ValueError("paragraph_replacements 必须提供 contains 和至少一个 block")
        matches = [p for p in modifier.doc.paragraphs if contains in str(p.text or "")]
        if len(matches) != 1:
            raise ValueError(f"段落锚点必须唯一：{contains}，实际匹配 {len(matches)} 处")
        paragraph = matches[0]
        before = paragraph.text
        style = paragraph.style
        modifier._clear_paragraph_content_keep_format(paragraph)
        modifier._write_inline_text(paragraph, blocks[0])
        anchor = paragraph
        for block in blocks[1:]:
            anchor = modifier._insert_paragraph_after(anchor, "", style)
            modifier._write_inline_text(anchor, block)
        applied.append({"contains": contains, "block_count": len(blocks), "before": before, "after": blocks})
    return applied


def _collect_heading_checks(output_path: Path, spec: Mapping[str, Any]) -> Dict[str, Any]:
    parsed = quick_parse_docx(output_path)
    heading_map = {
        str(item.text or "").strip(): int(getattr(item, "level", 0) or 0)
        for item in list(parsed.headings or [])
        if str(getattr(item, "text", "") or "").strip()
    }
    headings_ok = True
    failures: List[str] = []
    for raw_item in list(spec.get("required_heading_levels") or []):
        item = dict(raw_item or {})
        text = str(item.get("text", "") or "").strip()
        expected_level = int(item.get("level", 0) or 0)
        if not text:
            continue
        actual_level = heading_map.get(text)
        if actual_level != expected_level:
            headings_ok = False
            failures.append(f"heading_level:{text}:{actual_level}!={expected_level}")

    document = Document(str(output_path))
    abstract_index = next(
        (idx for idx, paragraph in enumerate(document.paragraphs) if str(paragraph.text or "").strip() == "摘 要"),
        len(document.paragraphs),
    )
    toc_texts = [str(paragraph.text or "").strip() for paragraph in document.paragraphs[:abstract_index] if str(paragraph.text or "").strip()]
    for text in [str(item) for item in list(spec.get("forbid_toc_entries") or []) if str(item).strip()]:
        if any(text in toc_line for toc_line in toc_texts):
            headings_ok = False
            failures.append(f"toc_contains_forbidden_entry:{text}")

    for raw_item in list(spec.get("required_heading_contains") or []):
        item = dict(raw_item or {})
        fragment = str(item.get("text", "") or item.get("contains", "") or "").strip()
        expected_level = int(item.get("level", 0) or 0)
        if not fragment:
            continue
        matched = False
        for title, actual_level in heading_map.items():
            if fragment in title and (expected_level <= 0 or actual_level == expected_level):
                matched = True
                break
        if not matched:
            headings_ok = False
            failures.append(f"missing_heading_contains:{fragment}:{expected_level}")

    return {
        "heading_map_sample": dict(list(heading_map.items())[:20]),
        "toc_preview": toc_texts[:30],
        "failure_count": len(failures),
        "failures": failures,
        "passed": headings_ok,
    }


def _collect_toc_checks(output_path: Path, spec: Mapping[str, Any]) -> Dict[str, Any]:
    include_titles = [
        str(item or "").strip()
        for item in list(spec.get("include_front_matter_titles_in_toc") or [])
        if str(item or "").strip()
    ]
    toc_payload = collect_visible_toc_entries(
        output_path,
        school_profile=str(spec.get("school_profile", "guokai_default") or "guokai_default"),
        include_front_matter_titles_in_toc=include_titles,
    )
    required_titles = [str(item) for item in list(spec.get("required_toc_entries") or []) if str(item).strip()]
    failures: List[str] = []
    visible_titles = [str(item.get("title", "") or "").strip() for item in list(toc_payload.get("entries", []) or [])]
    def _toc_key(value: str) -> str:
        return re.sub(r"\s+", "", str(value or "").strip())

    visible_keys = {_toc_key(title) for title in visible_titles}
    for title in required_titles:
        if _toc_key(title) not in visible_keys:
            failures.append(f"missing_toc_entry:{title}")
    return {
        "payload": toc_payload,
        "required_titles": required_titles,
        "visible_titles": visible_titles,
        "failure_count": len(failures),
        "failures": failures,
        "normalized_visible_titles": sorted(visible_keys),
    }


def _collect_reference_checks(document: Document, spec: Mapping[str, Any]) -> Dict[str, Any]:
    reference_index = next(
        (idx for idx, paragraph in enumerate(document.paragraphs) if str(paragraph.text or "").strip() == "参考文献"),
        len(document.paragraphs),
    )
    body_texts = [str(paragraph.text or "").strip() for paragraph in document.paragraphs[:reference_index]]
    reference_texts = [
        str(paragraph.text or "").strip()
        for paragraph in document.paragraphs[reference_index + 1 :]
        if re.match(r"^\[\d+\]", str(paragraph.text or "").strip())
    ]

    ordered_unique_numbers: List[int] = []
    seen_numbers: set[int] = set()
    for paragraph in body_texts:
        for raw_match in re.findall(r"\[(\d+)\]", paragraph):
            number = int(raw_match)
            if number in seen_numbers:
                continue
            seen_numbers.add(number)
            ordered_unique_numbers.append(number)

    cited_numbers = sorted(extract_used_reference_numbers(body_texts))
    reference_numbers = list(range(1, len(reference_texts) + 1))
    failures: List[str] = []
    if spec.get("require_reference_order_match", False):
        if ordered_unique_numbers != sorted(ordered_unique_numbers):
            failures.append(f"reference_order_mismatch:{ordered_unique_numbers}")
    required_body_citation_numbers = [
        int(item)
        for item in list(spec.get("required_body_citation_numbers") or [])
        if str(item).strip()
    ]
    missing_required_numbers = [number for number in required_body_citation_numbers if number not in cited_numbers]
    if missing_required_numbers:
        failures.append(f"missing_required_body_citations:{missing_required_numbers}")
    if spec.get("require_all_references_cited_or_removed", False) and cited_numbers != reference_numbers:
        failures.append(f"all_references_not_cited:{cited_numbers}!={reference_numbers}")

    return {
        "ordered_unique_numbers": ordered_unique_numbers,
        "cited_numbers": cited_numbers,
        "reference_numbers": reference_numbers,
        "failure_count": len(failures),
        "failures": failures,
    }


def _load_artifact_json(result, artifact_key: str) -> Dict[str, Any]:
    artifact_path = Path(result.artifact_paths[artifact_key])
    return json.loads(artifact_path.read_text(encoding="utf-8"))


def run_safe_revision(
    *,
    source_docx: str | Path,
    metadata_file: str | Path,
    revision_spec: str | Path,
    official_template_baseline: str | Path | None = None,
    verify: bool = True,
    enforce_final_pass: bool = True,
) -> Dict[str, Any]:
    source_path = Path(source_docx).expanduser().resolve()
    metadata_path = Path(metadata_file).expanduser().resolve()
    spec_path = Path(revision_spec).expanduser().resolve()
    baseline_path = Path(official_template_baseline or DEFAULT_GUOKAI_BASELINE).expanduser().resolve()

    metadata = _normalize_metadata(_load_structured_payload(metadata_path))
    spec = _load_structured_payload(spec_path)
    if enforce_final_pass and bool(spec.get("formal_requested", False)) and not bool(
        spec.get("template_rebuild_complete", False)
    ):
        raise RuntimeError(
            "正式终稿禁止直接在旧 Word 上打补丁；请先通过官方模板回填入口完成框架重建，"
            "再使用安全修订入口修改正文内容。"
        )
    revision_type = str(spec.get("revision_type", "auto") or "auto").strip().lower()
    feedback_source = str(spec.get("advisor_feedback_docx") or "").strip()
    extracted_teacher_feedback: Dict[str, Any] = {"available": False, "reason": "not_provided"}
    if feedback_source:
        try:
            extracted_teacher_feedback = extract_word_feedback(feedback_source)
        except WordFeedbackExtractionError as exc:
            raise ValueError(str(exc)) from exc
    # 在触碰原 Word 前验证导师意见清单。老师反馈 Word 会先被提取，保证报错时能明确告知已识别的批注数量。
    if revision_type == "advisor_feedback":
        try:
            advisor_feedback_items = normalize_feedback_items(spec.get("advisor_feedback_items"))
        except AdvisorFeedbackError as exc:
            extracted_count = int(extracted_teacher_feedback.get("comment_count", 0) or 0) + int(
                extracted_teacher_feedback.get("revision_count", 0) or 0
            )
            if extracted_count:
                raise ValueError(
                    f"已从老师反馈 Word 提取到 {extracted_count} 条批注或修订痕迹；"
                    "仍需将每条意见写入 advisor_feedback_items，并填写修订证据与验收项。"
                ) from exc
            raise
    else:
        advisor_feedback_items = []
    extracted_feedback_ids = {
        str(item.get("id", "") or "")
        for item in list(extracted_teacher_feedback.get("items", []) or [])
        if str(item.get("id", "") or "")
    }
    mapped_feedback_ids = {
        str(item_id or "")
        for item in advisor_feedback_items
        for item_id in list(item.get("source_feedback_ids", []) or [])
        if str(item_id or "")
    }
    unmapped_feedback_ids = sorted(extracted_feedback_ids - mapped_feedback_ids)
    if revision_type == "advisor_feedback" and unmapped_feedback_ids:
        raise ValueError(
            "老师反馈 Word 中以下批注或修订痕迹尚未映射到 advisor_feedback_items，不能开始修订："
            + "、".join(unmapped_feedback_ids)
        )
    template_comparison = _assert_template_signature(baseline_path)

    write_monitor_status(
        metadata,
        local_stage="正在修订",
        local_status="正在按导师意见修改" if revision_type == "advisor_feedback" else "正在进行论文修订",
        blocking_reasons=[],
    )

    request = _build_revision_request(source_docx=source_path, metadata=metadata, spec=spec)
    modifier = WordModifier(str(source_path), school_profile=request.school_profile)
    modifier.apply_revision_request(request)
    for old_title, new_title in dict(spec.get("heading_renames") or {}).items():
        matches = [p for p in modifier.doc.paragraphs if p.text.strip() == old_title and modifier._paragraph_heading_level(p)]
        if len(matches) != 1:
            raise ValueError(f"标题必须唯一：{old_title}")
        modifier._clear_paragraph_content_keep_format(matches[0])
        modifier._write_inline_text(matches[0], str(new_title))
    heading_level_adjustments = _apply_required_heading_levels(
        modifier,
        list(spec.get("required_heading_levels") or []),
    )
    paragraph_replacements = _apply_paragraph_replacements(
        modifier,
        list(spec.get("paragraph_replacements") or []),
    )
    abstract_override = _apply_abstract_override(modifier, spec)
    # 仅按明确的完整条目删除，禁止凭编号删除正文引文或误删其他段落。
    for reference_text in spec.get("remove_reference_entries", []):
        matches = [p for p in modifier.doc.paragraphs if p.text.strip() == str(reference_text).strip()]
        if len(matches) != 1 or not re.match(r"^\[\d+\]", str(reference_text)):
            raise ValueError(f"待删除文献条目必须完整且唯一：{reference_text}")
        modifier._delete_paragraph(matches[0])
    citation_summary = _apply_citation_edits(modifier, list(spec.get("citation_edits") or []))
    result = modifier.save_revision_result(request, verify=verify)

    output_path = Path(result.output_path).resolve()
    output_doc = Document(str(output_path))
    run_summary_check = _collect_run_summary_checks(Path(result.artifact_paths["run_summary_path"]), metadata)
    cover_check = _collect_cover_checks(output_doc, metadata, spec)
    citation_check = _collect_body_citation_superscript_summary(output_doc)
    heading_check = _collect_heading_checks(output_path, spec)
    toc_check = _collect_toc_checks(output_path, spec)
    reference_check = _collect_reference_checks(output_doc, spec)
    citation_alignment_report = build_citation_alignment_report(
        output_path,
        required_numbers=spec.get("required_body_citation_numbers") or [],
        writing_spec_docx=spec.get("writing_spec_docx") or get_guokai_writing_spec_path(),
    )
    Path(result.artifact_paths["citation_alignment_report_path"]).write_text(
        json.dumps(citation_alignment_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    render_validation = _load_artifact_json(result, "render_validation_path")
    format_contract_report: Dict[str, Any] = {"available": False, "passed": True, "skipped": True}
    # 正式修订必须和正式构建使用同一套 WPS 主渲染 + LibreOffice 交叉验收。
    # 旧流程只读取 WordModifier 的空白页探针，可能出现“报告通过但没有
    # WPS 证据”的假通过；调试/单元测试通过 enforce_final_pass=False 时保留
    # 轻量路径，避免把临时测试文档强行提交给桌面 WPS。
    if enforce_final_pass:
        contract_source = baseline_path if baseline_path.suffix.lower() == ".docx" else get_guokai_official_template_path()
        if not contract_source.exists():
            raise AssertionError(f"正式修订缺少官方 Word 模板：{contract_source}")
        format_contract = build_format_contract(contract_source, document_type="thesis")
        format_contract_report = verify_format_contract(output_path, format_contract)
        render_artifact_dir = Path(result.artifact_paths["revision_report_path"]).parent / "dual_render"
        render_validation = validate_dual_render(
            output_path,
            required_texts=[
                str(metadata.get("student_name") or ""),
                str(metadata.get("thesis_title") or ""),
                "参考文献",
            ],
            artifact_dir=render_artifact_dir,
            allow_compatible_pagination_difference=True,
        )
        # 双渲染实现的旧版本/测试替身可能只返回 wps 与 libreoffice
        # 子结果而未显式写入 available。这里仅在两个后端均明确成功时
        # 补齐可用性字段，避免后续门禁把已有的成功证据误判为不可用。
        if "available" not in render_validation:
            wps_result = dict(render_validation.get("wps") or {})
            libreoffice_result = dict(render_validation.get("libreoffice") or {})
            render_validation["available"] = bool(
                (wps_result.get("available", wps_result.get("success", False)))
                and (libreoffice_result.get("available", libreoffice_result.get("passed", False)))
            )
        render_path = result.artifact_paths.get("render_validation_path")
        if render_path:
            Path(render_path).write_text(
                json.dumps(render_validation, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
    verification_report = _load_artifact_json(result, "docx_verification_path")
    style_lint_report = _load_artifact_json(result, "style_lint_report_path")
    if revision_type == "advisor_feedback":
        # 导师意见稿必须先把自由文本拆成可核验的逐条清单；否则不能把修订稿称为已完成。
        output_text = "\n".join(
            str(paragraph.text or "") for paragraph in _iter_document_paragraphs(output_doc)
        )
        expected_evidence = [
            str(text or "").strip()
            for item in advisor_feedback_items
            for text in list(item.get("expected_evidence", []) or [])
            if str(text or "").strip()
        ]
        evidence_locations = _collect_feedback_evidence_locations(output_doc, expected_evidence)
        closure_verification = dict(verification_report)
        closure_checks = list(closure_verification.get("checks", []) or [])
        closure_checks.extend([
            {
                "name": "render_validation",
                "status": "PASS" if render_validation.get("available") and render_validation.get("passed") else "FAIL",
            },
            {"name": "style_lint", "status": "PASS" if style_lint_report.get("passed") else "FAIL"},
            {"name": "heading_levels", "status": "PASS" if heading_check.get("passed") else "FAIL"},
            {"name": "toc_entries", "status": "PASS" if not toc_check.get("failure_count") else "FAIL"},
            {
                "name": "citation_alignment",
                "status": "PASS" if citation_alignment_report.get("passed") else "FAIL",
            },
        ])
        closure_verification["checks"] = closure_checks
        advisor_feedback_closure = build_feedback_closure_report(
            items=advisor_feedback_items,
            output_text=output_text,
            docx_verification=closure_verification,
            evidence_locations=evidence_locations,
        )
    else:
        advisor_feedback_closure = {
            "available": False,
            "skipped": True,
            "reason": "not_advisor_feedback",
            "passed": True,
            "item_count": 0,
            "resolved_count": 0,
            "unresolved_count": 0,
            "items": [],
        }
    closure_path = Path(result.artifact_paths["revision_report_path"]).parent / "advisor_feedback_closure.json"
    closure_path.write_text(json.dumps(advisor_feedback_closure, ensure_ascii=False, indent=2), encoding="utf-8")
    extraction_path = Path(result.artifact_paths["revision_report_path"]).parent / "teacher_feedback_extraction.json"
    extraction_path.write_text(json.dumps(extracted_teacher_feedback, ensure_ascii=False, indent=2), encoding="utf-8")

    failures: List[str] = []
    if cover_check["failure_count"]:
        failures.extend(cover_check["failures"])
    if run_summary_check["failure_count"]:
        failures.extend(run_summary_check["failures"])
    if spec.get("require_citation_superscript", False) and citation_check["failed_run_count"]:
        failures.append("body_citation_superscript_failed")
    if heading_check["failure_count"]:
        failures.extend(heading_check["failures"])
    if toc_check["failure_count"]:
        failures.extend(toc_check["failures"])
    if reference_check["failure_count"]:
        failures.extend(reference_check["failures"])
    if spec.get("require_citation_alignment_report", False) or spec.get("required_body_citation_numbers"):
        failures.extend(
            f"citation_alignment:{item}"
            for item in list(citation_alignment_report.get("structural_failures", []) or [])
        )
    if verify and verification_report.get("overall_result") != "PASS":
        failures.append(f"docx_verification:{verification_report.get('overall_result')}")
    if not bool(render_validation.get("available", False)):
        failures.append("render_validation_unavailable")
    if not bool(render_validation.get("passed", False)):
        failures.append("render_validation_failed")
    if enforce_final_pass and not bool(format_contract_report.get("passed", False)):
        failures.append("format_contract_failed")
    if revision_type == "advisor_feedback" and not bool(advisor_feedback_closure.get("passed", False)):
        failures.append("advisor_feedback_closure_failed")

    promotion_report: Dict[str, Any] = {"skipped": True, "reason": "revision_not_fully_verified"}
    if revision_type != "advisor_feedback":
        promotion_report = {"skipped": True, "reason": "not_advisor_feedback"}
    elif not failures:
        try:
            teacher_name = str(metadata.get("teacher_name") or metadata.get("advisor") or "").strip()
            if not teacher_name:
                raise AdvisorFeedbackError("导师意见闭环后缺少指导教师姓名，不能写入教师专属档案。")
            promotion_report = record_closed_teacher_requirements(
                teacher_name,
                list(advisor_feedback_closure.get("items", []) or []),
                revision_id=str(output_path),
            )
        except (AdvisorFeedbackError, TeacherRequirementError) as exc:
            failures.append("advisor_feedback_promotion_failed")
            promotion_report = {"skipped": True, "reason": str(exc)}
    promotion_path = Path(result.artifact_paths["revision_report_path"]).parent / "advisor_feedback_promotion.json"
    promotion_path.write_text(json.dumps(promotion_report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "source_docx": str(source_path),
        "metadata_file": str(metadata_path),
        "revision_spec": str(spec_path),
        "output_path": str(output_path),
        "verification_path": result.verification_path,
        "overall_result": result.overall_result,
        "artifact_paths": result.artifact_paths,
        "template_comparison": template_comparison,
        "heading_level_adjustments": heading_level_adjustments,
        "paragraph_replacements": paragraph_replacements,
        "abstract_override": abstract_override,
        "citation_summary": citation_summary,
        "cover_check": cover_check,
        "run_summary_check": run_summary_check,
        "citation_check": citation_check,
        "heading_check": heading_check,
        "toc_check": toc_check,
        "reference_check": reference_check,
        "citation_alignment_report": citation_alignment_report,
        "advisor_feedback_closure": advisor_feedback_closure,
        "advisor_feedback_closure_path": str(closure_path),
        "teacher_feedback_extraction": extracted_teacher_feedback,
        "teacher_feedback_extraction_path": str(extraction_path),
        "unmapped_teacher_feedback_ids": unmapped_feedback_ids,
        "advisor_feedback_promotion": promotion_report,
        "advisor_feedback_promotion_path": str(promotion_path),
        "render_validation": render_validation,
        "format_contract": format_contract_report,
        "docx_verification_overall_result": verification_report.get("overall_result"),
        "failures": failures,
    }
    monitor_status_path = write_monitor_status(
        metadata,
        local_stage="修订验收完成" if not failures else "修订验收未通过",
        local_status=(
            "待按导师意见修改"
            if revision_type == "advisor_feedback" and failures
            else "验收失败"
            if failures
            else "验收通过，待发布终稿"
        ),
        blocking_reasons=failures,
        output_path=output_path,
    )
    summary["monitor_status_path"] = str(monitor_status_path)
    evidence_path = Path(result.artifact_paths["revision_report_path"]).parent / "revision_execution.json"
    evidence_path.write_text(json.dumps({
        "source_docx": str(source_path), "output_path": str(output_path),
        "paragraph_replacements": paragraph_replacements,
        "heading_renames": dict(spec.get("heading_renames") or {}),
        "failures": failures,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    if failures and enforce_final_pass:
        # 失败稿只能留在 artifacts 的阻断目录，禁止误落到学生 output 根目录，
        # 避免用户把未通过的 Word 误认为可提交稿。
        blocked_dir = Path(result.artifact_paths["revision_report_path"]).parent / "blocked_drafts"
        blocked_dir.mkdir(parents=True, exist_ok=True)
        blocked_path = blocked_dir / output_path.name
        try:
            output_path.replace(blocked_path)
            summary["blocked_output_path"] = str(blocked_path)
        except OSError as exc:
            summary["blocked_output_path"] = ""
            summary["blocked_output_error"] = str(exc)
        raise AssertionError(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main() -> None:
    raise SystemExit(
        "安全修订入口已被禁用为独立正式入口。请使用 src.core.formal_entry；"
        "它会先按官方模板重建框架，再将本模块作为内部修订步骤调用。"
    )
    parser = argparse.ArgumentParser(description="使用 UTF-8 元数据文件安全修订国开论文。")
    parser.add_argument("--source-docx", required=True, help="待修订的源 Word 路径")
    parser.add_argument("--metadata-file", required=True, help="UTF-8 JSON/YAML 元数据文件")
    parser.add_argument("--revision-spec", required=True, help="修订规则 JSON/YAML 文件")
    parser.add_argument(
        "--official-template-baseline",
        default=str(DEFAULT_GUOKAI_BASELINE),
        help="用户提供的国开官方样式模板，用于与仓库内模板做同构校验",
    )
    parser.add_argument("--skip-verify", action="store_true", help="仅调试时跳过最终 verify")
    args = parser.parse_args()

    summary = run_safe_revision(
        source_docx=args.source_docx,
        metadata_file=args.metadata_file,
        revision_spec=args.revision_spec,
        official_template_baseline=args.official_template_baseline,
        verify=not args.skip_verify,
        enforce_final_pass=True,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

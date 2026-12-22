# -*- coding: utf-8 -*-
"""
国家开放大学非学位论文模板真值策略。

统一约束：
1. 运行时排版真值只认官方同构模板 guokaida_template.docx。
2. guokai_reference_sample.docx 只能作为正文风格锚点或历史兼容样本。
3. docxtpl 缓存模板必须带来源元数据，避免继续混入旧范文来源。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict
import hashlib
import json
import zipfile

from docx import Document
from lxml import etree

from .project_paths import get_project_paths
from .docx_parser import quick_parse_docx


GUOKAI_OFFICIAL_TEMPLATE_NAME = "guokaida_template.docx"
# 正式生成链路只允许以下两份母版。其它模板仅可作为历史材料或样式
# 参考，不能被正式入口选中。
GUOKAI_FIXED_THESIS_TEMPLATE_NAME = GUOKAI_OFFICIAL_TEMPLATE_NAME
GUOKAI_FIXED_PROPOSAL_TEMPLATE_NAME = "guangxi_open_university_proposal_official_baseline.docx"
GUOKAI_RULE_PACK_OFFICIAL_DIR = (
    get_project_paths().config_dir
    / "rule_packs"
    / "guokai_guangxi"
    / "administration_undergrad"
    / "assets"
    / "official"
)
GUOKAI_OFFICIAL_BASELINE_DOCX = str(GUOKAI_RULE_PACK_OFFICIAL_DIR / "（非学位）国家开放大学本科毕业论文排版装订样式.docx")
GUOKAI_WRITING_SPEC_DOCX = str(GUOKAI_RULE_PACK_OFFICIAL_DIR / "国家开放大学非学位毕业论文（设计）写作规范.docx")
GUOKAI_REFERENCE_SAMPLE_NAME = "guokai_reference_sample.docx"
GUOKAI_DOCXTPL_TEMPLATE_NAME = "guokai_thesis_docxtpl_template.docx"
GUOKAI_DOCXTPL_TEMPLATE_META_NAME = "guokai_thesis_docxtpl_template.meta.json"
GUOKAI_TOC_DELIVERY_MODE = "static_sync"
GUOKAI_DOCXTPL_TEMPLATE_VERSION = "official-v1"
WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
GUOKAI_BASELINE_SIGNATURE_FIELDS = (
    "table_count",
    "section_count",
    "toc_field_count",
    "page_number_field_count",
    "has_reference_page_break_before_title",
    "first_table_shape",
    "first_table_texts",
    "cover_table_key_labels",
    "front_matter_titles",
    "front_matter_positions",
    "section_page_number_formats",
    "section_page_number_starts",
    "section_layouts",
)


def resolve_template_path(template_name_or_path: str | Path) -> Path:
    """兼容模板名、仓库相对路径和绝对路径。"""
    raw = str(template_name_or_path or "").strip()
    if not raw:
        return get_project_paths().templates_dir

    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()

    project_paths = get_project_paths()
    repo_candidate = (project_paths.repo_root / candidate).resolve()
    if repo_candidate.exists():
        return repo_candidate
    return project_paths.template_path(raw).resolve()


def template_basename(template_name_or_path: str | Path) -> str:
    return Path(str(template_name_or_path or "").strip()).name.lower()


def is_guokai_profile(profile: Any) -> bool:
    name = str(getattr(profile, "name", "") or "").strip().lower()
    school_name = str(getattr(profile, "school_name", "") or "").strip()
    school_scope_key = str(getattr(profile, "school_scope_key", "") or "").strip().lower()
    return (
        name.startswith("guokai")
        or school_scope_key.startswith("guokai")
        or "国家开放大学" in school_name
    )


def is_guokai_official_template(template_name_or_path: str | Path) -> bool:
    return template_basename(template_name_or_path) == GUOKAI_OFFICIAL_TEMPLATE_NAME


def is_guokai_reference_sample(template_name_or_path: str | Path) -> bool:
    return template_basename(template_name_or_path) == GUOKAI_REFERENCE_SAMPLE_NAME


def get_guokai_official_template_path() -> Path:
    return get_fixed_thesis_template_path()


def get_fixed_thesis_template_path() -> Path:
    """返回国开正文唯一正式母版。"""
    path = resolve_template_path(GUOKAI_FIXED_THESIS_TEMPLATE_NAME)
    if not path.is_file():
        raise FileNotFoundError(f"国开正文固定母版不存在：{path}")
    return path


def get_fixed_proposal_template_path() -> Path:
    """返回国开开题报告唯一正式母版。"""
    path = resolve_template_path(GUOKAI_FIXED_PROPOSAL_TEMPLATE_NAME)
    if not path.is_file():
        raise FileNotFoundError(f"国开开题报告固定母版不存在：{path}")
    return path


def require_fixed_template_path(template_name_or_path: str | Path, *, document_type: str) -> Path:
    """校验正式入口没有混用旧稿、演示稿或临时模板。"""
    expected = (
        GUOKAI_FIXED_PROPOSAL_TEMPLATE_NAME
        if str(document_type).strip().lower() in {"proposal", "开题报告"}
        else GUOKAI_FIXED_THESIS_TEMPLATE_NAME
    )
    actual = template_basename(template_name_or_path)
    if actual != expected.lower():
        raise ValueError(f"国开正式{document_type}只能使用固定母版 {expected}，当前为 {template_name_or_path}")
    return resolve_template_path(expected)


def get_guokai_official_baseline_path(override_path: str | Path = "") -> Path:
    raw = str(override_path or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(GUOKAI_OFFICIAL_BASELINE_DOCX).expanduser().resolve()


def get_guokai_writing_spec_path(override_path: str | Path = "") -> Path:
    raw = str(override_path or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(GUOKAI_WRITING_SPEC_DOCX).expanduser().resolve()


def get_guokai_docxtpl_template_path() -> Path:
    return resolve_template_path(GUOKAI_DOCXTPL_TEMPLATE_NAME)


def get_guokai_docxtpl_meta_path() -> Path:
    return resolve_template_path(GUOKAI_DOCXTPL_TEMPLATE_META_NAME)


def file_sha256(path: str | Path) -> str:
    resolved = Path(path).expanduser().resolve()
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_docxtpl_cache_metadata(*, source_template_path: str | Path) -> Dict[str, object]:
    resolved = Path(source_template_path).expanduser().resolve()
    return {
        "source_template": resolved.name,
        "source_template_path": str(resolved),
        "source_sha256": file_sha256(resolved),
        "toc_delivery_mode": GUOKAI_TOC_DELIVERY_MODE,
        "template_version": GUOKAI_DOCXTPL_TEMPLATE_VERSION,
    }


def read_docxtpl_cache_metadata() -> Dict[str, object]:
    meta_path = get_guokai_docxtpl_meta_path()
    if not meta_path.exists():
        return {}
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_docxtpl_cache_metadata(metadata: Dict[str, object]) -> Path:
    meta_path = get_guokai_docxtpl_meta_path()
    meta_path.write_text(json.dumps(dict(metadata or {}), ensure_ascii=False, indent=2), encoding="utf-8")
    return meta_path


def build_layout_template_info(
    *,
    profile: Any,
    layout_template_mode: str,
    runtime_template_path: str | Path,
    legacy_reference_sample_used: bool = False,
) -> Dict[str, object]:
    source_path = get_guokai_official_template_path() if is_guokai_profile(profile) else resolve_template_path(runtime_template_path)
    runtime_path = resolve_template_path(runtime_template_path)
    baseline_report = collect_guokai_official_template_baseline_report(profile=profile)
    toc_delivery_mode = str(
        getattr(profile, "toc_delivery_mode", "") or (
            GUOKAI_TOC_DELIVERY_MODE if is_guokai_profile(profile) else ""
        )
    ).strip()
    payload = {
        "layout_template_source": source_path.name,
        "layout_template_path": str(source_path),
        "layout_template_sha256": file_sha256(source_path),
        "layout_template_mode": str(layout_template_mode or "").strip(),
        "runtime_template_name": runtime_path.name,
        "runtime_template_path": str(runtime_path),
        "legacy_reference_sample_used": bool(legacy_reference_sample_used),
        "toc_delivery_mode": toc_delivery_mode,
        "template_version": GUOKAI_DOCXTPL_TEMPLATE_VERSION if is_guokai_profile(profile) else "",
    }
    if baseline_report.get("required", False):
        payload.update(
            {
                "official_baseline_docx": str(baseline_report.get("official_baseline_docx", "") or ""),
                "official_baseline_signature": dict(baseline_report.get("official_baseline_signature", {}) or {}),
                "runtime_template_signature": dict(baseline_report.get("runtime_template_signature", {}) or {}),
                "official_template_baseline_check": bool(baseline_report.get("passed", False)),
                "official_template_baseline_mismatches": list(baseline_report.get("mismatched_fields", []) or []),
            }
        )
    return payload


def collect_guokai_writing_spec_report(
    writing_spec_docx: str | Path = "",
) -> Dict[str, object]:
    """记录国开附件4写作、引用和参考文献规范真值。

    该文件不是排版结构模板，不与 guokaida_template.docx 做同构比较。
    """

    spec_path = get_guokai_writing_spec_path(writing_spec_docx)
    if not spec_path.exists():
        return {
            "available": False,
            "required": True,
            "passed": False,
            "writing_spec_docx": str(spec_path),
            "sha256": "",
            "size_bytes": 0,
            "mode": "writing_citation_reference_rules",
            "error": f"国开附件4写作规范文档不存在：{spec_path}",
        }
    return {
        "available": True,
        "required": True,
        "passed": True,
        "writing_spec_docx": str(spec_path),
        "sha256": file_sha256(spec_path),
        "size_bytes": spec_path.stat().st_size,
        "mode": "writing_citation_reference_rules",
    }


def _extract_front_matter_positions(paragraphs: list[str]) -> Dict[str, int]:
    targets = ("目录", "摘要", "参考文献")
    positions: Dict[str, int] = {}
    for index, text in enumerate(paragraphs):
        normalized = str(text or "").strip()
        if normalized in targets and normalized not in positions:
            positions[normalized] = index
    return positions


def _extract_first_table_texts(parsed) -> list[str]:
    if not parsed.tables:
        return []
    values: list[str] = []
    for row in parsed.tables[0].rows:
        for cell in row:
            cleaned = str(cell or "").strip()
            if cleaned:
                values.append(cleaned)
    return values


def _extract_cover_table_key_labels(first_table_texts: list[str]) -> list[str]:
    labels = {
        "国家开放大学 / 本科毕业论文",
        "题目",
        "姓名",
        "学号",
        "专业",
        "学习中心",
        "指导教师",
        "教育层次",
    }
    return [item for item in first_table_texts if item in labels]


def _extract_section_page_number_signature(docx_path: Path) -> tuple[list[str], list[int | None]]:
    formats: list[str] = []
    starts: list[int | None] = []
    with zipfile.ZipFile(docx_path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    section_nodes = root.xpath("//w:sectPr", namespaces=WORD_NS)
    for section_node in section_nodes:
        page_number_node = section_node.find("w:pgNumType", namespaces=WORD_NS)
        if page_number_node is None:
            formats.append("")
            starts.append(None)
            continue
        page_format = page_number_node.get(f"{{{WORD_NS['w']}}}fmt", "") or ""
        start_value = page_number_node.get(f"{{{WORD_NS['w']}}}start", "") or ""
        formats.append(page_format or "decimal")
        starts.append(int(start_value) if str(start_value).isdigit() else None)
    return formats, starts


def _extract_section_layout_signature(docx_path: Path) -> list[Dict[str, float]]:
    document = Document(str(docx_path))
    layouts: list[Dict[str, float]] = []
    for section in document.sections:
        layouts.append(
            {
                "top_margin_cm": round(float(section.top_margin.cm), 2),
                "bottom_margin_cm": round(float(section.bottom_margin.cm), 2),
                "left_margin_cm": round(float(section.left_margin.cm), 2),
                "right_margin_cm": round(float(section.right_margin.cm), 2),
                "header_distance_cm": round(float(section.header_distance.cm), 2),
                "footer_distance_cm": round(float(section.footer_distance.cm), 2),
            }
        )
    return layouts


def extract_docx_layout_signature(docx_path: str | Path) -> Dict[str, object]:
    """提取用于国开模板同构校验的结构签名。"""
    resolved = Path(docx_path).expanduser().resolve()
    parsed = quick_parse_docx(resolved)
    first_table_shape = []
    if parsed.tables:
        first_table_shape = [len(row) for row in parsed.tables[0].rows]
    first_table_texts = _extract_first_table_texts(parsed)
    front_matter_positions = _extract_front_matter_positions(list(parsed.paragraphs or []))
    section_page_number_formats, section_page_number_starts = _extract_section_page_number_signature(resolved)
    return {
        "path": str(resolved),
        "table_count": parsed.table_count,
        "section_count": parsed.section_count,
        "toc_field_count": parsed.toc_field_count,
        "page_number_field_count": parsed.page_number_field_count,
        "has_reference_page_break_before_title": parsed.has_reference_page_break_before_title,
        "first_table_shape": first_table_shape,
        "first_table_texts": first_table_texts,
        "cover_table_key_labels": _extract_cover_table_key_labels(first_table_texts),
        "front_matter_titles": list(front_matter_positions.keys()),
        "front_matter_positions": front_matter_positions,
        "section_page_number_formats": section_page_number_formats,
        "section_page_number_starts": section_page_number_starts,
        "section_layouts": _extract_section_layout_signature(resolved),
        "heading_titles": [
            str(getattr(item, "text", "") or "").strip()
            for item in list(parsed.headings or [])[:8]
        ],
    }


def compare_docx_layout_signature(
    baseline_docx_path: str | Path,
    candidate_docx_path: str | Path,
) -> Dict[str, object]:
    """比较两个 docx 的结构签名，供官方模板真值锁定使用。"""
    baseline = extract_docx_layout_signature(baseline_docx_path)
    candidate = extract_docx_layout_signature(candidate_docx_path)
    mismatched_fields = [
        field_name
        for field_name in GUOKAI_BASELINE_SIGNATURE_FIELDS
        if baseline.get(field_name) != candidate.get(field_name)
    ]
    return {
        "matches": not mismatched_fields,
        "baseline": baseline,
        "candidate": candidate,
        "mismatched_fields": mismatched_fields,
    }


def collect_guokai_official_template_baseline_report(
    *,
    profile: Any = None,
    official_baseline_docx: str | Path = "",
    runtime_template_docx: str | Path = "",
) -> Dict[str, object]:
    if profile is not None and not is_guokai_profile(profile):
        return {
            "available": False,
            "required": False,
            "passed": True,
            "official_baseline_docx": "",
            "runtime_template_docx": "",
            "official_baseline_signature": {},
            "runtime_template_signature": {},
            "mismatched_fields": [],
        }

    baseline_path = get_guokai_official_baseline_path(
        official_baseline_docx or getattr(profile, "official_baseline_docx", "")
    )
    runtime_path = (
        resolve_template_path(runtime_template_docx)
        if str(runtime_template_docx or "").strip()
        else get_guokai_official_template_path()
    )
    if not baseline_path.exists():
        return {
            "available": False,
            "required": True,
            "passed": False,
            "official_baseline_docx": str(baseline_path),
            "runtime_template_docx": str(runtime_path),
            "official_baseline_signature": {},
            "runtime_template_signature": {},
            "mismatched_fields": ["official_baseline_docx_missing"],
            "error": f"官方样式文档不存在：{baseline_path}",
        }
    if not runtime_path.exists():
        return {
            "available": False,
            "required": True,
            "passed": False,
            "official_baseline_docx": str(baseline_path),
            "runtime_template_docx": str(runtime_path),
            "official_baseline_signature": {},
            "runtime_template_signature": {},
            "mismatched_fields": ["runtime_template_docx_missing"],
            "error": f"运行时镜像模板不存在：{runtime_path}",
        }

    comparison = compare_docx_layout_signature(
        baseline_docx_path=baseline_path,
        candidate_docx_path=runtime_path,
    )
    return {
        "available": True,
        "required": True,
        "passed": bool(comparison.get("matches", False)),
        "official_baseline_docx": str(baseline_path),
        "runtime_template_docx": str(runtime_path),
        "official_baseline_signature": dict(comparison.get("baseline", {}) or {}),
        "runtime_template_signature": dict(comparison.get("candidate", {}) or {}),
        "mismatched_fields": list(comparison.get("mismatched_fields", []) or []),
    }


def ensure_guokai_official_template_baseline(
    *,
    profile: Any = None,
    official_baseline_docx: str | Path = "",
    runtime_template_docx: str | Path = "",
) -> Dict[str, object]:
    report = collect_guokai_official_template_baseline_report(
        profile=profile,
        official_baseline_docx=official_baseline_docx,
        runtime_template_docx=runtime_template_docx,
    )
    if not report.get("required", False):
        return report
    if not report.get("available", False):
        raise FileNotFoundError(str(report.get("error", "国开官方样式模板基线不可用")))
    if not report.get("passed", False):
        raise AssertionError(
            "仓库内 guokaida_template.docx 与国开官方样式文档结构不一致："
            + ",".join(report.get("mismatched_fields", []))
        )
    return report

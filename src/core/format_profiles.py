"""
学校格式档案配置。

这一层先只做低风险抽象：
- 默认仍保持当前国家开放大学模板行为
- 允许后续按学校扩展封面、目录、模板路径和页码规则
- 支持从外部 JSON/YAML 文件加载学校档案，降低接入新学校时的代码改动成本
"""

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Dict, Mapping, Optional
import json

from .guokai_template_policy import (
    GUOKAI_DOCXTPL_TEMPLATE_NAME,
    GUOKAI_FIXED_PROPOSAL_TEMPLATE_NAME,
    GUOKAI_FIXED_THESIS_TEMPLATE_NAME,
    GUOKAI_OFFICIAL_TEMPLATE_NAME,
    GUOKAI_REFERENCE_SAMPLE_NAME,
    GUOKAI_TOC_DELIVERY_MODE,
    is_guokai_profile,
    template_basename,
)
from .project_paths import get_project_paths

try:
    import yaml
except Exception:  # pragma: no cover - yaml 缺失时仍保留 json 能力
    yaml = None


DEFAULT_SCHOOL_PROFILE = "guokai_default"


@dataclass(frozen=True)
class SchoolFormatProfile:
    """学校论文/开题报告格式档案。"""

    name: str
    display_name: str
    school_name: str = "国家开放大学"
    proposal_template_docx: str = "proposal_template.docx"
    thesis_template_docx: str = "guokaida_template.docx"
    # 正式入口使用的唯一母版名称；历史字段保留用于兼容规则包读取。
    fixed_proposal_template_name: str = "guangxi_open_university_proposal_official_baseline.docx"
    fixed_thesis_template_name: str = "guokaida_template.docx"
    body_reference_docx: str = "guokai_reference_sample.docx"
    proposal_render_mode: str = "builder"
    thesis_render_mode: str = "builder"
    page_margin_top_cm: float = 2.6
    page_margin_bottom_cm: float = 2.6
    page_margin_left_cm: float = 3.0
    page_margin_right_cm: float = 3.0
    page_header_distance_cm: float = 1.8
    page_footer_distance_cm: float = 1.8
    required_cover_fields: Mapping[str, str] = field(
        default_factory=lambda: {
            "school_name": "学校",
            "branch_school": "分校",
            "college": "分部/学院（分校）",
            "learning_center": "学习中心",
            "student_name": "姓名",
            "student_id": "学号",
            "major": "专业",
            "thesis_title": "题目",
            "advisor": "指导老师",
        }
    )
    toc_policy: Mapping[str, object] = field(
        default_factory=lambda: {
            "require_auto_field": True,
            "page_break_after": True,
        }
    )
    page_number_policy: Mapping[str, object] = field(
        default_factory=lambda: {
            "front_matter_enabled": True,
            "body_enabled": True,
            "body_start": 1,
        }
    )
    reference_policy: Mapping[str, object] = field(
        default_factory=lambda: {
            "recent_years_window": 5,
            # 用户已确认：后续论文参考文献全部限定为近五年来源。
            "min_recent_ratio": 1.0,
            "domestic_chinese_only": True,
            "dedupe": True,
            "require_cited_only": True,
        }
    )
    style_anchor_docs: tuple[str, ...] = ("guokai_reference_sample.docx",)
    cover_field_order: tuple[str, ...] = (
        "branch_school",
        "college",
        "learning_center",
        "major",
        "student_name",
        "student_id",
        "advisor",
    )
    toc_depth_policy: int = 3
    toc_delivery_mode: str = "auto_field"
    title_language_policy: str = "zh_only_preferred"
    proposal_required_sections: tuple[str, ...] = (
        "研究背景",
        "研究目的",
        "研究方法",
        "论文框架",
    )
    thesis_required_sections: tuple[str, ...] = (
        "绪论",
        "结论",
        "参考文献",
    )
    render_validation_rules: Mapping[str, bool] = field(
        default_factory=lambda: {
            "cover_metadata_complete": True,
            "reference_no_duplicates": True,
            "reference_only_cited_items": True,
            "style_lint_passed": True,
            "toc_result_error_absent": True,
            "blank_numbered_page_absent": True,
        }
    )
    proposal_document_title: str = "本科毕业论文（设计）开题报告"
    thesis_document_title: str = "本科毕业论文"
    toc_title: str = "目录"
    toc_title_spaced: bool = False
    toc_update_hint_enabled: bool = True
    toc_page_break_after: bool = True
    toc_title_alignment: str = "center"
    toc_title_font_size_pt: float = 18.0
    toc_title_bold: bool = True
    toc_title_line_spacing: float = 1.0
    toc_title_space_before_pt: float = 24.0
    toc_title_space_after_pt: float = 24.0
    toc_entry_line_spacing_mode: str = "multiple"
    toc_entry_line_spacing_exact_pt: float = 20.0
    # 正文目录版式固定参考谢凤丽已确认样稿：三级层级分别为 0、0.65、1.30 cm，
    # 页码使用 15.20 cm 右对齐点引导制表位，避免各模块维护不同隐含数值。
    toc_entry_left_indent_cm_by_level: tuple[float, ...] = (0.0, 0.65, 1.30)
    toc_entry_tab_stop_cm: float = 15.20
    toc_entry_font_east_asia_by_level: tuple[str, ...] = ("黑体", "宋体", "宋体")
    toc_entry_font_size_pt: float = 12.0
    toc_entry_line_spacing: float = 1.15
    proposal_cover_labels: Mapping[str, str] = field(
        default_factory=lambda: {
            "major": "专    业",
            "student_name": "姓    名",
            "student_id": "学    号",
            "advisor": "指导老师",
        }
    )
    proposal_cover_school_font_size_pt: float = 24.0
    proposal_cover_school_space_before_pt: float = 60.0
    proposal_cover_school_space_after_pt: float = 24.0
    proposal_cover_document_font_size_pt: float = 18.0
    proposal_cover_document_space_before_pt: float = 12.0
    proposal_cover_document_space_after_pt: float = 36.0
    # 用户确认：封面题目使用小四（12 磅）。
    proposal_cover_title_font_size_pt: float = 12.0
    proposal_cover_title_space_before_pt: float = 24.0
    proposal_cover_title_space_after_pt: float = 48.0
    proposal_cover_date_enabled: bool = True
    proposal_cover_date_format: str = "%Y年%m月"
    proposal_cover_field_font_size_pt: float = 14.0
    proposal_cover_field_alignment: str = "center"
    proposal_cover_field_space_before_pt: float = 6.0
    proposal_cover_field_space_after_pt: float = 6.0
    proposal_cover_date_alignment: str = "center"
    proposal_cover_date_space_before_pt: float = 48.0
    thesis_cover_labels: Mapping[str, str] = field(
        default_factory=lambda: {
            "college": "分    部",
            "major": "专    业",
            "student_name": "姓    名",
            "student_id": "学    号",
            "advisor": "指导教师",
        }
    )
    thesis_cover_school_font_size_pt: float = 24.0
    thesis_cover_school_space_before_pt: float = 60.0
    thesis_cover_school_space_after_pt: float = 24.0
    thesis_cover_document_font_size_pt: float = 18.0
    thesis_cover_document_space_before_pt: float = 12.0
    thesis_cover_document_space_after_pt: float = 36.0
    # 用户确认：封面题目使用小四（12 磅）。
    thesis_cover_title_font_size_pt: float = 12.0
    thesis_cover_title_space_before_pt: float = 24.0
    thesis_cover_title_space_after_pt: float = 48.0
    thesis_cover_layout: str = "table"
    thesis_cover_show_school_name: bool = True
    thesis_cover_title_label: str = ""
    thesis_cover_date_enabled: bool = True
    thesis_cover_date_format: str = "%Y年%m月"
    thesis_cover_label_width_cm: float = 3.5
    thesis_cover_value_width_cm: float = 6.0
    thesis_cover_field_font_size_pt: float = 14.0
    thesis_cover_label_alignment: str = "right"
    thesis_cover_value_alignment: str = "center"
    thesis_cover_field_space_before_pt: float = 4.0
    thesis_cover_field_space_after_pt: float = 4.0
    thesis_cover_date_alignment: str = "center"
    thesis_cover_date_space_before_pt: float = 48.0
    thesis_college_default: str = "广西开放大学"
    proposal_branch_default: str = "贵港开放大学"
    proposal_learning_center_default: str = "桂平市学习中心"
    proposal_header_prefix: str = "桂平开放大学、学习中心"
    proposal_header_template: str = "{prefix}: {branch}、{center} 专业：{major}"
    proposal_reference_template_name: str = "proposal_reference.docx"
    proposal_docxtpl_template_name: str = "proposal_template.docx"
    proposal_fallback_template_name: str = "template.docx"
    thesis_template_name: str = "thesis_template_standard.docx"
    official_baseline_docx: str = r"F:\Data Set\（非学位）国家开放大学本科毕业论文排版装订样式.docx"
    writing_spec_docx: str = ""
    official_format_doc: str = ""
    official_format_mirror_docx: str = ""
    thesis_template_clear_body: bool = True
    thesis_front_matter_clear_header_footer: bool = True
    thesis_front_matter_section_after_cover: bool = True
    thesis_body_section_break_after_toc: bool = True
    thesis_front_matter_order: tuple[str, ...] = ("toc", "abstract_cn", "abstract_en")
    thesis_toc_section_start: str = "new_page"
    thesis_front_matter_has_page_number: bool = False
    thesis_front_matter_page_number_start: int = 1
    thesis_front_matter_page_number_format: str = "upperRoman"
    thesis_body_section_after_abstract: bool = True
    thesis_body_section_start: str = "new_page"
    thesis_body_page_number_enabled: bool = True
    thesis_body_page_number_start: int = 1
    body_page_number_format: str = "decimal"
    body_page_number_alignment: str = "center"
    body_first_line_indent_cm: float = 0.74
    body_line_spacing: float = 1.5
    body_line_spacing_mode: str = "multiple"
    body_line_spacing_exact_pt: float = 20.0
    body_space_before_pt: float = 0.0
    body_space_after_pt: float = 0.0
    body_indent_tolerance_cm: float = 0.15
    body_min_indent_ratio: float = 0.85
    heading1_page_break_before: bool = False
    heading1_numbering_style: str = "cn_dunhao"
    heading1_alignment: str = "left"
    heading1_font_size_pt: float = 18.0
    heading1_bold: bool = True
    heading1_first_line_indent_cm: float = 0.0
    heading1_space_before_pt: float = 24.0
    heading1_space_after_pt: float = 24.0
    heading1_line_spacing: float = 1.0
    heading2_numbering_style: str = "cn_paren"
    heading2_alignment: str = "left"
    heading2_font_size_pt: float = 15.0
    heading2_bold: bool = True
    heading2_first_line_indent_cm: float = 0.0
    heading2_space_before_pt: float = 18.0
    heading2_space_after_pt: float = 18.0
    heading2_line_spacing: float = 1.0
    heading3_alignment: str = "left"
    heading3_font_size_pt: float = 12.0
    heading3_bold: bool = True
    heading3_font_east_asia: str = "黑体"
    heading3_left_indent_cm: float = 0.74
    heading3_first_line_indent_cm: float = 0.0
    heading3_space_before_pt: float = 0.0
    heading3_space_after_pt: float = 0.0
    heading3_line_spacing: float = 1.5
    heading3_numbering_style: str = "arabic_dunhao"
    heading4_alignment: str = "left"
    heading4_font_size_pt: float = 12.0
    heading4_bold: bool = True
    heading4_font_east_asia: str = "楷体"
    heading4_left_indent_cm: float = 0.0
    heading4_first_line_indent_cm: float = 0.74
    heading4_space_before_pt: float = 6.0
    heading4_space_after_pt: float = 6.0
    heading4_line_spacing: float = 1.5
    heading4_numbering_style: str = "cn_paren_arabic"
    introduction_titles: tuple[str, ...] = ("绪论",)
    introduction_auto_number: bool = True
    abstract_title: str = "摘要"
    abstract_title_spaced: bool = False
    abstract_title_alignment: str = "center"
    abstract_title_font_size_pt: float = 18.0
    abstract_title_space_before_pt: float = 24.0
    abstract_title_space_after_pt: float = 24.0
    abstract_body_font_size_pt: float = 14.0
    abstract_body_first_line_indent_cm: float = 0.74
    abstract_body_line_spacing: float = 1.5
    abstract_body_line_spacing_mode: str = "multiple"
    abstract_body_line_spacing_exact_pt: float = 20.0
    abstract_body_space_before_pt: float = 0.0
    abstract_body_space_after_pt: float = 0.0
    abstract_en_title: str = "Abstract"
    abstract_en_title_alignment: str = "center"
    abstract_en_title_font_size_pt: float = 18.0
    abstract_en_title_bold: bool = True
    abstract_en_body_font_size_pt: float = 14.0
    abstract_en_body_first_line_indent_cm: float = 0.74
    abstract_en_body_line_spacing: float = 1.5
    abstract_en_body_line_spacing_mode: str = "multiple"
    abstract_en_body_line_spacing_exact_pt: float = 20.0
    abstract_en_body_space_before_pt: float = 0.0
    abstract_en_body_space_after_pt: float = 0.0
    keywords_label: str = "关键词："
    keywords_label_font_size_pt: float = 14.0
    keywords_value_font_size_pt: float = 14.0
    keywords_first_line_indent_cm: float = 0.74
    keywords_line_spacing: float = 1.5
    keywords_line_spacing_mode: str = "multiple"
    keywords_line_spacing_exact_pt: float = 20.0
    keywords_space_before_pt: float = 0.0
    keywords_space_after_pt: float = 0.0
    keywords_en_label: str = "Keywords: "
    keywords_en_label_font_size_pt: float = 14.0
    keywords_en_value_font_size_pt: float = 14.0
    keywords_en_first_line_indent_cm: float = 0.74
    keywords_en_line_spacing: float = 1.5
    keywords_en_line_spacing_mode: str = "multiple"
    keywords_en_line_spacing_exact_pt: float = 20.0
    keywords_en_space_before_pt: float = 0.0
    keywords_en_space_after_pt: float = 0.0
    acknowledgement_title: str = "致谢"
    acknowledgement_title_spaced: bool = False
    acknowledgement_title_alignment: str = "center"
    acknowledgement_title_font_size_pt: float = 14.0
    acknowledgement_title_bold: bool = True
    acknowledgement_body_font_size_pt: float = 12.0
    acknowledgement_body_line_spacing: float = 1.5
    acknowledgement_body_line_spacing_mode: str = "multiple"
    acknowledgement_body_line_spacing_exact_pt: float = 20.0
    acknowledgement_body_space_before_pt: float = 0.0
    acknowledgement_body_space_after_pt: float = 0.0
    references_title: str = "参考文献"
    references_title_alignment: str = "center"
    references_title_font_size_pt: float = 18.0
    references_title_bold: bool = True
    references_title_space_before_pt: float = 24.0
    references_title_space_after_pt: float = 24.0
    references_new_page: bool = True
    references_body_font_size_pt: float = 12.0
    references_line_spacing: float = 1.5
    references_line_spacing_mode: str = "multiple"
    references_line_spacing_exact_pt: float = 20.0
    references_hanging_indent_cm: float = 0.0
    references_alignment: str = "left"
    references_font_east_asia: str = "宋体"
    references_font_ascii: str = "Times New Roman"
    references_bold: bool = False
    references_recent_years_window: int = 5
    references_min_recent_ratio: float = 1.0
    figure_number_by_chapter: bool = False
    table_number_by_chapter: bool = False
    table_three_line_style: bool = False
    appendix_title: str = "附录"
    appendix_title_spaced: bool = False
    appendix_title_alignment: str = "center"
    appendix_title_font_size_pt: float = 14.0
    appendix_title_bold: bool = True
    appendix_body_font_size_pt: float = 12.0
    appendix_body_line_spacing: float = 1.5
    appendix_body_line_spacing_mode: str = "multiple"
    appendix_body_line_spacing_exact_pt: float = 20.0
    appendix_page_number_enabled: bool = False
    appendix_page_number_start: int = 1
    appendix_page_number_format: str = "decimal"
    appendix_section_start: str = "new_page"
    toc_header_image: str = ""
    body_header_image: str = ""
    body_header_image_required: bool = False
    header_image_width_cm: float = 16.0
    school_scope_key: str = ""
    school_scope_name: str = ""
    school_scope_aliases: tuple[str, ...] = ()
    major_scope_key: str = ""
    major_scope_name: str = ""
    major_scope_aliases: tuple[str, ...] = ()
    discipline_category: str = ""
    degree_level: str = ""
    document_type: str = "thesis"
    strict_scope_match: bool = False
    scope_tags: tuple[str, ...] = ()


_PROFILE_REGISTRY: Dict[str, SchoolFormatProfile] = {
    DEFAULT_SCHOOL_PROFILE: SchoolFormatProfile(
        name=DEFAULT_SCHOOL_PROFILE,
        display_name="国家开放大学默认模板",
        # 正式主链使用官方模板样式驱动的 builder。docxtpl 子文档无法稳定
        # 保留封面空字段、分节和页码，只保留为兼容渲染入口。
        thesis_render_mode="builder",
        thesis_template_docx="guokaida_template.docx",
        thesis_template_name="guokaida_template.docx",
        toc_delivery_mode="static_sync",
        thesis_template_clear_body=True,
        toc_title_spaced=True,
        toc_update_hint_enabled=False,
        abstract_title_spaced=True,
        thesis_front_matter_section_after_cover=True,
        thesis_body_section_break_after_toc=False,
        thesis_front_matter_has_page_number=True,
        thesis_front_matter_page_number_start=1,
        thesis_front_matter_page_number_format="upperRoman",
        thesis_body_section_after_abstract=True,
        body_page_number_format="decimal",
        heading1_page_break_before=False,
    ),
    "generic_undergrad": SchoolFormatProfile(
        name="generic_undergrad",
        display_name="通用本科模板",
        school_name="本科院校",
        proposal_document_title="本科毕业论文开题报告",
        thesis_document_title="本科毕业论文",
        thesis_college_default="",
        proposal_branch_default="",
        proposal_learning_center_default="",
        proposal_header_prefix="学校/学习中心",
        proposal_header_template="{prefix}: {branch} {center} 专业：{major}",
        thesis_cover_labels={
            "college": "学    院",
            "major": "专    业",
            "student_name": "姓    名",
            "student_id": "学    号",
            "advisor": "指导教师",
        },
    ),
}


def _external_profile_dir() -> Path:
    """返回外部学校档案目录。"""
    return get_project_paths().config_dir / "school_profiles"


def _coerce_profile_mapping(payload: Mapping[str, object], fallback_name: str = "") -> SchoolFormatProfile:
    """把字典数据安全转换为学校档案对象。"""
    allowed_fields = {item.name for item in fields(SchoolFormatProfile)}
    profile_data = {
        key: value
        for key, value in dict(payload or {}).items()
        if key in allowed_fields
    }
    profile_name = str(profile_data.get("name") or fallback_name or "").strip() or DEFAULT_SCHOOL_PROFILE
    profile_data["name"] = profile_name
    profile_data.setdefault("display_name", profile_name)
    profile = SchoolFormatProfile(**profile_data)
    _validate_profile_template_semantics(profile)
    return profile


def _validate_profile_template_semantics(profile: SchoolFormatProfile) -> None:
    """校验模板来源语义，防止国开链路回退到旧范文或通用模板。"""
    if not is_guokai_profile(profile):
        return

    thesis_template_name = template_basename(profile.thesis_template_name)
    thesis_template_docx = template_basename(profile.thesis_template_docx)
    if thesis_template_name != GUOKAI_OFFICIAL_TEMPLATE_NAME:
        raise ValueError(
            f"国开 profile 的 thesis_template_name 必须是 {GUOKAI_OFFICIAL_TEMPLATE_NAME}，当前为 {profile.thesis_template_name}"
        )
    if template_basename(getattr(profile, "fixed_thesis_template_name", GUOKAI_FIXED_THESIS_TEMPLATE_NAME)) != GUOKAI_OFFICIAL_TEMPLATE_NAME:
        raise ValueError(
            f"国开 profile 的 fixed_thesis_template_name 必须是 {GUOKAI_OFFICIAL_TEMPLATE_NAME}"
        )
    if template_basename(getattr(profile, "fixed_proposal_template_name", GUOKAI_FIXED_PROPOSAL_TEMPLATE_NAME)) != GUOKAI_FIXED_PROPOSAL_TEMPLATE_NAME:
        raise ValueError(
            "国开 profile 的 fixed_proposal_template_name 必须是 guangxi_open_university_proposal_official_baseline.docx"
        )
    if thesis_template_docx not in {"", GUOKAI_OFFICIAL_TEMPLATE_NAME, GUOKAI_DOCXTPL_TEMPLATE_NAME}:
        raise ValueError(
            "国开 profile 的 thesis_template_docx 只能指向官方模板链，"
            f"当前为 {profile.thesis_template_docx}"
        )
    if thesis_template_docx in {"thesis_template_standard.docx", GUOKAI_REFERENCE_SAMPLE_NAME}:
        raise ValueError("国开 profile 的 thesis_template_docx 不能回退到通用模板或旧范文样本。")
    if str(profile.toc_delivery_mode or "").strip() != GUOKAI_TOC_DELIVERY_MODE:
        raise ValueError(
            f"国开 profile 的 toc_delivery_mode 必须固定为 {GUOKAI_TOC_DELIVERY_MODE}，当前为 {profile.toc_delivery_mode}"
        )


def register_school_format_profile(profile: SchoolFormatProfile, overwrite: bool = True) -> SchoolFormatProfile:
    """注册学校档案，供运行时复用。"""
    _validate_profile_template_semantics(profile)
    if (not overwrite) and profile.name in _PROFILE_REGISTRY:
        return _PROFILE_REGISTRY[profile.name]
    _PROFILE_REGISTRY[profile.name] = profile
    return profile


def _read_profile_payload(profile_path: Path) -> Mapping[str, object]:
    """读取外部 profile 文件内容。"""
    path = profile_path.expanduser().resolve()
    suffix = path.suffix.lower()
    raw_text = path.read_text(encoding="utf-8-sig")

    if suffix == ".json":
        data = json.loads(raw_text)
    elif suffix in {".yaml", ".yml"}:
        if yaml is None:
            raise RuntimeError("当前环境缺少 PyYAML，无法读取 YAML 学校档案")
        data = yaml.safe_load(raw_text) or {}
    else:
        raise ValueError(f"不支持的学校档案格式: {path.suffix}")

    if not isinstance(data, Mapping):
        raise ValueError(f"学校档案内容必须是对象映射: {path}")
    return data


def load_school_format_profile_from_file(profile_path: str | Path, overwrite: bool = True) -> SchoolFormatProfile:
    """从外部 JSON/YAML 文件加载学校档案。"""
    path = Path(profile_path).expanduser().resolve()
    payload = _read_profile_payload(path)
    profile = _coerce_profile_mapping(payload, fallback_name=path.stem)
    return register_school_format_profile(profile, overwrite=overwrite)


def _iter_external_profile_candidates(profile_name: str) -> list[Path]:
    """推断 profile 名称可能对应的外部文件路径。"""
    normalized = str(profile_name or "").strip()
    if not normalized:
        return []

    candidates: list[Path] = []
    explicit_path = Path(normalized).expanduser()
    if explicit_path.suffix.lower() in {".json", ".yaml", ".yml"}:
        if explicit_path.is_absolute():
            candidates.append(explicit_path)
        else:
            candidates.append((get_project_paths().repo_root / explicit_path).resolve())
            candidates.append(explicit_path.resolve())

    base_dir = _external_profile_dir()
    for suffix in (".json", ".yaml", ".yml"):
        candidates.append(base_dir / f"{normalized}{suffix}")

    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key not in seen:
            seen.add(key)
            deduped.append(candidate)
    return deduped


def _try_load_external_profile(profile_name: str) -> Optional[SchoolFormatProfile]:
    """尝试按名称或路径加载外部学校档案。"""
    for candidate in _iter_external_profile_candidates(profile_name):
        if candidate.exists() and candidate.is_file():
            return load_school_format_profile_from_file(candidate)
    return None


def load_external_school_format_profiles(overwrite: bool = False) -> Dict[str, SchoolFormatProfile]:
    """批量加载 config/school_profiles 下的外部学校档案。"""
    loaded: Dict[str, SchoolFormatProfile] = {}
    profile_dir = _external_profile_dir()
    if not profile_dir.exists():
        return loaded

    for path in sorted(profile_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".json", ".yaml", ".yml"}:
            continue
        profile = load_school_format_profile_from_file(path, overwrite=overwrite)
        loaded[profile.name] = profile
    return loaded


def resolve_school_format_profile_name(profile_name: Optional[object]) -> str:
    """解析并兜底学校格式档案名称。"""
    if isinstance(profile_name, SchoolFormatProfile):
        return profile_name.name

    normalized = str(profile_name or "").strip()
    if not normalized:
        return DEFAULT_SCHOOL_PROFILE
    if normalized not in _PROFILE_REGISTRY:
        external_profile = _try_load_external_profile(normalized)
        if external_profile is None:
            return DEFAULT_SCHOOL_PROFILE
        return external_profile.name
    return normalized


def get_school_format_profile(profile_name: Optional[object] = None) -> SchoolFormatProfile:
    """按名称获取学校格式档案。"""
    resolved_name = resolve_school_format_profile_name(profile_name)
    return _PROFILE_REGISTRY[resolved_name]


def resolve_school_format_profile(profile: Optional[object] = None) -> SchoolFormatProfile:
    """兼容传入名称、档案对象、字典对象或空值。"""
    if isinstance(profile, SchoolFormatProfile):
        return profile
    if isinstance(profile, Mapping):
        return _coerce_profile_mapping(profile)
    if isinstance(profile, Path) and profile.is_dir():
        profile_file = profile / "profile.yaml"
        if not profile_file.is_file():
            raise FileNotFoundError(f"规则包目录缺少格式档案：{profile_file}")
        return load_school_format_profile_from_file(profile_file)
    return get_school_format_profile(profile)


def list_school_format_profiles() -> Dict[str, SchoolFormatProfile]:
    """列出当前已注册的学校格式档案。"""
    load_external_school_format_profiles(overwrite=False)
    return dict(_PROFILE_REGISTRY)

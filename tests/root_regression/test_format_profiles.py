from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory
import json

from src.core.docx_builder import DocxBuilder
from src.core.format_profiles import (
    DEFAULT_SCHOOL_PROFILE,
    get_school_format_profile,
    list_school_format_profiles,
    load_school_format_profile_from_file,
    resolve_school_format_profile,
    resolve_school_format_profile_name,
)
from src.core.guokai_template_policy import (
    GUOKAI_DOCXTPL_TEMPLATE_NAME,
    GUOKAI_OFFICIAL_TEMPLATE_NAME,
    GUOKAI_TOC_DELIVERY_MODE,
)
from src.core.proposal_builder import ProposalBuilder


def main() -> None:
    default_profile = get_school_format_profile()
    assert default_profile.name == DEFAULT_SCHOOL_PROFILE
    assert default_profile.school_name == "国家开放大学"
    assert default_profile.proposal_docxtpl_template_name == "proposal_template.docx"
    assert default_profile.toc_title_spaced is True
    assert default_profile.toc_update_hint_enabled is False
    assert default_profile.toc_page_break_after is True
    assert default_profile.toc_title_alignment == "center"
    assert default_profile.toc_title_font_size_pt == 18.0
    assert default_profile.toc_title_bold is True
    assert default_profile.toc_title_line_spacing == 1.0
    assert default_profile.toc_title_space_before_pt == 24.0
    assert default_profile.toc_title_space_after_pt == 24.0
    assert default_profile.proposal_cover_school_font_size_pt == 24.0
    assert default_profile.proposal_cover_document_space_after_pt == 36.0
    assert default_profile.proposal_cover_title_space_after_pt == 48.0
    assert default_profile.proposal_cover_date_enabled is True
    assert default_profile.proposal_cover_date_format == "%Y年%m月"
    assert default_profile.proposal_cover_field_alignment == "center"
    assert default_profile.proposal_cover_field_space_before_pt == 6.0
    assert default_profile.proposal_cover_field_space_after_pt == 6.0
    assert default_profile.proposal_cover_date_alignment == "center"
    assert default_profile.proposal_cover_date_space_before_pt == 48.0
    assert default_profile.thesis_cover_date_enabled is True
    assert default_profile.thesis_cover_school_space_before_pt == 60.0
    assert default_profile.thesis_cover_document_font_size_pt == 18.0
    assert default_profile.thesis_cover_title_font_size_pt == 18.0
    assert default_profile.thesis_cover_label_width_cm == 3.5
    assert default_profile.thesis_cover_value_width_cm == 6.0
    assert default_profile.thesis_cover_label_alignment == "right"
    assert default_profile.thesis_cover_field_space_before_pt == 4.0
    assert default_profile.thesis_cover_field_space_after_pt == 4.0
    assert default_profile.thesis_cover_date_alignment == "center"
    assert default_profile.thesis_cover_date_space_before_pt == 48.0
    assert default_profile.abstract_title == "摘要"
    assert default_profile.abstract_title_spaced is True
    assert default_profile.abstract_title_alignment == "center"
    assert default_profile.abstract_title_font_size_pt == 18.0
    assert default_profile.abstract_title_space_before_pt == 24.0
    assert default_profile.abstract_title_space_after_pt == 24.0
    assert default_profile.abstract_body_font_size_pt == 14.0
    assert default_profile.abstract_body_first_line_indent_cm == 0.74
    assert default_profile.abstract_body_line_spacing == 1.5
    assert default_profile.abstract_body_space_before_pt == 0.0
    assert default_profile.abstract_body_space_after_pt == 0.0
    assert default_profile.keywords_label == "关键词："
    assert default_profile.keywords_label_font_size_pt == 14.0
    assert default_profile.keywords_value_font_size_pt == 14.0
    assert default_profile.keywords_first_line_indent_cm == 0.74
    assert default_profile.keywords_line_spacing == 1.5
    assert default_profile.keywords_space_before_pt == 0.0
    assert default_profile.keywords_space_after_pt == 0.0
    assert default_profile.body_page_number_alignment == "center"
    assert default_profile.thesis_front_matter_section_after_cover is True
    assert default_profile.thesis_body_section_break_after_toc is False
    assert default_profile.thesis_front_matter_has_page_number is True
    assert default_profile.thesis_front_matter_page_number_start == 1
    assert default_profile.thesis_front_matter_page_number_format == "upperRoman"
    assert default_profile.thesis_body_section_after_abstract is True
    assert default_profile.thesis_body_page_number_enabled is True
    assert default_profile.thesis_body_page_number_start == 1
    assert default_profile.thesis_template_name == GUOKAI_OFFICIAL_TEMPLATE_NAME
    assert default_profile.thesis_template_docx == GUOKAI_DOCXTPL_TEMPLATE_NAME
    assert default_profile.official_baseline_docx.endswith("国家开放大学本科毕业论文排版装订样式.docx")
    assert default_profile.toc_delivery_mode == GUOKAI_TOC_DELIVERY_MODE
    assert default_profile.body_page_number_format == "decimal"
    assert default_profile.body_first_line_indent_cm == 0.74
    assert default_profile.body_line_spacing == 1.5
    assert default_profile.body_space_before_pt == 0.0
    assert default_profile.body_space_after_pt == 0.0
    assert default_profile.body_indent_tolerance_cm == 0.15
    assert default_profile.body_min_indent_ratio == 0.85
    assert default_profile.heading1_page_break_before is False
    assert default_profile.heading1_alignment == "left"
    assert default_profile.heading1_font_size_pt == 18.0
    assert default_profile.heading1_bold is True
    assert default_profile.heading1_first_line_indent_cm == 0.0
    assert default_profile.heading1_space_before_pt == 24.0
    assert default_profile.heading1_space_after_pt == 24.0
    assert default_profile.heading1_line_spacing == 1.0
    assert default_profile.heading2_alignment == "left"
    assert default_profile.heading2_font_size_pt == 15.0
    assert default_profile.heading2_bold is True
    assert default_profile.heading2_first_line_indent_cm == 0.0
    assert default_profile.heading2_space_before_pt == 18.0
    assert default_profile.heading2_space_after_pt == 18.0
    assert default_profile.heading2_line_spacing == 1.0
    assert default_profile.heading3_alignment == "left"
    assert default_profile.heading3_left_indent_cm == 0.74
    assert default_profile.heading3_first_line_indent_cm == 0.0
    assert default_profile.heading3_space_before_pt == 0.0
    assert default_profile.heading3_space_after_pt == 0.0
    assert default_profile.heading3_line_spacing == 1.5
    assert default_profile.heading3_numbering_style == "arabic_dunhao"
    assert default_profile.heading4_alignment == "left"
    assert default_profile.heading4_left_indent_cm == 0.0
    assert default_profile.heading4_first_line_indent_cm == 0.74
    assert default_profile.heading4_space_before_pt == 6.0
    assert default_profile.heading4_space_after_pt == 6.0
    assert default_profile.heading4_line_spacing == 1.5
    assert default_profile.heading4_numbering_style == "cn_paren_arabic"
    assert default_profile.title_language_policy == "zh_only_preferred"
    assert default_profile.cover_field_order[0] == "branch_school"
    assert default_profile.toc_depth_policy == 3
    assert default_profile.references_title == "参考文献"
    assert default_profile.references_title_alignment == "center"
    assert default_profile.references_title_font_size_pt == 18.0
    assert default_profile.references_title_bold is True
    assert default_profile.references_title_space_before_pt == 24.0
    assert default_profile.references_title_space_after_pt == 24.0
    assert default_profile.references_recent_years_window == 5
    assert default_profile.references_min_recent_ratio == 0.6
    assert "guokai_default" in list_school_format_profiles()
    assert resolve_school_format_profile_name("missing_profile") == DEFAULT_SCHOOL_PROFILE

    proposal_builder = ProposalBuilder()
    assert proposal_builder.profile.name == DEFAULT_SCHOOL_PROFILE

    generic_proposal_builder = ProposalBuilder(profile="generic_undergrad")
    assert generic_proposal_builder.profile.name == "generic_undergrad"

    docx_builder = DocxBuilder()
    assert docx_builder.profile.name == DEFAULT_SCHOOL_PROFILE
    docx_builder.add_references(["[1] 示例参考文献"], title=None)
    assert any(p.text == default_profile.references_title for p in docx_builder.doc.paragraphs)

    generic_docx_builder = DocxBuilder(profile="generic_undergrad")
    assert generic_docx_builder.profile.thesis_document_title == "本科毕业论文"

    mapping_profile = resolve_school_format_profile(
        {
            "name": "mapping_demo",
            "display_name": "映射测试模板",
            "school_name": "映射测试大学",
        }
    )
    assert mapping_profile.name == "mapping_demo"
    assert mapping_profile.school_name == "映射测试大学"

    try:
        resolve_school_format_profile(
            {
                "name": "guokai_invalid_profile",
                "display_name": "国开错误模板",
                "school_name": "国家开放大学",
                "thesis_template_name": "thesis_template_standard.docx",
                "toc_delivery_mode": "auto_field",
            }
        )
        raise AssertionError("国开错误模板未被阻断")
    except ValueError:
        pass

    with TemporaryDirectory(prefix="profile_file_test_") as temp_dir:
        profile_path = Path(temp_dir) / "custom_school.json"
        profile_path.write_text(
            json.dumps(
                {
                    "name": "custom_school",
                    "display_name": "自定义学校模板",
                    "school_name": "自定义大学",
                    "thesis_document_title": "本科毕业设计",
                    "toc_title_spaced": False,
                    "toc_update_hint_enabled": False,
                    "toc_title_alignment": "left",
                    "toc_title_font_size_pt": 17.0,
                    "toc_title_bold": False,
                    "toc_title_line_spacing": 1.2,
                    "toc_title_space_before_pt": 16.0,
                    "toc_title_space_after_pt": 10.0,
                    "proposal_cover_school_font_size_pt": 26.0,
                    "proposal_cover_document_space_after_pt": 30.0,
                    "proposal_cover_title_space_after_pt": 44.0,
                    "proposal_cover_date_enabled": False,
                    "proposal_cover_field_alignment": "left",
                    "proposal_cover_field_space_before_pt": 8.0,
                    "proposal_cover_field_space_after_pt": 2.0,
                    "proposal_cover_date_alignment": "right",
                    "proposal_cover_date_space_before_pt": 32.0,
                    "thesis_cover_school_space_before_pt": 66.0,
                    "thesis_cover_document_font_size_pt": 20.0,
                    "thesis_cover_title_font_size_pt": 19.0,
                    "thesis_cover_date_enabled": False,
                    "thesis_cover_label_width_cm": 4.2,
                    "thesis_cover_value_width_cm": 7.4,
                    "thesis_cover_label_alignment": "left",
                    "thesis_cover_field_space_before_pt": 5.0,
                    "thesis_cover_field_space_after_pt": 1.0,
                    "thesis_cover_date_alignment": "right",
                    "thesis_cover_date_space_before_pt": 30.0,
                    "abstract_title": "内容摘要",
                    "abstract_title_spaced": False,
                    "abstract_title_alignment": "left",
                    "abstract_title_font_size_pt": 16.0,
                    "abstract_title_space_before_pt": 18.0,
                    "abstract_title_space_after_pt": 12.0,
                    "abstract_body_font_size_pt": 13.0,
                    "abstract_body_first_line_indent_cm": 0.88,
                    "abstract_body_line_spacing": 1.75,
                    "abstract_body_space_before_pt": 1.0,
                    "abstract_body_space_after_pt": 3.0,
                    "keywords_label": "关键词词条：",
                    "keywords_label_font_size_pt": 13.0,
                    "keywords_value_font_size_pt": 12.0,
                    "keywords_first_line_indent_cm": 0.88,
                    "keywords_line_spacing": 1.75,
                    "keywords_space_before_pt": 1.0,
                    "keywords_space_after_pt": 2.0,
                    "body_page_number_alignment": "right",
                    "body_first_line_indent_cm": 0.92,
                    "body_line_spacing": 1.8,
                    "body_space_before_pt": 1.0,
                    "body_space_after_pt": 2.0,
                    "body_indent_tolerance_cm": 0.2,
                    "body_min_indent_ratio": 0.9,
                    "heading1_page_break_before": False,
                    "heading1_alignment": "center",
                    "heading1_font_size_pt": 17.0,
                    "heading1_bold": False,
                    "heading1_first_line_indent_cm": 0.5,
                    "heading1_space_before_pt": 20.0,
                    "heading1_space_after_pt": 12.0,
                    "heading1_line_spacing": 1.3,
                    "heading2_alignment": "right",
                    "heading2_font_size_pt": 14.0,
                    "heading2_bold": False,
                    "heading2_first_line_indent_cm": 0.6,
                    "heading2_space_before_pt": 14.0,
                    "heading2_space_after_pt": 9.0,
                    "heading2_line_spacing": 1.2,
                    "heading3_alignment": "right",
                    "heading3_left_indent_cm": 1.0,
                    "heading3_first_line_indent_cm": 0.2,
                    "heading3_space_before_pt": 6.0,
                    "heading3_space_after_pt": 3.0,
                    "heading3_line_spacing": 1.2,
                    "heading3_numbering_style": "arabic_dot",
                    "heading4_alignment": "center",
                    "heading4_left_indent_cm": 0.3,
                    "heading4_first_line_indent_cm": 0.5,
                    "heading4_space_before_pt": 4.0,
                    "heading4_space_after_pt": 2.0,
                    "heading4_line_spacing": 1.1,
                    "heading4_numbering_style": "ascii_paren_arabic",
                    "title_language_policy": "zh_only",
                    "cover_field_order": ["student_name", "major", "student_id", "advisor"],
                    "toc_depth_policy": 4,
                    "references_title": "参考资料",
                    "references_title_alignment": "left",
                    "references_title_font_size_pt": 16.0,
                    "references_title_bold": True,
                    "references_title_space_before_pt": 20.0,
                    "references_title_space_after_pt": 8.0,
                    "references_recent_years_window": 4,
                    "references_min_recent_ratio": 0.75,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        loaded_profile = load_school_format_profile_from_file(profile_path)
        assert loaded_profile.name == "custom_school"
        assert loaded_profile.school_name == "自定义大学"
        assert loaded_profile.toc_title_spaced is False
        assert loaded_profile.toc_update_hint_enabled is False
        assert loaded_profile.toc_title_alignment == "left"
        assert loaded_profile.toc_title_font_size_pt == 17.0
        assert loaded_profile.toc_title_bold is False
        assert loaded_profile.toc_title_line_spacing == 1.2
        assert loaded_profile.toc_title_space_before_pt == 16.0
        assert loaded_profile.toc_title_space_after_pt == 10.0
        assert loaded_profile.proposal_cover_school_font_size_pt == 26.0
        assert loaded_profile.proposal_cover_document_space_after_pt == 30.0
        assert loaded_profile.proposal_cover_title_space_after_pt == 44.0
        assert loaded_profile.proposal_cover_date_enabled is False
        assert loaded_profile.proposal_cover_field_alignment == "left"
        assert loaded_profile.proposal_cover_field_space_before_pt == 8.0
        assert loaded_profile.proposal_cover_field_space_after_pt == 2.0
        assert loaded_profile.proposal_cover_date_alignment == "right"
        assert loaded_profile.proposal_cover_date_space_before_pt == 32.0
        assert loaded_profile.thesis_cover_school_space_before_pt == 66.0
        assert loaded_profile.thesis_cover_document_font_size_pt == 20.0
        assert loaded_profile.thesis_cover_title_font_size_pt == 19.0
        assert loaded_profile.thesis_cover_date_enabled is False
        assert loaded_profile.thesis_cover_label_width_cm == 4.2
        assert loaded_profile.thesis_cover_value_width_cm == 7.4
        assert loaded_profile.thesis_cover_label_alignment == "left"
        assert loaded_profile.thesis_cover_field_space_before_pt == 5.0
        assert loaded_profile.thesis_cover_field_space_after_pt == 1.0
        assert loaded_profile.thesis_cover_date_alignment == "right"
        assert loaded_profile.thesis_cover_date_space_before_pt == 30.0
        assert loaded_profile.abstract_title == "内容摘要"
        assert loaded_profile.abstract_title_spaced is False
        assert loaded_profile.abstract_title_alignment == "left"
        assert loaded_profile.abstract_title_font_size_pt == 16.0
        assert loaded_profile.abstract_title_space_before_pt == 18.0
        assert loaded_profile.abstract_title_space_after_pt == 12.0
        assert loaded_profile.abstract_body_font_size_pt == 13.0
        assert loaded_profile.abstract_body_first_line_indent_cm == 0.88
        assert loaded_profile.abstract_body_line_spacing == 1.75
        assert loaded_profile.abstract_body_space_before_pt == 1.0
        assert loaded_profile.abstract_body_space_after_pt == 3.0
        assert loaded_profile.keywords_label == "关键词词条："
        assert loaded_profile.keywords_label_font_size_pt == 13.0
        assert loaded_profile.keywords_value_font_size_pt == 12.0
        assert loaded_profile.keywords_first_line_indent_cm == 0.88
        assert loaded_profile.keywords_line_spacing == 1.75
        assert loaded_profile.keywords_space_before_pt == 1.0
        assert loaded_profile.keywords_space_after_pt == 2.0
        assert loaded_profile.body_page_number_alignment == "right"
        assert loaded_profile.body_first_line_indent_cm == 0.92
        assert loaded_profile.body_line_spacing == 1.8
        assert loaded_profile.body_space_before_pt == 1.0
        assert loaded_profile.body_space_after_pt == 2.0
        assert loaded_profile.body_indent_tolerance_cm == 0.2
        assert loaded_profile.body_min_indent_ratio == 0.9
        assert loaded_profile.heading1_page_break_before is False
        assert loaded_profile.heading1_alignment == "center"
        assert loaded_profile.heading1_font_size_pt == 17.0
        assert loaded_profile.heading1_bold is False
        assert loaded_profile.heading1_first_line_indent_cm == 0.5
        assert loaded_profile.heading1_space_before_pt == 20.0
        assert loaded_profile.heading1_space_after_pt == 12.0
        assert loaded_profile.heading1_line_spacing == 1.3
        assert loaded_profile.heading2_alignment == "right"
        assert loaded_profile.heading2_font_size_pt == 14.0
        assert loaded_profile.heading2_bold is False
        assert loaded_profile.heading2_first_line_indent_cm == 0.6
        assert loaded_profile.heading2_space_before_pt == 14.0
        assert loaded_profile.heading2_space_after_pt == 9.0
        assert loaded_profile.heading2_line_spacing == 1.2
        assert loaded_profile.heading3_alignment == "right"
        assert loaded_profile.heading3_left_indent_cm == 1.0
        assert loaded_profile.heading3_first_line_indent_cm == 0.2
        assert loaded_profile.heading3_space_before_pt == 6.0
        assert loaded_profile.heading3_space_after_pt == 3.0
        assert loaded_profile.heading3_line_spacing == 1.2
        assert loaded_profile.heading3_numbering_style == "arabic_dot"
        assert loaded_profile.heading4_alignment == "center"
        assert loaded_profile.heading4_left_indent_cm == 0.3
        assert loaded_profile.heading4_first_line_indent_cm == 0.5
        assert loaded_profile.heading4_space_before_pt == 4.0
        assert loaded_profile.heading4_space_after_pt == 2.0
        assert loaded_profile.heading4_line_spacing == 1.1
        assert loaded_profile.heading4_numbering_style == "ascii_paren_arabic"
        assert loaded_profile.title_language_policy == "zh_only"
        assert tuple(loaded_profile.cover_field_order) == ("student_name", "major", "student_id", "advisor")
        assert loaded_profile.toc_depth_policy == 4
        assert loaded_profile.references_title == "参考资料"
        assert loaded_profile.references_title_alignment == "left"
        assert loaded_profile.references_title_font_size_pt == 16.0
        assert loaded_profile.references_title_bold is True
        assert loaded_profile.references_title_space_before_pt == 20.0
        assert loaded_profile.references_title_space_after_pt == 8.0
        assert loaded_profile.references_recent_years_window == 4
        assert loaded_profile.references_min_recent_ratio == 0.75
        assert resolve_school_format_profile_name(str(profile_path)) == "custom_school"
        assert get_school_format_profile(str(profile_path)).thesis_document_title == "本科毕业设计"

    print("test_format_profiles: PASS")


if __name__ == "__main__":
    main()


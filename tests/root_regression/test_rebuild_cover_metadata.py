"""封面元数据提取与重建回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import zipfile
from xml.etree import ElementTree as ET

import src.tools.rebuild_existing_thesis_docx as rebuild_tool
from src.core.docx_builder import DocxBuilder


WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def test_extract_cover_pairs_from_flat_text_preserves_learning_center() -> None:
    row_text = (
        "分部 广西开放大学 / 专业 行政管理 / 学院（分校） 贵港开放大学 / "
        "指导教师 王老师 / 学习中心 桂平市学习中心"
    )
    result = rebuild_tool._extract_cover_pairs_from_flat_text(row_text)
    assert result["branch_school"] == "广西开放大学"
    assert result["major"] == "行政管理"
    assert result["college"] == "贵港开放大学"
    assert result["learning_center"] == "桂平市学习中心"
    assert result["advisor"] == "王老师"


def test_extract_cover_metadata_falls_back_to_xml_cover_rows() -> None:
    fake_parsed = SimpleNamespace(
        path=None,
        tables=[
            SimpleNamespace(
                rows=[
                    ["国家开放大学/本科毕业论文"],
                    ["", "题目", "", "", "", ""],
                ]
            )
        ],
        paragraphs=["目录"],
        headings=[],
        import_text="",
    )

    document_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body>
        <w:tbl>
          <w:tr>
            <w:tc><w:p><w:r><w:t>国家开放大学本科毕业论文</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>题目</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>示例题目</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>姓名</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>封浩</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>教育层次</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>本科</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>学号</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>2445001250606</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>分部</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>广西开放大学</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>专业</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>行政管理</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>学院（分校）</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>贵港开放大学</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>指导教师</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>王老师</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>学习中心</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>桂平市学习中心</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
        <w:p><w:r><w:t>摘要</w:t></w:r></w:p>
      </w:body>
    </w:document>
    """

    with TemporaryDirectory(prefix="cover_xml_fallback_") as temp_dir:
        docx_path = Path(temp_dir) / "sample.docx"
        with zipfile.ZipFile(docx_path, "w") as archive:
            archive.writestr("word/document.xml", document_xml)

        fake_parsed.path = docx_path
        metadata = rebuild_tool.extract_cover_metadata(fake_parsed)

    assert metadata["title"] == "示例题目"
    assert metadata["branch_school"] == "广西开放大学"
    assert metadata["college"] == "贵港开放大学"
    assert metadata["learning_center"] == "桂平市学习中心"
    assert metadata["advisor"] == "王老师"


def _build_fake_parsed_doc() -> SimpleNamespace:
    return SimpleNamespace(
        path=Path("2445001250606_封浩_行政管理_示例题目.docx"),
        tables=[
            SimpleNamespace(
                rows=[
                    ["国家开放大学\n本科毕业论文"],
                    ["", "题目", "示例题目", ""],
                    ["", "姓名", "封浩", "教育层次", "本科", "学号", "2445001250606"],
                    [
                        "",
                        "分部 广西开放大学 / 专业 行政管理 / 学院（分校） 贵港开放大学 / 指导教师 王老师 / 学习中心 桂平市学习中心",
                    ],
                ]
            )
        ],
        paragraphs=[
            "国家开放大学",
            "摘要",
            "这是摘要正文。",
            "关键词：国开论文；封面解析",
            "一、绪论",
            "（一）研究背景",
            "背景内容。",
            "参考文献",
            "[1] 示例文献[J]. 测试, 2024(01): 1-2.",
        ],
        headings=[
            SimpleNamespace(text="摘要", level=1),
            SimpleNamespace(text="一、绪论", level=1),
            SimpleNamespace(text="（一）研究背景", level=2),
            SimpleNamespace(text="参考文献", level=1),
        ],
        import_text=(
            "摘要\n这是摘要正文。\n关键词：国开论文；封面解析\n"
            "一、绪论\n（一）研究背景\n背景内容。\n参考文献\n"
            "[1] 示例文献[J]. 测试, 2024(01): 1-2."
        ),
    )


def test_build_config_from_existing_docx_preserves_branch_school() -> None:
    fake_parsed = _build_fake_parsed_doc()
    original_quick_parse_docx = rebuild_tool.quick_parse_docx
    try:
        rebuild_tool.quick_parse_docx = lambda _: fake_parsed
        thesis_config, _ = rebuild_tool.build_config_from_existing_docx(
            Path("dummy.docx"),
            school_profile="guokai_default",
        )
    finally:
        rebuild_tool.quick_parse_docx = original_quick_parse_docx

    assert getattr(thesis_config, "branch_school", "") == "广西开放大学"
    assert thesis_config.college == "贵港开放大学"
    assert getattr(thesis_config, "learning_center", "") == "桂平市学习中心"


def test_workflow_cover_keeps_branch_school_and_college_distinct() -> None:
    fake_parsed = _build_fake_parsed_doc()
    original_quick_parse_docx = rebuild_tool.quick_parse_docx
    try:
        rebuild_tool.quick_parse_docx = lambda _: fake_parsed
        thesis_config, _ = rebuild_tool.build_config_from_existing_docx(
            Path("dummy.docx"),
            school_profile="guokai_default",
        )
    finally:
        rebuild_tool.quick_parse_docx = original_quick_parse_docx

    builder = DocxBuilder.create_thesis_builder(profile="guokai_default")
    builder.add_thesis_cover_page(
        title=thesis_config.title,
        major=thesis_config.major,
        student_name=thesis_config.author,
        student_id=thesis_config.student_id,
        advisor=thesis_config.supervisor,
        college=thesis_config.college,
        branch_school=getattr(thesis_config, "branch_school", "") or thesis_config.college,
        learning_center=getattr(thesis_config, "learning_center", ""),
        education_level="本科",
    )
    with TemporaryDirectory(prefix="cover_distinct_test_") as temp_dir:
        output_path = Path(temp_dir) / "cover_distinct.docx"
        saved_path = builder.save_to_path(output_path)

        with zipfile.ZipFile(saved_path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
        text_nodes = [node.text for node in root.findall(".//w:tbl[1]//w:t", WORD_NS) if node.text]

        assert "广西开放大学" in text_nodes
        assert "贵港开放大学" in text_nodes
        assert "桂平市学习中心" in text_nodes
        assert text_nodes.index("广西开放大学") < text_nodes.index("贵港开放大学")
        assert text_nodes.index("贵港开放大学") < text_nodes.index("桂平市学习中心")


if __name__ == "__main__":
    test_extract_cover_pairs_from_flat_text_preserves_learning_center()
    test_extract_cover_metadata_falls_back_to_xml_cover_rows()
    test_build_config_from_existing_docx_preserves_branch_school()
    test_workflow_cover_keeps_branch_school_and_college_distinct()
    print("test_rebuild_cover_metadata: PASS")


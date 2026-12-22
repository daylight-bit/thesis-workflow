"""教师要求在选题、开题和反馈提取入口的隔离回归。"""

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from src.core.topic_region_policy import validate_teacher_topic_requirements
from src.core.word_feedback_extractor import extract_word_feedback


def test_teacher_topic_rules_are_isolated_by_teacher_name() -> None:
    good = validate_teacher_topic_requirements(
        "门诊高血压患者健康教育现状调查与对策——以某医院为例",
        teacher_name="刘舒静", major="护理学"
    )
    unrelated = validate_teacher_topic_requirements(
        "老年人防跌倒健康教育内容优化研究——以南宁市第一人民医院为例",
        teacher_name="不存在的教师", major="护理学"
    )
    assert good["passed"] is True
    assert unrelated["passed"] is True


def test_highlight_feedback_is_manual_confirmation_signal() -> None:
    document_xml = '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>需要补充广西资料</w:t></w:r></w:p></w:body></w:document>'''
    with TemporaryDirectory(prefix="highlight_feedback_") as temp_dir:
        path = Path(temp_dir) / "feedback.docx"
        with ZipFile(path, "w", ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", document_xml)
        report = extract_word_feedback(path)
    assert report["highlight_count"] == 1
    assert report["manual_confirmation_required"] is True
    assert report["items"][0]["kind"] == "highlight"

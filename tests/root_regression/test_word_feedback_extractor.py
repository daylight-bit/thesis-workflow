"""Word 老师批注与修订痕迹提取回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document

from src.core.word_feedback_extractor import extract_word_feedback


def _inject_feedback_parts(path: Path) -> None:
    comments = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:comment w:id="0" w:author="导师" w:date="2026-07-20T10:00:00Z"><w:p><w:r><w:t>此处补充来源</w:t></w:r></w:p></w:comment>
</w:comments>'''
    document_xml = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:commentRangeStart w:id="0"/><w:r><w:t>需要引用的原句</w:t></w:r><w:commentRangeEnd w:id="0"/></w:p>
<w:p><w:ins w:author="导师"><w:r><w:t>新增文字</w:t></w:r></w:ins><w:del w:author="导师"><w:r><w:delText>删除文字</w:delText></w:r></w:del></w:p>
<w:sectPr/></w:body></w:document>'''
    with ZipFile(path, "r") as source:
        entries = {name: source.read(name) for name in source.namelist() if name not in {"word/document.xml", "word/comments.xml"}}
    with ZipFile(path, "w", ZIP_DEFLATED) as target:
        for name, data in entries.items():
            target.writestr(name, data)
        target.writestr("word/document.xml", document_xml)
        target.writestr("word/comments.xml", comments)


def test_extracts_comments_insertions_and_deletions() -> None:
    with TemporaryDirectory(prefix="word_feedback_") as temp_dir:
        path = Path(temp_dir) / "teacher_feedback.docx"
        Document().save(path)
        _inject_feedback_parts(path)
        report = extract_word_feedback(path)
    assert report["comment_count"] == 1
    assert report["revision_count"] == 2
    comment = next(item for item in report["items"] if item["kind"] == "comment")
    assert comment["instruction"] == "此处补充来源"
    assert comment["anchor_text"] == "需要引用的原句"
    assert {item["instruction"] for item in report["items"] if item["kind"] != "comment"} == {"新增文字", "删除文字"}


if __name__ == "__main__":
    test_extracts_comments_insertions_and_deletions()
    print("test_word_feedback_extractor: PASS")

"""修订后目录分节、题注和正文识别的防复发样本。"""
from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from docx import Document
from docx.shared import Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from src.core.deliverable_finalizer import _rewrite_visible_toc, _cleanup_front_matter_page_breaks
from src.core.docx_parser import quick_parse_docx
from src.core.media_footnote_verifier import inspect_media_and_footnotes
from src.core.document_verifier import _collect_body_paragraphs_for_indent
from src.core.word_modifier import WordModifier


def test_toc_clears_inherited_right_tab(tmp_path):
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_TAB_ALIGNMENT
    from src.core.deliverable_finalizer import _format_toc_paragraph
    from src.core.format_profiles import resolve_school_format_profile
    doc = Document()
    style = doc.styles.add_style('toc 1', WD_STYLE_TYPE.PARAGRAPH)
    style.paragraph_format.tab_stops.add_tab_stop(Cm(15), WD_TAB_ALIGNMENT.RIGHT)
    paragraph = doc.add_paragraph()
    _format_toc_paragraph(paragraph, dict(title='绪论', level=1, page_number=1),
                          resolve_school_format_profile('guokai_default'))
    assert any(stop.alignment == WD_TAB_ALIGNMENT.CLEAR for stop in paragraph.paragraph_format.tab_stops)


def test_toc_rewrite_preserves_sections_and_styles(tmp_path):
    path = tmp_path / 'sample.docx'
    doc = Document()
    doc.add_paragraph('封面')
    doc.add_section()
    doc.add_paragraph('目录')
    doc.add_paragraph('旧目录\t1')
    doc.add_section()
    doc.add_paragraph('摘要')
    doc.add_paragraph('公司基本情况', style='Heading 1')
    doc.save(path)
    entries = [dict(title='公司基本情况', level=1, page_label='1', page_number=1)]
    _rewrite_visible_toc(path, school_profile='guokai_default', toc_entries=entries)
    _cleanup_front_matter_page_breaks(path, school_profile='guokai_default')
    result = Document(path)
    assert len(result.sections) == 3
    assert next(p for p in result.paragraphs if '\t' in p.text).style.name == 'toc 1'
    assert quick_parse_docx(path).static_toc_entry_count == 1


def test_caption_year_is_not_part_of_number_and_prose_is_not_caption(tmp_path):
    path = tmp_path / 'sample.docx'
    doc = Document()
    doc.add_paragraph('表1显示存货变化，需要结合年度口径解释。')
    doc.add_paragraph('表1  2021—2025年存货变化').alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_table(rows=2, cols=2)
    doc.save(path)
    report = inspect_media_and_footnotes(path, require_caption_cross_references=True)
    assert not report['failures'], report
    doc.paragraphs[1].alignment = WD_ALIGN_PARAGRAPH.LEFT
    doc.save(path)
    assert inspect_media_and_footnotes(path)['failures']


def test_long_unnumbered_heading_is_not_body_indent_sample():
    doc = Document()
    doc.add_paragraph('绪论', style='Heading 1')
    doc.add_paragraph('采购生产以及仓储部门信息衔接的管理安排', style='Heading 2')
    body = doc.add_paragraph('这一正文包含需要核查的内容，首行缩进单独验收。')
    body.paragraph_format.first_line_indent = Cm(.74)
    assert [p.text for p in _collect_body_paragraphs_for_indent(doc)] == [body.text]


def test_body_section_boundary_is_idempotent(tmp_path):
    path = tmp_path / 'sample.docx'
    doc = Document()
    doc.add_paragraph('封面')
    doc.add_section()
    doc.add_paragraph('目录')
    doc.add_section()
    doc.add_paragraph('摘要', style='Heading 1')
    doc.add_paragraph('摘要正文。')
    doc.add_paragraph('绪论', style='Heading 1')
    doc.add_paragraph('正文内容。')
    doc.save(path)
    modifier = WordModifier(str(path), school_profile='guokai_default')
    modifier._ensure_body_section_boundary()
    modifier._ensure_body_section_boundary()
    assert len(modifier.doc.sections) == 4
    modifier._cleanup_front_matter_page_breaks()
    assert len(modifier.doc.sections) == 4


def test_package_sync_preserves_existing_styles(tmp_path):
    from zipfile import ZipFile
    path = tmp_path / 'sample.docx'
    doc = Document()
    doc.add_paragraph('绪论', style='Heading 1')
    doc.styles['Normal'].paragraph_format.first_line_indent = Cm(.74)
    doc.save(path)
    with ZipFile(path) as z:
        before = z.read('word/styles.xml')
    modifier = WordModifier(str(path), school_profile='guokai_default')
    modifier._sync_guokai_official_package_settings(path)
    with ZipFile(path) as z:
        assert z.read('word/styles.xml') == before


def test_review_publication_rejects_stale_render_hash(tmp_path, monkeypatch):
    import json
    import hashlib
    import pytest
    import src.core.output_organization as output
    source = tmp_path / 'source.docx'
    Document().save(source)
    artifacts = output.artifact_directory_for_output(source)
    artifacts.mkdir(parents=True, exist_ok=True)
    (artifacts / 'docx_verification.json').write_text(json.dumps({'overall_result': 'PASS'}))
    (artifacts / 'render_validation.json').write_text(json.dumps({'passed': True, 'source_sha256': 'stale'}))
    meta = dict(student_id='123', student_name='测试学生', major='会计学', thesis_title='测试题目')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    visual = dict(passed=True, source_sha256=digest)
    with pytest.raises(RuntimeError, match='哈希'):
        output.publish_review_copy(source, metadata=meta, visual_report=visual)
    (artifacts / 'render_validation.json').write_text(json.dumps({'passed': True, 'source_sha256': digest}))
    monkeypatch.setattr(output, 'student_delivery_dir', lambda name: tmp_path / 'student')
    target = output.publish_review_copy(source, metadata=meta, visual_report=visual)
    assert target.name == '123_测试学生_会计学_测试题目.docx'
    assert source.exists()
    assert hashlib.sha256(target.read_bytes()).hexdigest() == digest


def test_rendered_toc_alignment_rejects_split_baselines(tmp_path):
    import pymupdf
    from src.core.dual_render_validator import inspect_rendered_toc_alignment
    for bad in (True, False):
        path = tmp_path / ('bad.pdf' if bad else 'good.pdf')
        pdf = pymupdf.open()
        page = pdf.new_page()
        for index in range(3):
            page.insert_text((50 + (10 if bad and index == 1 else 0), 100 + index * 20), '..........1')
        pdf.save(path)
        pdf.close()
        result = inspect_rendered_toc_alignment(path)
        assert result['available']
        assert result['passed'] is not bad

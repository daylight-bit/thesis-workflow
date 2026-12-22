"""开题附页不能继承正文引用上标，且无参考文献时保持旧流程。"""
from docx import Document
from docx.shared import Pt
from src.core.proposal_builder import ProposalBuilder
from src.core.proposal_verifier import build_proposal_verification_report


def test_reference_appendix_clears_inherited_superscript(tmp_path):
    document = Document()
    document.styles['Normal'].font.superscript = True
    document.styles['Normal'].font.size = Pt(8)
    builder = ProposalBuilder()
    builder._append_references(document, ['某机构. 已核验公开资料[EB/OL]. 2024.'])
    path = tmp_path / 'proposal.docx'
    document.save(path)
    reopened = Document(path)
    heading, entry = reopened.paragraphs
    assert heading.paragraph_format.page_break_before is True
    assert entry.text.startswith('[1] ')
    assert entry.paragraph_format.first_line_indent < 0
    assert entry.paragraph_format.left_indent > 0
    assert entry.paragraph_format.line_spacing == 1.5
    for run in entry.runs:
        assert run.font.size.pt == 12
        assert run.font.superscript is False
        assert run.font.subscript is False


def test_empty_references_preserve_document():
    document = Document()
    document.add_paragraph('原有主表内容')
    before = document.element.xml
    ProposalBuilder()._append_references(document, [])
    assert document.element.xml == before


def test_reference_verifier_rejects_format_and_citation_regressions(tmp_path):
    builder = ProposalBuilder()
    document = Document(builder.template_path)
    builder._fill_header(document, {'proposal_header': '桂平开放大学、学习中心: 贵港开放大学、桂平市学习中心 专业：护理学'})
    refs = ['发布机构. 可核验资料[EB/OL]. (2024-02-29)[2026-09-13].']
    document.tables[0].rows[5].cells[0].text = '分析依据[1]。'
    builder._append_references(document, refs)
    target = tmp_path / 'reference_contract.docx'
    metadata = {'delivery_mode': 'draft', 'references': refs}
    def checks():
        document.save(target)
        report = build_proposal_verification_report(target, metadata=metadata)
        return {x['name']: x['status'] for x in report['checks']}
    normal = checks()
    for name in ('proposal_approved_sample_top_layout', 'proposal_reference_appendix_complete',
                 'proposal_reference_appendix_format', 'proposal_no_placeholder', 'proposal_reference_citations'):
        assert normal[name] == 'PASS', name
    document.paragraphs[-1].runs[0].font.superscript = True
    assert checks()['proposal_reference_appendix_format'] == 'FAIL'
    document.tables[0].rows[5].cells[0].text = '错误引用[2]。'
    assert checks()['proposal_reference_citations'] == 'FAIL'
    document.tables[0].rows[5].cells[0].text = '[待补内容]'
    assert checks()['proposal_no_placeholder'] == 'FAIL'

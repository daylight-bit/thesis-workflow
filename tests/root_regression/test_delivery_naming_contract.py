from src.core.output_organization import build_delivery_filename

def test_thesis_and_proposal_names_have_explicit_document_suffixes():
    data=dict(student_id='1234567890123',student_name='测试姓名',major='护理学',thesis_title='测试护理研究——以某医院为例')
    stem='1234567890123_测试姓名_护理学_测试护理研究——以某医院为例'
    assert build_delivery_filename(**data,document_label='论文')==stem+'（正文）.docx'
    assert build_delivery_filename(**data,document_label='开题报告')==stem+'（开题报告）.docx'

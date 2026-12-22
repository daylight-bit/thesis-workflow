from docx import Document
from docx.shared import Pt
from src.core.exemplar_boundary_layout import apply_boundary_layout

def test_boundary_layout_keeps_body_and_references():
    sample=Document();outer=sample.add_table(rows=1,cols=1);grid=outer.cell(0,0).add_table(rows=9,cols=2)
    fields=['姓名','学号','专业','教育层次','分部','学院（分校）','指导教师','学习中心','题目']
    for row,label in zip(grid.rows,fields):row.cells[0].text=label;row.cells[1].text='旧值'
    doc=Document();doc.add_table(rows=1,cols=1).cell(0,0).text='旧封面'
    doc.add_paragraph('正文不应被改动');doc.add_paragraph('参考文献');p=doc.add_paragraph('[1] 一条中文文献');p.runs[0].font.size=Pt(10.5)
    meta=dict(student_name='测试姓名',student_id='123',major='护理学',education_level='本科',branch_school='测试分部',college='测试学院',advisor='测试教师',learning_center='测试中心',thesis_title='测试题目')
    apply_boundary_layout(doc,sample,meta)
    assert doc.paragraphs[0].text=='正文不应被改动'
    p=doc.paragraphs[-1];assert p.text=='[1]一条中文文献'
    assert p.runs[0].font.size.pt==12 and p.paragraph_format.line_spacing==1.5
    assert '旧值' not in doc.tables[0]._tbl.xml
    apply_boundary_layout(doc,sample,meta)
    assert doc.paragraphs[-1].text=='[1]一条中文文献'

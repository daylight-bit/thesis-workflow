"""护理稿封面信息逐项对齐，避免七列合并网格挤压长题目与学号。"""
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


def replace_nursing_cover(doc, metadata):
    """只替换已识别的封面表格，不改正文、分节和目录书签。"""
    old = doc.tables[0] if doc.tables else None
    if old is None or '国家开放大学' not in old._tbl.xml or '题目' not in old._tbl.xml:
        raise ValueError('未识别到国开论文封面表格')
    fields = [
        ('题目', metadata['thesis_title'].replace('——', '\n——', 1)),
        ('姓名', metadata['student_name']),
        ('学号', metadata['student_id']),
        ('教育层次', metadata.get('education_level', '本科')),
        ('专业', metadata.get('major', '护理学')),
        ('分部', metadata['branch_school']),
        ('学院（分校）', metadata['college']),
        ('学习中心', metadata['learning_center']),
        ('指导教师', metadata['advisor']),
    ]
    if any(not str(v).strip() for _, v in fields):
        raise ValueError('封面必填信息缺失')
    table = doc.add_table(rows=2+len(fields), cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Cm(3.1)
    table.columns[1].width = Cm(10.6)
    pr = table._tbl.tblPr
    borders = OxmlElement('w:tblBorders')
    for edge in ('top','left','bottom','right','insideH','insideV'):
        node=OxmlElement('w:'+edge);node.set(qn('w:val'),'nil');borders.append(node)
    pr.append(borders)
    for i, row in enumerate(table.rows):
        for j, cell in enumerate(row.cells):
            cell.width=Cm(3.1 if j==0 else 10.6)
            cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            mar=OxmlElement('w:tcMar')
            for edge in ('top','bottom','left','right'):
                node=OxmlElement('w:'+edge);node.set(qn('w:w'),'90');node.set(qn('w:type'),'dxa');mar.append(node)
            cell._tc.get_or_add_tcPr().append(mar)
    for i,text in enumerate(('国家开放大学','本科毕业论文')):
        cell=table.cell(i,0).merge(table.cell(i,1))
        p=cell.paragraphs[0];p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before=Pt(20 if i==0 else 15)
        p.paragraph_format.space_after=Pt(16 if i==0 else 42)
        r=p.add_run(text);r.bold=True;r.font.size=Pt(26 if i==0 else 24)
    for i,(label,value) in enumerate(fields,2):
        for j,text in enumerate((label,str(value))):
            p=table.cell(i,j).paragraphs[0]
            p.alignment=WD_ALIGN_PARAGRAPH.RIGHT if j==0 else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before=Pt(5)
            p.paragraph_format.space_after=Pt(5)
            r=p.add_run(text);r.font.size=Pt(12 if i==2 else 14)
            r.bold=False
    seen=set()
    for row in table.rows:
        for cell in row.cells:
            if cell._tc in seen:continue
            seen.add(cell._tc)
            for p in cell.paragraphs:
                p.paragraph_format.first_line_indent=Pt(0)
                p.paragraph_format.left_indent=Pt(0)
                p.paragraph_format.right_indent=Pt(0)
                p.paragraph_format.line_spacing=1.3
                p.paragraph_format.keep_with_next=True
                p.paragraph_format.keep_together=True
                for r in p.runs:
                    r.font.name='Times New Roman'
                    r._r.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
    old._tbl.addprevious(table._tbl)
    old._tbl.getparent().remove(old._tbl)
    return table

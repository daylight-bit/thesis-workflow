"""仅复用经用户确认的封面与文献版式，不移植范文正文和身份。"""
from copy import deepcopy
import re
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

def apply_boundary_layout(doc, sample, metadata):
    cover=deepcopy(sample.tables[0]._tbl)
    fields={'姓名':'student_name','学号':'student_id','专业':'major','教育层次':'education_level','分部':'branch_school','学院（分校）':'college','指导教师':'advisor','学习中心':'learning_center','题目':'thesis_title'}
    found=set()
    for row in cover.xpath('.//w:tr'):
        cells=row.findall(qn('w:tc'))
        for i,cell in enumerate(cells[:-1]):
            label=''.join(cell.xpath('./w:p//w:t/text()')).strip()
            if label not in fields:continue
            value=str(metadata.get(fields[label],''));assert value,(label,'缺少身份字段')
            target=cells[i+1];ps=target.findall(qn('w:p'));p=Paragraph(ps[0],doc)
            rpr=deepcopy(p.runs[0]._r.rPr) if p.runs else None
            display=value.replace('——','\n——',1) if label=='题目' else value
            if label=='学习中心':display=value.replace('、','、\n')
            p.clear();r=p.add_run(display)
            if rpr is not None:r._r.insert(0,rpr)
            for extra in ps[1:]:target.remove(extra)
            nowrap=target.get_or_add_tcPr().find(qn('w:noWrap'))
            if nowrap is not None:target.get_or_add_tcPr().remove(nowrap)
            found.add(label)
    assert found==set(fields),(found,set(fields))
    # 固化范文依赖的默认宋体，避免目标文档主题改变封面字体。
    for node in cover.xpath('.//w:p'):
        p=Paragraph(node,doc);p.style=doc.styles['Normal']
        p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
        p.paragraph_format.line_spacing=1.0
        for r in p.runs:
            rp=r._r.get_or_add_rPr();fonts=rp.get_or_add_rFonts()
            for a in list(fonts.attrib):
                if 'Theme' in a or 'theme' in a:del fonts.attrib[a]
            if fonts.get(qn('w:eastAsia')) is None:fonts.set(qn('w:eastAsia'),'宋体')
    old=doc.tables[0]._tbl;old.addprevious(cover);old.getparent().remove(old)
    for tag in ('pgSz','pgMar'):
        source=sample.sections[0]._sectPr.find(qn('w:'+tag))
        target=doc.sections[0]._sectPr;old=target.find(qn('w:'+tag))
        if old is not None:target.remove(old)
        target.append(deepcopy(source))
    active=False
    for p in doc.paragraphs:
        if p.text.strip()=='参考文献':
            active=True;p.paragraph_format.space_before=Pt(24);p.paragraph_format.space_after=Pt(24)
            p.paragraph_format.line_spacing=1.0;p.alignment=WD_ALIGN_PARAGRAPH.CENTER
            for r in p.runs:
                r.font.size=Pt(18);r.bold=True;r.font.name='黑体';r._r.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'黑体')
        elif active and re.match(r'^\[\d+\]',p.text):
            text=re.sub(r'^(\[\d+\])\s+',r'\1',p.text)
            p.clear();p.style=doc.styles['Normal'];p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
            pf=p.paragraph_format;pf.left_indent=Pt(0);pf.right_indent=Pt(0);pf.first_line_indent=Pt(0)
            pf.space_before=Pt(0);pf.space_after=Pt(0);pf.line_spacing=1.5;pf.keep_together=True;pf.keep_with_next=False
            ind=p._p.get_or_add_pPr().find(qn('w:ind'))
            if ind is not None:
                for key in list(ind.attrib):
                    if 'Chars' in key:del ind.attrib[key]
            r=p.add_run(text);r.font.size=Pt(12);r.bold=False;r.font.name='Times New Roman';r._r.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
    return {'cover_fields':sorted(found),'reference_font':'宋体','reference_pt':12,'reference_spacing':1.5}

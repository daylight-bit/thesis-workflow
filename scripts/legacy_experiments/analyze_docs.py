import sys
import os
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn

# 设置标准输出编码，防止中文乱码
sys.stdout.reconfigure(encoding='utf-8')

def get_font_info(run):
    """从底层XML获取准确的字体信息"""
    rPr = run._element.rPr
    if rPr is None:
        return "Inherited", "Inherited"

    rFonts = rPr.rFonts
    if rFonts is None:
        return "Inherited", "Inherited"

    ascii_font = rFonts.get(qn('w:ascii'))
    east_asia_font = rFonts.get(qn('w:eastAsia'))

    return ascii_font, east_asia_font

def get_paragraph_style(para):
    """获取段落的完整样式信息"""
    style = para.style
    alignment = para.alignment
    # line_spacing = para.paragraph_format.line_spacing

    font_name = "Default"
    font_size = "Default"
    east_asia = "Default"
    bold = False

    if para.runs:
        run = para.runs[0]
        font_name, east_asia = get_font_info(run)
        if run.font.size:
            font_size = run.font.size.pt
        if run.font.bold:
            bold = True

    return {
        "style_name": style.name,
        "alignment": str(alignment),
        "font_ascii": font_name,
        "font_east_asia": east_asia,
        "font_size": font_size,
        "bold": bold
    }

def analyze_thesis(file_path):
    print(f"\n{'='*20} 分析生成论文 {'='*20}")
    print(f"文件: {os.path.basename(file_path)}")

    try:
        doc = Document(file_path)
    except Exception as e:
        print(f"Error loading doc: {e}")
        return

    print(f"总段落数: {len(doc.paragraphs)}")

    structure = []
    current_chapter = None
    word_count = 0

    print("\n--- 章节结构与字数 ---")

    for i, para in enumerate(doc.paragraphs):
        text = para.text.strip()
        if not text:
            continue

        # 简单的标题启发式判断
        is_h1 = para.style.name == 'Heading 1' or (len(text) < 50 and text.startswith(('一、', '二、', '三、', '四、', '五、', '六、')))
        is_h2 = para.style.name == 'Heading 2' or (len(text) < 50 and text.startswith(('（一）', '（二）', '（三）')))

        if is_h1:
            if current_chapter:
                print(f"  └─ 字数: {word_count}")
                if word_count < 100:
                    print("     [警告] 章节内容过短，可能中断！")

            print(f"[{i}] H1: {text}")
            current_chapter = text
            word_count = 0

            # 抽样检查样式
            style = get_paragraph_style(para)
            print(f"     样式检查: Font={style['font_ascii']}/{style['font_east_asia']}, Size={style['font_size']}, Bold={style['bold']}")

        elif is_h2:
            print(f"  [{i}] H2: {text}")
            word_count += len(text)
        else:
            word_count += len(text)

    if current_chapter:
        print(f"  └─ 字数: {word_count}")

    print("\n--- 正文样式抽样 (第20-25段) ---")
    for i in range(20, min(25, len(doc.paragraphs))):
        para = doc.paragraphs[i]
        if para.text.strip():
            s = get_paragraph_style(para)
            print(f"[{i}] {para.text[:20]}... | Font: {s['font_ascii']}/{s['font_east_asia']} | Size: {s['font_size']}")

def analyze_template(file_path):
    print(f"\n{'='*20} 分析模板规范 {'='*20}")
    print(f"文件: {os.path.basename(file_path)}")

    try:
        doc = Document(file_path)
    except Exception as e:
        print(f"Error loading template: {e}")
        return

    styles_to_check = ['Normal', 'Heading 1', 'Heading 2', 'Heading 3']

    print("\n--- 预定义样式定义 ---")
    for style_name in styles_to_check:
        if style_name in doc.styles:
            style = doc.styles[style_name]
            font = style.font

            # 尝试获取底层字体定义
            rPr = style._element.rPr
            ea_font = "Unknown"
            if rPr is not None and rPr.rFonts is not None:
                ea_font = rPr.rFonts.get(qn('w:eastAsia'))

            print(f"Style [{style_name}]:")
            print(f"  - Font Name: {font.name}")
            print(f"  - EastAsia: {ea_font}")
            print(f"  - Size: {font.size.pt if font.size else 'Default'}")
            print(f"  - Bold: {font.bold}")

            pf = style.paragraph_format
            print(f"  - Alignment: {pf.alignment}")
            print(f"  - Line Spacing: {pf.line_spacing}")
        else:
            print(f"Style [{style_name}] NOT FOUND")

if __name__ == "__main__":
    thesis_path = r"E:\paper\work\thesis-workflow-new-2026-2-5\thesis-workflow-new-2026-1-29\output\陈虹捷\2445001250546_陈虹捷_学前教育_古镇文化资源融入幼儿语言教育活动的实施效果评估_以贺州市昭平县黄姚镇中心幼儿园为例.docx"
    template_path = r"E:\paper\work\thesis-workflow-new-2026-2-5\thesis-workflow-new-2026-1-29\templates\guokaida_template.docx"

    analyze_thesis(thesis_path)
    # analyze_template(template_path) # 暂时先只分析生成的，因为模板路径可能不对或模板本身也是生成的

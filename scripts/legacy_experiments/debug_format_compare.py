
import os
from docx import Document
from docx.shared import Pt, Cm
from rich.console import Console
from rich.table import Table

console = Console()

def get_style_details(doc, style_name):
    """提取样式的关键属性"""
    try:
        style = doc.styles[style_name]
        font = style.font
        par = style.paragraph_format

        details = {
            "name": style_name,
            "font_name": font.name,
            "font_size": font.size.pt if font.size else "Default",
            "bold": font.bold,
            "east_asia": style._element.rPr.rFonts.get(
                '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia'
            ) if style._element.rPr is not None and style._element.rPr.rFonts is not None else "None",
            "first_line_indent": par.first_line_indent.cm if par.first_line_indent else "None",
            "line_spacing": par.line_spacing,
            "space_before": par.space_before.pt if par.space_before else "0",
            "space_after": par.space_after.pt if par.space_after else "0"
        }
        return details
    except KeyError:
        return None

def analyze_document_structure(doc_path):
    """分析文档的标题层级结构"""
    doc = Document(doc_path)
    counts = {"Heading 1": 0, "Heading 2": 0, "Heading 3": 0, "Heading 4": 0, "Normal": 0}

    print(f"\n[Structure Analysis] {os.path.basename(doc_path)}")
    for p in doc.paragraphs:
        if p.style.name in counts:
            counts[p.style.name] += 1
            # 打印前几个标题示例用于诊断
            if p.style.name.startswith("Heading") and counts[p.style.name] <= 3:
                print(f"  - {p.style.name}: {p.text[:50]}")

    return counts

def compare_styles(template_path, output_path):
    if not os.path.exists(template_path):
        console.print(f"[red]Error: Template file not found: {template_path}[/red]")
        return
    if not os.path.exists(output_path):
        console.print(f"[red]Error: Output file not found: {output_path}[/red]")
        return

    doc_template = Document(template_path)
    doc_output = Document(output_path)

    styles_to_check = ['Normal', 'Heading 1', 'Heading 2', 'Heading 3', 'Heading 4']

    table = Table(title="Style Comparison: Template vs Output")
    table.add_column("Style", style="cyan")
    table.add_column("Property", style="magenta")
    table.add_column("Template Value", style="green")
    table.add_column("Output Value", style="yellow")
    table.add_column("Status", style="bold")

    for style_name in styles_to_check:
        s_tpl = get_style_details(doc_template, style_name)
        s_out = get_style_details(doc_output, style_name)

        if not s_tpl or not s_out:
            continue

        # Compare key properties
        keys = ["font_name", "font_size", "east_asia", "first_line_indent", "line_spacing", "space_before", "space_after"]
        for k in keys:
            val_tpl = str(s_tpl.get(k))
            val_out = str(s_out.get(k))

            # Fuzzy match for float values
            match = val_tpl == val_out
            try:
                if k in ["first_line_indent", "font_size"]:
                    match = abs(float(val_tpl) - float(val_out)) < 0.1
            except:
                pass

            if not match:
                status = "[red]MISMATCH[/red]"
            else:
                status = "[green]MATCH[/green]"

            table.add_row(style_name, k, val_tpl, val_out, status)

        table.add_section()

    console.print(table)

    # Structure analysis
    analyze_document_structure(output_path)

if __name__ == "__main__":
    template_path = r"E:\paper\work\thesis-workflow-new-2026-2-5\thesis-workflow-new-2026-1-29\templates\template_format.docx"
    output_path = r"E:\paper\work\thesis-workflow-new-2026-2-5\thesis-workflow-new-2026-1-29\output\2445001250546_陈虹捷_学前教育_古镇文化资源融入幼儿语言教育活动的实施效果评估_以贺州市昭平县黄姚镇中心幼儿园为例.docx"

    compare_styles(template_path, output_path)

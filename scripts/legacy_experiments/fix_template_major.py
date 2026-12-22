#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
修复开题报告模板中的专业字段
将硬编码的"行政管理"改为 Jinja2 变量 {{ major }}
"""

from docx import Document
import os

def fix_template_major():
    """修复模板中的专业字段"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    template_path = os.path.join(script_dir, 'templates', 'proposal_template.docx')

    if not os.path.exists(template_path):
        print(f"[ERROR] 模板文件不存在: {template_path}")
        return False

    print(f"正在读取模板: {template_path}")
    doc = Document(template_path)

    # 记录修改次数
    changes = 0

    # 遍历所有段落
    for para in doc.paragraphs:
        if '行政管理' in para.text:
            print(f"[FOUND] 段落中发现 '行政管理': {para.text[:50]}...")
            # 替换文本
            for run in para.runs:
                if '行政管理' in run.text:
                    run.text = run.text.replace('行政管理', '{{ major }}')
                    changes += 1
                    print(f"  [FIX] 已替换为 '{{{{ major }}}}'")

    # 遍历所有表格
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if '行政管理' in cell.text:
                    print(f"[FOUND] 表格中发现 '行政管理': {cell.text[:50]}...")
                    for para in cell.paragraphs:
                        for run in para.runs:
                            if '行政管理' in run.text:
                                run.text = run.text.replace('行政管理', '{{ major }}')
                                changes += 1
                                print(f"  [FIX] 已替换为 '{{{{ major }}}}'")

    # 检查页眉页脚
    for section in doc.sections:
        # 页眉
        if section.header:
            for para in section.header.paragraphs:
                if '行政管理' in para.text:
                    print(f"[FOUND] 页眉中发现 '行政管理': {para.text[:50]}...")
                    for run in para.runs:
                        if '行政管理' in run.text:
                            run.text = run.text.replace('行政管理', '{{ major }}')
                            changes += 1
                            print(f"  [FIX] 已替换为 '{{{{ major }}}}'")
        # 页脚
        if section.footer:
            for para in section.footer.paragraphs:
                if '行政管理' in para.text:
                    print(f"[FOUND] 页脚中发现 '行政管理': {para.text[:50]}...")
                    for run in para.runs:
                        if '行政管理' in run.text:
                            run.text = run.text.replace('行政管理', '{{ major }}')
                            changes += 1
                            print(f"  [FIX] 已替换为 '{{{{ major }}}}'")

    if changes > 0:
        # 保存修改
        doc.save(template_path)
        print(f"\n[OK] 已完成 {changes} 处修改，模板已保存")
        return True
    else:
        print("\n[INFO] 未找到 '行政管理'，模板可能已经修复或使用了其他文本")

        # 显示模板中的所有文本，帮助调试
        print("\n[DEBUG] 模板内容预览:")
        for i, para in enumerate(doc.paragraphs[:20]):
            if para.text.strip():
                print(f"  [{i}] {para.text[:80]}")

        return False


if __name__ == '__main__':
    fix_template_major()

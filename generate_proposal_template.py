#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
开题报告自动生成脚本（模板方式）
使用 docxtpl 库通过 Word 模板 + Jinja2 标签替换的方式生成文档

使用方法：
1. 修改 proposal_data.json 中的数据
2. 运行：python generate_proposal_template.py

文件说明：
- 模板文件：templates/proposal_template.docx（含 Jinja2 标签）
- 数据文件：proposal_data.json
- 输出目录：output/学生姓名/
"""

import json
from docxtpl import DocxTemplate
import os


def load_data(json_file):
    """
    读取 JSON 数据文件

    参数:
        json_file: JSON 文件路径

    返回:
        dict: 包含所有论文数据的字典
    """
    print(f"正在读取数据文件: {json_file}")

    # 使用 utf-8 编码读取 JSON 文件
    with open(json_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    print(f"数据读取成功！包含 {len(data)} 个字段")
    return data


def process_checkbox(data):
    """
    处理复选框逻辑
    将布尔值转换为复选框符号

    参数:
        data: 原始数据字典

    返回:
        dict: 处理后的数据字典
    """
    # 处理"题目来源"复选框
    if data.get('is_self_picked', False):
        data['checkbox_teacher'] = '□'
        data['checkbox_student'] = '☑'
    else:
        data['checkbox_teacher'] = '☑'
        data['checkbox_student'] = '□'

    # 处理"是否结合岗位实践"复选框
    if data.get('is_practice_related', False):
        data['checkbox_practice_yes'] = '☑'
        data['checkbox_practice_no'] = '□'
    else:
        data['checkbox_practice_yes'] = '□'
        data['checkbox_practice_no'] = '☑'

    return data


def generate_document(template_file, data, output_file):
    """
    生成 Word 文档

    参数:
        template_file: Word 模板文件路径
        data: 数据字典
        output_file: 输出文件路径
    """
    print(f"\n正在加载模板: {template_file}")

    # 加载 Word 模板
    doc = DocxTemplate(template_file)

    print("正在渲染数据到模板...")

    # 将数据渲染到模板中
    # docxtpl 会自动查找模板中的 {{ variable_name }} 标签并替换
    doc.render(data)

    print(f"正在保存文档: {output_file}")

    # 保存生成的文档
    doc.save(output_file)

    print(f"[OK] 文档生成成功！")
    print(f"[FILE] 文件位置: {output_file}")
    print(f"[SIZE] 文件大小: {os.path.getsize(output_file) / 1024:.1f} KB")

def sanitize_filename(filename):
    """
    清理文件名中的非法字符

    参数:
        filename: 原始文件名

    返回:
        str: 清理后的文件名
    """
    # Windows 文件名非法字符
    illegal_chars = '<>:"/\\|?*'
    for char in illegal_chars:
        filename = filename.replace(char, '_')
    # 限制文件名长度（不含扩展名，最多100字符）
    if len(filename) > 100:
        filename = filename[:100]
    return filename


def main():
    """
    主函数：协调整个文档生成流程
    """
    print("="*60)
    print("开题报告自动生成工具（模板方式）")
    print("="*60)

    # 获取脚本所在目录（支持从任意位置运行）
    script_dir = os.path.dirname(os.path.abspath(__file__))

    # 1. 定义文件路径（适配当前项目结构）
    template_file = os.path.join(script_dir, 'templates', 'proposal_template.docx')
    data_file = os.path.join(script_dir, 'proposal_data.json')

    # 2. 检查文件是否存在
    if not os.path.exists(template_file):
        print(f"[ERROR] 错误：找不到模板文件 {template_file}")
        print("请确保 templates/proposal_template.docx 文件存在")
        return

    if not os.path.exists(data_file):
        print(f"[ERROR] 错误：找不到数据文件 {data_file}")
        print("请确保 proposal_data.json 文件存在")
        return

    # 3. 读取数据
    try:
        data = load_data(data_file)
    except Exception as e:
        print(f"[ERROR] 读取数据文件失败: {e}")
        return

    # 4. 处理复选框逻辑
    data = process_checkbox(data)

    # 5. 生成输出路径和文件名
    student_name = data.get('student_name', '未知')
    student_id = data.get('student_id', '000000')
    major = data.get('major', '未知专业')
    thesis_title = data.get('thesis_title', '未命名论文')

    # 创建输出目录：output/学生姓名/
    output_dir = os.path.join(script_dir, 'output', student_name)
    os.makedirs(output_dir, exist_ok=True)
    print(f"[DIR] 输出目录: {output_dir}")

    # 文件名格式：学号_姓名_专业_论文题目（开题报告）.docx
    filename = f"{student_id}_{student_name}_{major}_{thesis_title}（开题报告）"
    filename = sanitize_filename(filename)
    output_file = os.path.join(output_dir, f"{filename}.docx")

    # 6. 生成文档
    try:
        generate_document(template_file, data, output_file)
    except Exception as e:
        print(f"[ERROR] 生成文档失败: {e}")
        import traceback
        traceback.print_exc()
        return

    print("\n" + "="*60)
    print("[SUCCESS] 所有操作完成！")
    print("="*60)

# 程序入口
if __name__ == '__main__':
    main()
